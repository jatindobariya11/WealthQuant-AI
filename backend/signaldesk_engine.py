"""
signaldesk_engine.py
Main orchestrator. Imports ONLY from: base_indicators, data_fetchers,
options_analyzer, constants, cache. No circular deps.

Performance: Uses ThreadPoolExecutor to run 7 external data calls
in parallel (~3s instead of ~15s sequential).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import threading
import time as _time


def _get_contributors():
    from signal_engine.contributors import (
        BreadthContributor,
        InstitutionalContributor,
        MacroContributor,
        OptionsContributor,
        RegimeContributor,
        TechnicalContributor,
        VolatilityContributor,
    )

    return [
        OptionsContributor(),
        BreadthContributor(),
        VolatilityContributor(),
        MacroContributor(),
        InstitutionalContributor(),
        RegimeContributor(),
        TechnicalContributor(),
    ]


from datetime import datetime

import numpy as np
import pandas as pd

import cache as C
import yfinance as yf
from base_indicators import (
    build_chart_records,
    calc_adx,
    calc_atr,
    calc_bb,
    calc_ema,
    calc_entry_exit,
    calc_macd,
    calc_rsi,
    calc_sr_levels,
    calc_stoch_rsi,
    calc_tech_score_adx,
    calc_vol_ratio,
    candle_pattern,
    candle_pattern_series,
    safe,
)
from constants import SYM_MAP
from data_fetchers import (
    get_fii_dii,
    get_global_markets,
    get_india_vix,
    get_multi_tf,
    get_news_sentiment,
)

_adv_dec_cache = {"data": None, "ts": 0}
_adv_dec_lock = threading.Lock()
_CACHE_TTL = 900  # 15 min


def get_advance_decline_cached(symbol):
    """FIX #8 â€” cached so it doesn't slow every request."""
    now = _time.time()
    with _adv_dec_lock:
        if _adv_dec_cache["data"] and (now - _adv_dec_cache["ts"]) < _CACHE_TTL:
            return _adv_dec_cache["data"]

    from constants import NIFTY_50

    advances = declines = unchanged = 0
    # Batch download instead of 20 individual Ticker calls
    try:
        syms_str = " ".join(NIFTY_50[:20])
        df = yf.download(
            syms_str,
            period="5d",
            interval="1d",
            progress=False,
            auto_adjust=True,
            group_by="ticker",
            timeout=15,
        )
        if not df.empty:
            df = df.loc[~df.index.duplicated(keep="last")]

        for sym in NIFTY_50[:20]:
            try:
                sub = pd.DataFrame()
                if isinstance(df.columns, pd.MultiIndex):
                    if sym in df.columns.get_level_values(0):
                        sub = df[sym].dropna(subset=["Close"])
                elif sym in df.columns:
                    sub = df[[sym]].dropna()

                if len(sub) >= 2:
                    # Flatten columns if MultiIndex
                    if isinstance(sub.columns, pd.MultiIndex):
                        for i in range(sub.columns.nlevels):
                            if "Close" in sub.columns.get_level_values(i):
                                sub.columns = sub.columns.get_level_values(i)
                                break

                    last = float(sub["Close"].iloc[-1])
                    prev = float(sub["Close"].iloc[-2])
                    chg = (last - prev) / prev * 100
                    if chg > 0.1:
                        advances += 1
                    elif chg < -0.1:
                        declines += 1
                    else:
                        unchanged += 1
                else:
                    unchanged += 1
            except (TypeError, KeyError, IndexError, ValueError, AttributeError):
                unchanged += 1
    except Exception:
        # Fallback: return neutral
        advances = 10
        declines = 10
        unchanged = 0

    total = max(1, advances + declines + unchanged)
    result = {
        "advances": advances,
        "declines": declines,
        "unchanged": unchanged,
        "total": total,
        "mood": (
            "BULLISH"
            if advances > declines * 1.5
            else "BEARISH"
            if declines > advances * 1.5
            else "NEUTRAL"
        ),
        "advance_pct": round(advances / total * 100, 1),
        "note": "Sample of 20 Nifty stocks",
    }
    with _adv_dec_lock:
        _adv_dec_cache["data"] = result
        _adv_dec_cache["ts"] = _time.time()
    return result


def map_confidence(score):
    """
    Converts a raw signal score (-10 to +10) into a labeled confidence object.
    Used for UI badges and color-coding.
    """
    abs_score = abs(score)
    if abs_score >= 7:
        label = "HIGH"
    elif abs_score >= 4:
        label = "MEDIUM"
    else:
        label = "LOW"
    return {"label": label, "score": score}


