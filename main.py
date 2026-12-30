import argparse
import io
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from screener.config import (
    ATR_MULTIPLIER,
    ATR_PERIOD,
    BENCHMARK,
    BREAKOUT_MIN_CLOSE_POS,
    BUY_CANDIDATE_BUFFER,
    BUY_ZONE_HARD_MAX_PCT,
    BUY_ZONE_HARD_MIN_PCT,
    BUY_ZONE_MAX_ATR,
    BUY_ZONE_MIN_ATR,
    CHURNING_MAX_CLOSE_POS,
    CHURNING_MIN_REL_VOL,
    CREDIT_HY_ETF,
    CREDIT_TREASURY_ETF,
    DISCORD_EMBED_DESC_LIMIT,
    DIST_DAY_ATR_MULT,
    DIST_DAY_LOOKBACK,
    DIST_DAY_MAX_CLOSE_POS,
    DIST_DAY_VOL_RATIO,
    DOWNLOAD_BATCH_SIZE,
    DOWNLOAD_BATCH_SLEEP,
    DOWNLOAD_LOOKBACK_DAYS,
    DUPLICATE_SHARE_CLASSES,
    EARLY_BUY_MAX_EXT_ATR,
    EARLY_BUY_MAX_EXT_PCT,
    EARLY_CANDIDATE_BUFFER,
    EARLY_EMA21_SLOPE_DAYS,
    EARLY_MAX_DIST_HIGH_PCT,
    EARLY_MIN_ABOVE_LOW_PCT,
    EARLY_MIN_EXCESS_1M_PCT,
    EARLY_RS_MAX,
    EARLY_RS_MIN,
    EARNINGS_DEMOTE_TRADING_DAYS,
    EMA21_PULLBACK_MAX_ATR,
    EQUAL_WEIGHT_BENCHMARK,
    HISTORY_RETENTION_TRADING_DAYS,
    HYSTERESIS_CONTINUITY_BONUS,
    MA_FILTER_MIN_ATR_PCT,
    MA_FILTER_MIN_RANGE_10D_PCT,
    MAX_DIST_52W_HIGH_PCT,
    MAX_PAIRWISE_CORR,
    MAX_RETRY_MISSING,
    MAX_SECTOR_IN_TOP_BUY,
    MAX_SINGLE_POS_PCT,
    MIN_ABOVE_52W_LOW_PCT,
    MIN_AVG_DOLLAR_VOL,
    MIN_PRICE,
    MIN_RS_RATING,
    MIN_UNIVERSE_SIZE,
    OFFICIAL_HISTORY_SESSIONS,
    PULLBACK_MAX_DOWN_VOL,
    PULLBACK_MIN_CLOSE_POS,
    QQQ_BENCHMARK,
    QUADRANT_META,
    RISK_PER_TRADE_PCT,
    RS_BLUE_DOT_MIN_DIST,
    RS_LINE_HIGH_TOLERANCE,
    SECTOR_ETFS,
    SECTOR_QUAD_BONUS,
    SMALLCAP_BENCHMARK,
    SUB_INDUSTRY_ETFS,
    TOP_BUY_COUNT,
    TOP_EARLY_COUNT,
    TOP_WATCH_COUNT,
    UD_VOL_RATIO_ACCUM,
    UNIVERSE_CACHE_FILE,
    VCP_BBW_PCTILE_MAX,
    VCP_MAX_DIST_HIGH_PCT,
    VCP_RANGE_RATIO_MAX,
    VCP_REL_VOL_DRY_MAX,
    VIX3M_TICKER,
    VIX_TICKER,
    WATCH_CANDIDATE_BUFFER,
)
from screener.factors import (
    classify_style_tag,
    compute_internal_breadth,
    compute_intraday_vol_progress,
    compute_scheme_c_rs,
    count_ibd_distribution_days,
    get_regime_rs_weights,
)
from screener.fundamentals import fetch_fundamentals_batch
from screener.performance import (
    calc_recent_buy_performance,
    get_previous_buy_tickers,
    load_previous_history,
    save_current_history,
)
from screener.risk import (
    build_exit_alerts,
    compute_hybrid_stop,
    compute_portfolio_risk_summary,
    select_diversified_top_buy,
)
from screener.thematic import (
    THEMATIC_VALUE_CHAIN,
    annotate_second_order_beneficiaries,
    detect_hot_themes,
    get_thematic_meta,
)


# ==========================================
# 1. 行業映射與美股黃金甜區股票池（含本地快取回退保護）
# ==========================================
def map_sector_text_to_etf(raw_text):
    """將 Wikipedia 嘅 GICS / ICB 行業名稱統一對應至 11 檔板塊 ETF"""
    s = str(raw_text).strip().lower()
    if not s or s == 'nan':
        return None
    if 'technology' in s:
        return 'XLK'
    if 'financial' in s:
        return 'XLF'
    if 'health' in s:
        return 'XLV'
    if 'discretionary' in s or 'cyclical' in s:
        return 'XLY'
    if 'staples' in s or 'defensive' in s:
        return 'XLP'
    if 'energy' in s:
        return 'XLE'
    if 'industrial' in s:
        return 'XLI'
    if 'utilit' in s:
        return 'XLU'
    if 'material' in s:
        return 'XLB'
    if 'real estate' in s:
        return 'XLRE'
    if 'communication' in s or 'telecom' in s:
        return 'XLC'
    return None


def _load_universe_cache(cache_file=UNIVERSE_CACHE_FILE):
    if os.path.exists(cache_file):
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            u = data.get('universe', [])
            m = data.get('ticker_sector_map', {})
            if isinstance(u, list) and isinstance(m, dict) and len(u) >= MIN_UNIVERSE_SIZE:
                return set(u), dict(m)
        except Exception as e:
            print(f"⚠️ 讀取股票池快取失敗：{e}")
    return set(), {}


def _save_universe_cache(universe, ticker_sector_map, cache_file=UNIVERSE_CACHE_FILE):
    try:
        payload = {
            'updated_at': datetime.now(timezone.utc).isoformat(),
            'universe': universe,
            'ticker_sector_map': ticker_sector_map,
        }
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception as e:
        print(f"⚠️ 寫入股票池快取失敗（略過）：{e}")


def fetch_us_stock_universe(cache_file=UNIVERSE_CACHE_FILE):
    """從 Wikipedia 抓取 S&P 500 + S&P 400 + Nasdaq 100 及行業，異常時自動回退至本地快取"""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; StockRSBot/2.0)"}
    tickers_set = set()
    ticker_sector_map = {}

    sources = [
        ("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", "Symbol"),
        ("https://en.wikipedia.org/wiki/List_of_S%26P_400_companies", "Symbol"),
        ("https://en.wikipedia.org/wiki/Nasdaq-100", "Ticker"),
    ]

    for url, col_hint in sources:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            resp.raise_for_status()
            tables = pd.read_html(io.StringIO(resp.text))
            for tbl in tables:
                cols = [str(c) for c in tbl.columns]
                sym_col = next((c for c in cols if col_hint.lower() in c.lower() or "symbol" in c.lower()), None)
                if not sym_col or len(tbl) < 80:
                    continue

                sec_col = next((c for c in cols if "gics sector" in c.lower()), None)
                if not sec_col:
                    sec_col = next(
                        (
                            c for c in cols
                            if ("sector" in c.lower() or "icb" in c.lower() or "industry" in c.lower())
                            and "sub" not in c.lower()
                        ),
                        None,
                    )

                for _, r in tbl.iterrows():
                    raw_sym = r.get(sym_col)
                    if pd.isna(raw_sym):
                        continue
                    clean = str(raw_sym).strip().upper().replace('.', '-')
                    if not (clean and len(clean) <= 6 and clean.replace('-', '').isalpha()):
                        continue

                    tickers_set.add(clean)
                    if sec_col and clean not in ticker_sector_map:
                        etf_code = map_sector_text_to_etf(r.get(sec_col))
                        if etf_code:
                            ticker_sector_map[clean] = etf_code
                break
        except Exception as e:
            print(f"⚠️ 抓取成分股來源失敗 ({url}): {e}")

    # Wikipedia 故障保護：若抓回檔數過少，自動回退至本地快取
    if len(tickers_set) < MIN_UNIVERSE_SIZE:
        cached_u, cached_m = _load_universe_cache(cache_file)
        if cached_u:
            print(f"🛟 Wikipedia 抓取僅得 {len(tickers_set)} 檔，已合併本地快取回退池（{len(cached_u)} 檔）")
            tickers_set.update(cached_u)
            for k, v in cached_m.items():
                ticker_sector_map.setdefault(k, v)

    for sym, meta in THEMATIC_VALUE_CHAIN.items():
        tickers_set.add(sym)
        sec_etf = meta.get('sector_etf')
        if sec_etf in SECTOR_ETFS:
            ticker_sector_map[sym] = sec_etf

    for dup in DUPLICATE_SHARE_CLASSES:
        tickers_set.discard(dup)

    universe = sorted(tickers_set)
    if len(universe) >= MIN_UNIVERSE_SIZE:
        _save_universe_cache(universe, ticker_sector_map, cache_file)

    print(
        f"✅ 成功載入美股黃金甜區監控池（S&P500+400+NDX100+15主題價值鏈）：共 {len(universe)} 檔"
        f"（含 {len(THEMATIC_VALUE_CHAIN)} 檔精選主題股｜已匹配行業 {len(ticker_sector_map)} 檔）"
    )
    return universe, ticker_sector_map


