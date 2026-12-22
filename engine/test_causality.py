from __future__ import annotations

import xml.etree.ElementTree as ET
import numpy as np

from impact_desk_engine import (
    CausalNewsImpactEngine,
    classify_derivatives_positioning,
    compute_causal_cvd_from_taker_buy,
    compute_causal_event_impact_arrays,
    compute_causal_gk_bar_sigma,
    compute_causal_rolling_beta_alpha,
    compute_causal_rolling_zscore,
    compute_causal_shannon_entropy,
    compute_causal_wilder_rsi,
    compute_clean_polarity,
    compute_unswept_liquidation_levels,
    classify_news_catalyst,
    detect_target_coin,
    is_spam_or_low_signal_news,
    estimate_effective_transfer_btc,
    extract_best_image,
    run_kalman_filter_ohlc,
)


def test_strict_zero_lookahead_and_multi_venue_math() -> None:
    rng = np.random.default_rng(777)
    n = 200
    cutoff = 115

    ts = np.arange(n, dtype=np.float64) * 3600.0
    btc_rets = rng.normal(0.0, 0.005, size=n)
    eth_rets = 1.25 * btc_rets + rng.normal(0.0003, 0.0035, size=n)

    btc_c = 88_000.0 * np.exp(np.cumsum(btc_rets))
    btc_o = np.roll(btc_c, 1)
    btc_o[0] = 88_000.0
    btc_h = np.maximum(btc_o, btc_c) * (1.0 + rng.uniform(0.001, 0.004, size=n))
    btc_l = np.minimum(btc_o, btc_c) * (1.0 - rng.uniform(0.001, 0.004, size=n))
    btc_v = rng.uniform(900.0, 1600.0, size=n)
    btc_tb = btc_v * rng.uniform(0.35, 0.65, size=n)
    eth_c = 3_200.0 * np.exp(np.cumsum(eth_rets))
    fund_base = rng.normal(0.01, 0.004, size=n)

    # Adversarial future shocks strictly after cutoff
    btc_c_s, btc_o_s, btc_h_s, btc_l_s, btc_v_s, btc_tb_s = (
        btc_c.copy(), btc_o.copy(), btc_h.copy(), btc_l.copy(), btc_v.copy(), btc_tb.copy()
    )
    eth_c_s, fund_s = eth_c.copy(), fund_base.copy()
    btc_c_s[cutoff:] *= 2.8
    btc_o_s[cutoff:] *= 2.8
    btc_h_s[cutoff:] *= 3.2
    btc_l_s[cutoff:] *= 2.2
    btc_v_s[cutoff:] *= 15.0
    btc_tb_s[cutoff:] *= 14.0
    eth_c_s[cutoff:] *= 0.4
    fund_s[cutoff:] = 0.25

    f_a, _, z_a = run_kalman_filter_ohlc(ts, btc_c)
    f_b, _, z_b = run_kalman_filter_ohlc(ts, btc_c_s)
    sb_a, gk_a = compute_causal_gk_bar_sigma(btc_o, btc_h, btc_l, btc_c, window=24, tf_minutes=60.0)
    sb_b, gk_b = compute_causal_gk_bar_sigma(btc_o_s, btc_h_s, btc_l_s, btc_c_s, window=24, tf_minutes=60.0)
    ent_a = compute_causal_shannon_entropy(btc_c, window=24)
    ent_b = compute_causal_shannon_entropy(btc_c_s, window=24)
    b_a, a_a = compute_causal_rolling_beta_alpha(eth_c, btc_c, window=24)
    b_b, a_b = compute_causal_rolling_beta_alpha(eth_c_s, btc_c_s, window=24)
    sar_a, vm_a, vz_a = compute_causal_event_impact_arrays(btc_o, btc_h, btc_l, btc_c, btc_v, window=24)
    sar_b, vm_b, vz_b = compute_causal_event_impact_arrays(btc_o_s, btc_h_s, btc_l_s, btc_c_s, btc_v_s, window=24)
    fz_a = compute_causal_rolling_zscore(fund_base, window=24)
    fz_b = compute_causal_rolling_zscore(fund_s, window=24)
    rsi_a = compute_causal_wilder_rsi(btc_c, period=14)
    rsi_b = compute_causal_wilder_rsi(btc_c_s, period=14)
    d_a, cvd_a = compute_causal_cvd_from_taker_buy(btc_v, btc_tb)
    d_b, cvd_b = compute_causal_cvd_from_taker_buy(btc_v_s, btc_tb_s)

    for arr_a, arr_b in (
        (f_a, f_b), (z_a, z_b), (sb_a, sb_b), (gk_a, gk_b),
        (ent_a, ent_b), (b_a, b_b), (a_a, a_b),
        (sar_a, sar_b), (vm_a, vm_b), (vz_a, vz_b), (fz_a, fz_b),
        (rsi_a, rsi_b), (d_a, d_b), (cvd_a, cvd_b),
    ):
        np.testing.assert_allclose(arr_a[:cutoff], arr_b[:cutoff], rtol=0.0, atol=0.0)

    # Verify RSI bounds and Wilder properties
    assert np.all((rsi_a >= 0.0) & (rsi_a <= 100.0))

    # Verify exact CVD algebra: Delta = 2*V_buy - V_total
    np.testing.assert_allclose(d_a, 2.0 * btc_tb - btc_v, rtol=1e-12, atol=1e-12)

    # Verify timeframe-aware GK volatility scaling (15m vs 60m -> 2.0x factor)
    _, gk_15m = compute_causal_gk_bar_sigma(btc_o, btc_h, btc_l, btc_c, window=24, tf_minutes=15.0)
    np.testing.assert_allclose(gk_15m, gk_a * 2.0, rtol=1e-12, atol=1e-12)

    # Verify unswept liquidation pool estimator
    bars_prefix = [
        {"time": int(ts[i]), "open": float(btc_o[i]), "high": float(btc_h[i]), "low": float(btc_l[i]), "close": float(btc_c[i]), "volume": float(btc_v[i])}
        for i in range(cutoff)
    ]
    liq_map = compute_unswept_liquidation_levels(bars_prefix, total_oi_usd=8_500_000_000.0, mmr=0.004)
    spot_now = bars_prefix[-1]["close"]
    assert all(x["price"] > spot_now for x in liq_map["shorts_above"])
    assert all(x["price"] < spot_now for x in liq_map["longs_below"])

    # Verify clean word-boundary sentiment & target coin routing
    assert compute_clean_polarity("New hardware wallet reward program at major bank") == 0.0
    assert compute_clean_polarity("Massive short liquidation triggers rally") > 0.0
    assert detect_target_coin("SEC delays Solana ETF decision") == "SOL"
    assert detect_target_coin("Bitcoin dips ahead of FOMC meeting") == "BTC"
    assert detect_target_coin("Federal Reserve signals 25 bps rate cut after CPI") == "BTC"
    assert detect_target_coin("Celebrity launches random sneakers collection") == ""
    assert is_spam_or_low_signal_news("Top 5 altcoins to buy now - Sponsored presale") is True
    assert is_spam_or_low_signal_news("BlackRock IBIT logs $510M Bitcoin ETF inflow") is False
    assert classify_news_catalyst("BlackRock IBIT logs $510M inflow")[0] == "ETF / INSTITUTIONS"
    assert estimate_effective_transfer_btc([10_000_000, 20_000_000_000]) == 0.1

    q_short = classify_derivatives_positioning(-2.5, 4.2, -0.015, -1.8)
    assert q_short["quadrant"] == "SHORT BUILD"
    node = ET.fromstring("<item><title>Test</title></item>")
    assert extract_best_image(node, '<img src="https://decrypt.co/pic.jpg">') == "https://decrypt.co/pic.jpg"

    print("PASS: All 14 causal arrays, RSI-14, Taker CVD, Unswept Liquidation Levels & NLP filters verified.")


if __name__ == "__main__":
    test_strict_zero_lookahead_and_multi_venue_math()
