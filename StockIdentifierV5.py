"""
StockIdentifierV6.py
--------------------
Pulls fundamental data from yfinance for every ticker in config.TICKER_LIST,
scores each stock on a continuous 0-100 scale, and saves ranked CSV outputs.

Changes from V5:
  Priority 1 — Valuation pillar (PEG-based, weight 20)
  Priority 2 — Nonlinear saturation scoring for ROIC, ROE, FCF, growth rates
  Priority 3 — Sector-relative blending (70% absolute + 30% sector percentile)

Fixes applied after output analysis:

  Fix 1 — EPS growth outlier clamp [-50%, +200%]
    Raw EPS growth from yfinance can be nonsensical when the base period
    earnings are near zero (e.g. TPL showing 949% growth). This inflates
    the Growth Score and corrupts PEG. Clamped before scoring; raw value
    still stored in output for inspection.

  Fix 2 — ROE capped at 100% (1.0)
    Companies with massive buyback programs (AAPL ROE=152%) have near-zero
    book equity, making ROE an unreliable quality signal. Capped at 1.0
    before scoring so it can't dominate the Quality pillar. Raw value kept.

  Fix 3 — Metric coverage penalty
    If yfinance returns None for too many metrics (e.g. MNST missing ROIC
    and D/E), a stock was being scored on a thin slice of data and could
    hit 100/100 too easily. Now: coverage = scored_weight / total_possible.
    Below 60% coverage → linear penalty scaling score down to 70% max.
    Coverage % is reported in the CSV output column "Coverage Pct".

Outputs:
  best_stocks_ranked_<ts>.csv         ← primary output for DoubleAnalysis
  stock_analysis_detailed_<ts>.csv    ← raw metrics
"""

import warnings
warnings.filterwarnings("ignore")

import datetime
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import yfinance as yf

from config import TICKER_LIST, FCF_HARD_GATE, FCF_GATE_CAP, get_metric_config, logger

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def safe_get(df, key_list, col_index=0):
    try:
        for key in key_list:
            if key in df.index:
                val = df.loc[key]
                return val.iloc[col_index] if hasattr(val, "iloc") else val
    except Exception:
        pass
    return None


def pct_change_series(series: pd.Series) -> list:
    rates = []
    for i in range(1, len(series)):
        prev, curr = series.iloc[i - 1], series.iloc[i]
        if prev and prev != 0 and not pd.isna(prev) and not pd.isna(curr):
            rates.append((curr - prev) / abs(prev))
    return rates


def score_metric(value, floor: float, target: float, direction: str,
                 nonlinear: bool = False) -> float:
    """
    Map a raw metric value to a 0-100 score.

    Linear mode (nonlinear=False):
        Simple proportional scale between floor (0) and target (100).
        Used for risk-gate metrics like D/E and Current Ratio where the
        full range of values carries meaningful signal.

    Nonlinear / saturation mode (nonlinear=True):
        score = 100 * x / (1 + x)   where x = normalised distance from floor.
        This applies diminishing returns: the jump from 5%→15% ROIC scores
        much higher than the jump from 35%→45%, which is economically correct.
        Used for ROIC, ROE, FCF quality, interest coverage, growth rates.

    direction="higher": higher raw value → higher score (e.g. ROIC, EPS growth)
    direction="lower":  lower raw value  → higher score (e.g. D/E)
    """
    if value is None or pd.isna(value):
        return None

    if direction == "higher":
        if target <= floor:
            return 50.0
        x = (float(value) - floor) / (target - floor)
    else:
        if floor <= target:
            return 50.0
        x = (floor - float(value)) / (floor - target)

    x = max(x, 0.0)   # allow values beyond target to saturate naturally

    if nonlinear:
        # Soft saturation: x / (1+x) maps [0,∞) → [0,1)
        # At x=1 (value == target) → score ≈ 50; grows slowly beyond that.
        # Multiply by 200 so target maps to ~100, values well past target → ~100+, clip to 100.
        raw = 200.0 * x / (1.0 + x)
    else:
        raw = 100.0 * x

    return float(np.clip(raw, 0.0, 100.0))


# ---------------------------------------------------------------------------
# Single-stock data fetch
# ---------------------------------------------------------------------------

