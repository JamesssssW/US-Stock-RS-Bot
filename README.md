# US-Stock-RS-Bot

自動化機構級美股強勢股選股與相對強弱（Relative Strength, RS）多因子系統。採用 **方案 C（70% Minervini SEPA 動能 ＋ 30% 高 Sharpe 殘差品質 ＋ 大市 Regime 自適應）**，結合大市內部廣度與信用利差濾網、一／二級板塊 RRG、ATR 標準化買點、多因子基本面／PEAD 盈利驚喜、主題價值鏈二階受惠股掃描、相關性去重與止損／止盈持倉監控，將三段式策略報告推送至 Discord。

## 核心架構（方案 C · P0 + P1 + P2）

- **多維度掃描股池（含快取回退保護）**：自動抓取 S&P 500、S&P 400、Nasdaq 100 成分股，並整合 15 大主題價值鏈（標註上游／中游／下游與純度、對應 14 檔精準二級子行業 ETF）。
- **方案 C 機構級 RS 評分（[screener/factors.py](./screener/factors.py)）**：
  - 以 `3M / 6M / 9M / 12-1M` 對數相對超額回報進行橫截面去極值 Z-Score 標準化（真實 `40/20/20/20` 方差權重，徹底消除負值反轉與低波霸榜）。
  - 結合市場模型 **殘差動能（Residual Momentum）＋ FIP 趨勢連續性 ＋ Clenow $R^2$** 構成高品質趨勢支柱。
  - **大市自適應權重**：全多頭 `70% SEPA / 30% 高Sharpe` → 輕度警戒 `55/45` → 中度／空頭警戒自動轉向 `40/60` 防守品質趨勢，並在卡片標註 `🔥SEPA強攻`、`⚖️高Sharpe穩健` 或 `💎雙棲龍頭`。
- **Top-Down 多維大市與子行業聯動**：
  - 監測 `SPY`、`RSP`、`^VIX`、`^VIX3M`、**全市場內部廣度（>50MA / >200MA / 新高新低）**、**IBD 25 日派發日計數（SPY / QQQ）**與 **高收益債信用利差（`HYG/IEF`）**。
  - 同時計算 11 大一級板塊 ETF 與 14 大二級子行業 ETF（`SMH`、`IGV`、`CIBR`、`XBI`、`IHI`、`ITA`、`GDX`、`COPX`、`URA`、`IBIT` 等）RRG 與 RS Line 52 週新高。
- **ATR 標準化買點與微觀結構過濾**：
  - 買點區間改用 ATR 標準化（`-0.5` 至 `+2.5 ATR` 距 EMA21），公平對待高彈性成長股與穩健股。
  - 攔截放量衝高回落墓碑線（Churning Reversal）、ATR 標準化機構派發日；加入**相對 SPY 縮量 VCP**（消除節假日誤判）、**口袋支點（Pocket Pivot）**、**20D 真箱體突破**與 **50 日量能吸籌比（Up/Down Volume）**。
- **多因子基本面、PEAD 與主題價值鏈（[screener/fundamentals.py](./screener/fundamentals.py)、[screener/thematic.py](./screener/thematic.py)）**：
  - 對入圍候選併發抓取營收／EPS 增速、ROE、FCF Margin、Forward P/E、最新季報 **PEAD Surprise（Beat / Miss）**、空單比例與近 90 日內部人增減持紅旗。
  - 自動偵測主線已確認（龍頭進入觀察榜）的熱門主題，並在主買／潛伏榜高亮同價值鏈的 **二階受惠股（`🔗二階受惠`）**。
- **組合級風控與交易閉環（[screener/risk.py](./screener/risk.py)、[screener/performance.py](./screener/performance.py)）**：
  - **結構＋ATR 混合止損** 與 `1%` 風險定倉；Top 10 主買實施 **60 日相關性上限（≤ 0.75）** 與單一板塊集中度上限（≤ 4 檔），並加入昨日留存換手緩衝。
  - 財報倒數改按**交易日**計算（`≤ 5` 交易日自動避雷，`early` 財報股不再污染 RS 80+ 觀察榜）。
  - 內建 **近 15 日主買持倉止損／破 EMA21／+2R 止盈警示**，以及 **次日開盤＋10bps 滑點＋跳空穿損＋超額 Alpha vs SPY＋Expectancy (R)＋MFE/MAE** 實盤績效歸因。
  - 僅正式 `收市定稿` 寫入 [`stock_history.json`](./stock_history.json) 並於同日覆寫前完整清理舊紀錄，杜絕重跑污染。

## 排程架構（Cloudflare Worker + GitHub Actions）

本專案透過 Cloudflare Worker 單一 Cron Trigger 準時以 `workflow_dispatch` 觸發 [`.github/workflows/stock_rank.yml`](./.github/workflows/stock_rank.yml)，並自動切換美國冬／夏令時間：

| 時段 | 紐約時間 | 澳門／香港時間（冬令） | 澳門／香港時間（夏令） | 模式說明 |
| :--- | :--- | :--- | :--- | :--- |
| **17:50 覆盤** | — | `17:50`（週一至五固定） | `17:50`（週一至五固定） | 盤前覆盤（唯讀，不寫入歷史檔） |
| **美股開市** | `09:40` | `22:40` | `21:40` | 盤中即時（U 型曲線預估量，不寫入歷史檔） |
| **美股午盤** | `11:40` | 翌日 `00:40` | `23:40` | 盤中即時（U 型曲線預估量，不寫入歷史檔） |
| **收市定稿** | `16:40` | 翌日 `05:40` | 翌日 `04:40` | 正式收市排名並更新 `stock_history.json` |

## 本地執行與測試

```bash
pip install -r requirements.txt

# 乾跑測試（完整選股＋列印 Discord 預覽，不推 Webhook、不改寫歷史檔）
python main.py --dry-run

# 正式推送
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."
python main.py

# 執行單元測試
pytest -v
```

## 專案結構

- [`main.py`](./main.py)：主流程編排、OHLCV 抓取、大市與板塊濾網、Discord 報表生成與推送。
- [`screener/config.py`](./screener/config.py)：方案 C 策略參數、ATR 標準化門檻、板塊與二級子行業 ETF 配置。
- [`screener/factors.py`](./screener/factors.py)：橫截面 Z-Score RS、殘差動能、FIP、Clenow $R^2$、內部廣度與 IBD 派發日。
- [`screener/fundamentals.py`](./screener/fundamentals.py)：交易日財報倒數、成長／品質／估值／PEAD／內部人與紅旗評分。
- [`screener/thematic.py`](./screener/thematic.py)：15 大主題價值鏈映射與二階受惠股自動識別。
- [`screener/risk.py`](./screener/risk.py)：結構＋ATR 混合止損、相關性／板塊去重、組合風控摘要與持倉離場警示。
- [`screener/performance.py`](./screener/performance.py)：無污染歷史讀寫與次日開盤＋滑點＋Alpha 實盤績效歸因。
- [`tests/`](./tests/)：核心量化因子、風控與 P0 Bug 單元測試。
- [`stock_history.json`](./stock_history.json)：近 90 個交易日上榜與實盤歸因紀錄。
- [`.github/workflows/stock_rank.yml`](./.github/workflows/stock_rank.yml)：GitHub Actions 自動化工作流程。
- [`cloudflare-worker/`](./cloudflare-worker/)：Cloudflare Worker 排程器。
