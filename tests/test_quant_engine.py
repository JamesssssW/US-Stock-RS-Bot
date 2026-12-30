"""Unit tests for US-Stock-RS-Bot P0 fixes, P1 Scheme C quant factors, and P2 fundamentals/risk controls."""

from datetime import date
import numpy as np
import pandas as pd
import pytest

from main import should_save_history
from screener.factors import (
    classify_style_tag,
    compute_internal_breadth,
    compute_intraday_vol_progress,
    compute_scheme_c_rs,
    count_ibd_distribution_days,
    get_regime_rs_weights,
    winsorize_zscore,
)
from screener.fundamentals import count_trading_days_between, score_fundamentals
from screener.performance import calc_recent_buy_performance, save_current_history
from screener.risk import build_exit_alerts, compute_hybrid_stop, select_diversified_top_buy
from screener.thematic import annotate_second_order_beneficiaries, detect_hot_themes


def _make_price_df(n_days=280, seed=42):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-10-01", periods=n_days)
    spy_r = rng.normal(0.0004, 0.008, n_days)
    spy = 500.0 * np.cumprod(1.0 + spy_r)

    # 1. SEPA high-beta winner: strong momentum + moderate/higher vol
    sepa_r = 1.4 * spy_r + 0.0022 + rng.normal(0.0, 0.018, n_days)
    sepa = 100.0 * np.cumprod(1.0 + sepa_r)

    # 2. High-Sharpe smooth compounder: lower vol, very consistent positive drift
    smooth_r = 0.6 * spy_r + 0.0014 + rng.normal(0.0, 0.004, n_days)
    smooth = 100.0 * np.cumprod(1.0 + smooth_r)

    # 3. Mild loser (low vol, down mildly)
    mild_loser_r = 0.5 * spy_r - 0.0004 + rng.normal(0.0, 0.006, n_days)
    mild_loser = 100.0 * np.cumprod(1.0 + mild_loser_r)

    # 4. High-vol crasher (down heavily with huge vol -> must NOT beat mild_loser!)
    bad_loser_r = 1.5 * spy_r - 0.0025 + rng.normal(0.0, 0.035, n_days)
    bad_loser = 100.0 * np.cumprod(1.0 + bad_loser_r)

    # 5. Young IPO stock (only last 110 trading days)
    ipo = np.full(n_days, np.nan)
    ipo_r = 1.1 * spy_r[-110:] + 0.0025 + rng.normal(0.0, 0.015, 110)
    ipo[-110:] = 50.0 * np.cumprod(1.0 + ipo_r)

    # Additional background stocks for realistic cross-section
    data = {
        "SPY": spy,
        "SEPA": sepa,
        "SMOOTH": smooth,
        "MILD_LOSE": mild_loser,
        "BAD_LOSE": bad_loser,
        "YOUNG_IPO": ipo,
    }
    for k in range(20):
        r_bg = rng.normal(0.0003, 0.014, n_days)
        data[f"BG{k}"] = 80.0 * np.cumprod(1.0 + r_bg)

    return pd.DataFrame(data, index=dates)


# ==========================================
# P0 Bug Fix Tests
# ==========================================
def test_save_current_history_purges_same_day_pollution(tmp_path):
    hist_file = tmp_path / "stock_history.json"
    empty = pd.DataFrame()

    buy_run1 = pd.DataFrame([
        {"ticker": "AAA", "buy_rank": 1, "bucket": "buy", "rs_rating": 95, "price": 100.0, "stop_price": 94.0, "stop_pct": 6.0},
        {"ticker": "BBB", "buy_rank": 2, "bucket": "buy", "rs_rating": 92, "price": 50.0, "stop_price": 47.0, "stop_pct": 6.0},
    ])
    save_current_history(buy_run1, empty, empty, trade_date="2026-12-29", history_file=str(hist_file))

    # Re-run on SAME trade_date where AAA dropped out and CCC entered
    buy_run2 = pd.DataFrame([
        {"ticker": "BBB", "buy_rank": 1, "bucket": "buy", "rs_rating": 93, "price": 50.5, "stop_price": 47.5, "stop_pct": 5.94},
        {"ticker": "CCC", "buy_rank": 2, "bucket": "buy", "rs_rating": 91, "price": 80.0, "stop_price": 75.2, "stop_pct": 6.0},
    ])
    updated = save_current_history(buy_run2, empty, empty, trade_date="2026-12-29", history_file=str(hist_file))

    assert "AAA" not in updated  # Stale same-day entry strictly purged!
    assert set(updated.keys()) == {"BBB", "CCC"}
    assert len(updated["BBB"]["records"]) == 1
    assert updated["BBB"]["records"][0]["rank"] == 1


