"""GLEIF client: search companies, read one company with its parents and direct children (licence CC0, no key).

Only a name, an ISIN or an LEI is ever sent. Results are normalised, JSON-ready dictionaries. What GLEIF does not say stays None.
"""
from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from ml import config
from ml.providers import http
from ml.providers.base import MalformedResponse, ProviderUnavailable

PROVIDER = "gleif"
LEI_PATTERN = re.compile(r"[0-9A-Z]{18}[0-9]{2}")
ISIN_PATTERN = re.compile(r"[A-Z]{2}[0-9A-Z]{9}[0-9]")
PARENT_KINDS = ("direct", "ultimate")


def is_valid_isin(text: str) -> bool:
    """12 characters with the ISO 6166 check digit (letters as numbers, then the Luhn rule). A company name can look like an ISIN."""
    if not ISIN_PATTERN.fullmatch(text or ""):
        return False
    digits = [int(d) for d in "".join(str(int(char, 36)) for char in text)][::-1]
    return sum(d if i % 2 == 0 else sum(divmod(2 * d, 10)) for i, d in enumerate(digits)) % 10 == 0


def is_valid_lei(text: str) -> bool:
    """20 characters with the ISO 17442 check digits (letters as numbers A=10 … Z=35, the whole number modulo 97 is 1)."""
    return bool(LEI_PATTERN.fullmatch(text or "")) and int("".join(str(int(char, 36)) for char in text)) % 97 == 1


# ------------------------------------------------------------------------------------------------- requests
def _get(endpoint: str, path: str, params: dict | None = None) -> dict | None:
    """JSON document, or None when GLEIF has no such resource."""
    response = http.request(PROVIDER, endpoint, f"{config.GLEIF_BASE_URL}{path}", per_minute=config.GLEIF_REQUESTS_PER_MINUTE, params=params,
                            headers={"User-Agent": config.GLEIF_USER_AGENT, "Accept": "application/vnd.api+json"}, timeout=config.GLEIF_TIMEOUT_SECONDS, retries=1)
    if response.status_code == 404:
        return None
    if not response.ok:
        raise ProviderUnavailable(f"GLEIF returned HTTP {response.status_code}.", PROVIDER, reason="http_error")
    body = http.json_or_raise(response, PROVIDER)
    if not isinstance(body, dict) or "data" not in body:
        raise MalformedResponse("GLEIF returned an unexpected document.", PROVIDER)
    return body


def _pages(endpoint: str, path: str) -> tuple[list[dict], int]:
    """(items up to COMPANY_MAX_CHILDREN, number of items GLEIF has)."""
    items, page, total = [], 1, 0
    while True:
        body = _get(endpoint, path, {"page[size]": config.GLEIF_PAGE_SIZE, "page[number]": page})
        if body is None:
            return items, total
        items += body["data"]
        pagination = (body.get("meta") or {}).get("pagination") or {}
        total = pagination.get("total") or len(items)
        if page >= (pagination.get("lastPage") or 1) or len(items) >= config.COMPANY_MAX_CHILDREN:
            return items, total
        page += 1


# ------------------------------------------------------------------------------------------------- parsing
def data_date(body: dict | None) -> str | None:
    return (((body or {}).get("meta") or {}).get("goldenCopy") or {}).get("publishDate")


def _is_latin(text: str) -> bool:
    return all("LATIN" in unicodedata.name(char, "") for char in text if char.isalpha())


def _readable_name(entity: dict) -> dict | None:
    """English or transliterated name, only when the legal name is written in another script. Never made up here."""
    if _is_latin((entity.get("legalName") or {}).get("name") or ""):
        return None
    transliterated = entity.get("transliteratedOtherNames") or []
    other = [n for n in entity.get("otherNames") or [] if n.get("type") != "PREVIOUS_LEGAL_NAME"]
    options = [(n, "transliterated") for n in transliterated if str(n.get("type")).startswith("PREFERRED")]
    options += [(n, "other_language") for n in other if n.get("language") == "en"]
    options += [(n, "transliterated") for n in transliterated] + [(n, "other_language") for n in other]
    for item, kind in options:
        if item.get("name") and _is_latin(item["name"]):
            return {"name": item["name"], "kind": kind}
    return None


def parse_company(record: dict) -> dict:
    try:
        attributes = record["attributes"]
        entity, registration = attributes["entity"], attributes.get("registration") or {}
        address = entity.get("legalAddress") or {}
        return {
            "lei": attributes["lei"], "legal_name": entity["legalName"]["name"], "readable_name": _readable_name(entity),
            "country": address.get("country") or (entity.get("jurisdiction") or "")[:2] or None, "jurisdiction": entity.get("jurisdiction"),
            "city": address.get("city"), "status": entity.get("status"), "category": entity.get("category"),
            "lei_status": registration.get("status"), "last_update": registration.get("lastUpdateDate"),
            "record_url": config.GLEIF_RECORD_URL.format(lei=attributes["lei"]),
        }
    except (KeyError, TypeError) as error:
        raise MalformedResponse("GLEIF returned an incomplete company record.", PROVIDER) from error


