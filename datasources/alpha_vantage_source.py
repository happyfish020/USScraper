import os
from datetime import date

import pandas as pd
import requests

from .base import BaseDataSource


class AlphaVantageDailySource(BaseDataSource):
    """
    Alpha Vantage daily adjusted time series downloader.

    Uses TIME_SERIES_DAILY_ADJUSTED endpoint.
    Requires an API key in environment variable ALPHAVANTAGE_API_KEY
    (or you can pass `api_key` explicitly).
    """

    BASE_URL = "https://www.alphavantage.co/query"

    def __init__(
        self,
        symbol: str,
        name: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.symbol = symbol
        self.api_key = api_key or os.getenv("ALPHAVANTAGE_API_KEY", "")
        if not self.api_key:
            raise ValueError("Alpha Vantage API key not provided. Set ALPHAVANTAGE_API_KEY.")
        display_name = name or f"av_{symbol}"
        super().__init__(display_name)

    def _fetch(self, start_date: date, end_date: date) -> pd.DataFrame:
        params = {
            "function": "TIME_SERIES_DAILY_ADJUSTED",
            "symbol": self.symbol,
            "outputsize": "full",
            "datatype": "json",
            "apikey": self.api_key,
        }
        resp = requests.get(self.BASE_URL, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        key = "Time Series (Daily)"
        if key not in data:
            raise ValueError(f"Unexpected Alpha Vantage response keys: {list(data.keys())}")

        records = []
        for d_str, values in data[key].items():
            d = pd.to_datetime(d_str).date()
            if d < start_date or d > end_date:
                continue
            row = {"date": pd.to_datetime(d_str)}
            for col, val in values.items():
                row[col] = float(val)
            records.append(row)

        if not records:
            return pd.DataFrame()
        df = pd.DataFrame.from_records(records)
        df = df.set_index("date")
        df = df.sort_index()
        return df

