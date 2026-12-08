import json
import logging
import os
from datetime import datetime, timezone

import cache as C
import cache as _cache
import yfinance as yf
from core.shared_features import *

from .config import *
from .nse import _nse_get

logger = logging.getLogger("fetchers.market")


def fetch_fii_dii() -> dict:
    """
    FII/DII net buy/sell flows from NSE.
    """
    cached = _cache.get("fii_dii_v2")
    if cached is not None:
        return cached

    try:
        raw = _nse_get("https://www.nseindia.com/api/fiidiiTradeReact")

        def parse(v):
            try:
                return float(str(v).replace(",", "").replace(" ", "").replace("−", "-"))
            except Exception:
                return 0.0

        fii_net = fii_buy = fii_sell = 0.0
        dii_net = dii_buy = dii_sell = 0.0

        for row in raw:
            cat = str(row.get("category", "")).upper()
            net = parse(
                row.get("netValue")
                or row.get("netBuy")
                or row.get("netPurchase")
                or row.get("net", 0)
            )
            buy = parse(row.get("buyValue") or row.get("buy") or row.get("purchase", 0))
            sell = parse(row.get("sellValue") or row.get("sell", 0))

            if "FII" in cat or "FPI" in cat:
                fii_net += net
                fii_buy += buy
                fii_sell += sell
            elif "DII" in cat:
                dii_net += net
                dii_buy += buy
                dii_sell += sell

        result = {
            "source": "nse",
            "fii_net": round(fii_net, 2),
            "fii_buy": round(fii_buy, 2),
            "fii_sell": round(fii_sell, 2),
            "dii_net": round(dii_net, 2),
            "dii_buy": round(dii_buy, 2),
            "dii_sell": round(dii_sell, 2),
            "combined_net": round(fii_net + dii_net, 2),
            "sentiment": "bullish" if (fii_net + dii_net) > 0 else "bearish",
        }
        _cache.put(
            "fii_dii_v2", result, _cache.TTL_FII
        )  # Consistent TTL with main endpoint
        return result
    except Exception as e:
        logger.error(f"FII/DII fetch failed: {e}")
        return {"source": "nse", "error": str(e)}


def fetch_adv_dec() -> dict:
    """
    Market breadth — advances, declines, unchanged from NSE.
    """
    cached = _cache.get("adv_dec_v2")
    if cached is not None:
        return cached

    try:
        # Primary: allIndices API has reliable advance/decline data
        adv = dec = unch = 0
        try:
            data = _nse_get("https://www.nseindia.com/api/allIndices")
            items = data.get("data", []) if isinstance(data, dict) else []
            for item in items:
                idx_name = (item.get("indexSymbol") or item.get("index") or "").upper()
                if idx_name in ("NIFTY 50", "NIFTY50"):
                    # advances/declines can be int or dict with 'value' key
                    def _safe_int(v):
                        if isinstance(v, dict):
                            v = v.get("value", 0)
                        try:
                            return int(v) if v is not None else 0
                        except Exception:
                            return 0

                    adv = _safe_int(item.get("advances"))
                    dec = _safe_int(item.get("declines"))
                    unch = _safe_int(item.get("unchanged"))
                    break
        except Exception:
            pass

        # Fallback: equity-stockIndices API
        if adv == 0 and dec == 0:
            try:
                data2 = _nse_get(
                    "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%2050"
                )
                adv = int(
                    data2.get("advance", {}).get("declines", 0)
                    if isinstance(data2.get("advance"), dict)
                    else data2.get("advances", 0) or 0
                )
                dec = int(
                    data2.get("decline", {}).get("declines", 0)
                    if isinstance(data2.get("decline"), dict)
                    else data2.get("declines", 0) or 0
                )
                unch = int(data2.get("unchanged", 0) or 0)
                # Try nested data array
                if (
                    adv == 0
                    and dec == 0
                    and isinstance(data2.get("data"), list)
                    and len(data2["data"]) > 0
                ):
                    first = data2["data"][0]
                    meta = data2.get("metadata", {}) or first
                    adv = int(meta.get("advances", 0) or 0)
                    dec = int(meta.get("declines", 0) or 0)
                    unch = int(meta.get("unchanged", 0) or 0)
            except Exception:
                pass

        result = {
            "source": "nse",
            "advances": adv,
            "declines": dec,
            "unchanged": unch,
            "adv_dec_ratio": round(adv / dec, 2) if adv and dec and dec > 0 else 0,
            "breadth": "positive"
            if adv > dec
            else "negative"
            if adv < dec
            else "neutral",
        }
        _cache.put("adv_dec_v2", result, 60)  # 60s cache
        return result
    except Exception as e:
        logger.warning(f"Adv/Dec fetch failed: {e}")
        return {"source": "nse", "error": str(e)}


