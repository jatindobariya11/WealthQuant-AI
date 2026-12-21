# WealthQuant

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.135-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Status](https://img.shields.io/badge/Status-Research%20Prototype-f59e0b)



https://github.com/user-attachments/assets/8052d8f0-5539-495e-b826-42ce7d5f4f16



## AI Market Intelligence Platform for Indian Stock Indices

Designed and built by **Jatin Dobariya**, an AI Product Designer with 9+ years of experience creating enterprise SaaS, CRM, and AI-powered digital products.

WealthQuant is an AI-powered market intelligence platform for **NSE indices (NIFTY 50, BANKNIFTY, and FINNIFTY)**. It combines real-time market data, options analytics, AI-assisted probability forecasting, explainable AI, and quantitative research into a unified platform for data-driven market analysis.

> **Disclaimer:** Not investment advice — research prototype only. WealthQuant is a research and analytics platform, not an automated trading system, and users remain solely responsible for their own investment decisions.

## Design Decisions

- **Trust Signals & Explainability:** Every model output pairs directional probability with market regime context and feature attribution rather than presenting opaque black-box scores.
- **Strict LLM Isolation:** The local Ollama LLM explains quantitative outputs in plain language and is architecturally prevented from modifying probabilities, prices, or risk metrics.
- **No Synthetic Market Data:** Data fetchers enforce real-market provenance; stale or unavailable feeds surface explicit degraded states rather than fabricating candles.
- **Progressive Disclosure:** High-density F&O metrics (GEX, OI walls, IV skew, FII/DII flow) are layered with fast-signal endpoints and live WebSocket updates to keep the interface responsive.

---

# 🚀 How It Was Built

WealthQuant was developed using an **AI-assisted product development workflow**, where modern AI tools accelerated implementation while product strategy, user experience, validation, testing, and final technical decisions remained under human direction.

### Product Strategy & UX Design

Designed by **Jatin Dobariya**

Responsibilities included:

- Product strategy
- User flows
- Information architecture
- Dashboard UX
- Human-Centered AI
- Design systems
- Trust signals
- Confidence scoring
- Explainability panels
- Low Confidence fallback states

---

### AI-Assisted Development

Implementation was accelerated using modern AI development assistants including:

- ChatGPT
- Claude
- Google Antigravity
- Qwen
- Kimi

These tools were used to assist with implementation, debugging, documentation, and code generation.

All generated code was reviewed, integrated, tested, refined, and validated before becoming part of the platform.

---

### AI Integration

The platform integrates modern LLM services to power intelligent market analysis, explainability, and AI-assisted prediction workflows.

---

# 🎯 Design Principles

## Human-Centered AI

The platform follows Human-Centered AI principles throughout the product experience.

### Trust Signals

Every prediction displays:

- Confidence Score
- Market Regime
- Prediction Confidence

allowing users to understand when AI confidence is high or when additional caution is appropriate.

---

### Explainability

Prediction panels provide transparent explanations for generated insights rather than presenting opaque "black box" outputs.

---

### Low Confidence UX

When prediction confidence falls below predefined thresholds, the interface displays a **Low Confidence** state instead of presenting uncertain predictions as reliable recommendations.

---

### Real-Time Experience

- Live WebSocket updates
- Progressive disclosure
- Low-latency dashboards
- Data-first interface

---

### Professional Dashboard Design

The interface is optimized for dense financial information including:

- OHLCV
- Options Chain
- PCR
- Open Interest
- India VIX
- Institutional Flow

while maintaining clarity and usability.

---

# ✨ Key Features

- Live market intelligence dashboard
- Options chain analytics
- Multi-factor signal generation
- AI-assisted probability forecasting
- Market regime detection
- Explainable prediction interface
- Institutional order flow analysis
- Quantitative research tools
- Walk-forward validation
- Monte Carlo simulation
- Feature drift monitoring
- Backtesting framework

---

# 🏗 Architecture

> See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the complete system audit, 10-stage pipeline breakdown, WebSocket sequence diagram, and module inventory.

### Product Flow

```mermaid
flowchart LR
    User(["User"]) --> Nav["React SPA (Dashboard / Screener / Stock / Pipeline / Explainability)"]
    Nav --> Fast["Fast Signal & Live WebSocket"]
    Nav --> Pipe["10-Stage Quant & F&O Pipeline"]
    Pipe --> Guard{"Confidence >= 55%?"}
    Guard -- Yes --> Signal["Model Scenario + LLM Explanation"]
    Guard -- No --> LowConf["Low-Confidence Fallback State"]
```

### System Architecture

```mermaid
flowchart TD
    UI["React 19 Frontend (TVChart, AIDecisionPanel, BayesianDistribution)"] -- "HTTP / WS" --> API["FastAPI Gateway (SafeJSONResponse, JWT, Rate Limiter)"]
    API --> Cache["PredictionStore & Single-Flight Cache"]
    API --> Fetch["Market Data Orchestrator (NSE, yfinance, Breeze, TrueData)"]
    API --> Quant["10-Stage Pipeline (Hawkes, Kalman, Particle, HMM, XGBoost, Bayesian Fusion)"]
    API --> FO["F&O Engines (GEX Gamma Squeeze, Institutional Flow, Signal Desk)"]
    Quant --> PG[("PostgreSQL 17 (40+ Tables)")]
    Quant -. "Read-only narrative" .-> LLM["Local Ollama (qwen2.5:3b)"]
```

---

# 🛠 Tech Stack

## Frontend

- React
- JavaScript
- React Router
- Axios
- Recharts
- Lightweight Charts
- WebSocket

---

## Backend

- Python
- FastAPI
- Uvicorn
- AsyncIO
- APScheduler
- SQLAlchemy
- Pydantic

---

## Database

- PostgreSQL
- JSONB
- AsyncPG

---

## AI & Analytics

- Ensemble Machine Learning
- Probability Forecasting
- Market Regime Detection
- Explainable AI
- Walk-Forward Validation
- Monte Carlo Simulation
- Bootstrap Validation

---

# 📦 Core Modules

- Market Data Engine
- Options Analytics
- Signal Engine
- Probability Engine
- AI Analytics
- Explainability Layer
- Research Platform
- Performance Analytics
- Dashboard
- API Services

---

# 🔒 Security

- JWT Authentication
- Parameterized SQL Queries
- Environment Variables
- Secure Exception Handling
- CORS Protection

---

# ⚡ Performance

- Background Processing
- Prediction Caching
- Asynchronous APIs
- Connection Pooling
- Health Monitoring
- Retry Logic
- Circuit Breakers

---

# 📂 Project Structure

```
backend/
frontend/
ARCHITECTURE.md
LICENSE
README.md
.gitignore
```

---

# 🚀 Getting Started

## Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

## Frontend

```bash
cd frontend
npm install
npm start
```

---

# 🛣 Roadmap

- Enhanced live market streaming
- Advanced analytics modules
- Real-time alerts
- Cloud deployment
- Mobile-responsive dashboard

---

# 👨‍💻 About the Author

## Jatin Dobariya

**AI Product Designer | 9+ Years | Enterprise SaaS & AI Interfaces | Creator of WealthQuant**

### Certifications

- Google UX Design Professional Certificate
- Interaction Design Foundation – AI for Designers
- Interaction Design Foundation – Design Systems

### Community

- 23,000+ professionals follow my design work on LinkedIn
- Interaction Design Foundation Community Contributor

### Previous Experience

- Enterprise CRM platforms
- AI-powered SaaS products
- B2B & B2C platforms
- Design Systems
- Game UI

---

# 📄 License

No license has been granted for this repository. All rights are reserved by the author. Public visibility allows people to view the source code, but does not grant permission to reuse, modify, distribute, or use it commercially.