def test_should_save_history_session_guards():
    assert should_save_history("收市定稿", False, False, False, is_github_actions=True) is True
    assert should_save_history("17:50 覆盤", False, False, False, is_github_actions=True) is False
    assert should_save_history("手動測試", False, False, False, is_github_actions=True) is False
    assert should_save_history("收市定稿", True, False, False, is_github_actions=True) is False
    assert should_save_history("收市定稿", False, True, False, is_github_actions=True) is False
    assert should_save_history("收市定稿", False, False, True, is_github_actions=False) is False
    # Local manual run with no SESSION_LABEL and not dry-run/intraday
    assert should_save_history("", False, False, False, is_github_actions=False) is True


def test_trading_days_countdown_friday_to_thursday():
    # 2026-12-18 is Friday, 2026-12-24 is Thursday -> 4 business days (not 6 calendar days)
    assert count_trading_days_between(date(2026, 12, 18), date(2026, 12, 24)) == 4
    assert count_trading_days_between(date(2026, 12, 18), date(2026, 12, 18)) == 0


def test_performance_split_adjusted_and_gap_through_stop():
    dates = pd.bdate_range("2026-12-01", periods=12)
    # Stock underwent 10:1 split so adjusted price is ~10.0, while old history recorded unadjusted price=100, stop=95 (5% stop)
    open_s = [10.0] * 12
    high_s = [10.2] * 12
    low_s = [9.9] * 12
    close_s = [10.0] * 12
    # On bar 3 (pos=0, entry_bar=1, bar=3 is day+2 after entry): overnight gap DOWN to 8.50 (below 5% stop at ~9.51)!
    open_s[3] = 8.50
    high_s[3] = 8.60
    low_s[3] = 8.40
    close_s[3] = 8.55

    open_df = pd.DataFrame({"SPY": [500.0] * 12, "SPLT": open_s}, index=dates)
    high_df = pd.DataFrame({"SPY": [502.0] * 12, "SPLT": high_s}, index=dates)
    low_df = pd.DataFrame({"SPY": [499.0] * 12, "SPLT": low_s}, index=dates)
    close_df = pd.DataFrame({"SPY": [500.0] * 12, "SPLT": close_s}, index=dates)

    prev_history = {
        "SPLT": {
            "records": [
                {"date": dates[0].strftime("%Y-%m-%d"), "bucket": "buy", "rank": 1, "rs": 95, "price": 100.0, "stop_price": 95.0}
            ]
        }
    }
    summary = calc_recent_buy_performance(prev_history, open_df, high_df, low_df, close_df, dates, dates[-1].strftime("%Y-%m-%d"))
    # Must show gap-through loss around -15.2% (NOT optimistic -5% and NOT fake -90% split crash!)
    assert "-15." in summary
    assert "損 100%" in summary


