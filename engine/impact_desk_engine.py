from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Final

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

import numpy as np

try:
    from numba import njit
except ImportError:
    def njit(*args: Any, **kwargs: Any):  # type: ignore[misc]
        def wrapper(func: Any) -> Any:
            return func
        return wrapper(args[0]) if (len(args) == 1 and callable(args[0])) else wrapper


EPS: Final[float] = 1e-12
WATCHLIST: Final[tuple[str, ...]] = ("BTC", "ETH", "SOL", "XRP", "BNB", "DOGE")

PRIMARY_COIN_KEYWORDS: Final[dict[str, tuple[str, ...]]] = {
    "BTC": (
        "btc", "bitcoin", "satoshi", "ibit", "fbtc", "blackrock", "spot etf", "etf inflow",
        "etf outflow", "microstrategy", "saylor", "metaplanet", "halving", "hashrate",
    ),
    "ETH": ("eth", "ethereum", "vitalik", "pectra", "lido", "arbitrum", "optimism", "erc-20"),
    "SOL": ("sol", "solana", "jito", "jupiter", "pump.fun", "raydium", "firedancer"),
    "XRP": ("xrp", "ripple", "rlusd", "garlinghouse"),
    "BNB": ("bnb", "binance chain", "bnb chain", "pancakeswap"),
    "DOGE": ("doge", "dogecoin", "shiba"),
}

MACRO_BTC_KEYWORDS: Final[tuple[str, ...]] = (
    "fomc", "federal reserve", "powell", "rate cut", "rate hike", "cpi", "ppi", "inflation",
    "nonfarm", "nfp", "tariff", "treasury yield", "strategic reserve", "sec", "cftc",
)

SPAM_CLICKBAIT_PATTERNS: Final[tuple[str, ...]] = (
    r"\bsponsored\b", r"\bpartner content\b", r"\bpress release\b", r"\bpresale\b",
    r"\bprice prediction\b", r"\bcan [a-z0-9]+ (reach|hit)\b", r"\bwill [a-z0-9]+ (reach|hit)\b",
    r"\btop \d+ (crypto|altcoins|memecoins|coins|tokens)\b", r"\bbest crypto to buy\b",
    r"\bbest way to launch\b", r"\bhow to buy\b", r"\bairdrop guide\b", r"\bcasino\b", r"\bgambling\b",
)

TIER1_SOURCES: Final[frozenset[str]] = frozenset({
    "bloomberg", "reuters", "federal reserve", "sec", "the block", "coindesk", "blockworks", "cryptoslate", "treenews wire",
})

BULLISH_TERMS: Final[tuple[str, ...]] = (
    "inflow", "approved", "approval", "buy", "bought", "accumulate", "accumulation",
    "adoption", "reserve", "bullish", "cut", "easing", "breakout", "record high",
    "institutional", "etf inflow", "treasury", "launch", "surge", "rally", "demand",
    "short liquidation", "upgrade", "listing", "partnership", "soars", "jumps", "rebound",
)

BEARISH_TERMS: Final[tuple[str, ...]] = (
    "outflow", "hack", "hacked", "exploit", "dump", "sell", "sold", "liquidation",
    "lawsuit", "ban", "reject", "rejected", "seize", "seized", "bankrupt",
    "hawkish", "tariff", "crackdown", "investigation", "outage", "drop", "plunge",
    "long liquidation", "delist", "unlock", "crash", "falls", "slumps", "hike", "war",
)

RSS_FEEDS: Final[dict[str, str]] = {
    "CryptoSlate": "https://cryptoslate.com/feed/",
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph BTC": "https://cointelegraph.com/rss/tag/bitcoin",
    "Cointelegraph Alts": "https://cointelegraph.com/rss/tag/altcoin",
    "Decrypt": "https://decrypt.co/feed",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/.rss/full/",
    "The Block": "https://www.theblock.co/rss.xml",
    "Blockworks": "https://blockworks.co/feed",
    "NewsBTC": "https://www.newsbtc.com/feed/",
    "Bitcoinist": "https://bitcoinist.com/feed/",
}

IMG_FALLBACKS: Final[dict[str, str]] = {
    "BTC": (
        "data:image/svg+xml;utf8,"
        "%3Csvg xmlns='http://www.w3.org/2000/svg' width='480' height='270' viewBox='0 0 480 270'%3E"
        "%3Cdefs%3E%3ClinearGradient id='g1' x1='0' y1='0' x2='1' y2='1'%3E"
        "%3Cstop offset='0%25' stop-color='%23091326'/%3E%3Cstop offset='100%25' stop-color='%23163252'/%3E"
        "%3C/linearGradient%3E%3C/defs%3E"
        "%3Crect width='480' height='270' fill='url(%23g1)'/%3E"
        "%3Cpath d='M24 210 L110 175 L195 190 L290 120 L370 135 L455 72' fill='none' stroke='%23eab308' stroke-width='3.5'/%3E"
        "%3Ctext x='28' y='112' font-family='sans-serif' font-size='34' font-weight='800' fill='%23f8fafc'%3EBITCOIN%3C/text%3E"
        "%3Ctext x='28' y='148' font-family='sans-serif' font-size='21' font-weight='700' fill='%2338bdf8'%3EWIRE BRIEF%3C/text%3E"
        "%3C/svg%3E"
    ),
    "ALT": (
        "data:image/svg+xml;utf8,"
        "%3Csvg xmlns='http://www.w3.org/2000/svg' width='480' height='270' viewBox='0 0 480 270'%3E"
        "%3Cdefs%3E%3ClinearGradient id='g3' x1='0' y1='0' x2='1' y2='1'%3E"
        "%3Cstop offset='0%25' stop-color='%2315102b'/%3E%3Cstop offset='100%25' stop-color='%232f1957'/%3E"
        "%3C/linearGradient%3E%3C/defs%3E"
        "%3Crect width='480' height='270' fill='url(%23g3)'/%3E"
        "%3Cpolygon points='384,48 438,125 384,202 330,125' fill='%238b5cf6' fill-opacity='0.18' stroke='%23c4b5fd' stroke-opacity='0.45' stroke-width='2'/%3E"
        "%3Ctext x='28' y='112' font-family='sans-serif' font-size='34' font-weight='800' fill='%23f8fafc'%3EALTCOINS%3C/text%3E"
        "%3Ctext x='28' y='148' font-family='sans-serif' font-size='21' font-weight='700' fill='%23c4b5fd'%3EBETA + ALPHA%3C/text%3E"
        "%3C/svg%3E"
    ),
}


