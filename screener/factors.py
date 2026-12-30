"""P1 Quantitative Alpha Factors, Scheme C RS Engine, Breadth & Microstructure Helpers."""

import numpy as np
import pandas as pd

from screener.config import (
    BENCHMARK,
    CLENOW_R2_WINDOW,
    FIP_WINDOW,
    REGIME_RS_BLEND,
    RESIDUAL_MOM_WINDOW,
    RESIDUAL_OLS_WINDOW,
    RESIDUAL_SKIP_DAYS,
    RS_WEIGHT_3M,
    RS_WEIGHT_6M,
    RS_WEIGHT_9M,
    RS_WEIGHT_12M,
    US_INTRADAY_VOL_CURVE,
    ZSCORE_WINSOR_CLIP,
)


def winsorize_zscore(series: pd.Series, clip: float = ZSCORE_WINSOR_CLIP) -> pd.Series:
    """Cross-sectional Winsorized Z-Score (handles NaN, inf, and zero-variance safely)."""
    s = pd.to_numeric(series, errors='coerce').replace([np.inf, -np.inf], np.nan)
    valid = s.dropna()
    if len(valid) < 2:
        return pd.Series(0.0, index=series.index, dtype=float)

    # First winsorize at 1st/99th percentile to prevent single extreme outliers skewing mean/std
    lo, hi = valid.quantile(0.01), valid.quantile(0.99)
    clipped = valid.clip(lower=lo, upper=hi)
    mean = float(clipped.mean())
    std = float(clipped.std(ddof=0))
    if not np.isfinite(std) or std < 1e-12:
        out = pd.Series(np.nan, index=series.index, dtype=float)
        out.loc[valid.index] = 0.0
        return out

    z = ((s - mean) / std).clip(lower=-clip, upper=clip)
    return z


def get_regime_rs_weights(macro_mult: float) -> tuple[float, float]:
    """Return (price_momentum_weight, quality_trend_weight) for Scheme C regime adaptation."""
    for threshold in sorted(REGIME_RS_BLEND.keys(), reverse=True):
        if macro_mult >= threshold - 1e-6:
            return REGIME_RS_BLEND[threshold]
    return REGIME_RS_BLEND[0.25]


def compute_intraday_vol_progress(minutes_since_open: float) -> float:
    """Piecewise linear interpolation of empirical US intraday cumulative volume U-curve."""
    m = float(np.clip(minutes_since_open, 0.0, 390.0))
    for i in range(len(US_INTRADAY_VOL_CURVE) - 1):
        t0, v0 = US_INTRADAY_VOL_CURVE[i]
        t1, v1 = US_INTRADAY_VOL_CURVE[i + 1]
        if t0 <= m <= t1:
            frac = (m - t0) / max(t1 - t0, 1.0)
            return float(v0 + frac * (v1 - v0))
    return 1.0


def _log_rel_return(stock_close: pd.DataFrame, spy_s: pd.Series, period: int, skip: int = 0) -> pd.Series:
    """Compute ln((P_{t-skip}/P_{t-period}) / (SPY_{t-skip}/SPY_{t-period})) across columns."""
    if len(stock_close) <= period:
        return pd.Series(np.nan, index=stock_close.columns, dtype=float)

    end_idx = -1 - skip
    start_idx = -1 - period
    p_end = stock_close.iloc[end_idx]
    p_start = stock_close.iloc[start_idx]
    spy_end = float(spy_s.iloc[end_idx])
    spy_start = float(spy_s.iloc[start_idx])

    if not (np.isfinite(spy_end) and np.isfinite(spy_start) and spy_end > 0 and spy_start > 0):
        return pd.Series(np.nan, index=stock_close.columns, dtype=float)

    with np.errstate(divide='ignore', invalid='ignore'):
        stock_ratio = p_end / p_start
        spy_ratio = spy_end / spy_start
        rel = np.log(stock_ratio / spy_ratio)

    return pd.Series(rel, index=stock_close.columns, dtype=float).replace([np.inf, -np.inf], np.nan)


