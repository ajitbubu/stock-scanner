# Stock Screener — Agent Notes

## Purpose
A Streamlit dashboard that filters NASDAQ-100 or Dow Jones constituents by three signals — P/E < 20, volume > 2× 20-day average, and RSI > 50 — and ranks survivors by a composite z-score. All data comes from `yfinance` (free, no API key, ~15-min delayed).

## Architecture

Three layers, strict one-way dependency: `app.py` → `screener.py` → `data_fetch.py` → `constants.py`.

| File | Role | Streamlit-aware? |
|---|---|---|
| `constants.py` | Fallback ticker lists, default thresholds, URLs | No |
| `data_fetch.py` | yfinance wrappers, Wikipedia constituent scraping | No |
| `screener.py` | RSI / volume-ratio computation, filtering, composite score | No |
| `app.py` | UI, caching decorators, auto-refresh, entry point | Yes |

**Why this split:** `data_fetch.py` and `screener.py` are pure (no I/O side effects beyond network in fetch, no Streamlit imports). They can be imported into a notebook, tested with pytest, or reused in another UI. `@st.cache_data` lives in `app.py` only, wrapping the pure functions.

## Conventions

- **No Streamlit imports in `data_fetch.py` or `screener.py`.** This is load-bearing — adding `import streamlit` there breaks testability.
- **Pure functions take DataFrames in, return DataFrames out.** No global state in the data/compute layers.
- **Tickers are uppercase strings.** `BRK.B`-style symbols from Wikipedia are converted to `BRK-B` for yfinance compatibility in `_scrape_tickers`.
- **NaN means "insufficient data"**, not "ticker failed." Drop NaN rows after merging metrics; don't substitute zeros.

## Adding a new screening criterion

1. Add a threshold constant to `constants.py` (e.g., `DEFAULT_MARKET_CAP_MIN`).
2. Add it to the `Thresholds` dataclass in `screener.py`.
3. Compute the metric in `_per_ticker_metrics` (price-based) or extend `fetch_fundamentals` (info-based).
4. Add the filter clause in `screen_universe`.
5. Add it to `compute_composite_score` if it should affect ranking.
6. Add a sidebar slider in `app.py:render_sidebar`.

## Caching policy (in `app.py`)

| Wrapper | TTL | Why |
|---|---|---|
| `cached_constituents` | 24h | Index membership changes quarterly at most |
| `cached_prices` | 60s | Aligns with the auto-refresh default |
| `cached_fundamentals` | 1h | P/E moves with EPS revisions; hourly is plenty |

Use `tuple(tickers)` as the cache key — lists aren't hashable for `@st.cache_data`.

## Known limitations

- `yfinance` is an **unofficial** Yahoo Finance API. It can break without notice and is occasionally rate-limited.
- Quote data is **delayed ~15 minutes** during US market hours.
- Constituent lists scraped from Wikipedia can **lag actual index rebalances** by days/weeks. Fallback lists in `constants.py` may also be stale — refresh occasionally.
- `trailingPE` from yfinance can be missing for ADRs, recent IPOs, and stocks with negative earnings. Per spec, these are **excluded entirely** rather than displayed as N/A.
- The composite score is normalized **within the passing universe** — a high score means "best of the survivors," not "absolute attractiveness."

## Run

```bash
streamlit run app.py
```

Opens at `http://localhost:8501`.

## Test ideas (not implemented yet)

- `screener.calculate_rsi` against known sequences (e.g., monotonically increasing → ~100, flat → ~50).
- `screener.calculate_volume_ratio` with synthetic volume series.
- `screener.screen_universe` with hand-crafted fundamentals + prices to verify filter logic.
- Mock `yf.download` and `yf.Ticker` in `data_fetch` tests.
