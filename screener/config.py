"""Central configuration for US-Stock-RS-Bot (Scheme C: Minervini SEPA 70% + High-Sharpe Quality 30% + Regime-Adaptive)."""

# ==========================================
# Benchmarks & Macro / Sub-Industry ETFs
# ==========================================
BENCHMARK = 'SPY'
EQUAL_WEIGHT_BENCHMARK = 'RSP'
QQQ_BENCHMARK = 'QQQ'
SMALLCAP_BENCHMARK = 'IWM'
CREDIT_HY_ETF = 'HYG'
CREDIT_TREASURY_ETF = 'IEF'
VIX_TICKER = '^VIX'
VIX3M_TICKER = '^VIX3M'

HISTORY_FILE = 'stock_history.json'
UNIVERSE_CACHE_FILE = 'universe_cache.json'
MIN_UNIVERSE_SIZE = 700  # Wikipedia 抓取異常時的最低安全門檻

# 下載與補抓參數（465 日曆日 ≈ 15 個月，確保足 252+ 交易日）
DOWNLOAD_LOOKBACK_DAYS = 465
DOWNLOAD_BATCH_SIZE = 50
DOWNLOAD_BATCH_SLEEP = 1.0
MAX_RETRY_MISSING = 60

# ==========================================
# P1: 橫截面 Z-Score RS + 殘差動能 + 方案 C 大市自適應權重
# ==========================================
RS_WEIGHT_3M = 0.40               # 近 3 個月（63 日）對數超額回報 Z-Score 權重
RS_WEIGHT_6M = 0.20               # 近 6 個月（126 日）
RS_WEIGHT_9M = 0.20               # 近 9 個月（189 日）
RS_WEIGHT_12M = 0.20              # 12-1M 經典動能（扣除近 21 日反轉雜訊，避免過度追高）

RESIDUAL_OLS_WINDOW = 252         # 特質殘差回歸視窗（1 年）
RESIDUAL_MOM_WINDOW = 126         # 殘差動能累積視窗（6 個月，剔除近 5 日微觀雜訊）
RESIDUAL_SKIP_DAYS = 5            # 殘差動能跳過最近 5 日短期反轉
FIP_WINDOW = 126                  # Frog-in-the-Pan 趨勢連續性視窗
CLENOW_R2_WINDOW = 90             # Clenow 對數線性回歸平滑度視窗
ZSCORE_WINSOR_CLIP = 3.0          # 橫截面 Z-Score 去極值截斷 ±3σ

# 方案 C 大市 Regime 自適應權重：(Price Momentum Z 權重, Quality/Residual Trend Z 權重)
REGIME_RS_BLEND = {
    1.00: (0.70, 0.30),  # 🟢 全多頭：偏向 Minervini SEPA 主升爆發
    0.75: (0.55, 0.45),  # 🟡 輕度警戒：均衡過渡
    0.50: (0.40, 0.60),  # 🟠 中度警戒：偏向高 Sharpe 殘差動能與護城河品質
    0.25: (0.35, 0.65),  # 🔴 空頭警戒：高度重視抗跌平滑趨勢與基本面品質
}

# ==========================================
# 基礎流動性與併購橫盤濾網
# ==========================================
MIN_PRICE = 10.0
MIN_AVG_DOLLAR_VOL = 30_000_000   # 20 日均成交額至少 $3,000 萬美元
MIN_RS_RATING = 80
MAX_DIST_52W_HIGH_PCT = 20.0
MIN_ABOVE_52W_LOW_PCT = 25.0
MA_FILTER_MIN_RANGE_10D_PCT = 0.7
MA_FILTER_MIN_ATR_PCT = 0.8

# ==========================================
# 潛伏起漲／早期轉勢榜單（Embed 3/3）
# ==========================================
EARLY_RS_MIN = 45
EARLY_RS_MAX = 79
EARLY_BUY_MAX_EXT_ATR = 2.0       # ATR 標準化乖離上限（+2.0 ATR）
EARLY_BUY_MAX_EXT_PCT = 9.0       # 硬百分比上限
EARLY_MAX_DIST_HIGH_PCT = 45.0
EARLY_MIN_ABOVE_LOW_PCT = 10.0
EARLY_MIN_EXCESS_1M_PCT = 3.0
EARLY_EMA21_SLOPE_DAYS = 5
TOP_EARLY_COUNT = 10

# ==========================================
# P1: ATR 標準化買點、VCP 縮量、口袋支點與派發濾網
# ==========================================
BUY_ZONE_MIN_ATR = -0.50          # 距 EMA21 下限：-0.5 ATR
BUY_ZONE_MAX_ATR = 2.50           # 距 EMA21 上限：+2.5 ATR
BUY_ZONE_HARD_MAX_PCT = 12.0      # 防極端妖股的硬百分比上限
BUY_ZONE_HARD_MIN_PCT = -2.5      # 跌穿 EMA21 硬下限
EMA21_PULLBACK_MAX_ATR = 0.80     # 回踩 EMA21 上限：+0.8 ATR

PULLBACK_MAX_DOWN_VOL = 1.0       # 縮量回調量比上限
PULLBACK_MIN_CLOSE_POS = 0.55     # 下影線支撐門檻
BREAKOUT_MIN_CLOSE_POS = 0.60     # 真突破收盤位置門檻（過濾墓碑線）
CHURNING_MAX_CLOSE_POS = 0.30     # 放量出貨／墓碑線收盤位置上限
CHURNING_MIN_REL_VOL = 1.50       # 放量出貨量比門檻

