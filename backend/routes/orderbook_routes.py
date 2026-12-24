"""Order-book endpoints: short Level 2 captures of an instrument's own venue (docs/14_API_SPECIFICATION.md)."""
from flask import Blueprint, request

from backend.services import orderbook_service as svc
from backend.utils.responses import ApiError, fail, ok, require_instrument_id
from ml import config
from ml.orderbook.monitor import CaptureRefused, Unsupported

orderbook_api = Blueprint("orderbook", __name__)


def _seconds() -> int:
    if not request.get_data():
        return config.ORDERBOOK_DEFAULT_SECONDS
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError("The request body must be a JSON object such as {\"seconds\": 30}.", 400)
    seconds = body.get("seconds", config.ORDERBOOK_DEFAULT_SECONDS)
    if isinstance(seconds, bool) or not isinstance(seconds, int) or not config.ORDERBOOK_MIN_SECONDS <= seconds <= config.ORDERBOOK_MAX_SECONDS:
        raise ApiError(f"'seconds' must be a whole number from {config.ORDERBOOK_MIN_SECONDS} to {config.ORDERBOOK_MAX_SECONDS}.", 400)
    return seconds


@orderbook_api.get("/orderbook/<instrument_id>")
def overview(instrument_id: str):
    return ok(svc.overview(require_instrument_id(instrument_id)))


@orderbook_api.post("/orderbook/<instrument_id>/captures")
def start_capture(instrument_id: str):
    """202 with the new capture, or with the one already running for this instrument. Poll GET /api/orderbook/captures/<id>."""
    iid, seconds = require_instrument_id(instrument_id), _seconds()
    try:
        return ok(svc.start(iid, seconds), 202)
    except Unsupported as error:
        raise ApiError(str(error), 422, "ORDERBOOK_UNSUPPORTED") from error
    except CaptureRefused as error:
        return fail(str(error), 429, error.code, retry_after=error.retry_after)


@orderbook_api.get("/orderbook/captures/<capture_id>")
def capture(capture_id: str):
    found = svc.capture(capture_id)
    if found is None:
        raise ApiError("Capture not found. Captures are kept in memory and are lost when the server restarts.", 404, "NOT_FOUND")
    return ok(found)
