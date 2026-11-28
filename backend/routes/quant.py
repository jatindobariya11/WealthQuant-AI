import asyncio
import json
import logging
import time
import traceback
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from core.responses import JSONResponse

import cache
from constants import NIFTY_50
from core.shared_features import *
from quant_mtf_engine import run_quant_mtf_engine, scan_with_quant_engine
from screener import run_screener, sector_summary

logger = logging.getLogger("wealthquant.routes.quant")
router = APIRouter()


@router.get("/api/screener")
async def screener():
    """Scan NIFTY 50 universe and return trading signals + sector breakdown."""
    try:
        df = await run_in_threadpool(run_screener)
        if df.empty:
            return {
                "stocks": [],
                "summary": {
                    "total": 0,
                    "buy": 0,
                    "sell": 0,
                    "wait": 0,
                    "scanned": 50,
                    "failed": 0,
                },
                "sectors": [],
            }

        meta = getattr(df, "attrs", {}).get("_meta", {})
        return {
            "stocks": df.to_dict("records"),
            "summary": {
                "total": len(df),
                "buy": int((df["signal"] == "BUY").sum()),
                "sell": int((df["signal"] == "SELL").sum()),
                "wait": int((df["signal"] == "WAIT").sum()),
                "scanned": meta.get("scanned", 50),
                "failed": meta.get("failed", 0),
            },
            "sectors": sector_summary(df),
        }
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=str(e))


@router.get("/api/quant/scan/nifty50")
async def quant_scan_nifty(
    ema_len: int = Query(50), rsi_len: int = Query(14), risk_reward: float = Query(2.0)
):
    """Async-wrapped scan of Nifty 50 constituents with 60s caching."""
    cache_key = f"quant_scan_nifty:{ema_len}:{rsi_len}:{risk_reward}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    try:
        df = await run_in_threadpool(
            scan_with_quant_engine, NIFTY_50, ema_len, rsi_len, risk_reward
        )
        if df.empty:
            res = {"stocks": [], "total": 0}
        else:
            df = df.replace([float("inf"), float("-inf")], 0.0).fillna(0.0)
            res = {"stocks": df.to_dict("records"), "total": len(df)}
        cache.put(cache_key, res, 60)
        return res
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=str(e))


@router.get("/api/quant/scan/indices")
async def quant_scan_indices(
    ema_len: int = Query(50), rsi_len: int = Query(14), risk_reward: float = Query(2.0)
):
    """Scan major NSE indices with 60s caching."""
    cache_key = f"quant_scan_indices:{ema_len}:{rsi_len}:{risk_reward}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    INDICES = ["^NSEI", "^NSEBANK", "^CNXFIN", "^NSEMDCP50", "^BSESN"]
    try:
        df = await run_in_threadpool(
            scan_with_quant_engine, INDICES, ema_len, rsi_len, risk_reward
        )
        if df.empty:
            res = {"stocks": [], "total": 0}
        else:
            df = df.replace([float("inf"), float("-inf")], 0.0).fillna(0.0)
            res = {"stocks": df.to_dict("records"), "total": len(df)}
        cache.put(cache_key, res, 60)
        return res
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=str(e))


@router.get("/api/quant/{symbol}")
async def quant_single(
    symbol: str,
    ema_len: int = Query(50),
    rsi_len: int = Query(14),
    risk_reward: float = Query(2.0),
):
    """Run MTF quant engine for a single symbol with 60s caching."""
    sym = symbol.upper()
    cache_key = f"quant_single:{sym}:{ema_len}:{rsi_len}:{risk_reward}"
    cached = cache.get(cache_key)
    if cached:
        return cached
    try:
        data = await run_in_threadpool(
            run_quant_mtf_engine, sym, ema_len, rsi_len, risk_reward
        )
        if data:
            cache.put(cache_key, data, 60)
        return data
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=str(e))