@njit(cache=True)
def run_kalman_filter_ohlc(
    timestamps: np.ndarray,
    closes: np.ndarray,
    kappa: float = 0.08,
    q_pos: float = 1e-6,
    q_vel: float = 2e-7,
    obs_var: float = 1.5e-5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal 2-state Local Linear Trend Kalman Filter with Joseph covariance update."""
    n = closes.shape[0]
    fair_out = np.zeros(n, dtype=np.float64)
    vel_out = np.zeros(n, dtype=np.float64)
    z_out = np.zeros(n, dtype=np.float64)
    if n == 0:
        return fair_out, vel_out, z_out

    first_valid = 0.0
    for idx in range(n):
        if np.isfinite(closes[idx]) and closes[idx] > 0.0:
            first_valid = math.log(max(closes[idx], 1e-8))
            break

    mu = first_valid
    vel = 0.0
    p00, p01, p10, p11 = 1e-4, 0.0, 0.0, 1e-4
    prev_t = timestamps[0] if np.isfinite(timestamps[0]) else 0.0

    for k in range(n):
        t_raw = timestamps[k]
        t_k = t_raw if np.isfinite(t_raw) else prev_t + 3600.0
        dt_hr = min(max((t_k - prev_t) / 3600.0, 1e-3), 24.0)
        prev_t = t_k

        decay = math.exp(-kappa * dt_hr)
        mu_pred = mu + dt_hr * vel
        vel_pred = decay * vel

        fp00 = p00 + dt_hr * p10
        fp01 = p01 + dt_hr * p11
        fp10 = decay * p10
        fp11 = decay * p11

        p00_pred = fp00 + dt_hr * fp01 + q_pos * dt_hr
        p01_pred = fp01 * decay
        p10_pred = fp10 + dt_hr * fp11
        p11_pred = fp11 * decay + q_vel * dt_hr

        raw_p = closes[k]
        if not np.isfinite(raw_p) or raw_p <= 0.0:
            mu, vel = mu_pred, vel_pred
            p00, p01, p10, p11 = p00_pred, p01_pred, p10_pred, p11_pred
            fair_out[k] = math.exp(mu)
            vel_out[k] = vel
            z_out[k] = 0.0
            continue

        y_k = math.log(max(raw_p, 1e-8))
        nu = y_k - mu_pred
        s_var = p00_pred + obs_var + 1e-12
        inv_s = 1.0 / s_var

        k0 = p00_pred * inv_s
        k1 = p10_pred * inv_s

        mu = mu_pred + k0 * nu
        vel = vel_pred + k1 * nu

        a0 = 1.0 - k0
        b00 = a0 * p00_pred
        b01 = a0 * p01_pred
        b10 = -k1 * p00_pred + p10_pred
        b11 = -k1 * p01_pred + p11_pred

        p00 = b00 * a0 + (k0 * k0) * obs_var + 1e-15
        p01 = -b00 * k1 + b01 + (k0 * k1) * obs_var
        p10 = p01
        p11 = -b10 * k1 + b11 + (k1 * k1) * obs_var + 1e-15

        fair_out[k] = math.exp(mu)
        vel_out[k] = vel
        z_out[k] = max(-15.0, min(15.0, nu / math.sqrt(s_var)))

    return fair_out, vel_out, z_out


@njit(cache=True)
def compute_causal_gk_bar_sigma(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    window: int = 24,
    tf_minutes: float = 60.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal Garman-Klass per-bar log volatility and timeframe-aware annualized volatility (%)."""
    n = closes.shape[0]
    sigma_bar = np.zeros(n, dtype=np.float64)
    ann_vol_pct = np.zeros(n, dtype=np.float64)
    if n == 0:
        return sigma_bar, ann_vol_pct

    gk_var = np.zeros(n, dtype=np.float64)
    c_coeff = 2.0 * math.log(2.0) - 1.0
    bars_per_year = (365.0 * 1440.0) / max(tf_minutes, 1.0)
    ann_scale = math.sqrt(bars_per_year) * 100.0

    for k in range(n):
        o, h, l, c = opens[k], highs[k], lows[k], closes[k]
        if (
            np.isfinite(o) and np.isfinite(h) and np.isfinite(l) and np.isfinite(c)
            and o > 0.0 and h > 0.0 and l > 0.0 and c > 0.0 and h >= l
        ):
            hl = math.log(h / l)
            co = math.log(c / o)
            v = 0.5 * hl * hl - c_coeff * co * co
            gk_var[k] = v if v > 0.0 else 0.0
        else:
            gk_var[k] = 0.0

        start = 0 if k - window + 1 < 0 else k - window + 1
        cnt = k - start + 1
        acc = 0.0
        for j in range(start, k + 1):
            acc += gk_var[j]
        s_b = math.sqrt(max(acc / float(cnt), 1e-10))
        sigma_bar[k] = s_b
        ann_vol_pct[k] = s_b * ann_scale

    return sigma_bar, ann_vol_pct


@njit(cache=True)
def compute_causal_shannon_entropy(
    closes: np.ndarray,
    window: int = 24,
    deadband_bps: float = 12.0,
) -> np.ndarray:
    """Strictly causal rolling normalized Shannon entropy on ternary return states."""
    n = closes.shape[0]
    ent = np.ones(n, dtype=np.float64)
    if n <= 2:
        return ent

    states = np.zeros(n, dtype=np.int8)
    thresh = deadband_bps * 1e-4
    inv_ln3 = 1.0 / math.log(3.0)

    for k in range(1, n):
        p0, p1 = closes[k - 1], closes[k]
        if np.isfinite(p0) and np.isfinite(p1) and p0 > 0.0 and p1 > 0.0:
            r = math.log(p1 / p0)
            states[k] = 1 if r > thresh else (-1 if r < -thresh else 0)

        start = 1 if k - window + 1 < 1 else k - window + 1
        length = k - start + 1
        if length < 6:
            ent[k] = 1.0
            continue

        cn, cz, cp = 0, 0, 0
        for j in range(start, k + 1):
            st = states[j]
            if st == -1:
                cn += 1
            elif st == 1:
                cp += 1
            else:
                cz += 1

        inv = 1.0 / float(length)
        pn, pz, pp = cn * inv, cz * inv, cp * inv
        h = -(pn * math.log(pn + 1e-12) + pz * math.log(pz + 1e-12) + pp * math.log(pp + 1e-12)) * inv_ln3
        ent[k] = max(0.0, min(1.0, h))

    return ent


@njit(cache=True)
def compute_causal_wilder_rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    """Strictly causal Wilder's smoothed RSI (RMA) in [0, 100]."""
    n = closes.shape[0]
    rsi = np.full(n, 50.0, dtype=np.float64)
    if n <= period or period < 2:
        return rsi

    avg_gain = 0.0
    avg_loss = 0.0
    for k in range(1, period + 1):
        diff = closes[k] - closes[k - 1]
        if np.isfinite(diff):
            if diff > 0.0:
                avg_gain += diff
            else:
                avg_loss -= diff
    avg_gain /= float(period)
    avg_loss /= float(period)

    if avg_loss <= 1e-12 and avg_gain <= 1e-12:
        rsi[period] = 50.0
    elif avg_loss <= 1e-12:
        rsi[period] = 100.0
    else:
        rs = avg_gain / avg_loss
        rsi[period] = 100.0 - (100.0 / (1.0 + rs))

    for k in range(period + 1, n):
        diff = closes[k] - closes[k - 1]
        gain = diff if (np.isfinite(diff) and diff > 0.0) else 0.0
        loss = -diff if (np.isfinite(diff) and diff < 0.0) else 0.0
        avg_gain = ((avg_gain * float(period - 1)) + gain) / float(period)
        avg_loss = ((avg_loss * float(period - 1)) + loss) / float(period)
        if avg_loss <= 1e-12 and avg_gain <= 1e-12:
            rsi[k] = 50.0
        elif avg_loss <= 1e-12:
            rsi[k] = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi[k] = 100.0 - (100.0 / (1.0 + rs))

    return rsi


@njit(cache=True)
def compute_causal_cvd_from_taker_buy(
    total_vol: np.ndarray,
    taker_buy_vol: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Strictly causal bar volume delta and cumulative volume delta (CVD) from exact exchange taker-buy volume:
    Delta_k = V_buy,k - V_sell,k = 2 * V_buy,k - V_total,k
    """
    n = min(total_vol.shape[0], taker_buy_vol.shape[0])
    delta = np.zeros(n, dtype=np.float64)
    cvd = np.zeros(n, dtype=np.float64)
    running = 0.0
    for k in range(n):
        vt = total_vol[k] if (np.isfinite(total_vol[k]) and total_vol[k] >= 0.0) else 0.0
        vb = taker_buy_vol[k] if (np.isfinite(taker_buy_vol[k]) and taker_buy_vol[k] >= 0.0) else 0.0
        if vb > vt:
            vb = vt
        d = 2.0 * vb - vt
        delta[k] = d
        running += d
        cvd[k] = running
    return delta, cvd


@njit(cache=True)
def compute_causal_rolling_beta_alpha(
    asset_closes: np.ndarray,
    btc_closes: np.ndarray,
    window: int = 24,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal rolling OLS beta and cumulative 24h idiosyncratic alpha (%) vs BTC."""
    n = min(asset_closes.shape[0], btc_closes.shape[0])
    beta_out = np.ones(n, dtype=np.float64)
    alpha_24h_pct = np.zeros(n, dtype=np.float64)
    if n <= 2:
        return beta_out, alpha_24h_pct

    ra = np.zeros(n, dtype=np.float64)
    rb = np.zeros(n, dtype=np.float64)
    for k in range(1, n):
        if (
            np.isfinite(asset_closes[k]) and np.isfinite(asset_closes[k - 1])
            and asset_closes[k] > 0.0 and asset_closes[k - 1] > 0.0
            and np.isfinite(btc_closes[k]) and np.isfinite(btc_closes[k - 1])
            and btc_closes[k] > 0.0 and btc_closes[k - 1] > 0.0
        ):
            ra[k] = math.log(asset_closes[k] / asset_closes[k - 1])
            rb[k] = math.log(btc_closes[k] / btc_closes[k - 1])

    for k in range(1, n):
        start = 1 if k - window + 1 < 1 else k - window + 1
        cnt = k - start + 1
        if cnt < 5:
            beta_out[k] = 1.0
            alpha_24h_pct[k] = 0.0
            continue

        mean_a, mean_b = 0.0, 0.0
        for j in range(start, k + 1):
            mean_a += ra[j]
            mean_b += rb[j]
        inv_c = 1.0 / float(cnt)
        mean_a *= inv_c
        mean_b *= inv_c

        cov_ab, var_b = 0.0, 0.0
        for j in range(start, k + 1):
            da = ra[j] - mean_a
            db = rb[j] - mean_b
            cov_ab += da * db
            var_b += db * db

        b_hat = max(-2.0, min(4.0, cov_ab / (var_b + 1e-12)))
        beta_out[k] = b_hat

        sum_a, sum_b = 0.0, 0.0
        for j in range(start, k + 1):
            sum_a += ra[j]
            sum_b += rb[j]
        alpha_24h_pct[k] = (sum_a - b_hat * sum_b) * 100.0

    return beta_out, alpha_24h_pct


@njit(cache=True)
def compute_causal_event_impact_arrays(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray,
    window: int = 24,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal Standardized Abnormal Return (SAR), Volume Surge Multiple, and Volume Z-score."""
    n = closes.shape[0]
    sar_out = np.zeros(n, dtype=np.float64)
    vol_mult_out = np.ones(n, dtype=np.float64)
    vol_z_out = np.zeros(n, dtype=np.float64)
    if n == 0:
        return sar_out, vol_mult_out, vol_z_out

    sigma_bar, _ = compute_causal_gk_bar_sigma(opens, highs, lows, closes, window=window)
    log_vol = np.zeros(n, dtype=np.float64)
    for k in range(n):
        v = volumes[k] if (np.isfinite(volumes[k]) and volumes[k] > 0.0) else 0.0
        log_vol[k] = math.log(v + 1.0)

    for k in range(1, n):
        prev_sigma = max(sigma_bar[k - 1], 1e-4)
        o_k, c_k = opens[k], closes[k]
        if np.isfinite(o_k) and np.isfinite(c_k) and o_k > 0.0 and c_k > 0.0:
            sar_out[k] = max(-15.0, min(15.0, math.log(c_k / o_k) / prev_sigma))

        start = 0 if k - window < 0 else k - window
        cnt = k - start
        if cnt >= 4:
            sum_v, sum_lv = 0.0, 0.0
            for j in range(start, k):
                sum_v += volumes[j] if (np.isfinite(volumes[j]) and volumes[j] > 0.0) else 0.0
                sum_lv += log_vol[j]
            mean_v = sum_v / float(cnt)
            mean_lv = sum_lv / float(cnt)

            var_lv = 0.0
            for j in range(start, k):
                d = log_vol[j] - mean_lv
                var_lv += d * d
            std_lv = math.sqrt(max(var_lv / float(cnt), 1e-6))

            cur_v = volumes[k] if (np.isfinite(volumes[k]) and volumes[k] > 0.0) else 0.0
            vol_mult_out[k] = cur_v / (mean_v + 1e-9)
            vol_z_out[k] = max(-10.0, min(10.0, (log_vol[k] - mean_lv) / std_lv))

    return sar_out, vol_mult_out, vol_z_out


@njit(cache=True)
def compute_causal_rolling_zscore(values: np.ndarray, window: int = 24) -> np.ndarray:
    """Strictly causal rolling Z-score using strictly past [k-window, k-1] baseline."""
    n = values.shape[0]
    z_out = np.zeros(n, dtype=np.float64)
    if n < 5:
        return z_out
    for k in range(4, n):
        start = 0 if k - window < 0 else k - window
        cnt = k - start
        mean_v = 0.0
        for j in range(start, k):
            mean_v += values[j] if np.isfinite(values[j]) else 0.0
        mean_v /= float(cnt)
        var_v = 0.0
        for j in range(start, k):
            v = values[j] if np.isfinite(values[j]) else mean_v
            d = v - mean_v
            var_v += d * d
        std_v = math.sqrt(max(var_v / float(cnt), 1e-12))
        cur = values[k] if np.isfinite(values[k]) else mean_v
        z_out[k] = max(-10.0, min(10.0, (cur - mean_v) / std_v))
    return z_out


def compute_unswept_liquidation_levels(
    bars: list[dict[str, Any]],
    total_oi_usd: float,
    mmr: float = 0.004,
    max_levels_per_side: int = 5,
) -> dict[str, Any]:
    """
    Strictly causal unswept leveraged liquidation cluster estimator across 100x, 50x, 25x, and 10x tiers.
    Projects isolated liquidation prices from historical volume-weighted entry bars and removes any
    pool already wicked through by subsequent intrabar highs (shorts) or lows (longs).
    """
    if not bars:
        return {"spot_price": 0.0, "shorts_above": [], "longs_below": []}

    spot_px = float(bars[-1]["close"])
    if spot_px <= 0.0:
        return {"spot_price": 0.0, "shorts_above": [], "longs_below": []}

    tiers = (
        (100, 0.14),
        (50, 0.28),
        (25, 0.34),
        (10, 0.24),
    )
    n = len(bars)
    # Suffix running max high and min low after bar i to filter already-swept levels causally up to n-1
    max_high_after = [0.0] * n
    min_low_after = [float("inf")] * n
    run_hi = float(bars[-1]["high"])
    run_lo = float(bars[-1]["low"])
    for i in range(n - 2, -1, -1):
        max_high_after[i] = run_hi
        min_low_after[i] = run_lo
        if float(bars[i]["high"]) > run_hi:
            run_hi = float(bars[i]["high"])
        if float(bars[i]["low"]) < run_lo:
            run_lo = float(bars[i]["low"])

    total_vol = sum(max(float(b.get("volume", 0.0)), 0.0) for b in bars) + EPS
    effective_oi = max(total_oi_usd, 1e8) * 0.22  # Active directional isolated/high-leverage share proxy

    bucket_step = max(round(spot_px * 0.0025, -1), 25.0)
    short_buckets: dict[float, dict[str, Any]] = {}
    long_buckets: dict[float, dict[str, Any]] = {}

    for i, b in enumerate(bars[:-1]):
        vol_w = max(float(b.get("volume", 0.0)), 0.0) / total_vol
        recency_w = 0.55 + 0.45 * (i / max(n - 1, 1))
        anchor_hi = 0.5 * (float(b["high"]) + float(b["close"]))
        anchor_lo = 0.5 * (float(b["low"]) + float(b["close"]))

        for lev, tier_share in tiers:
            # Short liquidation price above entry
            p_short_liq = anchor_hi * (1.0 + 1.0 / lev) / (1.0 + mmr)
            if p_short_liq > spot_px * 1.001 and max_high_after[i] < p_short_liq and p_short_liq <= spot_px * 1.14:
                b_px = round(p_short_liq / bucket_step) * bucket_step
                est_usd = effective_oi * vol_w * tier_share * recency_w
                rec = short_buckets.setdefault(b_px, {"price": round(b_px, 1), "est_usd": 0.0, "top_lev": lev, "max_w": 0.0})
                rec["est_usd"] += est_usd
                if est_usd > rec["max_w"]:
                    rec["max_w"] = est_usd
                    rec["top_lev"] = lev

            # Long liquidation price below entry
            p_long_liq = anchor_lo * (1.0 - 1.0 / lev) / (1.0 - mmr)
            if spot_px * 0.86 <= p_long_liq < spot_px * 0.999 and min_low_after[i] > p_long_liq:
                b_px = round(p_long_liq / bucket_step) * bucket_step
                est_usd = effective_oi * vol_w * tier_share * recency_w
                rec = long_buckets.setdefault(b_px, {"price": round(b_px, 1), "est_usd": 0.0, "top_lev": lev, "max_w": 0.0})
                rec["est_usd"] += est_usd
                if est_usd > rec["max_w"]:
                    rec["max_w"] = est_usd
                    rec["top_lev"] = lev

    shorts_sorted = sorted(short_buckets.values(), key=lambda x: x["est_usd"], reverse=True)[:max_levels_per_side]
    shorts_sorted.sort(key=lambda x: x["price"], reverse=True)
    longs_sorted = sorted(long_buckets.values(), key=lambda x: x["est_usd"], reverse=True)[:max_levels_per_side]
    longs_sorted.sort(key=lambda x: x["price"], reverse=True)

    max_pool = max(
        [x["est_usd"] for x in shorts_sorted] + [x["est_usd"] for x in longs_sorted] + [1.0]
    )

    def fmt_pool(items: list[dict[str, Any]], side: str) -> list[dict[str, Any]]:
        out = []
        for it in items:
            dist_pct = ((it["price"] - spot_px) / spot_px) * 100.0
            out.append({
                "side": side,
                "price": round(float(it["price"]), 1),
                "dist_pct": round(dist_pct, 2),
                "leverage": f"{int(it['top_lev'])}x",
                "est_usd": round(float(it["est_usd"]), 0),
                "intensity": round(float(it["est_usd"]) / max_pool, 3),
            })
        return out

    return {
        "spot_price": round(spot_px, 2),
        "shorts_above": fmt_pool(shorts_sorted, "SHORT_LIQ"),
        "longs_below": fmt_pool(longs_sorted, "LONG_LIQ"),
    }


def classify_derivatives_positioning(
    price_chg_24h_pct: float,
    oi_chg_24h_pct: float,
    funding_rate_pct: float,
    funding_z: float,
) -> dict[str, Any]:
    if price_chg_24h_pct >= 0.35 and oi_chg_24h_pct >= 1.0:
        quad = "LONG BUILD"
        note = "Fresh leveraged longs entering; watch for long-squeeze if funding stays crowded." if funding_z > 1.5 else "Healthy long build with constructive OI expansion."
    elif price_chg_24h_pct <= -0.35 and oi_chg_24h_pct >= 1.0:
        quad = "SHORT BUILD"
        note = "Aggressive short positioning rising; high short-squeeze potential if spot bids absorb."
    elif price_chg_24h_pct <= -0.35 and oi_chg_24h_pct <= -1.0:
        quad = "LONG DELEVERAGING"
        note = "Long liquidation flush / forced deleveraging active; reset risk clearing."
    elif price_chg_24h_pct >= 0.35 and oi_chg_24h_pct <= -1.0:
        quad = "SHORT COVERING"
        note = "Upside driven mainly by short closures rather than fresh spot/perp demand."
    else:
        quad = "NEUTRAL POSITIONING"
        note = "Balanced leverage; no extreme OI-funding crowding anomaly."

    return {
        "quadrant": quad,
        "note": note,
        "funding_z": round(float(funding_z), 2),
        "oi_chg_24h_pct": round(float(oi_chg_24h_pct), 2),
    }


def compute_uncertainty_regime(
    entropy: float,
    gk_vol_pct: float,
    kalman_z: float,
    funding_pct: float,
) -> dict[str, Any]:
    chop = max(0.0, min(1.0, entropy))
    vol_stress = math.tanh(max(gk_vol_pct, 0.0) / 80.0)
    clarity = math.tanh(abs(kalman_z) / 2.2)
    score = int(round(max(0.0, min(100.0, (0.58 * chop + 0.42 * vol_stress - 0.28 * clarity) * 100.0))))

    if abs(kalman_z) >= 2.2 and gk_vol_pct >= 55.0:
        label = "SHOCK / BREAKOUT"
        note = "Structural impulse detected; inspect pinned chart markers & derivatives positioning."
    elif score >= 62:
        label = "HIGH UNCERTAINTY"
        note = "High return entropy & whipsaw chop on BTC; monitor OI/funding divergence & altcoin alpha."
    elif abs(kalman_z) >= 1.2 and entropy <= 0.78:
        label = "TREND EXPANSION"
        note = "Directional structure active with lower chop; follow confirmed volume flow."
    else:
        label = "BALANCED RANGE"
        note = "Contained volatility; wait for a verified news shock or 1H candle breakout."

    if abs(funding_pct) >= 0.03:
        note += " Crowded perp positioning."

    return {
        "uncertainty_score": score,
        "regime_label": label,
        "regime_note": note,
        "entropy": round(entropy, 3),
        "gk_vol_pct": round(gk_vol_pct, 2),
        "kalman_z": round(kalman_z, 3),
    }


def is_spam_or_low_signal_news(title: str, summary: str = "") -> bool:
    blob = f"{title} {summary}".lower()
    return any(re.search(pat, blob) for pat in SPAM_CLICKBAIT_PATTERNS)


def classify_news_catalyst(text: str) -> tuple[str, float]:
    low = text.lower()
    if any(k in low for k in ("fomc", "federal reserve", "powell", "cpi", "ppi", "inflation", "nfp", "rate cut", "rate hike", "tariff", "treasury")):
        return "MACRO / FED", 1.9
    if any(k in low for k in ("etf", "ibit", "fbtc", "blackrock", "fidelity", "inflow", "outflow", "microstrategy", "saylor", "metaplanet", "reserve")):
        return "ETF / INSTITUTIONS", 1.8
    if any(k in low for k in ("sec", "cftc", "lawsuit", "court", "doj", "regulation", "approved", "approval", "ban")):
        return "REGULATION", 1.4
    if any(k in low for k in ("hack", "exploit", "stolen", "drain", "halt", "outage", "bankrupt", "seize")):
        return "SECURITY / EXCH", 2.0
    if any(k in low for k in ("liquidation", "open interest", "short squeeze", "long squeeze", "whale", "dormant")):
        return "FLOW / DERIVS", 1.3
    return "ECOSYSTEM", 0.0


def detect_target_coin(text: str, forced_coin: str = "") -> str:
    if forced_coin in WATCHLIST:
        return forced_coin
    low = text.lower()
    best_coin = ""
    best_pos = 10**9
    for coin, kws in PRIMARY_COIN_KEYWORDS.items():
        for kw in kws:
            m = re.search(rf"\b{re.escape(kw)}\b", low)
            if m and m.start() < best_pos:
                best_pos = m.start()
                best_coin = coin
    if best_coin:
        return best_coin
    for mkw in MACRO_BTC_KEYWORDS:
        if re.search(rf"\b{re.escape(mkw)}\b", low):
            return "BTC"
    return ""


def compute_clean_polarity(text: str) -> float:
    """Word-boundary sentiment polarity preventing substring collisions ('hardware'!='war', 'bank'!='ban')."""
    low = text.lower()
    pos_hits = 0
    neg_hits = 0
    if re.search(r"\bshort liquidations?\b", low):
        pos_hits += 2
        low = re.sub(r"\bshort liquidations?\b", " ", low)
    if re.search(r"\blong liquidations?\b", low):
        neg_hits += 2
        low = re.sub(r"\blong liquidations?\b", " ", low)

    for w in BULLISH_TERMS:
        if w != "short liquidation" and re.search(rf"\b{re.escape(w)}\b", low):
            pos_hits += 1
    for w in BEARISH_TERMS:
        if w != "long liquidation" and re.search(rf"\b{re.escape(w)}\b", low):
            neg_hits += 1
    tot = pos_hits + neg_hits
    return 0.0 if tot == 0 else float(np.clip((pos_hits - neg_hits) / float(tot), -1.0, 1.0))


def estimate_effective_transfer_btc(outputs_sats: list[int]) -> float:
    """Peels probable large self-change output in 2-output Bitcoin UTXO transactions."""
    valid = sorted(v for v in outputs_sats if v > 0)
    if not valid:
        return 0.0
    if len(valid) == 2 and valid[1] >= 4 * valid[0]:
        return valid[0] / 1e8
    return sum(valid) / 1e8


def extract_best_image(node: ET.Element, raw_html_desc: str) -> str:
    for el in node.iter():
        tag_low = el.tag.lower()
        if tag_low.endswith(("content", "thumbnail", "enclosure")):
            url = (el.attrib.get("url") or "").strip()
            if url.startswith("https://") and not any(bad in url.lower() for bad in (".mp4", ".mp3", "1x1", "pixel", "avatar")):
                return url
    match = re.search(r"<img[^>]+src=[\x22\x27](https://[^\x22\x27]+)[\x22\x27]", raw_html_desc, flags=re.IGNORECASE)
    if match:
        cand = match.group(1).strip()
        if not any(bad in cand.lower() for bad in ("1x1", "pixel", "feedburner", "gravatar")):
            return cand
    return ""


@dataclass(frozen=True)
class NewsEvent:
    id: str
    coin: str
    section: str
    source: str
    title: str
    summary: str
    image_url: str
    url: str
    timestamp: int
    newsroom_count: int
    impact_score: int
    verification_badge: str
    bias_label: str
    catalyst_tag: str
    chart_impacted: bool
    impact_bar_time: int
    impact_pct: float
    impact_sar: float
    impact_vol_mult: float
    impact_label: str


class CausalNewsImpactEngine:
    def __init__(self, corroboration_window_sec: int = 3600) -> None:
        self.window_sec = corroboration_window_sec
        self._history: list[tuple[int, str, frozenset[str]]] = []

    @staticmethod
    def _tokenize(text: str) -> frozenset[str]:
        words = re.findall(r"[a-z0-9]{4,}", text.lower())
        stop = {"bitcoin", "crypto", "market", "price", "after", "with", "from", "that", "this", "what", "will"}
        return frozenset(w for w in words if w not in stop)

    def score_news(
        self,
        *,
        coin: str,
        source: str,
        title: str,
        summary: str,
        image_url: str,
        url: str,
        timestamp: int,
        coin_bars: list[dict[str, Any]],
    ) -> NewsEvent:
        tokens = self._tokenize(f"{title} {summary}")
        self._history = [h for h in self._history if h[0] <= timestamp and (timestamp - h[0]) <= self.window_sec]

        corrob: set[str] = set()
        if tokens:
            for past_ts, past_src, past_tok in self._history:
                if past_src.lower() == source.lower() or past_ts > timestamp:
                    continue
                if len(tokens & past_tok) / (len(tokens | past_tok) + EPS) >= 0.25:
                    corrob.add(past_src.lower())
        self._history.append((timestamp, source, tokens))

        newsrooms = 1 + len(corrob)
        badge = f"Confirmed · {newsrooms} newsrooms" if newsrooms >= 2 else "Single source"

        chart_impacted = False
        impact_bar_time = 0
        impact_pct = 0.0
        impact_sar = 0.0
        impact_vol_mult = 1.0
        impact_label = "Normal bar"

        if coin_bars:
            bar_idx = -1
            for idx, b in enumerate(coin_bars):
                bt = int(b["time"])
                if bt <= timestamp < bt + 3600:
                    bar_idx = idx
                    break
            if bar_idx == -1 and timestamp >= int(coin_bars[-1]["time"]):
                bar_idx = len(coin_bars) - 1

            if bar_idx >= 0:
                b = coin_bars[bar_idx]
                impact_bar_time = int(b["time"])
                o_px = max(float(b["open"]), 1e-8)
                c_px = float(b["close"])
                impact_pct = ((c_px - o_px) / o_px) * 100.0
                impact_sar = float(b.get("sar", 0.0))
                impact_vol_mult = float(b.get("vol_mult", 1.0))

                if abs(impact_sar) >= 1.35 or impact_vol_mult >= 1.85:
                    chart_impacted = True
                    impact_label = f"{impact_pct:+.2f}% · {impact_vol_mult:.1f}x Vol ({impact_sar:+.1f}σ)"
                else:
                    impact_label = f"{impact_pct:+.2f}% · {impact_vol_mult:.1f}x Vol"

        pol = compute_clean_polarity(f"{title} {summary}")
        cat_tag, cat_bonus = classify_news_catalyst(f"{title} {summary}")
        src_bonus = 0.9 if source.lower().strip() in TIER1_SOURCES else 0.0
        quant_bonus = 0.7 if re.search(r"(\$\d+|\d+(\.\d+)?%|\d+\s*(bps|btc|million|billion))", f"{title} {summary}".lower()) else 0.0

        base_quality = 2.6 + 1.8 * abs(pol) + cat_bonus + src_bonus + quant_bonus + 1.2 * min(newsrooms - 1, 3)
        if chart_impacted and base_quality < 4.6:
            chart_impacted = False

        if abs(pol) < 0.05 and chart_impacted:
            bias = "BULLISH" if impact_sar > 0 else "BEARISH"
        else:
            bias = "BULLISH" if pol >= 0.15 else ("BEARISH" if pol <= -0.15 else "NEUTRAL")
        imp_score = int(max(1, min(10, round(base_quality + (1.4 if chart_impacted else 0.0)))))

        section = "BTC_NEWS" if coin == "BTC" else "ALT_NEWS"
        safe_img = image_url if image_url.startswith("https://") else IMG_FALLBACKS["BTC" if coin == "BTC" else "ALT"]
        evt_id = hashlib.sha1(f"{coin}:{title[:75]}".encode("utf-8")).hexdigest()[:12]

        return NewsEvent(
            id=evt_id,
            coin=coin,
            section=section,
            source=source,
            title=title,
            summary=summary,
            image_url=safe_img,
            url=url,
            timestamp=timestamp,
            newsroom_count=newsrooms,
            impact_score=imp_score,
            verification_badge=badge,
            bias_label=bias,
            catalyst_tag=cat_tag,
            chart_impacted=chart_impacted,
            impact_bar_time=impact_bar_time,
            impact_pct=round(impact_pct, 2),
            impact_sar=round(impact_sar, 2),
            impact_vol_mult=round(impact_vol_mult, 2),
            impact_label=impact_label,
        )


async def fetch_json(session: Any, url: str, timeout: float = 10.0, method: str = "GET", payload: Any = None) -> Any:
    headers = {"User-Agent": "Mozilla/5.0 Crypto-Impact-Desk-v2/2.0", "Content-Type": "application/json"}
    t_cfg = aiohttp.ClientTimeout(total=timeout)
    if method == "POST":
        async with session.post(url, json=payload, headers=headers, timeout=t_cfg) as r:
            r.raise_for_status()
            return await r.json()
    async with session.get(url, headers=headers, timeout=t_cfg) as r:
        r.raise_for_status()
        return await r.json()


async def fetch_text(session: Any, url: str, timeout: float = 10.0) -> str:
    async with session.get(url, headers={"User-Agent": "Mozilla/5.0 Crypto-Impact-Desk-v2/2.0"}, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
        r.raise_for_status()
        return await r.text()


def enrich_bars(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not bars:
        return bars
    ts = np.array([b["time"] for b in bars], dtype=np.float64)
    op = np.array([b["open"] for b in bars], dtype=np.float64)
    hi = np.array([b["high"] for b in bars], dtype=np.float64)
    lo = np.array([b["low"] for b in bars], dtype=np.float64)
    cl = np.array([b["close"] for b in bars], dtype=np.float64)
    vo = np.array([b["volume"] for b in bars], dtype=np.float64)

    fair, _, kz = run_kalman_filter_ohlc(ts, cl)
    sar, vm, _ = compute_causal_event_impact_arrays(op, hi, lo, cl, vo, window=24)
    rsi = compute_causal_wilder_rsi(cl, period=14)

    has_tb = any("taker_buy_vol" in b for b in bars)
    if has_tb:
        tb = np.array([b.get("taker_buy_vol", b["volume"] * 0.5) for b in bars], dtype=np.float64)
        delta, cvd = compute_causal_cvd_from_taker_buy(vo, tb)
    else:
        delta = np.zeros(len(bars), dtype=np.float64)
        cvd = np.zeros(len(bars), dtype=np.float64)

    for i, b in enumerate(bars):
        b["kalman"] = round(float(fair[i]), 4)
        b["kf_z"] = round(float(kz[i]), 3)
        b["sar"] = round(float(sar[i]), 3)
        b["vol_mult"] = round(float(vm[i]), 2)
        b["rsi"] = round(float(rsi[i]), 2)
        if has_tb:
            b["delta"] = round(float(delta[i]), 3)
            b["cvd"] = round(float(cvd[i]), 3)
    return bars


async def fetch_coin_1h_bars(session: Any, coin: str) -> list[dict[str, Any]]:
    bars: list[dict[str, Any]] = []
    try:
        bv = await fetch_json(session, f"https://data-api.binance.vision/api/v3/klines?symbol={coin}USDT&interval=1h&limit=300")
        for row in bv:
            bars.append({
                "time": int(row[0] // 1000),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
                "taker_buy_vol": float(row[9]),
            })
    except Exception:
        try:
            cb = await fetch_json(session, f"https://api.exchange.coinbase.com/products/{coin}-USD/candles?granularity=3600")
            for row in reversed(cb[:300]):
                bars.append({
                    "time": int(row[0]),
                    "low": float(row[1]),
                    "high": float(row[2]),
                    "open": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                })
        except Exception:
            pass
    return enrich_bars(bars)


async def fetch_multi_venue_btc_intelligence(session: Any, binance_spot_bars: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Collects Binance-specific, Multi-Exchange Aggregated ('ALL'), and Coinbase price comparison
    datasets for the 3 top tabs and numbered panels 1..5.
    """
    spot_px_fallback = binance_spot_bars[-1]["close"] if binance_spot_bars else 0.0

    # 1. Binance Spot & USD-M Futures exact data
    bin_perp_bars: list[dict[str, Any]] = []
    bin_oi_series: list[dict[str, Any]] = []
    bin_fund_series: list[dict[str, Any]] = []
    bin_mark_px = spot_px_fallback
    bin_index_px = spot_px_fallback
    bin_cur_fund = 0.01
    bin_cur_oi_usd = 0.0
    bin_cur_oi_btc = 0.0

    try:
        fk = await fetch_json(session, "https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h&limit=300")
        for row in fk:
            bin_perp_bars.append({
                "time": int(row[0] // 1000),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
                "taker_buy_vol": float(row[9]),
            })
        bin_perp_bars = enrich_bars(bin_perp_bars)
    except Exception:
        pass

    try:
        foi = await fetch_json(session, "https://fapi.binance.com/futures/data/openInterestHist?symbol=BTCUSDT&period=1h&limit=168")
        for row in foi:
            bin_oi_series.append({
                "time": int(row["timestamp"]) // 1000,
                "oi_btc": round(float(row["sumOpenInterest"]), 2),
                "oi_usd": round(float(row["sumOpenInterestValue"]), 0),
            })
        if bin_oi_series:
            bin_cur_oi_usd = bin_oi_series[-1]["oi_usd"]
            bin_cur_oi_btc = bin_oi_series[-1]["oi_btc"]
    except Exception:
        pass

    try:
        pi = await fetch_json(session, "https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT")
        bin_mark_px = float(pi.get("markPrice", bin_mark_px))
        bin_index_px = float(pi.get("indexPrice", bin_index_px))
        bin_cur_fund = float(pi.get("lastFundingRate", 0.0001)) * 100.0
    except Exception:
        pass

    try:
        ff = await fetch_json(session, "https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT&limit=48")
        for row in ff:
            bin_fund_series.append({
                "time": int(row["fundingTime"]) // 1000,
                "value": round(float(row["fundingRate"]) * 100.0, 5),
            })
        if bin_fund_series and bin_cur_fund == 0.01:
            bin_cur_fund = bin_fund_series[-1]["value"]
    except Exception:
        pass

    # 2. Coinbase BTC-USD candles & ticker
    cb_bars: list[dict[str, Any]] = []
    cb_price = 0.0
    cb_chg_24h = 0.0
    try:
        cbr = await fetch_json(session, "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600")
        for row in reversed(cbr[:300]):
            cb_bars.append({
                "time": int(row[0]),
                "low": float(row[1]),
                "high": float(row[2]),
                "open": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            })
        cb_bars = enrich_bars(cb_bars)
        if cb_bars:
            cb_price = cb_bars[-1]["close"]
            ref_o = cb_bars[max(0, len(cb_bars) - 24)]["open"]
            cb_chg_24h = ((cb_price - ref_o) / max(ref_o, 1e-8)) * 100.0
    except Exception:
        pass

    # 3. Bybit Spot, Perp, OI & Funding
    bybit_spot_px, bybit_perp_px, bybit_oi_usd, bybit_fund_pct = 0.0, 0.0, 0.0, 0.0
    bybit_oi_series: list[dict[str, Any]] = []
    bybit_fund_series: list[dict[str, Any]] = []
    try:
        btk = await fetch_json(session, "https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT")
        lst = (btk.get("result") or {}).get("list") or []
        if lst:
            bybit_perp_px = float(lst[0].get("lastPrice", 0.0))
            bybit_oi_usd = float(lst[0].get("openInterestValue", 0.0))
            bybit_fund_pct = float(lst[0].get("fundingRate", 0.0)) * 100.0
    except Exception:
        pass
    try:
        bst = await fetch_json(session, "https://api.bybit.com/v5/market/tickers?category=spot&symbol=BTCUSDT")
        lst = (bst.get("result") or {}).get("list") or []
        if lst:
            bybit_spot_px = float(lst[0].get("lastPrice", 0.0))
    except Exception:
        pass
    try:
        boi = await fetch_json(session, "https://api.bybit.com/v5/market/open-interest?category=linear&symbol=BTCUSDT&intervalTime=1h&limit=168")
        px_map = {b["time"]: b["close"] for b in (binance_spot_bars or cb_bars)}
        ref_px = bybit_perp_px or spot_px_fallback or cb_price or 1.0
        for row in reversed((boi.get("result") or {}).get("list") or []):
            t_s = int(row["timestamp"]) // 1000
            oi_b = float(row["openInterest"])
            bybit_oi_series.append({"time": t_s, "oi_btc": round(oi_b, 2), "oi_usd": round(oi_b * px_map.get(t_s, ref_px), 0)})
    except Exception:
        pass
    try:
        bf = await fetch_json(session, "https://api.bybit.com/v5/market/funding/history?category=linear&symbol=BTCUSDT&limit=48")
        for row in reversed((bf.get("result") or {}).get("list") or []):
            bybit_fund_series.append({"time": int(row["fundingRateTimestamp"]) // 1000, "value": round(float(row["fundingRate"]) * 100.0, 5)})
    except Exception:
        pass

    # 4. OKX Spot, Swap, OI History, Funding History & Taker Volume (Spot & Contracts)
    okx_spot_px, okx_perp_px, okx_oi_usd, okx_fund_pct = 0.0, 0.0, 0.0, 0.0
    okx_oi_series: list[dict[str, Any]] = []
    okx_fund_series: list[dict[str, Any]] = []
    okx_spot_delta: dict[int, float] = {}
    okx_perp_delta: dict[int, float] = {}
    try:
        ot1 = await fetch_json(session, "https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT")
        if ot1.get("data"):
            okx_spot_px = float(ot1["data"][0].get("last", 0.0))
        ot2 = await fetch_json(session, "https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT-SWAP")
        if ot2.get("data"):
            okx_perp_px = float(ot2["data"][0].get("last", 0.0))
    except Exception:
        pass
    try:
        ooi = await fetch_json(session, "https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-history?instId=BTC-USDT-SWAP&period=1H&limit=168")
        for row in reversed(ooi.get("data") or []):
            # OKX schema: [ts, oi_contracts, oiCcy_btc, oiUsd]
            okx_oi_series.append({
                "time": int(row[0]) // 1000,
                "oi_btc": round(float(row[2]), 2),
                "oi_usd": round(float(row[3]), 0),
            })
        if okx_oi_series:
            okx_oi_usd = okx_oi_series[-1]["oi_usd"]
    except Exception:
        pass
    try:
        ofh = await fetch_json(session, "https://www.okx.com/api/v5/public/funding-rate-history?instId=BTC-USDT-SWAP&limit=48")
        for row in reversed(ofh.get("data") or []):
            okx_fund_series.append({
                "time": int(row["fundingTime"]) // 1000,
                "value": round(float(row["fundingRate"]) * 100.0, 5),
            })
        if okx_fund_series:
            okx_fund_pct = okx_fund_series[-1]["value"]
    except Exception:
        pass
    try:
        # OKX Rubik taker-volume schema: [ts, sellVol, buyVol] (sell first, buy second!)
        otv_s = await fetch_json(session, "https://www.okx.com/api/v5/rubik/stat/taker-volume?ccy=BTC&instType=SPOT&period=1H")
        for row in otv_s.get("data") or []:
            okx_spot_delta[int(row[0]) // 1000] = float(row[2]) - float(row[1])
        otv_p = await fetch_json(session, "https://www.okx.com/api/v5/rubik/stat/taker-volume?ccy=BTC&instType=CONTRACTS&period=1H")
        for row in otv_p.get("data") or []:
            okx_perp_delta[int(row[0]) // 1000] = float(row[2]) - float(row[1])
    except Exception:
        pass

    # 5. Bitget, Kraken, Hyperliquid, Deribit live snapshots
    bitget_perp_px, bitget_oi_usd, bitget_fund_pct = 0.0, 0.0, 0.0
    try:
        bgt = await fetch_json(session, "https://api.bitget.com/api/v2/mix/market/ticker?productType=USDT-FUTURES&symbol=BTCUSDT")
        d = (bgt.get("data") or [{}])[0] if isinstance(bgt.get("data"), list) else (bgt.get("data") or {})
        bitget_perp_px = float(d.get("lastPr", 0.0))
        bitget_fund_pct = float(d.get("fundingRate", 0.0)) * 100.0
        hold_btc = float(d.get("holdingAmount", 0.0))
        bitget_oi_usd = hold_btc * bitget_perp_px
    except Exception:
        pass

    kraken_spot_px, kraken_perp_px, kraken_oi_usd, kraken_fund_8h_pct = 0.0, 0.0, 0.0, 0.0
    try:
        ks = await fetch_json(session, "https://api.kraken.com/0/public/Ticker?pair=XBTUSD")
        res = ks.get("result") or {}
        for k_val in res.values():
            kraken_spot_px = float(k_val["c"][0])
            break
    except Exception:
        pass
    try:
        kf = await fetch_json(session, "https://futures.kraken.com/derivatives/api/v3/tickers")
        for tk in kf.get("tickers", []):
            if tk.get("symbol") == "PF_XBTUSD":
                kraken_perp_px = float(tk.get("markPrice", 0.0))
                kraken_oi_usd = float(tk.get("openInterest", 0.0)) * kraken_perp_px
                # Kraken PF_XBTUSD reports hourly relative funding rate; normalize to 8h pct
                raw_fr = float(tk.get("fundingRate", 0.0))
                kraken_fund_8h_pct = (raw_fr / max(kraken_perp_px, 1.0) if abs(raw_fr) > 0.05 else raw_fr) * 100.0 * 8.0
                break
    except Exception:
        pass

    hl_perp_px, hl_oi_usd, hl_fund_8h_pct = 0.0, 0.0, 0.0
    try:
        hl = await fetch_json(session, "https://api.hyperliquid.xyz/info", method="POST", payload={"type": "metaAndAssetCtxs"})
        if isinstance(hl, list) and len(hl) >= 2:
            uni = hl[0].get("universe", [])
            ctxs = hl[1]
            for u, c in zip(uni, ctxs):
                if u.get("name") == "BTC":
                    hl_perp_px = float(c.get("markPx", 0.0))
                    hl_oi_usd = float(c.get("openInterest", 0.0)) * hl_perp_px
                    # Hyperliquid funding is hourly -> * 8 for 8H comparison
                    hl_fund_8h_pct = float(c.get("funding", 0.0)) * 100.0 * 8.0
                    break
    except Exception:
        pass

    deribit_perp_px, deribit_oi_usd, deribit_fund_8h_pct, iv_pct = 0.0, 0.0, 0.0, 0.0
    try:
        dt = await fetch_json(session, "https://www.deribit.com/api/v2/public/ticker?instrument_name=BTC-PERPETUAL")
        r = dt.get("result") or {}
        deribit_perp_px = float(r.get("last_price") or r.get("mark_price") or 0.0)
        deribit_oi_usd = float(r.get("open_interest") or 0.0)  # Deribit BTC-PERPETUAL OI is already USD notional
        deribit_fund_8h_pct = float(r.get("funding_8h") or 0.0) * 100.0
    except Exception:
        pass
    try:
        vi = await fetch_json(session, "https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&resolution=1D")
        rows = (vi.get("result") or {}).get("data") or []
        if rows:
            iv_pct = float(rows[-1][4])
    except Exception:
        pass

    # Assemble Tab 1: BINANCE
    bin_spot_cvd = [{"time": b["time"], "value": b.get("cvd", 0.0)} for b in binance_spot_bars]
    bin_perp_cvd = [{"time": b["time"], "value": b.get("cvd", 0.0)} for b in bin_perp_bars]
    bin_rsi_series = [{"time": b["time"], "value": b.get("rsi", 50.0)} for b in (bin_perp_bars or binance_spot_bars)]
    bin_oi_chg24 = 0.0
    if len(bin_oi_series) >= 24 and bin_oi_series[-24]["oi_usd"] > 0:
        bin_oi_chg24 = ((bin_oi_series[-1]["oi_usd"] - bin_oi_series[-24]["oi_usd"]) / bin_oi_series[-24]["oi_usd"]) * 100.0
    bin_fz = 0.0
    if len(bin_fund_series) >= 5:
        bin_fz = float(compute_causal_rolling_zscore(np.array([x["value"] for x in bin_fund_series], dtype=np.float64), 24)[-1])
    bin_basis_bps = ((bin_mark_px - bin_index_px) / max(bin_index_px, 1.0)) * 1e4 if bin_index_px > 0 else 0.0
    bin_liqs = compute_unswept_liquidation_levels(bin_perp_bars or binance_spot_bars, bin_cur_oi_usd, mmr=0.004)

    tab_binance = {
        "oi_series": bin_oi_series,
        "oi_usd": round(bin_cur_oi_usd, 0),
        "oi_btc": round(bin_cur_oi_btc, 2),
        "oi_chg_24h_pct": round(bin_oi_chg24, 2),
        "funding_series": bin_fund_series,
        "funding_rate_pct": round(bin_cur_fund, 5),
        "funding_apr_pct": round(bin_cur_fund * 3.0 * 365.0, 2),
        "funding_z": round(bin_fz, 2),
        "mark_price": round(bin_mark_px, 2),
        "index_price": round(bin_index_px, 2),
        "basis_bps": round(bin_basis_bps, 2),
        "spot_cvd_series": bin_spot_cvd,
        "perp_cvd_series": bin_perp_cvd,
        "liquidation_levels": bin_liqs,
        "rsi_series": bin_rsi_series,
        "rsi_14": bin_rsi_series[-1]["value"] if bin_rsi_series else 50.0,
    }

    # Assemble Tab 2: ALL EXCHANGES (Causal forward-fill alignment across venues)
    all_times = sorted({x["time"] for s in (bin_oi_series, bybit_oi_series, okx_oi_series) for x in s})
    maps_oi = [
        {x["time"]: x["oi_usd"] for x in s}
        for s in (bin_oi_series, bybit_oi_series, okx_oi_series)
        if s
    ]
    extra_live_oi = bitget_oi_usd + hl_oi_usd + deribit_oi_usd + kraken_oi_usd
    agg_oi_series: list[dict[str, Any]] = []
    last_vals = [0.0] * len(maps_oi)
    for t_s in all_times[-72:]:
        tot = 0.0
        for idx_m, mp in enumerate(maps_oi):
            if t_s in mp:
                last_vals[idx_m] = mp[t_s]
            tot += last_vals[idx_m]
        if tot > 0:
            agg_oi_series.append({"time": t_s, "oi_usd": round(tot + extra_live_oi, 0)})

    venue_oi_Pairs = [
        ("Binance", bin_cur_oi_usd, bin_cur_fund),
        ("Bybit", bybit_oi_usd or (bybit_oi_series[-1]["oi_usd"] if bybit_oi_series else 0.0), bybit_fund_pct),
        ("OKX", okx_oi_usd, okx_fund_pct),
        ("Bitget", bitget_oi_usd, bitget_fund_pct),
        ("Hyperliquid", hl_oi_usd, hl_fund_8h_pct),
        ("Deribit", deribit_oi_usd, deribit_fund_8h_pct),
        ("Kraken", kraken_oi_usd, kraken_fund_8h_pct),
    ]
    live_oi_total = sum(v[1] for v in venue_oi_Pairs if v[1] > 0)
    weighted_fund = (
        sum(v[1] * v[2] for v in venue_oi_Pairs if v[1] > 0) / max(live_oi_total, 1.0)
        if live_oi_total > 0 else bin_cur_fund
    )

    f_times = sorted({x["time"] for s in (bin_fund_series, bybit_fund_series, okx_fund_series) for x in s})
    f_maps = [{x["time"]: x["value"] for x in s} for s in (bin_fund_series, bybit_fund_series, okx_fund_series) if s]
    agg_fund_series: list[dict[str, Any]] = []
    for t_s in f_times[-48:]:
        vals = [mp[t_s] for mp in f_maps if t_s in mp]
        if vals:
            agg_fund_series.append({"time": t_s, "value": round(sum(vals) / len(vals), 5)})

    # Aggregated Spot vs Perp CVD across Binance + OKX
    agg_spot_cvd: list[dict[str, Any]] = []
    run_sc = 0.0
    for b in binance_spot_bars:
        t_s = int(b["time"])
        run_sc += float(b.get("delta", 0.0)) + float(okx_spot_delta.get(t_s, 0.0))
        agg_spot_cvd.append({"time": t_s, "value": round(run_sc, 3)})

    agg_perp_cvd: list[dict[str, Any]] = []
    run_pc = 0.0
    base_perp_iter = bin_perp_bars if bin_perp_bars else binance_spot_bars
    for b in base_perp_iter:
        t_s = int(b["time"])
        run_pc += float(b.get("delta", 0.0)) + float(okx_perp_delta.get(t_s, 0.0))
        agg_perp_cvd.append({"time": t_s, "value": round(run_pc, 3)})

    agg_oi_chg24 = 0.0
    if len(agg_oi_series) >= 24 and agg_oi_series[-24]["oi_usd"] > 0:
        agg_oi_chg24 = ((agg_oi_series[-1]["oi_usd"] - agg_oi_series[-24]["oi_usd"]) / agg_oi_series[-24]["oi_usd"]) * 100.0
    agg_fz = 0.0
    if len(agg_fund_series) >= 5:
        agg_fz = float(compute_causal_rolling_zscore(np.array([x["value"] for x in agg_fund_series], dtype=np.float64), 24)[-1])

    ref_bars_all = binance_spot_bars or cb_bars
    agg_liqs = compute_unswept_liquidation_levels(ref_bars_all, max(live_oi_total, bin_cur_oi_usd), mmr=0.0045)
    agg_rsi_series = [{"time": b["time"], "value": b.get("rsi", 50.0)} for b in ref_bars_all]

    venues_live = [name for name, oi_v, _ in venue_oi_Pairs if oi_v > 0]
    if cb_price > 0 and "Coinbase" not in venues_live:
        venues_live.append("Coinbase")

    tab_all = {
        "venues_live": venues_live,
        "venue_breakdown": [
            {"venue": name, "oi_usd": round(oi_v, 0), "funding_8h_pct": round(fr_v, 5)}
            for name, oi_v, fr_v in venue_oi_Pairs if oi_v > 0
        ],
        "oi_series": agg_oi_series,
        "oi_usd": round(live_oi_total, 0),
        "oi_chg_24h_pct": round(agg_oi_chg24, 2),
        "funding_series": agg_fund_series,
        "funding_rate_pct": round(weighted_fund, 5),
        "funding_apr_pct": round(weighted_fund * 3.0 * 365.0, 2),
        "funding_z": round(agg_fz, 2),
        "mark_iv_pct": round(iv_pct, 2),
        "spot_cvd_series": agg_spot_cvd,
        "perp_cvd_series": agg_perp_cvd,
        "liquidation_levels": agg_liqs,
        "rsi_series": agg_rsi_series,
        "rsi_14": agg_rsi_series[-1]["value"] if agg_rsi_series else 50.0,
    }

    # Assemble Tab 3: COINBASE vs ALL OTHER EXCHANGES PRICES
    bin_spot_px = binance_spot_bars[-1]["close"] if binance_spot_bars else 0.0
    cb_map = {b["time"]: b["close"] for b in cb_bars}
    prem_series: list[dict[str, Any]] = []
    for b in binance_spot_bars:
        t_s = b["time"]
        if t_s in cb_map and b["close"] > 0:
            diff = cb_map[t_s] - b["close"]
            prem_series.append({
                "time": t_s,
                "usd": round(diff, 2),
                "bps": round((diff / b["close"]) * 1e4, 2),
            })

    prem_usd = (cb_price - bin_spot_px) if (cb_price > 0 and bin_spot_px > 0) else 0.0
    prem_bps = ((prem_usd / bin_spot_px) * 1e4) if bin_spot_px > 0 else 0.0

    raw_venues = [
        ("Coinbase", "BTC-USD", "SPOT", cb_price),
        ("Binance Spot", "BTCUSDT", "SPOT", bin_spot_px),
        ("Binance Perp", "BTCUSDT.P", "PERP", bin_mark_px),
        ("Bybit Spot", "BTCUSDT", "SPOT", bybit_spot_px),
        ("Bybit Perp", "BTCUSDT.P", "PERP", bybit_perp_px),
        ("OKX Spot", "BTC-USDT", "SPOT", okx_spot_px),
        ("OKX Swap", "BTC-USDT-SWAP", "PERP", okx_perp_px),
        ("Kraken Spot", "XBT/USD", "SPOT", kraken_spot_px),
        ("Kraken Perp", "PF_XBTUSD", "PERP", kraken_perp_px),
        ("Hyperliquid", "BTC-USD.P", "PERP", hl_perp_px),
        ("Deribit", "BTC-PERPETUAL", "PERP", deribit_perp_px),
        ("Bitget Perp", "BTCUSDT.P", "PERP", bitget_perp_px),
    ]
    exchange_prices = []
    for v_name, sym, m_type, px_v in raw_venues:
        if px_v <= 0:
            continue
        diff_cb = cb_price - px_v if cb_price > 0 else 0.0
        bps_cb = (diff_cb / px_v) * 1e4 if (cb_price > 0 and px_v > 0) else 0.0
        exchange_prices.append({
            "exchange": v_name,
            "symbol": sym,
            "market": m_type,
            "price": round(px_v, 2),
            "cb_diff_usd": round(diff_cb, 2),
            "cb_diff_bps": round(bps_cb, 2),
        })

    tab_coinbase = {
        "coinbase_price": round(cb_price, 2),
        "coinbase_chg_24h_pct": round(cb_chg_24h, 2),
        "premium_usd": round(prem_usd, 2),
        "premium_bps": round(prem_bps, 2),
        "premium_series": prem_series,
        "exchange_prices": exchange_prices,
        "candles_1h": cb_bars,
    }

    return {
        "binance": tab_binance,
        "all": tab_all,
        "coinbase": tab_coinbase,
        "mark_iv_pct": round(iv_pct, 2),
    }


async def fetch_onchain_section(session: Any, btc_px: float) -> dict[str, Any]:
    fees = {"fastestFee": 0, "halfHourFee": 0, "hourFee": 0}
    mempool_stats = {"count": 0, "vsize": 0, "total_fee": 0}
    block_height = 0
    whales: list[dict[str, Any]] = []

    try:
        fees = await fetch_json(session, "https://mempool.space/api/v1/fees/recommended")
    except Exception:
        pass
    try:
        mempool_stats = await fetch_json(session, "https://mempool.space/api/mempool")
    except Exception:
        pass
    try:
        bh_txt = await fetch_text(session, "https://mempool.space/api/blocks/tip/height")
        block_height = int(bh_txt.strip())
    except Exception:
        pass
    try:
        txs = await fetch_json(session, "https://mempool.space/api/mempool/recent")
        now_ts = int(time.time())
        for tx in txs:
            btc_v = float(tx.get("value", 0.0)) / 1e8
            if btc_v >= 15.0:
                txid = str(tx.get("txid", ""))
                fee_sats = int(tx.get("fee", 0))
                vsize = max(int(tx.get("vsize", 1)), 1)
                whales.append({
                    "id": "tx-" + txid[:14],
                    "txid": txid,
                    "btc": round(btc_v, 2),
                    "usd": round(btc_v * max(btc_px, 1.0), 0),
                    "fee_rate": round(fee_sats / vsize, 1),
                    "timestamp": now_ts,
                    "url": f"https://mempool.space/tx/{txid}",
                    "tag": "WHALE TX (RAW UTXO)" if btc_v >= 100.0 else "LARGE TX",
                })
    except Exception:
        pass

    return {
        "block_height": block_height,
        "fast_fee_sat_vb": int(fees.get("fastestFee", 0)),
        "half_hour_fee": int(fees.get("halfHourFee", 0)),
        "hour_fee": int(fees.get("hourFee", 0)),
        "mempool_tx_count": int(mempool_stats.get("count", 0)),
        "mempool_vsize_mb": round(float(mempool_stats.get("vsize", 0)) / 1e6, 2),
        "whale_txs": whales[:16],
    }


async def collect_news(session: Any) -> list[dict[str, Any]]:
    raw_items: list[dict[str, Any]] = []

    async def pull_rss(name: str, url: str) -> None:
        try:
            xml_txt = await fetch_text(session, url)
            root = ET.fromstring(xml_txt)
            for node in root.findall(".//item")[:12]:
                title = html.unescape((node.findtext("title") or "").strip())
                desc_html = (node.findtext("description") or "") + " " + (node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or "")
                img = extract_best_image(node, desc_html)
                summary = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", node.findtext("description") or ""))).strip()[:200]
                link = (node.findtext("link") or "").strip()
                pub = (node.findtext("pubDate") or "").strip()
                if not title or is_spam_or_low_signal_news(title, summary):
                    continue
                coin = detect_target_coin(f"{title} {summary}")
                if not coin:
                    continue
                try:
                    ts = int(parsedate_to_datetime(pub).timestamp())
                except Exception:
                    ts = int(time.time())
                raw_items.append({
                    "coin": coin,
                    "source": name.replace(" BTC", "").replace(" Alts", ""),
                    "title": title,
                    "summary": summary or title,
                    "image_url": img,
                    "url": link,
                    "timestamp": ts,
                })
        except Exception:
            return

    await asyncio.gather(*(pull_rss(n, u) for n, u in RSS_FEEDS.items()))

    for api_cat in ("BTC", "ETH", "SOL", "Altcoin"):
        try:
            cc = await fetch_json(session, f"https://min-api.cryptocompare.com/data/v2/news/?lang=EN&categories={api_cat}")
            for row in cc.get("Data", [])[:14]:
                title = html.unescape(str(row.get("title", "")).strip())
                body = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(row.get("body", ""))))).strip()[:200]
                img = str(row.get("imageurl", "")).strip()
                if not title or is_spam_or_low_signal_news(title, body):
                    continue
                t_coin = detect_target_coin(f"{title} {body}")
                if not t_coin:
                    continue
                raw_items.append({
                    "coin": t_coin,
                    "source": str(row.get("source_info", {}).get("name") or "CryptoCompare"),
                    "title": title,
                    "summary": body or title,
                    "image_url": img,
                    "url": str(row.get("url", "")),
                    "timestamp": int(row.get("published_on", int(time.time()))),
                })
        except Exception:
            continue

    raw_items.sort(key=lambda x: x["timestamp"])
    return raw_items


async def build_snapshot(output_path: Path) -> dict[str, Any]:
    async with aiohttp.ClientSession() as session:
        coin_bars_list = await asyncio.gather(*(fetch_coin_1h_bars(session, c) for c in WATCHLIST))
        coin_bars_map = {c: b for c, b in zip(WATCHLIST, coin_bars_list)}
        btc_bars = coin_bars_map.get("BTC", [])
        btc_spot = btc_bars[-1]["close"] if btc_bars else 0.0

        tabs_data, onchain_data, raw_news = await asyncio.gather(
            fetch_multi_venue_btc_intelligence(session, btc_bars),
            fetch_onchain_section(session, btc_spot),
            collect_news(session),
        )

    btc_closes = np.array([b["close"] for b in btc_bars], dtype=np.float64) if btc_bars else np.zeros(0)
    btc_time_map = {b["time"]: b["close"] for b in btc_bars}

    all_tab = tabs_data["all"]
    bin_tab = tabs_data["binance"]

    if len(btc_bars) >= 10:
        op = np.array([b["open"] for b in btc_bars], dtype=np.float64)
        hi = np.array([b["high"] for b in btc_bars], dtype=np.float64)
        lo = np.array([b["low"] for b in btc_bars], dtype=np.float64)
        _, ann_gk = compute_causal_gk_bar_sigma(op, hi, lo, btc_closes, window=24, tf_minutes=60.0)
        ent_arr = compute_causal_shannon_entropy(btc_closes, window=24)
        btc_regime = compute_uncertainty_regime(
            entropy=float(ent_arr[-1]),
            gk_vol_pct=float(ann_gk[-1]),
            kalman_z=float(btc_bars[-1].get("kf_z", 0.0)),
            funding_pct=all_tab["funding_rate_pct"],
        )
    else:
        btc_regime = compute_uncertainty_regime(0.85, 45.0, 0.0, all_tab["funding_rate_pct"])

    watchlist: dict[str, dict[str, Any]] = {}
    for coin in WATCHLIST:
        bars = coin_bars_map.get(coin, [])
        if len(bars) >= 2:
            px = float(bars[-1]["close"])
            ref24 = float(bars[max(0, len(bars) - 24)]["open"])
            chg24 = ((px - ref24) / max(ref24, 1e-8)) * 100.0
            if coin == "BTC" or len(btc_bars) < 10:
                b_val, a_val = 1.0, 0.0
            else:
                # Timestamp-aligned causal beta & alpha
                aligned_a, aligned_b = [], []
                for b in bars:
                    if b["time"] in btc_time_map:
                        aligned_a.append(float(b["close"]))
                        aligned_b.append(float(btc_time_map[b["time"]]))
                if len(aligned_a) >= 6:
                    ba, aa = compute_causal_rolling_beta_alpha(
                        np.array(aligned_a, dtype=np.float64),
                        np.array(aligned_b, dtype=np.float64),
                        window=24,
                    )
                    b_val, a_val = float(ba[-1]), float(aa[-1])
                else:
                    b_val, a_val = 1.0, 0.0
            watchlist[coin] = {
                "price": round(px, 4 if px < 10 else 2),
                "chg_24h_pct": round(chg24, 2),
                "beta_btc": round(b_val, 2),
                "alpha_24h_pct": round(a_val, 2),
            }
        else:
            watchlist[coin] = {"price": 0.0, "chg_24h_pct": 0.0, "beta_btc": 1.0, "alpha_24h_pct": 0.0}

    pos_regime = classify_derivatives_positioning(
        price_chg_24h_pct=watchlist["BTC"]["chg_24h_pct"],
        oi_chg_24h_pct=all_tab["oi_chg_24h_pct"],
        funding_rate_pct=all_tab["funding_rate_pct"],
        funding_z=all_tab["funding_z"],
    )

    derivatives_compat = {
        "funding_rate_pct": all_tab["funding_rate_pct"],
        "funding_apr_pct": all_tab["funding_apr_pct"],
        "funding_z": all_tab["funding_z"],
        "mark_price": bin_tab["mark_price"],
        "index_price": bin_tab["index_price"],
        "basis_bps": bin_tab["basis_bps"],
        "open_interest_usd": all_tab["oi_usd"],
        "oi_chg_24h_pct": all_tab["oi_chg_24h_pct"],
        "mark_iv_pct": tabs_data["mark_iv_pct"],
        "funding_series": all_tab["funding_series"],
        "oi_series": all_tab["oi_series"],
        "positioning": pos_regime,
    }

    eng = CausalNewsImpactEngine()
    btc_news: list[dict[str, Any]] = []
    alt_news: list[dict[str, Any]] = []
    seen: set[str] = set()

    for item in raw_news:
        evt = eng.score_news(
            coin=item["coin"],
            source=item["source"],
            title=item["title"],
            summary=item["summary"],
            image_url=item["image_url"],
            url=item["url"],
            timestamp=item["timestamp"],
            coin_bars=coin_bars_map.get(item["coin"], btc_bars),
        )
        key = re.sub(r"\W+", "", item["title"].lower())[:68]
        if key in seen:
            continue
        seen.add(key)
        if evt.section == "BTC_NEWS":
            btc_news.append(asdict(evt))
        else:
            alt_news.append(asdict(evt))

    btc_news.sort(key=lambda x: x["timestamp"], reverse=True)
    alt_news.sort(key=lambda x: x["timestamp"], reverse=True)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "btc_regime": btc_regime,
        "tabs": {
            "binance": bin_tab,
            "all": all_tab,
            "coinbase": tabs_data["coinbase"],
        },
        "derivatives": derivatives_compat,
        "onchain": onchain_data,
        "watchlist": watchlist,
        "candles_1h": coin_bars_map,
        "btc_news": btc_news[:40],
        "alt_news": alt_news[:40],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("docs/desk_snapshot.json"))
    args = parser.parse_args()
    snap = asyncio.run(build_snapshot(args.output))
    print(
        f"Synced Venues={len(snap['tabs']['all']['venues_live'])} | "
        f"BTC News={len(snap['btc_news'])} | Alt News={len(snap['alt_news'])}"
    )
