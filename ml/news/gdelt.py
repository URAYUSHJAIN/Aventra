"""GDELT Article List (GAL): keyless news for all instruments from one set of files (Source: The GDELT Project).

    py -3.12 -m ml.news.gdelt 12       # fill the last 12 hours for the tracked instruments (default watchlist + recent analyses)

GDELT publishes gzip files per quarter hour with the title, link, outlet, language and description of every article it saw.
A file is downloaded once and searched for every requested instrument; only matched articles are stored (provider `gdelt_gal`).

Two rules keep the result honest:
- `published_at` of these rows is the minute at which GDELT saw the article, not its publication time (PUBLISHED_AT_BASIS). The date
  field inside the files mixes crawl times with the outlets' own dates, often without a usable timezone, so it only serves to drop old pages.
- Every searched quarter hour is recorded with the instruments it was searched for (table listing_snapshots), so that "no article"
  is only ever said about periods that were really searched.

Articles from here never enter correlation, risk or the news list of an analysis; see ml.news.ingest.gdelt_context.
"""
from __future__ import annotations

import gzip
import io
import json
import logging
import re
import sys
import threading
import time
import zlib
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests
from sqlalchemy import and_, func, select, update

from ml import config
from ml.data import db, store
from ml.news.entity import general_profile, link_general_news
from ml.news.preprocessing import clean_text, deduplicate, news_id_for
from ml.providers import http
from ml.providers.base import MalformedResponse, ProviderError, ProviderUnavailable, RateLimited

logger = logging.getLogger(__name__)
PROVIDER = "gdelt_gal"
ATTRIBUTION = {"text": "Source: The GDELT Project", "url": "https://www.gdeltproject.org/"}
PUBLISHED_AT_BASIS = "gdelt_first_seen"
SUPPORTED_CLASSES = {"equity", "etf", "reit", "invit", "index", "crypto"}
SLOT = timedelta(minutes=15)
_STAMP = "%Y%m%d%H%M"
# Pages that show a quote or a list instead of an article.
_QUOTE_PAGE = re.compile(r"\b(?:share|stock) price\s*(?:,|today|live|:|\||$)|stock price,|price, chart|market cap(?:italization)?\s*(?:&|and|,)|\bprice today\b|\blive price\b|\bto (?:usd|inr|eur|usdt)\b.*\bprice\b|"
                         r"\brns announcements\b|\barchives$|\bnews today\b.*\|", re.IGNORECASE)
_URL_MONTH = re.compile(r"/(20\d\d)/(\d\d)(?:/|$)")
_memory: OrderedDict[str, list[dict]] = OrderedDict()      # quarter hour → parsed English articles
_missing: set[str] = set()                                 # old quarter hours for which GDELT has no file
_download_lock = threading.Lock()                          # one download run at a time per process; the next one reads from memory


class _Budget:
    """Hard limits of one run. `spent` says which limit ended it."""

    def __init__(self, files: int, bytes: int, seconds: float):
        self.files, self.bytes, self.deadline = files, bytes, time.monotonic() + seconds
        self.used_files = self.used_bytes = 0
        self._lock = threading.Lock()

    def add(self, *, files: int = 0, bytes: int = 0) -> None:
        with self._lock:
            self.used_files += files
            self.used_bytes += bytes
            if self.used_files > self.files or self.used_bytes > self.bytes:
                raise _BudgetSpent

    @property
    def seconds_left(self) -> float:
        return self.deadline - time.monotonic()

    @property
    def spent(self) -> str | None:
        if self.seconds_left <= 0:
            return "seconds"
        return "files" if self.used_files >= self.files else "bytes" if self.used_bytes >= self.bytes else None


class _BudgetSpent(Exception):
    pass


def clear_memory() -> None:
    _memory.clear()
    _missing.clear()


def supported(instrument: dict) -> bool:
    """Whether a name search in general news makes sense: funds, currency pairs and rates have no usable name, unranked coins reuse other names."""
    if instrument.get("asset_class") not in SUPPORTED_CLASSES or instrument["instrument_id"].startswith("TEST:"):
        return False
    if instrument.get("exchange") == "COINGECKO" and (instrument.get("popularity") or 1e9) > config.GDELT_MAX_COIN_RANK:
        return False
    return bool(general_profile(instrument)["needles"])


# ------------------------------------------------------------------------------------------------ files
def closed_slots(hours: float, now: datetime | None = None) -> list[str]:
    """Quarter hours whose files are complete, newest first."""
    latest = (now or store.now_utc()) - timedelta(minutes=config.GDELT_PUBLISH_DELAY_MINUTES)
    latest = latest.replace(minute=latest.minute - latest.minute % 15, second=0, microsecond=0)
    return [(latest - SLOT * i).strftime(_STAMP) for i in range(int(hours * 4))]


