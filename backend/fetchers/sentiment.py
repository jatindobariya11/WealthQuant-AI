import os
from datetime import datetime

import cache as C
import pandas as pd
import requests
import yfinance as yf
from base_indicators import safe
from core.shared_features import *

from .config import *
from .config import _GLOBAL_SYMS


def get_india_vix():
    """get_india_vix function.

    Args:
        None

    Returns:
        Any: The computed result.

    Raises:
        Exception: If the operation fails.

    Examples:
        >>> result = get_india_vix()
    """
    hit = C.get("vix")
    if hit is not None:
        return hit
    try:
        t = yf.Ticker("^INDIAVIX")
        i = t.fast_info
        vix = safe(i.last_price)
        chg = (
            safe(
                (float(i.last_price) - float(i.previous_close))
                / float(i.previous_close)
                * 100
            )
            if i.previous_close
            else 0
        )
        vix_hist = []
        try:
            vdf = yf.download(
                "^INDIAVIX",
                period="1mo",
                interval="1d",
                progress=False,
                auto_adjust=True,
                timeout=10,
            )
            if not vdf.empty:
                vdf = vdf.loc[~vdf.index.duplicated(keep="last")]

                # FIX-002 Validation
                validation_errors = []
                if vdf.index.tzinfo is None:
                    validation_errors.append("Timezone mismatch")

                diffs = vdf.index.to_series().diff().dropna()
                if (diffs > pd.Timedelta("3D")).any():  # Allow for weekends
                    validation_errors.append("Missing daily candles")

                if validation_errors:
                    print(f"[VIX] Validation degraded: {validation_errors}")

                # Robust column flattening — find the level that contains 'Close'
                if isinstance(vdf.columns, pd.MultiIndex):
                    for lvl in range(vdf.columns.nlevels):
                        if "Close" in vdf.columns.get_level_values(lvl):
                            vdf.columns = vdf.columns.get_level_values(lvl)
                            break
                    else:
                        vdf.columns = vdf.columns.get_level_values(-1)

                vix_hist = []
                if "Close" in vdf.columns:
                    for d, v in zip(vdf.index, vdf["Close"]):
                        val = safe(v)
                        if val is not None:
                            vix_hist.append({"date": str(d)[:10], "vix": val})
        except Exception as e:
            print(f"[VIX] History download failed: {e}")
            pass
        result = {
            "vix": vix,
            "change_pct": chg,
            "regime": "HIGH FEAR"
            if (vix or 0) > 20
            else "MODERATE"
            if (vix or 0) > 14
            else "LOW",
            "premium_multiplier": safe(1 + (vix - 15) * 0.02)
            if (vix and vix > 15)
            else 1.0,
            "strategy_bias": "FAVOR SELLING"
            if (vix or 0) > 18
            else "NEUTRAL"
            if (vix or 0) > 12
            else "BUY OPTIONS",
            "history": vix_hist[-30:],
        }
        C.put("vix", result, C.TTL_VIX)
        return result
    except Exception as e:
        print(f"[VIX] Fetch failed: {e}")
        return {
            "vix": None,
            "change_pct": None,
            "regime": "UNKNOWN",
            "premium_multiplier": 1.0,
            "strategy_bias": "NEUTRAL",
            "history": [],
        }


def get_global_markets():
    """get_global_markets function.

    Args:
        None

    Returns:
        Any: The computed result.

    Raises:
        Exception: If the operation fails.

    Examples:
        >>> result = get_global_markets()
    """
    hit = C.get("global_markets")
    if hit is not None:
        return hit
    result = {}
    bull = 0
    try:
        # Single batch download — 1 HTTP call. Increased period to 5d for robustness.
        tickers_str = " ".join(_GLOBAL_SYMS.values())
        df = yf.download(
            tickers_str,
            period="5d",
            interval="1d",
            progress=False,
            auto_adjust=True,
            group_by="ticker",
            timeout=20,
        )

        if not df.empty:
            df = df.loc[~df.index.duplicated(keep="last")]

        # Collect what we already have from batch df
        batch_results = {}
        missing_syms = {}
        for name, sym in _GLOBAL_SYMS.items():
            sub = pd.DataFrame()
            if not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    if sym in df.columns.get_level_values(0):
                        sub = df[sym].dropna(subset=["Close"])
                elif sym in df.columns:
                    sub = df[[sym]].dropna()

            if not sub.empty and len(sub) >= 2:
                batch_results[name] = sub
            else:
                missing_syms[name] = sym

        # Fetch missing symbols in parallel
        if missing_syms:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            def _fetch_single(n, s):
                try:
                    single_df = yf.download(
                        s,
                        period="5d",
                        interval="1d",
                        progress=False,
                        auto_adjust=True,
                        timeout=5,
                    )
                    if not single_df.empty:
                        single_df = single_df.loc[
                            ~single_df.index.duplicated(keep="last")
                        ]
                        if isinstance(single_df.columns, pd.MultiIndex):
                            for i in range(single_df.columns.nlevels):
                                if "Close" in single_df.columns.get_level_values(i):
                                    single_df.columns = (
                                        single_df.columns.get_level_values(i)
                                    )
                                    break
                        single_df = single_df.dropna(subset=["Close"])
                        return n, single_df
                except Exception:
                    pass
                return n, pd.DataFrame()

            with ThreadPoolExecutor(max_workers=min(len(missing_syms), 8)) as executor:
                futures = {
                    executor.submit(_fetch_single, n, s): n
                    for n, s in missing_syms.items()
                }
                for fut in as_completed(futures, timeout=6):
                    try:
                        n, single_df = fut.result()
                        if not single_df.empty and len(single_df) >= 2:
                            batch_results[n] = single_df
                    except Exception:
                        pass

        # Process results
        for name, sym in _GLOBAL_SYMS.items():
            try:
                sub = batch_results.get(name)
                if sub is None or sub.empty or len(sub) < 2:
                    result[name] = {"price": None, "chg_pct": None}
                    continue

                # Ensure sub columns are flat
                if isinstance(sub.columns, pd.MultiIndex):
                    sub.columns = sub.columns.get_level_values(-1)

                last = safe(sub["Close"].iloc[-1])
                prev = safe(sub["Close"].iloc[-2])
                chg = safe((last - prev) / prev * 100) if (last and prev) else 0
                result[name] = {"price": last, "chg_pct": chg}
                if chg and chg > 0:
                    bull += 1
            except Exception as e:
                print(f"[GlobalMarkets] Failed to process {name} ({sym}): {e}")
                result[name] = {"price": None, "chg_pct": None}

    except Exception as e:
        print(f"[GlobalMarkets] Batch fetch failed: {e}")
        for name in _GLOBAL_SYMS:
            result[name] = {"price": None, "chg_pct": None}

    sp_chg = result.get("S&P 500", {}).get("chg_pct")
    nq_chg = result.get("Nasdaq 100", {}).get("chg_pct")
    global_supports = bool(
        sp_chg is not None and sp_chg > 0 and nq_chg is not None and nq_chg > 0
    )

    total_keys = len(_GLOBAL_SYMS)
    out = {
        "markets": result,
        "bullish_count": bull,
        "total": total_keys,
        "bias": "BULLISH"
        if bull >= round(total_keys * 0.55)
        else "BEARISH"
        if bull <= round(total_keys * 0.3)
        else "MIXED",
        "supports": global_supports,
        "sp500": result.get("S&P 500", {"price": None, "chg_pct": None}),
        "nasdaq": result.get("Nasdaq 100", {"price": None, "chg_pct": None}),
        "dxy": result.get("Dollar Index", {"price": None, "chg_pct": None}),
    }
    C.put("global_markets", out, C.TTL_GLOBAL)
    return out