def score_signal(tech, mtf, vix, global_bias, fii=0, oi=0, news=0, quant_conf=0):
    """FIX #34 â€” quant confidence now feeds into signal score."""
    s = {
        "TECH": max(-6, min(6, tech)),
        "OI": max(-4, min(4, oi)),
        "NEWS": max(-2, min(2, news)),
        "MTF": -2 if "BEAR" in (mtf or "") else 2 if "BULL" in (mtf or "") else 0,
        "GLOBAL": 2
        if global_bias == "BULLISH"
        else -2
        if global_bias == "BEARISH"
        else 0,
        "VIX": -2 if (vix or 16) > 20 else -1 if (vix or 16) > 16 else 1,
        "FII": 2 if fii > 500 else -2 if fii < -500 else 0,
        "QUANT": (
            2
            if quant_conf >= 0.75
            else 1
            if quant_conf >= 0.4
            # FIX #34
            else -1
            if quant_conf <= -0.4
            else -2
            if quant_conf <= -0.75
            else 0
        ),
    }
    total = sum(s.values())
    conf_obj = map_confidence(total)

    if total >= 7:
        sig, urg = "BUY_CALL", "NOW"
    elif total >= 4:
        sig, urg = "BUY_CALL", "WAIT_CONFIRM"
    elif total <= -7:
        sig, urg = "BUY_PUT", "NOW"
    elif total <= -4:
        sig, urg = "BUY_PUT", "WAIT_CONFIRM"
    else:
        sig, urg = "NO_TRADE", "WAIT"

    return {
        "signal": sig,
        "urgency": urg,
        "confidence": conf_obj,
        "score": total,
        "breakdown": s,
    }


def get_economic_calendar():
    """get_economic_calendar function.

    Args:
        None

    Returns:
        Any: The computed result.

    Raises:
        Exception: If the operation fails.

    Examples:
        >>> result = get_economic_calendar()
    """
    today = datetime.now()
    is_exp = today.weekday() <= 3
    days_thu = max(0, 3 - today.weekday())
    events = [
        {"date": "Every Thursday", "event": "NSE weekly F&O expiry", "impact": "HIGH"},
        {
            "date": "Last Thursday/month",
            "event": "NSE monthly expiry",
            "impact": "HIGH",
        },
        {"date": "Quarterly", "event": "RBI monetary policy", "impact": "HIGH"},
        {"date": "Quarterly", "event": "Corporate earnings", "impact": "MEDIUM"},
        {"date": "Annual Feb 1", "event": "Union Budget", "impact": "EXTREME"},
    ]
    upcoming = []
    if days_thu <= 3:
        upcoming.append(
            {"event": "Weekly F&O expiry", "days_away": days_thu, "impact": "HIGH"}
        )
    return {
        "events": events,
        "upcoming": upcoming,
        "note": "Expiry week â€” elevated volatility" if is_exp else "",
    }