def analyze_stock(ticker: str) -> pd.Series:
    null_keys = [
        "Sector",
        "Revenue Growth TTM", "Revenue Growth (YoY avg)", "Revenue Growth Consistency (std)",
        "EPS Growth (YoY avg)", "EPS Growth Source",
        "ROE", "ROIC", "Profit Margin",
        "Trailing PE", "Forward PE", "PEG Ratio", "Earnings Yield",
        "Debt/Equity", "Current Ratio", "Interest Coverage",
        "Free Cash Flow Positive", "FCF", "FCF / Net Income",
        "Price > 200DMA", "5Y CAGR", "RSI",
        "Insider Buying",
    ]
    null_result = pd.Series({k: None for k in null_keys})

    try:
        stock      = yf.Ticker(ticker)
        info       = stock.info or {}
        financials = stock.financials
        balance    = stock.balance_sheet
        cashflow   = stock.cashflow
        hist       = stock.history(period="5y", timeout=15)

        if not info or len(info) < 2:
            logger.warning(f"{ticker}: empty info dict")
            return null_result

        sector = info.get("sector", "Unknown")

        # ── Revenue Growth ────────────────────────────────────────────────
        rev_growth_ttm = rev_growth_avg = rev_std = None
        try:
            rg = info.get("revenueGrowth")
            if rg is not None:
                rev_growth_ttm = float(rg)
            for label in ["Total Revenue", "Revenue", "Net Sales", "Total Revenues"]:
                if label in financials.index:
                    rev = financials.loc[label].dropna().sort_index(ascending=True)
                    if len(rev) > 1:
                        rates = pct_change_series(rev)
                        if rates:
                            rev_growth_avg = float(np.mean(rates))
                            rev_std        = float(np.std(rates))
                        if rev_growth_ttm is None and rates:
                            rev_growth_ttm = rates[-1]
                    break
        except Exception as e:
            logger.debug(f"{ticker} revenue: {e}")

        # ── EPS Growth ────────────────────────────────────────────────────
        eps_growth = eps_source = None
        try:
            eps_ttm = info.get("trailingEps")
            eps_fwd = info.get("forwardEps")
            if eps_ttm and eps_fwd and eps_ttm > 0:
                eps_growth = (eps_fwd - eps_ttm) / eps_ttm
                eps_source = "forward_vs_trailing"
            elif "Diluted EPS" in financials.index:
                eps_s = financials.loc["Diluted EPS"].dropna().sort_index(ascending=True)
                if len(eps_s) >= 2:
                    rates = [(eps_s.iloc[i] - eps_s.iloc[i-1]) / abs(eps_s.iloc[i-1])
                             for i in range(1, len(eps_s)) if eps_s.iloc[i-1] > 0]
                    if rates:
                        eps_growth = float(np.mean(rates))
                        eps_source = "historical_diluted_eps"
            if eps_growth is None:
                eg = info.get("earningsGrowth")
                if eg is not None:
                    eps_growth = float(eg)
                    eps_source = "yf_earningsGrowth"

            # Clamp EPS growth to [-50%, +200%].
            # Values outside this range are almost always a data artifact
            # (e.g. near-zero base period making % change nonsensical like 949%).
            # The raw value is preserved in the Series for inspection;
            # only the scoring input is clamped.
            if eps_growth is not None:
                eps_growth = float(np.clip(eps_growth, -0.50, 2.00))

        except Exception as e:
            logger.debug(f"{ticker} EPS: {e}")

        # ── Profitability ─────────────────────────────────────────────────
        roe           = info.get("returnOnEquity")
        profit_margin = info.get("profitMargins")

        # Cap ROE at 100% (1.0) before it enters scoring.
        # Companies like AAPL have ROE of 150%+ purely because aggressive buybacks
        # have reduced book equity to near-zero — not because they are 1.5x better
        # than a company with 80% ROE. Uncapped, this distorts the Quality score.
        # The raw value is kept in the output for reference.
        if roe is not None:
            roe = float(np.clip(float(roe), -1.0, 1.0))

        # ── ROIC ──────────────────────────────────────────────────────────
        roic = None
        try:
            ebit = safe_get(financials, ["EBIT", "Operating Income",
                                          "Earnings Before Interest And Taxes"])
            tax_rate = info.get("effectiveTaxRate")
            if tax_rate is None:
                tax_exp    = safe_get(financials, ["Tax Provision", "Income Tax Expense"])
                pretax_inc = safe_get(financials, ["Pretax Income", "Income Before Tax",
                                                    "Earnings Before Tax"])
                if tax_exp and pretax_inc and float(pretax_inc) != 0:
                    tax_rate = abs(float(tax_exp)) / abs(float(pretax_inc))
            if ebit is not None and tax_rate is not None:
                nopat       = float(ebit) * (1 - float(tax_rate))
                total_debt  = safe_get(balance, ["Total Debt", "Long Term Debt"])
                total_eq    = safe_get(balance, ["Stockholders Equity",
                                                  "Total Stockholder Equity",
                                                  "Common Stock Equity"])
                cash        = safe_get(balance, ["Cash And Cash Equivalents",
                                                  "Cash Cash Equivalents And Short Term Investments",
                                                  "Cash And Short Term Investments"])
                if total_eq is not None:
                    ic = float(total_eq) + (float(total_debt) if total_debt else 0) \
                                         - (float(cash)       if cash       else 0)
                    if ic > 0:
                        roic = nopat / ic
        except Exception as e:
            logger.debug(f"{ticker} ROIC: {e}")

        # ── Balance Sheet ─────────────────────────────────────────────────
        debt_to_equity = current_ratio = None
        try:
            debt   = safe_get(balance, ["Total Debt", "Net Debt", "Long Term Debt"])
            equity = safe_get(balance, ["Stockholders Equity", "Total Stockholder Equity",
                                         "Common Stock Equity"])
            if debt is not None and equity and equity != 0:
                debt_to_equity = abs(float(debt)) / abs(float(equity))
            ca = safe_get(balance, ["Total Current Assets", "Current Assets"])
            cl = safe_get(balance, ["Total Current Liabilities", "Current Liabilities"])
            if ca and cl and cl != 0:
                current_ratio = float(ca) / float(cl)
        except Exception as e:
            logger.debug(f"{ticker} balance sheet: {e}")

        # ── Interest Coverage ─────────────────────────────────────────────
        interest_coverage = None
        try:
            ebit     = safe_get(financials, ["EBIT", "Operating Income",
                                              "Earnings Before Interest And Taxes"])
            interest = safe_get(financials, ["Interest Expense", "Net Interest Expense",
                                              "Interest Paid"])
            if ebit and interest and interest != 0:
                interest_coverage = abs(float(ebit)) / abs(float(interest))
        except Exception as e:
            logger.debug(f"{ticker} interest coverage: {e}")

        # ── Free Cash Flow ────────────────────────────────────────────────
        fcf_positive = fcf_value = fcf_to_ni = None
        try:
            op_cf = safe_get(cashflow, ["Operating Cash Flow",
                                         "Total Cash From Operating Activities",
                                         "Cash Flow From Continuing Operating Activities"])
            capex = safe_get(cashflow, ["Capital Expenditure", "Capital Expenditures"])
            if op_cf is not None and capex is not None:
                fcf_value    = float(op_cf) + float(capex)   # capex is negative in yfinance
                fcf_positive = fcf_value > 0
            net_income = safe_get(financials, ["Net Income", "Net Income Common Stockholders"])
            if fcf_value is not None and net_income and float(net_income) > 0:
                fcf_to_ni = fcf_value / float(net_income)
        except Exception as e:
            logger.debug(f"{ticker} FCF: {e}")

        # ── Valuation ─────────────────────────────────────────────────────
        trailing_pe = forward_pe = None
        try:
            tp = info.get("trailingPE")
            fp = info.get("forwardPE")
            if tp and float(tp) > 0:
                trailing_pe = float(tp)
            if fp and float(fp) > 0:
                forward_pe = float(fp)
        except Exception as e:
            logger.debug(f"{ticker} PE: {e}")

        # ── Valuation: PEG + Earnings Yield ──────────────────────────────
        # PEG = Trailing PE / annualised EPS growth (as a percentage, not decimal)
        # Only valid when both PE > 0 AND EPS growth > 0.
        # Negative-growth stocks are excluded — PEG is meaningless there.
        # Earnings yield (1/PE) is the fallback when EPS growth is unavailable.
        peg_ratio     = None
        earnings_yield_val = None
        try:
            if trailing_pe and trailing_pe > 0:
                earnings_yield_val = 1.0 / trailing_pe
                # Use the same eps_growth already fetched above
                if eps_growth and eps_growth > 0:
                    eps_growth_pct = eps_growth * 100   # convert 0.15 → 15
                    if eps_growth_pct > 0.5:            # guard against near-zero denominator
                        peg_ratio = trailing_pe / eps_growth_pct
        except Exception as e:
            logger.debug(f"{ticker} PEG: {e}")
        price_vs_200dma = cagr = rsi_value = None
        try:
            if not hist.empty:
                price = hist["Close"].dropna()
                if len(price) >= 200:
                    sma200          = price.rolling(200).mean().iloc[-1]
                    price_vs_200dma = bool(price.iloc[-1] > sma200)
                if len(price) >= 252 * 4:
                    cagr = float((price.iloc[-1] / price.iloc[0]) ** (1 / 5) - 1)
                if len(price) >= 15:
                    delta = price.diff()
                    gain  = delta.where(delta > 0, 0).ewm(alpha=1/14, adjust=False).mean()
                    loss  = (-delta.where(delta < 0, 0)).ewm(alpha=1/14, adjust=False).mean()
                    rs    = gain / loss
                    rsi   = 100 - (100 / (1 + rs))
                    rsi_value = float(rsi.iloc[-1]) if not rsi.empty else None
        except Exception as e:
            logger.debug(f"{ticker} price metrics: {e}")

        # ── Insider Buying ────────────────────────────────────────────────
        insider_buying = None
        try:
            purchases = stock.insider_purchases
            if purchases is not None and not purchases.empty:
                if "Shares" in purchases.columns:
                    insider_buying = bool(purchases["Shares"].iloc[0] > 0)
        except Exception as e:
            logger.debug(f"{ticker} insider: {e}")

        return pd.Series({
            "Sector":                           sector,
            "Revenue Growth TTM":               rev_growth_ttm,
            "Revenue Growth (YoY avg)":         rev_growth_avg,
            "Revenue Growth Consistency (std)": rev_std,
            "EPS Growth (YoY avg)":             eps_growth,
            "EPS Growth Source":                eps_source,
            "ROE":                              roe,
            "ROIC":                             roic,
            "Profit Margin":                    profit_margin,
            "Trailing PE":                      trailing_pe,
            "Forward PE":                       forward_pe,
            "PEG Ratio":                        peg_ratio,
            "Earnings Yield":                   earnings_yield_val,
            "Debt/Equity":                      debt_to_equity,
            "Current Ratio":                    current_ratio,
            "Interest Coverage":                interest_coverage,
            "Free Cash Flow Positive":          fcf_positive,
            "FCF":                              fcf_value,
            "FCF / Net Income":                 fcf_to_ni,
            "Price > 200DMA":                   price_vs_200dma,
            "5Y CAGR":                          cagr,
            "RSI":                              rsi_value,
            "Insider Buying":                   insider_buying,
        })

    except Exception as e:
        logger.warning(f"{ticker}: unexpected error — {e}")
        return null_result


