# Cloudflare Worker 準時排程設定指南

此 Worker 用於取代不穩定的 GitHub Actions 原生 `schedule`，透過準時運作的 Cloudflare Cron Triggers 呼叫 GitHub `workflow_dispatch` API，讓報表即時啟動並推送到 Discord。

## 設計亮點
- **僅用 1 個 Cron Trigger**（配合 `Sector-RS_Bot` 的 2 個，帳號合計 3 個，低於 Cloudflare 免費版上限 5 個）：
  - `40,50 9,13-16,20-21 * * mon-fri`：
    - `09:50 UTC`：固定港澳時間星期一至五 **17:50** 盤前覆盤。
    - `13:40 / 14:40 UTC`：由 Worker 檢查紐約當地時間，於 **09:40（美股開市）** 觸發（冬令 `22:40`／夏令 `21:40` 港澳時間）。
    - `15:40 / 16:40 UTC`：由 Worker 檢查紐約當地時間，於 **11:40（美股午盤）** 觸發（冬令翌日 `00:40`／夏令 `23:40` 港澳時間）。
    - `20:40 / 21:40 UTC`：由 Worker 檢查紐約當地時間，於 **16:40（收市定稿）** 觸發（冬令翌日 `05:40`／夏令 `04:40` 港澳時間）。
    - 其餘非目標時段會於 1ms 內自動略過，全年自動切換冬／夏令。
- **失敗告警**：若呼叫 GitHub API 失敗（例如 Token 過期），會立即透過 `DISCORD_WEBHOOK_URL` 發送告警。

---

## 第一步：設定 GitHub Fine-grained Token
1. 前往 GitHub：**Settings → Developer settings → Personal access tokens → Fine-grained tokens**。
2. 你可以選擇以下其中一種方式：
   - **共用現有 Token（最方便）**：編輯原本給 `Sector-RS_Bot` 用的 Token（例如 `sector-rs-cloudflare-scheduler`），在 **Repository access** 勾選加入 `JamesssssW/US-Stock-RS-Bot`（保留 **Actions: Read and write** 權限）。
   - **建立新 Token**：Generate new token → **Only select repositories** 選 `JamesssssW/US-Stock-RS-Bot` → **Repository permissions** 將 **Actions** 設為 **Read and write**。
3. 複製 Token（`github_pat_...`）。

---

## 第二步：部署 Cloudflare Worker

### 方法 A：Cloudflare 原生綁定 GitHub Repo（最推薦，之後改 code 自動部署）
1. 登入 [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages**。
   - 如尚未建立 Worker：按 **Create → Continue with GitHub**。
   - 如已有 `us-stock-rs-scheduler` Worker：點入該 Worker → **Settings → Build → Connect** → 選擇 **GitHub**（首次需授權 Cloudflare Workers and Pages App 存取此 repo）。
2. Repository 選擇 **`JamesssssW/US-Stock-RS-Bot`**，並按以下設定填寫：
   - **Production branch**：`main`
   - **Root directory**：`cloudflare-worker`
   - **Build command**：*(留空)*
   - **Deploy command**：`npx wrangler deploy`
   - **Build watch paths（Include paths）**：先刪走預設的 `*`，改填 `cloudflare-worker/**`（防止每日 `stock_history.json` 自動 commit 觸發多餘重建）
   - **Branch control → Preview builds**：建議關閉（排程 Worker 不需要 PR Preview）
3. 按 **Save and Deploy**（或 **Connect**）。之後只要 `cloudflare-worker/` 內有更新並合併至 `main`，Cloudflare 就會自動部署。
4. 確認 **Settings → Variables and Secrets** 已設有：
   - Secret：`GITHUB_TOKEN` = 你的 GitHub Fine-grained PAT（需有 `Actions: Read and write`）
   - （選填）Secret：`DISCORD_WEBHOOK_URL`（及 `DISCORD_WEBHOOK_URL_2`）= 失敗告警用 Discord Webhook

### 方法 B：網頁介面手動貼上程式碼
1. 登入 [Cloudflare Dashboard](https://dash.cloudflare.com/) → 左側選 **Workers & Pages → Create → Start with Hello World!**。
2. 名稱輸入 `us-stock-rs-scheduler`，按 **Deploy**，然後按 **Edit code**。
3. 將 [src/index.js](./src/index.js) 的完整內容覆蓋貼上並按 **Deploy**。
4. 回到 Worker 頁面 → **Settings → Variables and Secrets → Add**：
   - 新增 Secret：`GITHUB_TOKEN` = 剛才複製的 `github_pat_...`
   - （選填）新增 Secret：`DISCORD_WEBHOOK_URL` = 你的 Discord Webhook URL（用於失敗告警）
   - 若 repo 名稱或分支不同，亦可新增 Variables：`GITHUB_OWNER`、`GITHUB_REPO`、`GITHUB_WORKFLOW`、`GITHUB_REF`
5. 切換到 **Settings → Triggers → Cron Triggers → Add Cron Trigger**，加入以下 1 條（**注意：Cloudflare 必須用 `mon-fri`，不可用 `1-5`**）：
   - `40,50 9,13-16,20-21 * * mon-fri`

### 方法 C：使用 Wrangler CLI 部署
```bash
cd cloudflare-worker
npx wrangler login
npx wrangler deploy
npx wrangler secret put GITHUB_TOKEN
npx wrangler secret put DISCORD_WEBHOOK_URL
```

---

## 第三步：測試驗證
1. 先將此 PR 合併到 `main` 分支（確保 `.github/workflows/stock_rank.yml` 已更新）。
2. 可以先在 GitHub Actions 頁面手動按一次 **Run workflow** 確認正常執行。
3. 之後可於 Cloudflare Worker 的 **Logs / Cron Events** 查看每次準時觸發記錄。
   - 若於非目標時間在 Cloudflare 手動點 **Trigger Cron**，日誌會安全顯示 `Skipped ... (outside target slots)`，屬正常現象。
