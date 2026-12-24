"""Market calendars per instrument (exchange_calendars for exchanges; explicit rules for 24/7 and 24/5 markets).

Session bounds are used to stamp daily bars and to align news with sessions. Historical session sets always
come from the provider's observed bars (Phase 0: XBOM, used as the NSE proxy, differs from NSE on Muhurat
sessions); the calendar is only used for timing and for "is the session still in progress".
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta, timezone
from functools import lru_cache

import pandas as pd

logger = logging.getLogger(__name__)
# Fallback local session hours when exchange_calendars cannot answer (e.g. dates outside its range).
FALLBACK_HOURS = {"XBOM": ("Asia/Kolkata", (9, 15), (15, 30)), "XNYS": ("America/New_York", (9, 30), (16, 0))}
ROUND_THE_CLOCK = {"24/7", "24/5"}


@lru_cache(maxsize=16)
def _calendar(code: str):
    try:
        import exchange_calendars as xcals
        return xcals.get_calendar(code)
    except Exception:   # library missing or unknown code: fall back to fixed hours
        logger.warning("exchange_calendars unavailable for %s; using fixed session hours", code)
        return None


def session_bounds(trading_date, calendar_code: str | None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """UTC (open, close) of the session on a local trading date."""
    day = pd.Timestamp(trading_date).date()
    if not calendar_code or calendar_code in ROUND_THE_CLOCK:
        start = pd.Timestamp(datetime.combine(day, time(0, 0)), tz="UTC")
        return start, start + pd.Timedelta(days=1)
    cal = _calendar(calendar_code)
    if cal is not None:
        try:
            label = pd.Timestamp(day)
            if cal.is_session(label):
                return pd.Timestamp(cal.session_open(label)).tz_convert("UTC"), pd.Timestamp(cal.session_close(label)).tz_convert("UTC")
        except Exception:
            pass
    tz, open_hm, close_hm = FALLBACK_HOURS.get(calendar_code, ("UTC", (0, 0), (23, 59)))
    open_local = pd.Timestamp(datetime.combine(day, time(*open_hm))).tz_localize(tz)
    close_local = pd.Timestamp(datetime.combine(day, time(*close_hm))).tz_localize(tz)
    return open_local.tz_convert("UTC"), close_local.tz_convert("UTC")


def session_open_utc(trading_date, calendar_code: str | None) -> pd.Timestamp:
    return session_bounds(trading_date, calendar_code)[0]


def local_trading_date(ts, calendar_code: str | None, tz_name: str | None) -> pd.Timestamp:
    """Local calendar date of a UTC bar timestamp (naive midnight Timestamp)."""
    value = pd.Timestamp(ts)
    value = value.tz_localize("UTC") if value.tzinfo is None else value.tz_convert("UTC")
    if calendar_code in ROUND_THE_CLOCK or not tz_name:
        return value.tz_convert("UTC").normalize().tz_localize(None)
    return value.tz_convert(tz_name).normalize().tz_localize(None)


def is_session_in_progress(trading_date, calendar_code: str | None, now: datetime | None = None) -> bool:
    now_ts = pd.Timestamp(now or datetime.now(timezone.utc))
    now_ts = now_ts.tz_localize("UTC") if now_ts.tzinfo is None else now_ts.tz_convert("UTC")
    open_utc, close_utc = session_bounds(trading_date, calendar_code)
    return open_utc <= now_ts < close_utc + timedelta(minutes=15)


def _ecb_closed(day) -> bool:
    """Days without ECB reference rates (TARGET closing days), the source of the 24/5 series."""
    from dateutil.easter import easter
    return (day.month, day.day) in {(1, 1), (5, 1), (12, 25), (12, 26)} or (day - easter(day.year)).days in {-2, 1}


def missed_sessions(last_date, calendar_code: str | None, delay_hours: float, now: datetime | None = None) -> tuple[int, str | None]:
    """Completed sessions after `last_date` whose value should exist by now (`delay_hours` after their close): (count, date of the newest one)."""
    now_ts = pd.Timestamp(now or datetime.now(timezone.utc))
    now_ts = now_ts.tz_localize("UTC") if now_ts.tzinfo is None else now_ts.tz_convert("UTC")
    first, last = pd.Timestamp(last_date).normalize() + timedelta(days=1), (now_ts - timedelta(hours=delay_hours)).tz_localize(None).normalize()
    days = pd.date_range(first, last, freq="D" if not calendar_code or calendar_code == "24/7" else "B")
    if calendar_code == "24/5":
        days = [d for d in days if not _ecb_closed(d.date())]
    elif calendar_code and calendar_code not in ROUND_THE_CLOCK and (cal := _calendar(calendar_code)) is not None:
        days = [d for d in days if not cal.first_session <= d <= cal.last_session or cal.is_session(d)]
    due = [d for d in days if session_bounds(d, calendar_code)[1] + timedelta(hours=delay_hours) <= now_ts]
    return len(due), due[-1].strftime("%Y-%m-%d") if due else None