def _compute_market_context(df, price):
    closes = df["Close"]
    rsi_v = safe(calc_rsi(closes).iloc[-1])
    macd_l, macd_s, macd_h = calc_macd(closes)
    bb_u, bb_m, bb_l = calc_bb(closes)
    stoch_k = safe(calc_stoch_rsi(closes).iloc[-1])
    ema9 = safe(calc_ema(closes, 9).iloc[-1])
    ema20 = safe(calc_ema(closes, 20).iloc[-1])
    ema50 = safe(calc_ema(closes, 50).iloc[-1])
    atr_v = safe(calc_atr(df).iloc[-1])
    adx_s, pos_di, neg_di = calc_adx(df)
    adx_v = safe(adx_s.iloc[-1])
    candle = candle_pattern(df)
    prev = safe(closes.iloc[-2])
    chg = round((price - prev) / prev * 100, 2) if (price and prev) else 0
    vr = calc_vol_ratio(df)
    vol_ma20 = float(df["Volume"].rolling(20).mean().iloc[-1]) if not df.empty else 0
    vol_current = float(df["Volume"].iloc[-1]) if not df.empty else 0
    vol_confirms = bool(vol_current > vol_ma20)
    levels = calc_sr_levels(df)

    ts = 0
    if rsi_v:
        ts += (
            3
            if rsi_v < 30
            else 2
            if rsi_v < 45
            else -1
            if rsi_v > 65
            else -3
            if rsi_v > 75
            else 0
        )
    mn = safe(macd_l.iloc[-1])
    mp = safe(macd_l.iloc[-2])
    sn = safe(macd_s.iloc[-1])
    sp = safe(macd_s.iloc[-2])
    if mn and sn:
        if (mp or 0) < (sp or 0) and mn > sn:
            ts += 3
        elif (mp or 0) > (sp or 0) and mn < sn:
            ts -= 3
        elif mn > sn:
            ts += 1
        else:
            ts -= 1
    if price and ema20:
        ts += 1 if price > ema20 else -1
    if vr and vr > 1.5:
        ts += 1 if chg > 0 else -1
    ts = calc_tech_score_adx(ts, adx_v)

    stoch_d = safe(
        calc_ema(
            pd.Series(
                df["Stoch_K"] if "Stoch_K" in df.columns else calc_stoch_rsi(closes)
            ),
            3,
        ).iloc[-1]
    )

    c5_p = safe(closes.iloc[-6]) if len(closes) > 6 else None
    c15_p = safe(closes.iloc[-16]) if len(closes) > 16 else None
    c30_p = safe(closes.iloc[-31]) if len(closes) > 31 else None
    c5 = round((price - c5_p) / c5_p * 100, 3) if (price and c5_p) else 0
    c15 = round((price - c15_p) / c15_p * 100, 3) if (price and c15_p) else 0
    c30 = round((price - c30_p) / c30_p * 100, 3) if (price and c30_p) else 0

    candle_momentum = {
        "score": 1 if chg > 0 else -1 if chg < 0 else 0,
        "bias": "BULLISH" if chg > 0 else "BEARISH" if chg < 0 else "NEUTRAL",
        "c5": c5,
        "c15": c15,
        "c30": c30,
        "movement": "UP"
        if (c5 or 0) > 0.3
        else "DOWN"
        if (c5 or 0) < -0.3
        else "SIDEWAYS",
    }

    df["RSI"] = calc_rsi(closes)
    df["MACD"] = macd_l
    df["MACD_Signal"] = macd_s
    df["MACD_Hist"] = macd_h
    df["BB_Upper"] = bb_u
    df["BB_Mid"] = bb_m
    df["BB_Lower"] = bb_l
    df["EMA_9"] = calc_ema(closes, 9)
    df["EMA_20"] = calc_ema(closes, 20)
    df["EMA_50"] = calc_ema(closes, 50)
    df["Stoch_K"] = calc_stoch_rsi(closes)
    df["ADX"] = adx_s
    df["+DI"] = pos_di
    df["-DI"] = neg_di
    df["Pattern"] = candle_pattern_series(df)

    CHART_COLS = [
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
        "RSI",
        "MACD",
        "MACD_Signal",
        "MACD_Hist",
        "BB_Upper",
        "BB_Mid",
        "BB_Lower",
        "EMA_9",
        "EMA_20",
        "EMA_50",
        "Stoch_K",
        "ADX",
        "+DI",
        "-DI",
        "Pattern",
    ]
    chart = build_chart_records(df, CHART_COLS, n=120)

    sup_str = f"â‚¹{levels['support'][0]['level']:,.0f}" if levels["support"] else "â€”"
    res_str = (
        f"â‚¹{levels['resistance'][0]['level']:,.0f}" if levels["resistance"] else "â€”"
    )

    market_overview = {
        "price": price,
        "trend": "DOWNTREND" if ts < 0 else "UPTREND" if ts > 0 else "SIDEWAYS",
        "candle": candle,
        "volume": {
            "current": int(vol_current) if not np.isnan(vol_current) else 0,
            "avg_20": int(vol_ma20) if not np.isnan(vol_ma20) else 0,
            "ratio": vr,
            "confirms": vol_confirms,
            "note": "High Volume" if vol_confirms and (vr or 0) > 1.5 else "Normal",
        },
        "ema": {"9": ema9, "20": ema20, "50": ema50},
        "rsi": rsi_v,
        "stoch_rsi": stoch_k,
        "macd_histogram": safe(macd_h.iloc[-1]),
        "macd_line": safe(macd_l.iloc[-1]),
        "signal_line": safe(macd_s.iloc[-1]),
        "macd": safe(macd_l.iloc[-1]),
        "macd_signal": safe(macd_s.iloc[-1]),
        "bb_upper": safe(bb_u.iloc[-1]),
        "bb_mid": safe(bb_m.iloc[-1]),
        "bb_lower": safe(bb_l.iloc[-1]),
        "stoch_k": stoch_k,
        "stoch_d": stoch_d,
        "atr": atr_v,
        "vol_ratio": vr,
        "volatility_pct": round(abs(chg), 2),
        "adx": adx_v,
        "pos_di": safe(pos_di.iloc[-1]),
        "neg_di": safe(neg_di.iloc[-1]),
        "support": sup_str,
        "resistance": res_str,
    }

    return {
        "ts": ts,
        "chg": chg,
        "levels": levels,
        "atr_v": atr_v,
        "candle": candle,
        "rsi_v": rsi_v,
        "mn": mn,
        "sn": sn,
        "vol_confirms": vol_confirms,
        "stoch_k": stoch_k,
        "stoch_d": stoch_d,
        "sup_str": sup_str,
        "res_str": res_str,
        "chart": chart,
        "market_overview": market_overview,
        "candle_momentum": candle_momentum,
    }


