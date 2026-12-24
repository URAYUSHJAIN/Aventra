"""Stored event replays (data/reference/event_replays.json, written offline by ml/evaluation/event_replay.py). Nothing is computed here."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ml import config


class ReplaysUnavailable(Exception):
    pass


@lru_cache(maxsize=2)
def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _replays() -> dict:
    try:
        return _read(config.REFERENCE_DIR / "event_replays.json")
    except (OSError, ValueError) as error:
        raise ReplaysUnavailable("The stored event replays could not be read on this server.") from error


def list_replays() -> dict:
    """Everything except the days of each event."""
    data = _replays()
    return {**data, "events": [{k: v for k, v in event.items() if k != "days"} for event in data["events"]]}


def get_replay(event_id: str) -> dict | None:
    return next((event for event in _replays()["events"] if event["id"] == event_id), None)
