"""Exchange access for the order-book monitor: hosts, WebSocket connection and message decoding.

Only Binance's market-data-only hosts and, when switched on, Coinbase Exchange. `websockets` is optional: without it Binance is
sampled over REST and Coinbase is not available.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import requests

from ml import config
from ml.orderbook.book import ASK, BID, BadMessage, Depth, Snapshot, Trade, levels, number, price, whole
from ml.providers import http
from ml.providers.base import MalformedResponse, ProviderUnavailable, RateLimited

try:
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect as ws_connect
except ImportError:           # the monitor then runs on sampled REST snapshots
    ws_connect = None

    class WebSocketException(Exception):
        pass

PROVIDER = "binance_orderbook"          # own rate limit and circuit breaker, apart from the daily price history
BINANCE_WS = "wss://data-stream.binance.vision/stream"
BINANCE_REST = "https://data-api.binance.vision/api/v3"
COINBASE_WS = "wss://ws-feed.exchange.coinbase.com"
SYMBOLS = {"binance": re.compile(r"^[A-Z0-9]{3,24}$"), "coinbase": re.compile(r"^[A-Z0-9]{1,16}-[A-Z]{3,5}$")}
MAX_REST_BYTES = 2_000_000
MAX_FRAME = {"binance": 1_000_000, "coinbase": config.ORDERBOOK_MAX_BYTES}     # Coinbase sends its whole book as the first message


def available() -> bool:
    return ws_connect is not None


def connect(venue: str, symbol: str):
    """An open WebSocket with its subscriptions made. Raises OSError, TimeoutError or WebSocketException."""
    if not SYMBOLS[venue].match(symbol):
        raise ValueError("unsafe symbol")
    options = {"open_timeout": config.ORDERBOOK_CONNECT_TIMEOUT, "close_timeout": 2, "max_size": MAX_FRAME[venue]}
    if venue == "binance":
        name = symbol.lower()
        return ws_connect(f"{BINANCE_WS}?streams={name}@depth@100ms/{name}@trade&timeUnit=MICROSECOND", **options)
    socket = ws_connect(COINBASE_WS, **options)
    try:
        socket.send(json.dumps({"type": "subscribe", "product_ids": [symbol], "channels": ["level2_batch", "matches"]}))
    except BaseException:
        socket.close()
        raise
    return socket


def _load(raw) -> dict:
    if not isinstance(raw, str):
        raise BadMessage("The exchange sent a binary message.")
    try:
        message = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise BadMessage("The exchange sent a message that could not be read.") from error
    if not isinstance(message, dict):
        raise BadMessage("The exchange sent an unexpected message.")
    return message


def decode_binance(raw, symbol: str) -> Depth | Trade | None:
    """One combined-stream message; None for kinds the monitor does not use."""
    data = _load(raw).get("data")
    if not isinstance(data, dict):
        return None
    kind = data.get("e")
    if kind is not None and not isinstance(kind, str):
        raise BadMessage("The exchange sent an unexpected message.")
    if kind not in {"depthUpdate", "trade"}:
        return None
    if data.get("s") != symbol:
        raise BadMessage("The exchange sent data of another instrument.")
    if kind == "trade":
        if not isinstance(data.get("m"), bool):
            raise BadMessage("The exchange sent an invalid trade.")
        return Trade(whole(data.get("T")), BID if data["m"] else ASK, price(data.get("p")), number(data.get("q")))   # m: the buyer was the resting order
    changes = tuple((side, p, q) for side, key in ((BID, "b"), (ASK, "a")) for p, q in levels(data.get(key)))
    return Depth(whole(data.get("E")), changes, whole(data.get("U")), whole(data.get("u")))


def _iso_us(value) -> int:
    try:
        moment = datetime.fromisoformat(value)
        return int((moment - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds() * 1e6)
    except (TypeError, ValueError) as error:
        raise BadMessage("The exchange sent an invalid time.") from error


def decode_coinbase(raw, symbol: str) -> Snapshot | Depth | Trade | None:
    data = _load(raw)
    kind = data.get("type")
    if not isinstance(kind, str):
        raise BadMessage("The exchange sent an unexpected message.")
    if kind == "error":
        raise BadMessage("Coinbase refused the subscription.")
    if kind not in {"snapshot", "l2update", "match"}:
        return None
    if data.get("product_id") != symbol:
        raise BadMessage("The exchange sent data of another instrument.")
    if kind == "snapshot":
        return Snapshot(levels(data.get("bids")), levels(data.get("asks")))
    sides = {"buy": BID, "sell": ASK}
    if kind == "match":                                                     # side = the resting order's side
        if data.get("side") not in ("buy", "sell"):
            raise BadMessage("The exchange sent an invalid trade.")
        return Trade(_iso_us(data.get("time")), sides[data["side"]], price(data.get("price")), number(data.get("size")))
    changes = data.get("changes")
    if not isinstance(changes, list) or any(not isinstance(c, list) or len(c) != 3 or c[0] not in ("buy", "sell") for c in changes):
        raise BadMessage("The exchange sent an invalid list of price levels.")
    return Depth(_iso_us(data.get("time")), tuple((sides[side], price(p), number(q, allow_zero=True)) for side, p, q in changes))


DECODERS = {"binance": decode_binance, "coinbase": decode_coinbase}


def _rest(endpoint: str, **params):
    """(JSON, bytes). Uses the shared rate limit and circuit breaker but not http.request, which writes a log row per call: a capture is
    logged once by the monitor, and a call that is still blocked at shutdown must not write to the database afterwards."""
    circuit, wait = http.breaker(PROVIDER), http.bucket(PROVIDER, 120).wait_time()
    if not circuit.allow():
        raise ProviderUnavailable("The order-book source is paused after repeated failures.", PROVIDER, reason="circuit_open")
    if wait:
        raise RateLimited("The order-book request limit is reached.", PROVIDER, retry_after=wait)
    deadline, body = time.monotonic() + config.ORDERBOOK_CONNECT_TIMEOUT, b""
    try:
        with requests.get(f"{BINANCE_REST}/{endpoint}", params=params, headers={"User-Agent": http.USER_AGENT, "Accept": "application/json"},
                          timeout=(5.0, config.ORDERBOOK_CONNECT_TIMEOUT), stream=True, allow_redirects=False) as response:
            for chunk in response.iter_content(65_536):
                body += chunk
                if len(body) > MAX_REST_BYTES or time.monotonic() > deadline:
                    raise MalformedResponse("The exchange's answer was too large or too slow.", PROVIDER)
            status = response.status_code
    except requests.RequestException as error:
        circuit.record(False)
        raise ProviderUnavailable("The exchange could not be reached.", PROVIDER, reason="network") from error
    circuit.record(status < 500)
    if status in (418, 429):
        raise RateLimited("The exchange's rate limit is reached.", PROVIDER)
    if status != 200:
        raise ProviderUnavailable(f"The exchange answered with HTTP {status}.", PROVIDER, reason="http_error")
    try:
        return json.loads(body), len(body)
    except (ValueError, RecursionError) as error:
        raise MalformedResponse("The exchange sent an answer that could not be read.", PROVIDER) from error


def binance_snapshot(symbol: str) -> tuple[Snapshot, int]:
    """(book, bytes received). Raises ProviderError or BadMessage."""
    body, size = _rest("depth", symbol=symbol, limit=config.ORDERBOOK_SNAPSHOT_LEVELS)
    if not isinstance(body, dict):
        raise BadMessage("Binance sent an invalid order book.")
    return Snapshot(levels(body.get("bids")), levels(body.get("asks")), whole(body.get("lastUpdateId")), config.ORDERBOOK_SNAPSHOT_LEVELS), size


def binance_trades(symbol: str, from_id: int | None = None) -> tuple[list[dict], int]:
    """Aggregated trades from `from_id` on (at most 1,000), or only the latest one."""
    params = {"symbol": symbol, "limit": 1} if from_id is None else {"symbol": symbol, "fromId": from_id, "limit": 1000}
    body, size = _rest("aggTrades", **params)
    if not isinstance(body, list) or len(body) > 1000 or any(not isinstance(row, dict) for row in body):
        raise BadMessage("Binance sent an invalid list of trades.")
    return [{"id": whole(row.get("a")), "price": price(row.get("p")), "size": number(row.get("q"))} for row in body], size
