from datetime import date, datetime
from io import BytesIO
import os
import random
import re
import time

import cloudscraper
import pandas as pd
from bs4 import BeautifulSoup

from .base import BaseDataSource


class AAIISentimentSource(BaseDataSource):
    """
    AAII weekly sentiment survey source (bull/bear/neutral).
    """

    URL = "https://www.aaii.com/sentimentsurvey/sent_results"
    HISTORICAL_XLS_URL = "https://www.aaii.com/files/surveys/sentiment.xls"
    DATE_RE = re.compile(r"^[A-Za-z]{3}\s+\d{1,2}$")
    BROWSERS = [
        {"browser": "chrome", "platform": "windows", "desktop": True},
        {"browser": "chrome", "platform": "darwin", "desktop": True},
        {"browser": "firefox", "platform": "windows", "desktop": True},
        {"browser": "firefox", "platform": "linux", "desktop": True},
    ]

    def __init__(self, name: str = "aaii_sentiment") -> None:
        super().__init__(name=name)
        self.historical_file = os.getenv("AAII_HISTORICAL_FILE", "").strip()
        self.cookie = os.getenv("AAII_COOKIE", "").strip()

    def _fetch(self, start_date: date, end_date: date) -> pd.DataFrame:
        try:
            frames: list[pd.DataFrame] = []
            hist = self._fetch_historical(end_date)
            if not hist.empty:
                frames.append(hist)

            recent_rows = self._download_rows(end_date.year)
            if recent_rows:
                recent = pd.DataFrame(recent_rows)
                frames.append(recent)

            if not frames:
                raise ValueError("AAII source returned no rows from historical and recent channels.")

            df = pd.concat(frames, axis=0, ignore_index=True)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = df.dropna(subset=["date"])
            df = df.sort_values("date")
            df = df.drop_duplicates(subset=["date"], keep="last")
            df["bull_bear_spread"] = df["bull"] - df["bear"]
            mask = (df["date"].dt.date >= start_date) & (df["date"].dt.date <= end_date)
            df = df.loc[mask, ["date", "bull", "bear", "neutral", "bull_bear_spread"]]
            return df.set_index("date").sort_index()
        except Exception:
            if not self._has_local_cache():
                raise
            local = self._read_local()
            idx = pd.to_datetime(local.index)
            mask = (idx.date >= start_date) & (idx.date <= end_date)
            return local.loc[mask]

    def _fetch_historical(self, end_date: date) -> pd.DataFrame:
        if self.historical_file and os.path.exists(self.historical_file):
            return self._read_historical_file(self.historical_file)
        xls_bytes = self._download_historical_xls_bytes()
        if not xls_bytes:
            return pd.DataFrame(columns=["date", "bull", "bear", "neutral"])
        return self._read_historical_bytes(xls_bytes)

    def _download_historical_xls_bytes(self) -> bytes:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Referer": self.URL,
        }
        if self.cookie:
            headers["Cookie"] = self.cookie

        last_err = None
        for _ in range(3):
            try:
                scraper = cloudscraper.create_scraper(browser=random.choice(self.BROWSERS))
                resp = scraper.get(self.HISTORICAL_XLS_URL, headers=headers, timeout=30)
                if resp.status_code == 200 and resp.content:
                    return resp.content
                if resp.status_code in (401, 403):
                    return b""
                resp.raise_for_status()
            except Exception as exc:
                last_err = exc
                time.sleep(0.8)
        if last_err:
            raise last_err
        return b""

    def _read_historical_file(self, path: str) -> pd.DataFrame:
        ext = os.path.splitext(path)[1].lower()
        if ext in (".xls", ".xlsx"):
            df = pd.read_excel(path)
        else:
            df = pd.read_csv(path)
        return self._normalize_historical_df(df)

    def _read_historical_bytes(self, payload: bytes) -> pd.DataFrame:
        if not payload:
            return pd.DataFrame(columns=["date", "bull", "bear", "neutral"])
        try:
            df = pd.read_excel(BytesIO(payload), engine="xlrd")
        except ImportError as exc:
            raise RuntimeError(
                "xlrd is required to parse AAII historical .xls. Install: pip install xlrd>=2.0.1"
            ) from exc
        except Exception:
            # Fallback in case source changes to xlsx content.
            df = pd.read_excel(BytesIO(payload))
        return self._normalize_historical_df(df)

    def _normalize_historical_df(self, raw: pd.DataFrame) -> pd.DataFrame:
        if raw.empty:
            return pd.DataFrame(columns=["date", "bull", "bear", "neutral"])
        df = raw.copy()
        norm = {str(c).strip().lower(): c for c in df.columns}
        date_col = norm.get("reported date") or norm.get("date")
        bull_col = norm.get("bullish") or norm.get("bull")
        bear_col = norm.get("bearish") or norm.get("bear")
        neutral_col = norm.get("neutral")
        if not (date_col and bull_col and bear_col and neutral_col):
            raise ValueError(f"AAII historical columns not found. got={list(df.columns)}")

        out = pd.DataFrame(
            {
                "date": pd.to_datetime(df[date_col], errors="coerce"),
                "bull": df[bull_col].map(self._pct_to_float),
                "bear": df[bear_col].map(self._pct_to_float),
                "neutral": df[neutral_col].map(self._pct_to_float),
            }
        )
        out = out.dropna(subset=["date"]).sort_values("date")
        return out

    def _download_rows(self, latest_year: int) -> list[dict]:
        last_err = None
        for _ in range(6):
            browser = random.choice(self.BROWSERS)
            try:
                scraper = cloudscraper.create_scraper(browser=browser)
                resp = scraper.get(self.URL, timeout=30)
                resp.raise_for_status()
                html = resp.text
                if self._is_challenge_page(html):
                    time.sleep(1.0)
                    continue
                rows = self._extract_rows(html, latest_year)
                if rows:
                    return rows
                time.sleep(0.8)
            except Exception as exc:
                last_err = exc
                time.sleep(0.8)
        if last_err:
            raise last_err
        return []

    @staticmethod
    def _is_challenge_page(html: str) -> bool:
        low = html.lower()
        return "pardon our interruption" in low or "noindex, nofollow" in low

    def _extract_rows(self, html: str, latest_year: int) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for tr in soup.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) < 4:
                continue
            date_txt = tds[0].get_text(" ", strip=True)
            if not self.DATE_RE.match(date_txt):
                continue
            bull_txt = tds[1].get_text(" ", strip=True)
            neutral_txt = tds[2].get_text(" ", strip=True)
            bear_txt = tds[3].get_text(" ", strip=True)
            if "%" not in bull_txt or "%" not in neutral_txt or "%" not in bear_txt:
                continue
            rows.append(
                {
                    "raw_date": date_txt,
                    "bull": self._pct_to_float(bull_txt),
                    "neutral": self._pct_to_float(neutral_txt),
                    "bear": self._pct_to_float(bear_txt),
                }
            )

        if not rows:
            return []

        inferred = []
        year = latest_year
        prev_month = None
        for item in rows:
            month = datetime.strptime(item["raw_date"], "%b %d").month
            if prev_month is not None and month > prev_month:
                year -= 1
            d = datetime.strptime(f"{item['raw_date']} {year}", "%b %d %Y")
            inferred.append(
                {
                    "date": pd.Timestamp(d.date()),
                    "bull": item["bull"],
                    "bear": item["bear"],
                    "neutral": item["neutral"],
                }
            )
            prev_month = month
        return inferred

    @staticmethod
    def _pct_to_float(value: str) -> float:
        if pd.isna(value):
            return float("nan")
        if isinstance(value, (int, float)):
            return float(value)
        return float(str(value).replace("%", "").strip())

    def _has_local_cache(self) -> bool:
        return bool(self.data_path) and os.path.exists(self.data_path)
