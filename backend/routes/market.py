import asyncio
import json
import logging
import time
import traceback
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from core.responses import JSONResponse

import cache
from api.server import engines as gamma_engines
from api.server import fetch_live_metrics
from api.server import fetcher as gamma_fetcher
from core.thread_pools import yahoo_pool
from data_fetcher import (
    BREEZE_API_KEY,
    TRUEDATA_USER,
    fetch_market_breadth_unified,
    fetch_ohlc_and_indicators,
    get_ltp_with_fallback,
)
from data_fetchers import get_fii_dii_async, get_global_markets, get_india_vix
from institutional_detector import get_institutional_alerts
from pipeline.prediction_store import prediction_store
from prediction_engine import analyze_fii_trends
from signaldesk_engine import build_signaldesk

logger = logging.getLogger("wealthquant.routes.market")
router = APIRouter()

_MARKET_CTX_FALLBACKS = {
    "global": {"markets": {}, "bullish_count": 0, "total": 0, "bias": "MIXED"},
    "vix": {
        "vix": None,
        "change_pct": None,
        "regime": "UNKNOWN",
        "premium_multiplier": 1.0,
        "strategy_bias": "NEUTRAL",
        "history": [],
    },
    "fii_dii": {
        "fii_net": 0,
        "dii_net": 0,
        "combined": 0,
        "fii_bias": "NEUTRAL",
        "dii_bias": "NEUTRAL",
        "streak": 0,
        "streak_note": "",
        "note": "Data unavailable",
        "is_weekend": False,
        "history": [],
    },
}


