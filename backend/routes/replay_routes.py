"""Stored replays of the documented events (docs/14_API_SPECIFICATION.md)."""
from flask import Blueprint

from backend.services import replay_service as svc
from backend.utils.responses import ApiError, fail, ok

replay_api = Blueprint("replay", __name__)


@replay_api.errorhandler(svc.ReplaysUnavailable)
def replays_unavailable(error):
    return fail(str(error), 503, "REPLAYS_UNAVAILABLE")


@replay_api.get("/event-replays")
def event_replays():
    return ok(svc.list_replays())


@replay_api.get("/event-replays/<event_id>")
def event_replay(event_id: str):
    replay = svc.get_replay(event_id)
    if replay is None:
        raise ApiError("No replay exists for this event.", 404, "NOT_FOUND")
    return ok(replay)
