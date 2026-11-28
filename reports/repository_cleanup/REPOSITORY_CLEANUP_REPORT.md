# WealthQuant — Repository Cleanup & Verification Report

**Workspace:** `F:\ai-stock-platform`  
**Date:** 2026-11-28  
**Cleanup Scope Executed:** Groups A–E (Linter/Debug Dumps, Private Cookies/Cache/IDE, Generated CSV/JSON/Duplicates, 88 Sprint/Audit `.md` Reports, Vendored `backend/yfinance/`) + `.gitignore` Hardening  
**Git Commit / Push Status:** **Not committed or pushed** (staged in index for user review)

---

## 1. Tracked-File Inventory Summary

- **Initial Tracked Files:** 408
- **Untracked in This Pass (Groups A–E):** 141 files (~47.6 MB+ removed from Git index via `git rm --cached`, preserved locally on disk)
- **Remaining Tracked Files:** 267

---

## 2. Removed / Untracked Files (Groups A–E — Approved)

All 141 files below were untracked from Git (`git rm --cached`) while preserving local copies on disk:

### Group A — Linter, Static Analysis & Debug Dumps
| File Path | Size | Reason for Untracking | App Dependency |
| :--- | :---: | :--- | :---: |
| `backend/bandit_results.json` | 43,987.0 KB | Massive Bandit static-analysis JSON dump | None |
| `backend/debug_signal_report.csv` | 2,284.8 KB | Large signal debugging CSV dump | None |
| `backend/ruff_unused_imports.txt` | 567.9 KB | Ruff unused-imports output dump | None |
| `ble001_summary.txt` | 283.3 KB | Ruff BLE001 summary text dump | None |
| `bandit_ruff.json` | 191.9 KB | Combined Bandit/Ruff JSON dump | None |
| `test.json` | 117.1 KB | Ad-hoc JSON test dump in root | None |
| `ble_main.txt` | 8.1 KB | Linter text dump in root | None |

