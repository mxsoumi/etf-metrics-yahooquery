# ETF / Stock Metrics (YahooQuery)

A small CLI tool that pulls market data from Yahoo Finance (via `yahooquery`) and exports an Excel report with:

- Latest price (adj close when available)
- 1Y / 3Y / 5Y growth (%)
- 1Y dividend yield (%)
- 1Y / 3Y total return (%) (growth + dividends)
- Market cap (formatted)

> Note: This project depends on Yahoo Finance data availability. Some tickers may have missing history/dividends.

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

1) Put your tickers in `symbols.txt` (one per line).

2) Run:

```bash
python etf_metrics_yq.py --symbols symbols.txt --out etf_metrics.xlsx
```

## Output notes

- If the symbol has less than ~1 year of trading history, **1Y Growth (%)** is computed from the earliest available price and marked with a `*`.
- 3Y and 5Y metrics are left blank when insufficient history exists.

## Example tickers

See `symbols.txt` for a starter list.
