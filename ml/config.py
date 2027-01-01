"""Central configuration for the Aventra pipeline.

Every threshold and weight below is an engineering DEFAULT chosen to make the
pipeline runnable. None of them is a validated scientific value; calibration
must use validation data only (see docs/05_ML_PIPELINE.md). Values can be
overridden through environment variables where noted.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("AVENTRA_DATA_DIR", PROJECT_ROOT / "data"))
DEMO_DIR = DATA_DIR / "demo"
REFERENCE_DIR = DATA_DIR / "reference"
ARTIFACT_DIR = Path(os.getenv("AVENTRA_ARTIFACT_DIR", PROJECT_ROOT / "artifacts"))
EXPERIMENT_DIR = PROJECT_ROOT / "experiments" / "results"
DB_PATH = Path(os.getenv("AVENTRA_DB_PATH", DATA_DIR / "aventra.sqlite3"))

PIPELINE_VERSION = "0.1.0"
RANDOM_SEED = 42

# --- Market / time -----------------------------------------------------------
MARKET_TIMEZONE = "Asia/Kolkata"
SESSION_OPEN = (9, 15)    # NSE regular session, local time
SESSION_CLOSE = (15, 30)
BENCHMARK_SYMBOL = "^NSEI"                                  # NIFTY 50
PROVIDER_TIMEOUT_SECONDS = 12
QUOTE_CACHE_SECONDS = 60
HISTORY_CACHE_SECONDS = 6 * 60 * 60
NEWS_CACHE_SECONDS = 30 * 60
INTELLIGENCE_CACHE_SECONDS = 15 * 60

# --- Features ----------------------------------------------------------------
ROLLING_WINDOW = 20          # bars; rolling mean/std use prior bars only
RSI_WINDOW = 14

# --- Behavioural fingerprint --------------------------------------------------
FINGERPRINT_WINDOW = 120     # prior bars forming the baseline
FINGERPRINT_MIN_HISTORY = 60 # below this -> status "insufficient_history"
FINGERPRINT_GUARD_Z = 4.0    # observations beyond this robust z enter the baseline clipped (guarded update)
Z_SCORE_FLOOR = 2.0          # |z| at or below -> deviation score 0
Z_SCORE_CAP = 6.0            # |z| at or above -> deviation score 1
FINGERPRINT_WEIGHTS = {      # equal weights by default; not validated
    "return_1": 1.0,
    "log_volume": 1.0,
    "volatility_20": 1.0,
    "range_pct": 1.0,
    "gap_pct": 1.0,
    "relative_return": 1.0,
}
FINGERPRINT_LEVELS = ((0.75, "high_deviation"), (0.50, "elevated_deviation"), (0.25, "mild_deviation"), (0.0, "normal"))
STATISTICAL_FEATURES = ("return_1", "log_volume", "range_pct")

# --- Anomaly detection ------------------------------------------------------------
SCORING_WINDOW = 250         # most recent bars that are scored; models fit only on bars before it
MIN_TRAIN_BARS = 200
ISOLATION_FOREST_PARAMS = {"n_estimators": 200, "contamination": "auto", "random_state": RANDOM_SEED}
LOF_PARAMS = {"n_neighbors": 20, "novelty": True}
ML_SCORE_PERCENTILE_FLOOR = 0.90   # training-score percentile below which the ML score is 0
ENSEMBLE_WEIGHTS = {"statistical": 0.35, "fingerprint": 0.35, "isolation_forest": 0.30}
ANOMALY_THRESHOLD = float(os.getenv("AVENTRA_ANOMALY_THRESHOLD", "0.65"))
SEVERITY_BANDS = ((0.85, "CRITICAL"), (0.65, "HIGH"), (0.40, "MEDIUM"), (0.0, "LOW"))
DETECTOR_FEATURES = (
    "return_1", "log_return", "return_5", "volatility_20", "volume_ratio",
    "gap_pct", "range_pct", "ma20_distance", "rsi_14", "relative_return",
)

# --- Temporal escalation (build-up over several observations) ------------------------
ESCALATION_METHOD = "ewma"     # accumulation rule (ml/temporal/escalation.py); method, reference and clip were chosen on validation data in EXP-04
ESCALATION_REFERENCE = 0.4     # EWMA smoothing factor (for "cusum": the standardised deviation a day must exceed to add to the build-up)
ESCALATION_CLIP = 2.0          # a single observation counts with at most this many units
ESCALATION_CAP = 10.0          # cusum only: upper bound of the accumulated statistic, so that it can fall again after long regimes
ESCALATION_ALERT_RATE = 0.01   # alert limit: level reached on at most this share of the days before the scoring window
ESCALATION_BUILDING = 0.5      # level (share of the limit) from which a build-up is reported

# --- News / correlation -------------------------------------------------------------
ENTITY_MIN_CONFIDENCE = 0.6          # news below this is never linked to an asset
CORRELATION_LOOKBACK_HOURS = 24      # news published up to this long before the session opens
CORRELATION_LOOKAHEAD_HOURS = 12     # ... or this long after the session closes
CORRELATION_WEIGHTS = {"temporal_proximity": 0.30, "asset_match": 0.25, "sentiment_strength": 0.20, "anomaly_strength": 0.25}
SEMANTIC_MODEL = os.getenv("AVENTRA_SEMANTIC_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
MAX_NEWS_PER_EVENT = 5
AGREEMENT_MIN_SENTIMENT = 0.15       # |weighted sentiment| below this counts as neutral news
AGREEMENT_MIN_RETURN_Z = 1.0         # |robust z| of the return below this counts as a normal price move

# --- Risk ---------------------------------------------------------------------------
RISK_WEIGHTS = {
    "anomaly": 0.25,
    "fingerprint": 0.20,
    "sentiment": 0.15,
    "correlation": 0.20,
    "temporal": 0.10,
    "confidence": 0.10,
}
RISK_LEVELS = ((75, "HIGH"), (50, "ELEVATED"), (25, "MODERATE"), (0, "LOW"))

# === Adaptive layer (ml/adaptive): additional signals, not validated ================================================
# Never changes the anomaly score, the 0.65 threshold, the flags or the risk score.
ADAPTIVE_VERSION = "adaptive-v1"
ADAPTIVE_WINDOW = 250              # prior observations behind limits, ranks and covariance
ADAPTIVE_MIN_HISTORY = 120
EWMA_LAMBDA = 0.94                 # decay of the volatility that standardises the return
VECTOR_CLIP = 8.0                  # deviations of the assessed day count with at most this many units
BASELINE_CLIP = 6.0                # ... and those of the days it is compared with
MIN_SCALE_RATIO = 0.05             # robust scale below this share of the dimension's prior std = degenerate (flat) baseline
REGIME_CALM, REGIME_TURBULENT = 0.25, 0.75   # volatility rank below / from which a period is calm / turbulent
LIMIT_ALPHA = 0.01                 # target share of days at or above the adaptive limit (EXP-08, validation data)
LIMIT_REGIME_GAIN = 0.30           # how far the regime moves the limit (EXP-08)
LIMIT_FLOOR, LIMIT_CAP = 0.20, 0.90     # floor from EXP-08
ADAPTIVE_SETTINGS_SOURCE = "EXP-08"     # experiments/results/EXP-08_frozen_settings.json; test result in docs/17 (worse than 0.65 on crypto)
MACRO_WEIGHT = 0.0                 # 0 = the systemic-stress index is shown as context and does not move the limit
MACRO_LAG_DAYS = 7                 # publication delay assumed for every day
MACRO_MAX_AGE_DAYS = 21
MACRO_WAIT_SECONDS = 6.0           # an analysis waits at most this long for the index (the ECB service often needs 4-10 s); a later answer is cached for the next one
CONSENSUS_MIN = 2                  # deviation metrics that must be beyond their limits together
VAE_PARAMS = {"hidden": 16, "latent": 2, "beta": 0.05, "epochs": 60, "batch": 64, "lr": 5e-3, "input_scale": 3.0, "min_rows": 200}
TRAJECTORY_REGION = 0.95           # share of the training days inside the normal region of the map
TRAJECTORY_PATH_DAYS = 10
ATTRIBUTION_MIN_SCORE = 0.01       # a score this close to its base has nothing to attribute
ALERTS_MAX = 20
POLARITY_HALF_LIFE_HOURS, POLARITY_WINDOW_HOURS = 24, 72
SPIKE_SIGMA, SPIKE_MIN_ARTICLES, SPIKE_BASELINE_BINS, SPIKE_MIN_BINS = 3.0, 5, 14, 5
PUMP_MIN_Z, PUMP_MIN_VELOCITY = 2.0, 0.2
SENTIMENT_SERIES_DAYS = 14


def vae_enabled() -> bool:
    return os.getenv("AVENTRA_VAE", "1").strip() != "0"


def macro_enabled() -> bool:
    return os.getenv("AVENTRA_MACRO", "1").strip() != "0"
# === end adaptive layer =============================================================================================


def synthetic_test_data_enabled() -> bool:
    """The synthetic TEST:DEMO instrument (data/demo) exists only for the automated test-suite.
    It is enabled solely by AVENTRA_ENABLE_SYNTHETIC_TEST_DATA=1 and must never be set in user-facing deployments."""
    return os.getenv("AVENTRA_ENABLE_SYNTHETIC_TEST_DATA", "").strip() == "1"


def severity_for(score: float) -> str:
    return next(label for floor, label in SEVERITY_BANDS if score >= floor)


def risk_level_for(score: float) -> str:
    return next(label for floor, label in RISK_LEVELS if score >= floor)

# === Keyless sources: Binance data-only host and GDELT news ===========================================================
# Official Binance host for public market data only. Non-commercial use (Binance Vision Dataset Terms v1.1, CC BY-NC-SA 4.0).
BINANCE_BASE_URL = (os.getenv("AVENTRA_BINANCE_BASE_URL", "").strip() or "https://data-api.binance.vision/api/v3").rstrip("/")

# GDELT Article List: files per quarter hour with the articles of all outlets. Used by ml.news.ingest.gdelt_context only, never by
# correlation or risk: its times are the times at which GDELT saw an article. All limits are engineering defaults and hard stops.
GDELT_GAL_URL = "https://data.gdeltproject.org/gdeltv3/gal/{stamp}00.gal.json.gz"
GDELT_FILE_OFFSETS = (1, 2, 3)            # minutes after the quarter hour that have files (observed 2026-12-22/23; the other minutes return 404)
GDELT_PUBLISH_DELAY_MINUTES = 7           # a quarter hour is read only this long after it starts, when its files are complete
GDELT_ON_DEMAND_LIMITS = {"files": 14, "bytes": 15_000_000, "seconds": 8.0}     # inside one analysis
GDELT_WORKER_LIMITS = {"files": 24, "bytes": 40_000_000, "seconds": 90.0}       # one refresh_gdelt job
GDELT_DAILY_BYTES = 400_000_000           # worker downloads per UTC day (new files alone are about 160 MB)
GDELT_ON_DEMAND_HOURS = 6                 # how far back an analysis looks for quarter hours that were not searched yet
GDELT_BACKFILL_HOURS = 24                 # how far back the worker fills gaps
GDELT_CONNECTIONS = 4                     # parallel downloads of one run
GDELT_FRESH_MINUTES = 60                  # a search that ends longer ago than this is reported as out of date
GDELT_RETRY_SECONDS = 10 * 60             # an analysis of the same instrument asks GDELT again only after this time
GDELT_MAX_COIN_RANK = 500                 # CoinGecko coins below this market-cap rank are not searched by name (their names are not unique)
GDELT_MEMORY_SLOTS = 8                    # parsed quarter hours kept in memory, so that the next instrument does not download them again
GDELT_MAX_UNCOMPRESSED_BYTES = 40_000_000 # per file
GDELT_MAX_ARTICLE_AGE_HOURS = 72          # re-crawled pages whose own date is older than this are dropped
GDELT_COVERAGE_DAYS = 30                  # how far back searched periods and stored articles are reported
GDELT_MAX_ITEMS = 1000                    # newest stored articles used per instrument


def gdelt_mode() -> str:
    """AVENTRA_GDELT: "off" = never contacted; "1" = on demand and polled by the worker; anything else = on demand only (default)."""
    value = os.getenv("AVENTRA_GDELT", "0").strip().lower()
    return "off" if value == "off" else "scheduled" if value == "1" else "on_demand"


# === Order-book monitor (ml/orderbook) =================================================================================
# Short captures of an instrument's own venue, on demand. All values are engineering defaults, not validated.
ORDERBOOK_DEFAULT_SECONDS, ORDERBOOK_MIN_SECONDS, ORDERBOOK_MAX_SECONDS = 30, 10, 60
ORDERBOOK_MAX_MESSAGES, ORDERBOOK_MAX_BYTES = 20_000, 8_000_000      # a capture stops at either
ORDERBOOK_MAX_CAPTURES = 2                # running at once in this process
ORDERBOOK_COOLDOWN_SECONDS = 30           # per instrument, after a capture ends
ORDERBOOK_CONNECT_TIMEOUT = 8.0
ORDERBOOK_SNAPSHOT_LEVELS = 1000          # REST depth levels per side
ORDERBOOK_SAMPLE_SECONDS = 2.0            # fallback without a stream: one REST snapshot every 2 s
ORDERBOOK_BAND_BPS = 10                   # figures use quotes within this distance of the mid price
ORDERBOOK_KEEP = 50                       # finished captures kept in memory; also the stored captures behind a baseline
ORDERBOOK_BASELINE_MIN = 8                # earlier captures needed before a new one is compared with them
ORDERBOOK_SECOND_WINDOW, ORDERBOOK_SECOND_MIN = 60, 15               # baseline inside one capture, in seconds
# Pattern indicators on Level 2 data. "Large" = growth in one update against the median level size in the band AND a share of that side's depth.
ORDERBOOK_SPOOF_MULTIPLE, ORDERBOOK_LAYER_MULTIPLE = 8.0, 4.0
# The depth share is needed because busy books are full of tiny levels: on BTC-USDT the median level was worth about 20 USDT (2026-12-23),
# and the multiple alone marked 984 "large" quotes in one ordinary minute.
ORDERBOOK_SPOOF_DEPTH_SHARE, ORDERBOOK_LAYER_DEPTH_SHARE = 0.10, 0.05
ORDERBOOK_MIN_TOUCH_BPS = 1.0             # distance from the best price
ORDERBOOK_WITHDRAWN_SHARE, ORDERBOOK_WITHDRAWN_SECONDS, ORDERBOOK_FILLED_SHARE = 0.80, 10.0, 0.05
ORDERBOOK_LAYER_MIN_QUOTES, ORDERBOOK_LAYER_SECONDS = 3, 1.0
ORDERBOOK_STUFFING_Z, ORDERBOOK_STUFFING_SECONDS, ORDERBOOK_STUFFING_TRADED_Z = 4.0, 2, 1.0


def orderbook_enabled() -> bool:
    return os.getenv("AVENTRA_ORDERBOOK", "1").strip() != "0"


def orderbook_coinbase_enabled() -> bool:
    """Off by default: Coinbase's display terms for order-book data were not verified. Local use only."""
    return os.getenv("AVENTRA_ORDERBOOK_COINBASE", "0").strip() == "1"
