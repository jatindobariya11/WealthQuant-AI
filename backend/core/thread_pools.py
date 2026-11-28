import concurrent.futures

# Dedicated isolated thread pools to prevent event loop starvation
# Bulkhead Pattern implementation

# 1. Playwright - strictly isolated for browser actions (very heavy)
playwright_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=2, thread_name_prefix="playwright_worker"
)

# 2. NSE Fetch - for external HTTP requests to NSE
nse_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=10, thread_name_prefix="nse_worker"
)

# 3. Yahoo Finance - for historical and live data fetches
yahoo_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=10, thread_name_prefix="yahoo_worker"
)

# 4. Database External Reads (for sync operations)
db_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=5, thread_name_prefix="db_sync_worker"
)

# 5. Research/Replay - for heavy quant backtesting operations
research_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="research_worker"
)


def shutdown_pools():
    """shutdown_pools function.

    Args:
        None
        
    Returns:
        Any: The computed result.
        
    Raises:
        Exception: If the operation fails.
        
    Examples:
        >>> result = shutdown_pools()
    """
    playwright_pool.shutdown(wait=False)
    nse_pool.shutdown(wait=False)
    yahoo_pool.shutdown(wait=False)
    db_pool.shutdown(wait=False)
    research_pool.shutdown(wait=False)