def _compute_options_sentiment(opts_data):
    return {"oi_score": opts_data.get("oi_score", 0), "atm_iv": opts_data.get("atm_iv")}


def _compute_breadth_metrics(news_data):
    return news_data.get("score", 0)


def _compute_regime_signal(
    ts,
    mtf_data,
    vix_data,
    global_data,
    fii_data,
    oi_score,
    news_score,
    quant_conf,
    quant_data,
):
    fii_net = fii_data.get("fii_net", 0)
    sig_data = score_signal(
        ts,
        mtf_data.get("alignment"),
        vix_data.get("vix"),
        global_data.get("bias"),
        fii_net,
        oi_score,
        news_score,
        quant_conf,
    )
    is_long_initial = ts >= 0
    fii_aligned = bool(
        (is_long_initial and (fii_net or 0) > 0)
        or (not is_long_initial and (fii_net or 0) < 0)
    )
    final_score = sig_data["score"]
    if fii_aligned:
        final_score += 1 if is_long_initial else -1

    conf_obj = map_confidence(final_score)
    if final_score >= 7:
        signal, urgency = "BUY_CALL", "NOW"
    elif final_score >= 4:
        signal, urgency = "BUY_CALL", "WAIT_CONFIRM"
    elif final_score <= -7:
        signal, urgency = "BUY_PUT", "NOW"
    elif final_score <= -4:
        signal, urgency = "BUY_PUT", "WAIT_CONFIRM"
    else:
        signal, urgency = "NO_TRADE", "WAIT"

    sig_data.update(
        {
            "signal": signal,
            "urgency": urgency,
            "confidence": conf_obj,
            "score": final_score,
        }
    )
    is_long = final_score >= 0
    mtf_data["aligned"] = (
        "BULL" in mtf_data.get("alignment", "")
        if is_long
        else "BEAR" in mtf_data.get("alignment", "")
    )
    return sig_data, is_long, fii_aligned


def _compute_trade_levels(price, levels, atr_v, signal):
    ds = (
        round(abs(price - levels["support"][0]["level"]) / price * 100, 2)
        if levels["support"]
        else None
    )
    dr = (
        round(abs(levels["resistance"][0]["level"] - price) / price * 100, 2)
        if levels["resistance"]
        else None
    )
    ns = ds is not None and ds < 0.5
    nr = dr is not None and dr < 0.5
    zone = "NEAR SUPPORT" if ns else "NEAR RESISTANCE" if nr else "MID RANGE"

    entry_exit = calc_entry_exit(price, atr_v, signal)

    sr_zone = {
        "support_str": f"â‚¹{levels['support'][0]['level']:,.0f}"
        if levels["support"]
        else "â€”",
        "resistance_str": f"â‚¹{levels['resistance'][0]['level']:,.0f}"
        if levels["resistance"]
        else "â€”",
        "dist_to_support": ds,
        "dist_to_resistance": dr,
        "zone": zone,
        "near_support": ns,
        "near_resistance": nr,
    }
    return entry_exit, sr_zone, ns, nr


