# Aventra

<p align="center">
  <img src="frontend/src/assets/logo.png" alt="Aventra — Finance Intelligently" width="420">
</p>

<p align="center"><b>Detect Hidden Patterns. Understand Market Risk.</b></p>

Aventra is an explainable financial-intelligence platform. It detects unusual market behaviour, links it to news sentiment and explains *what changed, how unusual it is, what else happened and why it was flagged*. It does not predict prices or give financial advice, and it never fabricates data: when real data is unavailable it says so.

B.Tech final-year project — ABES Engineering College, Ghaziabad, India.

<p align="center">
  <a href="./Aventra.mp4"><strong>▶ Watch the Aventra demo</strong></a> ·
  <a href="#run-it"><strong>Run it</strong></a> ·
  <a href="#patent-and-publications"><strong>Patent and publications</strong></a>
</p>

## Screenshots

| | |
|---|---|
| ![Home page with the newest alert](docs/screenshots/home.png) Home | ![Analysis of Bitcoin with the answer at the top](docs/screenshots/analysis.png) Analysis |
| ![Company family of Reliance Industries](docs/screenshots/companies.png) Company families | ![Assets ranked by how unusual the day is for each](docs/screenshots/today.png) Unusual today |

## Patent and publications

| Work | Status |
|---|---|
| **Patent application** 202611136513, *Adaptive Behavioral Fingerprinting for Financial Market Anomaly Detection* | Published 18 December 2026, not granted. [Details](publications/patent/README.md) |
| **Research paper** on the Aventra framework | In progress, coming soon. [Details](publications/research-paper/README.md) |
| **Review paper** on AI-based market anomaly detection | To be published soon in the AICTE Journal of ATG. [Details](publications/review-paper/README.md) |

<p align="center">
  <img src="publications/patent/patent-application-status.png" alt="Indian Patent Office record of application 202611136513: filed 14/11/2026, published 18/12/2026, awaiting request for examination" width="560">
</p>

The app has a Patent page (`/patent`) that lists each claimed element and says whether it is implemented, partly implemented or not implemented.

## What is implemented

| Area | Status |
|---|---|
| Instrument search (~68,600 instruments, canonical IDs like `XNAS:AAPL`, `CRYPTO:BTC-USDT`) | ✅ Implemented |
| Crypto, forex, Indian mutual funds (Binance, Coinbase, CoinGecko, Frankfurter/ECB, AMFI, mfapi) | ✅ Works without API keys |
| US/BSE/NSE equities, ETFs, REITs, InvITs, bonds, indices, rates (Alpha Vantage, Upstox, FRED) | 🔑 Implemented, needs provider key |
| NSE stocks, ETFs and indices from NSE's official MCP service, corrected for bonuses and splits | ✅ Works without a key, **local use only**, off by default (docs/06) |
| News + FinBERT sentiment (Alpha Vantage NEWS_SENTIMENT) | 🔑 Implemented, needs key; feeds correlation and risk |
| News mood from GDELT, including Indian companies | ✅ Works without a key; shown separately, never changes the risk score |
| Behavioural fingerprint, anomaly ensemble, temporal escalation, correlation with news/price direction check, risk, evidence chain | ✅ Implemented (ensemble, correlation and risk weights uncalibrated) |
| **Adaptive layer** (patent application): alert limit that follows each instrument's own history and volatility, percentages that explain the score (exact Shapley values), Mahalanobis and cosine distance, variational autoencoder, trajectory map with replay | ✅ Implemented as additional signals; they do not change the anomaly or risk score |
| **Live alerts** page and event stream | ✅ Implemented; an alert appears when a daily analysis finishes |
| **Order-book monitor** for Binance crypto pairs: spread, depth, estimated cancel-to-fill, spoofing-like patterns | ✅ Implemented on demand (10–60 s, Level 2); patterns are not evidence of manipulation |
| **Company families** (`/companies`): parents and reported subsidiaries from the public GLEIF register, with sources and dates | ✅ Works without a key; no ownership percentages, joint ventures or financial figures |
| **Unusual today** (`/today`): watched assets ranked by how unusual the day is for each, and "asset or market?" comparison | ✅ Implemented; uses stored daily analyses |
| **Event replay** (`/replay`): a documented event, day by day, with only the data known at that time | ✅ Implemented for 41 events; signals came before 11 of them, fewer than the 16.5 expected by chance, so Aventra does not predict events |
| PostgreSQL/SQLite + Alembic, background job queue + worker | ✅ Implemented |
| React frontend (design-spec redesign: search, intelligence workspace, About/Research/Docs/Contact, lazy 3D) | ✅ Implemented |
| Docker Compose (postgres, backend, worker, frontend) | ✅ Verified |
| Evaluation on 77 crypto, forex and mutual-fund series, 41 documented events and the news branch, and the adaptive limit against the fixed limit (EXP-04 to EXP-08) | ✅ Done; equities not evaluated |
| CI (GitHub Actions: Python and frontend tests, build) | ✅ Added |