### Group B — Private Cookies, Cache & Machine/IDE Config
| File Path | Size | Reason for Untracking | App Dependency |
| :--- | :---: | :--- | :---: |
| `backend/nse_cookies.json` | 2.2 KB | Live NSE session cookies (`PRIVATE`) | Local runtime |
| `backend/fii_cache.json` | 0.8 KB | Runtime FII/DII cache file | Local runtime |
| `.vscode/settings.json` | 0.3 KB | Machine-specific VS Code configuration | Local IDE |
| `.agents/AGENTS.md` | 0.6 KB | AI agent rules with local `F:\` drive paths | Local agent |

### Group C — Generated CSV/JSON Reports, Duplicate Manifest & Ad-Hoc SQL
| File Path | Size | Reason for Untracking | App Dependency |
| :--- | :---: | :--- | :---: |
| `backend/regime_performance_report.csv` | 1.7 KB | Generated pipeline report CSV | None |
| `backend/database_health_report.json` | 1.1 KB | Generated DB health snapshot | None |
| `backend/ablation_report.csv` | 0.7 KB | Generated ablation report CSV | None |
| `backend/feature_drift_report.csv` | 0.6 KB | Generated drift report CSV | None |
| `backend/feature_contribution_report.csv` | 0.5 KB | Generated contribution report CSV | None |
| `backend/requirements_utf8.txt` | 1.0 KB | Duplicate of `backend/requirements.txt` | None |
| `query.sql` | 0.7 KB | Ad-hoc SQL scratch file in root | None |

### Group D — Root & Backend Sprint/Audit Markdown Reports (88 files)
- Untracked **82 root-level generated audit/sprint `.md` files** (e.g., `SPRINT1_REPORT.md`–`SPRINT5_REPORT.md`, `DEAD_CODE_*.md`, `FALSE_POSITIVE_*.md`, `SYSTEM_STARTUP_REPORT.md`, etc.) while keeping `README.md`, `docs/`, and `reports/` trackable.
- Untracked **6 `backend/*.md` generated reports** (`ALPHA_STABILITY_REPORT.md`, `BACKTEST_REPORT_BANKNIFTY.md`, `BACKTEST_REPORT_NIFTY.md`, `ENSEMBLE_FORENSIC_REPORT.md`, `FEATURE_FAILURE_REPORT.md`, `FEATURE_REPAIR_REPORT.md`).

### Group E — Vendored `yfinance` & Untracked Clutter (35 files)
- Verified `yfinance==1.2.0` is installed in `backend/.venv` and listed in `backend/requirements.txt`.
- Untracked all **35 files** inside `backend/yfinance/` via `git rm -r --cached backend/yfinance` (preserved locally on disk).
- Ignored `backend/yfinance/`, `backend/endpoint_test_summary.json`, and accidental nested `backend/backend/` in `.gitignore`.

---

## 3. Remaining Large Tracked Files (> 500 KB)

| File Path | Size | Classification | Runtime Dependency |
| :--- | :---: | :---: | :--- |
| `backend/pipeline/models/NIFTY_horizon_1.joblib` | 716.1 KB | **KEEP** | Loaded by `backend/pipeline/stage6_ensemble.py` & `validation.py` |
| `backend/pipeline/models/NIFTY_horizon_3.joblib` | 698.1 KB | **KEEP** | Loaded by `backend/pipeline/stage6_ensemble.py` & `validation.py` |
| `backend/pipeline/models/NIFTY_horizon_10.joblib` | 696.5 KB | **KEEP** | Loaded by `backend/pipeline/stage6_ensemble.py` & `validation.py` |
| `backend/pipeline/models/NIFTY_horizon_5.joblib` | 690.8 KB | **KEEP** | Loaded by `backend/pipeline/stage6_ensemble.py` & `validation.py` |
| `frontend/package-lock.json` | 656.3 KB | **KEEP** | Standard npm dependency lockfile |

*(Note: `BANKNIFTY_hmm.joblib` at `3.0 KB` and `NIFTY_hmm.joblib` at `2.9 KB` are also required at runtime by `backend/pipeline/stage5_regime.py`.)*

---

## 4. Security & Privacy Findings

- **`.env` Files:** Clean — zero `.env` or `.env.*` files are tracked or present in Git commit history.
- **Session Cookies (`PRIVATE`):** `backend/nse_cookies.json` (`2.2 KB`) has now been untracked from the Git index (`git rm --cached`), though it remains in past Git commit history; recommend refreshing/rotating NSE cookies.
- **Hardcoded Dev Credential (`REVIEW`):** `backend/check_db.py` contains a hardcoded local PostgreSQL password instead of reading from `os.getenv("POSTGRES_PASSWORD")`.
- **Local Absolute Paths (`REVIEW`):** `backend/pipeline/run_institutional_validation.py` contains 2 `C:\Users\...` path references, and 12 tracked files (`.agents/AGENTS.md`, root audit `.md` files, etc.) reference `F:\ai-stock-platform`.

---

## 5. Updated `.gitignore`

Updated [`F:\ai-stock-platform\.gitignore`](file:///F:/ai-stock-platform/.gitignore) to:
- Remove duplicate Python/Node/PostgreSQL/env rules.
- Un-ignore `.github/` so `.github/workflows/` can be tracked if added.
- Ignore generated dumps, coverage artifacts, cookies/cache, IDE folders, and Excel exports (`bandit_results.json`, `bandit_ruff.json`, `ble001_summary.txt`, `ble_main.txt`, `ruff_unused_imports.txt`, `debug_signal_report.csv`, `test.json`, `*.xlsx`, `.coverage`, `coverage.xml`, `htmlcov/`, `frontend/build/`, `backend/nse_cookies.json`, `backend/fii_cache.json`, `backend/fetchers/fii_cache.json`, `.vscode/`, `.idea/`, `.agents/`).

---

## 6. Verification Results

- **Python Syntax & Backend Imports:** **PASS** — `py_compile` succeeded on `main.py`, `core/responses.py`, and `routes/market.py`; `import main` loaded `WealthQuant Market Intelligence API` with `46` routes.
- **Backend Unit Tests (Targeted Subset):** **12 passed** (`tests/test_options_pricing.py` and `tests/test_cache_single_flight.py`; global `fail-under=35%` coverage gate in `pytest.ini` reported 23.08% for this 2-file subset).
- **Frontend Production Build:** **PASS** — `npm.cmd run build` in `frontend/` compiled cleanly with only ESLint unused-variable/hook warnings (`build/` is gitignored).
- **Git Status:** All 141 approved files (Groups A–E) appear as `D` (staged for removal from Git index) and are ignored from untracked `??` status. Remaining tracked files: **267**. No commits or pushes were made.

---

## 7. Remaining Optional Recommendations

1. **Optional Security Polish:** Refactor `backend/check_db.py` to read `POSTGRES_PASSWORD` from `.env` instead of a hardcoded local dev password, and remove hardcoded `C:\Users\...` paths in `backend/pipeline/run_institutional_validation.py`.
2. **Local Disk Cleanup (Optional):** If you no longer need the untracked local copies of `backend/bandit_results.json` (44 MB), `backend/backend/`, or `backend/yfinance/` on disk, you may delete them manually when ready.
3. **Review & Commit:** Review `git status` and `git diff --cached`, then commit when ready.