# === end order-book monitor ============================================================================================

# === Sources with restricted use ========================================================================================
# NSE's MCP service (ml/providers/nse_mcp.py): its terms allow information use only, without storage, redistribution or model training.
UNSTORED_PROVIDERS = frozenset({"nse_mcp"})      # ml/data/store.py refuses their prices; results are kept in memory (ml/data/transient.py)
UNTRAINED_PROVIDERS = frozenset({"nse_mcp"})     # no model is fitted: Isolation Forest, autoencoder, covariance distance, behaviour map
UNSTORED_TTL_SECONDS = 6 * 60 * 60
NSE_HISTORY_MONTHS = 24                          # 250 scored sessions + 120 for the fingerprint + 100 for the adaptive limit; index history starts in January 2025


def nse_mcp_enabled() -> bool:
    """Off by default. Never with a separate worker (Docker): results stay in one process, and a deployed stack must not serve this data."""
    return os.getenv("AVENTRA_NSE_MCP", "0").strip() == "1" and os.getenv("AVENTRA_JOB_MODE", "inline").strip().lower() != "external"
# === end restricted sources =============================================================================================

# === Today page (backend/services/today_service.py) ====================================================================
# Engineering defaults, not validated. They only sort and compare stored results; no score, flag or risk value depends on them.
TODAY_PUBLISH_HOURS = {"mutual_fund": 36, "rate": 96, "commodity": 240}     # a session's value is expected this long after its close (publication delay of the sources)
TODAY_PUBLISH_HOURS_DEFAULT = 12
PEER_MIN_ASSETS = 5                       # with fewer assets of the class that were scored on the day, nothing is compared
PEER_WIDE_MIN, PEER_WIDE_SHARE = 2, 0.30  # unusual assets (count and share) from which a wider move is mentioned as possible
# === end today page ====================================================================================================

# === Company families (ml/companies, GLEIF) ============================================================================
GLEIF_BASE_URL = "https://api.gleif.org/api/v1"
GLEIF_RECORD_URL = "https://search.gleif.org/#/record/{lei}"
GLEIF_LICENCE_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
GLEIF_USER_AGENT = "company-register-client/1.0"      # generic on purpose: nothing about the project or its users is sent
GLEIF_REQUESTS_PER_MINUTE = 60            # documented limit
GLEIF_TIMEOUT_SECONDS = 20.0
GLEIF_CONNECTIONS = 4                     # parallel requests for one company
GLEIF_PAGE_SIZE = 100
GLEIF_ISIN_PAGE_SIZE = 200                # only the first page is read; large bond issuers have more
COMPANY_MAX_CHILDREN = 300                # direct children returned; the total is always stated
COMPANY_SEARCH_RESULTS = 20
COMPANY_CACHE_DAYS = 7                    # older answers are fetched again; the old copy is served only when GLEIF is down
COMPANY_CACHE_KEEP_DAYS = 90
COMPANY_EXCHANGE_ORDER = ("XNSE", "XBOM", "XNAS", "XNYS", "XASE")     # which listing is opened when one ISIN has several
# === end company families ==============================================================================================
