import io
import os
import json
import time
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
import requests
import yfinance as yf
import pandas as pd
import numpy as np

# ==========================================
# 1. 核心選股、買點型態、止跌濾網、真龍頭、潛伏起漲與風控參數
# ==========================================
BENCHMARK = 'SPY'
EQUAL_WEIGHT_BENCHMARK = 'RSP'
VIX_TICKER = '^VIX'
VIX3M_TICKER = '^VIX3M'
HISTORY_FILE = 'stock_history.json'

# 下載防限流參數（適配約 1,100 檔黃金甜區規模）
DOWNLOAD_BATCH_SIZE = 50          # 每批下載 50 檔
DOWNLOAD_BATCH_SLEEP = 1.0        # 每批間隔休眠秒數（如遇限流可調高至 1.2–1.5）
MAX_RETRY_MISSING = 60            # 失敗標的單線程補抓上限

# 基礎篩選門檻（主榜 RS 80+ 強勢龍頭）
MIN_PRICE = 10.0                  # 最低股價（過濾仙股）
MIN_AVG_DOLLAR_VOL = 30_000_000   # 20 日均成交額至少 3,000 萬美元（兼顧中型成長股 VCP 縮量期）
MIN_RS_RATING = 80                # 主榜只推薦全市場 RS 80 分以上強勢股
MAX_DIST_52W_HIGH_PCT = 20.0      # 距離 52 週高點唔超過 20%
MIN_ABOVE_52W_LOW_PCT = 25.0      # 較 52 週低點已反彈至少 25%

# 潛伏起漲榜單參數（Embed 3/3：RS 60–79 剛轉強未過熱）
EARLY_RS_MIN = 60                 # 潛伏名單最低 RS 評分
EARLY_RS_MAX = 79                 # 潛伏名單最高 RS 評分（銜接主榜 80+）
EARLY_BUY_MAX_EXT = 6.0           # 潛伏股買點乖離上限收緊至 +6%
EARLY_MAX_DIST_HIGH_PCT = 25.0    # 容許距 52 週高點 25% 內
TOP_EARLY_COUNT = 10              # 潛伏起漲名單顯示前 10 檔

# 防追高買點區間、VCP 縮量與 EMA21 止跌濾網參數
BUY_ZONE_MIN_EXT = -1.0           # 收緊至只容許輕微跌穿 EMA21 1% 以內
BUY_ZONE_MAX_EXT = 8.0            # 距離 EMA21 8% 以內屬於安全可買區；超過 8% 撥入「乖離偏高觀察」
EMA21_PULLBACK_MAX_EXT = 2.5      # 回踩 EMA21 判定上限（-1.0% 至 +2.5%）
PULLBACK_MAX_DOWN_VOL = 1.0       # 下跌日量比上限（≤ 1.0x 代表縮量回調，唔放量下跌）
PULLBACK_MIN_CLOSE_POS = 0.55     # 下影線支撐門檻（收市價位於全日波幅 55% 以上）
VCP_RANGE_RATIO_MAX = 0.78        # 價窄：近 5 日平均振幅 ÷ 近 20 日平均振幅 上限
VCP_VOL_RATIO_MAX = 0.85          # 真縮量：近 5 日均量 ÷ 近 20 日均量 上限
VCP_MAX_DIST_HIGH_PCT = 10.0      # 高位蓄勢：距離 52 週高點 10% 以內

# 真龍頭強化參數（RS Line 52 週新高 + 個股跑贏所屬板塊 ETF）
RS_LINE_HIGH_TOLERANCE = 0.995    # RS Line 處於 52 週高點 99.5% 以上即視為創年高
RS_BLUE_DOT_MIN_DIST = 2.0        # 股價仍距年高 ≥ 2% 但 RS 線已創高（先行創高藍點）
RS_BLUE_DOT_BONUS = 5.0           # 🔵RS先行創高 加分
RS_NEW_HIGH_BONUS = 3.0           # ⚡RS創年高 加分
SECTOR_LEADER_BONUS = 3.0         # 👑近 1M & 3M 雙雙跑贏所屬板塊 ETF 加分
SECTOR_LAGGARD_PENALTY = -2.0     # 🐢近 1M & 3M 雙雙跑輸所屬板塊 ETF 扣分

