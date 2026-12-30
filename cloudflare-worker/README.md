# `us-market-scheduler` — 美股統一排程 Cloudflare Worker

此 Worker 統一負責所有美股 GitHub Actions Bot 的準時排程（`vixscan-v2` 維持由 `cron-job.org` 觸發），僅使用 **1 個 Cron Trigger**（與港股 `hk-market-scheduler` 合計僅 **2 / 5**，遠低於 Cloudflare 免費版上限）。

## 統管 Repo 與排程時間表（自動處理美東冬／夏令）

單一 Cron：`0,7,15,30,35,37,40,45,50 2,9,12-22 * * *`

| 時段 | 星期 | 目標 Repo | Workflow | 傳入參數 |
|---|---|---|---|---|
| **HKT 17:30** (`09:30Z`) | 每日（含六、日） | `US-Event-Radar` | `event_radar.yml` | `dry_run="false"` |
| **HKT 17:50** (`09:50Z`) | 週一至五 | `US-Stock-RS-Bot`<br>`Sector-RS_Bot` | `stock_rank.yml`<br>`sector_rs.yml` | `session_label="17:50 覆盤"` |
| **NY 08:15 / 08:45 / 09:15** | 週一至五 | `US-Volume-Anomaly-Bot` | `volume_scan.yml` | `mode="premarket"`, `force_send="false"`, `dry_run="false"` |
| **NY 09:00** (`13/14:00Z`) | 週一至五 | `us-market-brief-bot` | `premarket.yml` | `dry_run=false`, `force=false`, `include_sources=true` |
| **NY 10:30–15:30** 每小時 | 週一至五 | `EMA-Cross-Scan` | `ema_alert_1h.yml` | `force_send="false"` |
| **NY 09:40 / 11:40 / 16:40** | 週一至五 | `US-Stock-RS-Bot`<br>`Sector-RS_Bot` | `stock_rank.yml`<br>`sector_rs.yml` | `session_label="美股開市" / "美股午盤" / "收市定稿"` |
| **NY 09:45 / 10:00 及 10:15–15:45** 每 30 分 | 週一至五 | `US-Volume-Anomaly-Bot` | `volume_scan.yml` | `mode="intraday"`, `force_send="false"`, `dry_run="false"` |
| **NY 16:15** (`20/21:15Z`) | 週一至五 | `US-Volume-Anomaly-Bot` | `volume_scan.yml` | `mode="close"`, `force_send="false"`, `dry_run="false"` |
| **NY 16:35** (`20/21:35Z`) | 週一至五 | `EMA-Cross-Scan` | `ema_alert_1d.yml` | `force_send="false"` |
| **UTC 22:07** (HKT 次日 06:07) | 週一至五 | `us-market-brief-bot` | `aftermarket.yml` | `dry_run=false`, `force=false`, `index_mode="daily"` |
| **UTC 22:37** (HKT 次日 06:37) | 週一至五 | `us-market-brief-bot` | `watchlist-stock.yml` | `dry_run=false`, `force=false` |
| **UTC 02:00** (HKT 10:00) | 週六 | `EMA-Cross-Scan` | `weekly_backtest.yml` | `lookback_days="90"` |

---

## 第一步：設定 GitHub Fine-grained Token (`GITHUB_TOKEN`)
1. 前往 GitHub：**Settings → Developer settings → Personal access tokens → Fine-grained tokens**。
2. 編輯或新建 Token，在 **Repository access → Only select repositories** 同時勾選以下 **6 個美股 Repo**：
   - `JamesssssW/US-Stock-RS-Bot`
   - `JamesssssW/Sector-RS_Bot`
   - `JamesssssW/EMA-Cross-Scan`
   - `JamesssssW/us-market-brief-bot`
   - `JamesssssW/US-Volume-Anomaly-Bot`
   - `JamesssssW/US-Event-Radar`
3. **Repository permissions**：將 **Actions** 設為 **Read and write**（其餘 No access）。

---

## 第二步：Cloudflare Dashboard 改名與清理（重要順序）
> ⚠️ **防止 Workers Builds 名稱衝突**：
> 1. 先在 Cloudflare Dashboard 將現有 **`us-stock-rs-scheduler`** 改名為 **`us-market-scheduler`**（Settings → Worker name → Rename），並更新 `GITHUB_TOKEN`（如改了新 Token），再合併此 PR 自動部署。
> 2. 確認 `us-market-scheduler` 部署成功後，**刪除舊的 `sector-rs-scheduler` 與 `ema-cross-scheduler`**，避免重複觸發並釋放 Cron 配額（全帳號總計只留 2 個 Worker / 2 個 Cron）。