# ==========================================
# 2. 分批安全下載約 15 個月完整 OHLCV（新增 Open 欄位 + 美東日期基準）
# ==========================================
def download_ohlcv_in_batches(
    ticker_list,
    batch_size=DOWNLOAD_BATCH_SIZE,
    sleep_sec=DOWNLOAD_BATCH_SLEEP,
    lookback_days=DOWNLOAD_LOOKBACK_DAYS,
):
    """分批下載約 15 個月完整 OHLCV 數據，限制並發並自動分段補抓失敗標的"""
    ny_today = datetime.now(ZoneInfo("America/New_York")).date()
    start_str = (ny_today - timedelta(days=lookback_days)).strftime('%Y-%m-%d')
    open_parts, close_parts, high_parts, low_parts, vol_parts = [], [], [], [], []

    def _fetch_chunk(chunk, threads_opt):
        raw = yf.download(
            chunk,
            start=start_str,
            progress=False,
            auto_adjust=True,
            threads=threads_opt,
        )
        if raw is None or raw.empty:
            return
        if isinstance(raw.columns, pd.MultiIndex):
            open_parts.append(raw['Open'])
            close_parts.append(raw['Close'])
            high_parts.append(raw['High'])
            low_parts.append(raw['Low'])
            vol_parts.append(raw['Volume'])
        else:
            sym = chunk[0]
            open_parts.append(raw[['Open']].rename(columns={'Open': sym}))
            close_parts.append(raw[['Close']].rename(columns={'Close': sym}))
            high_parts.append(raw[['High']].rename(columns={'High': sym}))
            low_parts.append(raw[['Low']].rename(columns={'Low': sym}))
            vol_parts.append(raw[['Volume']].rename(columns={'Volume': sym}))

    def _merge(parts):
        cleaned = [p.dropna(axis=1, how='all') for p in parts if p is not None and not p.empty]
        if not cleaned:
            return pd.DataFrame()
        df = pd.concat(cleaned, axis=1)
        df.index = pd.to_datetime(df.index).tz_localize(None)
        return df.loc[:, ~df.columns.duplicated(keep='last')]

    print(f"📅 行情起始日期：{start_str}（美東基準約 15 個月，完整 OHLCV 支援方案 C RS 與實盤歸因）")
    for i in range(0, len(ticker_list), batch_size):
        chunk = ticker_list[i:i + batch_size]
        print(f"正在下載第 {i + 1}–{min(i + batch_size, len(ticker_list))} 檔行情...")
        try:
            _fetch_chunk(chunk, threads_opt=4)
        except Exception as e:
            print(f"⚠️ 批次 {i // batch_size + 1} 下載異常：{e}")

        if i + batch_size < len(ticker_list):
            time.sleep(sleep_sec)

    open_df = _merge(open_parts)
    close_df = _merge(close_parts)
    high_df = _merge(high_parts)
    low_df = _merge(low_parts)
    vol_df = _merge(vol_parts)

    if close_df.empty:
        raise RuntimeError("❌ Yahoo Finance 全部批次下載失敗，無可用數據。")

    missing_syms = [
        t for t in ticker_list
        if t not in close_df.columns or close_df[t].dropna().empty
    ]
    if missing_syms and len(missing_syms) <= MAX_RETRY_MISSING:
        print(f"🔄 正在單線程分段補抓 {len(missing_syms)} 檔下載失敗標的：{', '.join(missing_syms)}")
        for j in range(0, len(missing_syms), 20):
            retry_chunk = missing_syms[j:j + 20]
            time.sleep(1.0)
            try:
                _fetch_chunk(retry_chunk, threads_opt=False)
            except Exception as e:
                print(f"⚠️ 補抓分段失敗（已略過）：{e}")
        open_df = _merge(open_parts)
        close_df = _merge(close_parts)
        high_df = _merge(high_parts)
        low_df = _merge(low_parts)
        vol_df = _merge(vol_parts)

    return open_df, close_df, high_df, low_df, vol_df


# ==========================================
# 3. 11 大板塊 + 14 大二級子行業 RRG 與多維大市 Regime 濾網
# ==========================================
def calc_rrg_states(close_df, etf_name_map):
    """用 EMA 100 軸標準化 RRG 判定板塊／二級子行業強弱象限"""
    spy_s = close_df[BENCHMARK].dropna()
    states = {}

    for etf, zh_name in etf_name_map.items():
        if etf not in close_df.columns:
            continue
        aligned = pd.concat([close_df[etf].rename('a'), spy_s.rename('b')], axis=1, join='inner').dropna()
        aligned = aligned[(aligned['a'] > 0) & (aligned['b'] > 0)]
        if len(aligned) < 40:
            continue

        rel = aligned['a'] / aligned['b']
        raw_ratio = 100.0 * (rel.ewm(span=10, adjust=False).mean() / rel.ewm(span=40, adjust=False).mean())
        raw_mom = 100.0 * (raw_ratio.ewm(span=5, adjust=False).mean() / raw_ratio.ewm(span=15, adjust=False).mean())

        ratio_std = raw_ratio.rolling(60, min_periods=20).std().fillna(1.0).clip(lower=0.30)
        mom_std = raw_mom.rolling(60, min_periods=20).std().fillna(0.50).clip(lower=0.15)

        ratio_z = float(((raw_ratio - 100.0) / ratio_std).iloc[-1])
        mom_z = float(((raw_mom - 100.0) / mom_std).iloc[-1])
        if not (np.isfinite(ratio_z) and np.isfinite(mom_z)):
            continue

        if ratio_z >= 0 and mom_z >= 0:
            quad = 'Leading'
        elif ratio_z < 0 and mom_z >= 0:
            quad = 'Improving'
        elif ratio_z >= 0 and mom_z < 0:
            quad = 'Weakening'
        else:
            quad = 'Lagging'

        emoji, quad_zh = QUADRANT_META[quad]
        states[etf] = {
            'etf': etf,
            'name': zh_name,
            'quadrant': quad,
            'emoji': emoji,
            'quad_zh': quad_zh,
            'ratio_z': ratio_z,
            'bonus': SECTOR_QUAD_BONUS[quad],
        }

    return states


def build_macro_header(
    close_df,
    vol_df,
    raw_vix,
    raw_vix3m,
    trade_date,
    sector_states,
    sub_sector_states,
    breadth_stats,
    intraday_meta,
    session_label="",
):
    """多維機構級大市濾網（SPY / RSP / VIX期限 / 內部廣度 / IBD派發日 / HYG信用利差 + 方案C自適應）"""
    spy_s = close_df[BENCHMARK].dropna()
    spy_sma200 = float(spy_s.rolling(200).mean().iloc[-1])
    spy_sma50 = float(spy_s.rolling(50).mean().iloc[-1])
    spy_now = float(spy_s.iloc[-1])

    spy_above_200 = spy_now >= spy_sma200
    spy_above_50 = spy_now >= spy_sma50
    if spy_above_50 and spy_above_200:
        spy_emoji, spy_state = "🟢", "強勢多頭 (企穩 50/200MA)"
    elif spy_above_200:
        spy_emoji, spy_state = "🟡", "震盪整理 (破 50MA 守 200MA)"
    else:
        spy_emoji, spy_state = "🔴", "空頭警戒 (跌破 200MA，嚴控倉位)"

    rsp_line = ""
    rsp_weak = False
    if EQUAL_WEIGHT_BENCHMARK in close_df.columns:
        rsp_s = close_df[EQUAL_WEIGHT_BENCHMARK].dropna()
        if len(rsp_s) >= 50:
            rsp_now = float(rsp_s.iloc[-1])
            rsp_sma50 = float(rsp_s.rolling(50).mean().iloc[-1])
            rsp_weak = rsp_now < rsp_sma50
            rsp_e = "🟢" if not rsp_weak else "🟠"
            rsp_t = "企穩 50MA" if not rsp_weak else "弱於 50MA"
            rsp_line = f"\n{rsp_e} **RSP 等權** · {rsp_t}"

    # VIX 與 VIX3M（新增日期新鮮度對齊檢查，防過期期限比）
    vix_line = ""
    vix_elevated = False
    vix_inverted = False
    trade_dt = pd.Timestamp(trade_date)
    if raw_vix is not None and not raw_vix.empty:
        v_now = float(raw_vix.iloc[-1])
        v_prev = float(raw_vix.iloc[-2]) if len(raw_vix) >= 2 else v_now
        v_chg = ((v_now - v_prev) / v_prev * 100.0) if v_prev > 0 else 0.0
        v_emoji = "🟢" if v_now < 15 else ("🟡" if v_now < 20 else ("🟠" if v_now < 30 else "🔴"))
        vix_elevated = v_now >= 20.0

        term_txt = ""
        if raw_vix3m is not None and not raw_vix3m.empty:
            aligned = pd.concat([raw_vix.rename('v'), raw_vix3m.rename('v3')], axis=1, join='inner').dropna()
            aligned = aligned[aligned['v3'] > 0]
            if not aligned.empty and abs((trade_dt - aligned.index[-1]).days) <= 4:
                ratio = float((aligned['v'] / aligned['v3']).iloc[-1])
                vix_inverted = ratio >= 1.0
                t_tag = "倒掛⚠️" if vix_inverted else "正價差"
                term_txt = f" · 期限比 `{ratio:.2f}` ({t_tag})"

        vix_line = f"\n{v_emoji} **VIX** `{v_now:.2f}` (`{v_chg:+.1f}%`){term_txt}"

    # P2: 內部市場廣度 + IBD 派發日計數 + HYG/IEF 高收益債信用利差
    spy_dist_days = count_ibd_distribution_days(close_df[BENCHMARK], vol_df[BENCHMARK]) if BENCHMARK in vol_df.columns else 0
    qqq_dist_days = (
        count_ibd_distribution_days(close_df[QQQ_BENCHMARK], vol_df[QQQ_BENCHMARK])
        if (QQQ_BENCHMARK in close_df.columns and QQQ_BENCHMARK in vol_df.columns)
        else 0
    )
    heavy_dist_pressure = (spy_dist_days >= 5) or (qqq_dist_days >= 6)

    credit_weak = False
    credit_txt = ""
    if CREDIT_HY_ETF in close_df.columns and CREDIT_TREASURY_ETF in close_df.columns:
        hy_pair = pd.concat(
            [close_df[CREDIT_HY_ETF].rename('hy'), close_df[CREDIT_TREASURY_ETF].rename('tr')],
            axis=1,
            join='inner',
        ).dropna()
        hy_pair = hy_pair[(hy_pair['hy'] > 0) & (hy_pair['tr'] > 0)]
        if len(hy_pair) >= 50:
            cr_ratio = hy_pair['hy'] / hy_pair['tr']
            credit_weak = float(cr_ratio.iloc[-1]) < float(cr_ratio.rolling(50).mean().iloc[-1])
            credit_txt = "信用偏緊🟠" if credit_weak else "信用穩健🟢"

    breadth_line = ""
    breadth_weak = False
    if breadth_stats:
        p50 = breadth_stats.get('pct_above_50', np.nan)
        p200 = breadth_stats.get('pct_above_200', np.nan)
        nh = breadth_stats.get('nh_cnt', 0)
        nl = breadth_stats.get('nl_cnt', 0)
        if np.isfinite(p50):
            breadth_weak = p50 < 35.0
            b_emoji = "🟢" if p50 >= 55 else ("🟡" if p50 >= 35 else "🔴")
            p200_txt = f" · >200MA `{p200:.0f}%`" if np.isfinite(p200) else ""
            dist_txt = f" · 派發日 SPY `{spy_dist_days}` / QQQ `{qqq_dist_days}`"
            cr_seg = f" · {credit_txt}" if credit_txt else ""
            breadth_line = f"\n{b_emoji} **內部廣度** >50MA `{p50:.0f}%`{p200_txt} · 新高/低 `{nh}/{nl}`{dist_txt}{cr_seg}"

    # 四檔動態倉位係數（結合 SPY / RSP / VIX / 內部廣度 / IBD派發日 / 信用利差）
    if not spy_above_200:
        macro_mult = 0.25
        macro_tier_emoji, macro_tier_label = "🔴", "空頭警戒"
        macro_reason = "SPY 跌破 200MA"
    elif (not spy_above_50) or vix_inverted or (breadth_weak and credit_weak):
        macro_mult = 0.50
        macro_tier_emoji, macro_tier_label = "🟠", "中度警戒"
        reasons = []
        if not spy_above_50:
            reasons.append("SPY 破 50MA")
        if vix_inverted:
            reasons.append("VIX 倒掛")
        if breadth_weak and credit_weak:
            reasons.append("廣度+信用轉弱")
        macro_reason = " + ".join(reasons)
    elif rsp_weak or vix_elevated or heavy_dist_pressure or credit_weak or breadth_weak:
        macro_mult = 0.75
        macro_tier_emoji, macro_tier_label = "🟡", "輕度警戒"
        reasons = []
        if rsp_weak:
            reasons.append("RSP 弱於 50MA")
        if vix_elevated:
            reasons.append("VIX ≥ 20")
        if heavy_dist_pressure:
            reasons.append(f"派發日偏多(SPY {spy_dist_days}/QQQ {qqq_dist_days})")
        if credit_weak:
            reasons.append("高收益債利差轉弱")
        if breadth_weak:
            reasons.append("廣度 < 35%")
        macro_reason = " + ".join(reasons)
    else:
        macro_mult = 1.00
        macro_tier_emoji, macro_tier_label = "🟢", "全多頭"
        macro_reason = "大市與廣度健康"

    w_price, w_qual = get_regime_rs_weights(macro_mult)
    macro_risk = {
        'mult': macro_mult,
        'emoji': macro_tier_emoji,
        'label': macro_tier_label,
        'reason': macro_reason,
        'w_price': w_price,
        'w_qual': w_qual,
    }
    sizing_line = (
        f"\n{macro_tier_emoji} **倉位係數** `{macro_mult:g}x` · {macro_tier_label} ({macro_reason})"
        f"\n⚙️ **方案C自適應**：`{int(round(w_price * 100))}%` SEPA動能 / `{int(round(w_qual * 100))}%` 高Sharpe殘差品質"
    )

    leading_secs = sorted(
        [v for v in sector_states.values() if v['quadrant'] == 'Leading'],
        key=lambda x: x['ratio_z'],
        reverse=True,
    )
    leading_subs = sorted(
        [v for v in sub_sector_states.values() if v['quadrant'] == 'Leading'],
        key=lambda x: x['ratio_z'],
        reverse=True,
    )
    if leading_secs:
        lead_tags = " · ".join(f"`{s['name']}({s['etf']})`" for s in leading_secs[:4])
        sub_part = ""
        if leading_subs:
            sub_tags = " · ".join(f"`{s['name']}({s['etf']})`" for s in leading_subs[:3])
            sub_part = f"\n🎯 **領先子行業**：{sub_tags}"
        sector_line = f"\n🔥 **領先板塊**：{lead_tags}{sub_part}"
    else:
        sector_line = "\n🔥 **領先板塊**：暫無（資金高度防守）"

    sess_suffix = f" · {session_label}" if session_label else ""
    if intraday_meta.get('is_intraday_bar'):
        title_line = f"### ⚡ 美股盤中環境濾網｜{trade_date}（紐約 {intraday_meta['ny_time']}{sess_suffix}）"
        intraday_note = (
            f"\n-# 📊 已按美股 U 型量能曲線（{intraday_meta['vol_progress_pct']}% 進度）換算預估量"
            f"（盤中僅供參考，唔會覆寫正式收市歷史排名）"
        )
    else:
        title_line = f"### 📡 美股環境濾網｜{trade_date}{sess_suffix}"
        intraday_note = ""

    header = (
        f"{title_line}\n"
        f"{spy_emoji} **SPY** · {spy_state}"
        f"{rsp_line}"
        f"{vix_line}"
        f"{breadth_line}"
        f"{sizing_line}"
        f"{sector_line}"
        f"{intraday_note}"
    )
    return header, macro_risk


