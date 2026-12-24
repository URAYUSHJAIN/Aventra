"""Alert endpoints of the adaptive layer (docs/14_API_SPECIFICATION.md)."""
from flask import Blueprint, Response, request

from backend.services import alert_service as svc
from backend.utils.responses import ApiError, int_arg, ok, require_instrument_id

alert_api = Blueprint("alerts", __name__)


@alert_api.get("/alerts")
def alerts():
    raw = request.args.get("instrument")
    return ok(svc.list_alerts(require_instrument_id(raw) if raw else None, int_arg(request.args.get("limit"), 20, 1, 100)))


@alert_api.get("/alerts/stream")
def alert_stream():
    try:
        body = svc.AlertStream(request.headers.get("Last-Event-ID"))
    except svc.StreamBusy as error:
        raise ApiError("All live alert connections are in use. Alerts can still be read from /api/alerts.", 503, "STREAM_BUSY") from error
    return Response(body, mimetype="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@alert_api.get("/alerts/<alert_id>")
def alert_detail(alert_id: str):
    alert = svc.get_alert(alert_id)
    if alert is None:
        raise ApiError("Alert not found.", 404, "NOT_FOUND")
    return ok(alert)
