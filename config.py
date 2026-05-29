# config.py
# Shared configuration for the stock screening pipeline.

import logging

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("stock_screener")

# ---------------------------------------------------------------------------
# Ticker universe
# ---------------------------------------------------------------------------
TICKER_LIST = [
    'MMM', 'AOS', 'ABT', 'ABBV', 'ACN', 'ADBE', 'AMD', 'AES', 'AFL', 'A',
    'APD', 'ABNB', 'AKAM', 'ALB', 'ARE', 'ALGN', 'ALLE', 'LNT', 'ALL', 'GOOGL',
    'GOOG', 'MO', 'AMZN', 'AMCR', 'AEE', 'AEP', 'AXP', 'AIG', 'AMT', 'AWK',
    'AMP', 'AME', 'AMGN', 'APH', 'ADI', 'AON', 'APA', 'APO', 'AAPL', 'AMAT',
    'APP', 'APTV', 'ACGL', 'ADM', 'ANET', 'AJG', 'AIZ', 'T', 'ATO', 'ADSK',
    'ADP', 'AZO', 'AVB', 'AVY', 'AXON', 'BKR', 'BALL', 'BAC', 'BAX', 'BDX',
    'BBY', 'TECH', 'BIIB', 'BLK', 'BX', 'BK', 'BA', 'BKNG', 'BSX', 'BMY',
    'AVGO', 'BR', 'BRO', 'BLDR', 'BG', 'BXP', 'CHRW', 'CDNS', 'CPT', 'CPB',
    'COF', 'CAH', 'CCL', 'CARR', 'CAT', 'CBOE', 'CBRE', 'CDW', 'COR', 'CNC',
    'CNP', 'CF', 'CRL', 'SCHW', 'CHTR', 'CVX', 'CMG', 'CB', 'CHD', 'CI',
    'CINF', 'CTAS', 'CSCO', 'C', 'CFG', 'CLX', 'CME', 'CMS', 'KO', 'CTSH',
    'COIN', 'CL', 'CMCSA', 'CAG', 'COP', 'ED', 'STZ', 'CEG', 'COO', 'CPRT',
    'GLW', 'CPAY', 'CTVA', 'CSGP', 'COST', 'CTRA', 'CRWD', 'CCI', 'CSX',
    'CMI', 'CVS', 'DHR', 'DRI', 'DDOG', 'DVA',   'DECK', 'DE', 'DELL',
    'DAL', 'DVN', 'DXCM', 'FANG', 'DLR', 'DG', 'DLTR', 'D', 'DPZ', 'DASH',
    'DOV', 'DOW', 'DHI', 'DTE', 'DUK', 'DD', 'EMN', 'ETN', 'EBAY', 'ECL',
    'EIX', 'EW', 'EA', 'ELV', 'EME', 'EMR', 'ETR', 'EOG', 'EPAM', 'EQT',
    'EFX', 'EQIX', 'EQR', 'ERIE', 'ESS', 'EL', 'EG', 'EVRG', 'ES', 'EXC',
    'EXE', 'EXPE', 'EXPD', 'EXR', 'XOM', 'FFIV', 'FDS', 'FICO', 'FAST', 'FRT',
    'FDX', 'FIS', 'FITB', 'FSLR', 'FE', 'F', 'FTNT', 'FTV', 'FOXA', 'FOX',
    'BEN', 'FCX', 'GRMN', 'IT', 'GE', 'GEHC', 'GEV', 'GEN', 'GNRC', 'GD',
    'GIS', 'GM', 'GPC', 'GILD', 'GPN', 'GL', 'GDDY', 'GS', 'HAL', 'HIG',
    'HAS', 'HCA', 'DOC', 'HSIC', 'HSY', 'HPE', 'HLT',  'HD', 'HON',
    'HRL', 'HST', 'HWM', 'HPQ', 'HUBB', 'HUM', 'HBAN', 'HII', 'IBM', 'IEX',
    'IDXX', 'ITW', 'INCY', 'IR', 'PODD', 'INTC', 'IBKR', 'ICE', 'IFF', 'IP',
    'INTU', 'ISRG', 'IVZ', 'INVH', 'IQV', 'IRM', 'JBHT', 'JBL', 'JKHY', 'J',
    'JNJ', 'JCI', 'JPM', 'KVUE', 'KDP', 'KEY', 'KEYS', 'KMB', 'KIM', 'KMI',
    'KKR', 'KLAC', 'KHC', 'KR', 'LHX', 'LH', 'LRCX', 'LW', 'LVS', 'LDOS',
    'LEN', 'LII', 'LLY', 'LIN', 'LYV', 'LKQ', 'LMT',   'LOW', 'LULU',
    'LYB', 'MTB', 'MPC', 'MAR', 'MLM', 'MAS', 'MA', 'MTCH', 'MKC',
    'MCD', 'MCK', 'MDT', 'MRK', 'META', 'MET', 'MTD', 'MGM', 'MCHP', 'MU',
    'MSFT', 'MAA', 'MRNA', 'MHK', 'MOH', 'TAP', 'MDLZ', 'MPWR', 'MNST', 'MCO',
    'MS', 'MOS', 'MSI', 'MSCI', 'NDAQ', 'NTAP', 'NFLX', 'NEM', 'NWSA', 'NWS',
    'NEE', 'NKE', 'NI', 'NDSN', 'NSC', 'NTRS', 'NOC', 'NCLH', 'NRG', 'NUE',
    'NVDA', 'NVR', 'NXPI', 'ORLY', 'OXY', 'ODFL', 'OMC', 'ON', 'OKE', 'ORCL',
    'OTIS', 'PCAR', 'PKG', 'PLTR', 'PANW', 'PH', 'PAYX', 'PAYC', 'PYPL', 'PNR',
    'PEP', 'PFE', 'PCG', 'PM', 'PSX', 'PNW', 'PNC', 'POOL', 'PPG', 'PPL',
    'PFG', 'PG', 'PGR', 'PLD', 'PRU', 'PTC', 'PSA', 'PHM', 'PWR', 'QCOM',
    'DGX', 'RL', 'RJF', 'RTX', 'O', 'REG', 'REGN', 'RF', 'RSG', 'RMD', 'RVTY',
    'HOOD', 'ROK', 'ROL', 'ROP', 'ROST', 'RCL', 'SPGI', 'CRM', 'SBAC', 'SLB',
    'STX', 'SRE', 'NOW', 'SHW', 'SPG', 'SWKS', 'SJM', 'SW', 'SNA', 'SOLV',
    'SO', 'LUV', 'SWK', 'SBUX', 'STT', 'STLD', 'STE', 'SYK', 'SMCI', 'SYF',
    'SNPS', 'SYY', 'TMUS', 'TROW', 'TTWO', 'TPR', 'TRGP', 'TGT', 'TEL', 'TDY',
    'TER', 'TSLA', 'TXN', 'TPL', 'TXT', 'TMO', 'TJX', 'TKO', 'TTD', 'TSCO',
    'TT', 'TDG', 'TRV', 'TRMB', 'TFC', 'TYL', 'TSN', 'USB', 'UBER', 'UDR',
    'ULTA', 'UNP', 'UAL', 'UPS', 'URI', 'UNH', 'UHS', 'VLO', 'VTR', 'VLTO',
    'VRSN', 'VRSK', 'VZ', 'VRTX', 'VTRS', 'VICI', 'V', 'VST', 'VMC', 'WRB',
    'GWW', 'WAB', 'WMT', 'DIS', 'WBD', 'WM', 'WAT', 'WEC', 'WFC', 'WELL',
    'WST', 'WDC', 'WY', 'WSM', 'WMB', 'WTW', 'WDAY', 'WYNN', 'XEL', 'XYL',
    'YUM', 'ZBRA', 'ZBH', 'ZTS',
]