# ==========================================
# 4. 方案 C 機構級選股核心流程（P0 + P1 + P2 全整合）
# ==========================================
def run_stock_screener(prev_history=None, session_label="", skip_fundamentals=False):
    universe, ticker_sector_map = fetch_us_stock_universe()
    macro_tickers = (
        [
            BENCHMARK,
            EQUAL_WEIGHT_BENCHMARK,
            QQQ_BENCHMARK,
            SMALLCAP_BENCHMARK,
            CREDIT_HY_ETF,
            CREDIT_TREASURY_ETF,
            VIX_TICKER,
            VIX3M_TICKER,
        ]
        + list(SECTOR_ETFS.keys())
        + list(SUB_INDUSTRY_ETFS.keys())
    )
    all_symbols = sorted(set(universe + macro_tickers))

    open_raw, close_raw, high_raw, low_raw, vol_raw = download_ohlcv_in_batches(
        all_symbols,
        batch_size=DOWNLOAD_BATCH_SIZE,
        sleep_sec=DOWNLOAD_BATCH_SLEEP,
        lookback_days=DOWNLOAD_LOOKBACK_DAYS,
    )

    if BENCHMARK not in close_raw.columns or close_raw[BENCHMARK].dropna().empty:
        raise ValueError(f"❌ 無法取得基準 {BENCHMARK} 數據。")

    raw_vix = close_raw[VIX_TICKER].dropna() if VIX_TICKER in close_raw.columns else pd.Series(dtype=float)
    raw_vix3m = close_raw[VIX3M_TICKER].dropna() if VIX3M_TICKER in close_raw.columns else pd.Series(dtype=float)

    spy_dates = close_raw[BENCHMARK].dropna().index
    open_df = open_raw.reindex(spy_dates).ffill(limit=2)
    close_df = close_raw.reindex(spy_dates).ffill(limit=2)
    high_df = high_raw.reindex(spy_dates).ffill(limit=2)
    low_df = low_raw.reindex(spy_dates).ffill(limit=2)
    vol_df = vol_raw.reindex(spy_dates).fillna(0.0).astype(float)

    if len(close_df) < 253:
        raise ValueError(f"❌ SPY 數據不足 253 個交易日（目前僅 {len(close_df)} 筆），無法計算完整 12M RS。")

    # 盤中自動偵測與美股經驗 U 型成交量曲線換算（嚴格保留原始 vol_df 以免污染 20D 均量基準）
    ny_now = datetime.now(ZoneInfo("America/New_York"))
    ny_min = ny_now.hour * 60 + ny_now.minute
    is_intraday_bar = (
        ny_now.weekday() < 5
        and (9 * 60 + 30) <= ny_min < (16 * 60)
        and spy_dates[-1].date() == ny_now.date()
    )
    vol_proj_df = vol_df.copy()
    vol_progress_pct = None
    if is_intraday_bar:
        mins_since_open = ny_min - (9 * 60 + 30)
        vol_progress = max(compute_intraday_vol_progress(mins_since_open), 0.06)
        vol_proj_df.iloc[-1] = vol_df.iloc[-1] / vol_progress
        vol_progress_pct = int(round(vol_progress * 100))
        print(f"⚡ 盤中模式（紐約 {ny_now.strftime('%H:%M %Z')}）：已按美股 U 型曲線 {vol_progress_pct}% 換算預估量")

    intraday_meta = {
        'is_intraday_bar': is_intraday_bar,
        'ny_time': ny_now.strftime('%H:%M %Z'),
        'vol_progress_pct': vol_progress_pct,
        'session_label': session_label,
    }

    trade_date = spy_dates[-1].strftime('%Y-%m-%d')
    retention_idx = max(0, len(spy_dates) - HISTORY_RETENTION_TRADING_DAYS)
    retention_cutoff_date = spy_dates[retention_idx].strftime('%Y-%m-%d')

    # 計算 11 大板塊 + 14 大二級子行業 RRG 與內部市場廣度
    sector_states = calc_rrg_states(close_df, SECTOR_ETFS)
    sub_sector_states = calc_rrg_states(close_df, SUB_INDUSTRY_ETFS)
    breadth_stats = compute_internal_breadth(close_df, high_df, low_df, universe)

    macro_header, macro_risk = build_macro_header(
        close_df,
        vol_df,
        raw_vix,
        raw_vix3m,
        trade_date,
        sector_states,
        sub_sector_states,
        breadth_stats,
        intraday_meta,
        session_label=session_label,
    )
    macro_mult = float(macro_risk['mult'])

    # P0 修正版實盤績效追蹤 + P2 近 15 日持倉止損/止盈警示
    perf_summary = calc_recent_buy_performance(
        prev_history or {}, open_df, high_df, low_df, close_df, spy_dates, trade_date
    )
    exit_alerts = build_exit_alerts(
        prev_history or {}, close_df, low_df, vol_proj_df, spy_dates, trade_date
    )
    prev_buy_tickers = get_previous_buy_tickers(prev_history or {}, trade_date)

    # P1: 計算方案 C 橫截面 Z-Score RS + 殘差動能 + FIP + Clenow R^2 + Beta
    daily_ret = close_df.pct_change(1, fill_method=None)
    rs_df = compute_scheme_c_rs(close_df, daily_ret, universe, macro_mult=macro_mult, benchmark=BENCHMARK)
    if rs_df.empty:
        raise ValueError("❌ 錯誤：無法計算任何有效個股嘅 RS 分數，請檢查行情數據源。")

    r_1m = close_df.pct_change(21, fill_method=None).iloc[-1]
    r_3m = close_df.pct_change(63, fill_method=None).iloc[-1]
    spy_1m = float(r_1m[BENCHMARK]) if pd.notna(r_1m[BENCHMARK]) else 0.0

    # 計算 SPY 5D/20D 成交量縮放比（剔除聖誕／節假日全市場縮量誤判 VCP）
    spy_vol_s = vol_df[BENCHMARK].dropna()
    spy_completed_v = spy_vol_s.iloc[:-1] if (is_intraday_bar and len(spy_vol_s) > 25) else spy_vol_s
    spy_v5 = float(spy_completed_v.tail(5).mean()) if len(spy_completed_v) >= 5 else 1.0
    spy_v20 = float(spy_completed_v.tail(20).mean()) if len(spy_completed_v) >= 20 else 1.0
    spy_vol_ratio_5_20 = max(spy_v5 / spy_v20, 0.50) if spy_v20 > 0 else 1.0

    # Step B: 逐檔執行趨勢模板、併購橫盤過濾、ATR 標準化買點/派發、墓碑線攔截、相對 VCP、口袋支點與吸籌評分
    passed_candidates = []
    ma_filtered_cnt = 0

    for t, rs_row in rs_df.iterrows():
        rs_rating = int(rs_row['rs_rating'])
        if rs_rating < EARLY_RS_MIN:
            continue

        c = close_df[t].dropna()
        if len(c) < 65:
            continue
        o = open_df[t].reindex(c.index).ffill()
        h = high_df[t].reindex(c.index).ffill()
        l = low_df[t].reindex(c.index).ffill()
        v_raw = vol_df[t].reindex(c.index).fillna(0.0)
        v_proj = vol_proj_df[t].reindex(c.index).fillna(0.0)

        price = float(c.iloc[-1])
        open_px = float(o.iloc[-1]) if pd.notna(o.iloc[-1]) else price
        if not np.isfinite(price) or price < MIN_PRICE:
            continue

        # P0 修復：20 日基準均量嚴格取「前 20 個已完成交易日」，不被今日量能污染
        if len(v_raw) >= 21:
            avg_vol_20 = float(v_raw.iloc[-21:-1].mean())
        else:
            avg_vol_20 = float(v_raw.tail(20).mean())
        avg_dollar_vol = price * avg_vol_20
        if avg_dollar_vol < MIN_AVG_DOLLAR_VOL:
            continue

        ema21_series = c.ewm(span=21, adjust=False).mean()
        ema21 = float(ema21_series.iloc[-1])
        ema21_prev = (
            float(ema21_series.iloc[-(EARLY_EMA21_SLOPE_DAYS + 1)])
            if len(ema21_series) > EARLY_EMA21_SLOPE_DAYS
            else ema21
        )
        if not (np.isfinite(ema21) and np.isfinite(ema21_prev) and ema21 > 0):
            continue
        ema21_rising_or_flat = ema21 >= ema21_prev

        sma50 = float(c.rolling(50).mean().iloc[-1]) if len(c) >= 50 else np.nan
        sma150 = float(c.rolling(150).mean().iloc[-1]) if len(c) >= 150 else np.nan
        if len(c) >= 200:
            sma200_series = c.rolling(200).mean()
            sma200 = float(sma200_series.iloc[-1])
            sma200_prev20 = float(sma200_series.iloc[-21]) if len(sma200_series) >= 220 else sma200
        else:
            sma200, sma200_prev20 = np.nan, np.nan

        high_52w = float(h.tail(252).max())
        low_52w = float(l.tail(252).min())
        if not (np.isfinite(high_52w) and np.isfinite(low_52w) and high_52w > 0 and low_52w > 0):
            continue

        dist_high_pct = (high_52w - price) / high_52w * 100.0
        above_low_pct = (price - low_52w) / low_52w * 100.0

        # 14 日 Wilder ATR（盤中保護：若在盤中開市初期，用已完成日 K 的 ATR 避免半截 K 線壓縮 ATR）
        prev_c = c.shift(1)
        tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
        atr_series = tr.ewm(alpha=1 / ATR_PERIOD, min_periods=ATR_PERIOD, adjust=False).mean()
        atr_val = atr_series.iloc[-2] if (is_intraday_bar and len(atr_series) > ATR_PERIOD + 2) else atr_series.iloc[-1]
        if pd.isna(atr_val) or not np.isfinite(atr_val) or float(atr_val) <= 0:
            continue

        atr_14 = float(atr_val)
        atr_pct = atr_14 / price * 100.0

        # 併購橫盤過濾（M&A Flatline Filter）
        bar_range_pct = ((h - l) / c).replace([np.inf, -np.inf], np.nan)
        completed_ranges = bar_range_pct.iloc[:-1] if (is_intraday_bar and len(bar_range_pct) > 25) else bar_range_pct
        avg_range_10d_pct = float(completed_ranges.tail(10).mean() * 100.0) if not completed_ranges.tail(10).dropna().empty else 0.0
        if (
            not np.isfinite(avg_range_10d_pct)
            or avg_range_10d_pct < MA_FILTER_MIN_RANGE_10D_PCT
            or atr_pct < MA_FILTER_MIN_ATR_PCT
        ):
            ma_filtered_cnt += 1
            continue

        # P2: 結構 + ATR 混合止損與風險倉位
        stop_price, stop_pct = compute_hybrid_stop(price, atr_14, l)
        base_pos = min((RISK_PER_TRADE_PCT / max(stop_pct, 1.5)) * 100.0, MAX_SINGLE_POS_PCT)
        pos_size = base_pos * macro_mult

        # P1: ATR 標準化乖離距離
        ext_ema21_pct = (price - ema21) / ema21 * 100.0
        ext_ema21_atr = (price - ema21) / atr_14
        rel_vol = float(v_proj.iloc[-1] / avg_vol_20) if avg_vol_20 > 0 else 1.0

        # P1: 相對大盤縮量 VCP + 布林帶寬分位 + Higher Lows
        completed_vol = v_raw.iloc[:-1] if (is_intraday_bar and len(v_raw) > 25) else v_raw
        vcp_vol_5 = float(completed_vol.tail(5).mean())
        vcp_vol_20 = float(completed_vol.tail(20).mean())
        vol_dry_ratio = float(vcp_vol_5 / vcp_vol_20) if vcp_vol_20 > 0 else 1.0
        rel_vol_dry_ratio = vol_dry_ratio / spy_vol_ratio_5_20

        range_5d = completed_ranges.tail(5).mean()
        range_10d = completed_ranges.tail(10).mean()
        range_20d = completed_ranges.tail(20).mean()
        vcp_ratio = float(range_5d / range_20d) if (pd.notna(range_5d) and pd.notna(range_20d) and range_20d > 0) else 1.0
        is_contracting = pd.notna(range_5d) and pd.notna(range_10d) and (range_5d <= range_10d * 1.02)

        # 20D Bollinger Band Width 處於近 60 日低分位
        bb_ma = c.rolling(20).mean()
        bb_std = c.rolling(20).std()
        bb_width = ((4.0 * bb_std) / bb_ma).replace([np.inf, -np.inf], np.nan).dropna()
        bbw_pctile = float((bb_width.tail(60) <= bb_width.iloc[-1]).mean()) if len(bb_width) >= 20 else 0.5

        low_5d = float(l.tail(5).min())
        low_20d = float(l.tail(20).min())
        higher_low_ok = (low_5d >= low_20d * 0.99) if low_20d > 0 else True

        is_vcp = (
            vcp_ratio <= VCP_RANGE_RATIO_MAX
            and rel_vol_dry_ratio <= VCP_REL_VOL_DRY_MAX
            and dist_high_pct <= VCP_MAX_DIST_HIGH_PCT
            and higher_low_ok
            and (bbw_pctile <= VCP_BBW_PCTILE_MAX or is_contracting)
        )

        # P1: 50 日上漲/下跌成交額比（Up/Down Volume Ratio 機構吸籌驗證）
        ret_1d_s = c.pct_change(1, fill_method=None)
        dollar_v_s = c * v_raw
        up_dv_50 = float(dollar_v_s.tail(50)[ret_1d_s.tail(50) > 0].sum())
        dn_dv_50 = float(dollar_v_s.tail(50)[ret_1d_s.tail(50) < 0].sum())
        ud_vol_ratio = (up_dv_50 / dn_dv_50) if dn_dv_50 > 0 else (2.0 if up_dv_50 > 0 else 1.0)
        has_accumulation = ud_vol_ratio >= UD_VOL_RATIO_ACCUM

        raw_chg = daily_ret[t].iloc[-1] if t in daily_ret.columns else np.nan
        chg_1d_pct = float(raw_chg * 100.0) if pd.notna(raw_chg) and np.isfinite(raw_chg) else 0.0

        # P0 修復：收盤位置比率 + 墓碑線/衝高回落放量出貨攔截 + ATR 標準化派發日濾網
        day_high = float(h.iloc[-1])
        day_low = float(l.iloc[-1])
        day_range = day_high - day_low
        close_pos = ((price - day_low) / day_range) if day_range > 0 else 0.5

        is_churning_reversal = (
            (rel_vol >= CHURNING_MIN_REL_VOL)
            and (close_pos <= CHURNING_MAX_CLOSE_POS)
            and ((price < open_px) or (chg_1d_pct < 0.5))
        )
        no_heavy_sell = (chg_1d_pct >= 0.0) or (rel_vol <= PULLBACK_MAX_DOWN_VOL)
        has_lower_wick_support = (day_range > 0) and (close_pos >= PULLBACK_MIN_CLOSE_POS)
        is_stabilized = (not is_churning_reversal) and (no_heavy_sell or has_lower_wick_support)

        # ATR 標準化機構派發日（嚴格用前 20 日均量，盤中僅檢查已完成日 K，避免開市 10 分鐘誤殺）
        eval_slice = slice(None, -1) if (is_intraday_bar and len(c) > 25) else slice(None)
        c_eval = c.iloc[eval_slice]
        h_eval = h.iloc[eval_slice]
        l_eval = l.iloc[eval_slice]
        v_eval = v_raw.iloc[eval_slice]
        atr_pct_eval = (atr_series.reindex(c_eval.index) / c_eval * 100.0).replace([np.inf, -np.inf], np.nan)
        ret_pct_eval = c_eval.pct_change(1, fill_method=None) * 100.0
        prior_v20_eval = v_eval.shift(1).rolling(20, min_periods=10).mean()
        range_eval = (h_eval - l_eval).replace(0.0, np.nan)
        cpos_eval = ((c_eval - l_eval) / range_eval).fillna(0.5)

        dist_day_flags = (
            (ret_pct_eval <= -(DIST_DAY_ATR_MULT * atr_pct_eval))
            & (prior_v20_eval > 0)
            & ((v_eval / prior_v20_eval) >= DIST_DAY_VOL_RATIO)
            & (cpos_eval <= DIST_DAY_MAX_CLOSE_POS)
        )
        has_recent_dist_day = bool(dist_day_flags.tail(DIST_DAY_LOOKBACK).any())

        # Pocket Pivot（口袋支點）：收漲、收盤強、且量能大於過去 10 個交易日內任一下跌日成交量
        prior_10_ret = ret_1d_s.iloc[-11:-1]
        prior_10_vol = v_raw.iloc[-11:-1]
        down_vols_10 = prior_10_vol[prior_10_ret < 0]
        max_down_vol_10 = float(down_vols_10.max()) if not down_vols_10.empty else 0.0
        is_pocket_pivot = (
            chg_1d_pct > 0.0
            and price >= open_px
            and close_pos >= PULLBACK_MIN_CLOSE_POS
            and max_down_vol_10 > 0
            and float(v_proj.iloc[-1]) > max_down_vol_10
        )

        # Donchian 20D 真箱體突破 + 強陽線確認（防墓碑線假突破）
        prior_20d_high = float(h.iloc[-21:-1].max()) if len(h) >= 21 else high_52w
        is_true_breakout = (
            (price >= prior_20d_high * 0.995 or dist_high_pct <= 4.0)
            and rel_vol >= 1.25
            and chg_1d_pct > 0.0
            and price >= open_px
            and close_pos >= BREAKOUT_MIN_CLOSE_POS
        )

        # 主題價值鏈 + 二級子行業 ETF 精準聯動
        thematic_meta = get_thematic_meta(t)
        theme_tag = thematic_meta['theme'] if thematic_meta else ""
        chain_stage = thematic_meta['stage'] if thematic_meta else ""
        sub_etf = thematic_meta.get('sub_etf') if thematic_meta else None

        sec_etf = ticker_sector_map.get(t)
        sec_info = sector_states.get(sec_etf) if sec_etf else None
        sub_info = sub_sector_states.get(sub_etf) if sub_etf else None

        # 優先用精準二級子行業 RRG（若無則用一級板塊）
        active_group_info = sub_info if sub_info else sec_info
        if sec_info:
            sector_name = sec_info['name']
            if sub_info:
                sector_label = f"{sub_info['name']}({sub_info['etf']} {sub_info['emoji']}{sub_info['quad_zh']})"
            else:
                sector_label = f"{sec_info['name']}({sec_info['etf']} {sec_info['emoji']}{sec_info['quad_zh']})"
            sector_bonus = float(active_group_info['bonus'])
        else:
            sector_name = "其他"
            sector_label = "其他行業"
            sector_bonus = 0.0

        # 真龍頭指標 1：RS Line 52 週新高偵測
        rs_line_tag = ""
        rs_line_pts = 0.0
        spy_aligned = close_df[BENCHMARK].reindex(c.index).ffill()
        rs_line = (c / spy_aligned).replace([np.inf, -np.inf], np.nan).dropna()
        if len(rs_line) >= 120:
            rs_window = rs_line.tail(252)
            rs_now = float(rs_window.iloc[-1])
            rs_52w_high = float(rs_window.max())
            if np.isfinite(rs_now) and np.isfinite(rs_52w_high) and rs_52w_high > 0:
                if rs_now >= rs_52w_high * RS_LINE_HIGH_TOLERANCE:
                    if dist_high_pct >= RS_BLUE_DOT_MIN_DIST:
                        rs_line_tag = "🔵RS先行創高"
                        rs_line_pts = 4.5
                    else:
                        rs_line_tag = "⚡RS創年高"
                        rs_line_pts = 3.0

        # 真龍頭指標 2：相對最精準板塊/子行業 ETF 領跑驗證（1M & 3M）
        peer_etf = sub_etf if (sub_etf and sub_etf in r_3m.index) else sec_etf
        sector_alpha_tag = ""
        sector_alpha_pts = 0.0
        if (
            peer_etf
            and peer_etf in r_1m.index
            and peer_etf in r_3m.index
            and pd.notna(r_1m.get(t))
            and pd.notna(r_3m.get(t))
            and pd.notna(r_1m.get(peer_etf))
            and pd.notna(r_3m.get(peer_etf))
        ):
            alpha_1m = float((r_1m[t] - r_1m[peer_etf]) * 100.0)
            alpha_3m = float((r_3m[t] - r_3m[peer_etf]) * 100.0)
            if np.isfinite(alpha_1m) and np.isfinite(alpha_3m):
                if alpha_1m > 0 and alpha_3m > 0:
                    sector_alpha_tag = f"👑跑贏{peer_etf}(3M {alpha_3m:+.0f}%)"
                    sector_alpha_pts = 3.5
                elif alpha_1m < 0 and alpha_3m < 0:
                    sector_alpha_tag = f"🐢落後{peer_etf}(3M {alpha_3m:+.0f}%)"
                    sector_alpha_pts = -2.0

        # 風格分類標籤（🔥SEPA強攻 / ⚖️高Sharpe穩健 / 💎雙棲龍頭）
        style_tag = classify_style_tag(
            atr_pct,
            float(rs_row['price_mom_z']),
            float(rs_row['quality_trend_z']),
            float(rs_row['clenow_r2']),
        )
        ipo_tag = "🆕次新" if bool(rs_row['is_ipo']) else ""
        accum_tag = f"🏦吸籌({ud_vol_ratio:.1f}x)" if has_accumulation else ""

        in_ema21_band = (
            BUY_ZONE_MIN_ATR <= ext_ema21_atr <= EMA21_PULLBACK_MAX_ATR
            and ext_ema21_pct >= BUY_ZONE_HARD_MIN_PCT
        )
        is_ema21_pullback = in_ema21_band and is_stabilized and not has_recent_dist_day

        # 正交化板塊與領頭分數（0–15 分）
        leadership_pts = float(np.clip(4.0 + sector_bonus + rs_line_pts + sector_alpha_pts, 0.0, 15.0))
        continuity_bonus = HYSTERESIS_CONTINUITY_BONUS if t in prev_buy_tickers else 0.0

        # ------------------------------------------
        # 路徑 A：RS 80+ 強勢龍頭主榜（buy / watch）
        # ------------------------------------------
        if rs_rating >= MIN_RS_RATING:
            if any(pd.isna(x) or not np.isfinite(x) for x in (sma50, sma150, sma200, sma200_prev20)):
                continue
            if not (price > sma50 > sma150 > sma200):
                continue
            if sma200 < sma200_prev20:
                continue
            if dist_high_pct > MAX_DIST_52W_HIGH_PCT or above_low_pct < MIN_ABOVE_52W_LOW_PCT:
                continue

            in_buy_zone = (
                BUY_ZONE_MIN_ATR <= ext_ema21_atr <= BUY_ZONE_MAX_ATR
                and BUY_ZONE_HARD_MIN_PCT <= ext_ema21_pct <= BUY_ZONE_HARD_MAX_PCT
            )

            # 獨立計算 watch 量綱基底分（供 watch 榜與財報降級股共用，防跨桶量綱污染）
            watch_base_score = (
                float(rs_rating) * 0.55
                + leadership_pts * 1.1
                + (3.0 if has_accumulation else 0.0)
            )

            if in_buy_zone and is_stabilized and not has_recent_dist_day:
                bucket = 'buy'
                if is_vcp and is_ema21_pullback:
                    setup_tag = "💎VCP+EMA21共振"
                    setup_pts = 15.0
                elif is_true_breakout:
                    setup_tag = "🚀放量真突破"
                    setup_pts = 13.5
                elif is_pocket_pivot:
                    setup_tag = "⚡口袋支點"
                    setup_pts = 13.0
                elif is_vcp:
                    setup_tag = "🎯VCP相對縮量"
                    setup_pts = 12.0
                elif is_ema21_pullback:
                    setup_tag = "🛡️回踩EMA21(下影線)" if (has_lower_wick_support and chg_1d_pct < 0) else "🛡️回踩EMA21"
                    setup_pts = 11.0
                else:
                    setup_tag = "✅健康趨勢區"
                    setup_pts = 7.5

                # 技術與量能結構分（0–25 分）：型態 + ATR 貼合度 + 50D 機構吸籌
                atr_tight_pts = max(0.0, 6.0 - abs(ext_ema21_atr - 0.6) * 2.2)
                accum_pts = 4.0 if has_accumulation else (2.0 if ud_vol_ratio >= 1.05 else 0.0)
                tech_setup_pts = float(np.clip(setup_pts + atr_tight_pts + accum_pts, 0.0, 25.0))

                # 暫用中性基本面分 10.0 做初篩排序（Top 候選取得真實基本面後重算）
                pre_score = (float(rs_rating) * 0.40) + tech_setup_pts + leadership_pts + 10.0 + continuity_bonus
            else:
                bucket = 'watch'
                if in_buy_zone and has_recent_dist_day:
                    setup_tag = "⚠️近3日ATR派發(勿接刀)"
                elif in_buy_zone and is_churning_reversal:
                    setup_tag = "⚠️放量衝高回落(出貨警訊)"
                elif in_buy_zone and not is_stabilized:
                    setup_tag = "⚠️放量下跌(勿接刀)"
                elif ext_ema21_atr > BUY_ZONE_MAX_ATR or ext_ema21_pct > BUY_ZONE_HARD_MAX_PCT:
                    setup_tag = f"⚠️乖離偏高(+{ext_ema21_atr:.1f}ATR)"
                else:
                    setup_tag = "⏳破EMA21觀察"
                tech_setup_pts = 0.0
                pre_score = watch_base_score + 5.0

        # ------------------------------------------
        # 路徑 B：RS 45–79 潛伏起漲／早期轉勢榜（early）
        # ------------------------------------------
        else:
            if dist_high_pct > EARLY_MAX_DIST_HIGH_PCT or above_low_pct < EARLY_MIN_ABOVE_LOW_PCT:
                continue
            if not ema21_rising_or_flat:
                continue

            excess_1m_pct = float((r_1m[t] - spy_1m) * 100.0) if pd.notna(r_1m.get(t)) else -99.0
            if not np.isfinite(excess_1m_pct) or excess_1m_pct < EARLY_MIN_EXCESS_1M_PCT:
                continue

            in_early_zone = (
                BUY_ZONE_MIN_ATR <= ext_ema21_atr <= EARLY_BUY_MAX_EXT_ATR
                and BUY_ZONE_HARD_MIN_PCT <= ext_ema21_pct <= EARLY_BUY_MAX_EXT_PCT
            )
            if not (in_early_zone and is_stabilized and not has_recent_dist_day):
                continue

            bucket = 'early'
            below_sma50 = pd.notna(sma50) and np.isfinite(sma50) and (price < sma50)
            low_prefix = "低50MA·" if below_sma50 else ""

            if is_vcp and is_ema21_pullback:
                setup_tag = f"🌱起漲共振({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_pts = 14.0
            elif is_pocket_pivot:
                setup_tag = f"🌱口袋支點({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_pts = 13.0
            elif is_vcp:
                setup_tag = f"🌱縮量蓄勢({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_pts = 12.0
            elif is_ema21_pullback:
                tag_name = "低位轉勢" if below_sma50 else "回踩轉強"
                setup_tag = f"🌱{tag_name}({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_pts = 10.5
            else:
                tag_name = "低位轉勢" if below_sma50 else "動能抬頭"
                setup_tag = f"🌱{tag_name}({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_pts = 8.0

            mom_lift = min(excess_1m_pct * 0.65, 10.0)
            accum_pts = 3.0 if has_accumulation else 0.0
            tech_setup_pts = float(np.clip(setup_pts + mom_lift * 0.6 + accum_pts, 0.0, 25.0))
            watch_base_score = 0.0
            pre_score = (float(rs_rating) * 0.35) + tech_setup_pts + leadership_pts + 10.0

        passed_candidates.append(
            {
                'ticker': t,
                'price': price,
                'chg_1d': chg_1d_pct,
                'rs_rating': rs_rating,
                'raw_rs': float(rs_row['raw_rs']),
                'beta': float(rs_row['beta']),
                'ext_ema21': ext_ema21_pct,
                'ext_ema21_atr': ext_ema21_atr,
                'dist_high': dist_high_pct,
                'rel_vol': rel_vol,
                'vol_dry_ratio': rel_vol_dry_ratio,
                'vcp_ratio': vcp_ratio,
                'ud_vol_ratio': ud_vol_ratio,
                'is_vcp_setup': bool(bucket in ('buy', 'early') and is_vcp),
                'stop_price': stop_price,
                'stop_pct': stop_pct,
                'pos_size': pos_size,
                'theme_tag': theme_tag,
                'chain_stage': chain_stage,
                'second_order_tag': '',
                'sector_etf': sec_etf or '',
                'sector_name': sector_name,
                'sector_label': sector_label,
                'sector_bonus': sector_bonus,
                'rs_line_tag': rs_line_tag,
                'sector_alpha_tag': sector_alpha_tag,
                'accum_tag': accum_tag,
                'style_tag': style_tag,
                'ipo_tag': ipo_tag,
                'setup_tag': setup_tag,
                'bucket': bucket,
                'tech_setup_pts': tech_setup_pts,
                'leadership_pts': leadership_pts,
                'continuity_bonus': continuity_bonus,
                'watch_base_score': watch_base_score,
                'composite_score': pre_score,
            }
        )

    if ma_filtered_cnt > 0:
        print(f"🧹 併購橫盤過濾：已剔除 {ma_filtered_cnt} 檔極低波幅／橫盤死水標的")

    # P2: 識別熱門主題（watch 榜已有多隻龍頭），自動高亮 buy/early 同價值鏈二階受惠股
    watch_all_rows = [r for r in passed_candidates if r['bucket'] == 'watch']
    hot_themes = detect_hot_themes(watch_all_rows)
    annotate_second_order_beneficiaries(passed_candidates, hot_themes)

    # Step C: 對入圍候選名單併發抓基本面（成長/品質/PEAD/估值/紅旗）與交易日財報倒數
    df_all = pd.DataFrame(passed_candidates)
    buy_demoted_cnt = 0
    early_demoted_cnt = 0
    corr_skipped_notes = []

    if df_all.empty:
        buy_df = pd.DataFrame()
        watch_df = pd.DataFrame()
        early_df = pd.DataFrame()
    else:
        buy_pool = (
            df_all[df_all['bucket'] == 'buy']
            .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
            .head(TOP_BUY_COUNT + BUY_CANDIDATE_BUFFER)
        )
        early_pool = (
            df_all[df_all['bucket'] == 'early']
            .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
            .head(TOP_EARLY_COUNT + EARLY_CANDIDATE_BUFFER)
        )
        watch_pool = (
            df_all[df_all['bucket'] == 'watch']
            .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
            .head(TOP_WATCH_COUNT + WATCH_CANDIDATE_BUFFER)
        )

        shortlist_tickers = (
            buy_pool['ticker'].tolist()
            + early_pool['ticker'].tolist()
            + watch_pool['ticker'].tolist()
        )
        if skip_fundamentals:
            fund_map = {}
        else:
            print(f"🔎 正在併發抓取 {len(set(shortlist_tickers))} 檔候選股基本面（成長/品質/PEAD/紅旗）與交易日財報避雷...")
            fund_map = fetch_fundamentals_batch(shortlist_tickers, macro_mult=macro_mult)

        def _apply_fundamentals(row_dict):
            f = fund_map.get(row_dict['ticker'], {})
            row_dict['earnings_note'] = f.get('earnings_note', '')
            row_dict['earnings_warn'] = bool(f.get('earnings_warn', False))
            row_dict['earnings_trading_days'] = f.get('earnings_trading_days')
            row_dict['fund_score'] = float(f.get('fund_score', 10.0))
            row_dict['fund_summary'] = f.get('fund_summary', '')
            row_dict['fund_red_flags'] = f.get('fund_red_flags', [])
            return bool(f.get('earnings_demote', False))

        # 處理 buy_pool：整合基本面分數、財報降級（改用 watch 量綱）、再用相關性與板塊去重選出 Top 10
        demoted_watch_rows = []
        enriched_buy_candidates = []
        for _, r in buy_pool.iterrows():
            row_dict = r.to_dict()
            is_demote = _apply_fundamentals(row_dict)
            if is_demote:
                tdays = row_dict['earnings_trading_days']
                row_dict['bucket'] = 'watch'
                row_dict['is_vcp_setup'] = False
                row_dict['setup_tag'] = f"🚨財報避雷(剩{tdays}交易日)"
                # P0 修復：降級後改回 watch 量綱，避免不公平霸佔 watch #1
                row_dict['composite_score'] = row_dict['watch_base_score'] + (row_dict['fund_score'] * 0.5)
                demoted_watch_rows.append(row_dict)
                buy_demoted_cnt += 1
            else:
                # 方案 C 正交 100 分制：40% RS + 25% 技術量能 + 20% 基本面/PEAD + 15% 板塊領頭 + 換手緩衝
                row_dict['composite_score'] = (
                    (float(row_dict['rs_rating']) * 0.40)
                    + float(row_dict['tech_setup_pts'])
                    + float(row_dict['fund_score'])
                    + float(row_dict['leadership_pts'])
                    + float(row_dict['continuity_bonus'])
                )
                enriched_buy_candidates.append(row_dict)

        enriched_buy_candidates.sort(key=lambda x: (x['composite_score'], x['rs_rating']), reverse=True)

        # P2: 相關性上限 (<= 0.75) + 單一板塊上限 (<= 4) 選出多元化 Top 10 主買股
        final_buy_rows, corr_skipped_notes = select_diversified_top_buy(
            enriched_buy_candidates,
            daily_ret,
            top_n=TOP_BUY_COUNT,
            max_corr=MAX_PAIRWISE_CORR,
            max_per_sector=MAX_SECTOR_IN_TOP_BUY,
        )
        if corr_skipped_notes:
            print(f"🛡️ 組合風控去重：已跳過 {len(corr_skipped_notes)} 檔高相關／同板塊重複股：{', '.join(corr_skipped_notes[:6])}")

        # 處理 early_pool（P0 修復：early 財報避雷股直接濾除，不再污染 RS 80+ watch 榜！）
        enriched_early_rows = []
        for _, r in early_pool.iterrows():
            row_dict = r.to_dict()
            is_demote = _apply_fundamentals(row_dict)
            if is_demote:
                early_demoted_cnt += 1
            else:
                row_dict['composite_score'] = (
                    (float(row_dict['rs_rating']) * 0.35)
                    + float(row_dict['tech_setup_pts'])
                    + float(row_dict['fund_score'])
                    + float(row_dict['leadership_pts'])
                )
                enriched_early_rows.append(row_dict)
        enriched_early_rows.sort(key=lambda x: (x['composite_score'], x['rs_rating']), reverse=True)
        final_early_rows = enriched_early_rows[:TOP_EARLY_COUNT]

        # 處理 watch_pool + 降級的 RS 80+ buy 股
        watch_rows_combined = list(demoted_watch_rows)
        seen_watch = {row['ticker'] for row in watch_rows_combined}
        for _, r in watch_pool.iterrows():
            row_dict = r.to_dict()
            if row_dict['ticker'] in seen_watch:
                continue
            _apply_fundamentals(row_dict)
            row_dict['composite_score'] = row_dict['watch_base_score'] + (row_dict['fund_score'] * 0.5)
            watch_rows_combined.append(row_dict)
            seen_watch.add(row_dict['ticker'])

        buy_df = pd.DataFrame(final_buy_rows)
        if not buy_df.empty:
            buy_df = buy_df.reset_index(drop=True)
            buy_df['buy_rank'] = buy_df.index + 1

        early_df = pd.DataFrame(final_early_rows)
        if not early_df.empty:
            early_df = early_df.reset_index(drop=True)
            early_df['early_rank'] = early_df.index + 1

        watch_df = pd.DataFrame(watch_rows_combined)
        if not watch_df.empty:
            watch_df = (
                watch_df
                .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
                .head(TOP_WATCH_COUNT)
                .reset_index(drop=True)
            )
            watch_df['watch_rank'] = watch_df.index + 1

        earnings_demoted_cnt = buy_demoted_cnt + early_demoted_cnt
        if earnings_demoted_cnt > 0:
            print(
                f"🚨 財報避雷降級：已過濾 {earnings_demoted_cnt} 檔 ≤{EARNINGS_DEMOTE_TRADING_DAYS} 交易日財報股"
                f"（主買轉觀察 {buy_demoted_cnt}｜潛伏濾除 {early_demoted_cnt}）"
            )

    earnings_demoted_cnt = buy_demoted_cnt + early_demoted_cnt
    funnel_stats = {
        'universe_cnt': len(rs_df),
        'trend_cnt': len(df_all),
        'buy_cnt': max(0, int((df_all['bucket'] == 'buy').sum()) - buy_demoted_cnt) if not df_all.empty else 0,
        'watch_cnt': (int((df_all['bucket'] == 'watch').sum()) + buy_demoted_cnt) if not df_all.empty else 0,
        'early_cnt': max(0, int((df_all['bucket'] == 'early').sum()) - early_demoted_cnt) if not df_all.empty else 0,
        'ma_filtered_cnt': ma_filtered_cnt,
        'earnings_demoted_cnt': earnings_demoted_cnt,
        'corr_skipped_cnt': len(corr_skipped_notes),
        'corr_skipped_preview': ", ".join(corr_skipped_notes[:3]),
        'hot_themes': sorted(hot_themes),
    }
    return (
        buy_df,
        watch_df,
        early_df,
        macro_header,
        macro_risk,
        trade_date,
        funnel_stats,
        intraday_meta,
        perf_summary,
        exit_alerts,
        retention_cutoff_date,
    )


