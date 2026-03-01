import io
from datetime import date

import pandas as pd
import requests

from .base import BaseDataSource


class FREDSeriesSource(BaseDataSource):
    """
    Simple CSV-based FRED series downloader (no API key required).

    It uses the public CSV endpoint:
      https://fred.stlouisfed.org/graph/fredgraph.csv?id=SERIES_ID
    """

    BASE_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

    def __init__(self, series_id: str, name: str | None = None) -> None:
        self.series_id = series_id
        display_name = name or f"fred_{series_id.lower()}"
        super().__init__(display_name)

    def _fetch(self, start_date: date, end_date: date) -> pd.DataFrame:
        params = {
            "id": self.series_id,
        }
        resp = requests.get(self.BASE_URL, params=params, timeout=30)
        resp.raise_for_status()
        df = pd.read_csv(
            io.StringIO(resp.text),
        )
        df = df.rename(columns={df.columns[0]: "date", self.series_id: "value"})
        df["date"] = pd.to_datetime(df["date"])
        mask = (df["date"].dt.date >= start_date) & (df["date"].dt.date <= end_date)
        df = df.loc[mask]
        df = df.set_index("date")
        return df