def _slot_time(slot: str) -> datetime:
    return datetime.strptime(slot, _STAMP).replace(tzinfo=timezone.utc)


def _log_call(endpoint: str, status: str, http_status: int | None, started: float, error: str | None = None) -> None:
    try:
        store.record_provider_call(PROVIDER, endpoint, status, http_status, round((time.perf_counter() - started) * 1000, 1), error)
    except Exception:      # health logging must never break a request
        logger.debug("provider_calls logging failed", exc_info=True)


def _download(session: requests.Session, stamp: str, budget: _Budget) -> bytes | None:
    """One file, or None when GDELT has no file for that minute. Streamed, so that the limits also hold inside a slow or large response."""
    circuit = http.breaker(PROVIDER)
    if not circuit.allow():
        raise ProviderUnavailable("GDELT is temporarily disabled after repeated failures.", PROVIDER, reason="circuit_open")
    wait = http.bucket(PROVIDER, 240).wait_time()
    if budget.spent or wait >= budget.seconds_left:
        raise _BudgetSpent
    time.sleep(wait)
    started = time.perf_counter()
    try:
        timeout = max(0.5, min(5.0, budget.seconds_left))
        with session.get(config.GDELT_GAL_URL.format(stamp=stamp), headers={"User-Agent": http.USER_AGENT}, timeout=(timeout, timeout), stream=True) as response:
            if response.status_code == 404:
                circuit.record(True)
                return None
            if response.status_code != 200:
                circuit.record(False)
                _log_call(stamp, "rate_limited" if response.status_code == 429 else "error", response.status_code, started)
                raise (RateLimited if response.status_code == 429 else ProviderUnavailable)(f"GDELT returned HTTP {response.status_code}.", PROVIDER)
            if budget.used_bytes + int(response.headers.get("Content-Length") or 0) > budget.bytes:
                raise _BudgetSpent
            budget.add(files=1)
            data = bytearray()
            for chunk in response.iter_content(65536):
                data += chunk
                budget.add(bytes=len(chunk))
                if budget.seconds_left <= 0:
                    raise _BudgetSpent
    except requests.RequestException as error:
        circuit.record(False)
        _log_call(stamp, "error", None, started, type(error).__name__)
        raise ProviderUnavailable("GDELT could not be reached.", PROVIDER, reason="network") from error
    circuit.record(True)
    _log_call(stamp, "ok", 200, started)
    return bytes(data)


def _without_outlet(title: str, *outlets: str) -> str:
    """'Headline - Outlet' → 'Headline', so that FinBERT reads the headline only and copies of one story count once."""
    def plain(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())
    parts = re.fullmatch(r"(.+\S)\s+[-|–—»·]\s+([^-|–—»·]{2,60})", title)
    return parts[1] if parts and any(plain(outlet).startswith(plain(parts[2]) or "?") for outlet in outlets) else title