# ==========================================
# P1 Quant RS & Microstructure Tests
# ==========================================
def test_scheme_c_rs_no_negative_inversion_and_regime_adaptation():
    close_df = _make_price_df()
    daily_ret = close_df.pct_change(1, fill_method=None)
    universe = [c for c in close_df.columns if c != "SPY"]

    rs_bull = compute_scheme_c_rs(close_df, daily_ret, universe, macro_mult=1.00)
    rs_bear = compute_scheme_c_rs(close_df, daily_ret, universe, macro_mult=0.50)

    # 1. No negative numerator inversion: mild loser must beat high-vol crasher
    assert rs_bull.loc["MILD_LOSE", "raw_rs"] > rs_bull.loc["BAD_LOSE", "raw_rs"]
    assert rs_bull.loc["SEPA", "rs_rating"] > rs_bull.loc["BAD_LOSE", "rs_rating"]

    # 2. Young IPO handled cleanly and flagged
    assert bool(rs_bull.loc["YOUNG_IPO", "is_ipo"]) is True
    assert bool(rs_bull.loc["SEPA", "is_ipo"]) is False
    assert np.isfinite(rs_bull.loc["YOUNG_IPO", "raw_rs"])

    # 3. Regime adaptation: SMOOTH relative gap vs SEPA improves in caution/bear regime
    gap_bull = rs_bull.loc["SMOOTH", "raw_rs"] - rs_bull.loc["SEPA", "raw_rs"]
    gap_bear = rs_bear.loc["SMOOTH", "raw_rs"] - rs_bear.loc["SEPA", "raw_rs"]
    assert gap_bear > gap_bull
    assert get_regime_rs_weights(1.00) == (0.70, 0.30)
    assert get_regime_rs_weights(0.50) == (0.40, 0.60)


def test_intraday_u_curve_monotonic():
    p0 = compute_intraday_vol_progress(0)
    p10 = compute_intraday_vol_progress(10)
    p130 = compute_intraday_vol_progress(130)
    p390 = compute_intraday_vol_progress(390)
    assert 0.03 <= p0 < p10 < p130 < p390 == 1.0
    assert 0.07 <= p10 <= 0.10


def test_internal_breadth_and_ibd_distribution_days():
    close_df = _make_price_df(n_days=260)
    high_df = close_df * 1.01
    low_df = close_df * 0.99
    universe = [c for c in close_df.columns if c != "SPY"]

    breadth = compute_internal_breadth(close_df, high_df, low_df, universe)
    assert 0.0 <= breadth["pct_above_50"] <= 100.0
    assert breadth["breadth_n"] == len(universe)

    # Synthetic index with 3 clear distribution days (down -0.5% on rising volume) and no 5% rally
    idx = pd.bdate_range("2026-11-01", periods=30)
    c = pd.Series([100.0] * 30, index=idx)
    v = pd.Series([1_000_000.0] * 30, index=idx)
    for d in (10, 15, 20):
        c.iloc[d:] = c.iloc[d - 1] * 0.994
        v.iloc[d] = 1_500_000.0
    assert count_ibd_distribution_days(c, v, lookback=25) == 3

    # Rally +6% on last bar -> expires those 3 distribution days per IBD rule!
    c.iloc[-1] = 107.0
    assert count_ibd_distribution_days(c, v, lookback=25) == 0


def test_style_tag_classification():
    assert classify_style_tag(2.0, 1.5, 1.5, 0.80) == "💎雙棲龍頭"
    assert classify_style_tag(1.7, 0.8, 1.2, 0.72) == "⚖️高Sharpe穩健"
    assert classify_style_tag(4.2, 1.6, 0.6, 0.45) == "🔥SEPA強攻"