## System flow

```mermaid
flowchart LR
    U["User"] --> FE["React dashboard"]
    FE -->|"/api"| API["Flask API"]
    API -->|"search / results"| DB[("PostgreSQL / SQLite")]
    API -->|"queue analysis (202)"| DB
    W["Worker + scheduler"] -->|"claim job"| DB
    W --> ML["ML pipeline"]
    ML --> P["Provider router"]
    P --> EXT["Permitted providers<br/>Binance · Coinbase · CoinGecko · Frankfurter · AMFI · mfapi<br/>Alpha Vantage · Upstox · FRED"]
    ML -->|"save results + evidence"| DB
    FE -->|"poll job, show result"| API
```

## ML pipeline

```mermaid
flowchart TD
    A["Instrument ID"] --> B["Fetch real data<br/>provider router · cache · stale fallback"]
    B -->|"no data"| X["Data unavailable state"]
    B --> C["Validate<br/>duplicates · impossible values · staleness"]
    C --> D["Feature set by capability<br/>ohlcv · ohlcv_continuous · close_volume · close · yield"]
    D --> E["Past-only features<br/>returns · volatility · volume · range · drawdown · RSI"]
    E --> F["Behavioural fingerprint<br/>rolling median/MAD, 120-obs baseline"]
    F --> G["Anomaly ensemble<br/>0.35 statistical + 0.35 fingerprint + 0.30 Isolation Forest"]
    F --> E2["Temporal escalation<br/>build-up over several days, own alert"]
    G --> AD["Adaptive layer<br/>own limit · volatility regime · Shapley percentages<br/>distances · autoencoder · trajectory map"]
    F --> AD
    AD --> AL["Alerts"] --> K
    E2 --> J
    N1["News provider"] --> N2["Dedupe + entity linking"] --> N3["FinBERT sentiment"]
    G --> H["Cross-source correlation<br/>news in session window"]
    N3 --> H
    H --> I["Risk score 0–100<br/>anomaly-gated, per-component"]
    I --> J["Evidence chain + explanation<br/>with provenance"]
    J --> K["API → dashboard"]
```

Details and formulas: [docs/05_ML_PIPELINE.md](docs/05_ML_PIPELINE.md).

## Tech stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS v4, lucide-react, Vitest |
| Backend | Python 3.12, Flask 3, SQLAlchemy 2, Alembic, psycopg 3, gunicorn |
| ML / NLP | pandas, NumPy, scikit-learn (Isolation Forest, LOF), PyTorch, Transformers (FinBERT), sentence-transformers, ruptures, exchange_calendars |
| Database | PostgreSQL 16 (Docker), SQLite (local/tests) |
| Deployment | Docker Compose, nginx |

## Run it

