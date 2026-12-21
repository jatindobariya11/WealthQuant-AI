# WealthQuant — Product & System Architecture

> **Scope:** Deep-audited architecture of `jatindobariya11/WealthQuant-AI` (`277` tracked files across `backend/`, `frontend/`, and `.github/`).  
> **Disclaimer:** WealthQuant is a quantitative research and market intelligence prototype, not an automated trading or investment-advisory system.

---

## 1. Product Flow Diagram (User & UX Architecture)

```mermaid
flowchart LR
    User(["Trader / Quant Researcher"]) --> Nav["React SPA Navigation (App.js)"]

    Nav --> Dash["Dashboard (/)<br/>Live Index Signal, Context Bar, GEX, Institutional Flow"]
    Nav --> Screen["Screener (/screener)<br/>NIFTY 50 Multi-Factor Scan & Sector Breakdown"]
    Nav --> Detail["Stock Detail (/stock/:sym)<br/>Symbol Technicals, OI & Gamma Squeeze"]
    Nav --> Pipe["AI Pipeline (/pipeline)<br/>10-Stage Execution Trace & Stage Latencies"]
    Nav --> Exp["Explainability (/explainability)<br/>Feature Attribution, Accuracy & Drift"]

    Dash --> Fast["Fast Signal (~1s)<br/>/api/fast-signal/:sym/:int"]
    Dash --> Full["Full Signal Desk<br/>/api/signal-desk/:sym/:int"]
    Dash --> WS["Live Tick Stream<br/>ws://.../ws/live/:sym?token="]
    Dash --> LowConf{"Confidence < 55%<br/>or Neutral Regime?"}
    LowConf -- Yes --> Fallback["Low-Confidence Fallback State<br/>Directional levels withheld"]
    LowConf -- No --> Scenario["Model Scenario Levels &<br/>LLM Narrative Explanation"]
```

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    subgraph Client["Frontend — React 19 (frontend/src/)"]
        UI["Pages: Dashboard, Screener, StockDetail, Pipeline, Explainability"]
        Charts["Components: TVChart, AIDecisionPanel, BayesianDistribution, ProbabilityGauge, RegimeTimeline"]
        APIClient["Axios Clients (fast/base/heavy/light + retry) & WebSocket Client"]
        UI --> Charts
        UI --> APIClient
    end

    subgraph Gateway["Backend API — FastAPI + Uvicorn (backend/main.py)"]
        MW["Middleware: SafeJSONResponse (NaN->null), CORS, GZip, Rate Limiter, 2MB Limit, JWT Auth"]
        Routes["Routers: market, quant, health, cache, providers, websocket, pipeline_routes, dashboard_routes"]
        Research["Gated Research Lab (ENABLE_RESEARCH_LAB=1): alpha, incubation, replay"]
        Workers["Background Workers: _prewarm_cache, _async_precomputation_worker, wq_scheduler"]
        MW --> Routes
        MW --> Research
    end

    subgraph DataLayer["Market Data & Caching"]
        Cache["In-Memory TTL + Single-Flight Cache (cache.py, PredictionStore)"]
        Orch["Fetcher Orchestrator (fetchers/orchestrator.py)"]
        Adapters["Adapters: NSE + Cookie Manager, yfinance, AlphaVantage, Breeze, TrueData"]
        Orch --> Adapters
    end

    subgraph Engines["Quantitative & F&O Engines"]
        Pipe10["10-Stage ML/Bayesian Pipeline (pipeline/orchestrator.py)"]
        FO["F&O Engines: gamma_squeeze_engine, institutional_detector, options_analyzer"]
        Sig["Signal Desk & MTF: signaldesk_engine, signal_engine (7 contributors), quant_mtf_engine"]
    end

    subgraph Infra["Persistence & Local AI"]
        PG[("PostgreSQL 17<br/>asyncpg pool + psycopg2-binary<br/>40+ tables (ohlcv, predictions, options, regimes)")]
        Ollama["Local Ollama Server<br/>qwen2.5:3b (Narrative Only)"]
    end

    APIClient -- "HTTP / WebSocket" --> MW
    Routes --> Cache
    Routes --> Orch
    Routes --> Pipe10
    Routes --> FO
    Routes --> Sig
    Workers --> Pipe10
    Workers --> PG
    Pipe10 --> PG
    Pipe10 -. "Read-only explanation" .-> Ollama
    Orch --> PG
