import io
import os
import re
import json
import time
from datetime import datetime, date, timezone, timedelta
from zoneinfo import ZoneInfo
import requests
import yfinance as yf
import pandas as pd
import numpy as np

# ==========================================
# 1. 核心選股、RS 週期權重、買點型態、止跌濾網、真龍頭、潛伏起漲與風控參數
# ==========================================
BENCHMARK = 'SPY'
EQUAL_WEIGHT_BENCHMARK = 'RSP'
VIX_TICKER = '^VIX'
VIX3M_TICKER = '^VIX3M'
HISTORY_FILE = 'stock_history.json'

# 下載防限流與回溯天數參數（465 日曆日 ≈ 15 個月，確保足 252 個交易日計 12M 回報）
DOWNLOAD_LOOKBACK_DAYS = 465      # 用 start 日期精準抓約 15 個月，避免 yfinance 拒收非標準 '15mo'
DOWNLOAD_BATCH_SIZE = 50          # 每批下載 50 檔
DOWNLOAD_BATCH_SLEEP = 1.0        # 每批間隔休眠秒數（如遇限流可調高至 1.2–1.5）
MAX_RETRY_MISSING = 60            # 失敗標的單線程補抓上限

# 經典 IBD 3M–12M RS 週期權重與 63 日下行波動率分母
RS_WEIGHT_3M = 0.40               # 近 3 個月（63 交易日）超額回報權重 40%
RS_WEIGHT_6M = 0.20               # 近 6 個月（126 交易日）超額回報權重 20%
RS_WEIGHT_9M = 0.20               # 近 9 個月（189 交易日）超額回報權重 20%
RS_WEIGHT_12M = 0.20              # 近 12 個月（252 交易日）超額回報權重 20%
RS_VOL_WINDOW = 63                # 使用近 63 日（1 季）下行波動率做風險調整（只罰下跌日）
RS_VOL_FLOOR_PCT = 1.2            # 下行波動率分母下限 1.2%（防低波公用股與併購橫盤股扭曲排名）

# 基礎篩選與併購橫盤過濾門檻
MIN_PRICE = 10.0                  # 最低股價（過濾仙股）
MIN_AVG_DOLLAR_VOL = 30_000_000   # 20 日均成交額至少 3,000 萬美元（兼顧中型成長股 VCP 縮量期）
MIN_RS_RATING = 80                # 主榜只推薦全市場 RS 80 分以上強勢股
MAX_DIST_52W_HIGH_PCT = 20.0      # 主榜距離 52 週高點唔超過 20%
MIN_ABOVE_52W_LOW_PCT = 25.0      # 主榜較 52 週低點已反彈至少 25%
MA_FILTER_MIN_RANGE_10D_PCT = 0.7 # 近 10 日平均日振幅至少 0.7%（過濾併購死水橫盤股）
MA_FILTER_MIN_ATR_PCT = 0.8       # 14 日 ATR 佔股價比例至少 0.8%

# 潛伏起漲／早期轉勢榜單參數（Embed 3/3：不限 50/200MA，捕捉低位剛轉強股）
EARLY_RS_MIN = 45                 # 潛伏名單最低 RS 評分（放寬至 45 捕捉底部剛轉勢股）
EARLY_RS_MAX = 79                 # 潛伏名單最高 RS 評分（銜接主榜 80+）
EARLY_BUY_MAX_EXT = 6.0           # 潛伏股買點乖離上限 +6%
EARLY_MAX_DIST_HIGH_PCT = 45.0    # 容許距 52 週高點 45% 內（涵蓋低於 50MA 早期轉勢）
EARLY_MIN_ABOVE_LOW_PCT = 10.0    # 較 52 週低點至少反彈 10%
EARLY_MIN_EXCESS_1M_PCT = 3.0     # 近 1 個月至少跑贏 SPY +3%
EARLY_EMA21_SLOPE_DAYS = 5        # EMA21 須轉平或向上（今日 ≥ 5 個交易日前）
TOP_EARLY_COUNT = 10              # 潛伏起漲名單顯示前 10 檔

# 防追高買點區間、VCP 縮量、EMA21 止跌與重度派發日濾網參數
BUY_ZONE_MIN_EXT = -1.0           # 收緊至只容許輕微跌穿 EMA21 1% 以內
BUY_ZONE_MAX_EXT = 8.0            # 距離 EMA21 8% 以內屬於安全可買區；超過 8% 撥入「乖離偏高觀察」
EMA21_PULLBACK_MAX_EXT = 2.5      # 回踩 EMA21 判定上限（-1.0% 至 +2.5%）
PULLBACK_MAX_DOWN_VOL = 1.0       # 下跌日量比上限（≤ 1.0x 代表縮量回調，唔放量下跌）
PULLBACK_MIN_CLOSE_POS = 0.55     # 下影線支撐門檻（收市價位於全日波幅 55% 以上）
DIST_DAY_LOOKBACK = 3             # 檢查近 3 個交易日有無重度機構派發日
DIST_DAY_DROP_PCT = -3.0          # 重度派發日單日跌幅門檻（≤ -3.0%）
DIST_DAY_VOL_RATIO = 1.5          # 重度派發日量比門檻（≥ 1.5x 20日均量）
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

# 單筆風險倉位、財報避雷、歷史追蹤與 Discord 防爆字參數
RISK_PER_TRADE_PCT = 1.0          # 每筆交易最大承受總資金虧損 1.0% (1R)
MAX_SINGLE_POS_PCT = 15.0         # 單隻個股最大倉位上限 15%
ATR_PERIOD = 14                   # 14 日 Wilder ATR
ATR_MULTIPLIER = 2.0              # 2 倍 ATR 止損
EARNINGS_DEMOTE_DAYS = 5          # 財報倒數 ≤ 5 天自動移入觀察榜避雷
EARNINGS_WARN_DAYS = 7            # 財報倒數 6–7 天保留原榜並亮紅燈提醒
EARNINGS_CANDIDATE_BUFFER = 8     # 預留候選補位數，確保降級後仍填滿 Top 10
HISTORY_RETENTION_TRADING_DAYS = 30  # 歷史紀錄保留近 30 個交易日內曾上榜標的
PERF_TRACK_LOOKBACK_DAYS = 20     # 績效摘要追蹤近 20 個交易日上榜主買股
DISCORD_EMBED_DESC_LIMIT = 3950   # 單則 Embed 超過 3950 字元自動按卡片邊界拆分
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
# 4. 歷史上榜紀錄處理（按美股交易日去重，追蹤同榜升降與跨榜晉級）
# ==========================================
def load_previous_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"讀取歷史紀錄失敗：{e}")
    return {}


