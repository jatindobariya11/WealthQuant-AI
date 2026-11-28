"""
WealthQuant Backtest & Walk Forward Validation runner.
Executes rolling validation splits, performs Monte Carlo edge testing,
and saves results to PostgreSQL.
"""

import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

import yfinance as yf

# Ensure path includes backend so we can import packages
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.db import pipeline_db
from pipeline.validation import WalkForwardValidator

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("run_backtest_validation")


def map_yf_symbol(symbol: str) -> str:
    """map_yf_symbol function.

    Args:
        symbol (Any): Parameter symbol.
        
    Returns:
        Any: The computed result.
        
    Raises:
        Exception: If the operation fails.
        
    Examples:
        >>> result = map_yf_symbol()
    """
    s = symbol.upper()
    if s == "NIFTY":
        return "^NSEI"
    if s == "BANKNIFTY":
        return "^NSEBANK"
    return s


async def get_ohlcv_data(symbol: str, timeframe: str) -> pd.DataFrame:
    """
    Retrieves OHLCV data from PostgreSQL database or falls back to downloading
    directly from yfinance.
    """
    symbol = symbol.upper()

    # 1. Try to load from database first
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=730)  # 2 years lookback

    df = pd.DataFrame()
    if pipeline_db.is_connected:
        try:
            logger.info(f"Checking database for historical data of {symbol}...")
            df = await pipeline_db.get_ohlcv(symbol, timeframe, start_date, end_date)
        except Exception as e:
            logger.warning(f"Error loading from database: {e}")

    # 2. Fallback: Download via yfinance if database has no records
    if df.empty:
        yf_sym = map_yf_symbol(symbol)
        period = "2y" if timeframe == "1d" else "60d"
        logger.info(
            f"No records found in database. Downloading {yf_sym} ({timeframe}) from yfinance..."
        )
        try:
            raw_df = yf.download(
                yf_sym,
                period=period,
                interval=timeframe,
                auto_adjust=True,
                progress=False,
            )
            if not raw_df.empty:
                # Clean columns
                if isinstance(raw_df.columns, pd.MultiIndex):
                    for i in range(raw_df.columns.nlevels):
                        if "Close" in raw_df.columns.get_level_values(i):
                            raw_df.columns = raw_df.columns.get_level_values(i)
                            break
                    else:
                        raw_df.columns = raw_df.columns.get_level_values(0)

                # Lowercase columns to match database schema expectations
                df = pd.DataFrame(index=raw_df.index)
                df["open"] = raw_df["Open"].astype(float)
                df["high"] = raw_df["High"].astype(float)
                df["low"] = raw_df["Low"].astype(float)
                df["close"] = raw_df["Close"].astype(float)
                df["volume"] = raw_df["Volume"].astype(float)

                # If connected, upload this history to database for future speed
                if pipeline_db.is_connected:
                    records = []
                    for dt, row in df.iterrows():
                        dt_obj = (
                            dt.to_pydatetime() if hasattr(dt, "to_pydatetime") else dt
                        )
                        if dt_obj.tzinfo is None:
                            dt_obj = dt_obj.replace(tzinfo=timezone.utc)

                        records.append(
                            {
                                "symbol": symbol,
                                "timestamp": dt_obj,
                                "timeframe": timeframe,
                                "open": row["open"],
                                "high": row["high"],
                                "low": row["low"],
                                "close": row["close"],
                                "volume": int(row["volume"]),
                            }
                        )
                    await pipeline_db.insert_ohlcv_batch(records)
                    logger.info(f"Uploaded {len(records)} records to database.")
        except Exception as e:
            logger.error(f"Failed to download history from yfinance: {e}")

    return df