```

---

## 3. 10-Stage Quantitative Pipeline & LLM Isolation

```mermaid
flowchart LR
    S1["Stage 1<br/>Market Adapter<br/>(OHLCV + Features)"] --> S2["Stage 2<br/>Hawkes Process<br/>(Order-Flow Cascades)"]
    S2 --> S3["Stage 3<br/>Kalman Filter<br/>(Trend & State)"]
    S3 --> S4["Stage 4<br/>Particle Filter<br/>(Monte Carlo Sampling)"]
    S4 --> S5["Stage 5<br/>Regime Detector<br/>(HMM + BOCPD)"]
    S5 --> S55["Stage 5.5<br/>Institutional Engine<br/>(GEX + OI Walls)"]
    S55 --> S6["Stage 6<br/>ML Ensemble<br/>(XGB / RF / GBR)"]
    S6 --> S7["Stage 7<br/>Meta-Learning<br/>(Dynamic Weights)"]
    S7 --> S8["Stage 8<br/>Bayesian Fusion<br/>& Calibration"]
    S8 --> S9["Stage 9<br/>Probability Engine<br/>(Locked Signal & Confidence)"]

    S9 --> Output(["Calibrated Quantitative Output<br/>(Probabilities, Regime, Confidence)"])
    S9 -. "Read-Only Context" .-> S10["Stage 10: Local Ollama LLM<br/>(Natural-Language Explanation Only)"]
    S10 -. "Cannot mutate probabilities,<br/>prices, or risk scores" .-> Output
```

---

## 4. Real-Time Request & WebSocket Sequence

```mermaid
sequenceDiagram
    participant B as Browser (React)
    participant API as FastAPI (main.py)
    participant PS as PredictionStore / Cache
    participant P as 10-Stage Pipeline
    participant DB as PostgreSQL

    B->>API: GET /api/fast-signal/NIFTY/5m
    API->>PS: Check candle-locked prediction / TTL cache
    alt Cache Hit
        PS-->>API: Locked PredictionRecord + LTP
    else Cache Miss
        API->>P: Compute core OHLCV + indicators
        P-->>API: Sanitized response (SafeJSONResponse)
    end
    API-->>B: HTTP 200 JSON (0 NaNs)

    B->>API: WS /ws/live/NIFTY?token=<jwt>
    API->>API: Verify JWT (core/security.py)
    API-->>B: Accept & stream sanitized live quotes

    Note over API,DB: Background scheduler persists snapshots,<br/>OHLCV, options_intelligence & outcomes
```

---

## 5. Repository Audit Summary

| Layer | Tracked Files | Key Modules & Responsibilities |
| :--- | :---: | :--- |
| **Backend API & Core** | `21` | `main.py`, `app_factory.py`, `routes/` (`market`, `quant`, `health`, `cache`, `providers`, `websocket`), `core/` (`security`, `responses`, `schemas`, `options_pricing`, `calibration`) |
| **10-Stage Quant Pipeline** | `41` | `pipeline/orchestrator.py`, `stage1`–`stage10`, `prediction_store.py`, `scheduler.py`, `db.py`, `models/*.joblib` (6 runtime HMM & horizon models) |
| **Market Data Fetchers** | `11` | `fetchers/orchestrator.py`, `nse.py`, `yfinance.py`, `options.py`, `market.py`, `sentiment.py`, `breeze.py`, `truedata.py`, `nse_cookie_manager.py` |
| **Signal & F&O Engines** | `14` | `signaldesk_engine.py`, `gamma_squeeze_engine.py`, `institutional_detector.py`, `quant_mtf_engine.py`, `screener.py`, `signal_engine/contributors/` (7 contributors) |
| **Research Lab (Gated)** | `67` | `research/alpha/`, `research/incubation/`, `research/replay/`, `statistical_validation.py`, `red_team_audit.py` |
| **Tests** | `17` | `backend/tests/` (`pytest.ini` skips `@pytest.mark.integration` by default; unit tests + snapshot + property-based + failure recovery) |
| **Frontend (React 19)** | `26` | `frontend/src/App.js`, `api.js`, `pages/` (5 screens), `components/` (6 visualization components) |
| **CI / Config / Docs** | `80` | `.github/workflows/` (`ci.yml`, `quality.yml`), `pyproject.toml`, `requirements.txt`, `README.md`, `LICENSE` (MIT), `ARCHITECTURE.md` |

### Key Architectural Strengths & Guardrails
1. **NaN-Safe Serialization:** `SafeJSONResponse` (`backend/core/responses.py`) recursively converts `NaN`, `Inf`, and NumPy types to JSON `null`/primitives before serialization.
2. **Real-Data Enforcement:** Synthetic candle generation is prohibited (`_generate_fallback_df` raises `RuntimeError`); missing feeds return explicit `DATA_UNAVAILABLE` / `STALE_DATA` contracts.
3. **Candle-Boundary Prediction Locking:** `PredictionStore` locks predictions per `(symbol, interval, candle_id)` so UI signals do not flicker mid-candle.
4. **CI Quality Gates:** Ruff (`check` + `format --check`) and unit tests (`pytest -m "not integration"`) run automatically via `.github/workflows/quality.yml` and `ci.yml`.