DIST_DAY_LOOKBACK = 3             # 檢查近 3 個已完成交易日有無機構派發日
DIST_DAY_ATR_MULT = 1.50          # ATR 標準化跌幅門檻：單日跌幅 <= -1.5 * ATR%
DIST_DAY_VOL_RATIO = 1.50         # 派發日量比門檻（相對前 20 日均量）
DIST_DAY_MAX_CLOSE_POS = 0.40     # 派發日收盤位於全日波幅 40% 以下

VCP_RANGE_RATIO_MAX = 0.80        # 5D 振幅 ÷ 20D 振幅 上限
VCP_REL_VOL_DRY_MAX = 0.85        # 相對 SPY 5D/20D 縮量比上限（剔除節假日全市場縮量）
VCP_BBW_PCTILE_MAX = 0.35         # 20D 布林帶寬處於近 60 日最低 35% 分位
VCP_MAX_DIST_HIGH_PCT = 12.0      # 高位蓄勢：距 52 週高點 12% 以內
UD_VOL_RATIO_ACCUM = 1.25         # 50 日上漲/下跌量比 ≥ 1.25 視為機構吸籌

# ==========================================
# 真龍頭、換手緩衝與組合風控參數
# ==========================================
RS_LINE_HIGH_TOLERANCE = 0.995
RS_BLUE_DOT_MIN_DIST = 2.0
HYSTERESIS_CONTINUITY_BONUS = 2.5  # 昨日主買榜留存緩衝（降低 50% 日換手噪音）

RISK_PER_TRADE_PCT = 1.0          # 單筆最大總資金虧損 1.0% (1R)
MAX_SINGLE_POS_PCT = 15.0         # 單股最大倉位上限 15%
ATR_PERIOD = 14
ATR_MULTIPLIER = 2.0              # 預設 2x ATR 止損
STOP_MIN_ATR_MULT = 1.2           # 結構止損最小寬度（1.2x ATR 防雜訊洗出）
STOP_MAX_ATR_MULT = 2.5           # 止損最大寬度上限

# P2: 組合級去重與集中度保護
CORR_LOOKBACK_DAYS = 60
MAX_PAIRWISE_CORR = 0.75          # Top 10 主買榜任兩股 60 日相關性上限
MAX_SECTOR_IN_TOP_BUY = 4         # Top 10 主買榜單一一級板塊上限（允許強主線最多 4 檔）

# ==========================================
# 財報避雷、基本面抓數與歷史績效參數
# ==========================================
EARNINGS_DEMOTE_TRADING_DAYS = 5  # 財報倒數 ≤ 5 個「交易日」自動避雷
EARNINGS_WARN_TRADING_DAYS = 7    # 6–7 個交易日亮紅燈提醒
BUY_CANDIDATE_BUFFER = 22         # 預留足夠候選供基本面、財報降級、相關性與板塊去重補位
EARLY_CANDIDATE_BUFFER = 12
WATCH_CANDIDATE_BUFFER = 6
FUNDAMENTAL_WORKERS = 4           # 輕量併發抓取候選股基本面與財報

HISTORY_RETENTION_TRADING_DAYS = 90  # 擴大至 90 交易日以支援 20D/60D 績效追蹤
PERF_TRACK_LOOKBACK_DAYS = 60        # 追蹤近 60 個交易日主買表現
SLIPPAGE_BPS = 10.0                  # 實盤模擬單邊滑點 10 bps (0.10%)
EXIT_MONITOR_LOOKBACK_DAYS = 15      # 追蹤近 15 日上榜主買股的止損／止盈動態

DISCORD_EMBED_DESC_LIMIT = 3950
TOP_BUY_COUNT = 10
TOP_WATCH_COUNT = 10

# 美股盤中累積成交量經驗 U 型曲線（自 09:30 NY 起算分鐘數 -> 累計佔全日成交量比例）
US_INTRADAY_VOL_CURVE = [
    (0,   0.04),
    (10,  0.085),  # 09:40 NY
    (30,  0.175),  # 10:00 NY
    (60,  0.265),  # 10:30 NY
    (130, 0.435),  # 11:40 NY
    (210, 0.575),  # 13:00 NY
    (270, 0.685),  # 14:00 NY
    (330, 0.815),  # 15:00 NY
    (360, 0.895),  # 15:30 NY
    (390, 1.000),  # 16:00 NY
]

# 雙類別股去重清單
DUPLICATE_SHARE_CLASSES = ('GOOG', 'FOXA', 'NWS', 'BRK-A', 'BF-A', 'LEN-B', 'UHAL-B', 'CWEN-A')

# ==========================================
# 11 大一級板塊 ETF 與 14 大二級子行業 ETF
# ==========================================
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
    'XLC': '通訊服務',
}

SUB_INDUSTRY_ETFS = {
    'SMH':  '半導體',
    'IGV':  '軟件雲端',
    'CIBR': '網絡安全',
    'XBI':  '生技製藥',
    'IHI':  '醫療設備',
    'ITA':  '航天國防',
    'GDX':  '黃金礦業',
    'COPX': '銅礦資源',
    'URA':  '核電鈾礦',
    'XOP':  '油氣開採',
    'KRE':  '區域銀行',
    'XHB':  '房屋建築',
    'XRT':  '零售消費',
    'IBIT': '比特幣現貨',
}

SECTOR_QUAD_BONUS = {
    'Leading': 6.0,
    'Improving': 3.0,
    'Weakening': 0.0,
    'Lagging': -3.0,
}

QUADRANT_META = {
    'Leading': ('🟢', '領先'),
    'Improving': ('🔵', '改善'),
    'Weakening': ('🟡', '轉弱'),
    'Lagging': ('🔴', '落後'),
}

# 只有此類時段標籤才允許寫入正式收市歷史紀錄
OFFICIAL_HISTORY_SESSIONS = {'收市定稿'}
