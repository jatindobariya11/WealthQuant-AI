"""
WealthQuant Live Market WebSocket Streamer.
Provides real-time authenticated price and market quote updates to Dashboard clients.
"""

import asyncio
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from constants import NIFTY_50
from core.security import verify_token_websocket
from data_fetchers import get_ltp_with_fallback

logger = logging.getLogger("wealthquant.routes.websocket")

router = APIRouter(tags=["websocket"])

SUPPORTED_INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"}
SUPPORTED_SYMBOLS = SUPPORTED_INDICES.union(set(NIFTY_50))


def _is_valid_symbol(sym: str) -> bool:
    """Validate instrument symbol format and allowed universe."""
    if not sym or not isinstance(sym, str):
        return False
    s = sym.strip().upper()
    if s in SUPPORTED_SYMBOLS:
        return True
    # Allow valid uppercase stock tickers (e.g. RELIANCE, TCS)
    if s.isalnum() and 2 <= len(s) <= 15:
        return True
    return False


@router.websocket("/ws/live/{symbol}")
async def websocket_live_route(websocket: WebSocket, symbol: str):
    """
    Authenticated WebSocket endpoint for live quote streaming.
    Clients connect via: ws://<host>:8000/ws/live/{symbol}?token=<jwt>
    Streams sanitized canonical quotes without making duplicate provider requests.
    """
    # 1. Enforce JWT authentication
    user_payload = await verify_token_websocket(websocket)
    if not user_payload:
        # Connection closed with WS_1008_POLICY_VIOLATION by verify_token_websocket
        return

    sym = symbol.strip().upper()

    # 2. Validate instrument symbol
    if not _is_valid_symbol(sym):
        logger.warning(f"WebSocket rejected for invalid symbol: {sym}")
        await websocket.accept()
        await websocket.send_json(
            {
                "symbol": sym,
                "error": "INVALID_SYMBOL",
                "detail": f"Unsupported or malformed instrument symbol '{sym}'",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        await websocket.close(code=status.WS_1003_UNSUPPORTED_DATA)
        return

    # 3. Accept valid client
    await websocket.accept()
    logger.info(
        f"WebSocket client connected for {sym} (user: {user_payload.get('sub', 'unknown')})"
    )

    try:
        while True:
            # 4. Fetch canonical quote from existing caching layer
            quote = get_ltp_with_fallback(sym)
            ltp = quote.get("ltp") if isinstance(quote, dict) else None
            source = (
                quote.get("source", "unknown") if isinstance(quote, dict) else "unknown"
            )
            is_stale = (
                quote.get("is_stale", False) if isinstance(quote, dict) else False
            )

            # Determine explicit data status
            if ltp is not None and source != "none" and not quote.get("error"):
                status_str = "STALE_DATA" if is_stale else "LIVE"
            else:
                status_str = "DATA_UNAVAILABLE"
                ltp = None

            payload = {
                "symbol": sym,
                "ltp": ltp,
                "source": source,
                "data_status": status_str,
                "is_stale": is_stale,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

            if isinstance(quote, dict) and "error" in quote and quote["error"]:
                payload["error"] = quote["error"]

            await websocket.send_json(payload)
            await asyncio.sleep(3.0)

    except WebSocketDisconnect:
        logger.info(f"WebSocket client disconnected for {sym}")
    except asyncio.CancelledError:
        logger.info(f"WebSocket streaming cancelled for {sym}")
    except Exception as e:
        logger.error(f"WebSocket stream error for {sym}: {e}")
        try:
            await websocket.send_json(
                {
                    "symbol": sym,
                    "error": "STREAM_ERROR",
                    "detail": "Internal streaming failure",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
        except Exception:
            pass
