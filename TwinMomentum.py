"""
twin_momentum.py
────────────────────────────────────────────────────────────────────────────
Twin Momentum Screener — based on Dashan Huang (2019)
"Twin Momentum: Fundamental Trends Matter"

Strategy in three steps:
  1. Rank universe by 12-1 price momentum  →  PR_price
  2. Rank universe by average trend across 7 fundamental factors  →  PR_fundamental
  3. Keep only PR_price ≥ 80th pct, sort by PR_price + PR_fundamental, take top-N

Data source: yfinance (free, no API key needed)
Swap DataFetcher for a paid provider (Polygon, Tiingo, SimFin) for production use.

Requirements:
    pip install yfinance pandas numpy
"""

import sys
import time
import warnings
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")


# ─────────────────────────────────────────────────────────────────────────────
#  Constants
# ─────────────────────────────────────────────────────────────────────────────

TRADING_DAYS_YEAR   = 252   # approx trading days in a year
TRADING_DAYS_MONTH  = 21    # approx trading days in a month
MIN_PRICE_HISTORY   = 200   # tickers with fewer rows are dropped
PRICE_PCT_CUTOFF    = 80.0  # top-20% price momentum threshold


# ─────────────────────────────────────────────────────────────────────────────
#  Layer 1 — Data Ingestion
# ─────────────────────────────────────────────────────────────────────────────

class DataFetcher:
    """
    Pulls adjusted daily closing prices and quarterly financial statements
    from yfinance.

    To swap in a different data provider, subclass DataFetcher and override
    fetch_price_history() and fetch_fundamentals().
    """

    # yfinance sometimes uses different row labels depending on the ticker.
    # We try each alias in order and take the first match.
    INCOME_ALIASES: Dict[str, List[str]] = {
        "net_income":    ["Net Income", "Net Income Common Stockholders"],
        "gross_profit":  ["Gross Profit"],
        "op_income":     ["Operating Income", "EBIT", "Normalized EBITDA"],
        "shares":        ["Diluted Average Shares", "Ordinary Shares Number",
                         "Basic Average Shares"],
        "eps":           ["Diluted EPS", "Basic EPS"],
    }
    BALANCE_ALIASES: Dict[str, List[str]] = {
        "total_assets":  ["Total Assets"],
        "total_equity":  ["Stockholders Equity", "Common Stock Equity",
                         "Total Equity Gross Minority Interest"],
    }
    CASHFLOW_ALIASES: Dict[str, List[str]] = {
        "cfo":           ["Operating Cash Flow",
                         "Cash Flow From Continuing Operating Activities"],
        "dividends":     ["Cash Dividends Paid", "Common Stock Dividend Paid",
                         "Payment Of Dividends"],
        "buybacks":      ["Repurchase Of Capital Stock", "Common Stock Repurchased",
                         "Purchase Of Business"],
        "issuances":     ["Issuance Of Capital Stock", "Common Stock Issuance",
                         "Proceeds From Issuance Of Common Stock"],
    }

    def __init__(self, tickers: List[str]) -> None:
        self.tickers = [t.upper().strip() for t in tickers]

    # ------------------------------------------------------------------

    def fetch_price_history(self, months: int = 14) -> pd.DataFrame:
        """
        Download adjusted close prices for all tickers.

        Returns
        -------
        pd.DataFrame  — shape (trading_days, tickers), NaN-dropped columns
        """
        import datetime
        end   = datetime.datetime.today()
        start = end - datetime.timedelta(days=int(months * 30.5))

        print(f"[DataFetcher] Downloading prices for {len(self.tickers)} tickers …")
        raw = yf.download(
            self.tickers,
            start=start,
            end=end,
            auto_adjust=True,
            progress=False,
        )

        # yfinance returns MultiIndex columns when >1 ticker
        if isinstance(raw.columns, pd.MultiIndex):
            prices = raw["Close"]
        else:
            prices = raw[["Close"]].rename(columns={"Close": self.tickers[0]})

        before = prices.shape[1]
        prices = prices.dropna(axis=1, thresh=MIN_PRICE_HISTORY)
        after  = prices.shape[1]

        if before != after:
            dropped = before - after
            print(f"[DataFetcher] Dropped {dropped} tickers with < {MIN_PRICE_HISTORY} observations.")

        print(f"[DataFetcher] Price matrix: {prices.shape[0]} days × {after} tickers.")
        return prices

    # ------------------------------------------------------------------

    def fetch_fundamentals(self, ticker: str) -> Optional[Dict[str, pd.DataFrame]]:
        """
        Fetch quarterly income statement, balance sheet, and cash-flow
        statement for a single ticker.

        Returns None if data is missing or insufficient (< 5 quarters needed
        for a valid YoY trend calculation).
        """
        try:
            obj = yf.Ticker(ticker)
            inc = obj.quarterly_income_stmt
            bal = obj.quarterly_balance_sheet
            cf  = obj.quarterly_cashflow

            if any(df is None or df.shape[1] < 5 for df in (inc, bal, cf)):
                return None

            return {"income": inc, "balance": bal, "cashflow": cf}
        except Exception:
            return None

    # ------------------------------------------------------------------

    @staticmethod
    def get_row(df: pd.DataFrame, aliases: List[str]) -> Optional[pd.Series]:
        """Return the first matching row from df given a list of label aliases."""
        for alias in aliases:
            if alias in df.index:
                return df.loc[alias]
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  Layer 2 — Price Momentum
# ─────────────────────────────────────────────────────────────────────────────

