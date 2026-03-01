import argparse
import json
import logging
import multiprocessing as mp
import os
import tempfile
import traceback
from datetime import date, datetime, timedelta

import pandas as pd

from datasources.alpha_vantage_source import AlphaVantageDailySource
from datasources.aaii_sentiment_source import AAIISentimentSource
from datasources.base import BaseDataSource
from datasources.cboe_vix_source import CBOEVIXSource
from datasources.cnn_fear_greed_source import CNNFearGreedSource
from datasources.finra_margin_source import FinraMarginDebtSource
from datasources.fred_source import FREDSeriesSource
from datasources.gdelt_risk_source import GDELTRiskSource
from datasources.google_trends_risk_source import GoogleTrendsRiskSource
from datasources.vix_term_structure_source import VIXTermStructureSource
from datasources.wikipedia_pageviews_source import WikipediaPageviewsRiskSource
from datasources.yahoo_source import YahooPriceSource
from factors.aaii_daily_ffill import build_aaii_daily_ffill
from factors.breadth_proxy import build_breadth_proxy_a_b, save_breadth_proxy_csvs

from db import load_csv_to_db


DAILY_SOURCES = [
    "spx",
    "spy",
    "qqq",
    "iwm",
    "hyg",
    "rut",
    "vix",
    "vix_term",
    #"google_trends_risk",
    "wikipedia_pageviews_risk",
    "gdelt_risk",
    "ig_oas",
    "hy_oas",
    "fear_greed",
    "aaii_sentiment",
    "fed_balance_sheet",
    "margin_debt",
    "tips10",
    "ust10",
    "ibb",
    "xbi",
    "gdx",
    "gld",
]
REQUIRE_NON_EMPTY_SOURCES = {"gdelt_risk", "google_trends_risk"}
DAILY_WINDOW_DAYS = 7
WEB_SCRAPE_SOURCES = {"fear_greed", "aaii_sentiment"}


def setup_run_logger(log_dir: str = "logs") -> tuple[logging.Logger, str]:
    os.makedirs(log_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"{ts}.log")

    logger = logging.getLogger(f"market_scraper_run_{ts}")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(fmt)
    logger.addHandler(stream_handler)

    return logger, log_path


