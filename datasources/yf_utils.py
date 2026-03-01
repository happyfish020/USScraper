import os

import yfinance as yf


def ensure_yf_tz_cache(cache_dir: str = "state/yf_tz_cache") -> None:
    """
    Ensure yfinance timezone cache is written to a project-local path.
    This avoids permission issues when user home cache path is unavailable.
    """
    os.makedirs(cache_dir, exist_ok=True)
    yf.set_tz_cache_location(cache_dir)