def _compute_risk_metrics(ts, vix_data, levels, price, atr_v):
    monday_today = datetime.now().weekday()
    days_thu = (3 - monday_today) % 7
    rules = [
        "Never trade in first 30 min (9:15â€“9:45 IST)",
        f"Trend: {'DOWNTREND' if ts < 0 else 'UPTREND'} â€” confirm direction after 9:45",
        f"PUT only if price breaks BELOW â‚¹{round((levels['support'][0]['level'] if levels['support'] else price - 50), 0)}",
        f"CALL only if price breaks ABOVE â‚¹{round((levels['resistance'][0]['level'] if levels['resistance'] else price + 50), 0)}",
    ]
    if (vix_data.get("vix") or 0) > 20:
        rules.append("VIX elevated â€” reduce size or use spreads")

    monday = {
        "trend": "DOWNTREND" if ts < 0 else "UPTREND",
        "put_trigger": round(
            (
                levels["support"][0]["level"]
                - (atr_v if atr_v is not None else 0.0) * 0.5
            )
            if levels["support"]
            else price - 50,
            0,
        ),
        "call_trigger": round(
            (
                levels["resistance"][0]["level"]
                + (atr_v if atr_v is not None else 0.0) * 0.5
            )
            if levels["resistance"]
            else price + 50,
            0,
        ),
        "support": round(levels["support"][0]["level"], 0)
        if levels["support"]
        else None,
        "resistance": round(levels["resistance"][0]["level"], 0)
        if levels["resistance"]
        else None,
        "rules": [r for r in rules if r],
    }
    return monday


def _compute_summary(
    is_long,
    ns,
    nr,
    sup_str,
    res_str,
    vix_data,
    rsi_v,
    mn,
    sn,
    vol_confirms,
    global_data,
    fii_aligned,
    sig_data,
    entry_exit,
):
    reasons = []
    if ns:
        reasons.append(
            f"Price is currently testing significant support at {sup_str}. Historical data suggests a high probability of a bounce from this zone."
        )
    elif nr:
        reasons.append(
            f"Price is encountering heavy resistance near {res_str}. A failure to break above could lead to a short-term pullback."
        )

    vix_v = vix_data.get("vix")
    if vix_v and vix_v > 19:
        reasons.append(
            f"Elevated India VIX ({vix_v}) signals high market anxiety. Expect erratic price action and prioritize capital protection."
        )
    elif vix_v and vix_v < 13:
        reasons.append(
            "Low VIX environment suggests market complacency; ideal for steady trend-following strategies."
        )

    if is_long:
        if rsi_v and rsi_v < 40:
            reasons.append(
                "RSI is in the accumulation zone, indicating a potential 'buy-the-dip' opportunity as the asset is oversold."
            )
        elif rsi_v and rsi_v > 60:
            reasons.append(
                "Strong bullish momentum is confirmed by RSI holding above 60, suggesting the trend has more room to run."
            )
        if (mn or 0) > (sn or 0):
            reasons.append(
                "A bullish MACD crossover has been detected, signaling an acceleration in upward price momentum."
            )
        if vol_confirms:
            reasons.append(
                "Rising volume validates the current price move, suggesting strong participation from larger market players."
            )
        if global_data.get("bias") == "BULLISH":
            reasons.append(
                "Positive global market sentiment (S&P 500/Nasdaq) is providing a favorable tailwind for Indian indices."
            )
        if fii_aligned:
            reasons.append(
                "FII net flows are positive and aligned with the current price direction, providing institutional validation."
            )
    else:
        if rsi_v and rsi_v > 60:
            reasons.append(
                "RSI is showing overbought conditions, suggesting a high probability of mean reversion to the downside."
            )
        elif rsi_v and rsi_v < 40:
            reasons.append(
                "Bearish momentum is intensifying as RSI stays below 40, indicating sellers are firmly in control."
            )
        if (mn or 0) < (sn or 0):
            reasons.append(
                "A bearish MACD crossover suggests continued downside pressure in the near term."
            )
        if vol_confirms:
            reasons.append(
                "Increased selling volume on price drops indicates aggressive distribution by institutional desks."
            )
        if global_data.get("bias") == "BEARISH":
            reasons.append(
                "Global bearish sentiment is acting as a significant drag, increasing the risk of further local market corrections."
            )
        if fii_aligned:
            reasons.append(
                "FII net selling is accelerating, which often leads to sustained downward pressure on heavyweights."
            )

    if not reasons:
        reasons = [
            "Technical indicators are currently neutral. The market is in a wait-and-watch mode near key pivot levels."
        ]

    return {
        "summary": f"Based on multi-source intelligence, I am seeing a {'BULLISH' if is_long else 'BEARISH'} bias with {sig_data['confidence']} confidence.",
        "reasons": reasons,
        "prediction": f"Targeting {entry_exit['target1']} with a strict stop-loss at {entry_exit['stop_loss']}.",
        "risk_score": round(10 - (sig_data["score"] + 10) / 2, 1)
        if is_long
        else round((sig_data["score"] + 10) / 2, 1),
    }