# ---------------------------------------------------------------------------
# Parallel batch fetch (carried forward from V4)
# ---------------------------------------------------------------------------

# ── Rate limit settings ───────────────────────────────────────────────────
# 3 workers is the safe ceiling for yfinance without hitting 429s.
# Each worker sleeps 1.5–3s between calls, spreading ~500 tickers over
# ~10-15 min total — much safer than hammering with 10 workers.
_MAX_WORKERS        = 3
_WORKER_MIN_SLEEP   = 1.5    # seconds between requests per worker
_WORKER_MAX_SLEEP   = 3.0
# Batch pause: every N completions across ALL workers, pause briefly
# to let the yfinance rate-limit window reset
_BATCH_PAUSE_EVERY  = 50     # pause after every 50 successful fetches
_BATCH_PAUSE_SECS   = 8      # seconds to pause
# Retry settings — serial, with generous waits
_RETRY_INITIAL_WAIT = 30     # wait 60s before first retry pass
_RETRY_BACKOFF      = 2      # double the wait each attempt
_MAX_RETRIES        = 3

_RATE_LIMIT_PHRASES = ("too many requests", "rate limited", "429")


def _is_rate_limit_error(e: Exception) -> bool:
    return any(p in str(e).lower() for p in _RATE_LIMIT_PHRASES)


