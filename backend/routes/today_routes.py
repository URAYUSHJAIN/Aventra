"""Ranking of the newest stored analyses and the comparison within an asset class (docs/14_API_SPECIFICATION.md)."""
import re
from datetime import date

from flask import Blueprint, request

from backend.services import today_service as svc
from backend.utils.responses import ApiError, ok, require_instrument_id
from ml.pipelines.intelligence import resolve_instrument

today_api = Blueprint("today", __name__)


@today_api.get("/today")
def today():
    return ok(svc.today())


@today_api.get("/today/peers/<instrument_id>")
def today_peers(instrument_id: str):
    return ok(svc.peers(resolve_instrument(require_instrument_id(instrument_id))["instrument_id"], _day(request.args.get("day"))))


def _day(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return date.fromisoformat(raw).isoformat()
    except ValueError:
        pass
    raise ApiError("The day must be a date such as 2026-12-23.", 400, "INVALID_DAY")