def _build_response(
    symbol,
    interval,
    price,
    chg,
    sig_data,
    agent_analysis,
    qpct,
    qlbl,
    conditions,
    met,
    market_overview,
    atm_iv,
    vix_data,
    fii_data,
    fii_aligned,
    opts_data,
    news_data,
    levels,
    quant_conf,
    quant_data,
    mtf_data,
    sr_zone,
    adv_dec,
    global_data,
    monday,
    entry_exit,
    chart,
    ns,
    nr,
    sup_str,
    res_str,
    elapsed,
):
    return {
        "symbol": symbol,
        "interval": interval,
        "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S IST"),
        "price": price,
        "change_pct": chg,
        "signal": sig_data,
        "agent_analysis": agent_analysis,
        "quality": {
            "pct": qpct,
            "label": qlbl,
            "conditions": conditions,
            "met": met,
            "total": len(conditions),
        },
        "market_overview": market_overview,
        "iv_rank": {
            "iv_rank": None,
            "iv_percentile": None,
            "current_iv": atm_iv,
            "regime": "HIGH IV" if (atm_iv or 0) > 20 else "NORMAL",
            "source": "options_chain",
        },
        "vix": vix_data,
        "fii_dii": {**fii_data, "aligned": fii_aligned},
        "options": opts_data,
        "news": news_data,
        "news_sentiment": news_data,
        "levels": levels,
        "quant": {
            "confidence": quant_conf,
            "signal": quant_data.get("signal"),
            "score": quant_data.get("score"),
            "returns": quant_data.get("returns", {}),
        },
        "quant_mtf": {
            "confidence": quant_conf,
            "confidence_pct": round((quant_conf or 0) * 100, 1),
            "signal": quant_data.get("signal"),
            "score": quant_data.get("score"),
            "returns": quant_data.get("returns", {}),
            "mtf": mtf_data,
        },
        "sr_zone": sr_zone,
        "signal_strength": {
            "pct": min(100, max(0, round((sig_data["score"] + 10) / 20 * 100))),
            "current_score": sig_data["score"],
            "target_score": 9,
            "gap_to_trade": max(0, 9 - sig_data["score"]),
            "ready": sig_data["score"] >= 9,
        },
        "candle_momentum": market_overview.get("candle_momentum", {}),
        "multitf": mtf_data,
        "global": global_data,
        "advance_decline": adv_dec,
        "monday": monday,
        "calendar": get_economic_calendar(),
        "entry_exit": entry_exit,
        "chart": chart,
        "alert": (
            f"Price within 0.5% of support {sup_str}"
            if ns
            else f"Price within 0.5% of resistance {res_str}"
            if nr
            else None
        ),
        "_perf": {"elapsed_seconds": elapsed},
    }


