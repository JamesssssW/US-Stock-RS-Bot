"""Thematic Value Chain registry (P2 /fin-idea-generation Step 3 upgrade).

Each entry maps ticker -> {
    'theme': str,           # 中文主題名稱
    'sector_etf': str,      # 一級 GICS 板塊 ETF
    'sub_etf': str | None,  # 精準二級子行業 ETF（解決鈾礦/加密/半導體/軟件錯配）
    'stage': str,           # 價值鏈位置：上游 / 中游 / 下游 / 核心
    'purity': str,          # 純度：Pure (高純度) / Div (綜合型)
}
"""

THEMATIC_VALUE_CHAIN = {
    # --- 1. 熱門 AI 算力與晶片 ---
    'NVDA': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '核心', 'purity': 'Pure'},
    'AVGO': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '核心', 'purity': 'Div'},
    'TSM':  {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '中游', 'purity': 'Pure'},
    'ASML': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'ARM':  {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'AMD':  {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '核心', 'purity': 'Pure'},
    'MU':   {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'MRVL': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '中游', 'purity': 'Pure'},
    'SMCI': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '中游', 'purity': 'Pure'},
    'PLTR': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'IGV', 'stage': '下游', 'purity': 'Pure'},
    'APP':  {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'IGV', 'stage': '下游', 'purity': 'Pure'},
    'ALAB': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'CRDO': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'NBIS': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'IGV', 'stage': '中游', 'purity': 'Pure'},
    'CRWV': {'theme': '熱門AI', 'sector_etf': 'XLK', 'sub_etf': 'IGV', 'stage': '中游', 'purity': 'Pure'},
    'IONQ': {'theme': '量子AI', 'sector_etf': 'XLK', 'sub_etf': None,  'stage': '上游', 'purity': 'Pure'},

    # --- 2. AI 電力與核電基建 ---
    'CEG':  {'theme': 'AI電力', 'sector_etf': 'XLU', 'sub_etf': 'URA', 'stage': '下游', 'purity': 'Pure'},
    'VST':  {'theme': 'AI電力', 'sector_etf': 'XLU', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'TLN':  {'theme': 'AI電力', 'sector_etf': 'XLU', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'OKLO': {'theme': 'AI電力', 'sector_etf': 'XLU', 'sub_etf': 'URA', 'stage': '上游', 'purity': 'Pure'},
    'SMR':  {'theme': 'AI電力', 'sector_etf': 'XLU', 'sub_etf': 'URA', 'stage': '上游', 'purity': 'Pure'},
    'GEV':  {'theme': 'AI電力', 'sector_etf': 'XLI', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},

    # --- 3. 光通信與高速互連 ---
    'COHR': {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'LITE': {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'AAOI': {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '中游', 'purity': 'Pure'},
    'FN':   {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '中游', 'purity': 'Pure'},
    'CIEN': {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'GLW':  {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': None,  'stage': '上游', 'purity': 'Div'},
    'ANET': {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'CLS':  {'theme': '光通信', 'sector_etf': 'XLK', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},

    # --- 4. 數據中心、液冷與電氣基建 ---
    'VRT':  {'theme': '數據中心', 'sector_etf': 'XLI',  'sub_etf': None, 'stage': '中游', 'purity': 'Pure'},
    'MOD':  {'theme': '數據中心', 'sector_etf': 'XLI',  'sub_etf': None, 'stage': '中游', 'purity': 'Div'},
    'EQIX': {'theme': '數據中心', 'sector_etf': 'XLRE', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'DLR':  {'theme': '數據中心', 'sector_etf': 'XLRE', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'IRM':  {'theme': '數據中心', 'sector_etf': 'XLRE', 'sub_etf': None, 'stage': '下游', 'purity': 'Div'},
    'APLD': {'theme': '數據中心', 'sector_etf': 'XLK',  'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'ETN':  {'theme': '數據中心', 'sector_etf': 'XLI',  'sub_etf': None, 'stage': '上游', 'purity': 'Div'},
    'PWR':  {'theme': '數據中心', 'sector_etf': 'XLI',  'sub_etf': None, 'stage': '中游', 'purity': 'Div'},
    'FIX':  {'theme': '數據中心', 'sector_etf': 'XLI',  'sub_etf': None, 'stage': '中游', 'purity': 'Pure'},

    # --- 5. 軟件、雲端與網絡安全 ---
    'SNOW': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '中游', 'purity': 'Pure'},
    'NET':  {'theme': '軟件網安', 'sector_etf': 'XLK', 'sub_etf': 'CIBR', 'stage': '中游', 'purity': 'Pure'},
    'DDOG': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '中游', 'purity': 'Pure'},
    'MDB':  {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '上游', 'purity': 'Pure'},
    'GTLB': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '中游', 'purity': 'Pure'},
    'IOT':  {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '下游', 'purity': 'Pure'},
    'MNDY': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '下游', 'purity': 'Pure'},
    'CFLT': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '上游', 'purity': 'Pure'},
    'CRWD': {'theme': '軟件網安', 'sector_etf': 'XLK', 'sub_etf': 'CIBR', 'stage': '核心', 'purity': 'Pure'},
    'ZS':   {'theme': '軟件網安', 'sector_etf': 'XLK', 'sub_etf': 'CIBR', 'stage': '核心', 'purity': 'Pure'},
    'PANW': {'theme': '軟件網安', 'sector_etf': 'XLK', 'sub_etf': 'CIBR', 'stage': '核心', 'purity': 'Pure'},
    'S':    {'theme': '軟件網安', 'sector_etf': 'XLK', 'sub_etf': 'CIBR', 'stage': '中游', 'purity': 'Pure'},
    'OKTA': {'theme': '軟件網安', 'sector_etf': 'XLK', 'sub_etf': 'CIBR', 'stage': '中游', 'purity': 'Pure'},
    'NOW':  {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '核心', 'purity': 'Pure'},
    'CRM':  {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '下游', 'purity': 'Div'},
    'ORCL': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '上游', 'purity': 'Div'},
    'MSFT': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '核心', 'purity': 'Div'},
    'SHOP': {'theme': '軟件雲端', 'sector_etf': 'XLK', 'sub_etf': 'IGV',  'stage': '下游', 'purity': 'Pure'},
    'RDDT': {'theme': '軟件社群', 'sector_etf': 'XLC', 'sub_etf': None,   'stage': '下游', 'purity': 'Pure'},
    'SPOT': {'theme': '軟件串流', 'sector_etf': 'XLC', 'sub_etf': None,   'stage': '下游', 'purity': 'Pure'},
    'DUOL': {'theme': '軟件AI',   'sector_etf': 'XLY', 'sub_etf': 'IGV',  'stage': '下游', 'purity': 'Pure'},

    # --- 6. 醫療設備、AI醫療與健康服務 ---
    'ISRG': {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '核心', 'purity': 'Pure'},
    'BSX':  {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '核心', 'purity': 'Pure'},
    'SYK':  {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '核心', 'purity': 'Pure'},
    'DXCM': {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '中游', 'purity': 'Pure'},
    'PODD': {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '中游', 'purity': 'Pure'},
    'TMDX': {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '中游', 'purity': 'Pure'},
    'HIMS': {'theme': '數碼醫療', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'TEM':  {'theme': 'AI醫療',   'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '上游', 'purity': 'Pure'},
    'UNH':  {'theme': '醫療保險', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'ELV':  {'theme': '醫療保險', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'MCK':  {'theme': '醫療分銷', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},
    'COR':  {'theme': '醫療分銷', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},
    'CAH':  {'theme': '醫療分銷', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},
    'IDXX': {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '中游', 'purity': 'Pure'},
    'EW':   {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '中游', 'purity': 'Pure'},
    'MDT':  {'theme': '醫療設備', 'sector_etf': 'XLV', 'sub_etf': 'IHI', 'stage': '中游', 'purity': 'Div'},

    # --- 7. 製藥與生技 ---
    'LLY':  {'theme': '製藥減肥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '核心', 'purity': 'Div'},
    'NVO':  {'theme': '製藥減肥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '核心', 'purity': 'Pure'},
    'VKTX': {'theme': '製藥減肥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '上游', 'purity': 'Pure'},
    'VRTX': {'theme': '生技製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '核心', 'purity': 'Pure'},
    'REGN': {'theme': '生技製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '核心', 'purity': 'Pure'},
    'ABBV': {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'AMGN': {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '下游', 'purity': 'Div'},
    'GILD': {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '下游', 'purity': 'Div'},
    'BMY':  {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'MRK':  {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'PFE':  {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'ARGX': {'theme': '生技製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '中游', 'purity': 'Pure'},
    'ALNY': {'theme': '生技製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '中游', 'purity': 'Pure'},
    'INSM': {'theme': '生技製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '中游', 'purity': 'Pure'},
    'PCVX': {'theme': '生技製藥', 'sector_etf': 'XLV', 'sub_etf': 'XBI', 'stage': '上游', 'purity': 'Pure'},
    'AZN':  {'theme': '大型製藥', 'sector_etf': 'XLV', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},

    # --- 8. 加密礦股與數位資產（修正對標 IBIT） ---
    'IREN': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'CLSK': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'MARA': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'RIOT': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'CORZ': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Div'},
    'HUT':  {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'WULF': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'CIFR': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'BTDR': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '上游', 'purity': 'Pure'},
    'MSTR': {'theme': '加密資產', 'sector_etf': 'XLK', 'sub_etf': 'IBIT', 'stage': '核心', 'purity': 'Pure'},
    'COIN': {'theme': '加密資產', 'sector_etf': 'XLF', 'sub_etf': 'IBIT', 'stage': '中游', 'purity': 'Pure'},
    'HOOD': {'theme': '加密資產', 'sector_etf': 'XLF', 'sub_etf': 'IBIT', 'stage': '下游', 'purity': 'Div'},

    # --- 9. 太空、衛星與無人機國防 ---
    'RKLB': {'theme': '太空國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '中游', 'purity': 'Pure'},
    'ASTS': {'theme': '太空國防', 'sector_etf': 'XLC', 'sub_etf': 'ITA', 'stage': '下游', 'purity': 'Pure'},
    'LUNR': {'theme': '太空國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '中游', 'purity': 'Pure'},
    'PL':   {'theme': '太空國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '下游', 'purity': 'Pure'},
    'RDW':  {'theme': '太空國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '上游', 'purity': 'Pure'},
    'KTOS': {'theme': '太空國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '中游', 'purity': 'Pure'},
    'AVAV': {'theme': '太空國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '中游', 'purity': 'Pure'},
    'LHX':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '中游', 'purity': 'Div'},
    'NOC':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '核心', 'purity': 'Div'},
    'LMT':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '核心', 'purity': 'Div'},
    'RTX':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '核心', 'purity': 'Div'},
    'HEI':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '上游', 'purity': 'Pure'},
    'TDG':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '上游', 'purity': 'Pure'},

    # --- 10. 防守必消、公用與穩健現金牛 ---
    'COST':  {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'WMT':   {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Div'},
    'PG':    {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'KO':    {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'PEP':   {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'PM':    {'theme': '防守高息',   'sector_etf': 'XLP', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'MO':    {'theme': '防守高息',   'sector_etf': 'XLP', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'CL':    {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'KR':    {'theme': '防守現金牛', 'sector_etf': 'XLP', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'NEE':   {'theme': '防守公用',   'sector_etf': 'XLU', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'SO':    {'theme': '防守公用',   'sector_etf': 'XLU', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'DUK':   {'theme': '防守公用',   'sector_etf': 'XLU', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'AEP':   {'theme': '防守公用',   'sector_etf': 'XLU', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'WM':    {'theme': '防守環保',   'sector_etf': 'XLI', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'RSG':   {'theme': '防守環保',   'sector_etf': 'XLI', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'BRK-B': {'theme': '防守金融',   'sector_etf': 'XLF', 'sub_etf': None,  'stage': '核心', 'purity': 'Div'},
    'PGR':   {'theme': '防守金融',   'sector_etf': 'XLF', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'CB':    {'theme': '防守金融',   'sector_etf': 'XLF', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},

    # --- 11. 貴金屬、銅與戰略資源（修正鈾礦對標 URA） ---
    'NEM':  {'theme': '黃金貴金屬', 'sector_etf': 'XLB', 'sub_etf': 'GDX',  'stage': '上游', 'purity': 'Pure'},
    'AEM':  {'theme': '黃金貴金屬', 'sector_etf': 'XLB', 'sub_etf': 'GDX',  'stage': '上游', 'purity': 'Pure'},
    'WPM':  {'theme': '黃金貴金屬', 'sector_etf': 'XLB', 'sub_etf': 'GDX',  'stage': '中游', 'purity': 'Pure'},
    'FNV':  {'theme': '黃金貴金屬', 'sector_etf': 'XLB', 'sub_etf': 'GDX',  'stage': '中游', 'purity': 'Pure'},
    'AU':   {'theme': '黃金貴金屬', 'sector_etf': 'XLB', 'sub_etf': 'GDX',  'stage': '上游', 'purity': 'Pure'},
    'PAAS': {'theme': '黃金貴金屬', 'sector_etf': 'XLB', 'sub_etf': 'GDX',  'stage': '上游', 'purity': 'Pure'},
    'FCX':  {'theme': '銅與資源',   'sector_etf': 'XLB', 'sub_etf': 'COPX', 'stage': '上游', 'purity': 'Pure'},
    'SCCO': {'theme': '銅與資源',   'sector_etf': 'XLB', 'sub_etf': 'COPX', 'stage': '上游', 'purity': 'Pure'},
    'CCJ':  {'theme': 'AI電力',     'sector_etf': 'XLE', 'sub_etf': 'URA',  'stage': '上游', 'purity': 'Pure'},
    'UEC':  {'theme': 'AI電力',     'sector_etf': 'XLE', 'sub_etf': 'URA',  'stage': '上游', 'purity': 'Pure'},
    'MP':   {'theme': '銅與資源',   'sector_etf': 'XLB', 'sub_etf': None,   'stage': '上游', 'purity': 'Pure'},

    # --- 12. 油氣基建與 LNG 能源 ---
    'LNG':  {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '中游', 'purity': 'Pure'},
    'TPL':  {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '上游', 'purity': 'Pure'},
    'EQT':  {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '上游', 'purity': 'Pure'},
    'TRGP': {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '中游', 'purity': 'Pure'},
    'AR':   {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '上游', 'purity': 'Pure'},
    'FANG': {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '上游', 'purity': 'Pure'},
    'SLB':  {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '中游', 'purity': 'Div'},
    'FTI':  {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '中游', 'purity': 'Pure'},
    'ET':   {'theme': '油氣LNG', 'sector_etf': 'XLE', 'sub_etf': 'XOP', 'stage': '中游', 'purity': 'Pure'},

    # --- 13. 金融科技與新世代高成長消費 ---
    'SOFI': {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': 'KRE', 'stage': '下游', 'purity': 'Pure'},
    'AFRM': {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'NU':   {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'TOST': {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': 'IGV', 'stage': '下游', 'purity': 'Pure'},
    'UPST': {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},
    'XYZ':  {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': None,  'stage': '下游', 'purity': 'Div'},
    'CAVA': {'theme': '新消費',   'sector_etf': 'XLY', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'ONON': {'theme': '新消費',   'sector_etf': 'XLY', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'BROS': {'theme': '新消費',   'sector_etf': 'XLY', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'WING': {'theme': '新消費',   'sector_etf': 'XLY', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'CVNA': {'theme': '新消費',   'sector_etf': 'XLY', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},
    'BIRK': {'theme': '新消費',   'sector_etf': 'XLY', 'sub_etf': 'XRT', 'stage': '下游', 'purity': 'Pure'},

    # --- 14. 實體 AI、工業機械人與低空飛行器 ---
    'SYM':  {'theme': '實體AI',   'sector_etf': 'XLI', 'sub_etf': None,  'stage': '中游', 'purity': 'Pure'},
    'TER':  {'theme': '實體AI',   'sector_etf': 'XLK', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Div'},
    'CGNX': {'theme': '實體AI',   'sector_etf': 'XLK', 'sub_etf': None,  'stage': '上游', 'purity': 'Pure'},
    'PATH': {'theme': '實體AI',   'sector_etf': 'XLK', 'sub_etf': 'IGV', 'stage': '下游', 'purity': 'Pure'},
    'AUR':  {'theme': '實體AI',   'sector_etf': 'XLK', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'MBLY': {'theme': '實體AI',   'sector_etf': 'XLY', 'sub_etf': 'SMH', 'stage': '上游', 'purity': 'Pure'},
    'SERV': {'theme': '實體AI',   'sector_etf': 'XLI', 'sub_etf': None,  'stage': '下游', 'purity': 'Pure'},
    'JOBY': {'theme': '低空eVTOL','sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '下游', 'purity': 'Pure'},
    'ACHR': {'theme': '低空eVTOL','sector_etf': 'XLI', 'sub_etf': 'ITA', 'stage': '下游', 'purity': 'Pure'},

    # --- 15. 跨國高流動性 ADR 龍頭 ---
    'MELI': {'theme': '跨國電商', 'sector_etf': 'XLY', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'SE':   {'theme': '跨國電商', 'sector_etf': 'XLC', 'sub_etf': None, 'stage': '下游', 'purity': 'Div'},
    'GRAB': {'theme': '跨國科技', 'sector_etf': 'XLI', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'ERJ':  {'theme': '航天國防', 'sector_etf': 'XLI', 'sub_etf': 'ITA','stage': '中游', 'purity': 'Pure'},
    'BABA': {'theme': '中概電商', 'sector_etf': 'XLY', 'sub_etf': None, 'stage': '下游', 'purity': 'Div'},
    'PDD':  {'theme': '中概電商', 'sector_etf': 'XLY', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'FUTU': {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'TCOM': {'theme': '跨國消費', 'sector_etf': 'XLY', 'sub_etf': None, 'stage': '下游', 'purity': 'Pure'},
    'STNE': {'theme': '金融科技', 'sector_etf': 'XLF', 'sub_etf': None, 'stage': '中游', 'purity': 'Pure'},
}


def get_thematic_meta(ticker):
    """Return thematic value-chain metadata dict or None."""
    return THEMATIC_VALUE_CHAIN.get(ticker)


def detect_hot_themes(watch_candidates):
    """Identify themes with >= 2 extended/strong leaders already in the watch list.

    Used to highlight Second-Order Beneficiaries (二階受惠股) still in buy/early zones.
    """
    counts = {}
    for row in watch_candidates:
        theme = row.get('theme_tag') or ''
        if theme:
            counts[theme] = counts.get(theme, 0) + 1
    return {theme for theme, cnt in counts.items() if cnt >= 2}


def annotate_second_order_beneficiaries(candidates, hot_themes):
    """Mark buy/early stocks belonging to hot themes whose leaders are already extended."""
    if not hot_themes:
        return
    for row in candidates:
        theme = row.get('theme_tag') or ''
        if row.get('bucket') in ('buy', 'early') and theme in hot_themes:
            stage = row.get('chain_stage') or ''
            stage_txt = f"·{stage}" if stage else ""
            row['second_order_tag'] = f"🔗二階受惠({theme}{stage_txt})"
        else:
            row.setdefault('second_order_tag', '')