class PriceMomentumCalculator:
    """
    12-1 intermediate-term momentum (Jegadeesh & Titman, Huang 2019).

        R_mom  = Price_{t-21} / Price_{t-252} – 1

    The most recent month (last 21 days) is skipped to avoid short-term
    reversal contamination.

    Produces PR_price: cross-sectional percentile rank [0, 100].
    """

    def __init__(self, prices: pd.DataFrame) -> None:
        if len(prices) < TRADING_DAYS_YEAR + 10:
            raise ValueError(
                f"Need at least {TRADING_DAYS_YEAR + 10} trading days; "
                f"got {len(prices)}."
            )
        self.prices = prices

    def compute(self) -> pd.Series:
        p = self.prices

        # t-21  → most recent price after skipping noise month
        # t-252 → 12-month anchor
        price_skip    = p.iloc[-TRADING_DAYS_MONTH]
        price_1y_ago  = p.iloc[-TRADING_DAYS_YEAR]

        r_mom = (price_skip / price_1y_ago) - 1.0
        r_mom = r_mom.dropna()

        pr_price       = r_mom.rank(pct=True) * 100.0
        pr_price.name  = "PR_price"
        return pr_price


# ─────────────────────────────────────────────────────────────────────────────
#  Layer 3 — Fundamental Momentum
# ─────────────────────────────────────────────────────────────────────────────