def get_news_sentiment(query="Nifty Indian stock market", max_articles=10):
    """FIX #7,#15,#20 — consolidated here with safe TextBlob import."""
    cache_key = f"news:{query[:40]}"
    hit = C.get(cache_key)
    if hit is not None:
        return hit

    try:
        from textblob import TextBlob  # type: ignore

        has_tb = True
    except Exception:
        has_tb = False

    articles = []
    # Attempt to get API key from environment
    api_key = os.getenv("NEWS_API_KEY")
    if api_key:
        try:
            resp = requests.get(
                "https://newsapi.org/v2/everything",
                params={
                    "q": query,
                    "language": "en",
                    "sortBy": "publishedAt",
                    "pageSize": max_articles,
                    "apiKey": api_key,
                },
                timeout=12,
            )
            articles = [
                {
                    "title": a["title"],
                    "url": a.get("url", ""),
                    "source": a["source"]["name"],
                    "published": a.get("publishedAt", "")[:10],
                }
                for a in resp.json().get("articles", [])
                if a.get("title")
            ]
        except Exception:
            pass
    if not articles:
        try:
            t = yf.Ticker("^NSEI")
            news = t.news or []
            articles = [
                {
                    "title": n.get("title", ""),
                    "url": n.get("link", ""),
                    "source": n.get("publisher", "Yahoo"),
                    "published": datetime.fromtimestamp(
                        n.get("providerPublishTime", 0)
                    ).strftime("%Y-%m-%d"),
                }
                for n in news[:max_articles]
                if n.get("title") and n.get("providerPublishTime", 0) > 0
            ]
        except Exception:
            pass
    if not articles:
        result = {
            "score": 0,
            "label": "NEUTRAL",
            "articles": [],
            "total_articles": 0,
            "avg_polarity": 0,
            "note": "No news available",
        }
        C.put(cache_key, result, C.TTL_NEWS)
        return result

    POSITIVE = [
        "surge",
        "rally",
        "gains",
        "bullish",
        "record",
        "growth",
        "profit",
        "beats",
        "strong",
        "up",
    ]
    NEGATIVE = [
        "crash",
        "fall",
        "drop",
        "bearish",
        "loss",
        "weak",
        "down",
        "cut",
        "miss",
        "risk",
    ]

    scored = []
    total_pos = 0
    total_neg = 0
    for a in articles:
        if not a.get("title"):
            continue
        title_lower = a["title"].lower()
        pos = sum(1 for w in POSITIVE if w in title_lower)
        neg = sum(1 for w in NEGATIVE if w in title_lower)

        try:
            pol = (
                (TextBlob(a["title"]).sentiment.polarity)
                if has_tb
                else (0.3 if pos > neg else -0.3 if neg > pos else 0)
            )
            lbl = "BULLISH" if pol > 0.1 else "BEARISH" if pol < -0.1 else "NEUTRAL"
            scored.append({**a, "sentiment": lbl, "polarity": round(pol, 3)})
            total_pos += pos
            total_neg += neg
        except Exception:
            scored.append({**a, "sentiment": "NEUTRAL", "polarity": 0})

    score = total_pos - total_neg
    result = {
        "score": score,
        "positive": total_pos,
        "negative": total_neg,
        "supports": score > 0,
        "label": "BULLISH" if score > 0 else "BEARISH" if score < 0 else "NEUTRAL",
        "articles": scored[:8],
        "total_articles": len(scored),
        "note": "" if has_tb else "Keyword fallback active",
    }
    C.put(cache_key, result, C.TTL_NEWS)
    return result