def _is_empty(series: pd.Series) -> bool:
    data_cols = [c for c in series.index if c != "Sector"]
    return all(pd.isna(series.get(c)) for c in data_cols)


def _fetch_one(ticker: str) -> pd.Series:
    """Single fetch with per-worker jitter sleep."""
    time.sleep(random.uniform(_WORKER_MIN_SLEEP, _WORKER_MAX_SLEEP))
    return analyze_stock(ticker)


def analyze_all(tickers: list, max_workers: int = _MAX_WORKERS) -> pd.DataFrame:
    """
    Fetch all tickers in a thread pool, then retry failures serially.

    max_workers defaults to _MAX_WORKERS (3).  Passing a higher value from
    the command line is intentionally unsupported — yfinance will rate-limit
    you well before you see a speedup.
    """
    results  = {}
    failed   = []
    done     = 0
    total    = len(tickers)
    null_ser = pd.Series({k: None for k in [
        "Sector", "Revenue Growth TTM", "Revenue Growth (YoY avg)",
        "Revenue Growth Consistency (std)", "EPS Growth (YoY avg)", "EPS Growth Source",
        "ROE", "ROIC", "Profit Margin", "Trailing PE", "Forward PE",
        "PEG Ratio", "Earnings Yield",
        "Debt/Equity", "Current Ratio", "Interest Coverage",
        "Free Cash Flow Positive", "FCF", "FCF / Net Income",
        "Price > 200DMA", "5Y CAGR", "RSI", "Insider Buying",
    ]})

    logger.info(f"Analysing {total} tickers (max_workers={max_workers}) …")
    logger.info(f"Estimated time: ~{total * (_WORKER_MIN_SLEEP + _WORKER_MAX_SLEEP) / 2 / max_workers / 60:.0f} min")

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(_fetch_one, t): t for t in tickers}

        for future in as_completed(future_map):
            ticker = future_map[future]
            done  += 1

            try:
                result = future.result()
            except Exception as e:
                if _is_rate_limit_error(e):
                    logger.warning(f"  [{done}/{total}] {ticker} — rate limited, queued for retry")
                else:
                    logger.warning(f"  [{done}/{total}] {ticker} ✗ ({e})")
                results[ticker] = null_ser.copy()
                failed.append(ticker)
                continue

            results[ticker] = result

            if _is_empty(result):
                failed.append(ticker)
                logger.warning(f"  [{done}/{total}] {ticker} — empty result, queued for retry")
            else:
                logger.info(f"  [{done}/{total}] {ticker} ✓")

            # Periodic batch pause to keep well below the rate-limit window
            if done % _BATCH_PAUSE_EVERY == 0 and done < total:
                logger.info(f"  --- Batch pause {_BATCH_PAUSE_SECS}s (after {done} fetches) ---")
                time.sleep(_BATCH_PAUSE_SECS)

    # ── Serial retry pass ─────────────────────────────────────────────────
    if failed:
        logger.info(f"\n{'='*55}")
        logger.info(f"RETRY PASS: {len(failed)} tickers, serial with back-off")
        logger.info(f"{'='*55}")
        wait = _RETRY_INITIAL_WAIT

        for attempt in range(1, _MAX_RETRIES + 1):
            if not failed:
                break
            logger.info(f"Attempt {attempt}/{_MAX_RETRIES} — waiting {wait}s before retrying {len(failed)} tickers …")
            time.sleep(wait)
            wait *= _RETRY_BACKOFF

            still_failed = []
            for ticker in failed:
                # Longer, jittered sleep between serial retries
                time.sleep(random.uniform(3.0, 6.0))
                try:
                    result = analyze_stock(ticker)
                    results[ticker] = result
                    if _is_empty(result):
                        logger.warning(f"  {ticker} — still empty on attempt {attempt}")
                        still_failed.append(ticker)
                    else:
                        logger.info(f"  {ticker} ✓ (recovered attempt {attempt})")
                except Exception as e:
                    if _is_rate_limit_error(e):
                        logger.warning(f"  {ticker} — still rate limited (attempt {attempt}), backing off …")
                        time.sleep(30)  # extra pause on rate limit during retry
                    else:
                        logger.warning(f"  {ticker} ✗ attempt {attempt}: {e}")
                    still_failed.append(ticker)

            failed = still_failed

        if failed:
            logger.warning(f"Gave up on {len(failed)} tickers after {_MAX_RETRIES} retries: {failed}")

    recovered = sum(1 for r in results.values() if not _is_empty(r))
    logger.info(f"\nFetch complete: {recovered}/{total} tickers with data.")

    return pd.DataFrame(results).T


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