# 單筆風險倉位與止損參數
RISK_PER_TRADE_PCT = 1.0          # 每筆交易最大承受總資金虧損 1.0% (1R)
MAX_SINGLE_POS_PCT = 15.0         # 單隻個股最大倉位上限 15%
ATR_PERIOD = 14                   # 14 日 Wilder ATR
ATR_MULTIPLIER = 2.0              # 2 倍 ATR 止損
EARNINGS_WARN_DAYS = 7            # 財報倒數 7 天內亮紅燈避雷
TOP_BUY_COUNT = 10                # 優先推薦買入前 10 檔
TOP_WATCH_COUNT = 10              # 強勢但乖離偏高觀察前 10 檔

# 11 大一級板塊 ETF 與中文名稱對照（Top-Down 聯動基準）
SECTOR_ETFS = {
    'XLK': '科技',
    'XLF': '金融',
    'XLV': '醫療保健',
    'XLY': '非必需消費',
    'XLP': '必需消費',
    'XLE': '能源',
    'XLI': '工業',
    'XLU': '公用事業',
    'XLB': '原材料',
    'XLRE': '房地產',
    'XLC': '通訊服務'
}

# 板塊 RRG 象限對個股買點評分嘅 Top-Down 聯動加減分
SECTOR_QUAD_BONUS = {
    'Leading': 6.0,
    'Improving': 3.0,
    'Weakening': 0.0,
    'Lagging': -3.0
}

QUADRANT_META = {
    'Leading': ('🟢', '領先'),
    'Improving': ('🔵', '改善'),
    'Weakening': ('🟡', '轉弱'),
    'Lagging': ('🔴', '落後')
}