class FundamentalMomentumCalculator:
    """
    Computes a cross-sectionally ranked fundamental trend score.

    The 7 factors (Huang 2019):
        1. EPS             — Diluted Earnings Per Share
        2. ROE             — Net Income / Total Equity
        3. ROA             — Net Income / Total Assets
        4. AOP/Equity      — (Operating Income – Accruals) / Book Equity
        5. COP/Assets      — Operating Cash Flow / Total Assets
        6. GP/Assets       — Gross Profit / Total Assets
        7. Net Payout Ratio — (Dividends + Buybacks – Issuances) / Net Income

    Trend definition:  Δ = Q_t  –  Q_{t-4}  (year-over-year quarterly change)

    Final output: PR_fundamental — cross-sectional percentile rank [0, 100]
    """

    def __init__(
        self,
        fundamentals: Dict[str, Dict[str, pd.DataFrame]],
        fetcher_cls: DataFetcher = None,
    ) -> None:
        self.fundamentals = fundamentals
        # Re-use alias maps from DataFetcher
        self._inc = DataFetcher.INCOME_ALIASES
        self._bal = DataFetcher.BALANCE_ALIASES
        self._cf  = DataFetcher.CASHFLOW_ALIASES
        self._get = DataFetcher.get_row

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _yoy(series: Optional[pd.Series]) -> Optional[float]:
        """Year-over-year quarterly trend: Q_t – Q_{t-4}."""
        if series is None or len(series) < 5:
            return None
        vals = series.values
        q_t, q_t4 = vals[0], vals[4]       # newest first (yfinance convention)
        if pd.isna(q_t) or pd.isna(q_t4):
            return None
        return float(q_t - q_t4)

    def _ratio_yoy(
        self,
        num: Optional[pd.Series],
        denom: Optional[pd.Series],
    ) -> Optional[float]:
        """Compute ratio series, then its YoY trend."""
        if num is None or denom is None:
            return None
        ratio = num / denom.replace(0.0, np.nan)
        return self._yoy(ratio)

    # ------------------------------------------------------------------
    # Per-ticker factor extraction
    # ------------------------------------------------------------------

    def _extract(self, ticker: str, data: Dict[str, pd.DataFrame]) -> Optional[Dict[str, float]]:
        inc, bal, cf = data["income"], data["balance"], data["cashflow"]
        G = self._get

        # ── Raw series pulls ────────────────────────────────────────
        net_income   = G(inc, self._inc["net_income"])
        gross_profit = G(inc, self._inc["gross_profit"])
        op_income    = G(inc, self._inc["op_income"])
        shares       = G(inc, self._inc["shares"])
        eps_raw      = G(inc, self._inc["eps"])

        total_assets = G(bal, self._bal["total_assets"])
        total_equity = G(bal, self._bal["total_equity"])

        cfo          = G(cf, self._cf["cfo"])
        dividends    = G(cf, self._cf["dividends"])
        buybacks     = G(cf, self._cf["buybacks"])
        issuances    = G(cf, self._cf["issuances"])

        # Net income, assets, and equity are the hard requirements
        if net_income is None or total_assets is None or total_equity is None:
            return None

        # ── Factor 1: EPS ───────────────────────────────────────────
        if shares is not None and (shares.replace(0, np.nan).dropna() > 0).any():
            f1 = self._yoy(net_income / shares.replace(0, np.nan))
        elif eps_raw is not None:
            f1 = self._yoy(eps_raw)
        else:
            f1 = None

        # ── Factor 2: ROE ───────────────────────────────────────────
        f2 = self._ratio_yoy(net_income, total_equity)

        # ── Factor 3: ROA ───────────────────────────────────────────
        f3 = self._ratio_yoy(net_income, total_assets)

        # ── Factor 4: Accrual Operating Profitability / Equity ──────
        # Accruals (cash-flow method) = Net Income – CFO
        if cfo is not None and op_income is not None:
            accruals = net_income - cfo
            aop_num  = op_income - accruals          # removes non-cash component
            f4 = self._ratio_yoy(aop_num, total_equity)
        else:
            f4 = None

        # ── Factor 5: Cash Operating Profitability / Assets ─────────
        f5 = self._ratio_yoy(cfo, total_assets) if cfo is not None else None

        # ── Factor 6: Gross Profit / Assets ─────────────────────────
        f6 = self._ratio_yoy(gross_profit, total_assets) if gross_profit is not None else None

        # ── Factor 7: Net Payout Ratio ───────────────────────────────
        # (Dividends + Buybacks – Issuances) / Net Income
        # yfinance reports cash outflows as negative; we use abs() for clarity
        if dividends is not None or buybacks is not None:
            idx = net_income.index
            div = dividends.abs().reindex(idx).fillna(0) if dividends is not None \
                  else pd.Series(0.0, index=idx)
            buy = buybacks.abs().reindex(idx).fillna(0) if buybacks is not None \
                  else pd.Series(0.0, index=idx)
            iss = issuances.abs().reindex(idx).fillna(0) if issuances is not None \
                  else pd.Series(0.0, index=idx)
            payout = div + buy - iss
            f7 = self._ratio_yoy(payout, net_income)
        else:
            f7 = None

        return {
            "EPS":        f1,
            "ROE":        f2,
            "ROA":        f3,
            "AOP_equity": f4,
            "COP_assets": f5,
            "GP_assets":  f6,
            "NPR":        f7,
        }

    # ------------------------------------------------------------------
    # Cross-sectional aggregation
    # ------------------------------------------------------------------

    def compute(self) -> Tuple[pd.Series, pd.DataFrame]:
        """
        Returns
        -------
        pr_fundamental : pd.Series   — cross-sectional percentile rank [0, 100]
        factor_df      : pd.DataFrame — raw YoY factor trends per ticker (for inspection)
        """
        records: Dict[str, Dict[str, Optional[float]]] = {}

        for ticker, data in self.fundamentals.items():
            factors = self._extract(ticker, data)
            if factors is not None:
                records[ticker] = factors

        if not records:
            raise ValueError("No valid fundamental data could be extracted.")

        factor_df = pd.DataFrame(records).T          # (tickers × 7 factors)

        # Per-factor cross-sectional percentile rank (NaN-safe)
        ranked_df = factor_df.rank(pct=True, na_option="keep") * 100.0

        # Average across up to 7 factors; a ticker with only 5 valid factors
        # still gets a score based on those 5
        avg_rank = ranked_df.mean(axis=1, skipna=True)

        # Final universe-wide percentile rank
        pr_fundamental      = avg_rank.rank(pct=True) * 100.0
        pr_fundamental.name = "PR_fundamental"

        return pr_fundamental, factor_df


