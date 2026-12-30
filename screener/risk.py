"""P2 Portfolio-Level Risk Controls: Hybrid Structural+ATR Stop, Correlation/Sector Caps & Exit Alerts."""

import numpy as np
import pandas as pd

from screener.config import (
    ATR_MULTIPLIER,
    CORR_LOOKBACK_DAYS,
    EXIT_MONITOR_LOOKBACK_DAYS,
    MAX_PAIRWISE_CORR,
    MAX_SECTOR_IN_TOP_BUY,
    STOP_MAX_ATR_MULT,
    STOP_MIN_ATR_MULT,
    TOP_BUY_COUNT,
)


def compute_hybrid_stop(price: float, atr_14: float, low_series: pd.Series) -> tuple[float, float]:
    """Compute structural + ATR hybrid stop loss.

    Uses max(10-day swing low * 0.99, price - 2*ATR) bounded within [1.2*ATR, 2.5*ATR]
    below current price to prevent both ultra-tight whipsaws and overly wide stops.
    """
    if price <= 0 or not np.isfinite(atr_14) or atr_14 <= 0:
        fallback = max(price * 0.92, 0.0)
        return fallback, 8.0

    atr_stop = price - (ATR_MULTIPLIER * atr_14)
    recent_lows = low_series.tail(10).dropna()
    if not recent_lows.empty:
        swing_stop = float(recent_lows.min()) * 0.99
        candidate = max(atr_stop, swing_stop)
    else:
        candidate = atr_stop

    # Clamp stop distance within [STOP_MIN_ATR_MULT * ATR, STOP_MAX_ATR_MULT * ATR]
    highest_allowed_stop = price - (STOP_MIN_ATR_MULT * atr_14)
    lowest_allowed_stop = price - (STOP_MAX_ATR_MULT * atr_14)
    stop_price = float(np.clip(candidate, lowest_allowed_stop, highest_allowed_stop))
    stop_price = max(stop_price, 0.01)
    stop_pct = (price - stop_price) / price * 100.0
    return stop_price, stop_pct


def select_diversified_top_buy(
    candidates: list[dict],
    daily_ret: pd.DataFrame,
    top_n: int = TOP_BUY_COUNT,
    max_corr: float = MAX_PAIRWISE_CORR,
    max_per_sector: int = MAX_SECTOR_IN_TOP_BUY,
    corr_window: int = CORR_LOOKBACK_DAYS,
) -> tuple[list[dict], list[str]]:
    """Select Top-N buy stocks enforcing pairwise 60D return correlation cap and sector cap.

    Prevents duplicate factor bets (e.g., holding both LH and DGX simultaneously).
    Returns (selected_rows, skipped_log_notes).
    """
    if not candidates:
        return [], []

    tickers = [c['ticker'] for c in candidates if c['ticker'] in daily_ret.columns]
    corr_mat = None
    if len(tickers) >= 2:
        ret_sub = daily_ret[tickers].tail(corr_window)
        corr_mat = ret_sub.corr(min_periods=25)

    selected = []
    skipped_notes = []
    sector_counts = {}

    for cand in candidates:
        if len(selected) >= top_n:
            break
        t = cand['ticker']
        sec = cand.get('sector_name') or '其他'

        # 1. Single-sector cap
        if sector_counts.get(sec, 0) >= max_per_sector:
            skipped_notes.append(f"{t}(板塊{sec}已滿{max_per_sector}檔)")
            continue

        # 2. Pairwise 60D return correlation cap
        high_corr_peer = None
        high_corr_val = 0.0
        if corr_mat is not None and t in corr_mat.index:
            for prev in selected:
                pt = prev['ticker']
                if pt in corr_mat.columns:
                    val = corr_mat.loc[t, pt]
                    if pd.notna(val) and float(val) > max_corr:
                        high_corr_peer = pt
                        high_corr_val = float(val)
                        break

        if high_corr_peer is not None:
            skipped_notes.append(f"{t}(與{high_corr_peer}相關{high_corr_val:.2f})")
            continue

        selected.append(cand)
        sector_counts[sec] = sector_counts.get(sec, 0) + 1

    return selected, skipped_notes