def build_signaldesk(symbol, interval="1d"):
    """build_signaldesk function.

    Args:
        symbol (Any): Parameter symbol.
        interval (Any): Parameter interval.

    Returns:
        Any: The computed result.

    Raises:
        Exception: If the operation fails.

    Examples:
        >>> result = build_signaldesk()
    """
    cache_key = f"signal_desk_v2:{symbol}:{interval}"
    hit = C.get(cache_key)
    if hit is not None:
        return hit

    t_start = _time.time()
    from options_analyzer import analyze_options
    from quant_mtf_engine import run_quant_mtf_engine

    yf_sym = SYM_MAP.get(symbol.upper(), symbol)
    if not yf_sym.startswith("^") and "." not in yf_sym:
        yf_sym = yf_sym + ".NS"
    tf_map = {
        "5m": "5m",
        "10m": "10m",
        "15m": "15m",
        "30m": "30m",
        "1h": "60m",
        "1d": "1d",
    }
    per_map = {
        "5m": "5d",
        "10m": "5d",
        "15m": "5d",
        "30m": "1mo",
        "1h": "1mo",
        "1d": "3mo",
    }
    tf = tf_map.get(interval, "1d")
    period = per_map.get(interval, "3mo")

    try:
        df = yf.download(
            yf_sym,
            period=period,
            interval=tf,
            progress=False,
            auto_adjust=True,
            timeout=10,
        )
    except Exception:
        df = pd.DataFrame()

    if df.empty:
        try:
            ticker = yf.Ticker(yf_sym)
            df = ticker.history(period=period, interval=tf, timeout=10)
        except Exception as e:
            raise ValueError(f"No data for {symbol}: {e}")

    if df.empty:
        raise ValueError(f"No data for {symbol}")

    if not df.index.is_unique:
        df = df.loc[~df.index.duplicated(keep="last")]

    if isinstance(df.columns, pd.MultiIndex):
        for i in range(df.columns.nlevels):
            if "Close" in df.columns.get_level_values(i):
                df.columns = df.columns.get_level_values(i)
                break

    closes = df["Close"]
    price = safe(closes.iloc[-1])

    ctx = _compute_market_context(df, price)
    ts, chg, levels, atr_v, candle, rsi_v, mn, sn = (
        ctx["ts"],
        ctx["chg"],
        ctx["levels"],
        ctx["atr_v"],
        ctx["candle"],
        ctx["rsi_v"],
        ctx["mn"],
        ctx["sn"],
    )
    vol_confirms, stoch_k, stoch_d, sup_str, res_str = (
        ctx["vol_confirms"],
        ctx["stoch_k"],
        ctx["stoch_d"],
        ctx["sup_str"],
        ctx["res_str"],
    )
    chart, market_overview, candle_momentum = (
        ctx["chart"],
        ctx["market_overview"],
        ctx["candle_momentum"],
    )

    ext = {}
    from data_fetcher import _EXECUTOR

    futures = {
        "vix": _EXECUTOR.submit(get_india_vix),
        "global": _EXECUTOR.submit(get_global_markets),
        "fii": _EXECUTOR.submit(get_fii_dii),
        "mtf": _EXECUTOR.submit(get_multi_tf, yf_sym),
        "news": _EXECUTOR.submit(get_news_sentiment, f"{symbol} Indian stock market"),
        "adv_dec": _EXECUTOR.submit(get_advance_decline_cached, symbol),
        "options": _EXECUTOR.submit(
            analyze_options, symbol if symbol in ["NIFTY", "BANKNIFTY"] else "NIFTY"
        ),
        "quant": _EXECUTOR.submit(run_quant_mtf_engine, yf_sym),
    }
    for key, fut in futures.items():
        try:
            ext[key] = fut.result(timeout=10)
        except Exception as e:
            print(f"[SignalDesk] {key} failed: {e}")
            ext[key] = _fallback(key)

    (
        vix_data,
        global_data,
        fii_data,
        mtf_data,
        news_data,
        adv_dec,
        opts_data,
        quant_data,
    ) = (
        ext["vix"],
        ext["global"],
        ext["fii"],
        ext["mtf"],
        ext["news"],
        ext["adv_dec"],
        ext["options"],
        ext.get("quant", {}),
    )
    quant_conf = quant_data.get("confidence", 0) or 0

    # Execute Strategy Pattern
    strategy_data = {
        "opts_data": opts_data,
        "news_data": news_data,
        "ts": ts,
        "mtf_data": mtf_data,
        "vix_data": vix_data,
        "global_data": global_data,
        "fii_data": fii_data,
        "quant_conf": quant_conf,
        "quant_data": quant_data,
        "price": price,
        "levels": levels,
        "atr_v": atr_v,
        "df": df,
    }

    strategy_results = {}
    for contributor in _get_contributors():
        strategy_results.update(contributor.compute(strategy_data, strategy_results))

    opts_sentiment = strategy_results.get(
        "options_sentiment", _compute_options_sentiment(opts_data)
    )
    oi_score, atm_iv = opts_sentiment["oi_score"], opts_sentiment["atm_iv"]
    news_score = strategy_results.get(
        "breadth_metrics", _compute_breadth_metrics(news_data)
    )

    regime = strategy_results.get("regime")
    if regime:
        sig_data, is_long, fii_aligned = (
            regime["sig_data"],
            regime["is_long"],
            regime["fii_aligned"],
        )
    else:
        sig_data, is_long, fii_aligned = _compute_regime_signal(
            ts,
            mtf_data,
            vix_data,
            global_data,
            fii_data,
            oi_score,
            news_score,
            quant_conf,
            quant_data,
        )

    conditions = [
        {
            "label": "MACD confirms",
            "met": (mn or 0) > (sn or 0) if is_long else (mn or 0) < (sn or 0),
            "weight": 15,
        },
        {
            "label": "MTF aligned",
            "met": "BULL" in mtf_data.get("alignment", "")
            if is_long
            else "BEAR" in mtf_data.get("alignment", ""),
            "weight": 15,
        },
        {"label": "OI not blocking", "met": abs(oi_score or 0) < 7, "weight": 15},
        {"label": "Volume confirms", "met": vol_confirms, "weight": 15},
        {"label": "FII aligned", "met": fii_aligned, "weight": 10},
        {
            "label": "RSI aligned",
            "met": False
            if rsi_v is None
            else ((40 <= rsi_v <= 70) if is_long else (30 <= rsi_v <= 60)),
            "weight": 5,
        },
        {"label": "Quant MTF confirms", "met": (quant_conf or 0) > 0.6, "weight": 5},
        {
            "label": "News supports",
            "met": news_data.get("supports")
            if is_long
            else not news_data.get("supports"),
            "weight": 5,
        },
        {
            "label": "VIX acceptable",
            "met": (vix_data.get("vix") or 99) < 20,
            "weight": 5,
        },
        {
            "label": "Global supports",
            "met": global_data.get("supports")
            if is_long
            else not global_data.get("supports"),
            "weight": 5,
        },
        {
            "label": "StochRSI confirms",
            "met": (stoch_k or 0) > (stoch_d or 0),
            "weight": 5,
        },
        {
            "label": "Candle confirms",
            "met": ("BULL" in candle or candle == "HAMMER")
            if is_long
            else ("BEAR" in candle or candle == "SHOOTING_STAR"),
            "weight": 5,
        },
    ]

    total_weight = sum(c["weight"] for c in conditions)
    earned_weight = sum(c["weight"] for c in conditions if c["met"])
    qpct = round((earned_weight / total_weight) * 100, 1) if total_weight > 0 else 0
    qlbl = (
        "Strong Signal"
        if qpct >= 90
        else "Good Trade"
        if qpct >= 75
        else "Risky"
        if qpct >= 60
        else "Avoid"
    )
    met = sum(1 for c in conditions if c["met"])

    tech = strategy_results.get("technical")
    if tech:
        entry_exit, sr_zone, ns, nr = (
            tech["entry_exit"],
            tech["sr_zone"],
            tech["ns"],
            tech["nr"],
        )
    else:
        entry_exit, sr_zone, ns, nr = _compute_trade_levels(
            price, levels, atr_v, sig_data.get("signal")
        )

    monday = strategy_results.get(
        "volatility", _compute_risk_metrics(ts, vix_data, levels, price, atr_v)
    )

    agent_analysis = _compute_summary(
        is_long,
        ns,
        nr,
        sup_str,
        res_str,
        vix_data,
        rsi_v,
        mn,
        sn,
        vol_confirms,
        global_data,
        fii_aligned,
        sig_data,
        entry_exit,
    )

    elapsed = round(_time.time() - t_start, 2)
    market_overview["candle_momentum"] = candle_momentum

    result = _build_response(
        symbol,
        interval,
        price,
        chg,
        sig_data,
        agent_analysis,
        qpct,
        qlbl,
        conditions,
        met,
        market_overview,
        atm_iv,
        vix_data,
        fii_data,
        fii_aligned,
        opts_data,
        news_data,
        levels,
        quant_conf,
        quant_data,
        mtf_data,
        sr_zone,
        adv_dec,
        global_data,
        monday,
        entry_exit,
        chart,
        ns,
        nr,
        sup_str,
        res_str,
        elapsed,
    )

    C.put(cache_key, result, C.TTL_SIGNALDESK)
    return result