# ==========================================
# 5. 手機精簡卡片排版、防爆字拆分與 Discord 推送
# ==========================================
def format_futu_link(ticker):
    futu_symbol = ticker.replace('-', '.')
    return f"[**{ticker}**](https://www.futunn.com/hk/stock/{futu_symbol}-US)"


def format_sector_distribution(df):
    if df.empty or 'sector_name' not in df.columns:
        return ""
    counts = df['sector_name'].fillna('其他').value_counts()
    parts = [f"{sec} {int(cnt)}" for sec, cnt in counts.items()]
    return f"-# 📊 板塊分佈：{'｜'.join(parts)}"


def resolve_history_badge(past_recs, current_bucket, current_rank):
    if not past_recs:
        return "🆕"

    last_rec = past_recs[-1]
    prev_bucket = last_rec.get('bucket')
    prev_r = last_rec.get('rank')

    if prev_bucket == current_bucket and prev_r is not None:
        diff = int(prev_r) - current_rank
        if diff > 0:
            return f"▲{diff}"
        if diff < 0:
            return f"▼{abs(diff)}"
        return "─"

    if current_bucket == 'buy':
        if prev_bucket == 'early':
            return "⬆️晉級"
        if prev_bucket == 'watch':
            return "🎯回買區"
    elif current_bucket == 'watch':
        if prev_bucket == 'buy':
            return "↗️轉觀察"
        if prev_bucket == 'early':
            return "⬆️轉觀察"
    elif current_bucket == 'early':
        if prev_bucket in ('buy', 'watch'):
            return "↘️降潛伏"

    return "🆕"


