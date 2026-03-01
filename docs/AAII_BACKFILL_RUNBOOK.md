# AAII Backfill Runbook (USScraper)

This runbook is for filling `aaii_sentiment` history to cover UTRBE validation windows such as `2025-03`.

## Goal

- Build weekly table: `aaii_sentiment`
- Build daily ffill table: `aaii_sentiment_daily`
- Ensure coverage includes `2025-03-01` to `2025-03-31`

## Data Channels in Code

`datasources/aaii_sentiment_source.py` now uses this priority:

1. Local historical file (`--aaii-historical-file` or `AAII_HISTORICAL_FILE`)
2. Direct historical xls download (optional `--aaii-cookie` or `AAII_COOKIE`)
3. Public recent page fallback (`/sentimentsurvey/sent_results`, usually recent weeks only)

If (1) or (2) is unavailable, only recent rows are produced.

## Prerequisites

1. Install dependencies:

```powershell
pip install -r requirements.txt
```

2. Ensure DB env vars are set when writing to DB:

```powershell
$env:MYSQL_HOST="localhost"
$env:MYSQL_PORT="3306"
$env:MYSQL_USER="us_secopr"
$env:MYSQL_PASSWORD="***"
$env:MYSQL_DATABASE="us_sec"
```

## Recommended Backfill Procedure

### Step 1: Prepare historical file (preferred)

- Download AAII historical survey file from the website while logged in.
- Save it locally as `.xls`, `.xlsx`, or `.csv`.
- Expected columns:
  - `Reported Date`
  - `Bullish`
  - `Neutral`
  - `Bearish`

### Step 2: Run full refresh with historical file

```powershell
python main.py --sources aaii_sentiment --refresh --years 25 --aaii-historical-file "D:\data\sentiment.xls" --db
```

This writes:

- `data\aaii_sentiment.csv`
- `data\aaii_sentiment_daily.csv`
- MySQL `aaii_sentiment`
- MySQL `aaii_sentiment_daily`

### Step 3: Verify coverage

```sql
SELECT MIN(date) AS min_d, MAX(date) AS max_d, COUNT(*) AS n
FROM aaii_sentiment;

SELECT MIN(date) AS min_d, MAX(date) AS max_d, COUNT(*) AS n
FROM aaii_sentiment_daily;

SELECT date, bull, bear, neutral, bull_bear_spread
FROM aaii_sentiment
WHERE date BETWEEN '2025-03-01' AND '2025-03-31'
ORDER BY date;

SELECT date, bull, bear, neutral, bull_bear_spread
FROM aaii_sentiment_daily
WHERE date BETWEEN '2025-03-01' AND '2025-03-31'
ORDER BY date;
```

Acceptance criteria:

1. Weekly table has rows before `2025-03-01`.
2. Daily table has no missing trading days in March 2025.
3. `bull_bear_spread = bull - bear`.

## Optional: Cookie-based direct download

If direct historical xls returns 403, you can pass Cookie header value from browser session:

```powershell
python main.py --sources aaii_sentiment --refresh --years 25 --aaii-cookie "cookie_string_here" --db
```

Notes:

- Keep cookie private; do not commit it.
- Cookie session can expire; historical file mode is more stable for team ops.

## Daily Operation After Backfill

After history is complete, run incremental updates:

```powershell
python main.py --daily --db
```

This keeps `aaii_sentiment` and `aaii_sentiment_daily` up to date.