# ---------------------------------------------------------------------------
# Scoring: continuous 0-100 scale per metric
# Each metric has: weight, target (full score), floor (zero score), direction
#
# Weights reflect empirical predictiveness:
#   - FCF, ROIC, EPS growth are the strongest single-stock predictors
#   - Revenue growth matters but is noisier
#   - D/E and interest coverage are risk gates more than alpha drivers
#   - Margin and current ratio are secondary quality signals
#
# Metrics are grouped into three pillars:
#   GROWTH    (35% of total): revenue growth, EPS growth
#   QUALITY   (40% of total): ROIC, ROE, profit margin, FCF quality, D/E, interest coverage
#   SOLVENCY  (25% of total): current ratio, FCF positive (hard gate)
#
# direction: "higher" = higher raw value → higher score
#            "lower"  = lower raw value  → higher score
# ---------------------------------------------------------------------------

METRIC_CONFIG = {
    # ── GROWTH (35 pts total) ───────────────────────────────────────────────
    "revenue_growth": {
        "weight": 15,       # most important growth signal
        "floor":  -0.05,    # -5% → score 0
        "target":  0.20,    # 20%+ → score 100 (scaled)
        "direction": "higher",
        "pillar": "Growth",
    },
    "eps_growth": {
        "weight": 20,       # higher weight: earnings growth is more predictive than revenue
        "floor":  -0.05,
        "target":  0.20,
        "direction": "higher",
        "pillar": "Growth",
    },

    # ── QUALITY (40 pts total) ──────────────────────────────────────────────
    "roic": {
        "weight": 12,       # best single quality predictor — how well capital is deployed
        "floor":  0.00,
        "target":  0.25,    # 25%+ ROIC is excellent
        "direction": "higher",
        "pillar": "Quality",
    },
    "roe": {
        "weight": 8,
        "floor":  0.00,
        "target":  0.25,
        "direction": "higher",
        "pillar": "Quality",
    },
    "profit_margin": {
        "weight": 6,
        "floor":  0.00,
        "target":  0.20,    # 20% net margin is elite
        "direction": "higher",
        "pillar": "Quality",
    },
    "fcf_to_net_income": {
        "weight": 8,        # earnings quality: FCF backing up reported earnings
        "floor":  0.00,
        "target":  1.20,    # >100% FCF conversion = very high quality
        "direction": "higher",
        "pillar": "Quality",
    },
    "debt_to_equity": {
        "weight": 6,        # risk gate — penalise leverage hard
        "floor":  3.0,      # D/E ≥ 3.0 → score 0
        "target":  0.0,     # D/E = 0 → score 100
        "direction": "lower",
        "pillar": "Quality",
    },

    # ── VALUATION (20 pts total) ────────────────────────────────────────────
    # PEG is the primary valuation signal. Lower = better (growth at reasonable price).
    # PEG < 1.0 is considered excellent; > 3.0 is expensive relative to growth.
    # Earnings yield is the fallback when EPS growth is unavailable/negative.
    "peg_ratio": {
        "weight": 15,
        "floor":  4.0,      # PEG ≥ 4.0 → score 0 (very expensive vs growth)
        "target": 0.5,      # PEG ≤ 0.5 → score 100 (cheap relative to growth)
        "direction": "lower",
        "pillar": "Valuation",
    },
    "earnings_yield": {
        "weight": 5,        # lower weight — less informative than PEG
        "floor":  0.00,     # 0% yield → score 0
        "target": 0.08,     # 8%+ earnings yield → score 100 (P/E of ~12.5)
        "direction": "higher",
        "pillar": "Valuation",
    },
    "interest_coverage": {
        "weight": 10,       # can they service debt? hard risk signal
        "floor":  1.0,      # < 1x coverage → score 0
        "target":  8.0,     # 8x+ → score 100
        "direction": "higher",
        "pillar": "Solvency",
    },
    "current_ratio": {
        "weight": 8,
        "floor":  0.5,
        "target":  2.0,
        "direction": "higher",
        "pillar": "Solvency",
    },
    "five_year_cagr": {
        "weight": 7,        # price track record
        "floor":  -0.05,
        "target":  0.20,
        "direction": "higher",
        "pillar": "Solvency",
    },
}