def build_stock_card_list(df, prev_history, trade_date, list_style='buy', is_intraday=False):
    if df.empty:
        return ["-# 暫無符合條件嘅個股，建議保留現金耐心等待。"]

    vol_label = "預估量" if is_intraday else "量比"
    cards = []
    for idx, row in df.iterrows():
        rank = idx + 1
        t = row['ticker']

        past_recs = [r for r in prev_history.get(t, {}).get('records', []) if r.get('date') != trade_date]
        badge_hist = resolve_history_badge(past_recs, list_style, rank)

        if row.get('earnings_warn'):
            lead_emoji = "🚨"
        elif list_style == 'buy':
            lead_emoji = "🟢"
        elif list_style == 'early':
            lead_emoji = "🌱"
        else:
            lead_emoji = "🟡"

        earn_str = f" · {row['earnings_note']}" if row.get('earnings_note') else ""
        style_tag = row.get('style_tag', '')
        ipo_str = f" {row['ipo_tag']}" if row.get('ipo_tag') else ""

        bonus_val = float(row.get('sector_bonus', 0.0))
        bonus_txt = f" {bonus_val:+.0f}分" if bonus_val != 0 else ""
        sec_str = f"{row.get('sector_label', '其他行業')}{bonus_txt}"
        theme_tag = row.get('theme_tag', '')
        stage = row.get('chain_stage', '')
        theme_disp = f"{theme_tag}·{stage}" if (theme_tag and stage) else theme_tag
        tag_prefix = f"🏷️{theme_disp}｜" if theme_disp else "板塊："
        second_order = f" · {row['second_order_tag']}" if row.get('second_order_tag') else ""

        line_1 = (
            f"{lead_emoji} **#{rank:02d}** {format_futu_link(t)} "
            f"`${row['price']:.2f}` ({row['chg_1d']:+.1f}%) `RS {int(row['rs_rating']):02d}` "
            f"{style_tag}{ipo_str} {badge_hist}"
        )
        line_2 = f"-#  {tag_prefix}{sec_str}{second_order}"

        leader_parts = [
            tag for tag in (
                row.get('rs_line_tag', ''),
                row.get('sector_alpha_tag', ''),
                row.get('accum_tag', ''),
            )
            if tag
        ]
        line_leader = f"-#  {' · '.join(leader_parts)}" if leader_parts else ""

        atr_ext = float(row.get('ext_ema21_atr', 0.0))
        if row.get('is_vcp_setup'):
            line_3 = (
                f"-#  {row['setup_tag']} · EMA21 {row['ext_ema21']:+.1f}% ({atr_ext:+.1f}ATR) · "
                f"年高 -{row['dist_high']:.0f}% · 相對縮量 {row['vol_dry_ratio']:.2f}x"
            )
        else:
            line_3 = (
                f"-#  {row['setup_tag']} · EMA21 {row['ext_ema21']:+.1f}% ({atr_ext:+.1f}ATR) · "
                f"年高 -{row['dist_high']:.0f}% · {vol_label} {row['rel_vol']:.1f}x"
            )

        fund_str = row.get('fund_summary', '')
        line_fund = f"-#  💼 {fund_str}" if fund_str else ""

        beta_val = float(row.get('beta', 1.0))
        line_4 = (
            f"-#  止損 ${row['stop_price']:.2f} (-{row['stop_pct']:.1f}%) · "
            f"1%風險倉 {row['pos_size']:.1f}% · β {beta_val:.2f}{earn_str}"
        )

        card_lines = [line_1, line_2]
        if line_leader:
            card_lines.append(line_leader)
        card_lines.append(line_3)
        if line_fund:
            card_lines.append(line_fund)
        card_lines.append(line_4)
        cards.append("\n".join(card_lines))

    return cards


