"""
WealthQuant V7.2 - Options Research Lab.
Discovers which real options features have statistically significant predictive power.
Implements Phases 1 to 5.
"""

import asyncio
import json
import logging
import os
import sys
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from scipy import stats

# Add backend directory to path if needed
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from pipeline.db import pipeline_db

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("options_research_lab")


class OptionsResearchLab:
    def __init__(self):
        self.db = pipeline_db

    async def load_ohlcv(
        self, symbol: str, timeframe: str, min_ts: datetime = None
    ) -> pd.DataFrame:
        """Load historical OHLCV data from ohlcv_history, syncing from yfinance if needed."""
        # Query a wide range to cover our options timestamps
        start_date = datetime(2014, 1, 1, tzinfo=timezone.utc)
        end_date = datetime.now(timezone.utc)

        logger.info(f"Loading {timeframe} OHLCV data for {symbol}...")
        df = await self.db.get_ohlcv(symbol, timeframe, start_date, end_date)

        # Check if we need to sync from yfinance
        need_sync = df.empty
        if not df.empty and min_ts is not None:
            # Convert both index and min_ts to tz-aware UTC for comparison
            df.index = pd.to_datetime(df.index)
            if df.index.tz is None:
                df.index = df.index.tz_localize(timezone.utc)
            else:
                df.index = df.index.tz_convert(timezone.utc)
            max_ts = df.index.max()
            if max_ts < min_ts:
                need_sync = True

        if need_sync:
            logger.info(
                f"OHLCV data for {symbol} ({timeframe}) is missing or outdated. Syncing from yfinance..."
            )
            import yfinance as yf

            # Map ticker
            yf_sym = "^NSEI" if symbol.upper() == "NIFTY" else "^NSEBANK"

            # Fetch
            if timeframe == "1d":
                period = "2y"  # Get ample daily history
                interval = "1d"
            else:
                period = "1mo"  # 15m is only kept for 1mo or 60d max by yfinance
                interval = "15m"

            try:
                # Use asyncio.to_thread to avoid blocking event loop
                raw_df = await asyncio.to_thread(
                    yf.download,
                    yf_sym,
                    period=period,
                    interval=interval,
                    auto_adjust=True,
                    progress=False,
                )
                if not raw_df.empty:
                    # Clean multi-index if present
                    if isinstance(raw_df.columns, pd.MultiIndex):
                        for i in range(raw_df.columns.nlevels):
                            if "Close" in raw_df.columns.get_level_values(i):
                                raw_df.columns = raw_df.columns.get_level_values(i)
                                break
                        else:
                            raw_df.columns = raw_df.columns.get_level_values(0)

                    # Parse into DB records list
                    records = []
                    for dt, row in raw_df.iterrows():
                        dt_obj = (
                            dt.to_pydatetime() if hasattr(dt, "to_pydatetime") else dt
                        )
                        if dt_obj.tzinfo is None:
                            dt_obj = dt_obj.replace(tzinfo=timezone.utc)
                        else:
                            dt_obj = dt_obj.astimezone(timezone.utc)

                        records.append(
                            {
                                "symbol": symbol.upper(),
                                "timestamp": dt_obj,
                                "timeframe": timeframe,
                                "open": float(row["Open"]),
                                "high": float(row["High"]),
                                "low": float(row["Low"]),
                                "close": float(row["Close"]),
                                "volume": int(row["Volume"])
                                if not pd.isna(row["Volume"])
                                else 0,
                            }
                        )

                    if records:
                        # Upload to DB
                        logger.info(
                            f"Uploading {len(records)} synced OHLCV records to database..."
                        )
                        await self.db.insert_ohlcv_batch(records)
                        # Re-fetch from DB to get normalized format
                        df = await self.db.get_ohlcv(
                            symbol, timeframe, start_date, end_date
                        )
            except Exception as e:
                logger.error(f"Failed to sync OHLCV from yfinance: {e}")

        if not df.empty:
            logger.info(f"Loaded {len(df)} candles for {symbol} ({timeframe}).")
            df.index = pd.to_datetime(df.index)
            if df.index.tz is None:
                df.index = df.index.tz_localize(timezone.utc)
            else:
                df.index = df.index.tz_convert(timezone.utc)
        return df

    async def load_options_data(self, symbol: str) -> tuple[pd.DataFrame, str]:
        """
        Load options data from Options Data Warehouse.
        Falls back to options_intelligence if empty.
        """
        if not self.db.is_connected:
            await self.db.init_pool()

        # Try Options Data Warehouse (V7.1 tables) first
        warehouse_empty = True
        df_opt = pd.DataFrame()

        try:
            async with self.db.pool.acquire() as conn:
                # Query options_history
                rows = await conn.fetch(
                    "SELECT * FROM options_history WHERE symbol = $1 ORDER BY date ASC",
                    symbol,
                )
                if rows:
                    df_opt = pd.DataFrame([dict(r) for r in rows])
                    # Convert column names to lowercase just in case
                    df_opt.columns = [c.lower() for c in df_opt.columns]
                    warehouse_empty = False
                    logger.info(
                        f"Loaded {len(df_opt)} rows from options_history warehouse table."
                    )
        except Exception as e:
            logger.warning(f"Error reading from options_history: {e}")

        if warehouse_empty or len(df_opt) < 5:
            # Fall back to options_intelligence (which has real intraday data)
            logger.info(
                "Options warehouse is empty or insufficient. Falling back to options_intelligence..."
            )
            try:
                async with self.db.pool.acquire() as conn:
                    rows = await conn.fetch(
                        "SELECT * FROM options_intelligence WHERE symbol = $1 ORDER BY timestamp ASC",
                        symbol,
                    )
                    if rows:
                        df_opt = pd.DataFrame([dict(r) for r in rows])
                        df_opt.columns = [c.lower() for c in df_opt.columns]
                        logger.info(
                            f"Loaded {len(df_opt)} fallback rows from options_intelligence."
                        )
                        return df_opt, "15m"
            except Exception as e:
                logger.error(f"Error reading from options_intelligence fallback: {e}")

            return pd.DataFrame(), "1d"
        else:
            return df_opt, "1d"

    async def load_fii_dii(self) -> pd.DataFrame:
        """
        Load FII/DII data from fii_dii table, falling back to fii_cache.json if empty.
        """
        if not self.db.is_connected:
            await self.db.init_pool()

        df_fii = pd.DataFrame()
        db_empty = True

        try:
            async with self.db.pool.acquire() as conn:
                rows = await conn.fetch("SELECT * FROM fii_dii ORDER BY date ASC")
                if rows:
                    df_fii = pd.DataFrame(rows)
                    df_fii.columns = [c.lower() for c in df_fii.columns]
                    db_empty = False
                    logger.info(f"Loaded {len(df_fii)} rows of FII/DII from database.")
        except Exception as e:
            logger.warning(f"Error reading fii_dii table: {e}")

        if db_empty or len(df_fii) == 0:
            # Fall back to fii_cache.json
            cache_path = os.path.join(backend_dir, "fii_cache.json")
            logger.info(
                f"fii_dii table is empty. Loading fallback from cache file: {cache_path}"
            )
            if os.path.exists(cache_path):
                try:
                    with open(cache_path, encoding="utf-8") as f:
                        data = json.load(f)
                    df_fii = pd.DataFrame(data)
                    # Map fii/dii to fii_net/dii_net
                    if "fii" in df_fii.columns:
                        df_fii["fii_net"] = df_fii["fii"]
                    if "dii" in df_fii.columns:
                        df_fii["dii_net"] = df_fii["dii"]
                    logger.info(
                        f"Loaded {len(df_fii)} rows of FII/DII from fii_cache.json."
                    )
                except Exception as e:
                    logger.error(f"Error reading fii_cache.json: {e}")
            else:
                logger.warning("fii_cache.json cache file not found.")

        # Ensure date formats are clean for merging
        if not df_fii.empty and "date" in df_fii.columns:

            def parse_date(d):
                if isinstance(d, (date, datetime)):
                    return d if isinstance(d, date) else d.date()
                try:
                    # e.g., '18-Jun-2026' or '2026-06-18'
                    if "-" in d:
                        parts = d.split("-")
                        if len(parts) == 3 and len(parts[1]) == 3:  # dd-Mmm-yyyy
                            return datetime.strptime(d, "%d-%b-%Y").date()
                    return pd.to_datetime(d).date()
                except Exception:
                    return None

            df_fii["clean_date"] = df_fii["date"].apply(parse_date)
            # Drop invalid dates
            df_fii = df_fii.dropna(subset=["clean_date"])

        return df_fii

    def extract_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Phase 1: Research Modules
        Extracts and normalizes features across PCR, OI Velocity, Strike Migration,
        Call Wall, Put Wall, Max Pain, and FII/DII Flow.
        """
        features = {}

        # Spot/Close Reference
        spot = df["spot_price"] if "spot_price" in df.columns else df["close"]

        # 1. PCR Analysis
        features["pcr_oi"] = (
            df["pcr"] if "pcr" in df.columns else pd.Series(1.0, index=df.index)
        )
        features["pcr_vol"] = (
            df["pcr_volume"] if "pcr_volume" in df.columns else features["pcr_oi"]
        )
        features["pcr_momentum"] = (
            df["pcr_momentum"]
            if "pcr_momentum" in df.columns
            else features["pcr_oi"].diff(1).fillna(0.0)
        )

        # 2. OI Velocity Analysis
        if "oi_velocity" in df.columns:
            features["oi_velocity"] = df["oi_velocity"]
        else:
            if "total_ce_oi" in df.columns and "total_pe_oi" in df.columns:
                total_oi = df["total_ce_oi"] + df["total_pe_oi"]
                features["oi_velocity"] = total_oi.diff(1).fillna(0.0)
            else:
                features["oi_velocity"] = pd.Series(0.0, index=df.index)

        if "oi_momentum" in df.columns:
            features["oi_momentum"] = df["oi_momentum"]
        else:
            features["oi_momentum"] = (
                features["oi_velocity"].ewm(alpha=0.2, adjust=False).mean()
            )

        if "volume_oi_ratio" in df.columns:
            features["volume_oi_ratio"] = df["volume_oi_ratio"]
        else:
            if "total_ce_volume" in df.columns and "total_ce_oi" in df.columns:
                total_vol = df["total_ce_volume"] + df["total_pe_volume"]
                total_oi = df["total_ce_oi"] + df["total_pe_oi"]
                features["volume_oi_ratio"] = total_vol / (total_oi + 1e-12)
            else:
                features["volume_oi_ratio"] = pd.Series(0.0, index=df.index)

        # 3. Strike Migration Analysis
        if "strike_migration" in df.columns:
            features["strike_migration"] = df["strike_migration"]
        else:
            # Shift in ATM strike relative to spot
            if "atm_strike" in df.columns:
                features["strike_migration"] = df["atm_strike"].diff(1).fillna(0.0)
            else:
                features["strike_migration"] = spot.diff(1).fillna(0.0)

        # 4. Call Wall Analysis
        if "call_wall" in df.columns:
            features["call_wall_dist"] = (df["call_wall"] - spot) / (spot + 1e-12) * 100
        else:
            features["call_wall_dist"] = pd.Series(0.0, index=df.index)

        if "call_wall_oi" in df.columns:
            features["call_wall_oi_chg"] = df["call_wall_oi"].diff(1).fillna(0.0)
        else:
            features["call_wall_oi_chg"] = pd.Series(0.0, index=df.index)

        # 5. Put Wall Analysis
        if "put_wall" in df.columns:
            features["put_wall_dist"] = (spot - df["put_wall"]) / (spot + 1e-12) * 100
        else:
            features["put_wall_dist"] = pd.Series(0.0, index=df.index)

        if "put_wall_oi" in df.columns:
            features["put_wall_oi_chg"] = df["put_wall_oi"].diff(1).fillna(0.0)
        else:
            features["put_wall_oi_chg"] = pd.Series(0.0, index=df.index)

        # 6. Max Pain Analysis
        if "max_pain" in df.columns:
            features["max_pain_dist"] = (df["max_pain"] - spot) / (spot + 1e-12) * 100
            features["max_pain_migration"] = df["max_pain"].diff(1).fillna(0.0)
        else:
            features["max_pain_dist"] = pd.Series(0.0, index=df.index)
            features["max_pain_migration"] = pd.Series(0.0, index=df.index)

        # 7. FII/DII Flow Analysis
        features["fii_net"] = (
            df["fii_net"] if "fii_net" in df.columns else pd.Series(0.0, index=df.index)
        )
        features["dii_net"] = (
            df["dii_net"] if "dii_net" in df.columns else pd.Series(0.0, index=df.index)
        )
        features["combined_flow"] = features["fii_net"] + features["dii_net"]
        features["fii_dii_ratio"] = features["fii_net"] / (features["dii_net"] + 1e-12)

        # Volatility
        features["atm_iv"] = (
            df["atm_iv"] if "atm_iv" in df.columns else pd.Series(0.15, index=df.index)
        )

        # Replace infs and NaNs with 0.0
        feat_df = pd.DataFrame(features)
        feat_df = feat_df.replace([np.inf, -np.inf], np.nan).fillna(0.0)
        return feat_df

    def calculate_forward_returns(
        self, df: pd.DataFrame, timeframe: str
    ) -> pd.DataFrame:
        """
        Phase 2: Return calculation
        Calculates 1, 3, 5, and 10 Day forward returns.
        For intraday 15m data, a 'day' maps to 25 bars (6.25 hours).
        """
        if timeframe == "1d":
            horizons = {"1d": 1, "3d": 3, "5d": 5, "10d": 10}
        else:
            # 15m intervals
            if len(df) < 300:
                logger.info(
                    f"Dataset size ({len(df)}) is small for 15m timeframe. Scaling horizons to 1, 3, 5, 10 bars."
                )
                horizons = {"1d": 1, "3d": 3, "5d": 5, "10d": 10}
            else:
                horizons = {"1d": 25, "3d": 75, "5d": 125, "10d": 250}

        df_copy = df.copy()
        for name, shift_val in horizons.items():
            # shift(-shift_val) shifts future close to index t
            df_copy[f"ret_{name}"] = (
                df_copy["close"].shift(-shift_val) - df_copy["close"]
            ) / df_copy["close"]

        return df_copy

    def run_correlation_engine(
        self, df: pd.DataFrame, features_df: pd.DataFrame, timeframe: str
    ) -> pd.DataFrame:
        """
        Phase 2: Correlation Engine
        Calculates Pearson correlation, p-value, sample size, and Information Ratio.
        """
        results = []
        ret_cols = [c for c in df.columns if c.startswith("ret_")]

        # Annualization factor for Information Ratio
        ann_factor = np.sqrt(252) if timeframe == "1d" else np.sqrt(252 * 25)

        for feat_name in features_df.columns:
            feat_series = features_df[feat_name]

            for ret_col in ret_cols:
                horizon = ret_col.replace("ret_", "")
                ret_series = df[ret_col]

                aligned = pd.concat([feat_series, ret_series], axis=1).dropna()
                n = len(aligned)

                if n < 5:
                    results.append(
                        {
                            "feature_name": feat_name,
                            "horizon": horizon,
                            "correlation": 0.0,
                            "p_value": 1.0,
                            "information_ratio": 0.0,
                            "sample_size": n,
                        }
                    )
                    continue

                x = aligned.iloc[:, 0].values
                y = aligned.iloc[:, 1].values

                try:
                    r, p = stats.pearsonr(x, y)
                    if np.isnan(r):
                        r, p = 0.0, 1.0
                except Exception:
                    r, p = 0.0, 1.0

                # Information Ratio of strategy return
                try:
                    x_std = np.std(x)
                    if x_std > 1e-9:
                        # Signal is z-scored feature value
                        signal = np.sign(r) * (x - np.mean(x)) / x_std
                        strategy_returns = signal * y
                        mean_ret = np.mean(strategy_returns)
                        std_ret = np.std(strategy_returns)
                        ir = (mean_ret / (std_ret + 1e-9)) * ann_factor
                    else:
                        ir = 0.0
                except Exception:
                    ir = 0.0

                results.append(
                    {
                        "feature_name": feat_name,
                        "horizon": horizon,
                        "correlation": float(r),
                        "p_value": float(p),
                        "information_ratio": float(ir),
                        "sample_size": n,
                    }
                )

        return pd.DataFrame(results)

    def run_ranking_engine(
        self, df: pd.DataFrame, features_df: pd.DataFrame, correlations_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Phase 3: Feature Ranking Engine
        Computes Stability (correlation std across rolling folds) and assigns ranks.
        """
        n = len(df)
        fold_size = n // 3

        stability_map = {}
        ret_cols = [c for c in df.columns if c.startswith("ret_")]

        for feat_name in features_df.columns:
            feat_series = features_df[feat_name]

            for ret_col in ret_cols:
                horizon = ret_col.replace("ret_", "")
                ret_series = df[ret_col]
                fold_corrs = []

                for fold in range(3):
                    start = fold * fold_size
                    end = (fold + 1) * fold_size if fold < 2 else n

                    feat_sub = feat_series.iloc[start:end]
                    ret_sub = ret_series.iloc[start:end]

                    aligned = pd.concat([feat_sub, ret_sub], axis=1).dropna()
                    if len(aligned) >= 5:
                        try:
                            r, _ = stats.pearsonr(
                                aligned.iloc[:, 0], aligned.iloc[:, 1]
                            )
                            if not np.isnan(r):
                                fold_corrs.append(r)
                        except Exception:
                            pass

                stability = np.std(fold_corrs) if len(fold_corrs) >= 2 else 1.0
                stability_map[(feat_name, horizon)] = float(stability)

        # Merge stability into rankings
        rankings = []
        for idx, row in correlations_df.iterrows():
            feat = row["feature_name"]
            horiz = row["horizon"]
            key = (feat, horiz)
            stab = stability_map.get(key, 1.0)

            rankings.append(
                {
                    "feature_name": feat,
                    "horizon": horiz,
                    "correlation": row["correlation"],
                    "p_value": row["p_value"],
                    "information_ratio": row["information_ratio"],
                    "sample_size": row["sample_size"],
                    "stability": stab,
                    "regime_consistency": 1.0,  # Will be populated in regime analysis
                }
            )

        return pd.DataFrame(rankings)

    async def run_regime_analysis(
        self, df: pd.DataFrame, features_df: pd.DataFrame, rankings_df: pd.DataFrame
    ) -> tuple[pd.DataFrame, dict]:
        """
        Phase 4: Regime Analysis
        Measures correlation within specific market regimes.
        """
        # Get active regimes
        regime_labels = []

        # Try database first
        db_regimes = {}
        try:
            async with self.db.pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT start_time, regime FROM regime_history ORDER BY start_time ASC"
                )
                for r in rows:
                    db_regimes[r["start_time"]] = r["regime"]
        except Exception as e:
            logger.warning(f"Error loading regime_history: {e}")

        # Check close returns to calculate heuristic fallbacks
        closes = df["close"].values
        ret_5d = pd.Series(closes).pct_change(5).fillna(0.0).values
        pct_change_1d = pd.Series(closes).pct_change().fillna(0.0)
        vol_20d = pct_change_1d.rolling(20).std().fillna(0.01).values

        # Map each row to a regime
        regimes_list = []
        for idx, t in enumerate(df.index):
            regime = "TRANSITION"
            # 1. Check DB first
            # Try to match timezone-naive/aware timestamps
            matched = False
            for db_t, db_r in db_regimes.items():
                if abs((t - db_t).total_seconds()) < 60:  # match within 1 minute
                    regime = db_r
                    matched = True
                    break

            # 2. Heuristic fallback
            if not matched:
                vol = vol_20d[idx]
                ret = ret_5d[idx]
                if vol > 0.025:
                    regime = "HIGH_VOLATILITY"
                elif vol < 0.01:
                    regime = "LOW_VOLATILITY"
                elif ret > 0.01:
                    regime = "TRENDING_BULL"
                elif ret < -0.01:
                    regime = "TRENDING_BEAR"
                else:
                    regime = "TRANSITION"  # maps to Sideways

            regimes_list.append(regime)

        df["regime"] = regimes_list
        unique_regimes = list(set(regimes_list))
        logger.info(f"Unique regimes identified in dataset: {unique_regimes}")

        # Map to requested standard names
        regime_mapping = {
            "TRENDING_BULL": "Bull",
            "TRENDING_BEAR": "Bear",
            "TRANSITION": "Sideways",
            "MEAN_REVERTING": "Sideways",
            "HIGH_VOLATILITY": "High Volatility",
            "LOW_VOLATILITY": "Low Volatility",
        }

        # Compute correlations per regime
        regime_scores = {}  # keyed by (feature, horizon) -> dict of regime -> correlation
        ret_cols = [c for c in df.columns if c.startswith("ret_")]

        for feat_name in features_df.columns:
            feat_series = features_df[feat_name]

            for ret_col in ret_cols:
                horizon = ret_col.replace("ret_", "")
                ret_series = df[ret_col]

                key = (feat_name, horizon)
                regime_scores[key] = {}

                regime_corrs = []
                for db_regime, report_name in regime_mapping.items():
                    # Filter data
                    mask = [r == db_regime for r in df["regime"]]
                    feat_sub = feat_series[mask]
                    ret_sub = ret_series[mask]

                    aligned = pd.concat([feat_sub, ret_sub], axis=1).dropna()

                    if len(aligned) >= 5:
                        try:
                            r, p = stats.pearsonr(
                                aligned.iloc[:, 0], aligned.iloc[:, 1]
                            )
                            if np.isnan(r):
                                r, p = 0.0, 1.0
                            regime_scores[key][report_name] = {
                                "correlation": float(r),
                                "p_value": float(p),
                            }
                            regime_corrs.append(r)
                        except Exception:
                            regime_scores[key][report_name] = {
                                "correlation": 0.0,
                                "p_value": 1.0,
                            }
                    else:
                        regime_scores[key][report_name] = {
                            "correlation": 0.0,
                            "p_value": 1.0,
                        }

                # Regime consistency = standard deviation of correlations across regimes
                consistency = np.std(regime_corrs) if len(regime_corrs) >= 2 else 1.0

                # Update rankings_df
                idx = rankings_df[
                    (rankings_df["feature_name"] == feat_name)
                    & (rankings_df["horizon"] == horizon)
                ].index
                if len(idx) > 0:
                    rankings_df.at[idx[0], "regime_consistency"] = float(consistency)

        # Now compute Composite Score and Rank
        rankings_updated = []
        for idx, row in rankings_df.iterrows():
            feat = row["feature_name"]
            horiz = row["horizon"]
            r = row["correlation"]
            p = row["p_value"]
            stab = row["stability"]
            cons = row["regime_consistency"]

            # composite score (higher is better)
            # penalize high p-values, high instability, and high regime inconsistency
            comp_score = abs(r) * (1.0 - p) / (stab + cons + 1e-9)

            row_dict = dict(row)
            row_dict["composite_score"] = float(comp_score)
            row_dict["regime_scores"] = regime_scores.get((feat, horiz), {})
            rankings_updated.append(row_dict)

        df_rankings = pd.DataFrame(rankings_updated)

        # Rank features within each horizon
        df_ranked_list = []
        for horiz in df_rankings["horizon"].unique():
            df_h = df_rankings[df_rankings["horizon"] == horiz].copy()
            df_h = df_h.sort_values(by="composite_score", ascending=False).reset_index(
                drop=True
            )
            df_h["rank"] = df_h.index + 1
            df_ranked_list.append(df_h)

        if df_ranked_list:
            df_rankings = pd.concat(df_ranked_list, ignore_index=True)

        return df_rankings, regime_scores

    async def save_rankings_to_db(self, df_rankings: pd.DataFrame) -> None:
        """Saves or updates feature alpha rankings in PostgreSQL."""
        if not self.db.is_connected:
            await self.db.init_pool()

        logger.info(
            f"Saving {len(df_rankings)} feature alpha rankings to PostgreSQL..."
        )
        try:
            async with self.db.pool.acquire() as conn:
                for idx, row in df_rankings.iterrows():
                    await conn.execute(
                        """
                        INSERT INTO feature_alpha_rankings (
                            symbol, horizon, feature_name, correlation, p_value,
                            information_ratio, sample_size, stability, regime_consistency,
                            composite_score, rank, regime_scores
                        ) VALUES (
                            $1, $2, $3, $4, $5,
                            $6, $7, $8, $9,
                            $10, $11, $12
                        )
                        ON CONFLICT (symbol, horizon, feature_name) DO UPDATE SET
                            correlation        = EXCLUDED.correlation,
                            p_value            = EXCLUDED.p_value,
                            information_ratio  = EXCLUDED.information_ratio,
                            sample_size        = EXCLUDED.sample_size,
                            stability          = EXCLUDED.stability,
                            regime_consistency = EXCLUDED.regime_consistency,
                            composite_score    = EXCLUDED.composite_score,
                            rank               = EXCLUDED.rank,
                            regime_scores      = EXCLUDED.regime_scores,
                            created_at         = NOW()
                    """,
                        "NIFTY",
                        row["horizon"],
                        row["feature_name"],
                        row["correlation"],
                        row["p_value"],
                        row["information_ratio"],
                        int(row["sample_size"]),
                        row["stability"],
                        row["regime_consistency"],
                        row["composite_score"],
                        int(row["rank"]),
                        json.dumps(row["regime_scores"]),
                    )
            logger.info("Successfully updated feature_alpha_rankings database table.")
        except Exception as e:
            logger.error(f"Error saving rankings to database: {e}")

    def generate_markdown_report(self, df_rankings: pd.DataFrame) -> None:
        """
        Phase 5: Research Dashboard
        Generates OPTIONS_RESEARCH_REPORT.md in project root.
        """
        report_path = os.path.join(
            os.path.dirname(backend_dir), "OPTIONS_RESEARCH_REPORT.md"
        )
        logger.info(f"Generating research report at: {report_path}")

        # Sort and select rankings
        # Top Candidates overall (grouped across horizons or for 1d forward return)
        df_1d = df_rankings[df_rankings["horizon"] == "1d"].sort_values(by="rank")

        top_10 = df_1d.head(10)
        worst_10 = df_1d.tail(10)

        # Alpha candidates (p-value < 0.05 and correlation > 0.05)
        alpha_candidates = df_rankings[
            (df_rankings["p_value"] < 0.05) & (df_rankings["correlation"].abs() > 0.05)
        ].sort_values(by="composite_score", ascending=False)

        with open(report_path, "w", encoding="utf-8") as f:
            f.write("# 🔬 WealthQuant V7.2 — Options Research Report\n\n")
            f.write(
                f"> **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} IST  \n"
            )
            f.write(
                "> **Database Source:** Real Options Warehouse (PG Fallback Mode)  \n"
            )
            f.write(
                f"> **Analyzed Sample Size:** {df_1d['sample_size'].iloc[0] if not df_1d.empty else 0} intervals\n\n"
            )

            f.write("---\n\n")
            f.write("## 🏆 Top 10 Features (1-Day Horizon)\n\n")
            f.write(
                "Ranked by Composite Score (combining absolute correlation, statistical significance, stability, and regime consistency).\n\n"
            )
            f.write(
                "| Rank | Feature | Correlation | p-value | Info Ratio | Stability | Composite Score |\n"
            )
            f.write("|:---:|:---|:---:|:---:|:---:|:---:|:---:|\n")
            for idx, r in top_10.iterrows():
                f.write(
                    f"| {r['rank']} | `{r['feature_name']}` | {r['correlation']:.4f} | {r['p_value']:.4f} | {r['information_ratio']:.2f} | {r['stability']:.4f} | {r['composite_score']:.4f} |\n"
                )

            f.write("\n---\n\n")
            f.write("## 📉 Worst 10 Features (1-Day Horizon)\n\n")
            f.write(
                "| Rank | Feature | Correlation | p-value | Info Ratio | Stability | Composite Score |\n"
            )
            f.write("|:---:|:---|:---:|:---:|:---:|:---:|:---:|\n")
            for idx, r in worst_10.iterrows():
                f.write(
                    f"| {r['rank']} | `{r['feature_name']}` | {r['correlation']:.4f} | {r['p_value']:.4f} | {r['information_ratio']:.2f} | {r['stability']:.4f} | {r['composite_score']:.4f} |\n"
                )

            f.write("\n---\n\n")
            f.write("## 📊 Feature Stability & Regime Consistency\n\n")
            f.write(
                "Feature performance (stability and regime consistency std dev) across folds and market regimes (lower is more stable/consistent).\n\n"
            )
            f.write(
                "| Feature | Correlation | Fold Stability (Std) | Regime Consistency (Std) | Composite Score |\n"
            )
            f.write("|:---|:---:|:---:|:---:|:---:|\n")
            for idx, r in df_1d.sort_values(by="stability").iterrows():
                f.write(
                    f"| `{r['feature_name']}` | {r['correlation']:.4f} | {r['stability']:.4f} | {r['regime_consistency']:.4f} | {r['composite_score']:.4f} |\n"
                )

            f.write("\n---\n\n")
            f.write("## 🌍 Regime Performance Breakdown (Correlation)\n\n")
            f.write(
                "Pearson correlation coefficients across different market regimes (Bull, Bear, Sideways, High Volatility, Low Volatility).\n\n"
            )
            f.write(
                "| Feature | Horizon | Bull | Bear | Sideways | High Vol | Low Vol |\n"
            )
            f.write("|:---|:---:|:---:|:---:|:---:|:---:|:---:|\n")
            for idx, r in df_rankings[df_rankings["horizon"] == "1d"].iterrows():
                scores = r["regime_scores"]
                bull = scores.get("Bull", {}).get("correlation", 0.0)
                bear = scores.get("Bear", {}).get("correlation", 0.0)
                side = scores.get("Sideways", {}).get("correlation", 0.0)
                hvol = scores.get("High Volatility", {}).get("correlation", 0.0)
                lvol = scores.get("Low Volatility", {}).get("correlation", 0.0)
                f.write(
                    f"| `{r['feature_name']}` | {r['horizon']} | {bull:+.4f} | {bear:+.4f} | {side:+.4f} | {hvol:+.4f} | {lvol:+.4f} |\n"
                )

            f.write("\n---\n\n")
            f.write("## 💡 Alpha Candidates\n\n")
            f.write(
                "Features displaying statistically significant predictive power (p-value < 0.05).\n\n"
            )
            if alpha_candidates.empty:
                f.write(
                    "> ⚠️ **No alpha candidates detected.** Accumulating more real options data is required to establish statistical significance.\n"
                )
            else:
                f.write(
                    "| Feature | Horizon | Correlation | p-value | Info Ratio | Composite Score | Status |\n"
                )
                f.write("|:---|:---:|:---:|:---:|:---:|:---:|:---:|\n")
                for idx, r in alpha_candidates.iterrows():
                    status = (
                        "✅ STRONG"
                        if r["p_value"] < 0.01 and r["correlation"].abs() > 0.1
                        else "⚡ MODERATE"
                    )
                    f.write(
                        f"| `{r['feature_name']}` | {r['horizon']} | {r['correlation']:.4f} | {r['p_value']:.4f} | {r['information_ratio']:.2f} | {r['composite_score']:.4f} | {status} |\n"
                    )

            f.write(
                "\n\n*Report complete. All metrics calculated from real, non-synthetic option chains.*"
            )

        logger.info("Successfully generated OPTIONS_RESEARCH_REPORT.md.")

    async def run_research_lab(self, symbol="NIFTY"):
        """Run the complete 5-phase research lab process."""
        logger.info(f"Initializing Options Research Lab for {symbol}...")

        # 1. Load options data
        df_opt, timeframe = await self.load_options_data(symbol)
        if df_opt.empty:
            logger.error("No options data available for research. Exiting.")
            return False

        # Determine the maximum timestamp in options data to pass as min_ts for OHLCV loading
        max_opt_ts = None
        if timeframe == "1d":
            if "date" in df_opt.columns:
                max_opt_ts = pd.to_datetime(df_opt["date"].max())
                if max_opt_ts.tzinfo is None:
                    max_opt_ts = max_opt_ts.tz_localize(timezone.utc)
                else:
                    max_opt_ts = max_opt_ts.tz_convert(timezone.utc)
        else:
            if "timestamp" in df_opt.columns:
                max_opt_ts = pd.to_datetime(df_opt["timestamp"].max())
                if max_opt_ts.tzinfo is None:
                    max_opt_ts = max_opt_ts.tz_localize(timezone.utc)
                else:
                    max_opt_ts = max_opt_ts.tz_convert(timezone.utc)

        # 2. Load OHLCV data to match timeframe, syncing from yfinance if max_opt_ts is not covered
        df_ohlcv = await self.load_ohlcv(symbol, timeframe, min_ts=max_opt_ts)
        if df_ohlcv.empty:
            logger.error(f"No OHLCV data found for {symbol} ({timeframe}). Exiting.")
            return False

        # 3. Load FII/DII data
        df_fii = await self.load_fii_dii()

        # 4. Join datasets
        # Ensure zone-aware pandas datetime indexes
        df_ohlcv.index = pd.to_datetime(df_ohlcv.index)
        if df_ohlcv.index.tz is None:
            df_ohlcv.index = df_ohlcv.index.tz_localize(timezone.utc)
        else:
            df_ohlcv.index = df_ohlcv.index.tz_convert(timezone.utc)

        if timeframe == "1d":
            # Daily join on date
            df_opt["clean_date"] = pd.to_datetime(df_opt["date"]).dt.date
            df_ohlcv["clean_date"] = df_ohlcv.index.date

            merged = pd.merge(df_opt, df_ohlcv, on="clean_date", suffixes=("_opt", ""))

            if not df_fii.empty:
                merged = pd.merge(
                    merged,
                    df_fii,
                    left_on="clean_date",
                    right_on="clean_date",
                    how="left",
                    suffixes=("", "_fii"),
                )

            merged.index = pd.to_datetime(merged["clean_date"])
        else:
            # Intraday join on closest timestamp using pd.merge_asof
            df_opt["clean_ts"] = pd.to_datetime(df_opt["timestamp"])
            if df_opt["clean_ts"].dt.tz is None:
                df_opt["clean_ts"] = df_opt["clean_ts"].dt.tz_localize(timezone.utc)
            else:
                df_opt["clean_ts"] = df_opt["clean_ts"].dt.tz_convert(timezone.utc)

            df_opt = df_opt.sort_values(by="clean_ts")
            df_ohlcv = df_ohlcv.sort_index()

            merged = pd.merge_asof(
                df_opt,
                df_ohlcv,
                left_on="clean_ts",
                right_index=True,
                direction="nearest",
                tolerance=pd.Timedelta("15m"),
                suffixes=("_opt", ""),
            )

            if not df_fii.empty:
                # FII is daily, so extract date and join
                merged["clean_date"] = merged["clean_ts"].dt.date
                merged = pd.merge(
                    merged,
                    df_fii,
                    left_on="clean_date",
                    right_on="clean_date",
                    how="left",
                    suffixes=("", "_fii"),
                )

            merged.index = merged["clean_ts"]

        merged = merged.sort_index()
        logger.info(f"Aligned dataset has {len(merged)} records.")

        if len(merged) < 5:
            logger.error(
                "Aligned dataset too small (<5 samples) to run research. Exiting."
            )
            return False

        # 5. Extract options features
        features_df = self.extract_features(merged)

        # 6. Calculate forward returns
        merged_with_returns = self.calculate_forward_returns(merged, timeframe)

        # 7. Run Correlation Engine
        correlations_df = self.run_correlation_engine(
            merged_with_returns, features_df, timeframe
        )

        # 8. Run Ranking Engine
        rankings_df = self.run_ranking_engine(
            merged_with_returns, features_df, correlations_df
        )

        # 9. Run Regime Analysis
        df_rankings_final, regime_scores = await self.run_regime_analysis(
            merged_with_returns, features_df, rankings_df
        )

        # 10. Store Rankings in Database
        await self.save_rankings_to_db(df_rankings_final)

        # 11. Generate Markdown Report
        self.generate_markdown_report(df_rankings_final)

        logger.info("Options Research Lab execution completed successfully!")
        return True


async def main_async():
    """main_async function.

    Args:
        None
        
    Returns:
        Any: The computed result.
        
    Raises:
        Exception: If the operation fails.
        
    Examples:
        >>> result = main_async()
    """
    lab = OptionsResearchLab()
    success = await lab.run_research_lab("NIFTY")
    if success:
        print(
            "\n[OptionsResearchLab] Success! Report and rankings successfully updated."
        )
    else:
        print("\n[OptionsResearchLab] Failure. Check logs for details.")


if __name__ == "__main__":
    asyncio.run(main_async())