def compute_residual_momentum_and_beta(
    daily_ret: pd.DataFrame,
    universe_cols: list[str],
    benchmark: str = BENCHMARK,
    ols_window: int = RESIDUAL_OLS_WINDOW,
    mom_window: int = RESIDUAL_MOM_WINDOW,
    skip_days: int = RESIDUAL_SKIP_DAYS,
) -> tuple[pd.Series, pd.Series]:
    """Vectorized market-model OLS Residual Momentum (Blitz et al. 2011) & Beta vs SPY.

    For each stock i:
        r_{i,t} = alpha_i + beta_i * r_{SPY,t} + eps_{i,t}
        idiosyncratic_return_{i,t} = alpha_i + eps_{i,t} = r_{i,t} - beta_i * r_{SPY,t}
        ResMom_i = sum(idio_ret over mom_window excluding last skip_days) / (std(eps_i) * sqrt(N))
    """
    if benchmark not in daily_ret.columns or not universe_cols:
        empty = pd.Series(dtype=float)
        return empty, empty

    sub = daily_ret[universe_cols].tail(ols_window)
    spy_r = daily_ret[benchmark].tail(ols_window)

    X = spy_r.to_numpy(dtype=float)  # (T,)
    Y = sub.to_numpy(dtype=float)    # (T, M)
    valid_mask = np.isfinite(Y) & np.isfinite(X)[:, None]
    n_valid = valid_mask.sum(axis=0)  # (M,)

    # Compute masked means for OLS beta = Cov(X, Y) / Var(X)
    n_safe = np.maximum(n_valid, 1)
    x_masked = np.where(valid_mask, X[:, None], 0.0)
    y_masked = np.where(valid_mask, Y, 0.0)
    x_mean = x_masked.sum(axis=0) / n_safe
    y_mean = y_masked.sum(axis=0) / n_safe

    dx = np.where(valid_mask, X[:, None] - x_mean[None, :], 0.0)
    dy = np.where(valid_mask, Y - y_mean[None, :], 0.0)

    var_x = (dx ** 2).sum(axis=0)
    cov_xy = (dx * dy).sum(axis=0)

    with np.errstate(divide='ignore', invalid='ignore'):
        beta = np.where((n_valid >= 60) & (var_x > 1e-12), cov_xy / var_x, np.nan)
    beta = np.clip(beta, -1.0, 4.0)

    # Idiosyncratic daily return (alpha + eps) = r_i - beta_i * r_SPY
    idio = Y - beta[None, :] * X[:, None]

    # Residual volatility across full OLS window
    alpha = y_mean - beta * x_mean
    eps = np.where(valid_mask, idio - alpha[None, :], np.nan)
    with np.errstate(invalid='ignore'):
        resid_std = np.nanstd(eps, axis=0, ddof=1)

    # Cumulative idiosyncratic return over [-(mom_window + skip_days) : -skip_days]
    t_len = idio.shape[0]
    end_idx = t_len - skip_days if skip_days > 0 else t_len
    start_idx = max(0, end_idx - mom_window)
    idio_slice = idio[start_idx:end_idx, :]
    slice_valid = np.isfinite(idio_slice)
    n_mom = slice_valid.sum(axis=0)
    idio_sum = np.where(slice_valid, idio_slice, 0.0).sum(axis=0)

    with np.errstate(divide='ignore', invalid='ignore'):
        res_mom = np.where(
            (n_mom >= 45) & np.isfinite(resid_std) & (resid_std > 1e-6),
            idio_sum / (resid_std * np.sqrt(n_mom)),
            np.nan,
        )

    return (
        pd.Series(res_mom, index=universe_cols, dtype=float),
        pd.Series(beta, index=universe_cols, dtype=float),
    )