def build_split_embeds(
    base_label, base_title, prefix_text, cards, color, suffix_text="", footer=None, timestamp=None
):
    """按完整卡片邊界自動拆分超過 3950 字元嘅 Embed，杜絕 Discord 4096 字元 400 報錯"""
    chunks = []
    current_parts = [prefix_text] if prefix_text else []

    for card in cards:
        candidate = "\n".join(current_parts + [card])
        if len(candidate) <= DISCORD_EMBED_DESC_LIMIT or not current_parts:
            current_parts.append(card)
        else:
            chunks.append("\n".join(current_parts))
            current_parts = [card]

    if current_parts:
        chunks.append("\n".join(current_parts))

    if suffix_text:
        if chunks and len(chunks[-1]) + len(suffix_text) + 2 <= DISCORD_EMBED_DESC_LIMIT:
            chunks[-1] = f"{chunks[-1]}\n\n{suffix_text}"
        else:
            chunks.append(suffix_text)

    built = []
    total = len(chunks)
    for i, desc in enumerate(chunks):
        part_tag = f" ({chr(97 + i)})" if total > 1 else ""
        embed = {
            "title": f"{base_title}{part_tag}",
            "description": desc[:4090],
            "color": color,
        }
        if i == total - 1:
            if footer:
                embed["footer"] = footer
            if timestamp:
                embed["timestamp"] = timestamp
        built.append((f"{base_label}{part_tag}", embed))
    return built