# ==========================================
# 2. 自訂 15 大熱門主題補充股池：ticker -> (中文主題標籤, 對應板塊ETF)
# ==========================================
CUSTOM_THEMATIC_STOCKS = {
    # --- 1. 熱門 AI 算力與晶片 ---
    'NVDA': ('熱門AI', 'XLK'),
    'AVGO': ('熱門AI', 'XLK'),
    'TSM':  ('熱門AI', 'XLK'),
    'ASML': ('熱門AI', 'XLK'),
    'ARM':  ('熱門AI', 'XLK'),
    'AMD':  ('熱門AI', 'XLK'),
    'MU':   ('熱門AI', 'XLK'),
    'MRVL': ('熱門AI', 'XLK'),
    'SMCI': ('熱門AI', 'XLK'),
    'PLTR': ('熱門AI', 'XLK'),
    'APP':  ('熱門AI', 'XLK'),
    'ALAB': ('熱門AI', 'XLK'),
    'CRDO': ('熱門AI', 'XLK'),
    'NBIS': ('熱門AI', 'XLK'),
    'CRWV': ('熱門AI', 'XLK'),
    'IONQ': ('量子AI', 'XLK'),

    # --- 2. AI 電力與核電基建 ---
    'CEG':  ('AI核電', 'XLU'),
    'VST':  ('AI電力', 'XLU'),
    'TLN':  ('AI電力', 'XLU'),
    'OKLO': ('AI核電', 'XLU'),
    'SMR':  ('AI核電', 'XLU'),
    'GEV':  ('AI電力', 'XLI'),

    # --- 3. 光通信與高速互連 ---
    'COHR': ('光通信', 'XLK'),
    'LITE': ('光通信', 'XLK'),
    'AAOI': ('光通信', 'XLK'),
    'FN':   ('光通信', 'XLK'),
    'CIEN': ('光通信', 'XLK'),
    'GLW':  ('光通信', 'XLK'),
    'ANET': ('光通信', 'XLK'),
    'CLS':  ('光通信', 'XLK'),

    # --- 4. 數據中心、液冷與電氣基建 ---
    'VRT':  ('數據中心', 'XLI'),
    'MOD':  ('數據中心', 'XLI'),
    'EQIX': ('數據中心', 'XLRE'),
    'DLR':  ('數據中心', 'XLRE'),
    'IRM':  ('數據中心', 'XLRE'),
    'APLD': ('數據中心', 'XLK'),
    'ETN':  ('數據中心', 'XLI'),
    'PWR':  ('數據中心', 'XLI'),
    'FIX':  ('數據中心', 'XLI'),

    # --- 5. 軟件、雲端與網絡安全 ---
    'SNOW': ('軟件雲端', 'XLK'),
    'NET':  ('軟件雲端', 'XLK'),
    'DDOG': ('軟件雲端', 'XLK'),
    'MDB':  ('軟件雲端', 'XLK'),
    'GTLB': ('軟件雲端', 'XLK'),
    'IOT':  ('軟件雲端', 'XLK'),
    'MNDY': ('軟件雲端', 'XLK'),
    'CFLT': ('軟件雲端', 'XLK'),
    'CRWD': ('軟件網安', 'XLK'),
    'ZS':   ('軟件網安', 'XLK'),
    'PANW': ('軟件網安', 'XLK'),
    'S':    ('軟件網安', 'XLK'),
    'OKTA': ('軟件網安', 'XLK'),
    'NOW':  ('軟件雲端', 'XLK'),
    'CRM':  ('軟件雲端', 'XLK'),
    'ORCL': ('軟件雲端', 'XLK'),
    'MSFT': ('軟件雲端', 'XLK'),
    'SHOP': ('軟件電商', 'XLK'),
    'RDDT': ('軟件社群', 'XLC'),
    'SPOT': ('軟件串流', 'XLC'),
    'DUOL': ('軟件AI',   'XLY'),

    # --- 6. 醫療設備、AI醫療與健康服務 ---
    'ISRG': ('醫療設備', 'XLV'),
    'BSX':  ('醫療設備', 'XLV'),
    'SYK':  ('醫療設備', 'XLV'),
    'DXCM': ('醫療設備', 'XLV'),
    'PODD': ('醫療設備', 'XLV'),
    'TMDX': ('醫療設備', 'XLV'),
    'HIMS': ('數碼醫療', 'XLV'),
    'TEM':  ('AI醫療',   'XLV'),
    'UNH':  ('醫療保險', 'XLV'),
    'ELV':  ('醫療保險', 'XLV'),
    'MCK':  ('醫療分銷', 'XLV'),
    'COR':  ('醫療分銷', 'XLV'),
    'CAH':  ('醫療分銷', 'XLV'),
    'IDXX': ('醫療診斷', 'XLV'),
    'EW':   ('醫療設備', 'XLV'),
    'MDT':  ('醫療設備', 'XLV'),

    # --- 7. 製藥與生技 ---
    'LLY':  ('製藥減肥', 'XLV'),
    'NVO':  ('製藥減肥', 'XLV'),
    'VKTX': ('生技減肥', 'XLV'),
    'VRTX': ('生技製藥', 'XLV'),
    'REGN': ('生技製藥', 'XLV'),
    'ABBV': ('大型製藥', 'XLV'),
    'AMGN': ('大型製藥', 'XLV'),
    'GILD': ('大型製藥', 'XLV'),
    'BMY':  ('大型製藥', 'XLV'),
    'MRK':  ('大型製藥', 'XLV'),
    'PFE':  ('大型製藥', 'XLV'),
    'ARGX': ('生技製藥', 'XLV'),
    'ALNY': ('生技製藥', 'XLV'),
    'INSM': ('生技製藥', 'XLV'),
    'PCVX': ('生技製藥', 'XLV'),
    'AZN':  ('大型製藥', 'XLV'),

    # --- 8. 加密礦股與數位資產 ---
    'IREN': ('加密礦股', 'XLK'),
    'CLSK': ('加密礦股', 'XLK'),
    'MARA': ('加密礦股', 'XLK'),
    'RIOT': ('加密礦股', 'XLK'),
    'CORZ': ('加密礦股', 'XLK'),
    'HUT':  ('加密礦股', 'XLK'),
    'WULF': ('加密礦股', 'XLK'),
    'CIFR': ('加密礦股', 'XLK'),
    'BTDR': ('加密礦股', 'XLK'),
    'MSTR': ('加密資產', 'XLK'),
    'COIN': ('加密交易', 'XLF'),
    'HOOD': ('加密券商', 'XLF'),

    # --- 9. 太空、衛星與無人機國防 ---
    'RKLB': ('太空火箭', 'XLI'),
    'ASTS': ('太空衛星', 'XLC'),
    'LUNR': ('太空探索', 'XLI'),
    'PL':   ('太空衛星', 'XLI'),
    'RDW':  ('太空基建', 'XLI'),
    'KTOS': ('無人機國防', 'XLI'),
    'AVAV': ('無人機國防', 'XLI'),
    'LHX':  ('航天國防', 'XLI'),
    'NOC':  ('航天國防', 'XLI'),
    'LMT':  ('航天國防', 'XLI'),
    'RTX':  ('航天國防', 'XLI'),
    'HEI':  ('航天零件', 'XLI'),
    'TDG':  ('航天零件', 'XLI'),

    # --- 10. 防守必消、公用與穩健現金牛 ---
    'COST':  ('防守零售', 'XLP'),
    'WMT':   ('防守零售', 'XLP'),
    'PG':    ('防守必消', 'XLP'),
    'KO':    ('防守必消', 'XLP'),
    'PEP':   ('防守必消', 'XLP'),
    'PM':    ('防守高息', 'XLP'),
    'MO':    ('防守高息', 'XLP'),
    'CL':    ('防守必消', 'XLP'),
    'KR':    ('防守零售', 'XLP'),
    'NEE':   ('防守公用', 'XLU'),
    'SO':    ('防守公用', 'XLU'),
    'DUK':   ('防守公用', 'XLU'),
    'AEP':   ('防守公用', 'XLU'),
    'WM':    ('防守環保', 'XLI'),
    'RSG':   ('防守環保', 'XLI'),
    'BRK-B': ('防守金融', 'XLF'),
    'PGR':   ('防守保險', 'XLF'),
    'CB':    ('防守保險', 'XLF'),

    # --- 11. 貴金屬、銅與戰略資源（補齊 XLB 原材料盲區） ---
    'NEM':  ('黃金礦業', 'XLB'),
    'AEM':  ('黃金礦業', 'XLB'),
    'WPM':  ('貴金屬',   'XLB'),
    'FNV':  ('貴金屬',   'XLB'),
    'AU':   ('黃金礦業', 'XLB'),
    'PAAS': ('白銀礦業', 'XLB'),
    'FCX':  ('銅礦資源', 'XLB'),
    'SCCO': ('銅礦資源', 'XLB'),
    'CCJ':  ('核電鈾礦', 'XLE'),
    'UEC':  ('核電鈾礦', 'XLE'),
    'MP':   ('稀土資源', 'XLB'),

    # --- 12. 油氣基建與 LNG 能源（補齊 XLE 能源盲區） ---
    'LNG':  ('天然氣LNG', 'XLE'),
    'TPL':  ('油氣特許',  'XLE'),
    'EQT':  ('天然氣',    'XLE'),
    'TRGP': ('油氣管道',  'XLE'),
    'AR':   ('天然氣',    'XLE'),
    'FANG': ('頁岩油氣',  'XLE'),
    'SLB':  ('油田服務',  'XLE'),
    'FTI':  ('油田服務',  'XLE'),
    'ET':   ('油氣管道',  'XLE'),

    # --- 13. 金融科技與新世代高成長消費 ---
    'SOFI': ('金融科技', 'XLF'),
    'AFRM': ('金融科技', 'XLF'),
    'NU':   ('金融科技', 'XLF'),
    'TOST': ('金融科技', 'XLF'),
    'UPST': ('金融科技', 'XLF'),
    'XYZ':  ('金融科技', 'XLF'),
    'CAVA': ('新消費',   'XLY'),
    'ONON': ('新消費',   'XLY'),
    'BROS': ('新消費',   'XLY'),
    'WING': ('新消費',   'XLY'),
    'CVNA': ('新消費',   'XLY'),
    'BIRK': ('新消費',   'XLY'),

    # --- 14. 實體 AI、工業機械人與低空飛行器 ---
    'SYM':  ('工業機械人', 'XLI'),
    'TER':  ('工業機械人', 'XLK'),
    'CGNX': ('機器視覺',   'XLK'),
    'PATH': ('AI自動化',   'XLK'),
    'AUR':  ('自動駕駛',   'XLK'),
    'MBLY': ('自動駕駛',   'XLY'),
    'SERV': ('實體AI',     'XLI'),
    'JOBY': ('低空eVTOL',  'XLI'),
    'ACHR': ('低空eVTOL',  'XLI'),

    # --- 15. 跨國高流動性 ADR 龍頭 ---
    'MELI': ('拉美電商',   'XLY'),
    'SE':   ('東南亞科技', 'XLC'),
    'GRAB': ('東南亞科技', 'XLI'),
    'ERJ':  ('跨國航天',   'XLI'),
    'BABA': ('中概電商',   'XLY'),
    'PDD':  ('中概電商',   'XLY'),
    'FUTU': ('跨國券商',   'XLF'),
    'TCOM': ('跨國旅遊',   'XLY'),
    'STNE': ('拉美金融',   'XLF'),
}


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