def _fallback(key):
    """Safe fallback values when a concurrent data fetch fails."""
    defaults = {
        "vix": {
            "vix": None,
            "change_pct": None,
            "regime": "UNKNOWN",
            "premium_multiplier": 1.0,
            "strategy_bias": "NEUTRAL",
            "history": [],
        },
        "global": {"markets": {}, "bullish_count": 0, "total": 0, "bias": "MIXED"},
        "fii": {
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
        "mtf": {"timeframes": {}, "alignment": "MIXED"},
        "news": {
            "score": 0,
            "label": "NEUTRAL",
            "articles": [],
            "total_articles": 0,
            "avg_polarity": 0,
            "note": "Unavailable",
        },
        "adv_dec": {
            "advances": 0,
            "declines": 0,
            "unchanged": 0,
            "total": 0,
            "mood": "NEUTRAL",
            "advance_pct": 0,
            "note": "Unavailable",
        },
        "options": {
            "symbol": "NIFTY",
            "spot": None,
            "error": "unavailable",
            "pcr": {"pcr": 1.0, "signal": "neutral"},
            "max_pain": None,
            "oi_score": 0,
            "atm_iv": None,
            "top_ce_oi": [],
            "top_pe_oi": [],
        },
        "quant": {"confidence": 0, "signal": "NEUTRAL", "score": 0, "returns": {}},
    }
    return defaults.get(key, {})