def compute_fip_and_clenow_r2(
    close_df: pd.DataFrame,
    daily_ret: pd.DataFrame,
    universe_cols: list[str],
    fip_window: int = FIP_WINDOW,
    r2_window: int = CLENOW_R2_WINDOW,
) -> tuple[pd.Series, pd.Series]:
    """Compute Frog-in-the-Pan (FIP) continuity & Clenow 90D log-price R^2 (vectorized).

    Higher FIP score = smoother continuous gains (many small positive days vs lottery jump).
    Higher Clenow R^2 = tighter institutional trend channel (0 to 1, signed by slope).
    """
    if not universe_cols:
        empty = pd.Series(dtype=float)
        return empty, empty

    # 1. FIP over last fip_window days:
    # Classic Da et al. (2014): ID = sgn(PRET) * (%neg - %pos). Lower ID is better.
    # So we negate it: FIP_quality = sgn(cum_ret) * (%pos - %neg) in [-1, +1] (higher = smoother trend).
    ret_slice = daily_ret[universe_cols].tail(fip_window).to_numpy(dtype=float)
    valid = np.isfinite(ret_slice)
    n_v = valid.sum(axis=0)
    pos_cnt = (valid & (ret_slice > 0)).sum(axis=0)
    neg_cnt = (valid & (ret_slice < 0)).sum(axis=0)

    with np.errstate(divide='ignore', invalid='ignore'):
        pct_diff = np.where(n_v >= 45, (pos_cnt - neg_cnt) / np.maximum(n_v, 1), np.nan)
        cum_log_ret = np.where(valid, np.log1p(np.clip(ret_slice, -0.95, 5.0)), 0.0).sum(axis=0)
        fip_quality = np.where(n_v >= 45, np.sign(cum_log_ret) * pct_diff, np.nan)

    # 2. Clenow 90D log-price linear regression R^2 (signed by slope sign)
    px_slice = close_df[universe_cols].tail(r2_window).to_numpy(dtype=float)
    with np.errstate(divide='ignore', invalid='ignore'):
        log_px = np.where((px_slice > 0) & np.isfinite(px_slice), np.log(px_slice), np.nan)

    t_len = log_px.shape[0]
    t_idx = np.arange(t_len, dtype=float)[:, None]
    lp_valid = np.isfinite(log_px)
    n_lp = lp_valid.sum(axis=0)
    n_lp_safe = np.maximum(n_lp, 1)

    t_mean = np.where(lp_valid, t_idx, 0.0).sum(axis=0) / n_lp_safe
    y_mean = np.where(lp_valid, log_px, 0.0).sum(axis=0) / n_lp_safe
    dt = np.where(lp_valid, t_idx - t_mean[None, :], 0.0)
    dy = np.where(lp_valid, log_px - y_mean[None, :], 0.0)

    ss_t = (dt ** 2).sum(axis=0)
    ss_y = (dy ** 2).sum(axis=0)
    cov_ty = (dt * dy).sum(axis=0)

    with np.errstate(divide='ignore', invalid='ignore'):
        corr = np.where((n_lp >= 45) & (ss_t > 0) & (ss_y > 1e-12), cov_ty / np.sqrt(ss_t * ss_y), np.nan)
        r2_unsigned = np.clip(corr ** 2, 0.0, 1.0)
        signed_r2 = np.where(np.isfinite(corr), np.sign(corr) * r2_unsigned, np.nan)

    return (
        pd.Series(fip_quality, index=universe_cols, dtype=float),
        pd.Series(signed_r2, index=universe_cols, dtype=float),
    )


