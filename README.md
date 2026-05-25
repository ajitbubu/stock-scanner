# Stock Screener

A Streamlit dashboard that screens **NASDAQ-100** or **Dow Jones Industrial Average** constituents for stocks that simultaneously satisfy:

- **P/E ratio < 20** (value)
- **Volume > 2× 20-day average** (unusual activity)
- **RSI > 50** (positive momentum)

Survivors are ranked by a composite z-score across the three signals. Data is fetched from Yahoo Finance via [`yfinance`](https://github.com/ranaroussi/yfinance) (free, no API key, ~15-minute delayed).

## Features

- Toggle between NASDAQ-100 (~100 tickers) and DJIA (30 tickers) in the sidebar
- Configurable thresholds (P/E max, volume ratio min, RSI min)
- Auto-refresh every 15–300 seconds (default: 60s)
- Sortable table — click any column header
- Composite ranking by default (best-of-survivors)
- Tiered caching to avoid yfinance rate limits (constituents 24h, fundamentals 1h, prices 60s)
- Manual "Force refresh" button to clear all caches

## Setup

Requires Python 3.10+.

```bash
cd /Users/ajitsahu/Code-base/Stock-Screener
python -m venv venv
source venv/bin/activate          # macOS / Linux
# .\venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

## Run

```bash
streamlit run app.py
```

The app opens automatically at **`http://localhost:8501`** (Streamlit's default port). Press `Ctrl+C` in the terminal to stop.

To run on a different port:

```bash
streamlit run app.py --server.port 8502
```

## Project structure

```
.
├── app.py                # Streamlit UI (entry point)
├── data_fetch.py         # yfinance wrappers + Wikipedia constituent scraping
├── screener.py           # RSI, volume ratio, filtering, composite score
├── constants.py          # Fallback ticker lists, default thresholds
├── requirements.txt
├── CLAUDE.md             # Architecture/conventions notes for AI agents
└── README.md
```

The data, compute, and UI layers are kept in separate files so the pure logic (`data_fetch.py`, `screener.py`) can be reused outside Streamlit (notebooks, tests, other UIs). See [CLAUDE.md](CLAUDE.md) for details.

## How it works

1. Constituent list is scraped from Wikipedia (NASDAQ-100 or DJIA), with a hardcoded fallback if the scrape fails.
2. OHLCV history is fetched in a single batched `yf.download` call (2 months — enough for 20-day volume avg + 14-day RSI plus buffer).
3. Fundamentals (P/E, company name, current price) are pulled per ticker. Tickers without a positive `trailingPE` are **excluded** from results.
4. RSI (Wilder's, 14-period) and volume ratio (today ÷ 20-day SMA of prior bars) are computed per ticker.
5. The three filters are applied. Survivors get a composite score: mean of z-scores for `−P/E`, `volume_ratio`, and `RSI`, normalized within the passing universe.

## Troubleshooting

- **"No tickers passed all three filters"** — Try relaxing thresholds in the sidebar. In quiet markets, the volume > 2× rule alone can shrink the result set to zero.
- **Slow first load** — The initial fundamentals fetch is per-ticker; expect ~30–60s for NASDAQ-100 on a cold cache. Subsequent refreshes hit the 1-hour fundamentals cache and are near-instant.
- **`yfinance` rate-limiting / empty data** — Yahoo occasionally throttles. Wait a minute, then click **"Force refresh (clear cache)"** in the sidebar. If persistent, try a smaller universe (DJIA).
- **Wikipedia scrape failed** — The app silently falls back to a hardcoded ticker list (see `constants.py`). The fallback may lag actual index rebalances by weeks; periodically refresh the lists if accuracy matters.

## Limitations

- Data is **delayed ~15 minutes** during US market hours.
- `yfinance` is an unofficial API and can break without notice.
- The composite score is **relative to the passing universe**, not absolute — a high score means "best of today's survivors."