# ==========================================
# 3. 動態獲取美股股票池 (S&P 500 + S&P MidCap 400 + Nasdaq 100 + 自訂 15 大主題池)
# ==========================================
def fetch_us_stock_universe():
    """從 Wikipedia 抓取 S&P 500 + S&P 400 + Nasdaq 100 及行業，並無縫合併自訂熱門主題股池"""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; StockRSBot/1.0)"}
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
                        (c for c in cols if ("sector" in c.lower() or "icb" in c.lower() or "industry" in c.lower())
                         and "sub" not in c.lower()),
                        None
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

    for sym, (_, sec_etf) in CUSTOM_THEMATIC_STOCKS.items():
        tickers_set.add(sym)
        if sec_etf in SECTOR_ETFS:
            ticker_sector_map[sym] = sec_etf

    for dup in ('GOOG', 'FOXA', 'NWS'):
        tickers_set.discard(dup)

    universe = sorted(tickers_set)
    print(
        f"✅ 成功載入美股黃金甜區監控池（S&P500+400+NDX100+主題）：共 {len(universe)} 檔"
        f"（含 {len(CUSTOM_THEMATIC_STOCKS)} 檔精選主題股｜已匹配行業 {len(ticker_sector_map)} 檔）"
    )
    return universe, ticker_sector_map