def compute_scheme_c_rs(
    close_df: pd.DataFrame,
    daily_ret: pd.DataFrame,
    universe: list[str],
    macro_mult: float = 1.0,
    benchmark: str = BENCHMARK,
) -> pd.DataFrame:
    """Compute Scheme C RS table (Cross-Sectional Z-Score Price Mom + Residual Mom/FIP/R^2).

    Fixes all 4 mathematical flaws of legacy RS:
      1. Eliminates negative-numerator volatility inversion
      2. Equalizes cross-sectional variance across 3M/6M/9M/12-1M so weights are truly 40/20/20/20
      3. Decouples momentum strength from volatility (stops low-vol defensive bias)
      4. Normalizes available-horizon weights for IPO / young stocks instead of duplicating 3M
    """
    valid_cols = [t for t in universe if t in close_df.columns and pd.notna(close_df[t].iloc[-1])]
    if not valid_cols or benchmark not in close_df.columns:
        return pd.DataFrame()

    stock_close = close_df[valid_cols]
    spy_s = close_df[benchmark]

    # Log relative returns: 3M, 6M, 9M, and classic 12-1M (skipping last 21D short-term reversal noise)
    lr_3m = _log_rel_return(stock_close, spy_s, 63, skip=0)
    lr_6m = _log_rel_return(stock_close, spy_s, 126, skip=0)
    lr_9m = _log_rel_return(stock_close, spy_s, 189, skip=0)
    lr_12_1m = _log_rel_return(stock_close, spy_s, 252, skip=21)

    z_3m = winsorize_zscore(lr_3m)
    z_6m = winsorize_zscore(lr_6m)
    z_9m = winsorize_zscore(lr_9m)
    z_12m = winsorize_zscore(lr_12_1m)

    # Dynamic weight renormalization for IPO / young stocks (must have at least 3M)
    horizons = [
        (z_3m, RS_WEIGHT_3M),
        (z_6m, RS_WEIGHT_6M),
        (z_9m, RS_WEIGHT_9M),
        (z_12m, RS_WEIGHT_12M),
    ]
    weighted_sum = pd.Series(0.0, index=valid_cols, dtype=float)
    weight_avail = pd.Series(0.0, index=valid_cols, dtype=float)
    for z_s, w in horizons:
        mask = z_s.notna()
        weighted_sum = weighted_sum + z_s.fillna(0.0) * w
        weight_avail = weight_avail + mask.astype(float) * w

    price_mom_z = pd.Series(np.nan, index=valid_cols, dtype=float)
    has_3m = z_3m.notna() & (weight_avail > 0)
    price_mom_z.loc[has_3m] = weighted_sum.loc[has_3m] / weight_avail.loc[has_3m]
    price_mom_z = winsorize_zscore(price_mom_z)
    is_ipo = z_3m.notna() & z_12m.isna()

    # Quality Trend pillar: 60% Residual Momentum + 25% FIP + 15% Clenow Signed R^2
    res_mom_raw, beta_s = compute_residual_momentum_and_beta(daily_ret, valid_cols, benchmark=benchmark)
    fip_raw, signed_r2_raw = compute_fip_and_clenow_r2(close_df, daily_ret, valid_cols)

    res_mom_z = winsorize_zscore(res_mom_raw)
    fip_z = winsorize_zscore(fip_raw)
    r2_z = winsorize_zscore(signed_r2_raw)

    qual_parts = [(res_mom_z, 0.60), (fip_z, 0.25), (r2_z, 0.15)]
    q_sum = pd.Series(0.0, index=valid_cols, dtype=float)
    q_w = pd.Series(0.0, index=valid_cols, dtype=float)
    for zs, w in qual_parts:
        m = zs.notna()
        q_sum = q_sum + zs.fillna(0.0) * w
        q_w = q_w + m.astype(float) * w

    quality_trend_z = pd.Series(np.nan, index=valid_cols, dtype=float)
    q_ok = q_w > 0
    quality_trend_z.loc[q_ok] = q_sum.loc[q_ok] / q_w.loc[q_ok]
    quality_trend_z = winsorize_zscore(quality_trend_z)

    # Scheme C Regime-Adaptive Blend
    w_price, w_qual = get_regime_rs_weights(macro_mult)
    raw_rs = (w_price * price_mom_z) + (w_qual * quality_trend_z.fillna(price_mom_z))
    raw_rs = raw_rs.replace([np.inf, -np.inf], np.nan).dropna()

    if raw_rs.empty:
        return pd.DataFrame()

    n_valid = len(raw_rs)
    asc_rank = raw_rs.rank(method='average', ascending=True)
    rs_rating = (1 + (asc_rank - 1) / max(n_valid - 1, 1) * 98).round().clip(1, 99).astype(int)

    df = pd.DataFrame(
        {
            'raw_rs': raw_rs,
            'rs_rating': rs_rating,
            'price_mom_z': price_mom_z.reindex(raw_rs.index),
            'quality_trend_z': quality_trend_z.reindex(raw_rs.index),
            'res_mom_z': res_mom_z.reindex(raw_rs.index),
            'fip_z': fip_z.reindex(raw_rs.index),
            'clenow_r2': signed_r2_raw.reindex(raw_rs.index),
            'beta': beta_s.reindex(raw_rs.index).fillna(1.0),
            'is_ipo': is_ipo.reindex(raw_rs.index).fillna(False),
        }
    )
    return df