You need [Git](https://git-scm.com/downloads) and [Docker Desktop](https://www.docker.com/products/docker-desktop/) (on Windows it uses WSL 2 and offers to install it). Keep about 8 GB of disk space free. No API key is needed for crypto, forex and Indian mutual funds.

### Option A: Docker (recommended)

Windows PowerShell:

```powershell
# 1. Get the code
git clone https://github.com/URAYUSHJAIN/Aventra.git
cd Aventra

# 2. Download the FinBERT sentiment model (438 MB, once). Without it everything runs except news sentiment.
$rev = "0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"
New-Item -ItemType Directory -Force backend/models/finbert | Out-Null
foreach ($f in "config.json","pytorch_model.bin","special_tokens_map.json","tokenizer_config.json","vocab.txt") {
  curl.exe -fL "https://huggingface.co/ProsusAI/finbert/resolve/$rev/$f" -o "backend/models/finbert/$f"
}

# 3. Create your settings file, then open .env and set POSTGRES_PASSWORD
Copy-Item .env.example .env
notepad .env

# 4. Open Docker Desktop, wait until it says it is running, then:
docker compose up --build
```

Open **http://localhost:8080**. The first start takes several minutes: it builds the images and loads about 68,000 instruments. Search is empty until the list is loaded. Stop with `Ctrl+C`; start again later with `docker compose up`.

On macOS or Linux use `cp` instead of `Copy-Item` and download the same five files with `curl -fL`.

| Problem | Fix |
|---|---|
| `failed to connect to the docker API … dockerDesktopLinuxEngine` | Docker Desktop is not running. Open it, wait, and run the command again. |
| Port already in use | In `.env` set, for example, `FRONTEND_PORT=8090`, `BACKEND_PORT=5051` and `CORS_ORIGINS=http://localhost:8090`, then open http://localhost:8090. |
| Backend restarts with `password authentication failed` | The database was created with another `POSTGRES_PASSWORD`. Use the old password, or set a new `COMPOSE_PROJECT_NAME` in `.env` to start with a new database and keep the old one. |
| "Data unavailable" for a share such as RELIANCE or AAPL | Shares need a provider key. Add it to `.env` (see [.env.example](.env.example)) and restart. |

### Option B: without Docker (development)

Needs [Python 3.12](https://www.python.org/downloads/) and [Node.js](https://nodejs.org/) 22.13 or newer. Do steps 1 and 2 above, then run this in the `Aventra` folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m ml.instruments.sync     # build the instrument list, about 2 minutes, needs internet

# assets for the home page and the daily analysis (no key needed)
$env:AVENTRA_DEFAULT_WATCHLIST = "CRYPTO:BTC-USDT,CRYPTO:ETH-USDT,FX:USDINR,MF-IN:122639"
.\.venv\Scripts\python.exe -m backend.app             # API: http://127.0.0.1:5000
```

In a second terminal:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev                     # UI: http://localhost:5173
```

Without Docker the backend reads keys from the terminal's environment, not from `.env`. More options: [docs/21_DEPLOYMENT.md](docs/21_DEPLOYMENT.md).

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s ml/tests -t .
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -t .
cd frontend
npm.cmd test
```

Last run on 2026-12-25: 284 ML tests (1 skipped, needs PostgreSQL), 70 backend tests and 273 frontend tests, all passing.

## Limitations

- Without keys, only crypto, forex and Indian mutual funds can be analysed.
- Indian equities have no news source that can enter the risk score; GDELT headlines are shown as separate context.
- Without aligned news the risk score cannot exceed 55 of 100, so it never reaches HIGH.
- The order-book monitor sees price levels, not single orders. Its cancel-to-fill figure is an estimate.
- The adaptive limit is not better everywhere. In EXP-08 it found fewer inserted anomalies than the fixed limit on crypto, and more on forex and mutual funds with more false alarms.
- The product uses uncalibrated default weights and a fixed threshold. EXP-04 also tested weights chosen on validation data; they are not in the product, and no ensemble is significantly best on every asset class ([docs/17](docs/17_MODEL_EVALUATION.md)).
- Daily data only; futures and US mutual funds are not supported.

Full list: [docs/25_LIMITATIONS.md](docs/25_LIMITATIONS.md).

## Documentation

[Architecture](docs/04_SYSTEM_ARCHITECTURE.md) · [ML pipeline](docs/05_ML_PIPELINE.md) · [Providers](docs/06_DATA_SOURCES_AND_PROVIDERS.md) · [API](docs/14_API_SPECIFICATION.md) · [Evaluation](docs/17_MODEL_EVALUATION.md) · [Testing](docs/19_TESTING.md) · [Deployment](docs/21_DEPLOYMENT.md) · [Limitations](docs/25_LIMITATIONS.md) · [Status & rules](AGENTS.md)

## License

To be determined. Provider data stays under each provider's terms. Binance market data and the FinBERT model are for non-commercial use only.