def fetch_market_breadth_unified():
    """
    Unified multi-market breadth fetching with graceful degradation.
    """
    try:
        adv = 25
        dec = 25
        bse_adv = 1500
        bse_dec = 1500
        bsi = 50.0

        # Simple degraded fallback mode
        return {
            "nse": {"advances": adv, "declines": dec, "ratio": adv / max(1, dec)},
            "bse": {
                "advances": bse_adv,
                "declines": bse_dec,
                "ratio": bse_adv / max(1, bse_dec),
            },
            "bsi": bsi,
            "regime": "NEUTRAL",
            "bias": "NO_TRADE",
            "divergence": False,
        }
    except Exception as e:
        import logging

        logging.getLogger("backend").error(f"Breadth fetch failed: {e}")
        return {"error": str(e)}


def fetch_market_snapshot(symbol: str) -> dict:
    """fetch_market_snapshot function.

    Args:
        symbol (Any): Parameter symbol.

    Returns:
        Any: The computed result.

    Raises:
        Exception: If the operation fails.

    Examples:
        >>> result = fetch_market_snapshot()
    """

    from options_analyzer import analyze_options

    # 1. Map symbols
    ticker_map = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK"}
    ticker_symbol = ticker_map.get(symbol.upper(), "^NSEI")

    result = {
        "symbol": symbol.upper(),
        "timestamp": datetime.now(timezone.utc),
        "open": None,
        "high": None,
        "low": None,
        "last_price": None,
        "volume": 0,
        "india_vix": None,
        "pcr": None,
        "atm_iv": None,
        "call_wall": None,
        "put_wall": None,
        "max_pain": None,
        "fii_net": None,
        "dii_net": None,
    }

    # 2. Get Spot Data
    try:
        ticker = yf.Ticker(ticker_symbol)
        df = ticker.history(period="1d", interval="1m")
        if not df.empty:
            last_row = df.iloc[-1]
            result["open"] = float(last_row["Open"])
            result["high"] = float(last_row["High"])
            result["low"] = float(last_row["Low"])
            result["last_price"] = float(last_row["Close"])
            result["volume"] = int(last_row["Volume"])
            result["timestamp"] = df.index[-1].to_pydatetime()
    except Exception as e:
        logger.error(f"Failed to fetch yfinance spot for {symbol}: {e}")

    # 3. Get India VIX
    try:
        vix_ticker = yf.Ticker("^INDIAVIX")
        vix_df = vix_ticker.history(period="1d", interval="1m")
        if not vix_df.empty:
            result["india_vix"] = float(vix_df["Close"].iloc[-1])
    except Exception as e:
        logger.debug(f"Failed to fetch India VIX: {e}")

    # 4. Get Options metrics
    try:
        opt_data = analyze_options(symbol.upper())
        if opt_data and "error" not in opt_data:
            result["pcr"] = float(opt_data["pcr"]["pcr"])
            result["atm_iv"] = (
                float(opt_data["atm_iv"]) if opt_data.get("atm_iv") else None
            )
            result["max_pain"] = (
                float(opt_data["max_pain"]) if opt_data.get("max_pain") else None
            )

            # Extract Walls
            if opt_data.get("top_ce_oi"):
                result["call_wall"] = float(opt_data["top_ce_oi"][0]["strike"])
            if opt_data.get("top_pe_oi"):
                result["put_wall"] = float(opt_data["top_pe_oi"][0]["strike"])
    except Exception as e:
        logger.debug(f"Failed to analyze options for {symbol}: {e}")

    # 5. Get FII/DII data
    try:
        fii_dii = fetch_fii_dii()
        if fii_dii and "error" not in fii_dii:
            result["fii_net"] = float(fii_dii["fii_net"])
            result["dii_net"] = float(fii_dii["dii_net"])
    except Exception as e:
        logger.debug(f"Failed to fetch FII/DII: {e}")

    return result


def _process_fii_data(data):
    fii = 0.0
    dii = 0.0
    date_str = datetime.now().strftime("%d-%b-%Y")
    for item in data:
        cat = item.get("category", "").upper()
        net_val = item.get("netValue", "0")
        net = 0.0 if not net_val else float(str(net_val).replace(",", ""))
        if "FII" in cat:
            fii, date_str = net, item.get("date", date_str)
        elif "DII" in cat:
            dii, date_str = net, item.get("date", date_str)
    return fii, dii, date_str


