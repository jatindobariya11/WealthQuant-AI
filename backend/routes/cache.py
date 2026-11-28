import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from core.responses import JSONResponse

import cache
from core.limiter import limiter
from core.security import verify_token

logger = logging.getLogger("wealthquant.routes.cache")
router = APIRouter()


@router.get("/api/cache/status")
def cache_status():
    """Diagnostic: see what's cached and TTL remaining."""
    return cache.status()


@router.post("/api/cache/clear", dependencies=[Depends(verify_token)])
@limiter.limit("5/minute")
def cache_clear(request: Request):
    """Force-clear all caches for fresh data on next request."""
    cache.invalidate()
    return {"status": "cleared", "timestamp": datetime.now(timezone.utc).isoformat()}
