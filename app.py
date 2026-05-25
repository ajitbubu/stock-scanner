"""Streamlit UI for the stock screener.

All @st.cache_data decorators live here so data_fetch.py stays
Streamlit-agnostic and unit-testable.
"""
from __future__ import annotations

import logging
from datetime import datetime

import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from constants import (
    DEFAULT_PE_MAX,
    DEFAULT_REFRESH_INTERVAL,
    DEFAULT_RSI_MIN,
    DEFAULT_VOLUME_RATIO_MIN,
    UNIVERSE_DJIA,
    UNIVERSE_NASDAQ100,
)
from data_fetch import (
    fetch_fundamentals_bulk,
    fetch_price_history,
    get_universe_tickers,
)
from screener import Thresholds, compute_composite_score, screen_universe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("stock_screener")


@st.cache_data(ttl=86400, show_spinner=False)
def cached_constituents(universe: str) -> list[str]:
    return get_universe_tickers(universe)


@st.cache_data(ttl=60, show_spinner=False)
def cached_prices(tickers: tuple[str, ...]) -> pd.DataFrame:
    return fetch_price_history(list(tickers))


@st.cache_data(ttl=3600, show_spinner=False)
def cached_fundamentals(tickers: tuple[str, ...]) -> tuple[list[dict], list[str]]:
    return fetch_fundamentals_bulk(list(tickers))


def render_sidebar() -> dict:
    st.sidebar.title("Settings")

    universe = st.sidebar.radio(
        "Universe",
        options=[UNIVERSE_NASDAQ100, UNIVERSE_DJIA],
        index=0,
    )

    refresh_seconds = st.sidebar.slider(
        "Auto-refresh interval (seconds)",
        min_value=15,
        max_value=300,
        value=DEFAULT_REFRESH_INTERVAL,
        step=15,
    )

    st.sidebar.subheader("Thresholds")
    pe_max = st.sidebar.slider("P/E max", 1.0, 100.0, DEFAULT_PE_MAX, step=1.0)
    vol_ratio_min = st.sidebar.slider(
        "Volume ratio min (× 20-day avg)", 0.5, 10.0, DEFAULT_VOLUME_RATIO_MIN, step=0.1
    )
    rsi_min = st.sidebar.slider("RSI min", 0.0, 100.0, DEFAULT_RSI_MIN, step=1.0)

    if st.sidebar.button("Force refresh (clear cache)", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    return {
        "universe": universe,
        "refresh_seconds": refresh_seconds,
        "thresholds": Thresholds(
            pe_max=pe_max, volume_ratio_min=vol_ratio_min, rsi_min=rsi_min
        ),
    }


def run_screen(universe: str, thresholds: Thresholds) -> tuple[pd.DataFrame, dict]:
    """Execute the full pipeline. Returns (results_df, summary_dict)."""
    tickers = cached_constituents(universe)

    with st.spinner(f"Loading {len(tickers)} tickers from {universe}..."):
        prices = cached_prices(tuple(tickers))
        fundamentals, excluded = cached_fundamentals(tuple(tickers))

    filtered = screen_universe(prices, fundamentals, thresholds)
    ranked = compute_composite_score(filtered)

    summary = {
        "universe_size": len(tickers),
        "with_fundamentals": len(fundamentals),
        "excluded_no_pe": len(excluded),
        "passed_filters": len(ranked),
    }
    return ranked, summary


def render_results(df: pd.DataFrame, summary: dict, last_refresh: datetime) -> None:
    st.caption(f"Last refresh: **{last_refresh.strftime('%Y-%m-%d %H:%M:%S')}** (15-min delayed data)")

    cols = st.columns(4)
    cols[0].metric("Universe size", summary["universe_size"])
    cols[1].metric("With P/E data", summary["with_fundamentals"])
    cols[2].metric("Excluded (no P/E)", summary["excluded_no_pe"])
    cols[3].metric("Passed all filters", summary["passed_filters"])

    if df.empty:
        st.warning("No tickers passed all three filters. Try relaxing thresholds in the sidebar.")
        return

    display = df[["ticker", "name", "price", "pe", "volume_ratio", "rsi", "score"]].copy()
    display.index = display.index + 1
    display.index.name = "Rank"

    st.dataframe(
        display,
        use_container_width=True,
        column_config={
            "ticker": st.column_config.TextColumn("Ticker", width="small"),
            "name": st.column_config.TextColumn("Company", width="large"),
            "price": st.column_config.NumberColumn("Price", format="$%.2f"),
            "pe": st.column_config.NumberColumn("P/E", format="%.2f"),
            "volume_ratio": st.column_config.NumberColumn("Vol Ratio", format="%.2fx"),
            "rsi": st.column_config.NumberColumn("RSI", format="%.1f"),
            "score": st.column_config.NumberColumn("Composite", format="%.3f"),
        },
    )

    st.caption(
        "Click any column header to sort. Composite score = mean of z-scores for "
        "(−P/E, volume ratio, RSI), ranked across the passing universe."
    )


def main() -> None:
    st.set_page_config(page_title="Stock Screener", page_icon=None, layout="wide")
    st.title("Stock Screener")
    st.markdown(
        "Filters NASDAQ-100 or Dow Jones constituents by **P/E < 20**, "
        "**volume > 2× 20-day avg**, and **RSI > 50**. Data via `yfinance` (15-min delayed)."
    )

    settings = render_sidebar()

    st_autorefresh(interval=settings["refresh_seconds"] * 1000, key="auto_refresh")

    results_df, summary = run_screen(settings["universe"], settings["thresholds"])
    render_results(results_df, summary, last_refresh=datetime.now())


if __name__ == "__main__":
    main()