def _day(stamp: str | None) -> str | None:
    """Date of a period limit. Some issuers send their local midnight in UTC (1 April in India = 31 March 18:30Z), so the nearest midnight counts."""
    if not stamp:
        return None
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        end_of_day = (at.hour, at.minute) == (23, 59)      # already the last minute of the right day
        return (at if end_of_day else at + timedelta(hours=12)).date().isoformat()
    except ValueError as error:
        raise MalformedResponse("GLEIF returned an unreadable date.", PROVIDER) from error


def parse_relation(record: dict) -> dict:
    """How the start company belongs to the end company: its accounts are consolidated there."""
    try:
        attributes = record["attributes"]
        relation, registration = attributes["relationship"], attributes.get("registration") or {}
        period = max((p for p in relation.get("periods") or [] if p.get("type") == "ACCOUNTING_PERIOD"), key=lambda p: p.get("endDate") or "", default={})
        return {
            "child_lei": relation["startNode"]["id"], "parent_lei": relation["endNode"]["id"], "type": relation.get("type"), "status": relation.get("status"),
            "period_start": _day(period.get("startDate")), "period_end": _day(period.get("endDate")), "last_update": registration.get("lastUpdateDate"),
            "corroboration": registration.get("corroborationLevel"), "documents": registration.get("corroborationDocuments"), "record_status": registration.get("status"),
        }
    except (KeyError, TypeError) as error:
        raise MalformedResponse("GLEIF returned an incomplete relationship record.", PROVIDER) from error


# ------------------------------------------------------------------------------------------------- reads
def search(name: str) -> dict:
    """Companies whose legal name contains the words. `total` is what GLEIF has, `companies` the first page."""
    body = _get("search", "/lei-records", {"filter[entity.legalName]": name, "page[size]": config.GLEIF_PAGE_SIZE})
    return _company_list(body)


def by_isin(isin: str) -> dict:
    return _company_list(_get("isin", "/lei-records", {"filter[isin]": isin}))


def by_lei(lei: str) -> dict:
    body = _get("record", f"/lei-records/{lei}")
    return {"companies": [parse_company(body["data"])] if body else [], "total": 1 if body else 0, "data_date": data_date(body)}


def _company_list(body: dict | None) -> dict:
    companies = [parse_company(item) for item in (body or {}).get("data") or []]
    total = (((body or {}).get("meta") or {}).get("pagination") or {}).get("total")
    return {"companies": companies, "total": len(companies) if total is None else total, "data_date": data_date(body)}


def _parent(lei: str, kind: str, record: dict) -> dict:
    """`known` with the company, `exception` with the reason the company gave, or `not_reported`."""
    links = ((record.get("relationships") or {}).get(f"{kind}-parent") or {}).get("links") or {}
    if "reporting-exception" in links:
        body = _get("exception", f"/lei-records/{lei}/{kind}-parent-reporting-exception")
        reason = ((body or {}).get("data") or {}).get("attributes", {}).get("reason")
        return {"status": "exception", "reason": reason, "company": None, "relation": None}
    if "lei-record" in links or "related" in links:
        body = _get("parent", f"/lei-records/{lei}/{kind}-parent")
        if body:
            relation = _get("relation", f"/lei-records/{lei}/{kind}-parent-relationship")
            return {"status": "known", "reason": None, "company": parse_company(body["data"]), "relation": parse_relation(relation["data"]) if relation else None}
    return {"status": "not_reported", "reason": None, "company": None, "relation": None}


def family(lei: str) -> dict | None:
    """The company, its parents and its direct children with their relationship records; None for an unknown LEI.

    All parts are needed: if one request fails the error is raised, so half a family is never stored as a complete one."""
    body = _get("record", f"/lei-records/{lei}")
    if body is None:
        return None
    record, path = body["data"], f"/lei-records/{lei}"
    with ThreadPoolExecutor(max_workers=config.GLEIF_CONNECTIONS) as pool:
        parents = {kind: pool.submit(_parent, lei, kind, record) for kind in PARENT_KINDS}
        children = pool.submit(_pages, "children", f"{path}/direct-children")
        relations = pool.submit(_pages, "relations", f"{path}/direct-child-relationships")
        ultimate = pool.submit(_get, "ultimate", f"{path}/ultimate-children", {"page[size]": 1})
        isins = pool.submit(_get, "isins", f"{path}/isins", {"page[size]": config.GLEIF_ISIN_PAGE_SIZE})
        by_child = {r["child_lei"]: r for r in map(parse_relation, relations.result()[0])}
        items, total = children.result()
        ultimate_body = ultimate.result()
        companies = [{**company, "relation": by_child.get(company["lei"])} for company in map(parse_company, items[:config.COMPANY_MAX_CHILDREN])]
        return {
            "company": parse_company(record), "parents": {kind: job.result() for kind, job in parents.items()}, "children": companies,
            "direct_children_total": total,
            "ultimate_children_total": ((ultimate_body.get("meta") or {}).get("pagination") or {}).get("total") if ultimate_body else 0,
            "isins": [i["attributes"]["isin"] for i in (isins.result() or {}).get("data") or []], "data_date": data_date(body),
        }