# ==========================================
# P2 Fundamentals, Thematic & Risk Tests
# ==========================================
def test_score_fundamentals_growth_vs_red_flag():
    strong_growth = {
        "rev_growth_pct": 32.0,
        "eps_growth_pct": 45.0,
        "roe_pct": 25.0,
        "fcf_margin_pct": 18.0,
        "op_margin_pct": 22.0,
        "fwd_pe": 28.0,
        "eps_surprise_pct": 14.0,
        "short_pct_float": 3.0,
        "insider_signal": "🟢內部人增持",
    }
    red_flag_stock = {
        "rev_growth_pct": -12.0,
        "eps_growth_pct": -30.0,
        "roe_pct": -15.0,
        "fcf_margin_pct": -22.0,
        "op_margin_pct": -25.0,
        "fwd_pe": 95.0,
        "eps_surprise_pct": -10.0,
        "short_pct_float": 22.0,
        "insider_signal": "🚩內部人密集減持",
    }
    s_good, flags_good, summary_good = score_fundamentals(strong_growth, macro_mult=1.0)
    s_bad, flags_bad, summary_bad = score_fundamentals(red_flag_stock, macro_mult=1.0)

    assert s_good >= 17.0
    assert not flags_good
    assert "🔥Beat+14%" in summary_good

    assert s_bad <= 4.0
    assert len(flags_bad) >= 3
    assert "🚩" in summary_bad


def test_hybrid_stop_and_diversified_top_buy():
    lows = pd.Series([96.0, 97.5, 98.0, 98.5, 99.0, 98.2, 97.8, 98.1, 98.6, 99.2])
    stop_px, stop_pct = compute_hybrid_stop(price=100.0, atr_14=3.0, low_series=lows)
    # 10d swing low * 0.99 = 95.04 vs 2x ATR = 94.0 -> hybrid chooses 95.04 (within [1.2*3, 2.5*3])
    assert 92.5 <= stop_px <= 96.4
    assert 3.6 <= stop_pct <= 7.5

    # Correlation cap & sector cap test
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2026-09-01", periods=70)
    base = rng.normal(0.001, 0.015, 70)
    ret_df = pd.DataFrame({
        "LH": base,
        "DGX": base + rng.normal(0.0, 0.002, 70),  # corr > 0.95 with LH
        "T1": rng.normal(0.001, 0.015, 70),
        "T2": rng.normal(0.001, 0.015, 70),
        "T3": rng.normal(0.001, 0.015, 70),
        "T4": rng.normal(0.001, 0.015, 70),
        "T5": rng.normal(0.001, 0.015, 70),
    }, index=idx)

    cands = [
        {"ticker": "LH", "sector_name": "醫療保健"},
        {"ticker": "DGX", "sector_name": "醫療保健"},  # should be skipped for corr > 0.75
        {"ticker": "T1", "sector_name": "科技"},
        {"ticker": "T2", "sector_name": "科技"},
        {"ticker": "T3", "sector_name": "科技"},
        {"ticker": "T4", "sector_name": "科技"},
        {"ticker": "T5", "sector_name": "科技"},       # should be skipped for sector cap = 4
    ]
    selected, skipped = select_diversified_top_buy(cands, ret_df, top_n=6, max_corr=0.75, max_per_sector=4)
    sel_tickers = [r["ticker"] for r in selected]
    assert "LH" in sel_tickers
    assert "DGX" not in sel_tickers
    assert "T5" not in sel_tickers
    assert len(skipped) == 2


def test_second_order_thematic_beneficiaries():
    watch = [
        {"ticker": "ANET", "bucket": "watch", "theme_tag": "光通信"},
        {"ticker": "COHR", "bucket": "watch", "theme_tag": "光通信"},
    ]
    cands = watch + [
        {"ticker": "GLW", "bucket": "buy", "theme_tag": "光通信", "chain_stage": "上游"},
        {"ticker": "NVDA", "bucket": "buy", "theme_tag": "熱門AI", "chain_stage": "核心"},
    ]
    hot = detect_hot_themes(watch)
    assert hot == {"光通信"}
    annotate_second_order_beneficiaries(cands, hot)
    assert "🔗二階受惠(光通信·上游)" in cands[2]["second_order_tag"]
    assert cands[3]["second_order_tag"] == ""