# ─────────────────────────────────────────────────────────────────────────────
#  Layer 4 — Orchestration
# ─────────────────────────────────────────────────────────────────────────────

class TwinMomentumScreener:
    """
    Full Twin Momentum pipeline.

    Parameters
    ----------
    tickers          : list of ticker symbols
    top_n            : number of stocks in the final long portfolio
    price_cutoff_pct : minimum PR_price to pass the first filter (default 80)
    request_delay    : seconds between individual fundamental fetches (rate-limit buffer)
    """

    def __init__(
        self,
        tickers: List[str],
        top_n: int = 20,
        price_cutoff_pct: float = PRICE_PCT_CUTOFF,
        request_delay: float = 0.35,
    ) -> None:
        self.tickers          = tickers
        self.top_n            = top_n
        self.price_cutoff_pct = price_cutoff_pct
        self.request_delay    = request_delay
        self._fetcher         = DataFetcher(tickers)

    # ------------------------------------------------------------------

    def run(self) -> pd.DataFrame:
        """
        Execute the full screening pipeline.

        Returns
        -------
        pd.DataFrame with columns:
            PR_price, PR_fundamental, Score_twin,
            EPS, ROE, ROA, AOP_equity, COP_assets, GP_assets, NPR
        Indexed by ticker symbol, sorted by Score_twin descending.
        """

        # ── 1. Price data ────────────────────────────────────────────
        prices        = self._fetcher.fetch_price_history(months=14)
        valid_tickers = list(prices.columns)

        # ── 2. Price momentum ────────────────────────────────────────
        pr_price = PriceMomentumCalculator(prices).compute()
        print(f"\n[Screener] Price momentum computed for {len(pr_price)} tickers.")

        # ── 3. Fundamental data ──────────────────────────────────────
        print(f"[Screener] Fetching quarterly fundamentals …")
        fundamentals: Dict[str, Dict] = {}

        for i, ticker in enumerate(valid_tickers):
            sys.stdout.write(f"\r  [{i+1:>3}/{len(valid_tickers)}] {ticker:<8}")
            sys.stdout.flush()
            data = self._fetcher.fetch_fundamentals(ticker)
            if data is not None:
                fundamentals[ticker] = data
            time.sleep(self.request_delay)

        n_fund = len(fundamentals)
        print(f"\n[Screener] Fundamentals retrieved for {n_fund} tickers "
              f"({n_fund/len(valid_tickers)*100:.0f}% coverage).")

        # ── 4. Fundamental momentum ──────────────────────────────────
        pr_fundamental, factor_df = FundamentalMomentumCalculator(fundamentals).compute()
        print(f"[Screener] Fundamental momentum computed for {len(pr_fundamental)} tickers.")

        # ── 5. Merge ─────────────────────────────────────────────────
        scores = pd.DataFrame({
            "PR_price":       pr_price,
            "PR_fundamental": pr_fundamental,
        }).dropna()

        scores["Score_twin"] = scores["PR_price"] + scores["PR_fundamental"]

        # ── 6. Dual sort — filter then rank ──────────────────────────
        # Step A: filter to top-20% price momentum
        filtered = scores[scores["PR_price"] >= self.price_cutoff_pct].copy()
        print(f"[Screener] {len(filtered)} tickers passed PR_price ≥ {self.price_cutoff_pct:.0f} filter.")

        # Step B: rank filtered universe by twin score, keep top-N
        portfolio = (
            filtered
            .sort_values("Score_twin", ascending=False)
            .head(self.top_n)
        )

        # Attach raw factor trends for inspection / further analysis
        portfolio = portfolio.join(factor_df, how="left")

        return portfolio

    # ------------------------------------------------------------------

    @staticmethod
    def summarise(portfolio: pd.DataFrame) -> None:
        """Print a formatted summary table to stdout."""
        sep = "═" * 72
        print(f"\n{sep}")
        print("  TWIN MOMENTUM SCREENER  ·  LONG PORTFOLIO")
        print(sep)
        print(f"  {'#':<4} {'Ticker':<8} {'PR_price':>10} {'PR_fund':>10} {'Score_twin':>12}")
        print("  " + "─" * 68)
        for rank, (ticker, row) in enumerate(portfolio.iterrows(), start=1):
            print(
                f"  {rank:<4} {ticker:<8}"
                f" {row['PR_price']:>10.1f}"
                f" {row['PR_fundamental']:>10.1f}"
                f" {row['Score_twin']:>12.1f}"
            )
        print(sep)
        print(f"\n  Universe filtered → top {len(portfolio)} holdings selected.\n")