def save_current_history(buy_df, watch_df, early_df, trade_date, retention_cutoff_date=None):
    """保留近 30 個交易日內曾上榜的所有個股（不清空暫時落榜股），並記錄當日價位與止損位"""
    prev = load_previous_history()
    updated = {}

    if retention_cutoff_date is None:
        retention_cutoff_date = (
            datetime.now(ZoneInfo("America/New_York")).date() - timedelta(days=45)
        ).strftime('%Y-%m-%d')

    # 先保留過去 30 個交易日內仍有紀錄的歷史標的（避免暫時落榜 1 天被誤清）
    for t, payload in prev.items():
        recs = [
            r for r in payload.get('records', [])
            if isinstance(r, dict) and r.get('date', '') >= retention_cutoff_date
        ]
        if recs:
            updated[t] = {"records": recs[-HISTORY_RETENTION_TRADING_DAYS:]}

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
        }

        records = [r for r in records if r.get('date') != trade_date]
        records.append(entry)
        records.sort(key=lambda r: r.get('date', ''))
        updated[t] = {"records": records[-HISTORY_RETENTION_TRADING_DAYS:]}

    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(updated, f, ensure_ascii=False, indent=2)


def calc_recent_buy_performance(prev_history, close_df, low_df, spy_dates, trade_date):
    """用最新行情自動追蹤近 20 個交易日上榜主買股嘅 5D／10D 勝率、平均報酬與觸損率"""
    if not prev_history or close_df.empty or len(spy_dates) < 6:
        return "📈 **近20日主買追蹤**：樣本累積中（待滿 5 個交易日後自動統計）"

    date_strs = [d.strftime('%Y-%m-%d') for d in spy_dates]
    date_to_pos = {ds: idx for idx, ds in enumerate(date_strs)}
    window_start_idx = max(0, len(date_strs) - (PERF_TRACK_LOOKBACK_DAYS + 1))
    window_start_date = date_strs[window_start_idx]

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

        # 同一隻股連續霸榜時，至少間隔 5 個交易日才算一筆新訊號（防重複計數）
        last_sig_pos = None
        for r in buy_recs:
            pos = date_to_pos[r['date']]
            if last_sig_pos is not None and (pos - last_sig_pos) < 5:
                continue
            entry_price = r.get('price')
            if entry_price is None or not np.isfinite(float(entry_price)) or float(entry_price) <= 0:
                fallback_px = close_df[t].iloc[pos]
                if pd.isna(fallback_px) or not np.isfinite(fallback_px) or float(fallback_px) <= 0:
                    continue
                entry_price = float(fallback_px)
            else:
                entry_price = float(entry_price)

            raw_stop = r.get('stop_price')
            stop_price = (
                float(raw_stop)
                if raw_stop is not None and np.isfinite(float(raw_stop)) and float(raw_stop) > 0
                else None
            )
            signals.append((t, pos, entry_price, stop_price))
            last_sig_pos = pos

    n_bars = len(close_df)
    parts = []
    for horizon in (5, 10):
        rets = []
        stop_hits = 0
        stop_checked = 0
        for t, pos, entry_px, stop_px in signals:
            exit_pos = pos + horizon
            if exit_pos >= n_bars:
                continue
            exit_px = close_df[t].iloc[exit_pos]
            if pd.isna(exit_px) or not np.isfinite(exit_px):
                continue
            exit_px = float(exit_px)

            hit_stop = False
            if stop_px is not None and t in low_df.columns:
                stop_checked += 1
                fwd_lows = low_df[t].iloc[pos + 1:exit_pos + 1].dropna()
                if not fwd_lows.empty and float(fwd_lows.min()) <= stop_px:
                    hit_stop = True
                    stop_hits += 1

            realized_ret = ((stop_px - entry_px) / entry_px * 100.0) if hit_stop else ((exit_px - entry_px) / entry_px * 100.0)
            if np.isfinite(realized_ret):
                rets.append(realized_ret)

        if rets:
            win_rate = sum(1 for x in rets if x > 0) / len(rets) * 100.0
            avg_ret = float(np.mean(rets))
            if stop_checked > 0:
                stop_rate = stop_hits / stop_checked * 100.0
                stop_txt = f" · 觸損 {stop_rate:.0f}%"
            else:
                stop_txt = ""
            parts.append(f"{horizon}D 勝率 {win_rate:.0f}% · 均報 {avg_ret:+.1f}%{stop_txt} (n={len(rets)})")

    if not parts:
        return "📈 **近20日主買追蹤**：樣本累積中（待滿 5 個交易日後自動統計）"
    return f"📈 **近20日主買追蹤**：{'｜'.join(parts)}"


