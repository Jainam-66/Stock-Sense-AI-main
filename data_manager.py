# data_manager.py
import time
import logging
from typing import List, Tuple
import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def _normalize_df(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Normalize a single-ticker DataFrame to a standard MultiIndex with (Date, Ticker)."""
    # ensure index is datetime and drop empty frames
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index, errors='coerce')
    # remove tz info if present
    try:
        df.index = df.index.tz_localize(None)
    except Exception:
        # if already tz-naive or can't localize, ignore
        pass
    # add ticker column and return
    df['Ticker'] = ticker
    df.reset_index(inplace=True)
    df.set_index(['Date', 'Ticker'], inplace=True)
    return df


def fetch_stock_data(tickers: List[str], start_date: str, end_date: str, pause: float = 0.5) -> pd.DataFrame:
    """
    Fetch OHLCV data for tickers between start_date and end_date.
    Returns a single DataFrame indexed by (Date, Ticker). Raises ValueError only if nothing at all could be fetched.
    - tickers: list of ticker symbols (e.g., ['AAPL','AMZN'])
    - start_date / end_date: strings parsable by pandas.to_datetime
    - pause: seconds to sleep between per-ticker requests (reduce rate-limit problems)
    """
    tickers = list(dict.fromkeys([t.upper().strip() for t in tickers if t and t.strip()]))  # unique normalized
    if not tickers:
        raise ValueError("No tickers provided")

    # Try batch download first (faster)
    try:
        logger.info("Trying batch download for tickers: %s", tickers)
        batch = yf.download(
            tickers=" ".join(tickers),
            start=start_date,
            end=end_date,
            group_by='ticker',    # group result by ticker when multiple tickers requested
            auto_adjust=False,
            threads=True,
            progress=False,
            prepost=False,
        )
        # If batch returns a multi-column DataFrame (multi-ticker), normalize per ticker
        frames = []
        if isinstance(batch, pd.DataFrame) and not batch.empty:
            # Check if it's multi-column (ticker, field) or single ticker (field columns)
            if isinstance(batch.columns, pd.MultiIndex):
                # multi-ticker
                for tk in tickers:
                    if tk in batch.columns.get_level_values(0):
                        sub = batch[tk].dropna(how='all')
                        df_t = _normalize_df(sub, tk)
                        if not df_t.empty:
                            frames.append(df_t)
            else:
                # single-ticker result
                df_t = _normalize_df(batch, tickers[0])
                if not df_t.empty:
                    frames.append(df_t)

        if frames:
            result = pd.concat(frames).sort_index()
            logger.info("Batch download successful, returning data for %d tickers", len(frames))
            return result
        else:
            logger.warning("Batch download returned empty result, falling back to per-ticker fetch")
    except Exception as e:
        logger.warning("Batch download failed: %s. Falling back to per-ticker fetch", repr(e))

    # Fallback: fetch each ticker individually (more robust)
    frames = []
    failed = []
    for tk in tickers:
        try:
            logger.info("Fetching ticker %s individually", tk)
            t = yf.Ticker(tk)
            hist = t.history(start=start_date, end=end_date, auto_adjust=False, prepost=False)
            df_t = _normalize_df(hist, tk)
            if df_t.empty:
                # sometimes history returns empty; try download for single ticker with threads=False
                logger.info("Individual history empty for %s — trying yf.download single-ticker", tk)
                single = yf.download(tickers=tk, start=start_date, end=end_date, threads=False, progress=False)
                df_t = _normalize_df(single, tk)
            if df_t.empty:
                logger.warning("No data for ticker %s", tk)
                failed.append(tk)
            else:
                frames.append(df_t)
        except Exception as e:
            logger.exception("Failed to fetch ticker %s reason: %s", tk, e)
            failed.append(tk)
        # polite pause to avoid rate limiting
        time.sleep(pause)

    if not frames:
        # nothing succeeded
        logger.error("All tickers failed: %s", failed)
        raise ValueError("No data retrieved from Yahoo Finance")

    if failed:
        logger.warning("Failed tickers: %s", failed)

    result = pd.concat(frames).sort_index()
    return result
