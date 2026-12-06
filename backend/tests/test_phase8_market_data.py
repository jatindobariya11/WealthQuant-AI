import sys

sys.path.insert(0, "F:/ai-stock-platform/backend")
import pandas as pd

from data_fetchers import get_ltp_with_fallback
from fetchers.yfinance import fetch_ohlc_and_indicators as yf_fetch_ohlc

print("1. Testing Canonical LTP:")
for sym in ["NIFTY", "BANKNIFTY", "RELIANCE", "TCS"]:
    q = get_ltp_with_fallback(sym)
    ltp = q.get("ltp")
    src = q.get("source")
    stale = q.get("is_stale")
    err = q.get("error")
    print(f"   {sym:10s} -> LTP: {ltp} | Source: {src} | Stale: {stale} | Err: {err}")

print("\n2. Testing YFinance OHLCV Fetcher:")
for sym in ["NIFTY", "RELIANCE"]:
    res = yf_fetch_ohlc(sym, "15m")
    candles = res.get("candles", [])
    src = res.get("source")
    err = res.get("error")
    print(
        f"   {sym:10s} -> Candle count: {len(candles)} | Source: {src} | Error: {err}"
    )
    if candles:
        df = pd.DataFrame(candles)
        last_c = df.iloc[-1].to_dict()
        print(
            f"      Last candle close: {last_c.get('close')} at {last_c.get('timestamp', last_c.get('date'))}"
        )

print("\n3. Testing Synthetic Fallback Check (must be empty/disabled):")
import fetchers.yfinance as yf_mod

has_fallback = hasattr(yf_mod, "_generate_fallback_df")
print("   _generate_fallback_df exists:", has_fallback)
