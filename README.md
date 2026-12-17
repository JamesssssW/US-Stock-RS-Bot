# US-Stock-RS-Bot

自動化美股強勢股選股與相對強弱（Relative Strength, RS）排名機器人。每日於盤前、盤中與收市後自動掃描美股核心股池，結合大市風險濾網、板塊輪動（RRG）、買點型態與財報避雷，將三段式策略報告推送至 Discord。

## 核心功能

- **多維度掃描股池**：自動抓取 S&P 500、S&P 400、Nasdaq 100 成分股，並補充 15 大熱門主題股池（AI 算力、核電／電力基建、光通信、數據中心、軟件網安等）。
- **經典 3M–12M RS 評分**：以近 3/6/9/12 個月相對 SPY 超額回報（權重 `40% / 20% / 20% / 20%`）除以近 63 日下行波動率（下限 `1.2%`），並過濾低流動性與併購橫盤股。
- **Top-Down 大市與板塊聯動**：
  - 監測 `SPY`、`RSP`、`^VIX`、`^VIX3M` 大市環境，於高風險市況自動調低單股建議倉位倍數。
  - 計算 11 大一級板塊 ETF（`XLK`–`XLC`）RRG 象限與 RS Line 52 週新高（`🔵RS先行創高`、`⚡RS創年高`）。
- **三段式策略名單（Discord Embed）**：
  1. **🎯 優先買入推薦（Top 10）**：RS 80+、位於 EMA21 安全買點區（`-1%` 至 `+8%`）、VCP 縮量或縮量回踩企穩、近 3 日無重度機構派發。
  2. **⚠️ 強勢龍頭觀察名單（Top 10）**：RS 80+ 但乖離偏高、近期有派發放量或即將公佈財報。
  3. **🌱 早期轉勢／潛伏起漲（Top 10）**：RS 45–79、不限 50/200MA、企穩轉平向上 EMA21 且近 1 個月跑贏 SPY。
- **風控與歷史追蹤**：
  - 依 `1%` 單筆總資金風險及 `2x ATR` 止損計算建議倉位（單股上限 `15%`）。
  - 財報倒數 `≤ 5` 個交易日自動移入觀察榜避雷，`6–7` 日亮紅燈提醒。
  - 以 [`stock_history.json`](./stock_history.json) 追蹤近 30 個交易日上榜紀錄與近期主買股績效；盤中執行會自動保護，不覆寫正式收市紀錄。

## 排程架構（Cloudflare Worker + GitHub Actions）

為避免 GitHub Actions 原生 `schedule` 嚴重延遲，本專案改用 Cloudflare Worker 單一 Cron Trigger（`40,50 9,13-16,20-21 * * mon-fri`）準時透過 `workflow_dispatch` 觸發 [`.github/workflows/stock_rank.yml`](./.github/workflows/stock_rank.yml)，並自動切換美國冬／夏令時間：

| 時段 | 紐約時間 | 澳門／香港時間（冬令／目前） | 澳門／香港時間（夏令） | 模式說明 |
| :--- | :--- | :--- | :--- | :--- |
| **覆盤** | — | `17:50`（週一至五固定） | `17:50`（週一至五固定） | 盤前覆盤 |
| **美股開市** | `09:40` | `22:40` | `21:40` | 盤中即時（換算預估量，不寫入歷史檔） |
| **美股午盤** | `11:40` | 翌日 `00:40` | `23:40` | 盤中即時（換算預估量，不寫入歷史檔） |
| **收市定稿** | `16:40` | 翌日 `05:40` | 翌日 `04:40` | 正式收市排名並更新 `stock_history.json` |

詳細 Cloudflare Worker 部署步驟請見 [`cloudflare-worker/README.md`](./cloudflare-worker/README.md)。

## GitHub Secrets 設定

前往 GitHub Repo 的 **Settings → Secrets and variables → Actions** 設定：

- `DISCORD_WEBHOOK_URL`（必填）：主要 Discord 頻道 Webhook 網址。
- `DISCORD_WEBHOOK_URL_2`（選填）：第 2 個 Discord 頻道 Webhook 網址。
- `DISCORD_WEBHOOK_URLS`（選填）：亦可一次填入多條 Webhook 網址（以逗號、分號或換行分隔）。

> 系統會自動去重並依序推送至所有設定的 Webhook；單一 Webhook 異常不會影響其餘頻道接收。

## 本地執行

```bash
pip install -r requirements.txt
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."
# 選填：同時推送至第 2 個頻道
export DISCORD_WEBHOOK_URL_2="https://discord.com/api/webhooks/..."
python main.py
```

## 專案結構

- [`main.py`](./main.py)：選股模型、大市／板塊濾網、財報檢查、Discord 報表生成與推送主程式。
- [`stock_history.json`](./stock_history.json)：近 30 個交易日上榜與績效追蹤紀錄。
- [`requirements.txt`](./requirements.txt)：Python 依賴套件。
- [`.github/workflows/stock_rank.yml`](./.github/workflows/stock_rank.yml)：GitHub Actions 工作流程。
- [`cloudflare-worker/`](./cloudflare-worker/)：Cloudflare Worker 準時排程器與設定指南。
