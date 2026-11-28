# WealthQuant — Final Pre-Commit Review

**Workspace:** `F:\ai-stock-platform`  
**Review Date:** 2026-11-28  
**Mode:** Read-Only Verification (no source modifications, staging, commits, pushes, or history rewrites performed)  
**Final Recommendation:** **NOT READY TO COMMIT** *(2 Python `SyntaxError`s in modified `.py` files + minor security/doc items should be resolved first)*

---

## 1. Git State & Tracked-File Summary

- **Final Tracked Files (`git ls-files`):** **267** (reduced from 408)
- **Staged Deletions (`D ` — Untracked via `git rm --cached`):** **141** files (Groups A–E; preserved locally on disk)
- **Modified Tracked Files (`M`):** **36** files (`.gitignore`, backend routes/fetchers/pipeline/tests, frontend fixes)
- **Untracked Files/Directories (`??`):** **8** items

### Verification of Removed (Untracked) Files (141)
All 141 staged deletions (`D `) are genuinely unnecessary for version control:
- **Group A (7):** Linter, static-analysis & debug dumps (`bandit_results.json`, `debug_signal_report.csv`, `ruff_unused_imports.txt`, `ble001_summary.txt`, `bandit_ruff.json`, `test.json`, `ble_main.txt`).
- **Group B (4):** Private/machine-specific files (`nse_cookies.json`, `fii_cache.json`, `.vscode/settings.json`, `.agents/AGENTS.md`).
- **Group C (7):** Generated CSV/JSON reports, duplicate `requirements_utf8.txt`, ad-hoc `query.sql`.
- **Group D (88):** Generated root & backend sprint/audit `.md` reports.
- **Group E (35):** Vendored `backend/yfinance/` (`yfinance==1.2.0` is in `requirements.txt` and `.venv`).

### Verification of Protected Core Files
All essential application files remain **tracked (`OK`)**:
- **Backend & Core:** `backend/main.py`, `backend/requirements.txt`, `backend/database.py`, `backend/gamma_squeeze_engine.py`, `backend/signaldesk_engine.py`, `backend/institutional_detector.py`
- **Quant Pipeline & Models:** `backend/pipeline/orchestrator.py`, `stage5_regime.py`, `stage6_ensemble.py`, and all 6 runtime `.joblib` models (`NIFTY_hmm.joblib`, `BANKNIFTY_hmm.joblib`, `NIFTY_horizon_{1,3,5,10}.joblib`)
- **Frontend:** `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/App.js`, `frontend/src/api.js`, `frontend/src/pages/Dashboard.js`

---

## 2. Untracked Files Classification (`??`)

| Untracked Item | Classification | Reason |
| :--- | :---: | :--- |
| `backend/.env.example` | **ADD** | Environment template containing placeholders only |
| `backend/core/responses.py` | **ADD** | `SafeJSONResponse` helper imported by `backend/main.py` and routes |
| `backend/tests/test_full_quant_suite.py` | **ADD** | Quant test suite |
| `backend/tests/test_p12_repairs.py` | **ADD** | Regression tests for Phase 12 repairs |
| `backend/tests/test_phase8_market_data.py` | **ADD** | Market data pipeline tests |
| `backend/tests/benchmark_endpoints.py` | **REVIEW** | Benchmark script — add if intentional or move to `scripts/` |
| `backend/validate_lineage_readonly.py` | **REVIEW** | Standalone validation script — add or move to `scripts/` |
| `reports/` | **REVIEW** | Contains cleanup & stabilization reports; note `reports/stabilization/25_p12_baseline.md` contains a local `postgresql://...` URI string |

---

## 3. `.gitignore` & README Review

- **`.gitignore`:** Properly excludes `__pycache__/`, `*.py[cod]`, `.venv/`, `node_modules/`, `frontend/build/`, `.env`, `.env.*` (with `!.env.example`), `backend/pg_local/`, `*.log`, `.coverage`, `coverage.xml`, `htmlcov/`, `*.xlsx`, `backend/nse_cookies.json`, `backend/fii_cache.json`, `backend/fetchers/fii_cache.json`, `.vscode/`, `.idea/`, `.agents/`, `/*_report.csv`, `backend/yfinance/`, `backend/backend/`, `/*.md` (preserving `README.md`, `CONTRIBUTING.md`, `LICENSE.md`), and `backend/*.md`.
  - *Minor gap:* No exclusion for `backend/pipeline/models/*.joblib` wasn't needed because those 6 models are intentionally tracked; `reports/stabilization/` is currently not ignored.