def test_build_exit_alerts():
    dates = pd.bdate_range("2026-12-01", periods=30)
    # WIN rose +15% on 5% stop -> +3.0R profit target; LOSS fell -7% on 5% stop -> hit stop!
    win_c = [100.0] * 25 + [103.0, 106.0, 109.0, 112.0, 115.0]
    loss_c = [100.0] * 25 + [99.0, 97.0, 96.0, 94.0, 93.0]
    close_df = pd.DataFrame({"WIN": win_c, "LOSS": loss_c}, index=dates)
    low_df = close_df * 0.995
    vol_df = pd.DataFrame({"WIN": [1e6] * 30, "LOSS": [1e6] * 30}, index=dates)

    prev_history = {
        "WIN": {"records": [{"date": dates[24].strftime("%Y-%m-%d"), "bucket": "buy", "stop_pct": 5.0}]},
        "LOSS": {"records": [{"date": dates[24].strftime("%Y-%m-%d"), "bucket": "buy", "stop_pct": 5.0}]},
    }
    msg = build_exit_alerts(prev_history, close_df, low_df, vol_df, dates, dates[-1].strftime("%Y-%m-%d"))
    assert "🔴 **觸損離場**" in msg and "`LOSS`" in msg
    assert "💰 **達+2R止盈區**" in msg and "`WIN`" in msg


