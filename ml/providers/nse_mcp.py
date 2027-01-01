"""NSE — National Stock Exchange of India, through its official MCP service (Model Context Protocol, no key).

Terms (MCP disclaimer and NSE Terms of Use, read 2027-01-01; docs/06 §NSE): information only, no redistribution or commercial
use, no permission to train or fine-tune models or algorithms, no storage or display without written permission. Therefore:

- off by default (AVENTRA_NSE_MCP=1) and never available with a separate worker, so a deployed stack cannot serve this data;
- prices and results stay in the memory of the running process (config.UNSTORED_PROVIDERS; ml/data/store.py refuses them);
- no model is fitted on them (config.UNTRAINED_PROVIDERS);
- data is requested for the instrument a user opens, never for a list on a schedule.

This is the MCP service only. NSE's website is still never scraped (AGENTS.md C22, C28).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import quote

import pandas as pd

from ml import config
from ml.data.calendars import session_open_utc
from ml.data.corporate_actions import adjust_for_actions
from ml.providers import http
from ml.providers.base import InstrumentNotSupported, MalformedResponse, Provider, ProviderCapability, ProviderError, ProviderUnavailable, Series

logger = logging.getLogger(__name__)
ENDPOINT = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
PROTOCOL_VERSION = "2025-06-18"
# Read-only tools. The server also lists maintenance tools (for example force_gc, which acts on NSE's own server); they can never be called from here.
ALLOWED_TOOLS = frozenset({"get_stock_history", "get_index_history", "get_corporate_actions"})
NO_DATA = re.compile(r"not found|no data|no index data", re.IGNORECASE)
STOCK_CHUNK_MONTHS, INDEX_CHUNK_MONTHS = 3, 12      # most months NSE returns per call
PARALLEL_CALLS = 4
RAW_KEEP_SECONDS, RAW_KEEP_SYMBOLS = 24 * 60 * 60, 60
NOTES = ["Source: NSE's official MCP service, for information only. This data is kept in memory and is not stored.",
         "Detectors that learn from data (Isolation Forest, autoencoder, covariance distance, behaviour map) are switched off for it, because NSE's terms do not allow training."]


class McpClient:
    """The few JSON-RPC calls Aventra needs, over the shared HTTP layer (rate limit, retries, circuit breaker, call log)."""

    def __init__(self, provider: str, url: str, per_minute: float):
        self.provider, self.url, self.per_minute = provider, url, per_minute
        self._session: str | None = None
        self._ready = False
        self._lock = threading.Lock()

    def _post(self, body: dict, label: str):
        headers = {"User-Agent": "mcp-client/1.0", "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self._ready:
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        return http.request(self.provider, label, self.url, per_minute=self.per_minute, method="POST", headers=headers, json_body=body, timeout=30)

    def _connect(self) -> None:
        with self._lock:
            if self._ready:
                return
            response = self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                   "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": {"name": "mcp-client", "version": "1.0"}}}, "mcp-initialize")
            if not response.ok:
                raise ProviderUnavailable(f"NSE's MCP service refused the connection (HTTP {response.status_code}).", self.provider, reason="http_error")
            self._message(response)
            self._session, self._ready = response.headers.get("Mcp-Session-Id"), True
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, "mcp-initialized")

    def _message(self, response) -> dict:
        """One JSON-RPC message from a JSON or an event-stream response."""
        text = response.content.decode("utf-8", "replace")
        if "event-stream" in response.headers.get("Content-Type", ""):
            events = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
            text = events[-1] if events else ""
        try:
            message = json.loads(text)
        except ValueError as error:
            raise MalformedResponse("NSE's MCP service returned an unreadable answer.", self.provider) from error
        if not isinstance(message, dict) or "error" in message:
            raise ProviderError("NSE's MCP service reported an error.", self.provider)
        return message

    def call(self, tool: str, arguments: dict) -> dict:
        """The JSON object a tool returns. An `error` field inside it is left to the caller."""
        if tool not in ALLOWED_TOOLS:
            raise ValueError(f"Tool {tool} is not allowed.")
        body = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        for attempt in range(2):
            self._connect()
            response = self._post(body, f"mcp-{tool}")
            if response.ok:
                break
            with self._lock:      # an expired session answers 400 or 404: connect once more
                self._session, self._ready = None, False
        else:
            raise ProviderUnavailable(f"NSE's MCP service returned HTTP {response.status_code}.", self.provider, reason="http_error")
        content = (self._message(response).get("result") or {}).get("content") or []
        try:
            payload = json.loads("".join(part.get("text", "") for part in content))
        except ValueError as error:
            raise MalformedResponse(f"NSE's tool {tool} returned no JSON.", self.provider) from error
        if not isinstance(payload, dict):
            raise MalformedResponse(f"NSE's tool {tool} returned an unexpected shape.", self.provider)
        return payload


_raw: dict[str, tuple[float, pd.DataFrame]] = {}      # unadjusted rows, so that a refresh only asks for the newest months
_raw_lock = threading.Lock()
_client: McpClient | None = None


def reset_state() -> None:
    """Tests only."""
    global _client
    with _raw_lock:
        _raw.clear()
        _client = None


def _held(key: str) -> pd.DataFrame | None:
    with _raw_lock:
        hit = _raw.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < RAW_KEEP_SECONDS else None


def _hold(key: str, frame: pd.DataFrame, complete: bool) -> None:
    with _raw_lock:
        since = time.monotonic() if complete or key not in _raw else _raw[key][0]
        _raw.pop(key, None)
        _raw[key] = (since, frame)
        while len(_raw) > RAW_KEEP_SYMBOLS:
            _raw.pop(next(iter(_raw)))


class NseMcpProvider(Provider):
    name = "nse_mcp"
    capability = ProviderCapability(
        asset_classes=("equity", "etf", "index"), exchanges=("XNSE", "NSE_INDEX"), fields=("open", "high", "low", "close", "volume"),
        max_history_days=config.NSE_HISTORY_MONTHS * 31, rate_limit_per_minute=120,
        terms="INFORMATION ONLY: no redistribution, commercial use, model training or storage without NSE's written permission (docs/06).",
        notes="Official MCP service, no key. Local use only; off by default. Unadjusted prices, corrected here with NSE's corporate actions.",
    )

    def available(self):
        return (True, None) if config.nse_mcp_enabled() else (False, "switched_off")      # switched off, it is not registered at all

    def derive_symbol(self, instrument: dict) -> str | None:
        """NSE's own ticker, or the index name as NSE spells it."""
        value = instrument.get("name") if instrument.get("asset_class") == "index" else instrument.get("symbol")
        return (value or "").strip() or None

    def _tool(self, tool: str, arguments: dict) -> dict:
        global _client
        with _raw_lock:
            _client = _client or McpClient(self.name, ENDPOINT, self.capability.rate_limit_per_minute)
        return _client.call(tool, arguments)

    def _chunk(self, tool: str, arguments: dict) -> list[dict]:
        payload = self._tool(tool, arguments)
        if payload.get("error"):
            if NO_DATA.search(str(payload["error"])):
                return []
            raise ProviderError("NSE could not answer the history request.", self.name)
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise MalformedResponse("NSE's price history has an unexpected shape.", self.name)
        return rows

    def _rows(self, tool: str, key: str, symbol: str, chunk_months: int, months: int) -> list[dict]:
        """`months` of history as parallel requests. Neighbouring requests share one day, so no session can fall between them."""
        ends = [pd.Timestamp(date.today()) - pd.DateOffset(months=offset) for offset in range(0, months, chunk_months)]
        with ThreadPoolExecutor(max_workers=PARALLEL_CALLS) as pool:
            chunks = list(pool.map(lambda end: self._chunk(tool, {key: symbol, "months": chunk_months, "endDate": end.strftime("%Y-%m-%d")}), ends))
        filled = [i for i, rows in enumerate(chunks) if rows]
        if not filled:
            raise InstrumentNotSupported("NSE has no price history for this instrument.", self.name)
        if filled != list(range(filled[0], filled[-1] + 1)):      # a hole would look like one large price move
            raise MalformedResponse("NSE's price history is incomplete.", self.name)
        return [row for rows in chunks for row in rows]

    def _raw_history(self, symbol: str, index: bool) -> pd.DataFrame:
        tool, key, chunk = ("get_index_history", "indexName", INDEX_CHUNK_MONTHS) if index else ("get_stock_history", "symbol", STOCK_CHUNK_MONTHS)
        held = _held(f"{tool}:{symbol}")
        recent = held is not None and held["date"].iloc[-1] >= pd.Timestamp(date.today()) - pd.DateOffset(days=60)
        rows = self._rows(tool, key, symbol, chunk, chunk if recent else config.NSE_HISTORY_MONTHS)
        try:
            frame = pd.DataFrame([{"date": pd.Timestamp(r["date"]), **{c: pd.to_numeric(r.get(c), errors="coerce") for c in ("open", "high", "low", "close", "volume")}} for r in rows])
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise MalformedResponse("NSE's price rows could not be read.", self.name) from error
        if recent:
            frame = pd.concat([held, frame], ignore_index=True)
        # A stock can have several series on one day (for example a block-deal series): the most traded one is the market price.
        frame = frame.sort_values(["date", "volume"], na_position="first", kind="stable").drop_duplicates("date", keep="last").reset_index(drop=True)
        _hold(f"{tool}:{symbol}", frame, complete=not recent)
        return frame

    def _actions(self, symbol: str, first: pd.Timestamp) -> tuple[str, list[dict]]:
        """(status, actions). A failed look-up is never read as "no corporate actions"."""
        try:
            # This tool wants the symbol URL-encoded (M%26M); for a plain "M&M" it answers "0 actions" instead of an error.
            payload = self._tool("get_corporate_actions", {"symbol": quote(symbol, safe=""), "fromDate": first.strftime("%Y-%m-%d"), "toDate": date.today().isoformat()})
        except ProviderError:
            return "unavailable", []
        if payload.get("error") or not isinstance(payload.get("actions"), list):
            return "unavailable", []
        return ("incomplete" if payload.get("warning") else "ok"), payload["actions"]

    def history(self, instrument: dict, provider_symbol: str, start=None) -> Series:
        """Always the whole window: nothing is stored, so there is no earlier part to extend."""
        self.require_available()
        index = instrument.get("asset_class") == "index"
        frame = self._raw_history(provider_symbol, index)
        notes, actions = list(NOTES), {"status": "not_applicable", "items": []}
        if not index:
            status, listed = self._actions(provider_symbol, frame["date"].iloc[0])
            frame, items = adjust_for_actions(frame, listed)
            actions = {"status": status, "items": items}
            if status != "ok":
                notes.append("NSE's corporate actions could not be checked completely, so a bonus issue or split may still look like a price fall.")
        calendar = instrument.get("calendar_code")
        frame = frame.assign(timestamp=[session_open_utc(day, calendar) for day in frame["date"]]).drop(columns="date")
        return Series(frame, self.name, provider_symbol, instrument.get("currency") or "INR", instrument.get("timezone"),
                      adjusted=any(a["treatment"] in {"adjusted", "estimated"} for a in actions["items"]),
                      meta={"endpoint": "mcp bhavcopy/cm", "notes": notes, "corporate_actions": actions})
