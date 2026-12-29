    // Daily checklist & streak persistence
    const checkKey = `db_tasks_${RUN_DATE}`;
    const streakKey = "db_daily_streak_v1";
    const historyKey = "db_study_history_v1";
    const draftTsKey = `db_draft_ts_${RUN_DATE}`;
    const bugKey = `db_bugs_${RUN_DATE}`;
    const warmupKey = `db_warmup_${RUN_DATE}`;
    const quizKey = `db_quiz_${RUN_DATE}`;
    const blanksKey = `db_blanks_${RUN_DATE}`;
    const phonKey = `db_phon_${RUN_DATE}`;
    const builderKey = `db_jp_builder_${RUN_DATE}`;
    const clozeKey = `db_jp_cloze_${RUN_DATE}`;
    const enBuilderKey = `db_en_builder_${RUN_DATE}`;
    const cwKey = `db_en_cw_${RUN_DATE}`;
    const enMetricsKey = `db_en_metrics_${RUN_DATE}`;
    const enMetricsResetKey = "db_en_metrics_reset_at_v1";
    const jpMetricsKey = `db_jp_metrics_${RUN_DATE}`;
    const jpMetricsHistoryKey = "db_jp_metrics_history_v1";
    const enProfileKey = "db_en_profile_v1";
    const enExamModeKey = "db_en_exam_mode_v1";
    const jpDrillKey = `db_jp_drill_${RUN_DATE}`;
    const transDoneKey = `db_trans_done_${RUN_DATE}`;
    const tasksCacheByDate = new Map();
    let initialHydrating = true;
    const dailyChecks = Array.from(document.querySelectorAll(".daily-check"));
    dailyChecks.forEach((cb) => {
      if (cb.dataset.taskKey) dailyCheckByKey.set(cb.dataset.taskKey, cb);
    });
    function loadJSON(key, fallback) {
      try {
        const raw = localStorage.getItem(key);
        return raw ? JSON.parse(raw) : fallback;
      } catch (_) {
        return fallback;
      }
    }
    function saveJSON(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) {}
    }
    function addDays(isoDate, days) {
      const parts = String(isoDate).split("-").map(Number);
      if (parts.length !== 3 || parts.some(Number.isNaN)) return isoDate;
      const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2] + days));
      return dt.toISOString().slice(0, 10);
    }

    // Cloudflare D1 automatic bidirectional sync (single-tenant 'owner')
    const NO_SYNC_SANDBOX = (() => {
      try {
        return typeof location !== "undefined" && typeof location.search === "string"
          && new URLSearchParams(location.search).get("nosync") === "1";
      } catch (_) {
        return false;
      }
    })();
    let cloudEnabled = !DEMO_MODE && !NO_SYNC_SANDBOX && (location.protocol === "http:" || location.protocol === "https:");
    let lastCloudSyncMs = 0;
    let cloudHydrating = false;
    const draftSyncTimers = new Map();
    function setSyncPill(text, title) {
      const el = document.getElementById("cloud-sync-pill");
      if (!el) return;
      el.textContent = text;
      if (title !== undefined) el.title = title;
    }
    function mergeTasksCompletedWins(localObj, cloudObj) {
      if (window.__SYNC_MERGE__?.mergeDailyProgress) {
        return window.__SYNC_MERGE__.mergeDailyProgress("tasks", localObj, cloudObj);
      }
      const merged = {};
      Object.keys(localObj || {}).forEach((k) => {
        if (!k.startsWith("_")) merged[k] = Boolean(localObj[k]);
      });
      Object.keys(cloudObj || {}).forEach((k) => {
        if (!k.startsWith("_")) merged[k] = Boolean(merged[k]) || Boolean(cloudObj[k]);
      });
      return merged;
    }
    async function syncToCloud(payload) {
      if (!cloudEnabled) return null;
      setSyncPill("同步中...");
      try {
        const resp = await fetch("/api/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          keepalive: true,
        });
        const data = await resp.json().catch(() => ({}));
        if (resp.status === 503 && data?.configured === false) {
          cloudEnabled = false;
          setSyncPill("仅本地存储", data.error || "D1 数据库未绑定");
          return null;
        }
        if (!resp.ok || data?.ok === false) {
          setSyncPill("云端同步重试中", data?.error || `HTTP ${resp.status}`);
          return null;
        }
        if (payload?.action === "daily_patch" && data?.merged && typeof data.merged === "object") {
          if (payload.kind === "tasks") {
            const latestLocal = loadJSON(checkKey, {});
            const reconciled = mergeTasksCompletedWins(latestLocal, data.merged);
            saveDailyTasks(RUN_DATE, reconciled);
            dailyChecks.forEach((cb) => {
              cb.checked = isTaskCheckedEffective(reconciled, cb.dataset.taskKey);
            });
            updateChecklistUI(false);
          } else if (payload.kind === "jp_drill") {
            jpDrillStatsCache = data.merged;
            saveJSON(jpDrillKey, data.merged);
            updateDrillStatsUI(0, 0, 0);
          }
        }
        setSyncPill("云端已同步", "iPad / 手机 / 电脑自动云端同步中");
        return data;
      } catch (_) {
        setSyncPill("离线（本地已保存）", "网络恢复后自动同步");
        return null;
      }
    }
    const draftTsMap = loadJSON(draftTsKey, {});
    function recordDraftTs(draftKey, ts = Date.now()) {
      if (!draftKey) return 0;
      draftTsMap[draftKey] = ts;
      saveJSON(draftTsKey, draftTsMap);
      return ts;
    }
    function flushDraftSync(draftKey, value, ts) {
      if (!draftKey || !cloudEnabled) return;
      const pending = draftSyncTimers.get(draftKey);
      if (pending) {
        clearTimeout(pending);
        draftSyncTimers.delete(draftKey);
      }
      const effTs = Number(ts || draftTsMap[draftKey] || Date.now());
      syncToCloud({
        action: "daily_patch",
        date: RUN_DATE,
        kind: "drafts",
        patch: { [draftKey]: String(value || ""), _ts: { [draftKey]: effTs } },
      });
    }
    function scheduleDraftSync(draftKey, value, ts) {
      if (!draftKey || !cloudEnabled) return;
      const prev = draftSyncTimers.get(draftKey);
      if (prev) clearTimeout(prev);
      const effTs = Number(ts || draftTsMap[draftKey] || Date.now());
      const timer = setTimeout(() => {
        draftSyncTimers.delete(draftKey);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "drafts",
          patch: { [draftKey]: String(value || ""), _ts: { [draftKey]: effTs } },
        });
      }, 700);
      draftSyncTimers.set(draftKey, timer);
    }
    // JSON Backup Export / Import & Anki TSV Export (supports PC <-> Android transfer & Anki import)
    const exportBtn = document.getElementById("export-study-data");
    const exportAnkiBtn = document.getElementById("export-anki-tsv");
    const importBtn = document.getElementById("import-study-data");
    const importFileEl = document.getElementById("import-study-file");
    const backupStatusEl = document.getElementById("backup-status");
    if (exportBtn) {
      exportBtn.addEventListener("click", () => {
        const payload = {
          version: 1,
          exported_at: RUN_DATE,
          streak: loadJSON(streakKey, { count: 0, dates: [] }),
          history: loadJSON(historyKey, []),
          today_tasks: loadJSON(checkKey, {}),
        };
        const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `daily-brief-backup-${RUN_DATE}.json`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        if (backupStatusEl) backupStatusEl.textContent = "已导出备份文件 ✓";
      });
    }
    if (exportAnkiBtn) {
      exportAnkiBtn.addEventListener("click", () => {
        const raw = loadJSON(historyKey, []);
        const history = Array.isArray(raw) ? raw : [];
        const builder = window.__SYNC_MERGE__?.buildAnkiTsv;
        if (!builder) {
          if (backupStatusEl) backupStatusEl.textContent = "Anki 导出模块未加载";
          return;
        }
        const { tsv, count } = builder(history);
        if (!count || !tsv) {
          if (backupStatusEl) backupStatusEl.textContent = "暂无可导出的复习卡片";
          return;
        }
        const blob = new Blob([tsv], { type: "text/tab-separated-values;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `daily-brief-anki-${RUN_DATE}.tsv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        if (backupStatusEl) backupStatusEl.textContent = `已导出 ${count} 张 Anki 卡片 (.tsv) ✓`;
      });
    }
    if (importBtn && importFileEl) {
      importBtn.addEventListener("click", () => importFileEl.click());
      importFileEl.addEventListener("change", () => {
        const file = importFileEl.files && importFileEl.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
          try {
            const parsed = JSON.parse(String(reader.result || "{}"));
            if (!parsed || typeof parsed !== "object") throw new Error("无效备份格式");
            const curHist = loadJSON(historyKey, []);
            const mergedHistoryList = mergeHistoryLists(curHist, parsed.history);
            saveJSON(historyKey, mergedHistoryList);

            const curStreak = loadJSON(streakKey, { count: 0, dates: [] });
            const mergedDatesSet = new Set([
              ...(Array.isArray(curStreak.dates) ? curStreak.dates : []),
              ...(Array.isArray(parsed.streak?.dates) ? parsed.streak.dates : []),
            ]);
            const mergedDatesList = Array.from(mergedDatesSet).sort().slice(-365);
            saveJSON(streakKey, { count: curStreak.count || 0, dates: mergedDatesList });

            let mergedToday = null;
            if (parsed.today_tasks && typeof parsed.today_tasks === "object" && parsed.exported_at === RUN_DATE) {
              mergedToday = { ...loadJSON(checkKey, {}), ...parsed.today_tasks };
              saveJSON(checkKey, mergedToday);
              dailyChecks.forEach((cb) => { cb.checked = Boolean(mergedToday[cb.dataset.taskKey]); });
            }
            updateChecklistUI(true);
            renderReviewQueue();
            syncToCloud({
              action: "bulk_import",
              date: RUN_DATE,
              streak_dates: mergedDatesList,
              history: mergedHistoryList,
              today_tasks: mergedToday,
            });
            if (backupStatusEl) backupStatusEl.textContent = `已合并导入 ${mergedHistoryList.length} 条复习记录 ✓`;
          } catch (err) {
            if (backupStatusEl) backupStatusEl.textContent = `导入失败：${err?.message || "JSON 无效"}`;
          } finally {
            importFileEl.value = "";
          }
        };
        reader.readAsText(file);
      });
    }

    async function hydrateFromCloud(force = false) {
      if (!cloudEnabled || cloudHydrating) return;
      const now = Date.now();
      if (!force && now - lastCloudSyncMs < 15000) return;
      cloudHydrating = true;
      setSyncPill("云端同步中...");
      try {
        const resp = await fetch(`/api/sync?date=${encodeURIComponent(RUN_DATE)}`, {
          cache: "no-store",
        });
        const data = await resp.json().catch(() => ({}));
        if (resp.status === 503 && data?.configured === false) {
          cloudEnabled = false;
          setSyncPill("仅本地存储", data.error || "D1 数据库未绑定");
          return;
        }
        if (!resp.ok || data?.ok === false) {
          setSyncPill("云端连接异常", data?.error || `HTTP ${resp.status}`);
          return;
        }
        lastCloudSyncMs = Date.now();
        const daily = data.daily && typeof data.daily === "object" ? data.daily : {};

        // 1. Tasks merge (completed-wins across devices; local-only completed keys & newer resets push up)
        const cloudTasks = daily.tasks && typeof daily.tasks === "object" ? daily.tasks : {};
        const localTasks = loadJSON(checkKey, {});
        const mergedTasks = mergeTasksCompletedWins(localTasks, cloudTasks);
        const localOnlyTasks = {};
        const localOnlyUpd = {};
        const localOnlyReset = {};
        const localUpdMap = localTasks._updated_at && typeof localTasks._updated_at === "object" ? localTasks._updated_at : {};
        const localResetMap = localTasks._reset_at && typeof localTasks._reset_at === "object" ? localTasks._reset_at : {};
        const cloudUpdMap = cloudTasks._updated_at && typeof cloudTasks._updated_at === "object" ? cloudTasks._updated_at : {};
        Object.entries(localTasks).forEach(([k, v]) => {
          if (k.startsWith("_") || k === "updated_at" || k === "reset_at") return;
          if (v && !cloudTasks[k]) {
            localOnlyTasks[k] = true;
            const updTs = Number(localUpdMap[k] || 0);
            if (updTs > 0) localOnlyUpd[k] = updTs;
          } else if (!v && cloudTasks[k]) {
            const locResTs = Number(localResetMap[k] || 0);
            const cldUpdTs = Number(cloudUpdMap[k] || cloudTasks.updated_at || 0);
            if (locResTs > cldUpdTs) {
              localOnlyTasks[k] = false;
              localOnlyReset[k] = locResTs;
            }
          }
        });
        if (Object.keys(localOnlyUpd).length) localOnlyTasks._updated_at = localOnlyUpd;
        if (Object.keys(localOnlyReset).length) localOnlyTasks._reset_at = localOnlyReset;
        saveDailyTasks(RUN_DATE, mergedTasks);
        dailyChecks.forEach((cb) => {
          cb.checked = isTaskCheckedEffective(mergedTasks, cb.dataset.taskKey);
        });

        // 2. Quiz / Blanks / Phon / Bugs / Warmup merge
        const patchPushes = [];
        const mergeObj = (storageKey, cloudObj, kind) => {
          const localObj = loadJSON(storageKey, {});
          const safeCloud = cloudObj && typeof cloudObj === "object" ? cloudObj : {};
          const merged = { ...localObj, ...safeCloud };
          saveJSON(storageKey, merged);
          const localOnly = {};
          Object.entries(localObj).forEach(([k, v]) => {
            if (safeCloud[k] === undefined && v !== undefined && v !== "") {
              localOnly[k] = v;
            }
          });
          if (Object.keys(localOnly).length) {
            patchPushes.push({ action: "daily_patch", date: RUN_DATE, kind, patch: localOnly });
          }
          return merged;
        };

        const mergedQuiz = mergeObj(quizKey, daily.quiz, "quiz");
        document.querySelectorAll(".quiz-option").forEach((btn) => {
          const id = `${btn.dataset.quizId}-${btn.dataset.qIndex}`;
          if (mergedQuiz[id] !== undefined && Number(btn.dataset.optIndex) === Number(mergedQuiz[id])) {
            gradeQuizButton(btn, false);
          }
        });

        const mergedBlanks = mergeObj(blanksKey, daily.blanks, "blanks");
        document.querySelectorAll("[data-blank-check]").forEach((btn) => {
          const idx = btn.dataset.blankCheck;
          if (mergedBlanks[idx] !== undefined && mergedBlanks[idx] !== "") {
            gradeBlank(idx, mergedBlanks[idx], false);
          }
        });

        const mergedPhon = mergeObj(phonKey, daily.phon, "phon");
        document.querySelectorAll(".phon-choice").forEach((btn) => {
          const idx = btn.dataset.phonIdx;
          if (mergedPhon[idx] !== undefined && btn.dataset.isTarget === mergedPhon[idx]) {
            gradePhonButton(btn, false);
          }
        });

        const mergedBugs = mergeObj(bugKey, daily.bugs, "bugs");
        document.querySelectorAll(".bug-check").forEach((cb) => {
          cb.checked = Boolean(mergedBugs[cb.dataset.bugKey]);
        });

        const mergedWarmup = mergeObj(warmupKey, daily.warmup, "warmup");
        ["en", "jp"].forEach((prefix) => {
          if (mergedWarmup[prefix] !== undefined) {
            setWarmupState(prefix, Boolean(mergedWarmup[prefix]), false);
          }
        });

        const mergedEnBuilder = mergeObj(enBuilderKey, daily.en_builder, "en_builder");
        Object.entries(mergedEnBuilder).forEach(([idx, ord]) => {
          if (Array.isArray(ord) && ord.length) {
            gradeEnBuilderCard(idx, ord, false);
          }
        });

        const mergedBuilder = mergeObj(builderKey, daily.jp_builder, "jp_builder");
        Object.entries(mergedBuilder).forEach(([idx, ord]) => {
          if (Array.isArray(ord) && ord.length) {
            gradeBuilderCard(idx, ord, false);
          }
        });

        const mergedCloze = mergeObj(clozeKey, daily.jp_cloze, "jp_cloze");
        document.querySelectorAll(".cloze-pill").forEach((btn) => {
          const keyId = `${btn.dataset.clozeCardIdx}-${btn.dataset.clozeSlot}`;
          if (mergedCloze[keyId] !== undefined && btn.dataset.clozeOpt === mergedCloze[keyId]) {
            gradeClozePill(btn, false);
          }
        });

        if (cwInputs.length) {
          const localCw = loadJSON(cwKey, {});
          const cloudCw = daily.cw && typeof daily.cw === "object" ? daily.cw : {};
          const mergedCw = window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("cw", localCw, cloudCw)
            : { ...localCw, ...cloudCw };
          saveJSON(cwKey, mergedCw);
          if (typeof applyCwStateFromObject === "function") {
            applyCwStateFromObject(mergedCw);
          }
          const cloudAns = cloudCw.answers && typeof cloudCw.answers === "object" ? cloudCw.answers : {};
          const mergedAns = mergedCw.answers && typeof mergedCw.answers === "object" ? mergedCw.answers : {};
          const hasLocalOnlyCw =
            (Boolean(mergedCw.checked) && !cloudCw.checked) ||
            Object.entries(mergedAns).some(([k, v]) => String(v || "").trim() !== "" && String(v) !== String(cloudAns[k] ?? "")) ||
            (Number(mergedCw.reset_at || 0) > Number(cloudCw.reset_at || 0));
          if (hasLocalOnlyCw) {
            patchPushes.push({
              action: "daily_patch",
              date: RUN_DATE,
              kind: "cw",
              patch: { ...mergedCw, updated_at: Number(mergedCw.updated_at || Date.now()) },
            });
          }
        }

        const cloudDrill = daily.jp_drill && typeof daily.jp_drill === "object" ? daily.jp_drill : {};
        const localDrill = getJpDrillStats();
        const bestDrill = {
          solved: Math.max(Number(localDrill.solved || 0), Number(cloudDrill.solved || 0)),
          correct: Math.max(Number(localDrill.correct || 0), Number(cloudDrill.correct || 0)),
          rounds_completed: Math.max(
            Number(localDrill.rounds_completed || 0),
            Number(cloudDrill.rounds_completed || 0)
          ),
        };
        jpDrillStatsCache = bestDrill;
        saveJSON(jpDrillKey, bestDrill);
        if (
          bestDrill.solved > Number(cloudDrill.solved || 0) ||
          bestDrill.rounds_completed > Number(cloudDrill.rounds_completed || 0)
        ) {
          patchPushes.push({ action: "daily_patch", date: RUN_DATE, kind: "jp_drill", patch: bestDrill });
        }
        updateDrillStatsUI(0, 0, 0);

        // 3. Draft boxes merge (timestamp-aware via __SYNC_MERGE__)
        const cloudDrafts = daily.drafts && typeof daily.drafts === "object" ? daily.drafts : {};
        const localDraftsObj = { _ts: { ...draftTsMap } };
        allDraftBoxes.forEach((box) => {
          const dk = box.dataset.draftKey;
          if (!dk) return;
          localDraftsObj[dk] = box.value;
        });
        const mergedDrafts = window.__SYNC_MERGE__?.mergeDailyProgress
          ? window.__SYNC_MERGE__.mergeDailyProgress("drafts", localDraftsObj, cloudDrafts)
          : { ...localDraftsObj, ...cloudDrafts };
        const mergedTs = mergedDrafts._ts && typeof mergedDrafts._ts === "object" ? mergedDrafts._ts : {};
        const localOnlyDrafts = {};
        const localOnlyTs = {};
        allDraftBoxes.forEach((box) => {
          const dk = box.dataset.draftKey;
          if (!dk) return;
          const lsKey = `db_draft_${RUN_DATE}_${dk}`;
          const nextVal = typeof mergedDrafts[dk] === "string" ? mergedDrafts[dk] : "";
          const cloudVal = cloudDrafts[dk];
          const tsVal = Number(mergedTs[dk] || 0);
          if (tsVal > 0) draftTsMap[dk] = tsVal;
          if (nextVal !== box.value && document.activeElement !== box) {
            box.value = nextVal;
            try { localStorage.setItem(lsKey, nextVal); } catch (_) {}
          }
          if (nextVal && nextVal !== cloudVal) {
            localOnlyDrafts[dk] = nextVal;
            if (tsVal > 0) localOnlyTs[dk] = tsVal;
          }
        });
        saveJSON(draftTsKey, draftTsMap);
        if (Object.keys(localOnlyDrafts).length) {
          if (Object.keys(localOnlyTs).length) localOnlyDrafts._ts = localOnlyTs;
          patchPushes.push({ action: "daily_patch", date: RUN_DATE, kind: "drafts", patch: localOnlyDrafts });
        }

        // 4. Streak dates union
        const cloudDates = Array.isArray(data.streak_dates) ? data.streak_dates : [];
        const cloudDateSet = new Set(cloudDates);
        const curStreak = loadJSON(streakKey, { count: 0, dates: [] });
        const localDates = Array.isArray(curStreak.dates) ? curStreak.dates : [];
        const localOnlyDates = localDates.filter((d) => !cloudDateSet.has(d));
        const unionDates = Array.from(new Set([...localDates, ...cloudDates])).sort().slice(-365);
        saveJSON(streakKey, { count: curStreak.count || 0, dates: unionDates });

        const hasNewerMetricsSection = (mergedObj, cloudObj, keys) => {
          if (!mergedObj || typeof mergedObj !== "object") return false;
          const cld = cloudObj && typeof cloudObj === "object" ? cloudObj : {};
          return keys.some((k) => {
            const m = mergedObj[k];
            if (!m || typeof m !== "object") return false;
            const c = cld[k];
            if (!c || typeof c !== "object") return true;
            return (
              Number(m.done || 0) > Number(c.done || 0) ||
              (Number(m.done || 0) === Number(c.done || 0) && Number(m.correct || 0) > Number(c.correct || 0))
            );
          });
        };

        // 4b. 14-day TOEFL en_metrics merge & profile refresh (honor cloud reset tombstone)
        if (typeof mergeRecentEnMetrics === "function") {
          const cloudResetAt = String(data.en_metrics_reset_at || "");
          let localResetAt = "";
          try { localResetAt = localStorage.getItem(enMetricsResetKey) || ""; } catch (_) {}
          const parseTsFn = window.__SYNC_MERGE__?.parseTs;
          const cloudResetMs = parseTsFn ? parseTsFn(cloudResetAt) : Date.parse(cloudResetAt) || 0;
          const localResetMs = parseTsFn ? parseTsFn(localResetAt) : Date.parse(localResetAt) || 0;
          if (cloudResetAt && cloudResetMs > localResetMs && typeof clearLocalEnMetrics === "function") {
            clearLocalEnMetrics(cloudResetAt);
          }
          const cloudRecent = Array.isArray(data.recent_en_metrics) ? data.recent_en_metrics : [];
          const cloudTodayMetrics = daily.en_metrics && typeof daily.en_metrics === "object" ? daily.en_metrics : {};
          const localTodayMetrics = loadJSON(enMetricsKey, {});
          const mergedTodayEn = window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", cloudTodayMetrics, localTodayMetrics)
            : { ...cloudTodayMetrics, ...localTodayMetrics };
          if (Object.keys(mergedTodayEn).length) {
            saveJSON(enMetricsKey, mergedTodayEn);
          }
          if (
            Object.keys(localTodayMetrics).length &&
            hasNewerMetricsSection(mergedTodayEn, cloudTodayMetrics, ["listening", "reading", "builder", "cw", "speaking", "essay"])
          ) {
            patchPushes.push({ action: "daily_patch", date: RUN_DATE, kind: "en_metrics", patch: mergedTodayEn });
          }
          mergeRecentEnMetrics(cloudRecent, mergedTodayEn);
        }

        // 4c. 30-day JLPT jp_metrics merge & stage-readiness banner refresh
        if (typeof mergeRecentJpMetrics === "function") {
          const cloudJpRecent = Array.isArray(data.recent_jp_metrics) ? data.recent_jp_metrics : [];
          const cloudTodayJp = daily.jp_metrics && typeof daily.jp_metrics === "object" ? daily.jp_metrics : {};
          const localTodayJp = loadJSON(jpMetricsKey, {});
          const mergedTodayJp = window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", cloudTodayJp, localTodayJp)
            : { ...cloudTodayJp, ...localTodayJp };
          if (Object.keys(mergedTodayJp).length) {
            saveJSON(jpMetricsKey, mergedTodayJp);
          }
          if (
            Object.keys(localTodayJp).length &&
            hasNewerMetricsSection(mergedTodayJp, cloudTodayJp, ["vocab", "reading", "listening", "phon", "builder", "cloze"])
          ) {
            patchPushes.push({ action: "daily_patch", date: RUN_DATE, kind: "jp_metrics", patch: mergedTodayJp });
          }
          mergeRecentJpMetrics(cloudJpRecent, mergedTodayJp);
        }

        // 4d. Cross-device News bookmarks & read-state sync
        if (typeof getLocalNewsState === "function" && window.__SYNC_MERGE__?.mergeDailyProgress) {
          const cloudNews = data.news_state && typeof data.news_state === "object" ? data.news_state : {};
          const localNews = getLocalNewsState();
          const mergedNews = window.__SYNC_MERGE__.mergeDailyProgress("news_state", cloudNews, localNews);
          applyMergedNewsState(mergedNews);
          renderNewsSavedPanel();
          applyNewsReadState();
          const cloudSavedUrls = new Set((Array.isArray(cloudNews.saved) ? cloudNews.saved : []).map((x) => x && x.url));
          const cloudReadUrls = new Set(Object.keys(cloudNews.read_map || {}));
          const cloudRmKeys = Object.keys(cloudNews.removed_saved || {});
          const hasLocalNewsDelta =
            (mergedNews.saved || []).some((x) => !cloudSavedUrls.has(x.url)) ||
            Object.keys(mergedNews.read_map || {}).some((u) => !cloudReadUrls.has(u)) ||
            Object.keys(mergedNews.removed_saved || {}).some((u) => !cloudRmKeys.includes(u));
          if (hasLocalNewsDelta) {
            patchPushes.push({ action: "daily_patch", date: NEWS_STATE_DATE, kind: "news_state", patch: mergedNews });
          }
        }

        // 5. Review history merge (single read of historyKey)
        cloudHasMoreArchived = Boolean(data.has_more_archived);
        cloudArchivedTotal = Number(data.archived_total ?? 0);
        const cloudHist = Array.isArray(data.history) ? data.history : [];
        const cloudHistMap = new Map();
        cloudHist.forEach((it) => { if (it && it.id) cloudHistMap.set(it.id, it); });
        const localHist = loadJSON(historyKey, []);
        const localOnlyCards = [];
        const cmpCard = window.__SYNC_MERGE__?.compareReviewCards;
        (Array.isArray(localHist) ? localHist : []).forEach((loc) => {
          if (!loc || !loc.id) return;
          const cld = cloudHistMap.get(loc.id);
          if (!cld) {
            if (!(loc.archived && cloudHasMoreArchived)) {
              localOnlyCards.push(loc);
            }
          } else if (
            cmpCard
              ? cmpCard(cld, loc) > 0
              : (!cld.archived && (loc.archived || (loc.passed_count || 0) > (cld.passed_count || 0)))
          ) {
            localOnlyCards.push(loc);
          }
        });
        mergeCloudHistoryList(cloudHist, localHist);

        mergeObj(transDoneKey, daily.trans_done, "trans_done");
        if (typeof refreshTranslationDecisionUI === "function") refreshTranslationDecisionUI();
        updateChecklistUI(false);
        renderReviewQueue();
        if (typeof reconcileCompletedTasks === "function") reconcileCompletedTasks();
        if (typeof syncAllQuestionSteppers === "function") syncAllQuestionSteppers(false);

        // Push local-only progress to D1 on first migration or reconnect
        if (localOnlyDates.length || localOnlyCards.length || Object.keys(localOnlyTasks).length) {
          await syncToCloud({
            action: "bulk_import",
            date: RUN_DATE,
            streak_dates: localOnlyDates,
            history: localOnlyCards,
            today_tasks: Object.keys(localOnlyTasks).length ? localOnlyTasks : null,
          });
        }
        if (patchPushes.length) {
          await Promise.all(patchPushes.map((reqPayload) => syncToCloud(reqPayload)));
        }
        setSyncPill("云端已同步", "iPad / 手机 / 电脑自动云端同步中");
      } catch (_) {
        setSyncPill("离线（本地已保存）", "网络恢复后自动同步");
      } finally {
        cloudHydrating = false;
      }
    }

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        hydrateFromCloud(false);
        syncJpDrillVisibilityState();
      } else {
        stopDrillPaceBar(false);
      }
    });