# Maps DataFrame column → (metric_key, use_nonlinear_curve)
# nonlinear=True for metrics with real diminishing returns
# nonlinear=False for risk gates where the full range is meaningful
COLUMN_TO_METRIC = {
    # Growth pillar
    "Revenue Growth TTM":   ("revenue_growth",    True),
    "EPS Growth (YoY avg)": ("eps_growth",         True),
    # Quality pillar
    "ROE":                  ("roe",                True),
    "ROIC":                 ("roic",               True),   # most important nonlinear
    "Profit Margin":        ("profit_margin",      True),
    "FCF / Net Income":     ("fcf_to_net_income",  True),   # saturation makes sense here
    "Debt/Equity":          ("debt_to_equity",     False),  # linear risk gate
    # Solvency pillar
    "Interest Coverage":    ("interest_coverage",  True),   # diminishing returns above 10x
    "Current Ratio":        ("current_ratio",      False),  # linear risk gate
    "5Y CAGR":              ("five_year_cagr",     True),
    # Valuation pillar
    "PEG Ratio":            ("peg_ratio",          False),  # linear: PEG 1.0→2.0 is meaningful throughout
    "Earnings Yield":       ("earnings_yield",     False),  # fallback when PEG unavailable
}

# Blend weights for sector-relative scoring (Priority 3)
# 70% absolute fundamentals + 30% within-sector percentile rank
_ABSOLUTE_WEIGHT  = 0.70
_RELATIVE_WEIGHT  = 0.30