def build_source(name: str) -> BaseDataSource:
    name = name.lower()
    if name == "spx":
        # S&P 500 index via Yahoo Finance
        return YahooPriceSource("^GSPC", name="spx")
    if name == "spy":
        # S&P 500 ETF via Yahoo Finance (tradable proxy, includes adj_close)
        return YahooPriceSource("SPY", name="spy")
    if name == "qqq":
        # Nasdaq-100 ETF (growth proxy)
        return YahooPriceSource("QQQ", name="qqq")
    if name == "hyg":
        # High Yield Corporate Bond ETF (credit proxy)
        return YahooPriceSource("HYG", name="hyg")
    if name == "iwm":
        # Russell 2000 ETF (small-cap proxy)
        return YahooPriceSource("IWM", name="iwm")
    if name == "rut":
        return YahooPriceSource("^RUT", name="russell_2000")
    if name == "gdx":
        return YahooPriceSource("GDX")
    if name == "gld":
        return YahooPriceSource("GLD")
    if name == "ibb":
        return YahooPriceSource("IBB")
    if name == "xbi":
        return YahooPriceSource("XBI")
    if name == "vix":
        return CBOEVIXSource()
    if name == "vix_term":
        return VIXTermStructureSource()
    #if name == "google_trends_risk":
    #    return GoogleTrendsRiskSource()
    if name == "wikipedia_pageviews_risk":
        return WikipediaPageviewsRiskSource()
    if name == "gdelt_risk":
        return GDELTRiskSource()
    if name == "fear_greed":
        return CNNFearGreedSource(name="fear_greed")
    if name == "aaii_sentiment":
        return AAIISentimentSource(name="aaii_sentiment")
    if name == "hy_oas":
        # High Yield Option-Adjusted Spread series from FRED
        # Typical series id is "BAMLH0A0HYM2" (ICE BofA US High Yield OAS)
        return FREDSeriesSource("BAMLH0A0HYM2", name="hy_oas")
    if name == "ig_oas":
        # Investment Grade Option-Adjusted Spread series from FRED
        # Typical series id is "BAMLC0A0CM" (ICE BofA US Corporate IG OAS)
        return FREDSeriesSource("BAMLC0A0CM", name="ig_oas")
    if name == "fed_balance_sheet":
        # Fed balance sheet total assets, weekly (FRED WALCL)
        return FREDSeriesSource("WALCL", name="fed_balance_sheet")
    if name == "margin_debt":
        # FINRA monthly margin debt (debit balances in margin accounts)
        return FinraMarginDebtSource(name="margin_debt")
    if name == "tips10":
        # 10Y TIPS yield, e.g. "DFII10" in FRED
        return FREDSeriesSource("DFII10", name="tips10")
    if name == "ust10":
        # 10Y nominal Treasury yield, e.g. "DGS10"
        return FREDSeriesSource("DGS10", name="ust10")
    if name.startswith("av:"):
        symbol = name.split(":", 1)[1]
        return AlphaVantageDailySource(symbol)
    raise ValueError(f"Unknown source name: {name}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Market data scraper with resume support.")
    parser.add_argument(
        "--sources",
        nargs="+",
        default=[],
        help=(
            "List of sources to download, e.g. spx spy qqq hyg iwm rut vix hy_oas ig_oas fed_balance_sheet margin_debt "
            "vix_term google_trends_risk wikipedia_pageviews_risk gdelt_risk "
            "fear_greed aaii_sentiment tips10 ust10 gdx gld ibb xbi "
            "or av:SPY for Alpha Vantage."
        ),
    )
    parser.add_argument(
        "--daily",
        action="store_true",
        help="Use built-in daily source set (spx spy qqq iwm hyg rut vix vix_term google_trends_risk wikipedia_pageviews_risk gdelt_risk ig_oas hy_oas fear_greed aaii_sentiment fed_balance_sheet margin_debt tips10 ust10 ibb xbi gdx gld).",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="If set, ignore previous state and redownload full history.",
    )
    parser.add_argument(
        "--years",
        type=int,
        default=15,
        help="Number of years of history to request (default: 15).",
    )
    parser.add_argument(
        "--overlap-trading-days",
        type=int,
        default=7,
        help="For non-refresh incremental updates, re-pull this many recent trading days to backfill missed dates (default: 7).",
    )
    parser.add_argument(
        "--source-timeout-seconds",
        type=int,
        default=180,
        help="Per-source download timeout in seconds (default: 180).",
    )
    parser.add_argument(
        "--db",
        action="store_true",
        help="After downloading each source, load CSV data into MySQL.",
    )
    parser.add_argument(
        "--load-only",
        action="store_true",
        help="Only load existing CSVs into MySQL, skip download.",
    )
    parser.add_argument(
        "--compute-breadth-proxy",
        action="store_true",
        help="Compute breadth proxy A/B from local ETF CSVs and save to data/breadth_proxy_a.csv and data/breadth_proxy_b.csv.",
    )
    parser.add_argument(
        "--aaii-historical-file",
        type=str,
        default="",
        help=(
            "Optional local AAII historical file (.xls/.xlsx/.csv). "
            "When provided, aaii_sentiment source uses it to backfill long history."
        ),
    )
    parser.add_argument(
        "--aaii-cookie",
        type=str,
        default="",
        help=(
            "Optional Cookie header for AAII historical xls download "
            "(used when direct download returns 403)."
        ),
    )
    args = parser.parse_args()
    if args.daily:
        merged = list(dict.fromkeys([*DAILY_SOURCES, *args.sources]))
        args.sources = merged

    if not args.sources and not args.compute_breadth_proxy:
        parser.error("Either provide --sources, use --daily, or use --compute-breadth-proxy.")
    return args


def _download_source_worker(
    src_name: str,
    start_iso: str,
    end_iso: str,
    refresh: bool,
    overlap_trading_days: int,
    result_path: str,
) -> None:
    payload: dict[str, object]
    try:
        source = build_source(src_name)
        start_date = date.fromisoformat(start_iso)
        end_date = date.fromisoformat(end_iso)
        df = source.update(
            start_date=start_date,
            end_date=end_date,
            refresh=refresh,
            overlap_trading_days=overlap_trading_days,
        )
        idx = pd.to_datetime(df.index, errors="coerce")
        window_rows = int(((idx.date >= start_date) & (idx.date <= end_date)).sum())
        payload = {
            "ok": True,
            "rows": window_rows,
            "data_path": source.data_path,
            "table_name": source.name,
        }
    except Exception:
        payload = {
            "ok": False,
            "error": traceback.format_exc(),
        }

    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(payload, f)


def _download_with_timeout(
    src_name: str,
    start_d: date,
    end_d: date,
    refresh: bool,
    overlap_trading_days: int,
    timeout_seconds: int,
) -> dict[str, object]:
    with tempfile.NamedTemporaryFile(prefix=f"{src_name}_", suffix=".json", delete=False) as tf:
        result_path = tf.name

    proc = mp.Process(
        target=_download_source_worker,
        args=(
            src_name,
            start_d.isoformat(),
            end_d.isoformat(),
            refresh,
            overlap_trading_days,
            result_path,
        ),
    )
    proc.start()
    proc.join(timeout=max(1, timeout_seconds))

    if proc.is_alive():
        proc.terminate()
        proc.join(timeout=3)
        try:
            os.remove(result_path)
        except OSError:
            pass
        return {"ok": False, "timeout": True, "error": f"source timeout after {timeout_seconds}s"}

    if proc.exitcode != 0:
        try:
            os.remove(result_path)
        except OSError:
            pass
        return {"ok": False, "error": f"worker exited with code {proc.exitcode}"}

    try:
        with open(result_path, "r", encoding="utf-8") as f:
            return json.load(f)
    finally:
        try:
            os.remove(result_path)
        except OSError:
            pass