async def main():
    """main function.

    Args:
        None
        
    Returns:
        Any: The computed result.
        
    Raises:
        Exception: If the operation fails.
        
    Examples:
        >>> result = main()
    """
    parser = argparse.ArgumentParser(
        description="WealthQuant Backtesting & Validation Command Line Interface."
    )
    parser.add_argument(
        "--symbol", default="NIFTY", help="Symbol to validate (default: NIFTY)"
    )
    parser.add_argument(
        "--timeframe",
        default="15m",
        choices=["15m", "1h", "1d"],
        help="Timeframe (default: 15m)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000000.0,
        help="Initial capital (default: 10,000,000 INR)",
    )

    parser.add_argument(
        "--folds", type=int, default=4, help="Number of rolling folds (default: 4)"
    )
    parser.add_argument(
        "--train_bars",
        type=int,
        default=500,
        help="Folds training window bars (default: 500)",
    )
    parser.add_argument(
        "--test_bars",
        type=int,
        default=100,
        help="Folds testing window bars (default: 100)",
    )
    parser.add_argument(
        "--order_type",
        default="INTRADAY",
        choices=["INTRADAY", "DELIVERY"],
        help="Transaction costs type (default: INTRADAY)",
    )
    parser.add_argument(
        "--kelly_cap",
        type=float,
        default=0.10,
        help="Enforced Kelly sizing cap (default: 10%)",
    )

    args = parser.parse_args()

    logger.info("Initializing database connection pool...")
    # Initialize connection to PostgreSQL
    await pipeline_db.init_pool()

    # Load OHLCV
    df = await get_ohlcv_data(args.symbol, args.timeframe)
    if df.empty:
        logger.error(f"Failed to retrieve OHLCV history for {args.symbol}. Exiting.")
        await pipeline_db.close()
        sys.exit(1)

    logger.info(f"Loaded {len(df)} bars of historical prices.")

    # 1. Run Walk Forward Validation Folds
    validator = WalkForwardValidator(
        initial_capital=args.capital,
        order_type=args.order_type,
        kelly_cap=args.kelly_cap,
    )

    wfw_res = await validator.run_walk_forward(
        df,
        symbol=args.symbol,
        timeframe=args.timeframe,
        train_bars=args.train_bars,
        test_bars=args.test_bars,
        n_folds=args.folds,
    )

    # 2. Run Monte Carlo Simulation on out-of-sample trades
    logger.info("Executing Monte Carlo Bootstrap simulations...")
    mc_res = validator.run_monte_carlo(
        wfw_res["trades_pnl"], n_simulations=500, ruin_threshold_pct=0.30
    )

    # 3. Print Results Summary Report
    print("\n" + "=" * 80)
    print("               WEALTHQUANT STABILITY & EDGE VALIDATION REPORT")
    print("=" * 80)
    print(f"Symbol:                   {args.symbol.upper()}")
    print(f"Timeframe:                {args.timeframe}")
    print(f"Rolling Validation Folds: {args.folds}")
    print(f"Train/Test Window Size:   {args.train_bars} / {args.test_bars} bars")
    print(f"Order Type / Sizing Cap:  {args.order_type} / {args.kelly_cap * 100}%")
    print("-" * 80)
    print(
        f"OOS Return (Aggregated):  {wfw_res['metrics']['overall_return'] * 100:.2f}%"
    )
    print(
        f"OOS Max Drawdown:         {wfw_res['metrics']['overall_max_drawdown'] * 100:.2f}%"
    )
    print(
        f"OOS Target Accuracy:      {wfw_res['metrics']['overall_accuracy'] * 100:.2f}%"
    )
    print(f"OOS Target F1-Score:      {wfw_res['metrics']['overall_f1']:.4f}")
    print("-" * 80)
    print(f"Monte Carlo Simulations:  {mc_res['n_simulations']}")
    print(f"Probability of Ruin (30%): {mc_res['probability_of_ruin'] * 100:.2f}%")
    print(
        f"Bootstrap Expected Tail Loss (CVaR 95%): {mc_res['expected_shortfall_95'] * 100:.2f}%"
    )
    print(f"Statistical Edge p-Value: {mc_res['p_value']:.4f}")
    print(f"Edge Statistically Significant: {mc_res['statistically_significant']}")
    print("=" * 80 + "\n")

    # Close DB connection pool
    await pipeline_db.close()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())