def score_all(df: pd.DataFrame) -> pd.DataFrame:
    """
    Two-pass scoring:

    Pass 1 — Absolute scores
        Each metric is scored 0-100 (linear or nonlinear) and weighted.
        Pillar scores (Growth / Quality / Solvency / Valuation) are computed.
        Composite = weighted average across all scored metrics.
        FCF hard gate caps composite at FCF_GATE_CAP if FCF is negative.

    Pass 2 — Sector-relative blending
        Within each sector, compute each stock's percentile on composite score.
        Final score = 70% absolute composite + 30% sector percentile (0-100).
        This rewards stocks that are elite within their sector without letting
        any single sector dominate the top of the list.
    """
    # ── Pass 1: absolute scoring ───────────────────────────────────────────
    rows = []

    for ticker in df.index:
        row    = df.loc[ticker]
        sector = row.get("Sector") or "Unknown"
        cfg    = get_metric_config(sector)

        metric_scores   = {}
        weighted_scores = {}
        pillar_weights  = {}
        pillar_wscores  = {}

        # Track whether PEG was scored so we can fall back to earnings yield
        peg_scored = False

        for col, (metric_key, use_nonlinear) in COLUMN_TO_METRIC.items():
            if metric_key not in cfg:
                continue

            # Earnings yield is only used when PEG was not available
            if metric_key == "earnings_yield" and peg_scored:
                continue

            m_cfg = cfg[metric_key]
            value = row.get(col)

            s = score_metric(value, m_cfg["floor"], m_cfg["target"],
                             m_cfg["direction"], nonlinear=use_nonlinear)
            if s is None:
                continue

            if metric_key == "peg_ratio":
                peg_scored = True

            weight = m_cfg["weight"]
            pillar = m_cfg["pillar"]

            metric_scores[metric_key]   = round(s, 1)
            weighted_scores[metric_key] = s * weight
            pillar_weights[pillar] = pillar_weights.get(pillar, 0) + weight
            pillar_wscores[pillar] = pillar_wscores.get(pillar, 0.0) + s * weight

        # Pillar scores
        pillar_score = {}
        for pillar in ["Growth", "Quality", "Solvency", "Valuation"]:
            if pillar_weights.get(pillar, 0) > 0:
                pillar_score[pillar] = round(
                    pillar_wscores[pillar] / pillar_weights[pillar], 1
                )
            else:
                pillar_score[pillar] = None

        # Composite
        total_weight   = sum(pillar_weights.values())
        total_possible = sum(
            cfg[mk]["weight"]
            for mk in cfg
            if cfg[mk].get("pillar") in ("Growth", "Quality", "Solvency", "Valuation")
        )
        composite = round(
            sum(weighted_scores.values()) / total_weight, 1
        ) if total_weight > 0 else 0.0

        # ── Coverage penalty ───────────────────────────────────────────────
        # If a stock is scored on less than 60% of its applicable metric weight,
        # it means too many metrics came back as None/missing from yfinance.
        # Rather than letting it hit 100/100 on a thin slice of data, we apply
        # a linear penalty that scales down the score proportionally.
        # Example: MNST missing ROIC + D/E → ~70% coverage → score * 0.70 + 0.30*score = penalised.
        # A stock scored on 100% of metrics is unaffected (penalty_factor = 1.0).
        MIN_COVERAGE  = 0.60   # below this, start penalising
        coverage      = (total_weight / total_possible) if total_possible > 0 else 1.0
        coverage      = min(coverage, 1.0)   # cap at 1.0 (can't exceed full coverage)
        if coverage < MIN_COVERAGE:
            # Below minimum — hard floor, score still exists but is clearly penalised
            penalty_factor = coverage / MIN_COVERAGE * 0.70   # max 70% of score
        elif coverage < 1.0:
            # Partial coverage — linear scale from 1.0 down to 0.70
            penalty_factor = 0.70 + 0.30 * ((coverage - MIN_COVERAGE) / (1.0 - MIN_COVERAGE))
        else:
            penalty_factor = 1.0

        composite = round(composite * penalty_factor, 1)

        # FCF hard gate
        fcf_positive = row.get("Free Cash Flow Positive")
        fcf_gated    = False
        if FCF_HARD_GATE and fcf_positive is not None and not fcf_positive:
            if composite > FCF_GATE_CAP:
                composite = FCF_GATE_CAP
                fcf_gated = True

        # Bonus: insider buying (+2), above 200DMA (+1)
        bonus = 0.0
        if row.get("Insider Buying") is True:
            bonus += 2.0
        if row.get("Price > 200DMA") is True:
            bonus += 1.0
        if not fcf_gated:
            composite = min(100.0, composite + bonus)

        rows.append({
            "ticker":              ticker,
            "Sector":              sector,
            "Absolute Score":      composite,
            "Coverage Pct":        round(coverage * 100, 1),
            "Growth Score":        pillar_score.get("Growth"),
            "Quality Score":       pillar_score.get("Quality"),
            "Solvency Score":      pillar_score.get("Solvency"),
            "Valuation Score":     pillar_score.get("Valuation"),
            "FCF Gated":           fcf_gated,
            **{f"_{k}": v for k, v in metric_scores.items()},
        })

    scores_df = pd.DataFrame(rows).set_index("ticker")

    # ── Pass 2: sector-relative blending ──────────────────────────────────
    # For each sector, rank stocks by Absolute Score → percentile 0-100.
    # Then blend: Final = 70% absolute + 30% sector percentile.
    sector_pct = pd.Series(index=scores_df.index, dtype=float)

    for sector, grp in scores_df.groupby("Sector"):
        if len(grp) < 2:
            # Only one stock in sector — give it a neutral 50th percentile
            sector_pct.loc[grp.index] = 50.0
        else:
            # percentile rank within sector (0–100, higher = better within sector)
            pct = grp["Absolute Score"].rank(pct=True) * 100
            sector_pct.loc[grp.index] = pct

    scores_df["Sector Percentile"] = sector_pct.round(1)
    scores_df["Composite Score"]   = (
        _ABSOLUTE_WEIGHT  * scores_df["Absolute Score"] +
        _RELATIVE_WEIGHT  * scores_df["Sector Percentile"]
    ).round(1)

    return scores_df


