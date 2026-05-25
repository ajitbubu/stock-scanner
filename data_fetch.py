"""Data fetch layer: yfinance wrappers and constituent list scraping.

Pure data layer — no Streamlit imports here. Caching is applied in app.py
so this module stays testable and reusable.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd
import yfinance as yf

from constants import (
    DJIA_FALLBACK,
    NASDAQ_100_FALLBACK,
    UNIVERSE_DJIA,
    UNIVERSE_NASDAQ100,
    WIKIPEDIA_DJIA_URL,
    WIKIPEDIA_NASDAQ100_URL,
)

logger = logging.getLogger(__name__)


def _scrape_tickers(url: str, ticker_column_candidates: tuple[str, ...]) -> Optional[list[str]]:
    """Scrape ticker symbols from a Wikipedia table. Returns None on failure."""
    try:
        tables = pd.read_html(url)
    except Exception as exc:
        logger.warning("Wikipedia scrape failed for %s: %s", url, exc)
        return None

    for table in tables:
        cols_lower = {str(c).lower(): c for c in table.columns}
        for candidate in ticker_column_candidates:
            if candidate.lower() in cols_lower:
                col = cols_lower[candidate.lower()]
                tickers = (
                    table[col]
                    .astype(str)
                    .str.strip()
                    .str.replace(".", "-", regex=False)  # BRK.B -> BRK-B for yfinance
                    .tolist()
                )
                tickers = [t for t in tickers if t and t.lower() != "nan"]
                if len(tickers) >= 20:
                    return tickers
    return None


def get_nasdaq100_tickers() -> list[str]:
    """Return NASDAQ-100 tickers. Falls back to hardcoded list on scrape failure."""
    tickers = _scrape_tickers(WIKIPEDIA_NASDAQ100_URL, ("Ticker", "Symbol"))
    if tickers is None:
        logger.info("Using NASDAQ-100 fallback list (%d tickers)", len(NASDAQ_100_FALLBACK))
        return list(NASDAQ_100_FALLBACK)
    return tickers


def get_djia_tickers() -> list[str]:
    """Return Dow Jones Industrial Average tickers. Falls back on scrape failure."""
    tickers = _scrape_tickers(WIKIPEDIA_DJIA_URL, ("Symbol", "Ticker"))
    if tickers is None:
        logger.info("Using DJIA fallback list (%d tickers)", len(DJIA_FALLBACK))
        return list(DJIA_FALLBACK)
    return tickers


def get_universe_tickers(universe: str) -> list[str]:
    """Dispatch to the right ticker fetcher based on universe name."""
    if universe == UNIVERSE_NASDAQ100:
        return get_nasdaq100_tickers()
    if universe == UNIVERSE_DJIA:
        return get_djia_tickers()
    raise ValueError(f"Unknown universe: {universe!r}")


def fetch_price_history(tickers: list[str], period: str = "2mo") -> pd.DataFrame:
    """Batched OHLCV download for a list of tickers.

    Returns a long-form DataFrame with columns:
        ticker, Date, Open, High, Low, Close, Volume
    Empty DataFrame if the download fails or returns nothing.
    """
    if not tickers:
        return pd.DataFrame()

    try:
        raw = yf.download(
            tickers=tickers,
            period=period,
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
    except Exception as exc:
        logger.error("yfinance batch download failed: %s", exc)
        return pd.DataFrame()

    if raw is None or raw.empty:
        return pd.DataFrame()

    frames: list[pd.DataFrame] = []
    if len(tickers) == 1:
        df = raw.copy()
        df["ticker"] = tickers[0]
        df = df.reset_index()
        frames.append(df)
    else:
        for ticker in tickers:
            if ticker not in raw.columns.get_level_values(0):
                continue
            df = raw[ticker].copy()
            df["ticker"] = ticker
            df = df.reset_index().dropna(subset=["Close"])
            if not df.empty:
                frames.append(df)

    if not frames:
        return pd.DataFrame()

    out = pd.concat(frames, ignore_index=True)
    return out


def fetch_fundamentals(ticker: str) -> Optional[dict]:
    """Fetch fundamentals (P/E, name, price) for a single ticker.

    Returns None if the ticker has no trailing P/E (filtered out per spec).
    Returns a dict {ticker, name, price, pe} otherwise.
    """
    try:
        info = yf.Ticker(ticker).info
    except Exception as exc:
        logger.warning("Fundamentals fetch failed for %s: %s", ticker, exc)
        return None

    if not info:
        return None

    pe = info.get("trailingPE")
    if pe is None or pe != pe or pe <= 0:  # NaN check via self-comparison
        return None

    return {
        "ticker": ticker,
        "name": info.get("longName") or info.get("shortName") or ticker,
        "price": info.get("currentPrice") or info.get("regularMarketPrice"),
        "pe": float(pe),
    }


def fetch_fundamentals_bulk(tickers: list[str]) -> tuple[list[dict], list[str]]:
    """Fetch fundamentals for many tickers. Returns (rows, excluded_tickers).

    excluded_tickers are those missing trailing P/E or that errored during fetch.
    """
    rows: list[dict] = []
    excluded: list[str] = []
    for ticker in tickers:
        row = fetch_fundamentals(ticker)
        if row is None:
            excluded.append(ticker)
        else:
            rows.append(row)
    return rows, excluded