def build_all_embeds(
    buy_df,
    watch_df,
    early_df,
    macro_header,
    macro_risk,
    trade_date,
    funnel_stats,
    prev_history,
    intraday_meta,
    perf_summary,
    exit_alerts="",
):
    is_intraday = bool(intraday_meta.get('is_intraday_bar'))
    macro_mult = float(macro_risk['mult'])
    session_label = intraday_meta.get('session_label', '')

    funnel_block = (
        f"### 🔍 方案 C 多因子漏斗（S&P500+400+NDX+15主題價值鏈）\n"
        f"掃描 `{funnel_stats['universe_cnt']}` 檔 ➔ 入選 `{funnel_stats['trend_cnt']}` 檔 ➔ "
        f"🎯主買 `{funnel_stats['buy_cnt']}`｜⚠️觀察 `{funnel_stats['watch_cnt']}`｜🌱潛伏 `{funnel_stats['early_cnt']}`"
    )
    if funnel_stats.get('earnings_demoted_cnt', 0) > 0:
        funnel_block += (
            f"\n-# 🚨 已過濾 {funnel_stats['earnings_demoted_cnt']} 檔 ≤{EARNINGS_DEMOTE_TRADING_DAYS} 交易日財報避雷股"
        )
    if funnel_stats.get('corr_skipped_cnt', 0) > 0:
        funnel_block += (
            f"\n-# 🔗 相關性/板塊去重略過 {funnel_stats['corr_skipped_cnt']} 檔：{funnel_stats['corr_skipped_preview']}"
        )
    if funnel_stats.get('hot_themes'):
        funnel_block += f"\n-# 🔥 主線確認（龍頭進觀察區）：{'、'.join(funnel_stats['hot_themes'][:4])}"
    if macro_mult < 1.0:
        funnel_block += (
            f"\n-# {macro_risk['emoji']} {macro_risk['label']}（{macro_risk['reason']}）："
            f"下方單股建議倉位已自動乘以 `{macro_mult:g}x`"
        )

    buy_cards = build_stock_card_list(buy_df, prev_history, trade_date, list_style='buy', is_intraday=is_intraday)
    watch_cards = build_stock_card_list(watch_df, prev_history, trade_date, list_style='watch', is_intraday=is_intraday)
    early_cards = build_stock_card_list(early_df, prev_history, trade_date, list_style='early', is_intraday=is_intraday)

    buy_sec_line = format_sector_distribution(buy_df)
    buy_risk_line = compute_portfolio_risk_summary(buy_df)
    watch_sec_line = format_sector_distribution(watch_df)
    early_sec_line = format_sector_distribution(early_df)

    now_iso = datetime.now(timezone.utc).isoformat()
    sess_tag = f"[{session_label}] " if session_label else ""

    if is_intraday:
        title_1 = f"⚡ {sess_tag}[盤中 1/3] 美股強勢買入 Top {len(buy_df)}（方案C · RS 80+）"
        title_2 = f"⚡ {sess_tag}[盤中 2/3] 強勢龍頭觀察 Top {len(watch_df)}（乖離 / 派發 / 財報避雷）"
        title_3 = f"⚡ {sess_tag}[盤中 3/3] 早期轉勢／潛伏起漲 Top {len(early_df)}（RS {EARLY_RS_MIN}–{EARLY_RS_MAX}）"
        color_1 = 1752220
        footer_text = (
            f"⚡盤中即時({intraday_meta['ny_time']}) • 方案C自適應RS+基本面+PEAD • "
            f"倉位{macro_mult:g}x • U型曲線{intraday_meta['vol_progress_pct']}%預估量"
        )
    else:
        title_1 = f"🎯 {sess_tag}[1/3] 美股強勢買入 Top {len(buy_df)}（方案C · RS 80+）"
        title_2 = f"⚠️ {sess_tag}[2/3] 強勢龍頭觀察 Top {len(watch_df)}（乖離 / 派發 / 財報避雷）"
        title_3 = f"🌱 {sess_tag}[3/3] 早期轉勢／潛伏起漲 Top {len(early_df)}（RS {EARLY_RS_MIN}–{EARLY_RS_MAX}）"
        color_1 = 3066993
        footer_text = (
            f"美股數據日：{trade_date} • 方案C(SEPA+高Sharpe殘差動能+基本面) • "
            f"倉位{macro_mult:g}x • 混合止損({ATR_MULTIPLIER:g}xATR/結構)"
        )

    prefix_1_parts = [
        macro_header,
        "",
        funnel_block,
        "",
        "### 🟢 優先買點排名（ATR標準化買區 · 相關性去重 · 基本面/PEAD驗證）",
    ]
    if buy_risk_line:
        prefix_1_parts.append(buy_risk_line)
    if buy_sec_line:
        prefix_1_parts.append(buy_sec_line)
    prefix_1 = "\n".join(prefix_1_parts)

    prefix_2 = (
        f"-# 以下個股屬 RS 80+ 乖離超標（>+{BUY_ZONE_MAX_ATR:g}ATR）、ATR派發／出貨或 ≤{EARNINGS_DEMOTE_TRADING_DAYS} 交易日財報避雷"
        + (f"\n{watch_sec_line}" if watch_sec_line else "")
        + "\n"
    )
    prefix_3 = (
        f"-# 不限 50/200MA：企穩轉平向上 EMA21（{BUY_ZONE_MIN_ATR:g} 至 +{EARLY_BUY_MAX_EXT_ATR:g} ATR）、"
        f"近 1M 跑贏 SPY ≥+{EARLY_MIN_EXCESS_1M_PCT:g}% 且止跌無派發"
        + (f"\n{early_sec_line}" if early_sec_line else "")
        + "\n"
    )

    suffix_3_parts = [p for p in (exit_alerts, perf_summary) if p]
    suffix_3 = "\n\n".join(suffix_3_parts)

    embeds = []
    embeds.extend(build_split_embeds("Embed 1/3 優先買入推薦", title_1, prefix_1, buy_cards, color_1))
    embeds.extend(build_split_embeds("Embed 2/3 強勢龍頭觀察名單", title_2, prefix_2, watch_cards, 15844367))
    embeds.extend(
        build_split_embeds(
            "Embed 3/3 早期轉勢潛伏名單",
            title_3,
            prefix_3,
            early_cards,
            10181046,
            suffix_text=suffix_3,
            footer={"text": footer_text},
            timestamp=now_iso,
        )
    )
    return embeds


