"""Links between GLEIF companies and the Instrument Master. A link is made only when it is safe: same ISIN, or the same
legal name in the same country. Similar names are never linked."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from sqlalchemy import select

from ml import config
from ml.data import db
from ml.instruments.master import normalise

# Spelling variants of the same legal form. The form itself stays part of the name: "X Limited" is not "X Private Limited".
_FORMS = {"ltd": "limited", "pvt": "private", "corp": "corporation", "inc": "incorporated", "co": "company", "&": "and"}
_FORM_WORDS = {"limited", "private", "corporation", "incorporated", "company", "plc", "llc"}
MIN_KEY_LENGTH = 3


def name_key(name: str | None) -> str:
    """'Reliance Industries Ltd.' and 'RELIANCE INDUSTRIES LIMITED' → 'reliance industries limited'. Empty for names in other scripts."""
    if re.search(r"[^\W\d_]", re.sub(r"[A-Za-z]", "", name or "")):
        return ""       # normalise() would drop the other letters and could make different names equal
    return " ".join(_FORMS.get(word, word) for word in normalise((name or "").replace("&", " & ")).split())


def core_name(name: str | None) -> str:
    """The name key without the legal form at its end, for searching and ranking (never for linking)."""
    words = name_key(name).split()
    while len(words) > 1 and words[-1] in _FORM_WORDS:
        words.pop()
    return " ".join(words)


def _single(rows: list) -> str | None:
    """One instrument for these rows, or None when they may be different securities. Listings of one ISIN are the same security."""
    if len(rows) > 1 and (len({r.isin for r in rows}) != 1 or not rows[0].isin):
        return None
    order = {exchange: at for at, exchange in enumerate(config.COMPANY_EXCHANGE_ORDER)}
    return min(rows, key=lambda r: (order.get(r.exchange, len(order)), r.instrument_id)).instrument_id if rows else None


def link(companies: list[dict], isins: dict[str, list[str]] | None = None) -> dict[str, dict]:
    """{lei: {instrument_id, matched_by}} for the companies that can be linked safely. `isins`: known ISINs per LEI."""
    i = db.instruments
    listed = select(i.c.instrument_id, i.c.name, i.c.country, i.c.exchange, i.c.isin).where(i.c.asset_class == "equity", i.c.status.in_(["listed", "resolved"]))
    countries = {c["country"] for c in companies if c.get("country")}
    wanted = {isin for values in (isins or {}).values() for isin in values}
    names, codes = defaultdict(list), defaultdict(list)
    with db.get_engine().connect() as conn:
        if wanted:
            for row in conn.execute(listed.where(i.c.isin.in_(sorted(wanted)))):
                codes[row.isin].append(row)
        if countries:
            for row in conn.execute(listed.where(i.c.country.in_(sorted(countries)))):
                names[(row.country, name_key(row.name))].append(row)
    # A dissolved company, or one of two companies with the same name, must not get another company's share.
    namesakes = Counter((c.get("country"), name_key(c["legal_name"])) for c in {c["lei"]: c for c in companies}.values())
    links = {}
    for company in companies:
        by_isin = _single([row for isin in (isins or {}).get(company["lei"], []) for row in codes[isin]])
        key = name_key(company["legal_name"])
        clear = len(key) >= MIN_KEY_LENGTH and company.get("status") == "ACTIVE" and namesakes[(company.get("country"), key)] == 1
        by_name = _single(names.get((company.get("country"), key), [])) if clear else None
        if by_isin or by_name:
            links[company["lei"]] = {"instrument_id": by_isin or by_name, "matched_by": "isin" if by_isin else "name"}
    return links