def main() -> None:
    args = parse_args()
    mp.freeze_support()
    if args.aaii_historical_file:
        os.environ["AAII_HISTORICAL_FILE"] = args.aaii_historical_file
    if args.aaii_cookie:
        os.environ["AAII_COOKIE"] = args.aaii_cookie

    logger, log_path = setup_run_logger()
    logger.info("Run started. log_file=%s", log_path)
    today = date.today()
    default_start = date(today.year - args.years, today.month, today.day)
    daily_api_start = today - timedelta(days=DAILY_WINDOW_DAYS)
    failed_sources: list[str] = []

    if args.sources:
        for src_name in args.sources:
            try:
                source = build_source(src_name)
                if args.load_only:
                    if not os.path.exists(source.data_path):
                        logger.warning("CSV not found for '%s', skip: %s", src_name, source.data_path)
                        continue
                    logger.info("Loading '%s' into MySQL from %s", src_name, source.data_path)
                    n = load_csv_to_db(source.data_path, table_name=source.name)
                    logger.info("  -> %s rows upserted", n)
                else:
                    start = daily_api_start if args.daily and src_name not in WEB_SCRAPE_SOURCES else default_start
                    logger.info("Downloading source '%s' into %s (refresh=%s)", src_name, source.data_path, args.refresh)
                    result = _download_with_timeout(
                        src_name=src_name,
                        start_d=start,
                        end_d=today,
                        refresh=args.refresh,
                        overlap_trading_days=args.overlap_trading_days,
                        timeout_seconds=args.source_timeout_seconds,
                    )
                    if not result.get("ok"):
                        failed_sources.append(src_name)
                        if result.get("timeout"):
                            logger.error("Source '%s' timeout after %s seconds. Skip to next source.", src_name, args.source_timeout_seconds)
                        else:
                            logger.error("Source '%s' failed: %s", src_name, result.get("error", "unknown error"))
                        continue

                    rows = int(result.get("rows", 0))
                    logger.info("  -> %s rows saved", rows)
                    if rows == 0 and src_name in REQUIRE_NON_EMPTY_SOURCES:
                        failed_sources.append(src_name)
                        logger.error("Source '%s' returned 0 rows. Mark as failed.", src_name)
                        continue
                    if args.db and rows > 0:
                        logger.info("  Loading into MySQL...")
                        data_path = str(result.get("data_path", source.data_path))
                        table_name = str(result.get("table_name", source.name))
                        if args.daily and src_name not in WEB_SCRAPE_SOURCES:
                            n = load_csv_to_db(
                                data_path,
                                table_name=table_name,
                                start_date=start,
                                end_date=today,
                            )
                        else:
                            n = load_csv_to_db(data_path, table_name=table_name)
                        logger.info("  -> %s rows upserted", n)
                        if source.name == "aaii_sentiment":
                            daily_df = build_aaii_daily_ffill(source.data_path)
                            if not daily_df.empty:
                                daily_path = os.path.join("data", "aaii_sentiment_daily.csv")
                                out = daily_df.copy()
                                out.index = pd.to_datetime(out.index)
                                out.index.name = "date"
                                out.to_csv(daily_path)
                                n_daily = load_csv_to_db(daily_path, table_name="aaii_sentiment_daily")
                                logger.info("  -> aaii_sentiment_daily: %s rows upserted", n_daily)
            except Exception:
                failed_sources.append(src_name)
                logger.exception("Source '%s' failed", src_name)

    if args.compute_breadth_proxy:
        try:
            logger.info("Computing breadth proxy A/B from local ETF CSVs...")
            proxies = build_breadth_proxy_a_b(data_dir="data")
            out_paths = save_breadth_proxy_csvs(proxies, data_dir="data")
            logger.info("  -> breadth_proxy_a rows: %s, csv: %s", len(proxies["a"]), out_paths["a"])
            logger.info("  -> breadth_proxy_b rows: %s, csv: %s", len(proxies["b"]), out_paths["b"])
            if args.db:
                logger.info("  Loading breadth proxies into MySQL...")
                n_a = load_csv_to_db(out_paths["a"], table_name="breadth_proxy_a")
                n_b = load_csv_to_db(out_paths["b"], table_name="breadth_proxy_b")
                logger.info("  -> breadth_proxy_a: %s rows upserted", n_a)
                logger.info("  -> breadth_proxy_b: %s rows upserted", n_b)
        except Exception:
            failed_sources.append("breadth_proxy")
            logger.exception("Breadth proxy computation failed")

    if failed_sources:
        failed_text = ", ".join(failed_sources)
        logger.error("Run finished with failed sources: %s", failed_text)
        logger.error("See log for details: %s", log_path)
        raise SystemExit(1)

    logger.info("Run finished successfully. See log: %s", log_path)


if __name__ == "__main__":
    main()