- **`.env.example`:** Verified — contains placeholder tokens/keys (`change_this_to_a_secure_random_jwt_secret_key`, `your_alpha_vantage_key_here`, `your_news_api_key_here`, `your_groww_token_here`, blank broker fields) and default local dev DB values (`PG_PASSWORD=wealthquant`).
- **`README.md`:** Present and well-structured for interviews, **but line 259 instructs `npm run dev`** while `frontend/package.json` defines `"start": "react-scripts start"` (no `"dev"` script). Should be updated to `npm start`.

---

## 4. Security & Git History Findings

1. **Hardcoded Local Password:** `backend/check_db.py` contains a hardcoded local PostgreSQL password instead of reading from environment variables.
2. **Personal Path Reference:** `backend/pipeline/run_institutional_validation.py` contains 2 `C:\Users\...` path references.
3. **Database URI in Report:** `reports/stabilization/25_p12_baseline.md` (untracked) contains a local `postgresql://...` connection string with dev credentials on line 30.
4. **Private Keys / `.env`:** **0** private keys and **0** `.env` files found in tracked files or Git history.
5. **Large Historical Git Objects (> 1 MB):** Because Git history was preserved (no rewrite), historical commits still retain:
   - `backend/bandit_results.json` (`41.90 MB`, `7321e0b3`)
   - `ruff_out.txt` (`3.68 MB`, `ea5c8a4c`)
   - `backend/debug_signal_report.csv` (`2.17 MB`, `48892894` & `1.93 MB`, `ebcd0b9a`)
   - `backend/coverage.xml` (`1.34 MB`, `1.21 MB`, `1.01 MB`)
   *(These no longer appear in `HEAD` after committing the staged deletions, though they remain in pack history unless history is rewritten later.)*

---

## 5. Build, Syntax & Test Results

| Check | Status | Details |
| :--- | :---: | :--- |
| **Python Syntax (`py_compile` on all 196 tracked `.py` files)** | **FAIL (2 errors)** | `backend/pipeline/options_research_lab.py` line 785 (`SyntaxError: unterminated string literal`); `backend/pipeline/run_backtest_validation.py` line 236 (`SyntaxError: unterminated string literal`) |
| **Backend App Import & Routes** | **PASS** | `import main` loaded `WealthQuant Market Intelligence API` with `46` routes |
| **Backend Unit Tests (Subset)** | **12 passed** | `test_options_pricing.py` & `test_cache_single_flight.py` passed (global `fail-under=35%` coverage gate in `pytest.ini` flagged 23.08% for this 2-file subset) |
| **Frontend Production Build** | **PASS** | `npm.cmd run build` succeeded with ESLint warnings only |
| **Model & Startup Paths** | **PASS** | All 6 `.joblib` models and `start_wealthquant.ps1` remain intact and tracked |

---

## 6. Remaining Risks & Blockers Before Commit

1. **Blocker — 2 Python `SyntaxError`s:** Fix the unterminated string literals in `backend/pipeline/options_research_lab.py` (L785) and `backend/pipeline/run_backtest_validation.py` (L236) before committing.
2. **Security Polish:** Update `backend/check_db.py` to use `os.getenv("POSTGRES_PASSWORD")`, remove `C:\Users\...` paths in `backend/pipeline/run_institutional_validation.py`, and redact the DB password URI in `reports/stabilization/25_p12_baseline.md` if committing `reports/`.
3. **README Fix:** Change `npm run dev` → `npm start` on line 259 of `README.md`.
4. **Stage Intentional Additions:** Stage `backend/core/responses.py` (required by `backend/main.py`!) and `backend/.env.example` before committing so `main.py` doesn't break on a fresh clone.

**Verdict:** **NOT READY TO COMMIT** until the 2 syntax errors and `backend/core/responses.py` staging are addressed.
