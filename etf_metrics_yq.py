# etf_metrics_yq.py
import argparse
import math
from datetime import timedelta
import pandas as pd
from yahooquery import Ticker

TRADING_DAYS_1Y = 252
TRADING_DAYS_3Y = 756
TRADING_DAYS_5Y = 1260

def load_symbols(path):
    with open(path, "r", encoding="utf-8") as f:
        syms = [ln.strip() for ln in f if ln.strip()]
    # dedupe, preserve order
    seen, out = set(), []
    for s in syms:
        if s not in seen:
            seen.add(s); out.append(s)
    return out

def pct_change(a, b):
    if a is None or b is None or a == 0 or any(map(lambda x: (isinstance(x, float) and math.isnan(x)), [a,b])):
        return None
    return (b - a) / a * 100.0

def nearest_index(df, target_date):
    # df must be sorted ascending by 'date'
    # returns index of the first date >= target_date; if none, last available
    i = df["date"].searchsorted(target_date, side="left")
    i = int(i)
    if i >= len(df):
        i = len(df) - 1
    return i

def compute_metrics_for_symbol(hist_df, div_df):
    """
    hist_df: DataFrame with columns ['date','adjclose','close'] sorted ascending
    div_df: DataFrame with columns ['date','dividends'] (may be empty)
    """
    if hist_df is None or hist_df.empty:
        return None

    hist_df = hist_df.sort_values("date").reset_index(drop=True)
    end_idx = len(hist_df) - 1
    end_date = hist_df.loc[end_idx, "date"]
    last_adj = hist_df.loc[end_idx, "adjclose"] if "adjclose" in hist_df else hist_df.loc[end_idx, "close"]

    # Helper to get start price by trading-day offset (fallback to first row if insufficient history)
    def start_price_by_days(days):
        if len(hist_df) > days:
            start_price = hist_df.loc[end_idx - days, "adjclose"] if "adjclose" in hist_df else hist_df.loc[end_idx - days, "close"]
            star = ""
        else:
            start_price = hist_df.loc[0, "adjclose"] if "adjclose" in hist_df else hist_df.loc[0, "close"]
            star = "*"  # not enough history, used earliest
        return start_price, star

    # 1Y, 3Y, 5Y growth
    start_1y, star_1y = start_price_by_days(TRADING_DAYS_1Y)
    growth_1y = pct_change(start_1y, last_adj)

    if len(hist_df) > TRADING_DAYS_3Y:
        start_3y = hist_df.loc[end_idx - TRADING_DAYS_3Y, "adjclose"] if "adjclose" in hist_df else hist_df.loc[end_idx - TRADING_DAYS_3Y, "close"]
        growth_3y = pct_change(start_3y, last_adj)
    else:
        start_3y = None
        growth_3y = None

    if len(hist_df) > TRADING_DAYS_5Y:
        start_5y = hist_df.loc[end_idx - TRADING_DAYS_5Y, "adjclose"] if "adjclose" in hist_df else hist_df.loc[end_idx - TRADING_DAYS_5Y, "close"]
        growth_5y = pct_change(start_5y, last_adj)
    else:
        growth_5y = None

    # Dividends last 1Y and 3Y
    if div_df is None or div_df.empty:
        div_1y = 0.0
        div_3y = 0.0
    else:
        div_df = div_df.sort_values("date")
        cutoff_1y = end_date - pd.DateOffset(years=1)
        cutoff_3y = end_date - pd.DateOffset(years=3)
        div_1y = float(div_df.loc[div_df["date"] >= cutoff_1y, "dividends"].sum()) if "dividends" in div_df else 0.0
        div_3y = float(div_df.loc[div_df["date"] >= cutoff_3y, "dividends"].sum()) if "dividends" in div_df else 0.0

    # Yields & total returns
    dividend_yield_1y = (div_1y / start_1y * 100.0) if (start_1y and start_1y != 0) else None
    total_return_1y = (growth_1y + dividend_yield_1y) if (growth_1y is not None and dividend_yield_1y is not None) else None

    if growth_3y is not None and start_3y and start_3y != 0:
        total_return_3y = growth_3y + (div_3y / start_3y * 100.0)
    else:
        total_return_3y = None

    return {
        "Latest Price": last_adj,
        "1Y Growth (%)": (None if growth_1y is None else round(growth_1y, 2)),
        "1Y Growth Flag": star_1y,  # "*" if not enough true 1Y data
        "3Y Growth (%)": (None if growth_3y is None else round(growth_3y, 2)),
        "5Y Growth (%)": (None if growth_5y is None else round(growth_5y, 2)),
        "1Y Dividend Yield (%)": (None if dividend_yield_1y is None else round(dividend_yield_1y, 2)),
        "1Y Total Return (%)": (None if total_return_1y is None else round(total_return_1y, 2)),
        "3Y Total Return (%)": (None if total_return_3y is None else round(total_return_3y, 2)),
    }

