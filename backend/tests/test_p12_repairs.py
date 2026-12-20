"""
test_p12_repairs.py — Regression and Verification Tests for P0.12 Repairs.
Covers:
1. Removal of synthetic fallback candles (Checkpoint 2)
2. Macro context references & graceful fallback (Checkpoint 3)
3. Authenticated WebSocket streaming & security (Checkpoint 4)
"""

import asyncio
import json
import os
import time
from unittest.mock import patch

import fetchers.utils as utils
import jwt
import pandas as pd
import pytest
import websockets
from dotenv import dotenv_values
from fetchers.market import get_fii_dii
from fetchers.sentiment import get_global_markets
from fetchers.yfinance import _fetch_historical_fallback, fetch_ohlc_and_indicators

_ENV_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
)
_REAL_SECRET = dotenv_values(_ENV_PATH).get("JWT_SECRET_KEY") or os.environ.get(
    "JWT_SECRET_KEY"
)


def _make_token(payload: dict, expires_in: int = 3600) -> str:
    data = payload.copy()
    data["exp"] = time.time() + expires_in
    return jwt.encode(data, _REAL_SECRET, algorithm="HS256")


# ─────────────────────────────────────────────────────────────────────────────
# 1. CHECKPOINT 2: SYNTHETIC DATA AUDIT & REMOVAL TESTS
# ─────────────────────────────────────────────────────────────────────────────


def test_generate_fallback_df_is_prohibited():
    """Verify that calling _generate_fallback_df raises RuntimeError."""
    with pytest.raises(RuntimeError) as exc_info:
        utils._generate_fallback_df("NIFTY", "15m")
    assert "prohibited" in str(exc_info.value).lower()


def test_empty_provider_response_never_synthesizes_fake_candles():
    """Verify that when live yfinance returns empty DataFrame and DB has no data, DATA_UNAVAILABLE contract is returned."""
    with patch("yfinance.download", return_value=pd.DataFrame()):
        with patch("yfinance.Ticker.history", return_value=pd.DataFrame()):
            with patch(
                "fetchers.yfinance._fetch_historical_fallback",
                return_value=(pd.DataFrame(), False),
            ):
                res = fetch_ohlc_and_indicators("NONEXISTENT_XYZ", "15m")
                assert res.get("source") == "none"
                assert res.get("error") == "DATA_UNAVAILABLE"
                assert res.get("data_status") == "DATA_UNAVAILABLE"
                assert res.get("candles") == []
                assert res.get("ltp") is None


def test_historical_fallback_validates_invariants():
    """Verify that genuine historical fallback validates OHLCV invariants (H >= L, H >= C, L <= C, C > 0)."""
    # Test valid fallback returns True
    df, is_stale = _fetch_historical_fallback("NIFTY", "15m")
    if not df.empty:
        assert is_stale is True
        assert (df["High"] >= df["Low"]).all()
        assert (df["High"] >= df["Close"]).all()
        assert (df["Low"] <= df["Close"]).all()
        assert (df["Close"] > 0).all()
        assert (df["Volume"] >= 0).all()


# ─────────────────────────────────────────────────────────────────────────────
# 2. CHECKPOINT 3: MACRO CONTEXT VALIDATION TESTS
# ─────────────────────────────────────────────────────────────────────────────


def test_global_markets_has_global_syms():
    """Verify get_global_markets references _GLOBAL_SYMS and executes without NameError."""
    res = get_global_markets()
    assert isinstance(res, dict)
    assert "markets" in res
    assert "bullish_count" in res
    assert "bias" in res


def test_fii_dii_has_refresh_session():
    """Verify get_fii_dii references refresh_nse_session without NameError."""
    res = get_fii_dii()
    assert isinstance(res, dict)
    assert "fii_net" in res
    assert "dii_net" in res
    assert "combined" in res


def test_global_markets_graceful_degradation_on_failure():
    """Verify that provider failure in global markets degrades gracefully without raising."""
    with patch("yfinance.download", side_effect=Exception("Simulated Timeout")):
        with patch("cache.get", return_value=None):
            res = get_global_markets()
            assert isinstance(res, dict)
            assert "markets" in res


# ─────────────────────────────────────────────────────────────────────────────
# 3. CHECKPOINT 4: WEBSOCKET AUTHENTICATION & STREAMING TESTS
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.integration
@pytest.mark.asyncio
async def test_websocket_missing_token_rejected():
    """Verify unauthenticated WebSocket connection is closed with WS_1008_POLICY_VIOLATION."""
    uri = "ws://127.0.0.1:8000/ws/live/NIFTY"
    with pytest.raises(websockets.exceptions.InvalidStatus) as exc:
        async with websockets.connect(uri):
            pass
    assert "403" in str(exc.value) or "1008" in str(exc.value)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_websocket_invalid_token_rejected():
    """Verify WebSocket connection with malformed token is rejected."""
    uri = "ws://127.0.0.1:8000/ws/live/NIFTY?token=invalid_garbage_token"
    with pytest.raises(websockets.exceptions.InvalidStatus) as exc:
        async with websockets.connect(uri):
            pass
    assert "403" in str(exc.value) or "1008" in str(exc.value)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_websocket_expired_token_rejected():
    """Verify WebSocket connection with expired JWT is rejected."""
    expired_token = _make_token(
        payload={"sub": "trader", "roles": ["trader"]}, expires_in=-60
    )
    uri = f"ws://127.0.0.1:8000/ws/live/NIFTY?token={expired_token}"
    with pytest.raises(websockets.exceptions.InvalidStatus) as exc:
        async with websockets.connect(uri):
            pass
    assert "403" in str(exc.value) or "1008" in str(exc.value)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_websocket_valid_token_receives_data():
    """Verify authenticated WebSocket client receives sanitized genuine quote data."""
    valid_token = _make_token(payload={"sub": "test_user", "roles": ["trader"]})
    uri = f"ws://127.0.0.1:8000/ws/live/NIFTY?token={valid_token}"

    async with websockets.connect(uri) as ws:
        msg_raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
        msg = json.loads(msg_raw)
        assert msg["symbol"] == "NIFTY"
        assert "timestamp" in msg
        assert "data_status" in msg
        assert msg["data_status"] in ["LIVE", "STALE_DATA", "DATA_UNAVAILABLE"]
        if msg.get("ltp") is not None:
            assert isinstance(msg["ltp"], (int, float))
            assert msg["ltp"] > 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_websocket_invalid_symbol_handling():
    """Verify malformed symbol sends error message and cleanly terminates."""
    valid_token = _make_token(payload={"sub": "test_user", "roles": ["trader"]})
    uri = f"ws://127.0.0.1:8000/ws/live/INVALID_$$$___XYZ?token={valid_token}"

    async with websockets.connect(uri) as ws:
        msg_raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
        msg = json.loads(msg_raw)
        assert msg.get("error") == "INVALID_SYMBOL"
