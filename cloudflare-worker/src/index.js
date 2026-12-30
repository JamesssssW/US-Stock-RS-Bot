const NY_RS_SLOTS = {
  9: "美股開市",
  11: "美股午盤",
  16: "收市定稿",
};

function getZonedParts(date, timeZone) {
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone,
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const parts = {};
  for (const part of formatter.formatToParts(date)) {
    if (part.type !== "literal") {
      parts[part.type] = part.value;
    }
  }
  return {
    weekday: parts.weekday,
    hour: Number(parts.hour),
    minute: Number(parts.minute),
  };
}

function isWeekday(weekday) {
  return weekday !== "Sat" && weekday !== "Sun";
}

function isTruthy(value, defaultValue = true) {
  if (value === undefined || value === null || String(value).trim() === "") {
    return defaultValue;
  }
  return String(value).trim().toLowerCase() === "true";
}

/**
 * 根據當前香港、紐約（自動冬／夏令）與 UTC 時間決定今輪 Cron 應觸發的美股 Workflow 清單。
 * 配合單一 Cron（0,7,15,30,35,37,40,45,50 2,9,12-22 * * *）運作，各時段分鐘窗口嚴格隔離無重疊。
 */
export function resolveScheduledTargets(env = {}, now = new Date()) {
  const owner = env.GITHUB_OWNER || "JamesssssW";
  const targets = [];

  const hkt = getZonedParts(now, "Asia/Hong_Kong");
  const ny = getZonedParts(now, "America/New_York");
  const utc = getZonedParts(now, "UTC");

  // 1a. 每日（含星期六、日）HKT/澳門 17:30 (09:30 UTC)：US-Event-Radar 美股事件雷達
  if (hkt.hour === 17 && hkt.minute >= 28 && hkt.minute <= 33) {
    targets.push({
      label: "US-Event-Radar (每日 17:30)",
      owner: env.US_EVENT_RADAR_OWNER || owner,
      repo: env.US_EVENT_RADAR_REPO || "US-Event-Radar",
      workflow: env.US_EVENT_RADAR_WORKFLOW || "event_radar.yml",
      ref: env.US_EVENT_RADAR_REF || "main",
      inputs: { dry_run: "false" },
    });
  }

  // 1b. 週一至五 HKT 17:50 (09:50 UTC)：US-Stock-RS-Bot + Sector-RS_Bot 傍晚覆盤
  if (isWeekday(hkt.weekday) && hkt.hour === 17 && hkt.minute >= 48 && hkt.minute <= 55) {
    targets.push(
      {
        label: "US-Stock-RS-Bot (17:50 覆盤)",
        owner: env.US_RS_OWNER || owner,
        repo: env.US_RS_REPO || env.GITHUB_REPO || "US-Stock-RS-Bot",
        workflow: env.US_RS_WORKFLOW || env.GITHUB_WORKFLOW || "stock_rank.yml",
        ref: env.US_RS_REF || env.GITHUB_REF || "main",
        inputs: { session_label: "17:50 覆盤" },
      },
      {
        label: "Sector-RS_Bot (17:50 覆盤)",
        owner: env.SECTOR_RS_OWNER || owner,
        repo: env.SECTOR_RS_REPO || "Sector-RS_Bot",
        workflow: env.SECTOR_RS_WORKFLOW || "sector_rs.yml",
        ref: env.SECTOR_RS_REF || "main",
        inputs: { session_label: "17:50 覆盤" },
      }
    );
  }

  // 2. 週一至五 美東盤前／盤中／收市時段（自動冬／夏令）
  if (isWeekday(ny.weekday)) {
    // NY 09:00：美股盤前速報
    if (ny.hour === 9 && ny.minute >= 0 && ny.minute <= 5) {
      const includeSources = isTruthy(env.US_BRIEF_INCLUDE_SOURCES, true);
      targets.push({
        label: "us-market-brief-bot 美股盤前 (NY 09:00)",
        owner: env.US_BRIEF_OWNER || owner,
        repo: env.US_BRIEF_REPO || "us-market-brief-bot",
        workflow: env.US_BRIEF_WORKFLOW_PREMARKET || "premarket.yml",
        ref: env.US_BRIEF_REF || "main",
        inputs: {
          dry_run: "false",
          force: "false",
          include_sources: includeSources ? "true" : "false",
        },
      });
    }

    // NY 10:30–15:30（每小時 :30，窗口 28..33）：EMA-Cross-Scan 1H 盤中狙擊掃描（移除開市 09:30 重複與 16:30 與 1D 重疊時段）
    if (ny.hour >= 10 && ny.hour <= 15 && ny.minute >= 28 && ny.minute <= 33) {
      targets.push({
        label: `EMA-Cross-Scan 1H (NY ${String(ny.hour).padStart(2, "0")}:30)`,
        owner: env.US_EMA_OWNER || owner,
        repo: env.US_EMA_REPO || "EMA-Cross-Scan",
        workflow: env.US_EMA_WORKFLOW_1H || "ema_alert_1h.yml",
        ref: env.US_EMA_REF || "main",
        inputs: { force_send: "false" },
      });
    }

    // NY 16:35（窗口 34..36，與 :30 及 :37 嚴格區隔）：EMA-Cross-Scan 1D
    if (ny.hour === 16 && ny.minute >= 34 && ny.minute <= 36) {
      targets.push({
        label: "EMA-Cross-Scan 1D 收市 (NY 16:35)",
        owner: env.US_EMA_OWNER || owner,
        repo: env.US_EMA_REPO || "EMA-Cross-Scan",
        workflow: env.US_EMA_WORKFLOW_1D || "ema_alert_1d.yml",
        ref: env.US_EMA_REF || "main",
        inputs: { force_send: "false" },
      });
    }

    // NY 09:40 / 11:40 / 16:40（窗口 39..44，避開 :37）：US-Stock-RS-Bot + Sector-RS_Bot
    if (ny.minute >= 39 && ny.minute <= 44 && NY_RS_SLOTS[ny.hour]) {
      const sessionLabel = NY_RS_SLOTS[ny.hour];
      targets.push(
        {
          label: `US-Stock-RS-Bot (${sessionLabel})`,
          owner: env.US_RS_OWNER || owner,
          repo: env.US_RS_REPO || env.GITHUB_REPO || "US-Stock-RS-Bot",
          workflow: env.US_RS_WORKFLOW || env.GITHUB_WORKFLOW || "stock_rank.yml",
          ref: env.US_RS_REF || env.GITHUB_REF || "main",
          inputs: { session_label: sessionLabel },
        },
        {
          label: `Sector-RS_Bot (${sessionLabel})`,
          owner: env.SECTOR_RS_OWNER || owner,
          repo: env.SECTOR_RS_REPO || "Sector-RS_Bot",
          workflow: env.SECTOR_RS_WORKFLOW || "sector_rs.yml",
          ref: env.SECTOR_RS_REF || "main",
          inputs: { session_label: sessionLabel },
        }
      );
    }

    // NY 08:15, 08:45, 09:15（窗口 14..17, 44..47）：US-Volume-Anomaly-Bot 盤前異動
    if (
      (ny.hour === 8 &&
        ((ny.minute >= 14 && ny.minute <= 17) || (ny.minute >= 44 && ny.minute <= 47))) ||
      (ny.hour === 9 && ny.minute >= 14 && ny.minute <= 17)
    ) {
      targets.push({
        label: `US-Volume-Anomaly-Bot 盤前 (NY ${String(ny.hour).padStart(2, "0")}:${String(ny.minute).padStart(2, "0")})`,
        owner: env.US_VOL_OWNER || owner,
        repo: env.US_VOL_REPO || "US-Volume-Anomaly-Bot",
        workflow: env.US_VOL_WORKFLOW || "volume_scan.yml",
        ref: env.US_VOL_REF || "main",
        inputs: { mode: "premarket", force_send: "false", dry_run: "false" },
      });
    }

    // NY 09:45 (頭15m)、10:00 (頭30m) 及 10:15–15:45 每 30 分鐘（:15/:45，避開 :40 RS-Bot）：盤中量能雷達
    const isVolIntradaySlot =
      (ny.hour === 9 && ny.minute >= 45 && ny.minute <= 48) ||
      (ny.hour === 10 && ny.minute >= 0 && ny.minute <= 5) ||
      (ny.hour >= 10 &&
        ny.hour <= 15 &&
        ((ny.minute >= 14 && ny.minute <= 17) || (ny.minute >= 45 && ny.minute <= 48)));
    if (isVolIntradaySlot) {
      targets.push({
        label: `US-Volume-Anomaly-Bot 盤中雷達 (NY ${String(ny.hour).padStart(2, "0")}:${String(ny.minute).padStart(2, "0")})`,
        owner: env.US_VOL_OWNER || owner,
        repo: env.US_VOL_REPO || "US-Volume-Anomaly-Bot",
        workflow: env.US_VOL_WORKFLOW || "volume_scan.yml",
        ref: env.US_VOL_REF || "main",
        inputs: { mode: "intraday", force_send: "false", dry_run: "false" },
      });
    }

    // NY 16:15（窗口 14..17，避開 16:30 EMA-1H / 16:35 EMA-1D / 16:40 RS-Bot）：收市量能定稿
    if (ny.hour === 16 && ny.minute >= 14 && ny.minute <= 17) {
      targets.push({
        label: "US-Volume-Anomaly-Bot 收市定稿 (NY 16:15)",
        owner: env.US_VOL_OWNER || owner,
        repo: env.US_VOL_REPO || "US-Volume-Anomaly-Bot",
        workflow: env.US_VOL_WORKFLOW || "volume_scan.yml",
        ref: env.US_VOL_REF || "main",
        inputs: { mode: "close", force_send: "false", dry_run: "false" },
      });
    }
  }

  // 3. 週一至五 UTC 22:07 / 22:37（HKT 次日 06:07 / 06:37）：美股盤後速報與 Watchlist
  if (isWeekday(utc.weekday) && utc.hour === 22) {
    if (utc.minute >= 5 && utc.minute <= 12) {
      targets.push({
        label: "us-market-brief-bot 美股盤後+指數 (UTC 22:07)",
        owner: env.US_BRIEF_OWNER || owner,
        repo: env.US_BRIEF_REPO || "us-market-brief-bot",
        workflow: env.US_BRIEF_WORKFLOW_AFTERMARKET || "aftermarket.yml",
        ref: env.US_BRIEF_REF || "main",
        inputs: {
          dry_run: "false",
          force: "false",
          index_mode: "daily",
        },
      });
    }

    if (utc.minute >= 36 && utc.minute <= 38) {
      targets.push({
        label: "us-market-brief-bot Watchlist (UTC 22:37)",
        owner: env.US_BRIEF_OWNER || owner,
        repo: env.US_BRIEF_REPO || "us-market-brief-bot",
        workflow: env.US_BRIEF_WORKFLOW_WATCHLIST || "watchlist-stock.yml",
        ref: env.US_BRIEF_REF || "main",
        inputs: {
          dry_run: "false",
          force: "false",
        },
      });
    }
  }

  // 4. 週六 UTC 02:00（HKT 週六 10:00 AM）：EMA-Cross-Scan 週末 1D 回測
  if (utc.weekday === "Sat" && utc.hour === 2 && utc.minute >= 0 && utc.minute <= 5) {
    targets.push({
      label: "EMA-Cross-Scan 週末回測 (UTC Sat 02:00)",
      owner: env.US_EMA_OWNER || owner,
      repo: env.US_EMA_REPO || "EMA-Cross-Scan",
      workflow: env.US_EMA_WORKFLOW_BACKTEST || "weekly_backtest.yml",
      ref: env.US_EMA_REF || "main",
      inputs: {
        lookback_days: String(env.US_EMA_BACKTEST_LOOKBACK_DAYS || "90"),
      },
    });
  }

  return targets;
}