@router.get("/api/market")
async def market():
    """Aggregated market overview with global indices, VIX, and FII/DII."""
    try:
        return {
            "global": await run_in_threadpool(get_global_markets),
            "vix": await run_in_threadpool(get_india_vix),
            "fii_dii": await get_fii_dii_async(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=str(e))


@router.get("/api/market-context")
async def market_context():
    """Concurrent fetch of global markets, India VIX, and FII/DII with 4s timeout protection and 60s caching."""
    cache_key = "market_context_v2"
    cached = cache.get(cache_key)
    if cached:
        return cached

    results = {}
    try:
        coros = [
            asyncio.wait_for(run_in_threadpool(get_global_markets), timeout=4.0),
            asyncio.wait_for(run_in_threadpool(get_india_vix), timeout=4.0),
            asyncio.wait_for(get_fii_dii_async(), timeout=8.0),
        ]
        res = await asyncio.gather(*coros, return_exceptions=True)

        for idx, key in enumerate(["global", "vix", "fii_dii"]):
            if isinstance(res[idx], Exception):
                logger.warning(f"[market-context] {key} failed or timed out: {res[idx]}")
                results[key] = _MARKET_CTX_FALLBACKS[key]
            else:
                results[key] = res[idx]

    except Exception as e:
        logger.error(f"[market-context] gather failed: {e}")
        for key in ["global", "vix", "fii_dii"]:
            results[key] = _MARKET_CTX_FALLBACKS[key]

    results["timestamp"] = datetime.now(timezone.utc).isoformat()
    cache.put(cache_key, results, 60)
    return results


@router.get("/api/adv-dec")
async def adv_dec():
    """Unified NSE+BSE advance/decline market breadth."""
    cache_key = "market_breadth_unified_v2"
    cached = cache.get(cache_key)
    if cached:
        return JSONResponse(content=cached)
    try:
        data = await run_in_threadpool(fetch_market_breadth_unified)
        cache.put(cache_key, data, cache.TTL_ADV_DEC)
        return JSONResponse(content=data)
    except Exception as e:
        traceback.print_exc()
        return JSONResponse(
            content={
                "nse": {},
                "bse": {},
                "error": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )


@router.get("/api/market/fii-analysis")
async def fii_analysis():
    """FII trend analysis."""
    try:
        return await analyze_fii_trends()
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=str(e))


@router.get("/api/fast-signal/{symbol}/{interval}")
async def fast_signal(symbol: str, interval: str = "5m"):
    """FAST endpoint — returns locked signal from PredictionStore or computes core signal."""
    symbol = symbol.upper()
    live_rec = prediction_store.get_live(symbol, interval, namespace="fast_signal")
    if live_rec and live_rec.data:
        res = dict(live_rec.data)
        try:
            loop = asyncio.get_running_loop()
            ltp_dict = await asyncio.wait_for(
                loop.run_in_executor(yahoo_pool, get_ltp_with_fallback, symbol),
                timeout=3.0,
            )
        except Exception:
            ltp_dict = {}
        res["price"] = ltp_dict.get("ltp") or res.get("price", 0)
        res["prediction_meta"] = live_rec.to_metadata()
        return JSONResponse(content=res)

    cache_key = f"fast_signal:{symbol}:{interval}"
    cached = cache.get(cache_key)
    if cached:
        return JSONResponse(content=cached)

    try:
        data = await run_in_threadpool(fetch_ohlc_and_indicators, symbol, interval)
        if data:
            cache.put(cache_key, data, cache.TTL_MULTI_TF)
            return JSONResponse(content=data)
        raise HTTPException(status_code=503, detail="Unable to fetch signal data")
    except Exception as e:
        logger.error(f"fast_signal failed for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/sources")
def data_sources():
    """Status of configured data sources."""
    return {
        "yfinance": {"status": "always_active", "type": "free"},
        "nse": {"status": "always_active", "type": "free"},
        "breeze": {
            "status": "active" if BREEZE_API_KEY else "not_configured",
            "type": "free_with_demat",
        },
        "truedata": {
            "status": "active" if TRUEDATA_USER else "not_configured",
            "type": "paid",
        },
    }


@router.get("/api/signal-desk/{symbol}/{interval}")
async def get_signal_desk_route(symbol: str, interval: str = "1d"):
    """Full quantitative signal desk payload with 60s TTL caching."""
    sym = symbol.upper()
    cache_key = f"signal_desk:{sym}:{interval}"
    cached = cache.get(cache_key)
    if cached:
        return JSONResponse(content=cached)
    try:
        data = await run_in_threadpool(build_signaldesk, sym, interval)
        if not data:
            raise HTTPException(
                status_code=500, detail="Signal desk failed to generate data"
            )
        cache.put(cache_key, data, 60)
        return JSONResponse(content=data)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Signal desk failed for {symbol}: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/institutional/{symbol}")
def get_institutional_route(symbol: str):
    """Institutional flow alerts."""
    try:
        return get_institutional_alerts(symbol.upper())
    except Exception as e:
        logger.error(f"Institutional alerts failed for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/gamma-squeeze/{symbol}")
def get_gamma_squeeze_route(symbol: str):
    """Gamma squeeze analysis for index option chains."""
    sym = symbol.upper()
    if sym not in gamma_engines:
        raise HTTPException(status_code=400, detail=f"Symbol {sym} not supported")

    raw = gamma_fetcher.fetch_chain(sym)
    if not raw:
        raise HTTPException(status_code=503, detail="NSE unavailable")

    spot, expiry, options = gamma_fetcher.parse_chain(raw, None)
    if spot == 0:
        raise HTTPException(status_code=503, detail="Invalid spot price from NSE")

    live_spot, prev_spot, volume_1min, avg_volume_20d, bid_ask_spread = (
        fetch_live_metrics(sym, spot)
    )

    gamma_engines[sym].analyze(
        chain_data=options,
        spot=live_spot,
        prev_spot=prev_spot,
        expiry_days=1.0,
        volume_1min=volume_1min,
        avg_volume_20d=avg_volume_20d,
        bid_ask_spread=bid_ask_spread,
    )
    return gamma_engines[sym].get_squeeze_summary()