def main(symbols_path, out_path):
    symbols = load_symbols(symbols_path)
    if not symbols:
        raise SystemExit("No symbols found in file.")

    # Single batched client with retries/backoff handled internally
    # Note: yahooquery batches requests to reduce rate-limit issues.
    t = Ticker(
        symbols,
        asynchronous=True,
        backoff_factor=1.5,
        formatted=False,
        retry=6,              # keeps compatibility with some versions
        timeout=30
    )

    # History for all symbols at once (5y)
    history = t.history(period="5y")  # DataFrame with MultiIndex (symbol, date) or columns including 'symbol'
    if isinstance(history.index, pd.MultiIndex):
        history = history.reset_index()  # columns: symbol, date, ...
    # Keep only needed columns
    cols_present = [c for c in ["symbol", "date", "adjclose", "close"] if c in history.columns]
    history = history[cols_present].copy()
    history["date"] = pd.to_datetime(history["date"])

    # Dividends for all symbols (may be empty for some ETFs)
    dividends = t.dividends
    if dividends is None or (isinstance(dividends, pd.DataFrame) and dividends.empty):
        dividends = pd.DataFrame(columns=["symbol", "date", "dividends"])
    else:
        if isinstance(dividends.index, pd.MultiIndex) or "symbol" not in dividends.columns:
            dividends = dividends.reset_index()
        if "date" in dividends.columns:
            dividends["date"] = pd.to_datetime(dividends["date"])
        else:
            dividends["date"] = pd.to_datetime(dividends.get("timestamp"))

    # Fundamentals
    price_df = t.price
    if isinstance(price_df.index, pd.MultiIndex) or "symbol" not in price_df.columns:
        price_df = price_df.reset_index()
    summary_df = t.summary_detail
    if isinstance(summary_df.index, pd.MultiIndex) or "symbol" not in summary_df.columns:
        summary_df = summary_df.reset_index()

    # Build rows
    rows = []
    for sym in symbols:
        sym_hist = history.loc[history["symbol"] == sym]
        sym_div = dividends.loc[dividends["symbol"] == sym] if isinstance(dividends, pd.DataFrame) else pd.DataFrame()
        metrics = compute_metrics_for_symbol(sym_hist, sym_div)
        if metrics is None:
            continue

        # Name & market cap
        sym_price_row = price_df.loc[price_df["symbol"] == sym].head(1)
        sym_name = None
        if not sym_price_row.empty:
            sym_name = sym_price_row.iloc[0].get("longName") or sym_price_row.iloc[0].get("shortName")

        sym_sum_row = summary_df.loc[summary_df["symbol"] == sym].head(1)
        mcap = sym_sum_row.iloc[0].get("marketCap") if not sym_sum_row.empty else None

        rows.append({
            "Symbol": sym,
            "Name": sym_name or "N/A",
            "Latest Price": (None if metrics["Latest Price"] is None else round(float(metrics["Latest Price"]), 2)),
            "Market Cap": mcap,
            "1Y Growth (%)": ("" if metrics["1Y Growth (%)"] is None else f'{metrics["1Y Growth (%)"]}{metrics["1Y Growth Flag"]}'),
            "3Y Growth (%)": ("" if metrics["3Y Growth (%)"] is None else metrics["3Y Growth (%)"]),
            "5Y Growth (%)": ("" if metrics["5Y Growth (%)"] is None else metrics["5Y Growth (%)"]),
            "1Y Dividend Yield (%)": ("" if metrics["1Y Dividend Yield (%)"] is None else metrics["1Y Dividend Yield (%)"]),
            "1Y Total Return (%)": ("" if metrics["1Y Total Return (%)"] is None else metrics["1Y Total Return (%)"]),
            "3Y Total Return (%)": ("" if metrics["3Y Total Return (%)"] is None else metrics["3Y Total Return (%)"]),
        })

    df = pd.DataFrame(rows)

    # Pretty market cap
    def fmt_mcap(x):
        try:
            x = float(x)
        except Exception:
            return ""
        for unit in ["", "K", "M", "B", "T"]:
            if abs(x) < 1000.0:
                return f"${x:,.0f}{unit}"
            x /= 1000.0
        return f"${x:,.0f}P"

    if "Market Cap" in df.columns:
        df["Market Cap"] = df["Market Cap"].apply(fmt_mcap)

    # Save to Excel
    df.to_excel(out_path, index=False)
    print(f"Saved: {out_path}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Batch ETF/stock metrics using yahooquery (rate-limit friendly).")
    ap.add_argument("--symbols", required=True, help="Path to a text file with one symbol per line (e.g., XGD.TO)")
    ap.add_argument("--out", default="etf_metrics.xlsx", help="Output Excel file (default: etf_metrics.xlsx)")
    args = ap.parse_args()
    main(args.symbols, args.out)