# ==========================================
# 5. 分批安全下載約 15 個月日線行情（防 SQLite 鎖死＋分段單線程補抓）
# ==========================================
def download_ohlcv_in_batches(
    ticker_list,
    batch_size=DOWNLOAD_BATCH_SIZE,
    sleep_sec=DOWNLOAD_BATCH_SLEEP,
    lookback_days=DOWNLOAD_LOOKBACK_DAYS
):
    """分批下載約 15 個月日線數據（足夠計算 252 日 12M 回報），限制並發並自動分段補抓失敗標的"""
    start_str = (date.today() - timedelta(days=lookback_days)).strftime('%Y-%m-%d')
    close_parts, high_parts, low_parts, vol_parts = [], [], [], []

    def _fetch_chunk(chunk, threads_opt):
        raw = yf.download(
            chunk,
            start=start_str,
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

    print(f"📅 行情起始日期：{start_str}（約 15 個月，支援經典 3M–12M RS 計算）")
    for i in range(0, len(ticker_list), batch_size):
        chunk = ticker_list[i:i + batch_size]
        print(f"正在下載第 {i + 1}–{min(i + batch_size, len(ticker_list))} 檔行情...")
        try:
            _fetch_chunk(chunk, threads_opt=4)
        except Exception as e:
            print(f"⚠️ 批次 {i // batch_size + 1} 下載異常：{e}")

        if i + batch_size < len(ticker_list):
            time.sleep(sleep_sec)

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
        close_df = _merge(close_parts)
        high_df = _merge(high_parts)
        low_df = _merge(low_parts)
        vol_df = _merge(vol_parts)

    return close_df, high_df, low_df, vol_df


def get_earnings_warning(ticker):
    """查詢下次財報日期（以紐約日期計），回傳 (顯示文字, 是否亮紅燈, 剩餘天數)"""
    try:
        cal = yf.Ticker(ticker).calendar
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

        today = datetime.now(ZoneInfo("America/New_York")).date()
        valid_days = []
        for ed in earn_dates:
            if isinstance(ed, datetime):
                d = ed.date()
            elif isinstance(ed, date):
                d = ed
            elif isinstance(ed, pd.Timestamp):
                d = ed.date()
            else:
                continue
            diff = (d - today).days
            if diff >= 0:
                valid_days.append((diff, d))

        if valid_days:
            valid_days.sort(key=lambda x: x[0])
            days_left, next_d = valid_days[0]
            if days_left <= EARNINGS_WARN_DAYS:
                return f"🚨財報剩{days_left}日({next_d.strftime('%m/%d')})", True, days_left
            elif days_left <= 14:
                return f"📅財報 {next_d.strftime('%m/%d')}", False, days_left
            return "", False, days_left
    except Exception:
        pass
    return "", False, None


def calc_sector_rrg_states(close_df):
    """用與板塊 Bot 一致嘅 EMA 100 軸標準化 RRG 判定 11 大板塊強弱象限"""
    spy_s = close_df[BENCHMARK].dropna()
    sector_states = {}

    for etf, zh_name in SECTOR_ETFS.items():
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
        sector_states[etf] = {
            'etf': etf,
            'name': zh_name,
            'quadrant': quad,
            'emoji': emoji,
            'quad_zh': quad_zh,
            'ratio_z': ratio_z,
            'bonus': SECTOR_QUAD_BONUS[quad]
        }

    return sector_states


def build_macro_header(close_df, raw_vix, raw_vix3m, trade_date, sector_states, intraday_meta):
    """頂部大市濾網（SPY / RSP / VIX / VIX3M + 四檔動態倉位係數 + 今日領先板塊速覽 + 盤中標示）"""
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

    vix_line = ""
    vix_elevated = False
    vix_inverted = False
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
            if not aligned.empty:
                ratio = float((aligned['v'] / aligned['v3']).iloc[-1])
                vix_inverted = ratio >= 1.0
                t_tag = "倒掛⚠️" if vix_inverted else "正價差"
                term_txt = f" · 期限比 `{ratio:.2f}` ({t_tag})"

        vix_line = f"\n{v_emoji} **VIX** `{v_now:.2f}` (`{v_chg:+.1f}%`){term_txt}"

    # 四檔動態倉位係數（最嚴格條件優先）
    if not spy_above_200:
        macro_mult = 0.25
        macro_tier_emoji, macro_tier_label = "🔴", "空頭警戒"
        macro_reason = "SPY 跌破 200MA"
    elif (not spy_above_50) or vix_inverted:
        macro_mult = 0.50
        macro_tier_emoji, macro_tier_label = "🟠", "中度警戒"
        reasons = []
        if not spy_above_50:
            reasons.append("SPY 破 50MA")
        if vix_inverted:
            reasons.append("VIX 倒掛")
        macro_reason = " + ".join(reasons)
    elif rsp_weak or vix_elevated:
        macro_mult = 0.75
        macro_tier_emoji, macro_tier_label = "🟡", "輕度警戒"
        reasons = []
        if rsp_weak:
            reasons.append("RSP 弱於 50MA")
        if vix_elevated:
            reasons.append("VIX ≥ 20")
        macro_reason = " + ".join(reasons)
    else:
        macro_mult = 1.00
        macro_tier_emoji, macro_tier_label = "🟢", "全多頭"
        macro_reason = "大市健康"

    macro_risk = {
        'mult': macro_mult,
        'emoji': macro_tier_emoji,
        'label': macro_tier_label,
        'reason': macro_reason,
    }
    sizing_line = f"\n{macro_tier_emoji} **倉位係數** `{macro_mult:g}x` · {macro_tier_label} ({macro_reason})"

    leading_secs = sorted(
        [v for v in sector_states.values() if v['quadrant'] == 'Leading'],
        key=lambda x: x['ratio_z'],
        reverse=True
    )
    if leading_secs:
        lead_tags = " · ".join(f"`{s['name']}({s['etf']})`" for s in leading_secs[:5])
        sector_line = f"\n🔥 **領先板塊**：{lead_tags}"
    else:
        sector_line = "\n🔥 **領先板塊**：暫無（資金高度防守）"

    if intraday_meta.get('is_intraday_bar'):
        title_line = f"### ⚡ 美股盤中環境濾網｜{trade_date}（紐約 {intraday_meta['ny_time']}）"
        intraday_note = (
            f"\n-# 📊 已按 {intraday_meta['vol_progress_pct']}% 進度換算全日預估量"
            f"（盤中僅供參考，唔會覆寫正式收市歷史排名）"
        )
    else:
        title_line = f"### 📡 美股環境濾網｜{trade_date}"
        intraday_note = ""

    header = (
        f"{title_line}\n"
        f"{spy_emoji} **SPY** · {spy_state}"
        f"{rsp_line}"
        f"{vix_line}"
        f"{sizing_line}"
        f"{sector_line}"
        f"{intraday_note}"
    )
    return header, macro_risk


# ==========================================
# 6. 經典 IBD 3M–12M RS（63 日下行波動率）、防併購橫盤、全買區止跌派發、財報避雷與三榜分流
# ==========================================
def run_stock_screener(prev_history=None):
    universe, ticker_sector_map = fetch_us_stock_universe()
    macro_tickers = [BENCHMARK, EQUAL_WEIGHT_BENCHMARK, VIX_TICKER, VIX3M_TICKER] + list(SECTOR_ETFS.keys())
    all_symbols = sorted(set(universe + macro_tickers))

    close_raw, high_raw, low_raw, vol_raw = download_ohlcv_in_batches(
        all_symbols,
        batch_size=DOWNLOAD_BATCH_SIZE,
        sleep_sec=DOWNLOAD_BATCH_SLEEP,
        lookback_days=DOWNLOAD_LOOKBACK_DAYS
    )

    if BENCHMARK not in close_raw.columns or close_raw[BENCHMARK].dropna().empty:
        raise ValueError(f"❌ 無法取得基準 {BENCHMARK} 數據。")

    raw_vix = close_raw[VIX_TICKER].dropna() if VIX_TICKER in close_raw.columns else pd.Series(dtype=float)
    raw_vix3m = close_raw[VIX3M_TICKER].dropna() if VIX3M_TICKER in close_raw.columns else pd.Series(dtype=float)

    spy_dates = close_raw[BENCHMARK].dropna().index
    close_df = close_raw.reindex(spy_dates).ffill(limit=2)
    high_df = high_raw.reindex(spy_dates).ffill(limit=2)
    low_df = low_raw.reindex(spy_dates).ffill(limit=2)
    vol_df = vol_raw.reindex(spy_dates).fillna(0.0).astype(float)

    if len(close_df) < 253:
        raise ValueError(f"❌ SPY 數據不足 253 個交易日（目前僅 {len(close_df)} 筆），無法計算完整 12M RS。")

    # 盤中自動偵測與全日預估量換算（按美股 U 型成交量曲線，休市日唔會誤乘）
    ny_now = datetime.now(ZoneInfo("America/New_York"))
    ny_min = ny_now.hour * 60 + ny_now.minute
    is_intraday_bar = (
        ny_now.weekday() < 5
        and (9 * 60 + 30) <= ny_min < (16 * 60)
        and spy_dates[-1].date() == ny_now.date()
    )
    vol_progress_pct = None
    if is_intraday_bar:
        elapsed_frac = max((ny_min - (9 * 60 + 30)) / 390.0, 0.08)
        vol_progress = min(elapsed_frac ** 0.78, 1.0)
        vol_df.iloc[-1] = vol_df.iloc[-1] / vol_progress
        vol_progress_pct = int(round(vol_progress * 100))
        print(f"⚡ 盤中模式（紐約 {ny_now.strftime('%H:%M %Z')}）：已按 {vol_progress_pct}% 進度換算全日預估量")

    intraday_meta = {
        'is_intraday_bar': is_intraday_bar,
        'ny_time': ny_now.strftime('%H:%M %Z'),
        'vol_progress_pct': vol_progress_pct
    }

    trade_date = spy_dates[-1].strftime('%Y-%m-%d')
    retention_idx = max(0, len(spy_dates) - HISTORY_RETENTION_TRADING_DAYS)
    retention_cutoff_date = spy_dates[retention_idx].strftime('%Y-%m-%d')

    sector_states = calc_sector_rrg_states(close_df)
    macro_header, macro_risk = build_macro_header(
        close_df, raw_vix, raw_vix3m, trade_date, sector_states, intraday_meta
    )
    macro_mult = float(macro_risk['mult'])

    # 計算近 20 日主買上榜追蹤績效摘要
    perf_summary = calc_recent_buy_performance(
        prev_history or {}, close_df, low_df, spy_dates, trade_date
    )

    # 計算多週期回報與 63 日（1 季）下行波動率（Downside Deviation，下限 1.2%，只罰下跌日）
    daily_ret = close_df.pct_change(1, fill_method=None)
    neg_daily_ret = daily_ret.clip(upper=0.0)
    downside_vol_63d = (
        np.sqrt((neg_daily_ret ** 2).rolling(RS_VOL_WINDOW, min_periods=30).mean().iloc[-1]) * 100.0
    ).clip(lower=RS_VOL_FLOOR_PCT)

    r_1m = close_df.pct_change(21, fill_method=None).iloc[-1]
    r_3m = close_df.pct_change(63, fill_method=None).iloc[-1]
    r_6m = close_df.pct_change(126, fill_method=None).iloc[-1]
    r_9m = close_df.pct_change(189, fill_method=None).iloc[-1]
    r_12m = close_df.pct_change(252, fill_method=None).iloc[-1]

    spy_1m = float(r_1m[BENCHMARK]) if pd.notna(r_1m[BENCHMARK]) else 0.0
    spy_3m = float(r_3m[BENCHMARK]) if pd.notna(r_3m[BENCHMARK]) else 0.0
    spy_6m = float(r_6m[BENCHMARK]) if pd.notna(r_6m[BENCHMARK]) else spy_3m
    spy_9m = float(r_9m[BENCHMARK]) if pd.notna(r_9m[BENCHMARK]) else spy_6m
    spy_12m = float(r_12m[BENCHMARK]) if pd.notna(r_12m[BENCHMARK]) else spy_9m

    # Step A：對全體有效股票計算經典 IBD 3M–12M 權重 ÷ 63 日下行波動率（下限 1.2%），映射為 1–99 評分
    raw_rs_map = {}
    for t in universe:
        if t not in close_df.columns or pd.isna(close_df[t].iloc[-1]):
            continue
        if pd.isna(r_3m.get(t)):
            continue
        vol_val = downside_vol_63d.get(t)
        if pd.isna(vol_val) or not np.isfinite(vol_val) or float(vol_val) <= 0:
            continue

        e3m = float((r_3m[t] - spy_3m) * 100.0)
        e6m = float((r_6m[t] - spy_6m) * 100.0) if pd.notna(r_6m.get(t)) else e3m
        e9m = float((r_9m[t] - spy_9m) * 100.0) if pd.notna(r_9m.get(t)) else e6m
        e12m = float((r_12m[t] - spy_12m) * 100.0) if pd.notna(r_12m.get(t)) else e9m

        weighted_excess = (
            (e3m * RS_WEIGHT_3M)
            + (e6m * RS_WEIGHT_6M)
            + (e9m * RS_WEIGHT_9M)
            + (e12m * RS_WEIGHT_12M)
        )
        score = weighted_excess / float(vol_val)
        if np.isfinite(score):
            raw_rs_map[t] = score

    rs_series = pd.Series(raw_rs_map, dtype=float).replace([np.inf, -np.inf], np.nan).dropna()
    if rs_series.empty:
        raise ValueError("❌ 錯誤：無法計算任何有效個股嘅 RS 分數，請檢查行情數據源。")

    n_valid = len(rs_series)
    asc_rank = rs_series.rank(method='average', ascending=True)
    rs_rating_map = (
        (1 + (asc_rank - 1) / max(n_valid - 1, 1) * 98)
        .round()
        .clip(1, 99)
        .astype(int)
        .to_dict()
    )

    # Step B：逐檔執行趨勢模板、併購橫盤過濾、全買區止跌＋近3日派發日濾網、真縮量 VCP、真龍頭與 RS 45–79 潛伏分流
    passed_candidates = []
    ma_filtered_cnt = 0

    for t, raw_rs in rs_series.items():
        rs_rating = rs_rating_map.get(t, 1)
        if rs_rating < EARLY_RS_MIN:
            continue

        c = close_df[t].dropna()
        if len(c) < 65:
            continue
        h = high_df[t].reindex(c.index).ffill()
        l = low_df[t].reindex(c.index).ffill()
        v = vol_df[t].reindex(c.index).fillna(0.0)

        price = float(c.iloc[-1])
        if not np.isfinite(price) or price < MIN_PRICE:
            continue

        avg_vol_20 = float(v.tail(20).mean())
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
        if pd.isna(ema21) or not np.isfinite(ema21) or pd.isna(ema21_prev) or not np.isfinite(ema21_prev):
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
        if pd.isna(high_52w) or pd.isna(low_52w) or high_52w <= 0 or low_52w <= 0:
            continue

        dist_high_pct = (high_52w - price) / high_52w * 100.0
        above_low_pct = (price - low_52w) / low_52w * 100.0

        # 14 日 Wilder ATR 與四檔大市係數聯動 1% 單筆風險倉位
        prev_c = c.shift(1)
        tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
        atr_val = tr.ewm(alpha=1 / ATR_PERIOD, min_periods=ATR_PERIOD, adjust=False).mean().iloc[-1]
        if pd.isna(atr_val) or not np.isfinite(atr_val):
            continue

        atr_14 = float(atr_val)
        atr_pct = (atr_14 / price * 100.0) if price > 0 else 0.0

        # 併購橫盤過濾（M&A Flatline Filter）：盤中自動用已完成日 K，避免半截 K 線誤殺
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

        stop_price = max(price - ATR_MULTIPLIER * atr_14, 0.0)
        stop_pct = ((price - stop_price) / price * 100.0) if price > 0 else 8.0

        base_pos = min((RISK_PER_TRADE_PCT / max(stop_pct, 1.5)) * 100.0, MAX_SINGLE_POS_PCT)
        pos_size = base_pos * macro_mult

        ext_ema21_pct = ((price - ema21) / ema21 * 100.0) if ema21 > 0 else 0.0
        rel_vol = float(v.iloc[-1] / avg_vol_20) if avg_vol_20 > 0 else 1.0

        # VCP 縮量比與波幅收斂比：盤中統一使用已完成日 K，避免未收市預估量／半截振幅造成失真
        completed_vol = v.iloc[:-1] if (is_intraday_bar and len(v) > 25) else v
        vcp_vol_5 = float(completed_vol.tail(5).mean())
        vcp_vol_20 = float(completed_vol.tail(20).mean())
        vol_dry_ratio = float(vcp_vol_5 / vcp_vol_20) if vcp_vol_20 > 0 else 1.0

        range_5d = completed_ranges.tail(5).mean()
        range_20d = completed_ranges.tail(20).mean()
        vcp_ratio = float(range_5d / range_20d) if pd.notna(range_5d) and pd.notna(range_20d) and range_20d > 0 else 1.0

        raw_chg = daily_ret[t].iloc[-1] if t in daily_ret.columns else np.nan
        chg_1d_pct = float(raw_chg * 100.0) if pd.notna(raw_chg) and np.isfinite(raw_chg) else 0.0

        # 當日收盤位置比率（衡量下影線支撐）、當日止跌濾網與近 3 日重度機構派發日偵測
        day_high = float(h.iloc[-1])
        day_low = float(l.iloc[-1])
        day_range = day_high - day_low
        close_pos = ((price - day_low) / day_range) if day_range > 0 else 0.5

        no_heavy_sell = (chg_1d_pct >= 0.0) or (rel_vol <= PULLBACK_MAX_DOWN_VOL)
        has_lower_wick_support = (day_range > 0) and (close_pos >= PULLBACK_MIN_CLOSE_POS)
        is_stabilized = no_heavy_sell or has_lower_wick_support

        ret_pct_series = c.pct_change(1, fill_method=None) * 100.0
        vol_20_series = v.rolling(20, min_periods=10).mean()
        dist_day_flags = (
            (ret_pct_series <= DIST_DAY_DROP_PCT)
            & (vol_20_series > 0)
            & ((v / vol_20_series) >= DIST_DAY_VOL_RATIO)
        )
        has_recent_dist_day = bool(dist_day_flags.tail(DIST_DAY_LOOKBACK).any())

        # 主題標籤與 Top-Down 板塊聯動加減分
        theme_tag = CUSTOM_THEMATIC_STOCKS[t][0] if t in CUSTOM_THEMATIC_STOCKS else ""
        sec_etf = ticker_sector_map.get(t)
        sec_info = sector_states.get(sec_etf) if sec_etf else None
        if sec_info:
            sector_name = sec_info['name']
            sector_label = f"{sec_info['name']}({sec_info['etf']} {sec_info['emoji']}{sec_info['quad_zh']})"
            sector_bonus = float(sec_info['bonus'])
        else:
            sector_name = "其他"
            sector_label = "其他行業"
            sector_bonus = 0.0

        # 真龍頭指標 1：RS Line 創 52 週新高偵測（個股收市價 ÷ SPY 收市價）
        rs_line_tag = ""
        rs_line_bonus = 0.0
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
                        rs_line_bonus = RS_BLUE_DOT_BONUS
                    else:
                        rs_line_tag = "⚡RS創年高"
                        rs_line_bonus = RS_NEW_HIGH_BONUS

        # 真龍頭指標 2：個股相對所屬板塊 ETF 領跑驗證（1M & 3M 雙週期）
        sector_alpha_tag = ""
        sector_alpha_bonus = 0.0
        if (
            sec_etf
            and sec_etf in r_1m.index
            and sec_etf in r_3m.index
            and pd.notna(r_1m.get(t))
            and pd.notna(r_3m.get(t))
            and pd.notna(r_1m.get(sec_etf))
            and pd.notna(r_3m.get(sec_etf))
        ):
            alpha_1m = float((r_1m[t] - r_1m[sec_etf]) * 100.0)
            alpha_3m = float((r_3m[t] - r_3m[sec_etf]) * 100.0)
            if np.isfinite(alpha_1m) and np.isfinite(alpha_3m):
                if alpha_1m > 0 and alpha_3m > 0:
                    sector_alpha_tag = f"👑跑贏板塊(3M {alpha_3m:+.0f}%)"
                    sector_alpha_bonus = SECTOR_LEADER_BONUS
                elif alpha_1m < 0 and alpha_3m < 0:
                    sector_alpha_tag = f"🐢落後板塊(3M {alpha_3m:+.0f}%)"
                    sector_alpha_bonus = SECTOR_LAGGARD_PENALTY

        is_vcp = (
            vcp_ratio <= VCP_RANGE_RATIO_MAX
            and vol_dry_ratio <= VCP_VOL_RATIO_MAX
            and dist_high_pct <= VCP_MAX_DIST_HIGH_PCT
        )
        in_ema21_band = (BUY_ZONE_MIN_EXT <= ext_ema21_pct <= EMA21_PULLBACK_MAX_EXT)
        is_ema21_pullback = in_ema21_band and is_stabilized and not has_recent_dist_day

        # 路徑 A：RS 80+ 強勢龍頭主榜（Embed 1/3 buy 與 Embed 2/3 watch，維持標準多頭排列）
        if rs_rating >= MIN_RS_RATING:
            if any(pd.isna(x) or not np.isfinite(x) for x in (sma50, sma150, sma200, sma200_prev20)):
                continue
            if not (price > sma50 > sma150 > sma200):
                continue
            if sma200 < sma200_prev20:
                continue
            if dist_high_pct > MAX_DIST_52W_HIGH_PCT or above_low_pct < MIN_ABOVE_52W_LOW_PCT:
                continue

            in_buy_zone = (BUY_ZONE_MIN_EXT <= ext_ema21_pct <= BUY_ZONE_MAX_EXT)
            is_breakout = (dist_high_pct <= 4.0 and rel_vol >= 1.25 and chg_1d_pct > 0)

            # 全買區（-1% ~ +8%）統一套用當日止跌濾網與近 3 日無重度機構派發日
            if in_buy_zone and is_stabilized and not has_recent_dist_day:
                bucket = 'buy'
                if is_vcp and is_ema21_pullback:
                    setup_tag = "💎VCP+EMA21共振"
                    setup_bonus = 10.0
                elif is_breakout:
                    setup_tag = "🚀放量突破"
                    setup_bonus = 8.0
                elif is_vcp:
                    setup_tag = "🎯VCP縮量緊湊"
                    setup_bonus = 7.0
                elif is_ema21_pullback:
                    if has_lower_wick_support and chg_1d_pct < 0:
                        setup_tag = "🛡️回踩EMA21(下影線)"
                    else:
                        setup_tag = "🛡️回踩EMA21"
                    setup_bonus = 6.0
                else:
                    setup_tag = "✅健康趨勢區"
                    setup_bonus = 3.0

                tightness_score = max(0.0, 10.0 - abs(ext_ema21_pct - 2.0) * 1.2)
                near_high_score = max(0.0, 10.0 - dist_high_pct * 0.5)
                composite_score = (
                    float(rs_rating)
                    + tightness_score
                    + near_high_score
                    + setup_bonus
                    + sector_bonus
                    + rs_line_bonus
                    + sector_alpha_bonus
                )
            else:
                bucket = 'watch'
                if in_buy_zone and has_recent_dist_day:
                    setup_tag = "⚠️近3日放量派發(勿接刀)"
                elif in_buy_zone and not is_stabilized:
                    setup_tag = "⚠️放量下跌(勿接刀)"
                elif ext_ema21_pct > BUY_ZONE_MAX_EXT:
                    setup_tag = "⚠️乖離偏高(等回踩)"
                else:
                    setup_tag = "⏳破EMA21觀察"
                capped_raw_rs = min(max(float(raw_rs), -10.0), 15.0)
                composite_score = (
                    float(rs_rating)
                    + (capped_raw_rs * 0.5)
                    + (sector_bonus * 0.5)
                    + rs_line_bonus
                    + (sector_alpha_bonus * 0.5)
                )

        # 路徑 B：RS 45–79 潛伏起漲／早期轉勢榜單（Embed 3/3 early：不限 50/200MA，企穩 EMA21 且轉平向上 + 1M 跑贏 SPY ≥ +3%）
        else:
            if dist_high_pct > EARLY_MAX_DIST_HIGH_PCT or above_low_pct < EARLY_MIN_ABOVE_LOW_PCT:
                continue
            if not ema21_rising_or_flat:
                continue

            excess_1m_pct = float((r_1m[t] - spy_1m) * 100.0) if pd.notna(r_1m.get(t)) else -99.0
            if not np.isfinite(excess_1m_pct) or excess_1m_pct < EARLY_MIN_EXCESS_1M_PCT:
                continue

            in_early_zone = (BUY_ZONE_MIN_EXT <= ext_ema21_pct <= EARLY_BUY_MAX_EXT)
            if not (in_early_zone and is_stabilized and not has_recent_dist_day):
                continue

            bucket = 'early'
            below_sma50 = pd.notna(sma50) and np.isfinite(sma50) and (price < sma50)
            low_prefix = "低50MA·" if below_sma50 else ""

            if is_vcp and is_ema21_pullback:
                setup_tag = f"🌱起漲共振({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_bonus = 9.0
            elif is_vcp:
                setup_tag = f"🌱縮量蓄勢({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_bonus = 7.5
            elif is_ema21_pullback:
                tag_name = "低位轉勢" if below_sma50 else "回踩轉強"
                setup_tag = f"🌱{tag_name}({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_bonus = 6.5
            else:
                tag_name = "低位轉勢" if below_sma50 else "動能抬頭"
                setup_tag = f"🌱{tag_name}({low_prefix}1M+{excess_1m_pct:.0f}%)"
                setup_bonus = 4.0

            momentum_lift = min(excess_1m_pct * 0.8, 12.0)
            composite_score = (
                (rs_rating * 0.55)
                + momentum_lift
                + setup_bonus
                + sector_bonus
                + rs_line_bonus
                + sector_alpha_bonus
            )

        passed_candidates.append({
            'ticker': t,
            'price': price,
            'chg_1d': chg_1d_pct,
            'rs_rating': rs_rating,
            'raw_rs': float(raw_rs),
            'ext_ema21': ext_ema21_pct,
            'dist_high': dist_high_pct,
            'rel_vol': rel_vol,
            'vol_dry_ratio': vol_dry_ratio,
            'vcp_ratio': vcp_ratio,
            'is_vcp_setup': bool(bucket in ('buy', 'early') and is_vcp),
            'stop_price': stop_price,
            'stop_pct': stop_pct,
            'pos_size': pos_size,
            'theme_tag': theme_tag,
            'sector_name': sector_name,
            'sector_label': sector_label,
            'sector_bonus': sector_bonus,
            'rs_line_tag': rs_line_tag,
            'sector_alpha_tag': sector_alpha_tag,
            'setup_tag': setup_tag,
            'bucket': bucket,
            'composite_score': composite_score
        })

    if ma_filtered_cnt > 0:
        print(f"🧹 併購橫盤過濾：已剔除 {ma_filtered_cnt} 檔極低波幅／橫盤死水標的")

    # Step C：檢查候選名單財報日期（≤ 5 天內自動降級移入 watch 並補位，6–7 天保留並亮紅燈）
    df_all = pd.DataFrame(passed_candidates)
    earnings_cache = {}
    buy_demoted_cnt = 0
    early_demoted_cnt = 0

    def _lookup_earnings(sym):
        if sym not in earnings_cache:
            earnings_cache[sym] = get_earnings_warning(sym)
            time.sleep(0.15)
        return earnings_cache[sym]

    if df_all.empty:
        buy_df = pd.DataFrame()
        watch_df = pd.DataFrame()
        early_df = pd.DataFrame()
    else:
        buy_pool = (
            df_all[df_all['bucket'] == 'buy']
            .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
            .head(TOP_BUY_COUNT + EARNINGS_CANDIDATE_BUFFER)
        )
        early_pool = (
            df_all[df_all['bucket'] == 'early']
            .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
            .head(TOP_EARLY_COUNT + EARNINGS_CANDIDATE_BUFFER)
        )
        watch_pool = (
            df_all[df_all['bucket'] == 'watch']
            .sort_values(by=['composite_score', 'rs_rating'], ascending=False)
            .head(TOP_WATCH_COUNT)
        )

        print("正在檢查候選榜單個股嘅近期財報避雷日期（紐約時區，≤5日自動轉觀察）...")
        demoted_watch_rows = []

        final_buy_rows = []
        for _, r in buy_pool.iterrows():
            if len(final_buy_rows) >= TOP_BUY_COUNT:
                break
            row_dict = r.to_dict()
            note, is_warn, days_left = _lookup_earnings(row_dict['ticker'])
            row_dict['earnings_note'] = note
            row_dict['earnings_warn'] = is_warn
            if days_left is not None and days_left <= EARNINGS_DEMOTE_DAYS:
                row_dict['bucket'] = 'watch'
                row_dict['is_vcp_setup'] = False
                row_dict['setup_tag'] = f"🚨財報避雷(剩{days_left}日)"
                demoted_watch_rows.append(row_dict)
                buy_demoted_cnt += 1
            else:
                final_buy_rows.append(row_dict)

        final_early_rows = []
        for _, r in early_pool.iterrows():
            if len(final_early_rows) >= TOP_EARLY_COUNT:
                break
            row_dict = r.to_dict()
            note, is_warn, days_left = _lookup_earnings(row_dict['ticker'])
            row_dict['earnings_note'] = note
            row_dict['earnings_warn'] = is_warn
            if days_left is not None and days_left <= EARNINGS_DEMOTE_DAYS:
                row_dict['bucket'] = 'watch'
                row_dict['is_vcp_setup'] = False
                row_dict['setup_tag'] = f"🚨財報避雷(剩{days_left}日)"
                demoted_watch_rows.append(row_dict)
                early_demoted_cnt += 1
            else:
                final_early_rows.append(row_dict)

        watch_rows_combined = list(demoted_watch_rows)
        seen_watch = {row['ticker'] for row in watch_rows_combined}
        for _, r in watch_pool.iterrows():
            row_dict = r.to_dict()
            if row_dict['ticker'] in seen_watch:
                continue
            note, is_warn, _ = _lookup_earnings(row_dict['ticker'])
            row_dict['earnings_note'] = note
            row_dict['earnings_warn'] = is_warn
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
            print(f"🚨 財報避雷降級：已將 {earnings_demoted_cnt} 檔 ≤{EARNINGS_DEMOTE_DAYS} 日財報股移入觀察榜並自動補位")

    earnings_demoted_cnt = buy_demoted_cnt + early_demoted_cnt
    funnel_stats = {
        'universe_cnt': n_valid,
        'trend_cnt': len(df_all),
        'buy_cnt': max(0, int((df_all['bucket'] == 'buy').sum()) - buy_demoted_cnt) if not df_all.empty else 0,
        'watch_cnt': (int((df_all['bucket'] == 'watch').sum()) + earnings_demoted_cnt) if not df_all.empty else 0,
        'early_cnt': max(0, int((df_all['bucket'] == 'early').sum()) - early_demoted_cnt) if not df_all.empty else 0,
        'ma_filtered_cnt': ma_filtered_cnt,
        'earnings_demoted_cnt': earnings_demoted_cnt,
    }
    return (
        buy_df, watch_df, early_df, macro_header, macro_risk, trade_date,
        funnel_stats, intraday_meta, perf_summary, retention_cutoff_date
    )


# ==========================================
# 7. 手機精簡卡片排版、板塊分佈摘要、自動拆分防爆字與 Discord 推送
# ==========================================
def format_futu_link(ticker):
    """將美股代號轉成富途牛牛直開行情超連結（自動修正 BRK-B 類符號）"""
    futu_symbol = ticker.replace('-', '.')
    return f"[**{ticker}**](https://www.futunn.com/hk/stock/{futu_symbol}-US)"


def format_sector_distribution(df):
    """統計榜單內嘅板塊佔比，讓集中度一目了然（唔強制限制名額）"""
    if df.empty or 'sector_name' not in df.columns:
        return ""
    counts = df['sector_name'].fillna('其他').value_counts()
    parts = [f"{sec} {int(cnt)}" for sec, cnt in counts.items()]
    return f"-# 📊 板塊分佈：{'｜'.join(parts)}"


def resolve_history_badge(past_recs, current_bucket, current_rank):
    """精準區分同榜排名升降與跨榜晉級／轉移，避免潛伏升主買卻顯示 ▼ 誤導"""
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

        bonus_val = float(row.get('sector_bonus', 0.0))
        bonus_txt = f" {bonus_val:+.0f}分" if bonus_val != 0 else ""
        sec_str = f"{row.get('sector_label', '其他行業')}{bonus_txt}"
        theme_tag = row.get('theme_tag', '')
        tag_prefix = f"🏷️{theme_tag}｜" if theme_tag else "板塊："

        line_1 = (
            f"{lead_emoji} **#{rank:02d}** {format_futu_link(t)} "
            f"`${row['price']:.2f}` ({row['chg_1d']:+.1f}%) `RS {int(row['rs_rating']):02d}` {badge_hist}"
        )
        line_2 = f"-#  {tag_prefix}{sec_str}"

        leader_parts = [
            tag for tag in (row.get('rs_line_tag', ''), row.get('sector_alpha_tag', ''))
            if tag
        ]
        line_leader = f"-#  {' · '.join(leader_parts)}" if leader_parts else ""

        if row.get('is_vcp_setup'):
            line_3 = (
                f"-#  {row['setup_tag']} · EMA21 {row['ext_ema21']:+.1f}% · "
                f"年高 -{row['dist_high']:.0f}% · 5D量 {row['vol_dry_ratio']:.2f}x"
            )
        else:
            line_3 = (
                f"-#  {row['setup_tag']} · EMA21 {row['ext_ema21']:+.1f}% · "
                f"年高 -{row['dist_high']:.1f}% · {vol_label} {row['rel_vol']:.1f}x"
            )

        line_4 = (
            f"-#  止損 ${row['stop_price']:.2f} (-{row['stop_pct']:.1f}%) · "
            f"1%風險倉 {row['pos_size']:.1f}%{earn_str}"
        )

        card_lines = [line_1, line_2]
        if line_leader:
            card_lines.append(line_leader)
        card_lines.extend([line_3, line_4])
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


def get_discord_webhook_urls():
    """讀取所有已設定的 Discord Webhook URL（支援 DISCORD_WEBHOOK_URL / _2 / _URLS 及逗號或換行分隔）。"""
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


def send_to_discord(
    buy_df, watch_df, early_df, macro_header, macro_risk, trade_date,
    funnel_stats, prev_history, intraday_meta, perf_summary
):
    webhook_urls = get_discord_webhook_urls()
    if not webhook_urls:
        raise RuntimeError("❌ 錯誤：未設定 DISCORD_WEBHOOK_URL 環境變數。")

    is_intraday = bool(intraday_meta.get('is_intraday_bar'))
    macro_mult = float(macro_risk['mult'])

    funnel_block = (
        f"### 🔍 強勢個股漏斗統計（S&P500+400+NDX+15主題）\n"
        f"掃描 `{funnel_stats['universe_cnt']}` 檔 ➔ 入選 `{funnel_stats['trend_cnt']}` 檔 ➔ "
        f"🎯主買 `{funnel_stats['buy_cnt']}`｜⚠️觀察 `{funnel_stats['watch_cnt']}`｜🌱潛伏 `{funnel_stats['early_cnt']}`"
    )
    if funnel_stats.get('earnings_demoted_cnt', 0) > 0:
        funnel_block += (
            f"\n-# 🚨 已將 {funnel_stats['earnings_demoted_cnt']} 檔 ≤{EARNINGS_DEMOTE_DAYS} 日財報股移至觀察榜避雷"
        )
    if macro_mult < 1.0:
        funnel_block += (
            f"\n-# {macro_risk['emoji']} {macro_risk['label']}（{macro_risk['reason']}）："
            f"下方單股建議倉位已自動乘以 `{macro_mult:g}x`"
        )

    buy_cards = build_stock_card_list(buy_df, prev_history, trade_date, list_style='buy', is_intraday=is_intraday)
    watch_cards = build_stock_card_list(watch_df, prev_history, trade_date, list_style='watch', is_intraday=is_intraday)
    early_cards = build_stock_card_list(early_df, prev_history, trade_date, list_style='early', is_intraday=is_intraday)

    buy_sec_line = format_sector_distribution(buy_df)
    watch_sec_line = format_sector_distribution(watch_df)
    early_sec_line = format_sector_distribution(early_df)

    now_iso = datetime.now(timezone.utc).isoformat()

    if is_intraday:
        title_1 = f"⚡ [盤中 1/3] 美股強勢個股買入推薦 Top {len(buy_df)}（RS 80+）"
        title_2 = f"⚡ [盤中 2/3] 強勢龍頭觀察名單 Top {len(watch_df)}（乖離偏高 / 派發 / 財報避雷）"
        title_3 = f"⚡ [盤中 3/3] 早期轉勢／潛伏起漲 Top {len(early_df)}（RS {EARLY_RS_MIN}–{EARLY_RS_MAX} · 含低於 50MA）"
        color_1 = 1752220   # 青藍色：盤中即時
        footer_text = (
            f"⚡盤中即時({intraday_meta['ny_time']}) • 經典3M-12M RS(63日下行波幅) • "
            f"倉位{macro_mult:g}x • 已按{intraday_meta['vol_progress_pct']}%進度換算預估量"
        )
    else:
        title_1 = f"🎯 [1/3] 美股強勢個股買入推薦 Top {len(buy_df)}（RS 80+）"
        title_2 = f"⚠️ [2/3] 強勢龍頭觀察名單 Top {len(watch_df)}（乖離偏高 / 派發 / 財報避雷）"
        title_3 = f"🌱 [3/3] 早期轉勢／潛伏起漲 Top {len(early_df)}（RS {EARLY_RS_MIN}–{EARLY_RS_MAX} · 含低於 50MA）"
        color_1 = 3066993   # 綠色：正式收市定稿
        footer_text = (
            f"美股數據日：{trade_date} • 經典3M-12M RS(63日下行波幅≥{RS_VOL_FLOOR_PCT:g}%) • "
            f"倉位{macro_mult:g}x • 1%風險定倉({ATR_MULTIPLIER:g}xATR)"
        )

    prefix_1 = (
        f"{macro_header}\n\n"
        f"{funnel_block}\n\n"
        f"### 🟢 優先買點排名（RS創高 / 板塊龍頭 / VCP共振）"
        + (f"\n{buy_sec_line}" if buy_sec_line else "")
    )
    prefix_2 = (
        f"-# 以下個股屬 RS 80+ 乖離偏高、近 3 日放量派發／下跌或 ≤{EARNINGS_DEMOTE_DAYS} 日財報避雷，建議等企穩先買"
        + (f"\n{watch_sec_line}" if watch_sec_line else "")
        + "\n"
    )
    prefix_3 = (
        f"-# 不限 50/200MA：企穩 EMA21（-{abs(BUY_ZONE_MIN_EXT):g}% 至 +{EARLY_BUY_MAX_EXT:g}% 且 EMA21 轉平向上）、"
        f"近 1M 跑贏 SPY ≥+{EARLY_MIN_EXCESS_1M_PCT:g}% 且止跌無派發嘅早期轉勢股"
        + (f"\n{early_sec_line}" if early_sec_line else "")
        + "\n"
    )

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
            suffix_text=perf_summary,
            footer={"text": footer_text},
            timestamp=now_iso,
        )
    )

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


# ==========================================
# 8. 主程式入口
# ==========================================
if __name__ == "__main__":
    prev_history = load_previous_history()
    (
        buy_df, watch_df, early_df, macro_header, macro_risk, trade_date,
        funnel_stats, intraday_meta, perf_summary, retention_cutoff_date
    ) = run_stock_screener(prev_history=prev_history)
    send_to_discord(
        buy_df, watch_df, early_df, macro_header, macro_risk, trade_date,
        funnel_stats, prev_history, intraday_meta, perf_summary
    )

    is_intraday_env = os.environ.get('IS_INTRADAY_RUN', 'false').lower() == 'true'
    if not is_intraday_env and not intraday_meta.get('is_intraday_bar'):
        save_current_history(
            buy_df, watch_df, early_df, trade_date, retention_cutoff_date=retention_cutoff_date
        )
    else:
        print("⚡ 盤中模式：已略過寫入 stock_history.json，保留正式收市排名紀錄。")
