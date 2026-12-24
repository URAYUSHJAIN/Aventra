"""Company families: GLEIF answers (cached) joined with the Instrument Master."""
from __future__ import annotations

from collections import Counter

from ml import config
from ml.companies import cache, gleif, matching
from ml.data import store

NOT_IN_SOURCE = {"status": "unavailable", "reason": "not_in_source"}
LIMITS = [
    "Only companies with a Legal Entity Identifier (LEI) that report their accounting parent are listed, so the list may be incomplete.",
    "Associates and joint ventures are not included.",
    "Ownership percentages are not published by this source.",
    "Revenue, profit and other financial figures are not published by this source.",
]


class CompanyNotFound(LookupError):
    pass


class InstrumentNotFound(LookupError):
    pass


def _source(answer: dict) -> dict:
    return {
        "provider": gleif.PROVIDER, "name": "Global Legal Entity Identifier Foundation (GLEIF)", "url": "https://www.gleif.org/",
        "licence": "CC0 1.0", "licence_url": config.GLEIF_LICENCE_URL, "data_date": answer["payload"].get("data_date"),
        "fetched_at": answer["fetched_at"], "stale": answer["stale"], "stale_reason": answer["stale_reason"], "limits": LIMITS,
    }


def _linked(company: dict, links: dict) -> dict:
    return {**company, **(links.get(company["lei"]) or {"instrument_id": None, "matched_by": None})}


def _match_rank(company: dict, query: str) -> int:
    """0 the same name, 1 the same name without its legal form, 2 starts with it, 3 contains it as words, 4 other."""
    key, wanted, core = matching.name_key(company["legal_name"]), matching.name_key(query), matching.core_name(query)
    if not wanted:
        return 0 if company["legal_name"].casefold() == query.casefold() else 4
    if key == wanted:
        return 0
    if matching.core_name(company["legal_name"]) == core:
        return 1
    return 2 if f"{key} ".startswith(f"{core} ") else 3 if f" {core} " in f" {key} " else 4


def search(query: str) -> dict:
    """Companies by name, ISIN or LEI. Exact names first; similar names stay in the list so that the user chooses."""
    code = query.upper().replace(" ", "")
    if gleif.is_valid_lei(code):
        kind, answer = "lei", cache.cached(f"lei:{code}", lambda: gleif.by_lei(code))
    elif gleif.ISIN_PATTERN.fullmatch(code):
        kind, answer = "isin", cache.cached(f"isin:{code}", lambda: gleif.by_isin(code))
    else:
        kind, answer = "name", cache.cached(f"search:{query.casefold()}", lambda: gleif.search(query))
    companies = answer["payload"]["companies"]
    links = matching.link(companies, {c["lei"]: [code] for c in companies} if kind == "isin" else None)
    items = [{**_linked(c, links), "exact": kind != "name" or _match_rank(c, query) <= 1} for c in companies]
    if kind == "name":       # stable: GLEIF's order decides the rest
        items.sort(key=lambda c: (_match_rank(c, query), c["status"] != "ACTIVE", c["instrument_id"] is None, c["lei_status"] != "ISSUED"))
    return {"query": query, "searched_by": kind, "items": items[:config.COMPANY_SEARCH_RESULTS], "total": answer["payload"]["total"], "source": _source(answer)}


def family(lei: str) -> dict:
    answer = cache.cached(f"family:{lei}", lambda: gleif.family(lei))
    if answer is None:
        raise CompanyNotFound(f"GLEIF has no company with the LEI {lei}.")
    data = answer["payload"]
    parents, children, isins = data["parents"], data["children"], data["isins"]
    everyone = [data["company"], *(p["company"] for p in parents.values() if p["company"]), *children]
    links = matching.link(everyone, {lei: isins})
    children = [_linked(c, links) for c in children]
    children.sort(key=lambda c: (c["instrument_id"] is None, (c["readable_name"] or {}).get("name", c["legal_name"]).casefold()))
    return {
        "company": _linked(data["company"], links),
        "parents": {kind: {**p, "company": _linked(p["company"], links) if p["company"] else None} for kind, p in parents.items()},
        "children": children,
        "counts": {"direct_children": data["direct_children_total"], "direct_children_returned": len(children), "ultimate_children": data["ultimate_children_total"],
                   "by_country": dict(Counter(c["country"] or "unknown" for c in children).most_common())},
        "truncated": data["direct_children_total"] > len(children), "max_children": config.COMPANY_MAX_CHILDREN,
        "financials": NOT_IN_SOURCE, "ownership_percentages": NOT_IN_SOURCE, "source": _source(answer),
    }


def by_instrument(instrument_id: str) -> dict:
    """The company behind a listed share: by ISIN, then by its exact legal name in the same country. Anything less certain is 'not found'."""
    instrument = store.get_instrument(instrument_id)
    if instrument is None:
        raise InstrumentNotFound(f"{instrument_id} is not in the Instrument Master.")
    if instrument["asset_class"] != "equity":
        raise CompanyNotFound(f"{instrument['name']} is not a company share, so it has no company family.")
    isin = (instrument["isin"] or "").upper()
    if gleif.ISIN_PATTERN.fullmatch(isin):
        answer = cache.cached(f"isin:{isin}", lambda: gleif.by_isin(isin))
        if len(answer["payload"]["companies"]) == 1:
            return _found(instrument, answer, answer["payload"]["companies"][0], "isin")
    # Many Indian ISINs are not mapped by GLEIF, so an instrument whose ISIN gives no answer is also tried by name.
    core, key = matching.core_name(instrument["name"]), matching.name_key(instrument["name"])
    if len(key) >= matching.MIN_KEY_LENGTH and instrument["country"]:
        answer = cache.cached(f"search:{core}", lambda: gleif.search(core))
        same = [c for c in answer["payload"]["companies"] if matching.name_key(c["legal_name"]) == key and c["country"] == instrument["country"] and c["status"] == "ACTIVE"]
        if len(same) == 1:
            return _found(instrument, answer, same[0], "name")
    raise CompanyNotFound(f"No company in the GLEIF register could be matched safely to {instrument['name']}.")


def _found(instrument: dict, answer: dict, company: dict, matched_by: str) -> dict:
    return {"instrument_id": instrument["instrument_id"], "lei": company["lei"], "matched_by": matched_by,
            "company": {**company, "instrument_id": instrument["instrument_id"], "matched_by": matched_by}, "source": _source(answer)}