import os
import re

def load_tickers_from_file(filepath: str) -> List[str]:
    """
    Reads a text file and extracts ticker symbols. 
    It uses regex to pull out valid ticker formats, meaning the text file 
    can be one-per-line, comma-separated, or even a raw Python list string.
    """
    if not os.path.exists(filepath):
        print(f"[Error] The file '{filepath}' was not found.")
        print("Please create it and add your stock universe.")
        sys.exit(1)
        
    with open(filepath, 'r') as file:
        content = file.read()
        
    # Find all sequences of 1 to 5 uppercase letters (standard stock tickers)
    # This automatically strips out quotes, brackets, spaces, and commas.
    tickers = re.findall(r'\b[A-Z]{1,5}\b', content.upper())
    
    # Remove duplicates while preserving order
    seen = set()
    unique_tickers = [x for x in tickers if not (x in seen or seen.add(x))]
    
    return unique_tickers

if __name__ == "__main__":
    # 1. Define the path to your config file
    UNIVERSE_FILE = "./TwinMomentum/universe.txt"
    
    # 2. Load the tickers
    ticker_universe = load_tickers_from_file(UNIVERSE_FILE)
    
    if not ticker_universe:
        print(f"[Error] No valid tickers found in '{UNIVERSE_FILE}'.")
        sys.exit(1)
        
    print(f"Loaded {len(ticker_universe)} tickers from {UNIVERSE_FILE}")

    # 3. Initialize and run the screener
    screener = TwinMomentumScreener(
        tickers          = ticker_universe,
        top_n            = 20,
        price_cutoff_pct = 80.0,
        request_delay    = 0.35,     # be polite to yfinance rate limits
    )

    portfolio = screener.run()
    TwinMomentumScreener.summarise(portfolio)

    out_path = "twin_momentum_results.csv"
    portfolio.to_csv(out_path)
    print(f"Results written to {out_path}")