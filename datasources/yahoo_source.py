from datetime import date
from typing import Optional

import pandas as pd
import yfinance as yf

from .base import BaseDataSource
from .yf_utils import ensure_yf_tz_cache


class YahooPriceSource(BaseDataSource):
    """
    Generic Yahoo Finance daily price downloader for a single symbol.
    """

    def __init__(
        self,
        symbol: str,
        name: Optional[str] = None,
        data_dir: str = "data",
        state_dir: str = "state",
    ) -> None:
        self.symbol = symbol
        display_name = name or f"yahoo_{symbol}"
        super().__init__(display_name, data_dir=data_dir, state_dir=state_dir)

    def _fetch(self, start_date: date, end_date: date) -> pd.DataFrame:
        ensure_yf_tz_cache()
        df = yf.download(
            self.symbol,
            start=start_date,
            end=end_date,
            progress=False,
            auto_adjust=False,
        )
        if df.empty:
            return df
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
        df.index.name = "date"
        return df

