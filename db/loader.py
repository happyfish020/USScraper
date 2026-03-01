"""
Load CSV data into MySQL. Each data source gets its own table.
Creates table if not exists, indexes on date. Inserts new rows or updates existing (upsert).
"""

import os
import re
from datetime import date, datetime
from typing import Optional

import pandas as pd
import pymysql
from pymysql.cursors import DictCursor

from .config import MYSQL_CONFIG


def _sanitize_table_name(name: str) -> str:
    """Convert to valid SQL identifier: alphanumeric + underscore."""
    return re.sub(r"[^a-z0-9_]", "_", name.lower())


def _sanitize_column(col: str) -> str:
    """MySQL column name: backtick if reserved, else sanitize."""
    s = re.sub(r"[^a-z0-9_]", "_", col.lower())
    reserved = {"date", "index", "key", "order", "select", "value"}
    return f"`{s}`" if s in reserved else s


def _canonical_col_name(col: str) -> str:
    s = str(col).strip().lower()
    if "adj" in s and "close" in s:
        return "adj_close"
    if "volume" in s or re.search(r"\bvol\b", s):
        return "volume"
    if "open" in s:
        return "open"
    if "high" in s:
        return "high"
    if "low" in s:
        return "low"
    if "close" in s:
        return "close"
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _read_csv_normalized(csv_path: str) -> pd.DataFrame:
    """
    Read CSV handling both clean format (date,col1,col2) and yfinance multi-row header.
    Returns DataFrame with date index and numeric columns.
    """
    raw = pd.read_csv(csv_path, low_memory=False)

    # yfinance format: first column "Price" contains "Ticker","date", then dates
    if raw.columns[0].lower() in ("price", "date") and len(raw) > 0:
        # Drop metadata rows (Ticker, date header row)
        first_col = raw.iloc[:, 0].astype(str)
        mask = first_col.str.match(r"^\d{4}-\d{2}-\d{2}", na=False)
        if not mask.any():
            return pd.DataFrame()
        raw = raw.loc[mask].copy()
        dates = pd.to_datetime(raw.iloc[:, 0])
        raw = raw.iloc[:, 1:].copy()
        raw.index = dates
        raw.index.name = "date"
    else:
        # Standard format: date column exists
        date_col = None
        for c in ("date", "Date"):
            if c in raw.columns:
                date_col = c
                break
        if date_col is None:
            date_col = raw.columns[0]
        raw[date_col] = pd.to_datetime(raw[date_col], errors="coerce")
        raw = raw.dropna(subset=[date_col])
        raw = raw.set_index(date_col)
        raw.index.name = "date"

    # Normalize header names and collapse possible legacy tuple-like duplicates.
    norm_cols = []
    for c in raw.columns:
        s = str(c).strip().lower()
        m = re.match(r"^\('([^']+)',\s*'[^']+'\)$", s)
        if m:
            s = m.group(1)
        norm_cols.append(_canonical_col_name(s))
    raw.columns = norm_cols
    if raw.columns.duplicated().any():
        raw = raw.T.groupby(level=0).first().T

    # Coerce numeric
    for c in raw.columns:
        raw[c] = pd.to_numeric(raw[c], errors="coerce")
    raw = raw.dropna(how="all", axis=1)
    return raw


def load_csv_to_db(
    csv_path: str,
    table_name: Optional[str] = None,
    start_date: Optional[date | datetime | str] = None,
    end_date: Optional[date | datetime | str] = None,
) -> int:
    """
    Load a data source's CSV into MySQL.

    - csv_path: full path to CSV file
    - table_name: table name; if None, derived from filename stem
    - Returns: number of rows upserted
    """
    path = csv_path
    table = _sanitize_table_name(table_name or os.path.splitext(os.path.basename(path))[0])
    if not os.path.exists(path):
        raise FileNotFoundError(f"CSV not found: {path}")

    df = _read_csv_normalized(path)
    if df.empty:
        return 0

    df = df.reset_index()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    if start_date is not None:
        start_d = pd.to_datetime(start_date).date()
        df = df.loc[df["date"] >= start_d]
    if end_date is not None:
        end_d = pd.to_datetime(end_date).date()
        df = df.loc[df["date"] <= end_d]
    if df.empty:
        return 0

    conn = pymysql.connect(**MYSQL_CONFIG, cursorclass=DictCursor)
    try:
        with conn.cursor() as cur:
            cols = ["date"] + [c for c in df.columns if c != "date"]
            col_defs = ["`date` DATE NOT NULL PRIMARY KEY"]
            for c in cols:
                if c == "date":
                    continue
                safe = _sanitize_column(c)
                col_defs.append(f"{safe} DOUBLE NULL")
            create_sql = f"CREATE TABLE IF NOT EXISTS `{table}` (\n  " + ",\n  ".join(col_defs) + "\n)"
            cur.execute(create_sql)

            # Build INSERT ... ON DUPLICATE KEY UPDATE
            placeholders = ", ".join(["%s"] * len(cols))
            col_list = ", ".join(_sanitize_column(c) if c != "date" else "`date`" for c in cols)
            update_parts = []
            for c in cols:
                if c == "date":
                    continue
                safe = _sanitize_column(c)
                update_parts.append(f"{safe} = VALUES({safe})")
            update_clause = ", ".join(update_parts)
            insert_sql = f"INSERT INTO `{table}` ({col_list}) VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {update_clause}"

            # Replace NA/NaN with None (MySQL uses NULL)
            df_clean = df[cols].astype(object).where(pd.notna(df[cols]), None)
            rows = df_clean.to_numpy().tolist()
            cur.executemany(insert_sql, rows)
            conn.commit()
            return len(rows)
    finally:
        conn.close()
