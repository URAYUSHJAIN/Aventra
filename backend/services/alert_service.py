"""Alerts for the API: stored alerts and a bounded server-sent-event stream.

The stream reads the database, so it also works when a separate worker process runs the analyses. Each open stream occupies one web
server thread; therefore at most MAX_STREAMS are open at once, each ends after MAX_SECONDS and the browser reconnects.
"""
from __future__ import annotations

import json
import re
import time
from datetime import timedelta
from threading import Lock

from ml import config
from ml.data import store

POLL_SECONDS = 5
KEEP_ALIVE_SECONDS = 15.0
MAX_SECONDS = 120.0
MAX_STREAMS = 3
# An alert is stamped before its transaction commits, so recent rows are read again. Within one connection they are de-duplicated; after a reconnect an
# alert of the last minute can arrive twice, because the server does not know what the previous connection sent. Clients de-duplicate by alert_id.
OVERLAP = timedelta(seconds=60)
EVENT_ID = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\|(?:AL-[A-Za-z0-9_\-]{1,110})?")      # without an alert: the time of a connection
_open_streams = 0
_lock = Lock()


class StreamBusy(Exception):
    pass


def event_id(alert: dict) -> str:
    return f"{alert['first_seen_at']}|{alert['alert_id']}"


def list_alerts(instrument_id: str | None, limit: int) -> dict:
    include_test = config.synthetic_test_data_enabled()
    latest = store.latest_alert_key(instrument_id, include_test)
    return {"alerts": store.list_alerts(instrument_id, limit, include_test), "latest_event_id": "|".join(latest) if latest else None}


def get_alert(alert_id: str) -> dict | None:
    alert = store.get_alert(alert_id)
    if alert and alert["instrument_id"].startswith("TEST:") and not config.synthetic_test_data_enabled():
        return None
    return alert


def _message(event: str, data: dict, identifier: str | None = None) -> str:
    head = f"id: {identifier}\n" if identifier else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, allow_nan=False)}\n\n"


class AlertStream:
    """Iterable response body. `close()` (called by the server even when the client leaves early) frees the slot."""

    def __init__(self, last_event_id: str | None = None):
        global _open_streams
        with _lock:
            if _open_streams >= MAX_STREAMS:
                raise StreamBusy("Too many open alert streams.")
            _open_streams += 1
        self._released = False
        try:
            self._include_test = config.synthetic_test_data_enabled()
            opened = store.now_utc()
            self._sent: set[str] = set()
            resumed = last_event_id if last_event_id and EVENT_ID.fullmatch(last_event_id) else None
            if resumed is None:      # only alerts newer than the connection
                self._since = opened - OVERLAP
                self._sent = {event_id(a) for a in store.current_alerts_since(self._since, self._include_test)}
                self._cursor = f"{store.iso(opened)}|"
            else:                    # everything the previous connection may have missed, including rows that were stamped earlier but committed later
                self._since = store.utc(resumed.partition("|")[0]) - OVERLAP
                self._sent = {resumed}
                self._cursor = resumed
            self._messages = self._generate()
        except Exception:
            self.close()
            raise

    def __iter__(self):
        return self

    def __next__(self) -> str:
        try:
            return next(self._messages)
        except BaseException:      # finished or failed
            self.close()
            raise

    def close(self) -> None:
        global _open_streams
        with _lock:
            if not self._released:
                self._released = True
                _open_streams -= 1

    def _new_alerts(self) -> list[dict]:
        rows = store.current_alerts_since(self._since, self._include_test)
        found = [a for a in rows if event_id(a) not in self._sent]
        self._sent.update(event_id(a) for a in rows)
        self._since = max(self._since, store.now_utc() - OVERLAP)
        return found

    def _generate(self):
        started = spoke = time.monotonic()
        yield f"retry: 5000\n\n{_message('hello', {'poll_seconds': POLL_SECONDS}, self._cursor)}"
        while time.monotonic() - started < MAX_SECONDS:
            for alert in self._new_alerts():
                self._cursor = max(self._cursor, event_id(alert))      # a late commit must not move the resume position back
                yield _message("alert", alert, self._cursor)
                spoke = time.monotonic()
            if time.monotonic() - spoke >= KEEP_ALIVE_SECONDS:
                yield ": keep-alive\n\n"
                spoke = time.monotonic()
            time.sleep(POLL_SECONDS)
        # Everything up to now has been sent: the next connection resumes here (minus OVERLAP) and does not repeat older alerts.
        yield _message("bye", {"reason": "rotate"}, max(self._cursor, f"{store.iso(store.now_utc())}|"))