def classify_style_tag(atr_pct: float, price_mom_z: float, quality_trend_z: float, clenow_r2: float) -> str:
    """Tag each stock for portfolio allocation clarity (Scheme C)."""
    r2_val = clenow_r2 if np.isfinite(clenow_r2) else 0.0
    pm_z = price_mom_z if np.isfinite(price_mom_z) else 0.0
    qt_z = quality_trend_z if np.isfinite(quality_trend_z) else 0.0

    # Dual-threat leaders: strong momentum + strong quality/smoothness
    if pm_z >= 1.1 and qt_z >= 1.1 and r2_val >= 0.60:
        return "💎雙棲龍頭"
    # High-Sharpe smooth compounder: lower vol or clearly quality-driven
    if (atr_pct <= 2.3 and r2_val >= 0.55) or (qt_z >= pm_z + 0.35):
        return "⚖️高Sharpe穩健"
    # Minervini SEPA offensive leader
    return "🔥SEPA強攻"


def compute_internal_breadth(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    universe: list[str],
) -> dict:
    """Zero-cost internal market breadth computed from the already-downloaded ~1,000-stock universe."""
    cols = [t for t in universe if t in close_df.columns]
    if not cols or len(close_df) < 50:
        return {}

    sub_c = close_df[cols]
    latest_c = sub_c.iloc[-1]
    valid_latest = latest_c.notna() & (latest_c > 0)
    if int(valid_latest.sum()) < 10:
        return {}

    sma50 = sub_c.tail(50).mean()
    above_50_mask = valid_latest & sma50.notna()
    pct_above_50 = float((latest_c[above_50_mask] > sma50[above_50_mask]).mean() * 100.0) if above_50_mask.any() else np.nan

    pct_above_200 = np.nan
    if len(sub_c) >= 200:
        sma200 = sub_c.tail(200).mean()
        above_200_mask = valid_latest & sma200.notna()
        if above_200_mask.any():
            pct_above_200 = float((latest_c[above_200_mask] > sma200[above_200_mask]).mean() * 100.0)

    # 52W Highs vs 52W Lows (within 1% of 252D high/low)
    sub_h = high_df[cols].tail(252)
    sub_l = low_df[cols].tail(252)
    h52 = sub_h.max()
    l52 = sub_l.min()
    hl_mask = valid_latest & h52.notna() & l52.notna() & (h52 > 0) & (l52 > 0)
    nh_cnt = int((latest_c[hl_mask] >= h52[hl_mask] * 0.99).sum()) if hl_mask.any() else 0
    nl_cnt = int((latest_c[hl_mask] <= l52[hl_mask] * 1.01).sum()) if hl_mask.any() else 0

    return {
        'pct_above_50': pct_above_50,
        'pct_above_200': pct_above_200,
        'nh_cnt': nh_cnt,
        'nl_cnt': nl_cnt,
        'breadth_n': int(valid_latest.sum()),
    }


def count_ibd_distribution_days(close_s: pd.Series, vol_s: pd.Series, lookback: int = 25) -> int:
    """Count active IBD Distribution Days on an index over rolling 25 trading days.

    IBD rule: Close down >= 0.2% vs prior day on higher volume than prior day.
    Auto-expires if the index subsequently rallies >= 5% above that day's close.
    """
    df = pd.concat([close_s.rename('c'), vol_s.rename('v')], axis=1).dropna()
    if len(df) < lookback + 2:
        return 0

    df = df.tail(lookback + 1).copy()
    df['ret'] = df['c'].pct_change()
    df['v_prev'] = df['v'].shift(1)
    recent = df.iloc[1:].reset_index(drop=True)

    count = 0
    closes = recent['c'].to_numpy(dtype=float)
    for idx in range(len(recent)):
        ret = float(recent.loc[idx, 'ret'])
        vol = float(recent.loc[idx, 'v'])
        v_prev = float(recent.loc[idx, 'v_prev'])
        if ret <= -0.002 and vol > v_prev and v_prev > 0:
            # Check IBD 5% rally expiration rule
            future_max = float(closes[idx:].max())
            if future_max < closes[idx] * 1.05:
                count += 1
    return count
