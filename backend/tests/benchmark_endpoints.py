import statistics
import time
import urllib.request

endpoints = [
    ("GET /health", "http://127.0.0.1:8000/health"),
    ("GET /api/market-context", "http://127.0.0.1:8000/api/market-context"),
    ("GET /api/screener", "http://127.0.0.1:8000/api/screener"),
    ("GET /api/institutional/NIFTY", "http://127.0.0.1:8000/api/institutional/NIFTY"),
    ("GET /api/gamma-squeeze/NIFTY", "http://127.0.0.1:8000/api/gamma-squeeze/NIFTY"),
    (
        "GET /api/signal-desk/NIFTY/15m",
        "http://127.0.0.1:8000/api/signal-desk/NIFTY/15m",
    ),
    (
        "GET /api/dashboard/NIFTY?interval=15m",
        "http://127.0.0.1:8000/api/dashboard/NIFTY?interval=15m",
    ),
    (
        "GET /api/pipeline/NIFTY?interval=15m",
        "http://127.0.0.1:8000/api/pipeline/NIFTY?interval=15m",
    ),
]

print(f"{'Endpoint':<45} | {'P50':<10} | {'Status':<6}")
print("-" * 70)

for name, url in endpoints:
    times = []
    status_code = 0
    # Run once to warm, then measure 2 iterations
    for i in range(2):
        t0 = time.perf_counter()
        req = urllib.request.Request(
            url, headers={"User-Agent": "WealthQuantBenchmark"}
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            status_code = resp.status
            resp.read()
        times.append((time.perf_counter() - t0) * 1000)
    p50 = statistics.median(times)
    print(f"{name:<45} | {p50:>7.1f} ms | {status_code:<6}")
