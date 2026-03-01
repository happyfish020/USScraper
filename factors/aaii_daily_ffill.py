import pandas as pd


def build_aaii_daily_ffill(weekly_csv_path: str) -> pd.DataFrame:
    """
    Convert AAII weekly sentiment to business-day frequency via forward fill.
    """
    df = pd.read_csv(weekly_csv_path)
    if df.empty:
        return pd.DataFrame()

    date_col = "date" if "date" in df.columns else df.columns[0]
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df = df.dropna(subset=[date_col]).set_index(date_col).sort_index()

    keep = [c for c in ["bull", "bear", "neutral", "bull_bear_spread"] if c in df.columns]
    for c in keep:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[keep]
    if df.empty:
        return df

    bdays = pd.date_range(df.index.min(), df.index.max(), freq="B")
    daily = df.reindex(bdays).ffill()
    daily.index.name = "date"
    return daily