def get_discord_webhook_urls():
    env_keys = sorted(
        (k for k in os.environ if k.startswith('DISCORD_WEBHOOK_URL')),
        key=lambda k: (k != 'DISCORD_WEBHOOK_URL', k == 'DISCORD_WEBHOOK_URLS', k),
    )
    urls = []
    seen = set()
    for key in env_keys:
        raw_val = os.environ.get(key, '')
        for token in re.split(r'[\s,;]+', raw_val.strip()):
            if token and token not in seen:
                seen.add(token)
                urls.append(token)
    return urls


def send_single_embed(webhook_url, embed, label):
    payload = {"embeds": [embed]}
    for attempt in range(2):
        resp = requests.post(webhook_url, json=payload, timeout=30)
        if resp.status_code in (200, 204):
            print(f"✅ 成功發送：{label}")
            return
        elif resp.status_code == 429 and attempt == 0:
            wait = float(resp.json().get("retry_after", 2.0))
            time.sleep(wait + 0.5)
        else:
            raise RuntimeError(f"❌ [{label}] 發送失敗，狀態碼：{resp.status_code}, 回應：{resp.text}")


def send_to_discord(embeds, dry_run=False):
    if dry_run:
        print("\n" + "=" * 72)
        print("🧪 DRY-RUN 模式：以下為產出嘅 Discord Embed 預覽（未實際推送、未寫入歷史檔）")
        print("=" * 72)
        for label, embed in embeds:
            desc = embed.get('description', '')
            print(f"\n--- {label} | Title: {embed.get('title')} (len={len(desc)}/4096) ---")
            print(desc)
            if embed.get('footer'):
                print(f"[Footer] {embed['footer'].get('text')}")
        return

    webhook_urls = get_discord_webhook_urls()
    if not webhook_urls:
        raise RuntimeError("❌ 錯誤：未設定 DISCORD_WEBHOOK_URL 環境變數。")

    errors = []
    total_targets = len(webhook_urls)
    for target_idx, webhook_url in enumerate(webhook_urls, 1):
        target_tag = f" [Webhook {target_idx}/{total_targets}]" if total_targets > 1 else ""
        try:
            for idx, (label, embed) in enumerate(embeds):
                send_single_embed(webhook_url, embed, f"{label}{target_tag}")
                if idx < len(embeds) - 1:
                    time.sleep(0.8)
        except Exception as exc:
            err_msg = f"Webhook {target_idx}/{total_targets} 發送異常：{exc}"
            print(f"⚠️ {err_msg}")
            errors.append(err_msg)

    if errors:
        raise RuntimeError(" | ".join(errors))


def should_save_history(
    session_label: str,
    is_intraday_env: bool,
    is_intraday_bar: bool,
    dry_run: bool,
    is_github_actions: bool = False,
) -> bool:
    """Strictly control when stock_history.json is updated (P0 Fix).

    - Never write in dry-run or intraday mode.
    - When SESSION_LABEL is specified (or in GitHub Actions), ONLY write for official EOD ('收市定稿').
      This stops '17:50 覆盤' and '手動測試' from corrupting official EOD records.
    """
    if dry_run or is_intraday_env or is_intraday_bar:
        return False
    clean_label = (session_label or "").strip()
    if is_github_actions or clean_label:
        return clean_label in OFFICIAL_HISTORY_SESSIONS
    return True


def parse_args():
    parser = argparse.ArgumentParser(description="US-Stock-RS-Bot (Scheme C Institutional Quant Screener)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=os.environ.get("DRY_RUN", "false").lower() == "true",
        help="執行完整選股並列印 Discord 預覽，但不推送 Webhook、不寫入 stock_history.json",
    )
    parser.add_argument(
        "--skip-fundamentals",
        action="store_true",
        default=os.environ.get("SKIP_FUNDAMENTALS", "false").lower() == "true",
        help="略過候選股基本面與財報 API 抓取（僅供快速測試）",
    )
    return parser.parse_args()


# ==========================================
# 6. 主程式入口
# ==========================================
if __name__ == "__main__":
    args = parse_args()
    session_label = os.environ.get("SESSION_LABEL", "").strip()
    is_intraday_env = os.environ.get("IS_INTRADAY_RUN", "false").lower() == "true"
    is_github_actions = os.environ.get("GITHUB_ACTIONS", "false").lower() == "true"

    prev_history = load_previous_history()
    (
        buy_df,
        watch_df,
        early_df,
        macro_header,
        macro_risk,
        trade_date,
        funnel_stats,
        intraday_meta,
        perf_summary,
        exit_alerts,
        retention_cutoff_date,
    ) = run_stock_screener(
        prev_history=prev_history,
        session_label=session_label,
        skip_fundamentals=args.skip_fundamentals,
    )

    embeds = build_all_embeds(
        buy_df,
        watch_df,
        early_df,
        macro_header,
        macro_risk,
        trade_date,
        funnel_stats,
        prev_history,
        intraday_meta,
        perf_summary,
        exit_alerts=exit_alerts,
    )
    send_to_discord(embeds, dry_run=args.dry_run)

    if should_save_history(
        session_label=session_label,
        is_intraday_env=is_intraday_env,
        is_intraday_bar=bool(intraday_meta.get('is_intraday_bar')),
        dry_run=args.dry_run,
        is_github_actions=is_github_actions,
    ):
        save_current_history(
            buy_df,
            watch_df,
            early_df,
            trade_date,
            retention_cutoff_date=retention_cutoff_date,
            macro_mult=float(macro_risk['mult']),
        )
        print(f"💾 已寫入正式收市紀錄至 stock_history.json（日期：{trade_date}）")
    else:
        reason = "DRY-RUN" if args.dry_run else (
            "盤中模式" if (is_intraday_env or intraday_meta.get('is_intraday_bar'))
            else f"非收市定稿時段 ({session_label or '未指定'})"
        )
        print(f"🛡️ {reason}：已略過寫入 stock_history.json，保護正式收市歷史紀錄。")
