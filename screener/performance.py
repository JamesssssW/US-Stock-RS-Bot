"""P0 History Integrity & Realistic Out-of-Sample Performance Attribution Module."""

import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

from screener.config import (
    BENCHMARK,
    HISTORY_FILE,
    HISTORY_RETENTION_TRADING_DAYS,
    PERF_TRACK_LOOKBACK_DAYS,
    SLIPPAGE_BPS,
)


def load_previous_history(history_file: str = HISTORY_FILE) -> dict:
    if os.path.exists(history_file):
        try:
            with open(history_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception as e:
            print(f"⚠️ 讀取歷史紀錄失敗：{e}")
    return {}


def save_current_history(
    buy_df: pd.DataFrame,
    watch_df: pd.DataFrame,
    early_df: pd.DataFrame,
    trade_date: str,
    retention_cutoff_date: str | None = None,
    history_file: str = HISTORY_FILE,
    macro_mult: float = 1.0,
) -> dict:
    """Persist official EOD rankings without same-day pollution (P0 Bug #1 Fix).

    CRITICAL FIX:
      Purges any prior records matching `trade_date` across ALL tickers BEFORE inserting
      today's Top 10 / 10 / 10, eliminating same-day re-run accumulation (11–16 records/day bug).
    """
    prev = load_previous_history(history_file)
    updated = {}

    if retention_cutoff_date is None:
        retention_cutoff_date = (
            datetime.now(ZoneInfo("America/New_York")).date() - timedelta(days=140)
        ).strftime('%Y-%m-%d')

    # Step 1: Retain prior history within cutoff, STRICTLY purging existing records for trade_date
    for t, payload in prev.items():
        recs = [
            r for r in payload.get('records', [])
            if isinstance(r, dict)
            and r.get('date', '') >= retention_cutoff_date
            and r.get('date', '') != trade_date
        ]
        if recs:
            updated[t] = {"records": recs[-HISTORY_RETENTION_TRADING_DAYS:]}

    # Step 2: Insert today's clean official records with enriched attribution metadata
    combined = pd.concat([buy_df, watch_df, early_df], ignore_index=True)
    for _, row in combined.iterrows():
        t = row['ticker']
        if pd.notna(row.get('buy_rank')):
            rank = int(row['buy_rank'])
        elif pd.notna(row.get('watch_rank')):
            rank = int(row['watch_rank'])
        else:
            rank = int(row['early_rank'])
        bucket = row['bucket']

        records = list(updated.get(t, {}).get('records', []))
        entry = {
            "date": trade_date,
            "rank": rank,
            "bucket": bucket,
            "rs": int(row['rs_rating']),
            "price": round(float(row['price']), 2),
            "stop_price": round(float(row['stop_price']), 2),
            "stop_pct": round(float(row['stop_pct']), 2),
            "setup_tag": str(row.get('setup_tag', '')),
            "style_tag": str(row.get('style_tag', '')),
            "sector_etf": str(row.get('sector_etf', '')),
            "macro_mult": round(float(macro_mult), 2),
        }

        records = [r for r in records if r.get('date') != trade_date]
        records.append(entry)
        records.sort(key=lambda r: r.get('date', ''))
        updated[t] = {"records": records[-HISTORY_RETENTION_TRADING_DAYS:]}

    with open(history_file, 'w', encoding='utf-8') as f:
        json.dump(updated, f, ensure_ascii=False, indent=2)
    return updated


def get_previous_buy_tickers(prev_history: dict, trade_date: str) -> set[str]:
    """Return the set of tickers that were in the most recent prior trading day's `buy` Top 10."""
    if not prev_history:
        return set()

    prior_dates = set()
    for payload in prev_history.values():
        for r in payload.get('records', []):
            d = r.get('date', '')
            if d and d < trade_date and r.get('bucket') == 'buy':
                prior_dates.add(d)

    if not prior_dates:
        return set()
    latest_prior = max(prior_dates)

    prev_buys = set()
    for t, payload in prev_history.items():
        for r in payload.get('records', []):
            if r.get('date') == latest_prior and r.get('bucket') == 'buy':
                prev_buys.add(t)
    return prev_buys


def calc_recent_buy_performance(
    prev_history: dict,
    open_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    close_df: pd.DataFrame,
    spy_dates: pd.DatetimeIndex,
    trade_date: str,
) -> str:
    """Realistic Out-of-Sample Buy Signal Attribution (P0 Fix).

    Fixes all 4 statistical biases:
      1. Consistent split/dividend-adjusted series (no unadjusted JSON vs adjusted Yahoo mismatch)
      2. Next-day Open[pos+1] realistic entry + 10 bps one-way slippage (eliminates close-to-close look-ahead)
      3. Gap-through stop pricing: min(Open_d, stop_px) instead of optimistic stop_px fill
      4. Tracks 5D / 10D / 20D with Excess Alpha vs SPY, Expectancy (R), Stop Rate, and MFE/MAE
    """
    if not prev_history or close_df.empty or len(spy_dates) < 7:
        return "📈 **近60日主買實盤追蹤**：樣本累積中（待滿 5 個交易日後自動統計）"

    date_strs = [d.strftime('%Y-%m-%d') for d in spy_dates]
    date_to_pos = {ds: idx for idx, ds in enumerate(date_strs)}
    window_start_idx = max(0, len(date_strs) - (PERF_TRACK_LOOKBACK_DAYS + 1))
    window_start_date = date_strs[window_start_idx]
    slip = SLIPPAGE_BPS / 10_000.0
    spy_close = close_df[BENCHMARK] if BENCHMARK in close_df.columns else pd.Series(dtype=float)
    spy_open = open_df[BENCHMARK] if (open_df is not None and BENCHMARK in open_df.columns) else spy_close

    signals = []
    for t, payload in prev_history.items():
        if t not in close_df.columns:
            continue
        buy_recs = [
            r for r in payload.get('records', [])
            if r.get('bucket') == 'buy'
            and window_start_date <= r.get('date', '') < trade_date
            and r.get('date') in date_to_pos
        ]
        buy_recs.sort(key=lambda r: r['date'])

        # De-duplicate consecutive appearances within 5 trading days
        last_sig_pos = None
        for r in buy_recs:
            pos = date_to_pos[r['date']]
            if last_sig_pos is not None and (pos - last_sig_pos) < 5:
                continue

            # Derive split-invariant stop percentage
            stop_pct = r.get('stop_pct')
            if stop_pct is None:
                raw_px = r.get('price')
                raw_sp = r.get('stop_price')
                if raw_px and raw_sp and float(raw_px) > 0:
                    stop_pct = (float(raw_px) - float(raw_sp)) / float(raw_px) * 100.0
                else:
                    stop_pct = None
            else:
                stop_pct = float(stop_pct)

            if stop_pct is not None and (not np.isfinite(stop_pct) or stop_pct <= 0):
                stop_pct = None

            signals.append((t, pos, stop_pct))
            last_sig_pos = pos

    n_bars = len(close_df)
    parts = []
    for horizon in (5, 10, 20):
        rets = []
        alphas = []
        r_mults = []
        mfes = []
        maes = []
        stop_hits = 0
        stop_checked = 0

        for t, pos, stop_pct in signals:
            entry_bar = pos + 1
            exit_bar = pos + horizon
            if exit_bar >= n_bars or entry_bar >= n_bars:
                continue

            # Realistic entry: next session Open (with fallback to signal close) + slippage
            raw_entry = (
                open_df[t].iloc[entry_bar]
                if (open_df is not None and t in open_df.columns and pd.notna(open_df[t].iloc[entry_bar]))
                else close_df[t].iloc[pos]
            )
            exit_px_raw = close_df[t].iloc[exit_bar]
            if pd.isna(raw_entry) or pd.isna(exit_px_raw):
                continue
            raw_entry = float(raw_entry)
            exit_px_raw = float(exit_px_raw)
            if not (np.isfinite(raw_entry) and np.isfinite(exit_px_raw) and raw_entry > 0 and exit_px_raw > 0):
                continue

            entry_px = raw_entry * (1.0 + slip)
            adj_stop = entry_px * (1.0 - stop_pct / 100.0) if stop_pct is not None else None

            # Walk forward day-by-day checking gap-through stops + MFE/MAE
            hit_stop = False
            stop_exit_px = None
            max_fav = -999.0
            max_adv = 999.0

            if adj_stop is not None and t in low_df.columns:
                stop_checked += 1

            for bar in range(entry_bar, exit_bar + 1):
                o_b = float(open_df[t].iloc[bar]) if (open_df is not None and t in open_df.columns and pd.notna(open_df[t].iloc[bar])) else float(close_df[t].iloc[bar])
                h_b = float(high_df[t].iloc[bar]) if (high_df is not None and t in high_df.columns and pd.notna(high_df[t].iloc[bar])) else o_b
                l_b = float(low_df[t].iloc[bar]) if (low_df is not None and t in low_df.columns and pd.notna(low_df[t].iloc[bar])) else o_b

                if np.isfinite(h_b):
                    max_fav = max(max_fav, (h_b - entry_px) / entry_px * 100.0)
                if np.isfinite(l_b):
                    max_adv = min(max_adv, (l_b - entry_px) / entry_px * 100.0)

                if adj_stop is not None and not hit_stop:
                    # On days after entry, an overnight gap below stop fills at open (gap-through realism)
                    if bar > entry_bar and np.isfinite(o_b) and o_b <= adj_stop:
                        hit_stop = True
                        stop_exit_px = o_b * (1.0 - slip)
                        stop_hits += 1
                        break
                    elif np.isfinite(l_b) and l_b <= adj_stop:
                        hit_stop = True
                        stop_exit_px = adj_stop * (1.0 - slip)
                        stop_hits += 1
                        break

            final_exit = stop_exit_px if hit_stop else (exit_px_raw * (1.0 - slip))
            realized_ret = (final_exit - entry_px) / entry_px * 100.0
            if not np.isfinite(realized_ret):
                continue

            rets.append(realized_ret)
            if max_fav > -900:
                mfes.append(max_fav)
            if max_adv < 900:
                maes.append(max_adv)
            if stop_pct is not None and stop_pct > 0:
                r_mults.append(realized_ret / stop_pct)

            # SPY benchmark over identical entry_bar..exit_bar window
            if len(spy_close) > exit_bar and pd.notna(spy_open.iloc[entry_bar]) and pd.notna(spy_close.iloc[exit_bar]):
                s_in = float(spy_open.iloc[entry_bar])
                s_out = float(spy_close.iloc[exit_bar])
                if s_in > 0 and s_out > 0:
                    spy_ret = (s_out - s_in) / s_in * 100.0
                    alphas.append(realized_ret - spy_ret)

        if rets:
            win_rate = sum(1 for x in rets if x > 0) / len(rets) * 100.0
            avg_ret = float(np.mean(rets))
            alpha_txt = f" · α {float(np.mean(alphas)):+.1f}%" if alphas else ""
            exp_txt = f" · {float(np.mean(r_mults)):+.2f}R" if r_mults else ""
            stop_txt = f" · 損 {stop_hits / stop_checked * 100.0:.0f}%" if stop_checked > 0 else ""
            mfe_txt = f" · MFE/MAE {float(np.mean(mfes)):+.1f}/{float(np.mean(maes)):+.1f}%" if (mfes and maes and horizon == 10) else ""
            parts.append(f"{horizon}D 勝{win_rate:.0f}% · 報{avg_ret:+.1f}%{alpha_txt}{exp_txt}{stop_txt}{mfe_txt} (n={len(rets)})")

    if not parts:
        return "📈 **近60日主買實盤追蹤（次日開盤+10bps滑點）**：樣本累積中"
    return "📈 **近60日主買實盤追蹤（次日開盤+10bps滑點）**\n-# " + "\n-# ".join(parts)