def compute_portfolio_risk_summary(buy_df: pd.DataFrame) -> str:
    """Summarize Top-N buy portfolio total risk heat, gross exposure, and average beta."""
    if buy_df.empty:
        return ""
    total_pos = float(buy_df['pos_size'].sum())
    avg_beta = float(buy_df['beta'].mean()) if 'beta' in buy_df.columns else 1.0
    n = len(buy_df)
    style_counts = buy_df['style_tag'].value_counts().to_dict() if 'style_tag' in buy_df.columns else {}
    style_txt = " / ".join(f"{k} {v}" for k, v in style_counts.items())
    parts = [f"均β `{avg_beta:.2f}`", f"滿倉合計 `{total_pos:.0f}%` ({n}檔)"]
    if style_txt:
        parts.append(style_txt)
    return f"-# 🛡️ 組合風控：{'｜'.join(parts)}"


def build_exit_alerts(
    prev_history: dict,
    close_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    spy_dates: pd.DatetimeIndex,
    trade_date: str,
    lookback_days: int = EXIT_MONITOR_LOOKBACK_DAYS,
) -> str:
    """Monitor recent Buy recommendations (last 15 trading days) for Stop-Loss, EMA21 Break, or +2R/+3R Targets.

    Closes the buy-only loop into an institutional entry-and-exit monitoring workflow.
    """
    if not prev_history or close_df.empty or len(spy_dates) < 3:
        return ""

    date_strs = [d.strftime('%Y-%m-%d') for d in spy_dates]
    date_to_pos = {ds: idx for idx, ds in enumerate(date_strs)}
    start_idx = max(0, len(date_strs) - (lookback_days + 1))
    start_date = date_strs[start_idx]

    stop_alerts = []
    ema_alerts = []
    profit_alerts = []

    for t, payload in prev_history.items():
        if t not in close_df.columns or pd.isna(close_df[t].iloc[-1]):
            continue
        recs = [
            r for r in payload.get('records', [])
            if r.get('bucket') == 'buy'
            and start_date <= r.get('date', '') < trade_date
            and r.get('date') in date_to_pos
        ]
        if not recs:
            continue
        recs.sort(key=lambda r: r['date'])
        first_rec = recs[0]
        pos = date_to_pos[first_rec['date']]

        # Use adjusted close at signal date for split/dividend-safe comparison
        entry_px = float(close_df[t].iloc[pos])
        if not np.isfinite(entry_px) or entry_px <= 0:
            continue

        # Derive adjusted stop_pct from stored metadata
        stop_pct = first_rec.get('stop_pct')
        if stop_pct is None:
            sp = first_rec.get('stop_price')
            p = first_rec.get('price')
            if sp and p and float(p) > 0:
                stop_pct = (float(p) - float(sp)) / float(p) * 100.0
            else:
                stop_pct = 6.0
        stop_pct = max(float(stop_pct), 1.5)
        adj_stop = entry_px * (1.0 - stop_pct / 100.0)

        c_series = close_df[t].dropna()
        if len(c_series) < 25:
            continue
        curr_px = float(c_series.iloc[-1])
        curr_low = float(low_df[t].iloc[-1]) if (t in low_df.columns and pd.notna(low_df[t].iloc[-1])) else curr_px
        ret_pct = (curr_px - entry_px) / entry_px * 100.0
        r_mult = ret_pct / stop_pct

        ema21 = float(c_series.ewm(span=21, adjust=False).mean().iloc[-1])
        v_s = vol_df[t].reindex(c_series.index).fillna(0.0) if t in vol_df.columns else pd.Series(0.0, index=c_series.index)
        prior_vol20 = float(v_s.iloc[-21:-1].mean()) if len(v_s) >= 21 else 0.0
        rel_vol = (float(v_s.iloc[-1]) / prior_vol20) if prior_vol20 > 0 else 1.0

        if curr_low <= adj_stop or curr_px <= adj_stop:
            stop_alerts.append(f"`{t}`({ret_pct:+.1f}%)")
        elif curr_px < ema21 * 0.99 and rel_vol >= 1.3:
            ema_alerts.append(f"`{t}`({ret_pct:+.1f}%)")
        elif r_mult >= 2.0:
            profit_alerts.append(f"`{t}`(+{r_mult:.1f}R / {ret_pct:+.1f}%)")

    lines = []
    if stop_alerts:
        lines.append(f"🔴 **觸損離場**：{', '.join(stop_alerts[:6])}")
    if ema_alerts:
        lines.append(f"🟠 **放量破EMA21**：{', '.join(ema_alerts[:6])}")
    if profit_alerts:
        lines.append(f"💰 **達+2R止盈區**：{', '.join(profit_alerts[:6])}")

    if not lines:
        return ""
    return "🛡️ **近15日主買持倉警示**\n" + "\n".join(lines)
