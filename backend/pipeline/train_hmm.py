import logging
import os
import sys

import joblib
import numpy as np
import pandas as pd

import yfinance as yf

# Ensure path includes backend so we can import from core
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.shared_features import compute_adx, compute_rsi, compute_volume_ratio
from pipeline.config import REGIME_CONFIG

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("train_hmm")

# Ensure models directory exists
MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
os.makedirs(MODELS_DIR, exist_ok=True)


def train_hmm_for_symbol(symbol: str, yf_sym: str):
    """train_hmm_for_symbol function.

    Args:
        symbol (Any): Parameter symbol.
        yf_sym (Any): Parameter yf_sym.
        
    Returns:
        Any: The computed result.
        
    Raises:
        Exception: If the operation fails.
        
    Examples:
        >>> result = train_hmm_for_symbol()
    """
    logger.info(f"Training HMM regime model for {symbol} (Yahoo Symbol: {yf_sym})...")

    # Download 2 years of daily data
    df = yf.download(
        yf_sym, period="2y", interval="1d", progress=False, auto_adjust=True
    )
    if df.empty or len(df) < 50:
        logger.error(f"Failed to fetch sufficient data for {symbol}")
        return False

    if isinstance(df.columns, pd.MultiIndex):
        for i in range(df.columns.nlevels):
            if "Close" in df.columns.get_level_values(i):
                df.columns = df.columns.get_level_values(i)
                break
        else:
            df.columns = df.columns.get_level_values(0)

    # Convert columns to lowercase for consistency
    df.columns = [c.lower() for c in df.columns]

    # 1. Feature Engineering (Training features)
    hist_close = df["close"].values
    hist_high = df["high"].values
    hist_low = df["low"].values
    hist_vol = df["volume"].values

    # 5-d returns
    h_ret_5d = pd.Series(hist_close).pct_change(5).fillna(0.0).values

    # 20-d volatility
    pct_change_1d = pd.Series(hist_close).pct_change().fillna(0.0)
    h_vol_20d = pct_change_1d.rolling(20).std().fillna(0.01).values

    # Volume ratio
    h_vol_ratio = compute_volume_ratio(df["volume"]).values

    # RSI and ADX
    h_rsi = compute_rsi(df["close"]).fillna(50.0).values
    h_adx = compute_adx(df["high"], df["low"], df["close"]).fillna(20.0).values

    # Stack features: matching feature order in Stage 5 Regime detection
    # X columns: returns_5d, volatility_20d, volume_ratio, adx, rsi_14
    X = np.column_stack([h_ret_5d, h_vol_20d, h_vol_ratio, h_adx, h_rsi])

    # Handle NaN or Inf values
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)

    # 2. Fit HMM model
    try:
        from hmmlearn import hmm
    except ImportError:
        logger.error("hmmlearn package is not installed. Please install it using pip.")
        return False

    n_regimes = REGIME_CONFIG.get("n_regimes", 6)
    model = hmm.GaussianHMM(
        n_components=n_regimes,
        covariance_type=REGIME_CONFIG.get("hmm_covariance_type", "full"),
        n_iter=REGIME_CONFIG.get("n_hmm_iterations", 100),
        random_state=42,
    )

    logger.info(f"Fitting GaussianHMM model with {n_regimes} components...")
    model.fit(X)

    # Save the model
    model_path = os.path.join(MODELS_DIR, f"{symbol.upper()}_hmm.joblib")
    joblib.dump(model, model_path)
    logger.info(f"Successfully saved trained HMM model to {model_path}")
    return True


if __name__ == "__main__":
    train_hmm_for_symbol("NIFTY", "^NSEI")
    train_hmm_for_symbol("BANKNIFTY", "^NSEBANK")
    logger.info("Regime training run complete.")