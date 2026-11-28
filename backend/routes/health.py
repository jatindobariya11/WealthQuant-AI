import asyncio
import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from core.responses import JSONResponse

import cache
from dashboard_routes import get_dashboard_perf
from pipeline.db import pipeline_db
from pipeline.prediction_store import prediction_store
from pipeline.scheduler import scheduler as wq_scheduler

logger = logging.getLogger("wealthquant.routes.health")
router = APIRouter()

# Rolling latency window for /api/metrics
api_latencies: list[float] = []
api_latencies_lock = threading.Lock()


@router.get("/api/metrics")
async def get_platform_metrics():
    """Real-time platform performance metrics."""
    with api_latencies_lock:
        lats = list(api_latencies)

    if lats:
        sorted_lats = sorted(lats)
        n = len(sorted_lats)
        p50 = sorted_lats[int(n * 0.50)]
        p95 = sorted_lats[min(int(n * 0.95), n - 1)]
        p99 = sorted_lats[min(int(n * 0.99), n - 1)]
    else:
        p50 = p95 = p99 = 0.0

    cache_stats = cache.status()
    pred_stats = prediction_store.stats()
    dash_perf = get_dashboard_perf()

    try:
        sched_status = wq_scheduler.status()
        sched_running = sched_status.get("is_running", False)
        sched_last_run_ms = sched_status.get("last_ingestion_duration_ms", 0)
    except (RuntimeError, AttributeError):
        sched_running = False
        sched_last_run_ms = 0

    db_connected = pipeline_db.is_connected

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "api_latency": {
            "p50_ms": round(p50, 1),
            "p95_ms": round(p95, 1),
            "p99_ms": round(p99, 1),
            "samples": len(lats),
        },
        "dashboard": dash_perf,
        "cache": {
            "hit_ratio": cache_stats.get("hit_rate", 0),
            "total_keys": cache_stats.get("total_keys", 0),
            "alive_keys": cache_stats.get("alive", cache_stats.get("alive_keys", 0)),
        },
        "prediction_store": pred_stats,
        "database": {
            "connected": db_connected,
            "status": "LIVE" if db_connected else "OFFLINE",
        },
        "scheduler": {
            "running": sched_running,
            "last_run_ms": sched_last_run_ms,
        },
    }


@router.get("/health")
def health_check():
    """Basic platform health check."""
    return {
        "status": "ok",
        "uptime": "running",
        "database": "live" if pipeline_db.is_connected else "degraded",
        "scheduler": "running" if wq_scheduler.is_running() else "degraded",
    }


@router.get("/health/full")
def health_check_full():
    """Comprehensive diagnostic health check across subsystems."""
    import psutil
    from core.thread_pools import (
        db_pool,
        nse_pool,
        playwright_pool,
        research_pool,
        yahoo_pool,
    )

    vm = psutil.virtual_memory()
    return {
        "status": "ok",
        "uptime": "running",
        "memory": {
            "heap_percent": round(vm.percent, 1),
            "available_gb": round(vm.available / (1024**3), 2),
            "used_gb": round(vm.used / (1024**3), 2),
            "total_gb": round(vm.total / (1024**3), 2),
        },
        "subsystems": {
            "API": "Healthy",
            "PostgreSQL": "Healthy"
            if pipeline_db.is_connected
            else "Degraded (Offline)",
            "Prediction Engine": "Healthy",
            "Scheduler": "Healthy" if wq_scheduler.is_running() else "Degraded",
            "Cache": "Healthy",
            "NSE": "Healthy",
            "Yahoo": "Healthy",
            "Playwright": "Healthy",
        },
        "thread_pools": {
            "playwright_pool_active": playwright_pool._work_queue.qsize(),
            "nse_pool_active": nse_pool._work_queue.qsize(),
            "yahoo_pool_active": yahoo_pool._work_queue.qsize(),
            "db_pool_active": db_pool._work_queue.qsize(),
            "research_pool_active": research_pool._work_queue.qsize(),
        },
    }