def _update_fii_cache_and_format(fii, dii, date_str):
    from datetime import datetime

    import cache as C

    file_cache = []
    try:
        if os.path.exists(FII_CACHE):
            with open(FII_CACHE) as f:
                file_cache = json.load(f)
    except Exception:
        pass

    if not file_cache or (
        date_str != file_cache[-1].get("date") and (fii != 0 or dii != 0)
    ):
        file_cache.append({"date": date_str, "fii": fii, "dii": dii})
        file_cache = file_cache[-30:]
        try:
            with open(FII_CACHE, "w") as f:
                json.dump(file_cache, f)
        except Exception:
            pass

    if fii == 0 and dii == 0 and file_cache:
        fii = file_cache[-1].get("fii", 0)
        dii = file_cache[-1].get("dii", 0)
        date_str = file_cache[-1].get("date", date_str)

    streak = 0
    if len(file_cache) >= 2:
        last5 = [c["fii"] for c in file_cache[-5:]]
        if len(last5) >= 3:
            if all(v > 0 for v in last5[-3:]):
                streak = 3
            elif all(v > 0 for v in last5[-2:]):
                streak = 2
            elif all(v < 0 for v in last5[-3:]):
                streak = -3
            elif all(v < 0 for v in last5[-2:]):
                streak = -2

    is_wknd = datetime.now().weekday() >= 5
    no_data = fii == 0 and dii == 0
    result = {
        "fii_net": round(fii, 2),
        "dii_net": round(dii, 2),
        "combined": round(fii + dii, 2),
        "fii_bias": "BULLISH" if fii > 500 else "BEARISH" if fii < -500 else "NEUTRAL",
        "dii_bias": "BULLISH" if dii > 500 else "BEARISH" if dii < -500 else "NEUTRAL",
        "date": date_str,
        "streak": streak,
        "streak_note": f"FII buying {abs(streak)} days"
        if streak > 1
        else f"FII selling {abs(streak)} days"
        if streak < -1
        else "",
        "note": "Weekend — using last available data"
        if is_wknd
        else "Using last available data"
        if no_data
        else "",
        "is_weekend": is_wknd or no_data,
        "history": file_cache[-10:],
    }
    C.put("fii_dii", result, C.TTL_FII)
    return result


def _get_fii_fallback(error_msg):
    try:
        if os.path.exists(FII_CACHE):
            with open(FII_CACHE) as f:
                fc = json.load(f)
                if fc:
                    last = fc[-1]
                    return {
                        "fii_net": last["fii"],
                        "dii_net": last["dii"],
                        "combined": last["fii"] + last["dii"],
                        "fii_bias": "NEUTRAL",
                        "dii_bias": "NEUTRAL",
                        "date": last["date"],
                        "streak": 0,
                        "streak_note": "",
                        "note": error_msg,
                        "is_weekend": False,
                        "history": fc[-10:],
                    }
    except Exception:
        pass
    return {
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
    }


async def get_fii_dii_async():
    """get_fii_dii_async function."""
    hit = C.get("fii_dii")
    if hit is not None:
        return hit
    try:
        from datetime import datetime

        from fastapi.concurrency import run_in_threadpool

        res = await run_in_threadpool(fetch_fii_dii)
        if res and "error" not in res and res.get("fii_net") is not None:
            date_str = datetime.now().strftime("%d-%b-%Y")
            formatted = _update_fii_cache_and_format(
                res["fii_net"], res["dii_net"], date_str
            )
            try:
                import database as DB

                await DB.save_fii_dii_async(date_str, res["fii_net"], res["dii_net"])
            except Exception:
                pass
            return formatted
        return _get_fii_fallback("API failed — using last cached data")
    except Exception as e:
        logger.error(f"[FII/DII] Fetch failed: {e}")
        return _get_fii_fallback("API failed — using last cached data")


def get_fii_dii():
    """get_fii_dii function."""
    hit = C.get("fii_dii")
    if hit is not None:
        return hit
    try:
        from datetime import datetime

        res = fetch_fii_dii()
        if res and "error" not in res and res.get("fii_net") is not None:
            date_str = datetime.now().strftime("%d-%b-%Y")
            formatted = _update_fii_cache_and_format(
                res["fii_net"], res["dii_net"], date_str
            )
            try:
                import database as DB

                DB.save_fii_dii(date_str, res["fii_net"], res["dii_net"])
            except Exception:
                pass
            return formatted
        return _get_fii_fallback("API failed — using last cached data")
    except Exception as e:
        logger.error(f"[FII/DII] Fetch failed (sync): {e}")
        return _get_fii_fallback("API failed — using last cached data")