# ==========================================
# 4. 歷史上榜紀錄處理（按美股交易日去重，追蹤新上榜與排名變化）
# ==========================================
def load_previous_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"讀取歷史紀錄失敗：{e}")
    return {}


def save_current_history(buy_df, watch_df, early_df, trade_date):
    prev = load_previous_history()
    updated = {}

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

        records = list(prev.get(t, {}).get('records', []))
        entry = {"date": trade_date, "rank": rank, "bucket": bucket, "rs": int(row['rs_rating'])}

        if records and records[-1].get('date') == trade_date:
            records[-1] = entry
        else:
            records = [r for r in records if r.get('date') != trade_date]
            records.append(entry)

        updated[t] = {"records": records[-20:]}

    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(updated, f, ensure_ascii=False, indent=2)


# ==========================================
# 5. 分批安全下載行情（防 SQLite 鎖死＋分段單線程補抓）
# ==========================================
def download_ohlcv_in_batches(
    ticker_list,
    batch_size=DOWNLOAD_BATCH_SIZE,
    sleep_sec=DOWNLOAD_BATCH_SLEEP
):
    """分批下載 1 年日線數據，限制並發防 SQLite database is locked，並自動分段補抓失敗標的"""
    close_parts, high_parts, low_parts, vol_parts = [], [], [], []

    def _fetch_chunk(chunk, threads_opt):
        raw = yf.download(
            chunk,
            period='1y',
            progress=False,
            auto_adjust=True,
            threads=threads_opt
        )
        if raw is None or raw.empty:
            return
        if isinstance(raw.columns, pd.MultiIndex):
            close_parts.append(raw['Close'])
            high_parts.append(raw['High'])
            low_parts.append(raw['Low'])
            vol_parts.append(raw['Volume'])
        else:
            sym = chunk[0]
            close_parts.append(raw[['Close']].rename
