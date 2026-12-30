"""P2 Multi-Factor Fundamental, PEAD Earnings Revision, Crowding & Red-Flag Module.

Designed specifically for shortlisted candidates (Top 35-65 tickers) so runtime overhead stays low (~15-25s)
while bringing /fin-idea-generation institutional quality/growth/valuation/red-flag discipline into US-Stock-RS-Bot.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import time
import numpy as np
import pandas as pd
import yfinance as yf

from screener.config import (
    EARNINGS_DEMOTE_TRADING_DAYS,
    EARNINGS_WARN_TRADING_DAYS,
    FUNDAMENTAL_WORKERS,
)


def count_trading_days_between(start_d: date, end_d: date) -> int:
    """Count NYSE-approximate weekdays (trading days) from start_d to end_d (inclusive of end_d if future)."""
    if end_d <= start_d:
        return 0
    return int(np.busday_count(start_d.isoformat(), end_d.isoformat()))


def _safe_float(val, default=None):
    try:
        if val is None or pd.isna(val):
            return default
        f = float(val)
        return f if np.isfinite(f) else default
    except Exception:
        return default


def _parse_earnings_countdown(tk, today_ny: date) -> tuple[str, bool, int | None, str | None]:
    """Return (display_note, is_warn, trading_days_left, next_date_str) using trading days."""
    try:
        cal = tk.calendar
        earn_dates = []
        if isinstance(cal, dict):
            raw_ed = cal.get('Earnings Date')
            if isinstance(raw_ed, (list, tuple)):
                earn_dates = list(raw_ed)
            elif raw_ed is not None:
                earn_dates = [raw_ed]
        elif isinstance(cal, pd.DataFrame) and not cal.empty:
            if 'Earnings Date' in cal.index:
                earn_dates = list(cal.loc['Earnings Date'].values)

        valid_dates = []
        for ed in earn_dates:
            if isinstance(ed, datetime):
                d = ed.date()
            elif isinstance(ed, pd.Timestamp):
                d = ed.date()
            elif isinstance(ed, date):
                d = ed
            else:
                continue
            if d >= today_ny:
                tdays = count_trading_days_between(today_ny, d)
                valid_dates.append((tdays, d))

        if valid_dates:
            valid_dates.sort(key=lambda x: x[0])
            tdays_left, next_d = valid_dates[0]
            d_str = next_d.strftime('%m/%d')
            if tdays_left <= EARNINGS_WARN_TRADING_DAYS:
                return f"🚨財報剩{tdays_left}交易日({d_str})", True, tdays_left, next_d.isoformat()
            elif tdays_left <= 12:
                return f"📅財報 {d_str}", False, tdays_left, next_d.isoformat()
            return "", False, tdays_left, next_d.isoformat()
    except Exception:
        pass
    return "", False, None, None


def _parse_latest_pead_surprise(tk) -> float | None:
    """Extract latest quarterly EPS surprise % (Post-Earnings Announcement Drift signal)."""
    try:
        eh = tk.earnings_history
        if isinstance(eh, pd.DataFrame) and not eh.empty:
            col = next((c for c in eh.columns if 'surprise' in str(c).lower()), None)
            if col:
                vals = pd.to_numeric(eh[col], errors='coerce').dropna()
                if not vals.empty:
                    raw = float(vals.iloc[-1])
                    # yfinance surprisePercent is decimal (e.g., 0.12 = +12%)
                    return raw * 100.0 if abs(raw) <= 3.0 else raw
    except Exception:
        pass
    return None


def _parse_insider_signal(tk, today_ny: date) -> str:
    """Check last-90D insider buy/sell clusters from yfinance insider_transactions."""
    try:
        ins = tk.insider_transactions
        if not isinstance(ins, pd.DataFrame) or ins.empty:
            return ""

        date_col = next((c for c in ins.columns if 'date' in str(c).lower()), None)
        text_col = next((c for c in ins.columns if 'text' in str(c).lower() or 'transaction' in str(c).lower()), None)
        val_col = next((c for c in ins.columns if 'value' in str(c).lower()), None)
        if not date_col or not text_col:
            return ""

        cutoff = pd.Timestamp(today_ny - timedelta(days=90))
        dates = pd.to_datetime(ins[date_col], errors='coerce')
        if hasattr(dates.dt, 'tz') and dates.dt.tz is not None:
            dates = dates.dt.tz_localize(None)
        recent = ins[dates >= cutoff]
        if recent.empty:
            return ""

        buys, sells = 0, 0
        buy_val, sell_val = 0.0, 0.0
        for _, row in recent.iterrows():
            txt = str(row.get(text_col, '')).lower()
            val = _safe_float(row.get(val_col), 0.0) or 0.0
            if 'purchase' in txt or 'buy' in txt:
                buys += 1
                buy_val += val
            elif 'sale' in txt or 'sell' in txt:
                sells += 1
                sell_val += val

        if buys >= 2 and buy_val >= 250_000 and buys >= sells:
            return "🟢內部人增持"
        if sells >= 6 and buys == 0 and sell_val >= 10_000_000:
            return "🚩內部人密集減持"
    except Exception:
        pass
    return ""


def score_fundamentals(metrics: dict, macro_mult: float = 1.0) -> tuple[float, list[str], str]:
    """Convert raw fundamental/PEAD/crowding metrics into a 0–20 score, red flags, and concise card summary.

    Scheme C Regime Adaptation:
      - In Full Bull (macro_mult=1.0): Growth + PEAD carry higher weight (Minervini CAN SLIM).
      - In Caution/Bear (macro_mult<=0.75): Quality (ROE, FCF Margin, Valuation Sanity) carries higher weight.
    """
    rev_g = metrics.get('rev_growth_pct')
    eps_g = metrics.get('eps_growth_pct')
    roe = metrics.get('roe_pct')
    fcf_m = metrics.get('fcf_margin_pct')
    op_m = metrics.get('op_margin_pct')
    fwd_pe = metrics.get('fwd_pe')
    surprise = metrics.get('eps_surprise_pct')
    short_pct = metrics.get('short_pct_float')
    insider_sig = metrics.get('insider_signal', '')

    # Neutral baseline = 10.0 out of 20.0 (so missing Yahoo fields never unfairly penalize a stock)
    growth_pts = 0.0
    quality_pts = 0.0
    pead_pts = 0.0
    red_flags = []
    summary_parts = []

    # 1. Growth & Acceleration (CAN SLIM C & A)
    if rev_g is not None:
        summary_parts.append(f"營收{rev_g:+.0f}%")
        if rev_g >= 25.0:
            growth_pts += 3.5
        elif rev_g >= 15.0:
            growth_pts += 2.2
        elif rev_g >= 5.0:
            growth_pts += 0.8
        elif rev_g <= -5.0:
            growth_pts -= 2.5
            red_flags.append("營收萎縮")

    if eps_g is not None:
        summary_parts.append(f"EPS{eps_g:+.0f}%")
        if eps_g >= 30.0:
            growth_pts += 3.5
        elif eps_g >= 15.0:
            growth_pts += 2.0
        elif eps_g <= -15.0:
            growth_pts -= 2.0

    # 2. Quality & FCF Compounder metrics
    if roe is not None:
        if abs(roe) <= 200:
            summary_parts.append(f"ROE {roe:.0f}%")
        if roe >= 20.0:
            quality_pts += 2.8
        elif roe >= 12.0:
            quality_pts += 1.5
        elif roe < 0.0:
            quality_pts -= 1.8

    if fcf_m is not None:
        if fcf_m >= 15.0:
            quality_pts += 2.5
        elif fcf_m >= 5.0:
            quality_pts += 1.2
        elif fcf_m <= -15.0:
            quality_pts -= 2.2
            red_flags.append("負現金流")

    if op_m is not None and op_m <= -15.0:
        quality_pts -= 1.5
        if rev_g is not None and rev_g < 15.0:
            red_flags.append("深度虧損")

    # 3. Valuation Sanity
    if fwd_pe is not None and 0 < fwd_pe < 300:
        summary_parts.append(f"FwdPE {fwd_pe:.0f}x")
        if fwd_pe <= 22.0:
            quality_pts += 1.2
        elif fwd_pe >= 80.0 and (rev_g is None or rev_g < 25.0):
            quality_pts -= 1.5
            red_flags.append("估值偏貴")

    # 4. PEAD Earnings Surprise
    if surprise is not None:
        if surprise >= 8.0:
            pead_pts += 3.0
            summary_parts.append(f"🔥Beat{surprise:+.0f}%")
        elif surprise >= 2.0:
            pead_pts += 1.5
            summary_parts.append(f"Beat{surprise:+.0f}%")
        elif surprise <= -5.0:
            pead_pts -= 2.5
            red_flags.append(f"財報Miss({surprise:+.0f}%)")

    # 5. Crowding & Insider Signals
    if short_pct is not None and short_pct >= 15.0:
        summary_parts.append(f"空單{short_pct:.0f}%")
        if rev_g is not None and rev_g < 0:
            quality_pts -= 1.5
            red_flags.append("高空單+衰退")

    if insider_sig == "🟢內部人增持":
        quality_pts += 1.5
        summary_parts.append(insider_sig)
    elif insider_sig == "🚩內部人密集減持":
        quality_pts -= 1.5
        red_flags.append("內部人減持")

    # Scheme C Regime Weighting
    if macro_mult >= 0.99:
        raw_adj = (growth_pts * 1.15) + (quality_pts * 0.85) + (pead_pts * 1.10)
    elif macro_mult >= 0.74:
        raw_adj = (growth_pts * 1.00) + (quality_pts * 1.05) + (pead_pts * 1.00)
    else:
        raw_adj = (growth_pts * 0.80) + (quality_pts * 1.35) + (pead_pts * 0.90)

    final_score = float(np.clip(10.0 + raw_adj, 0.0, 20.0))

    # Preserve high-signal tags (red flags & PEAD) while keeping card compact
    if red_flags:
        flag_str = f"🚩{'/'.join(red_flags[:2])}"
        summary_str = " · ".join(summary_parts[:4] + [flag_str])
    else:
        summary_str = " · ".join(summary_parts[:5])
    return final_score, red_flags, summary_str


def fetch_stock_fundamentals_and_earnings(ticker: str, today_ny: date | None = None) -> dict:
    """Fetch earnings countdown (trading days) + multi-factor fundamentals for one candidate."""
    if today_ny is None:
        today_ny = datetime.now(ZoneInfo("America/New_York")).date()

    result = {
        'ticker': ticker,
        'earnings_note': '',
        'earnings_warn': False,
        'earnings_trading_days': None,
        'earnings_date': None,
        'rev_growth_pct': None,
        'eps_growth_pct': None,
        'roe_pct': None,
        'fcf_margin_pct': None,
        'op_margin_pct': None,
        'fwd_pe': None,
        'ev_ebitda': None,
        'short_pct_float': None,
        'eps_surprise_pct': None,
        'insider_signal': '',
    }

    try:
        tk = yf.Ticker(ticker)
        note, is_warn, tdays, edate = _parse_earnings_countdown(tk, today_ny)
        result['earnings_note'] = note
        result['earnings_warn'] = is_warn
        result['earnings_trading_days'] = tdays
        result['earnings_date'] = edate

        info = tk.info or {}
        if isinstance(info, dict) and info:
            rg = _safe_float(info.get('revenueGrowth'))
            eg = _safe_float(info.get('earningsQuarterlyGrowth'))
            if eg is None:
                eg = _safe_float(info.get('earningsGrowth'))
            roe = _safe_float(info.get('returnOnEquity'))
            opm = _safe_float(info.get('operatingMargins'))
            fcf = _safe_float(info.get('freeCashflow'))
            tot_rev = _safe_float(info.get('totalRevenue'))
            fpe = _safe_float(info.get('forwardPE'))
            eve = _safe_float(info.get('enterpriseToEbitda'))
            spf = _safe_float(info.get('shortPercentOfFloat'))

            result['rev_growth_pct'] = rg * 100.0 if rg is not None else None
            result['eps_growth_pct'] = eg * 100.0 if eg is not None else None
            result['roe_pct'] = roe * 100.0 if roe is not None else None
            result['op_margin_pct'] = opm * 100.0 if opm is not None else None
            if fcf is not None and tot_rev is not None and tot_rev > 0:
                result['fcf_margin_pct'] = (fcf / tot_rev) * 100.0
            result['fwd_pe'] = fpe if (fpe is not None and fpe > 0) else None
            result['ev_ebitda'] = eve if (eve is not None and eve > 0) else None
            result['short_pct_float'] = spf * 100.0 if spf is not None else None

        result['eps_surprise_pct'] = _parse_latest_pead_surprise(tk)
        result['insider_signal'] = _parse_insider_signal(tk, today_ny)
    except Exception:
        pass

    return result


def fetch_fundamentals_batch(
    tickers: list[str],
    macro_mult: float = 1.0,
    max_workers: int = FUNDAMENTAL_WORKERS,
) -> dict[str, dict]:
    """Fetch earnings + fundamentals concurrently for shortlisted tickers (graceful on error)."""
    unique_tickers = list(dict.fromkeys(tickers))
    if not unique_tickers:
        return {}

    today_ny = datetime.now(ZoneInfo("America/New_York")).date()
    cache = {}

    def _worker(sym: str) -> dict:
        data = fetch_stock_fundamentals_and_earnings(sym, today_ny=today_ny)
        time.sleep(0.08)  # gentle pacing against Yahoo rate limits
        return data

    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(unique_tickers)))) as pool:
        future_map = {pool.submit(_worker, sym): sym for sym in unique_tickers}
        for fut in as_completed(future_map):
            sym = future_map[fut]
            try:
                data = fut.result()
            except Exception:
                data = {'ticker': sym, 'earnings_note': '', 'earnings_warn': False, 'earnings_trading_days': None}
            f_score, flags, summary = score_fundamentals(data, macro_mult=macro_mult)
            data['fund_score'] = f_score
            data['fund_red_flags'] = flags
            data['fund_summary'] = summary
            data['earnings_demote'] = (
                data.get('earnings_trading_days') is not None
                and data['earnings_trading_days'] <= EARNINGS_DEMOTE_TRADING_DAYS
            )
            cache[sym] = data

    return cache