def test_end_to_end_pipeline_and_discord_embed_preview(monkeypatch):
    """Full end-to-end integration test of run_stock_screener + build_all_embeds with realistic synthetic market."""
    import main as app
    from screener.config import SECTOR_ETFS, SUB_INDUSTRY_ETFS

    rng = np.random.default_rng(123)
    n_days = 270
    dates = pd.bdate_range("2025-12-01", periods=n_days)

    spy_r = rng.normal(0.0005, 0.007, n_days)
    spy_c = 550.0 * np.cumprod(1.0 + spy_r)

    close_map = {
        "SPY": spy_c,
        "RSP": 180.0 * np.cumprod(1.0 + spy_r * 0.95 + 0.0002),
        "QQQ": 480.0 * np.cumprod(1.0 + spy_r * 1.15 + 0.0003),
        "IWM": 220.0 * np.cumprod(1.0 + spy_r * 1.05),
        "HYG": 79.0 * np.cumprod(1.0 + spy_r * 0.25 + 0.0001),
        "IEF": 95.0 * np.cumprod(1.0 + rng.normal(0.0, 0.003, n_days)),
        "^VIX": np.full(n_days, 14.5),
        "^VIX3M": np.full(n_days, 17.8),
    }
    for etf in list(SECTOR_ETFS.keys()) + list(SUB_INDUSTRY_ETFS.keys()):
        close_map[etf] = 100.0 * np.cumprod(1.0 + spy_r + rng.normal(0.0003, 0.005, n_days))

    # Create 45 realistic stocks covering SEPA, High-Sharpe, Watch (extended), Early turnaround, & Correlated pair
    universe = []
    sector_map = {}

    def _add_stock(sym, drift, vol, sec_etf, final_ext_boost=1.0, base_r=None):
        universe.append(sym)
        sector_map[sym] = sec_etf
        r = (base_r if base_r is not None else (1.1 * spy_r + drift + rng.normal(0.0, vol, n_days)))
        c = 100.0 * np.cumprod(1.0 + r)
        c[-1] = c[-2] * final_ext_boost
        close_map[sym] = c

    # Strong buyable SEPA & High-Sharpe stocks
    lh_r = 0.65 * spy_r + 0.0018 + rng.normal(0.0, 0.008, n_days)
    _add_stock("LH", 0.0018, 0.008, "XLV", base_r=lh_r)
    _add_stock("DGX", 0.0017, 0.008, "XLV", base_r=lh_r + rng.normal(0.0, 0.001, n_days))  # highly correlated to LH
    _add_stock("PANW", 0.0024, 0.017, "XLK")
    _add_stock("ZS", 0.0022, 0.018, "XLK")
    _add_stock("GLW", 0.0020, 0.014, "XLK")   # Optical value-chain buy candidate
    _add_stock("MSI", 0.0019, 0.009, "XLK")
    _add_stock("GEV", 0.0025, 0.016, "XLI")
    _add_stock("VRT", 0.0023, 0.017, "XLI")
    _add_stock("ISRG", 0.0020, 0.012, "XLV")
    _add_stock("CEG", 0.0021, 0.016, "XLU")
    _add_stock("NEM", 0.0020, 0.015, "XLB")
    _add_stock("LNG", 0.0019, 0.013, "XLE")

    # Extended optical leaders -> watch (triggers hot theme '光通信' -> GLW becomes 🔗二階受惠!)
    _add_stock("COHR", 0.0026, 0.015, "XLK", final_ext_boost=1.18)
    _add_stock("ANET", 0.0025, 0.015, "XLK", final_ext_boost=1.16)

    # Background stocks (mid/weak/early)
    for idx in range(30):
        sym = f"STK{idx:02d}"
        drift = rng.uniform(-0.0012, 0.0010)
        _add_stock(sym, drift, 0.014, list(SECTOR_ETFS.keys())[idx % len(SECTOR_ETFS)])

    close_df = pd.DataFrame(close_map, index=dates)
    open_df = close_df.shift(1).bfill() * 0.998
    high_df = np.maximum(open_df, close_df) * 1.012
    low_df = np.minimum(open_df, close_df) * 0.988
    vol_df = pd.DataFrame(
        {col: rng.uniform(1_500_000, 3_000_000, n_days) for col in close_df.columns},
        index=dates,
    )

    monkeypatch.setattr(app, "fetch_us_stock_universe", lambda: (universe, sector_map))
    monkeypatch.setattr(
        app,
        "download_ohlcv_in_batches",
        lambda *a, **kw: (open_df, close_df, high_df, low_df, vol_df),
    )

    def _fake_funds(tickers, macro_mult=1.0):
        out = {}
        for t in tickers:
            # Make CEG demoted for earnings (3 trading days left)
            is_earn = (t == "CEG")
            out[t] = {
                "ticker": t,
                "earnings_note": "🚨財報剩3交易日(01/04)" if is_earn else "",
                "earnings_warn": is_earn,
                "earnings_trading_days": 3 if is_earn else 30,
                "earnings_demote": is_earn,
                "fund_score": 16.5 if t in ("PANW", "GLW", "GEV") else 12.0,
                "fund_summary": "營收+24% · EPS+31% · ROE 22% · FwdPE 27x · 🔥Beat+11%",
                "fund_red_flags": [],
            }
        return out

    monkeypatch.setattr(app, "fetch_fundamentals_batch", _fake_funds)

    res = app.run_stock_screener(prev_history={}, session_label="收市定稿", skip_fundamentals=False)
    (
        buy_df, watch_df, early_df, macro_header, macro_risk, trade_date,
        funnel_stats, intraday_meta, perf_summary, exit_alerts, retention_cutoff_date,
    ) = res

    assert not buy_df.empty
    assert "CEG" not in set(buy_df["ticker"])  # Demoted for earnings <= 5 trading days
    assert not ({"LH", "DGX"}.issubset(set(buy_df["ticker"])))  # Correlation cap blocked duplicate!
    assert "方案C自適應" in macro_header
    assert "內部廣度" in macro_header

    embeds = app.build_all_embeds(
        buy_df, watch_df, early_df, macro_header, macro_risk, trade_date,
        funnel_stats, {}, intraday_meta, perf_summary, exit_alerts=exit_alerts,
    )
    assert len(embeds) >= 3
    for label, emb in embeds:
        assert len(emb["description"]) <= 4096, f"{label} exceeded Discord 4096 limit"

    # Also verify dry_run printing succeeds without error
    app.send_to_discord(embeds, dry_run=True)