def parse_file(data: bytes, seen_at: datetime) -> list[dict]:
    """English news articles of one file. Quote pages, old re-crawled pages, archive pages and unusable links are dropped."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as file:
            raw = file.read(config.GDELT_MAX_UNCOMPRESSED_BYTES + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise MalformedResponse("A GDELT file could not be decompressed.", PROVIDER) from error
    if len(raw) > config.GDELT_MAX_UNCOMPRESSED_BYTES:
        raise MalformedResponse("A GDELT file is larger than expected.", PROVIDER)
    oldest, rows, readable, lines = seen_at - timedelta(hours=config.GDELT_MAX_ARTICLE_AGE_HOURS), [], 0, 0
    for line in raw.decode("utf-8", errors="replace").split("\n"):
        if not line.strip():
            continue
        lines += 1
        try:
            entry = json.loads(line)
            language, url, title = entry["lang"], entry["url"], entry["title"]
        except (ValueError, KeyError, TypeError):
            continue
        readable += 1
        if language != "en" or not isinstance(url, str) or not url.startswith(("https://", "http://")):      # FinBERT reads English only
            continue
        outlet = clean_text(entry.get("outletName")) or clean_text(entry.get("domain"))
        title = clean_text(title)[:500]
        title = _without_outlet(title, outlet, clean_text(entry.get("domain")))
        if len(title) < 15 or _QUOTE_PAGE.search(title):
            continue
        month = _URL_MONTH.search(url)
        if month and (seen_at.year * 12 + seen_at.month) - (int(month[1]) * 12 + int(month[2])) > 1:
            continue
        own_date = pd.to_datetime(entry.get("date"), utc=True, errors="coerce")
        if not pd.isna(own_date) and own_date < oldest:
            continue
        rows.append({"title": title, "summary": clean_text(entry.get("desc"))[:600] or None, "url": url[:2000], "source": outlet[:200] or None, "seen_at": seen_at})
    if lines and not readable:
        raise MalformedResponse("A GDELT file has an unexpected layout.", PROVIDER)
    return rows


def _start_slot(pool: ThreadPoolExecutor, session: requests.Session, slot: str, budget: _Budget) -> list:
    """Start the downloads of one quarter hour that is not in memory yet: [(minute, future)]."""
    if slot in _memory or slot in _missing:
        return []
    minutes = [_slot_time(slot) + timedelta(minutes=offset) for offset in config.GDELT_FILE_OFFSETS]
    return [(minute, pool.submit(_download, session, minute.strftime(_STAMP), budget)) for minute in minutes]


def _finish_slot(slot: str, downloads: list) -> list[dict] | None:
    """Articles of one quarter hour, or None when GDELT published no file for it. Complete or not at all: a partly read slot counts as not searched."""
    if slot in _memory:
        _memory.move_to_end(slot)
        return _memory[slot]
    if slot in _missing:
        return None
    rows, found, start = [], False, _slot_time(slot)
    for minute, download in downloads:
        data = download.result()
        if data is not None:
            found = True
            rows += parse_file(data, minute)
    if not found:
        if store.now_utc() - start > timedelta(hours=2):      # not merely late
            _missing.add(slot)
        return None
    _memory[slot] = rows
    while len(_memory) > config.GDELT_MEMORY_SLOTS:
        _memory.popitem(last=False)
    return rows


# ------------------------------------------------------------------------------------------------ storage
def _store_matches(rows: list[dict], profiles: dict[str, dict]) -> int:
    items = []
    for row in rows:
        links = link_general_news(row["title"], row["summary"] or "", profiles)
        if links:
            # Own ID range ("G…"): the same headline from Alpha Vantage must not be swallowed by a row that the analysis never shows.
            items.append({"news_id": "G" + news_id_for(row["title"], row["source"])[1:], "headline": row["title"], "summary": row["summary"], "source": row["source"],
                          "url": row["url"], "published_at": row["seen_at"], "provider": PROVIDER, "links": links})
    items = list({item["news_id"]: item for item in sorted(items, key=lambda item: item["published_at"], reverse=True)}.values())      # earliest sighting wins
    if items:
        store.upsert_news(items)
        with store.begin() as conn:      # gaps are filled backwards, so an earlier sighting can arrive later
            for item in items:
                conn.execute(update(db.news).where(and_(db.news.c.news_id == item["news_id"], db.news.c.published_at > item["published_at"])).values(published_at=item["published_at"]))
    return len(items)


def _snapshots(since: datetime, instrument_id: str | None = None) -> list[dict]:
    t = db.listing_snapshots
    where = [t.c.source == PROVIDER, t.c.status == "ok", t.c.fetched_at >= since]
    if instrument_id:
        where.append(t.c.note.contains(json.dumps(instrument_id), autoescape=True))
    with db.get_engine().connect() as conn:
        return [json.loads(note) for note in conn.execute(select(t.c.note).where(and_(*where))).scalars()]


def searched_slots(instrument_id: str, days: float = config.GDELT_COVERAGE_DAYS) -> set[str]:
    """Quarter hours of the last `days` that were searched for this instrument."""
    since = store.now_utc() - timedelta(days=days)
    return {note["slot"] for note in _snapshots(since, instrument_id) if _slot_time(note["slot"]) >= since}


def bytes_today() -> int:
    return sum(note.get("bytes", 0) for note in _snapshots(store.now_utc().replace(hour=0, minute=0, second=0, microsecond=0)))


def periods(slots: set[str]) -> list[dict]:
    """Continuous searched periods, oldest first. The files of a quarter hour hold what was seen up to its last file minute."""
    end_offset, out = timedelta(minutes=max(config.GDELT_FILE_OFFSETS)), []
    for moment in sorted(_slot_time(slot) for slot in slots):
        start, end = moment + end_offset - SLOT, moment + end_offset
        if out and out[-1][1] == start:
            out[-1][1] = end
        else:
            out.append([start, end])
    return [{"from": store.iso(start), "to": store.iso(end)} for start, end in out]


def stored_count(instrument_id: str) -> int:
    with db.get_engine().connect() as conn:
        return int(conn.execute(select(func.count()).select_from(db.news_links.join(db.news, db.news.c.news_id == db.news_links.c.news_id))
                                .where(and_(db.news_links.c.instrument_id == instrument_id, db.news.c.provider == PROVIDER))).scalar() or 0)


def stored_items(instrument_id: str) -> tuple[list[dict], str | None]:
    """(items newest first, time before which stored articles were left out or None). Syndicated copies count once, at the first sighting."""
    n, l = db.news, db.news_links
    stmt = (select(n, l.c.entity_match_confidence, l.c.mapping_method).select_from(n.join(l, l.c.news_id == n.c.news_id))
            .where(and_(l.c.instrument_id == instrument_id, n.c.provider == PROVIDER, n.c.published_at >= store.now_utc() - timedelta(days=config.GDELT_COVERAGE_DAYS)))
            .order_by(n.c.published_at.desc()).limit(config.GDELT_MAX_ITEMS))
    with db.get_engine().connect() as conn:
        rows = [dict(row) for row in conn.execute(stmt).mappings()]
    items = [{"news_id": r["news_id"], "headline": r["headline"], "summary": r["summary"], "source": r["source"], "url": r["url"], "published_at": store.iso(r["published_at"]),
              "seen_at": store.iso(r["published_at"]), "published_at_basis": PUBLISHED_AT_BASIS, "provider": PROVIDER, "is_demo": False, "sentiment": None,
              "links": [{"instrument_id": instrument_id, "entity_match_confidence": r["entity_match_confidence"], "mapping_method": r["mapping_method"]}]} for r in rows]
    cut = items[-1]["published_at"] if len(items) == config.GDELT_MAX_ITEMS else None
    return deduplicate(items[::-1])[0][::-1], cut


# ------------------------------------------------------------------------------------------------ search
def refresh(instruments: list[dict], *, hours: float, limits: dict) -> dict:
    """Search the quarter hours of the last `hours` that were not searched yet for these instruments, newest first and within `limits`.
    Never raises for a source failure: `error` holds it, and everything searched before it stays recorded."""
    profiles = {instrument["instrument_id"]: general_profile(instrument) for instrument in instruments if supported(instrument)}
    report = {"slots": 0, "files": 0, "bytes": 0, "matched": 0, "stopped_by": None, "error": None}
    if not profiles:
        return report
    budget = _Budget(**limits)
    if not _download_lock.acquire(timeout=limits["seconds"]):
        return {**report, "stopped_by": "seconds"}
    try:
        done = {iid: searched_slots(iid, days=hours / 24 + 0.1) for iid in profiles}
        wanted = [slot for slot in closed_slots(hours) if any(slot not in done[iid] for iid in profiles)]
        with requests.Session() as session, ThreadPoolExecutor(config.GDELT_CONNECTIONS, thread_name_prefix="gdelt") as pool:
            running: deque = deque()
            while (wanted or running) and not report["stopped_by"]:
                while wanted and len(running) < 2:      # two quarter hours at a time, so that a limit wastes little
                    running.append((wanted[0], _start_slot(pool, session, wanted.pop(0), budget)))
                slot, downloads = running.popleft()
                missing = {iid: profile for iid, profile in profiles.items() if slot not in done[iid]}
                try:
                    rows = _finish_slot(slot, downloads)
                except _BudgetSpent:
                    report["stopped_by"] = budget.spent or "bytes"
                    continue
                except MalformedResponse as error:      # one broken file must not block the older quarter hours
                    logger.warning("GDELT quarter hour %s skipped: %s", slot, error)
                    report["error"] = str(error)
                    continue
                if rows is None:
                    continue
                matched = _store_matches(rows, missing)
                store.record_listing_snapshot(PROVIDER, matched, None, "ok", note=json.dumps({"slot": slot, "bytes": sum(len(download.result() or b"") for _, download in downloads), "instruments": sorted(missing)}))
                report["slots"] += 1
                report["matched"] += matched
    except ProviderError as error:
        logger.warning("GDELT search stopped: %s", error)
        report["error"] = str(error)
    finally:
        _download_lock.release()
    report["files"], report["bytes"] = budget.used_files, budget.used_bytes
    logger.info("news source=%s instruments=%d slots=%d files=%d bytes=%d matched=%d stopped_by=%s", PROVIDER, len(profiles), *(report[k] for k in ("slots", "files", "bytes", "matched", "stopped_by")))
    return report


def refresh_tracked(hours: float = config.GDELT_BACKFILL_HOURS) -> dict:
    """The worker's run: all tracked instruments at once, within the daily download allowance."""
    from ml.jobs.worker import tracked_instruments
    allowance = config.GDELT_DAILY_BYTES - bytes_today()
    if allowance <= 0:
        return {"slots": 0, "stopped_by": "daily_bytes", "error": None}
    instruments = [row for row in map(store.get_instrument, tracked_instruments()) if row]
    return refresh(instruments, hours=hours, limits={**config.GDELT_WORKER_LIMITS, "bytes": min(config.GDELT_WORKER_LIMITS["bytes"], allowance)})


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from ml.data import migrate
    migrate.upgrade()
    hours = min(float(argv[0]), 72.0) if argv else config.GDELT_BACKFILL_HOURS
    while True:
        report = refresh_tracked(hours)
        print(report)
        if report["error"] or not report["slots"] or report["stopped_by"] in {None, "daily_bytes"}:
            return 1 if report["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
