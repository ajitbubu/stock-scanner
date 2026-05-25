"""Screening/indicator layer: RSI, volume ratio, filters, composite score.

Pure computation — no I/O, no Streamlit. Operates on pandas DataFrames so
each function is unit-testable in isolation.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from constants import (
    DEFAULT_PE_MAX,
    DEFAULT_RSI_MIN,
    DEFAULT_RSI_PERIOD,
    DEFAULT_VOLUME_LOOKBACK,
    DEFAULT_VOLUME_RATIO_MIN,
)


@dataclass(frozen=True)
class Thresholds:
    pe_max: float = DEFAULT_PE_MAX
    volume_ratio_min: float = DEFAULT_VOLUME_RATIO_MIN
    rsi_min: float = DEFAULT_RSI_MIN
    rsi_period: int = DEFAULT_RSI_PERIOD
    volume_lookback: int = DEFAULT_VOLUME_LOOKBACK


def calculate_rsi(close: pd.Series, period: int = DEFAULT_RSI_PERIOD) -> float:
    """Wilder's RSI on the most recent bar. Returns NaN if insufficient data."""
    if len(close) < period + 1:
        return float("nan")

    delta = close.diff().dropna()
    gains = delta.where(delta > 0, 0.0)
    losses = (-delta).where(delta < 0, 0.0)

    avg_gain = gains.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()

    last_gain = avg_gain.iloc[-1]
    last_loss = avg_loss.iloc[-1]

    if last_loss == 0:
        return 100.0 if last_gain > 0 else 50.0

    rs = last_gain / last_loss
    rsi = 100 - (100 / (1 + rs))
    return float(rsi)


def calculate_volume_ratio(volume: pd.Series, lookback: int = DEFAULT_VOLUME_LOOKBACK) -> float:
    """Latest volume divided by the SMA of the prior `lookback` bars.

    Uses bars [-lookback-1 : -1] for the average so today is compared to
    history, not included in its own average. Returns NaN on insufficient data.
    """
    if len(volume) < lookback + 1:
        return float("nan")

    latest = volume.iloc[-1]
    avg = volume.iloc[-lookback - 1 : -1].mean()
    if avg == 0 or math.isnan(avg):
        return float("nan")
    return float(latest / avg)


def _per_ticker_metrics(price_data: pd.DataFrame, thresholds: Thresholds) -> pd.DataFrame:
    """Compute RSI and volume ratio per ticker from long-form OHLCV data."""
    if price_data.empty:
        return pd.DataFrame(columns=["ticker", "rsi", "volume_ratio"])

    rows: list[dict] = []
    for ticker, group in price_data.groupby("ticker"):
        group = group.sort_values("Date")
        rsi = calculate_rsi(group["Close"], thresholds.rsi_period)
        vol_ratio = calculate_volume_ratio(group["Volume"], thresholds.volume_lookback)
        rows.append({"ticker": ticker, "rsi": rsi, "volume_ratio": vol_ratio})
    return pd.DataFrame(rows)


def screen_universe(
    price_data: pd.DataFrame,
    fundamentals: list[dict],
    thresholds: Thresholds,
) -> pd.DataFrame:
    """Apply the three filters; return rows that pass all of them.

    Returns columns: ticker, name, price, pe, volume_ratio, rsi
    Filters out NaN metrics (insufficient history).
    """
    fundamentals_df = pd.DataFrame(fundamentals)
    if fundamentals_df.empty:
        return pd.DataFrame(columns=["ticker", "name", "price", "pe", "volume_ratio", "rsi"])

    metrics_df = _per_ticker_metrics(price_data, thresholds)
    merged = fundamentals_df.merge(metrics_df, on="ticker", how="inner")

    merged = merged.dropna(subset=["pe", "rsi", "volume_ratio", "price"])

    mask = (
        (merged["pe"] < thresholds.pe_max)
        & (merged["volume_ratio"] > thresholds.volume_ratio_min)
        & (merged["rsi"] > thresholds.rsi_min)
    )
    return merged.loc[mask, ["ticker", "name", "price", "pe", "volume_ratio", "rsi"]].reset_index(
        drop=True
    )


def _zscore(series: pd.Series) -> pd.Series:
    """Standard z-score. If std=0 (or only one row), returns zeros."""
    std = series.std(ddof=0)
    if std == 0 or math.isnan(std):
        return pd.Series([0.0] * len(series), index=series.index)
    return (series - series.mean()) / std


def compute_composite_score(df: pd.DataFrame) -> pd.DataFrame:
    """Add a `score` column = mean of z-scores across the three signals.

    Each signal is oriented so higher = better:
      - P/E:    use (pe_max_proxy - pe), via inversion -> -pe is sufficient
      - Volume: volume_ratio (higher = stronger spike)
      - RSI:    rsi (higher within passing universe = stronger momentum)

    Z-scores are computed against the *passing* universe — survivors are
    ranked relative to each other.
    """
    if df.empty:
        out = df.copy()
        out["score"] = []
        return out

    out = df.copy()
    z_pe = _zscore(-out["pe"])        # lower P/E -> higher z
    z_vol = _zscore(out["volume_ratio"])
    z_rsi = _zscore(out["rsi"])
    out["score"] = (z_pe + z_vol + z_rsi) / 3.0
    return out.sort_values("score", ascending=False).reset_index(drop=True)