async function notifyDiscordError(env, message) {
  const rawList = [
    env.DISCORD_WEBHOOK_URL || "",
    env.DISCORD_WEBHOOK_URL_2 || "",
    env.DISCORD_WEBHOOK_URLS || "",
  ];
  const urls = Array.from(
    new Set(
      rawList
        .flatMap((v) => String(v).trim().split(/[\s,;]+/))
        .filter(Boolean)
    )
  );
  if (urls.length === 0) {
    return;
  }

  await Promise.allSettled(
    urls.map(async (webhookUrl) => {
      try {
        await fetch(webhookUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content: message }),
        });
      } catch (err) {
        console.error(JSON.stringify({ event: "discord_alert_error", error: String(err) }));
      }
    })
  );
}

async function dispatchGitHubWorkflow(token, target) {
  const url = `https://api.github.com/repos/${target.owner}/${target.repo}/actions/workflows/${target.workflow}/dispatches`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": `Bearer ${token}`,
      "User-Agent": "us-market-scheduler-cf-worker",
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      ref: target.ref,
      inputs: target.inputs,
    }),
  });

  if (!resp.ok) {
    const body = (await resp.text()).slice(0, 400);
    throw new Error(`GitHub API HTTP ${resp.status}: ${body}`);
  }
}

export default {
  async fetch(_request, env) {
    return new Response(
      JSON.stringify({
        ok: true,
        service: "us-market-scheduler",
        repos: [
          `${env.GITHUB_OWNER || "JamesssssW"}/${env.US_RS_REPO || "US-Stock-RS-Bot"}`,
          `${env.GITHUB_OWNER || "JamesssssW"}/${env.SECTOR_RS_REPO || "Sector-RS_Bot"}`,
          `${env.GITHUB_OWNER || "JamesssssW"}/${env.US_EMA_REPO || "EMA-Cross-Scan"}`,
          `${env.GITHUB_OWNER || "JamesssssW"}/${env.US_BRIEF_REPO || "us-market-brief-bot"}`,
          `${env.GITHUB_OWNER || "JamesssssW"}/${env.US_VOL_REPO || "US-Volume-Anomaly-Bot"}`,
          `${env.GITHUB_OWNER || "JamesssssW"}/${env.US_EVENT_RADAR_REPO || "US-Event-Radar"}`,
        ],
      }),
      {
        status: 200,
        headers: { "Content-Type": "application/json; charset=utf-8" },
      }
    );
  },

  async scheduled(controller, env) {
    const now = new Date(controller.scheduledTime || Date.now());
    const targets = resolveScheduledTargets(env, now);

    if (targets.length === 0) {
      console.log(
        JSON.stringify({
          event: "cron_skipped",
          service: "us-market-scheduler",
          cron: controller.cron,
          at: now.toISOString(),
        })
      );
      return;
    }

    const token = (env.GITHUB_TOKEN || "").trim();
    if (!token) {
      const err = new Error("Missing GITHUB_TOKEN secret in Cloudflare Worker.");
      const alertText = [
        "🚨 **us-market-scheduler 外部排程觸發失敗**",
        `Cron：\`${controller.cron}\``,
        `錯誤：\`${err.message}\``,
        "請檢查 Cloudflare Worker 的 `GITHUB_TOKEN` 設定。",
      ].join("\n");
      await notifyDiscordError(env, alertText);
      throw err;
    }

    console.log(
      JSON.stringify({
        event: "dispatch_start",
        service: "us-market-scheduler",
        cron: controller.cron,
        at: now.toISOString(),
        targets: targets.map((t) => `${t.owner}/${t.repo}/${t.workflow}`),
      })
    );

    const results = await Promise.allSettled(
      targets.map(async (target) => {
        await dispatchGitHubWorkflow(token, target);
        console.log(
          JSON.stringify({
            event: "dispatch_success",
            label: target.label,
            repo: `${target.owner}/${target.repo}`,
            workflow: target.workflow,
          })
        );
        return target;
      })
    );

    const failures = [];
    results.forEach((res, idx) => {
      if (res.status === "rejected") {
        const target = targets[idx];
        const reason = res.reason instanceof Error ? res.reason.message : String(res.reason);
        console.error(
          JSON.stringify({
            event: "dispatch_failure",
            label: target.label,
            repo: `${target.owner}/${target.repo}`,
            workflow: target.workflow,
            error: reason,
          })
        );
        failures.push(`- **${target.label}** (\`${target.owner}/${target.repo}\` / \`${target.workflow}\`): \`${reason}\``);
      }
    });

    if (failures.length > 0) {
      const alertText = [
        "🚨 **us-market-scheduler 外部排程觸發失敗**",
        `Cron：\`${controller.cron}\``,
        ...failures,
        "請檢查 Cloudflare Worker 的 `GITHUB_TOKEN` 是否已授權上述 Repo 的 `Actions: Read and write` 權限。",
      ].join("\n");
      await notifyDiscordError(env, alertText);
      throw new Error(`Failed to dispatch ${failures.length}/${targets.length} workflow(s).`);
    }
  },
};