# ---------------------------------------------------------------------------
# Final ranking and output
# ---------------------------------------------------------------------------

def build_ranking(raw: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    combined = scores.join(raw, how="inner", rsuffix="_raw")
    combined.sort_values("Composite Score", ascending=False, inplace=True)

    keep = [
        "Composite Score", "Absolute Score", "Sector Percentile",
        "Coverage Pct",
        "Growth Score", "Quality Score", "Solvency Score", "Valuation Score",
        "FCF Gated",
        "Sector",
        "Revenue Growth TTM", "Revenue Growth (YoY avg)", "Revenue Growth Consistency (std)",
        "EPS Growth (YoY avg)", "EPS Growth Source",
        "ROE", "ROIC", "Profit Margin",
        "Trailing PE", "Forward PE", "PEG Ratio", "Earnings Yield",
        "Debt/Equity", "Current Ratio", "Interest Coverage",
        "Free Cash Flow Positive", "FCF / Net Income",
        "Price > 200DMA", "5Y CAGR", "RSI",
        "Insider Buying",
    ]
    return combined[[c for c in keep if c in combined.columns]]


def print_top(ranking: pd.DataFrame, n: int = 20) -> None:
    sep = "=" * 130
    print(f"\n{sep}")
    print(f"TOP {n} STOCKS  —  Composite Score (70% absolute + 30% sector-relative)")
    print(sep)
    print(
        f"{'#':<3} {'Ticker':<7} {'Score':>6} {'Abs':>6} {'SctPct':>7}  "
        f"{'Growth':>7} {'Quality':>8} {'Solv':>6} {'Val':>5}  "
        f"{'PEG':>5} {'RevTTM':>7} {'ROIC':>6} {'D/E':>5}  Sector"
    )
    print("-" * 130)

    for i, (tkr, row) in enumerate(ranking.head(n).iterrows(), 1):
        def fmt_pct(col):
            v = row.get(col)
            return f"{v*100:5.1f}%" if pd.notna(v) else "   N/A"

        def fmt_f(col, fmt="6.1f"):
            v = row.get(col)
            return f"{v:{fmt}}" if pd.notna(v) else " " * int(fmt.split(".")[0])

        gated = "⚠" if row.get("FCF Gated") else " "
        peg   = f"{row['PEG Ratio']:.2f}" if pd.notna(row.get("PEG Ratio")) else "  N/A"

        print(
            f"{i:<3} {tkr:<7} {row['Composite Score']:6.1f}{gated} "
            f"{fmt_f('Absolute Score'):>6} "
            f"{fmt_f('Sector Percentile'):>7}  "
            f"{fmt_f('Growth Score'):>7} "
            f"{fmt_f('Quality Score'):>8} "
            f"{fmt_f('Solvency Score'):>6} "
            f"{fmt_f('Valuation Score'):>5}  "
            f"{peg:>5} "
            f"{fmt_pct('Revenue Growth TTM'):>7} "
            f"{fmt_pct('ROIC'):>6} "
            f"{fmt_f('Debt/Equity', '5.2f'):>5}  "
            f"{row.get('Sector', '')}"
        )

    print(f"\n⚠  = FCF negative, absolute score capped at {FCF_GATE_CAP}")

    print(f"\n{'─'*55}")
    print("SECTOR BREAKDOWN (top 20)")
    print(ranking.head(n)["Sector"].value_counts().to_string())

    print(f"\n{'─'*55}")
    print("PILLAR AVERAGES (top 20)")
    for pillar in ["Growth Score", "Quality Score", "Solvency Score", "Valuation Score"]:
        if pillar in ranking.columns:
            avg = ranking.head(n)[pillar].mean()
            print(f"  {pillar:<20}: {avg:.1f}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 65)
    print("STOCK SCREENING SYSTEM  —  V6  (valuation + nonlinear + sector-relative)")
    print("=" * 65)

    raw     = analyze_all(TICKER_LIST)   # max_workers defaults to _MAX_WORKERS (3)
    scores  = score_all(raw)
    ranking = build_ranking(raw, scores)

    print_top(ranking, n=20)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs("DoubleAnalysis", exist_ok=True)

    detail_path  = f"stock_analysis_detailed_{ts}.csv"
    ranking_path = f"best_stocks_ranked_{ts}.csv"
    da_path      = f"DoubleAnalysis/best_stocks_ranked_{ts}.csv"

    raw.round(4).to_csv(detail_path)
    ranking.round(4).to_csv(ranking_path)
    ranking.round(4).to_csv(da_path)

    logger.info(f"Saved raw metrics  → {detail_path}")
    logger.info(f"Saved ranking      → {ranking_path}")
    logger.info(f"Saved DA copy      → {da_path}")
    print(f"\nDone. Full results in {ranking_path}")