# FCF positive is a hard gate: stocks with negative FCF are capped at 60/100 total score
FCF_HARD_GATE = True
FCF_GATE_CAP  = 60.0   # max composite score if FCF is negative

# ---------------------------------------------------------------------------
# Sector-specific overrides
# Only override the keys that genuinely differ from the defaults above.
# Format: { metric_name: { "floor": x, "target": y } }
# Set a metric to None to skip it entirely for that sector.
# ---------------------------------------------------------------------------
SECTOR_OVERRIDES = {
    "Financial Services": {
        "debt_to_equity": None,
        "interest_coverage": None,
        "roic": None,
        "roe": {"floor": 0.05, "target": 0.18},
        "profit_margin": {"floor": 0.10, "target": 0.30},
        "peg_ratio": {"floor": 3.0, "target": 0.8},     # financials trade at lower PEGs
    },
    "Utilities": {
        "debt_to_equity": {"floor": 5.0, "target": 1.0},
        "revenue_growth": {"floor": -0.02, "target": 0.08},
        "roic": {"floor": 0.03, "target": 0.10},
        "interest_coverage": {"floor": 1.5, "target": 4.0},
        "peg_ratio": {"floor": 5.0, "target": 1.5},     # utilities have low growth so PEGs are higher
        "earnings_yield": {"floor": 0.02, "target": 0.07},
    },
    "Real Estate": {
        "debt_to_equity": {"floor": 5.0, "target": 0.5},
        "roic": None,
        "profit_margin": {"floor": 0.05, "target": 0.25},
        "peg_ratio": None,                               # REITs — PE/PEG not meaningful, use yield
        "earnings_yield": {"floor": 0.02, "target": 0.08},
    },
    "Energy": {
        "debt_to_equity": {"floor": 3.0, "target": 0.3},
        "revenue_growth": {"floor": -0.10, "target": 0.15},
        "roic": {"floor": 0.05, "target": 0.18},
        "peg_ratio": {"floor": 3.0, "target": 0.5},     # energy is cyclical, lower PEG expected
    },
    "Consumer Defensive": {
        "profit_margin": {"floor": 0.02, "target": 0.12},
        "revenue_growth": {"floor": 0.00, "target": 0.10},
        "roic": {"floor": 0.05, "target": 0.18},
        "peg_ratio": {"floor": 4.0, "target": 1.5},     # stable but slow — accept higher PEG
    },
    "Consumer Cyclical": {
        "profit_margin": {"floor": 0.01, "target": 0.12},
        "roic": {"floor": 0.05, "target": 0.18},
    },
    "Healthcare": {
        "profit_margin": {"floor": 0.03, "target": 0.18},
        "roic": {"floor": 0.06, "target": 0.20},
        "peg_ratio": {"floor": 4.0, "target": 1.0},     # biotech skews PE high
    },
    "Technology": {
        "roic": {"floor": 0.08, "target": 0.35},
        "profit_margin": {"floor": 0.05, "target": 0.30},
        "peg_ratio": {"floor": 5.0, "target": 0.8},     # tech justifies higher multiples
    },
    "Industrials": {
        "roic": {"floor": 0.06, "target": 0.20},
    },
    "Communication Services": {
        "roic": {"floor": 0.06, "target": 0.20},
    },
}


def get_metric_config(sector: str) -> dict:
    """
    Return a merged metric config dict for the given sector.
    Sector overrides are applied on top of METRIC_CONFIG defaults.
    A metric set to None in overrides is excluded from scoring entirely.
    """
    import copy
    cfg = copy.deepcopy(METRIC_CONFIG)
    overrides = SECTOR_OVERRIDES.get(sector, {})

    for metric, override in overrides.items():
        if override is None:
            cfg.pop(metric, None)   # skip this metric for this sector
        elif metric in cfg:
            cfg[metric].update(override)

    return cfg