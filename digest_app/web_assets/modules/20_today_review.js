    const NEXT_ACTION_META = {
      en_input: {
        title: "英语听读 + 即点做题",
        desc: "先盲听今日精听音频并做题，迅速进入英语状态。",
        tab: "english",
        subtab: "listen",
        anchor: "",
        cta: "去听读 →"
      },
      en_builder: {
        title: "英语连词成句热身（5题）",
        desc: "在「句子输出」顶部完成 5 道 2026 Build a Sentence，全部锁定后自动打卡。",
        tab: "english",
        subtab: "en_output",
        anchor: "en-sentence-builder-section",
        cta: "去连词 →"
      },
      en_output: {
        title: "中译英积木实战",
        desc: "用 30 秒看骨架再盲写输出，完成后自动纳入明日复习。",
        tab: "english",
        subtab: "en_output",
        anchor: "",
        cta: "去练句 →"
      },
      en_speaking: {
        title: "英语口语跟读 / 面试",
        desc: "前往 English → 口语实战完成跟读复述或模拟面试并录音评测。",
        tab: "english",
        subtab: "speaking",
        anchor: "",
        cta: "去口语 →"
      },
      jp_input: {
        title: "日语词汇读解 + 听解辨音",
        desc: "完成词汇 4 题、读解 2 题、当日听解（对话或即时应答）及 3 组长促音辨音。",
        tab: "japanese",
        subtab: "jp_read",
        cta: "去练题 →"
      },
      jp_grammar: {
        title: "日语拼句助词 + 变形反射",
        desc: "完成「语法·拼句」的 3 道拼句与 3 道助词填空，以及「变形·造句」的 1 轮 10 题变形反射后自动打卡。",
        tab: "japanese",
        subtab: "jp_grammar",
        cta: "去拼句 →"
      },
      jp_output: {
        title: "中译日助词造句",
        desc: "把今天学到的助词位置落笔写成完整句子。",
        tab: "japanese",
        subtab: "jp_output",
        cta: "去造句 →"
      },
      en_vocab: {
        title: "英语核心词汇 15 新词",
        desc: "完成每日核心词库背诵打卡后勾选右侧任务。",
        tab: "",
        subtab: "",
        cta: ""
      },
      jp_vocab: {
        title: "日语核心词汇 + 汉字巩固",
        desc: "完成每日日语基础词汇与汉字巩固后勾选任务。",
        tab: "",
        subtab: "",
        cta: ""
      }
    };
    const NEXT_PRIORITY = ["en_input", "en_builder", "en_output", "en_speaking", "jp_grammar", "jp_input", "jp_output", "en_vocab", "jp_vocab"];
    let jpDrillStatsCache = null;
    function getJpDrillStats() {
      if (!jpDrillStatsCache) {
        const raw = loadJSON(jpDrillKey, { solved: 0, correct: 0, rounds_completed: 0 });
        jpDrillStatsCache = raw && typeof raw === "object" ? raw : { solved: 0, correct: 0, rounds_completed: 0 };
      }
      return jpDrillStatsCache;
    }

    function getEnBuilderProgress() {
      const total = enBuilderCards.length;
      const done = enBuilderCards.filter((c) => c.dataset.locked === "1").length;
      if (window.__SYNC_MERGE__?.computeEnBuilderProgress) {
        return window.__SYNC_MERGE__.computeEnBuilderProgress({ done, total });
      }
      return { done, total, allDone: total > 0 && done === total };
    }

    function getEnInputProgress() {
      const listenTotal = enListenCards.length;
      const blankTotal = enBlankCards.length;
      const readTotal = enReadCards.length;
      const cwAllInputs = Array.from(document.querySelectorAll(".cw-input"));
      const cwTotal = cwAllInputs.length;
      const listenDone = enListenCards.filter((c) => c.dataset.locked === "1").length;
      const blankDone = blankTotal > 0 ? enBlankCards.filter((c) => c.dataset.locked === "1").length : 0;
      const readDone = enReadCards.filter((c) => c.dataset.locked === "1").length;
      const cwDone = cwTotal > 0 ? cwAllInputs.filter((inp) => String(inp.value || "").trim().length > 0).length : 0;
      if (window.__SYNC_MERGE__?.computeEnInputProgress) {
        return window.__SYNC_MERGE__.computeEnInputProgress({
          listenDone,
          listenTotal,
          blankDone,
          blankTotal,
          readDone,
          readTotal,
          cwDone,
          cwTotal,
        });
      }
      const total = listenTotal + blankTotal + readTotal + cwTotal;
      const done = listenDone + blankDone + readDone + cwDone;
      const allDone =
        total > 0 &&
        listenDone === listenTotal &&
        (blankTotal === 0 || blankDone === blankTotal) &&
        readDone === readTotal &&
        (cwTotal === 0 || cwDone === cwTotal);
      return {
        listenDone, listenTotal,
        blankDone, blankTotal,
        readDone, readTotal,
        cwDone, cwTotal,
        done,
        total,
        ratio: total > 0 ? done / total : 0,
        allDone,
      };
    }

    function getJpGrammarProgress() {
      const bDone = jpBuilderCards.filter((c) => c.dataset.locked === "1").length;
      const cDone = jpClozeCards.filter((c) => c.dataset.answeredCorrect === "0" || c.dataset.answeredCorrect === "1").length;
      const drillSaved = getJpDrillStats();
      const roundsCompleted = Number(drillSaved.rounds_completed || 0);
      const allDone =
        jpBuilderCards.length > 0 &&
        bDone === jpBuilderCards.length &&
        jpClozeCards.length > 0 &&
        cDone === jpClozeCards.length &&
        roundsCompleted >= 1;
      return {
        bDone, bTotal: jpBuilderCards.length,
        cDone, cTotal: jpClozeCards.length,
        roundsCompleted,
        allDone,
      };
    }

    function getJpInputProgress() {
      const vocabDone = jpVocabCards.filter((c) => c.dataset.locked === "1").length;
      const readDone = jpReadCards.filter((c) => c.dataset.locked === "1").length;
      const useQr = jpQrCards.length > 0;
      const listenCards = useQr ? jpQrCards : jpDlgCards;
      const listenDone = listenCards.filter((c) => c.dataset.locked === "1").length;
      const phonDone = jpPhonCards.filter((c) => c.dataset.locked === "1").length;
      const total = jpVocabCards.length + jpReadCards.length + listenCards.length + jpPhonCards.length;
      const allDone =
        total > 0 &&
        vocabDone === jpVocabCards.length &&
        readDone === jpReadCards.length &&
        listenDone === listenCards.length &&
        phonDone === jpPhonCards.length;
      return {
        vocabDone, vocabTotal: jpVocabCards.length,
        readDone, readTotal: jpReadCards.length,
        listenDone, listenTotal: listenCards.length,
        useQr,
        phonDone, phonTotal: jpPhonCards.length,
        allDone,
      };
    }

    function getJpOutputProgress() {
      const filled = jpDraftBoxes.filter((b) => String(b.value || "").trim().length > 0).length;
      return { filled, total: jpDraftBoxes.length };
    }

    function renderTaskSubProgress() {
      if (initialHydrating) return;
      const setSubText = (key, text) => {
        const el = taskProgressByKey.get(key);
        if (el) el.textContent = text;
      };
      const en = getEnInputProgress();
      const enParts = [`听力 ${en.listenDone}/${en.listenTotal}`];
      if (en.blankTotal > 0) enParts.push(`听写 ${en.blankDone}/${en.blankTotal}`);
      enParts.push(`阅读 ${en.readDone}/${en.readTotal}`);
      if (en.cwTotal > 0) enParts.push(`补全 ${en.cwDone}/${en.cwTotal}`);
      setSubText("en_input", enParts.join(" · "));
      const enb = getEnBuilderProgress();
      setSubText("en_builder", `连词 ${enb.done}/${enb.total}`);
      const spDone = document.querySelectorAll('.en-repeat-playback:not([hidden]), [data-interview-playback]:not([hidden])').length;
      setSubText("en_speaking", spDone > 0 ? `已录 ${spDone} 段` : "跟读 / 面试");
      const jpg = getJpGrammarProgress();
      setSubText("jp_grammar", `拼句 ${jpg.bDone}/${jpg.bTotal} · 助词 ${jpg.cDone}/${jpg.cTotal} · 变形 ${jpg.roundsCompleted}/1 轮`);
      const jpi = getJpInputProgress();
      const jpiParts = [];
      if (jpi.vocabTotal > 0) jpiParts.push(`词汇 ${jpi.vocabDone}/${jpi.vocabTotal}`);
      if (jpi.readTotal > 0) jpiParts.push(`读解 ${jpi.readDone}/${jpi.readTotal}`);
      if (jpi.listenTotal > 0) jpiParts.push(`${jpi.useQr ? "快反" : "对话"} ${jpi.listenDone}/${jpi.listenTotal}`);
      jpiParts.push(`辨音 ${jpi.phonDone}/${jpi.phonTotal}`);
      setSubText("jp_input", jpiParts.join(" · "));
      const jpo = getJpOutputProgress();
      setSubText("jp_output", `造句 ${jpo.filled}/${jpo.total} 句`);
    }
    function updateChecklistUI(syncStreak = false) {
      let doneCount = 0;
      const doneMap = {};
      dailyChecks.forEach((cb) => {
        const key = cb.dataset.taskKey;
        doneMap[key] = cb.checked;
        if (cb.checked) doneCount += 1;
        const card = taskCardByKey.get(key);
        if (card) card.classList.toggle("is-done", cb.checked);
      });
      const total = dailyChecks.length || 9;
      const pct = Math.round((doneCount / total) * 100);
      const fill = document.getElementById("progress-fill");
      const label = document.getElementById("progress-label");
      if (fill) fill.style.width = `${pct}%`;
      if (label) label.textContent = `今日进度 ${doneCount} / ${total}`;

      const nextTitle = document.getElementById("next-action-title");
      const nextDesc = document.getElementById("next-action-desc");
      const nextBtn = document.getElementById("next-action-btn");
      const nextKey = NEXT_PRIORITY.find((k) => !doneMap[k]);
      if (nextTitle && nextDesc && nextBtn) {
        if (!nextKey) {
          nextTitle.textContent = `今日 ${total} 项核心打卡已全部完成`;
          nextDesc.textContent = "可去 Review 页检查到期回译，或逛逛 News 保持英文语感。";
          nextBtn.textContent = "查看 Review →";
          nextBtn.dataset.jumpTab = "review";
          nextBtn.dataset.jumpSubtab = "";
          nextBtn.dataset.jumpTarget = "";
          nextBtn.hidden = false;
        } else {
          const meta = NEXT_ACTION_META[nextKey];
          nextTitle.textContent = meta.title;
          nextDesc.textContent = meta.desc;
          if (meta.tab) {
            let ctaText = meta.cta;
            let jumpSubtab = meta.subtab;
            const jpg = nextKey === "jp_grammar" ? getJpGrammarProgress() : null;
            if (
              nextKey === "jp_grammar" &&
              jpg &&
              jpg.bTotal > 0 &&
              jpg.bDone === jpg.bTotal &&
              jpg.cTotal > 0 &&
              jpg.cDone === jpg.cTotal &&
              jpg.roundsCompleted < 1
            ) {
              jumpSubtab = "jp_output";
              ctaText = "去变形 →";
            }
            nextBtn.textContent = ctaText;
            nextBtn.dataset.jumpTab = meta.tab;
            nextBtn.dataset.jumpSubtab = jumpSubtab;
            nextBtn.dataset.jumpTarget = meta.anchor || "";
            nextBtn.hidden = false;
          } else {
            nextBtn.dataset.jumpTarget = "";
            nextBtn.hidden = true;
          }
        }
      }

      const streakData = loadJSON(streakKey, { count: 0, dates: [] });
      const dates = new Set(Array.isArray(streakData.dates) ? streakData.dates : []);
      const taskKeys = dailyChecks.map((cb) => cb.dataset.taskKey).filter(Boolean);
      if (taskKeys.length) {
        tasksCacheByDate.forEach((pastObj, dt) => {
          if (dt !== RUN_DATE && taskKeys.every((tk) => Boolean(pastObj?.[tk]))) {
            dates.add(dt);
          }
        });
      }
      if (doneCount === total) {
        dates.add(RUN_DATE);
      } else {
        dates.delete(RUN_DATE);
      }
      const sorted = Array.from(dates).sort();
      let streak = 0;
      if (sorted.length) {
        const latest = sorted[sorted.length - 1];
        const yesterday = addDays(RUN_DATE, -1);
        if (latest >= yesterday) {
          let cursorDate = latest;
          while (dates.has(cursorDate)) {
            streak += 1;
            cursorDate = addDays(cursorDate, -1);
          }
        }
      }
      saveJSON(streakKey, { count: streak, dates: sorted.slice(-90) });
      if (syncStreak) {
        syncToCloud({
          action: "set_streak_date",
          date: RUN_DATE,
          completed: doneCount === total,
        });
      }
      const streakEl = document.getElementById("streak-count");
      if (streakEl) streakEl.textContent = `${streak} 天`;
      const streakHintEl = document.getElementById("streak-hint");
      if (streakHintEl) {
        streakHintEl.textContent = doneCount === total
          ? "今日已达标 ✓"
          : `今日还差 ${total - doneCount} 项达标`;
      }
      renderTaskSubProgress();
    }
    function saveDailyTasks(dateStr, obj) {
      const safe = obj && typeof obj === "object" ? obj : {};
      tasksCacheByDate.set(dateStr, safe);
      saveJSON(`db_tasks_${dateStr}`, safe);
    }
    function markTaskCompleted(taskKey) {
      const cb = dailyCheckByKey.get(taskKey);
      if (cb && !cb.checked) {
        cb.checked = true;
        const next = loadJSON(checkKey, {});
        const prevReset = Number(next?._reset_at?.[taskKey] || 0);
        const prevUpd = Number(next?._updated_at?.[taskKey] || 0);
        const ts = Math.max(Date.now(), prevReset + 1, prevUpd + 1);
        next[taskKey] = true;
        next._updated_at = { ...(next._updated_at || {}), [taskKey]: ts };
        if (next._reset_at && typeof next._reset_at === "object") {
          const nextResets = { ...next._reset_at };
          delete nextResets[taskKey];
          if (Object.keys(nextResets).length) next._reset_at = nextResets;
          else delete next._reset_at;
        }
        saveDailyTasks(RUN_DATE, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "tasks",
          patch: { [taskKey]: true, _updated_at: { [taskKey]: ts } },
        });
        updateChecklistUI(true);
      }
    }
    const savedTasks = loadJSON(checkKey, {});
    tasksCacheByDate.set(RUN_DATE, savedTasks);
    dailyChecks.forEach((cb) => {
      cb.checked = Boolean(savedTasks[cb.dataset.taskKey]);
      cb.addEventListener("change", () => {
        const key = cb.dataset.taskKey;
        const next = loadJSON(checkKey, {});
        const prevReset = Number(next?._reset_at?.[key] || 0);
        const prevUpd = Number(next?._updated_at?.[key] || 0);
        const ts = Math.max(Date.now(), prevReset + 1, prevUpd + 1);
        next[key] = cb.checked;
        const patch = { [key]: cb.checked };
        if (cb.checked) {
          next._updated_at = { ...(next._updated_at || {}), [key]: ts };
          patch._updated_at = { [key]: ts };
          if (next._reset_at && typeof next._reset_at === "object") {
            const nextResets = { ...next._reset_at };
            delete nextResets[key];
            if (Object.keys(nextResets).length) next._reset_at = nextResets;
            else delete next._reset_at;
          }
        } else {
          next._reset_at = { ...(next._reset_at || {}), [key]: ts };
          patch._reset_at = { [key]: ts };
        }
        saveDailyTasks(RUN_DATE, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "tasks",
          patch,
        });
        updateChecklistUI(true);
      });
    });
    function pruneEphemeralStorage(keepDays = 14) {
      const cutoff = addDays(RUN_DATE, -keepDays);
      const taskKeys = dailyChecks.map((cb) => cb.dataset.taskKey).filter(Boolean);
      const toRemove = [];
      const streakData = loadJSON(streakKey, { count: 0, dates: [] });
      const dateSet = new Set(Array.isArray(streakData.dates) ? streakData.dates : []);
      let datesChanged = false;
      try {
        for (let i = 0; i < localStorage.length; i += 1) {
          const k = localStorage.key(i) || "";
          const m = k.match(/^db_(tasks|draft|draft_ts|bugs|warmup|quiz|blanks|phon|en_builder|en_cw|en_metrics|jp_builder|jp_cloze|jp_drill|jp_metrics)_(\d{4}-\d{2}-\d{2})(?:_.*)?$/);
          if (!m) continue;
          const kind = m[1];
          const dt = m[2];
          if (kind === "tasks") {
            const obj = loadJSON(k, {});
            tasksCacheByDate.set(dt, obj);
            if (taskKeys.length && taskKeys.every((tk) => Boolean(obj[tk])) && !dateSet.has(dt)) {
              dateSet.add(dt);
              datesChanged = true;
            }
          }
          if (dt < cutoff) {
            toRemove.push({ key: k, kind, dt });
          }
        }
        if (datesChanged) {
          saveJSON(streakKey, { count: streakData.count || 0, dates: Array.from(dateSet).sort().slice(-90) });
        }
        toRemove.forEach(({ key, kind, dt }) => {
          localStorage.removeItem(key);
          if (kind === "tasks") tasksCacheByDate.delete(dt);
        });
      } catch (_) {}
    }
    pruneEphemeralStorage(14);
    updateChecklistUI(false);

    // Draft & bug checklist auto-save
    allDraftBoxes.forEach((box) => {
      const draftKey = box.dataset.draftKey;
      const k = `db_draft_${RUN_DATE}_${draftKey}`;
      try {
        const saved = localStorage.getItem(k);
        if (saved !== null) box.value = saved;
      } catch (_) {}
      box.addEventListener("input", () => {
        try { localStorage.setItem(k, box.value); } catch (_) {}
        const ts = recordDraftTs(draftKey);
        scheduleDraftSync(draftKey, box.value, ts);
        if (draftKey && draftKey.startsWith("today_jp_")) {
          renderTaskSubProgress();
        }
      });
      box.addEventListener("blur", () => {
        flushDraftSync(draftKey, box.value, draftTsMap[draftKey]);
      });
    });

    const savedBugs = loadJSON(bugKey, {});
    document.querySelectorAll(".bug-check").forEach((cb) => {
      cb.checked = Boolean(savedBugs[cb.dataset.bugKey]);
      cb.addEventListener("change", () => {
        const next = loadJSON(bugKey, {});
        next[cb.dataset.bugKey] = cb.checked;
        saveJSON(bugKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "bugs",
          patch: { [cb.dataset.bugKey]: cb.checked },
        });
      });
    });

    // Two-step warmup -> blind toggle
    const savedWarmup = loadJSON(warmupKey, {});
    function setWarmupState(prefix, started, persist) {
      const w = document.getElementById(`${prefix}-step-warmup`);
      const b = document.getElementById(`${prefix}-step-blind`);
      if (!w || !b) return;
      w.hidden = Boolean(started);
      b.hidden = !started;
      if (persist) {
        const next = loadJSON(warmupKey, {});
        next[prefix] = Boolean(started);
        saveJSON(warmupKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "warmup",
          patch: { [prefix]: Boolean(started) },
        });
      }
    }
    ["en", "jp"].forEach((prefix) => {
      if (savedWarmup[prefix]) setWarmupState(prefix, true, false);
      const startBtn = document.getElementById(`${prefix}-start-blind`);
      const backBtn = document.getElementById(`${prefix}-back-warmup`);
      if (startBtn) startBtn.addEventListener("click", () => setWarmupState(prefix, true, true));
      if (backBtn) backBtn.addEventListener("click", () => setWarmupState(prefix, false, true));
    });

    // Real-history-driven spaced review queue
    let todayStudyDataCache;
    function loadTodayStudyData() {
      if (todayStudyDataCache !== undefined) return todayStudyDataCache;
      const el = document.getElementById("today-study-data");
      if (!el) {
        todayStudyDataCache = null;
        return null;
      }
      try {
        todayStudyDataCache = JSON.parse(el.textContent || "{}");
      } catch (_) {
        todayStudyDataCache = null;
      }
      return todayStudyDataCache;
    }
    function upsertStudyHistory(entry, persistCloud = true) {
      const list = loadJSON(historyKey, []);
      const arr = Array.isArray(list) ? list : [];
      const idx = arr.findIndex((item) => item && item.id === entry.id);
      let savedEntry;
      if (idx >= 0) {
        savedEntry = { ...arr[idx], ...entry };
        arr[idx] = savedEntry;
      } else {
        savedEntry = { ...entry };
        arr.push(savedEntry);
      }
      saveJSON(historyKey, arr);
      if (persistCloud && savedEntry && savedEntry.id && savedEntry.completed_date) {
        syncToCloud({ action: "upsert_card", card: savedEntry });
      }
    }
    let reviewArchivedExpanded = false;
    let cloudHasMoreArchived = false;
    let cloudArchivedTotal = 0;
    let loadingAllArchived = false;

    function mergeHistoryLists(localList, incomingList) {
      const histMap = new Map();
      (Array.isArray(localList) ? localList : []).forEach((it) => { if (it && it.id) histMap.set(it.id, it); });
      (Array.isArray(incomingList) ? incomingList : []).forEach((it) => {
        if (!it || !it.id) return;
        const prev = histMap.get(it.id);
        if (!prev || (!prev.archived && (it.archived || (it.passed_count || 0) >= (prev.passed_count || 0)))) {
          histMap.set(it.id, it);
        }
      });
      return Array.from(histMap.values());
    }

    function mergeCloudHistoryList(cloudHist, localHistOpt) {
      const localHist = Array.isArray(localHistOpt) ? localHistOpt : loadJSON(historyKey, []);
      const mergedList = mergeHistoryLists(localHist, cloudHist);
      saveJSON(historyKey, mergedList);
      return mergedList;
    }

    function renderReviewQueue() {
      const listEl = document.getElementById("review-queue-list");
      const emptyEl = document.getElementById("review-empty-state");
      const pillEl = document.getElementById("review-count-pill");
      const badgeEl = document.getElementById("review-nav-badge");
      const teaserEl = document.getElementById("today-review-text");
      const histListEl = document.getElementById("review-history-list");
      const histCountEl = document.getElementById("review-history-count");

      const raw = loadJSON(historyKey, []);
      const history = Array.isArray(raw) ? raw.filter((x) => x && x.id && x.completed_date) : [];
      const due = history.filter((x) => !x.archived && x.next_review_date && x.next_review_date <= RUN_DATE);
      const localArchivedCount = history.filter((x) => x.archived).length;
      const effectiveArchivedTotal = Math.max(localArchivedCount, cloudArchivedTotal);
      const hiddenArchivedGap = Math.max(0, effectiveArchivedTotal - localArchivedCount);
      const effectiveTotalCount = history.length + hiddenArchivedGap;

      if (pillEl) pillEl.textContent = `${due.length} 题待复习`;
      if (badgeEl) {
        badgeEl.textContent = String(due.length);
        badgeEl.hidden = due.length === 0;
      }
      const teaserCard = document.getElementById("today-review-summary");
      if (teaserCard) teaserCard.classList.toggle("has-due", due.length > 0);
      if (teaserEl) {
        teaserEl.textContent = due.length
          ? `今日有 ${due.length} 条到期回译任务等你验收。`
          : "今日暂无待复习内容，完成任意句子输出后将自动排入明日复习。";
      }
      if (emptyEl) emptyEl.hidden = due.length > 0;
      if (histCountEl) histCountEl.textContent = String(effectiveTotalCount);

      if (listEl) {
        const preservedDrafts = new Map();
        listEl.querySelectorAll(".review-card[data-review-id]").forEach((existingCard) => {
          const boxEl = existingCard.querySelector("textarea.draft-box");
          if (boxEl && existingCard.dataset.reviewId) {
            preservedDrafts.set(existingCard.dataset.reviewId, boxEl.value);
          }
        });
        listEl.innerHTML = "";
        const listFrag = document.createDocumentFragment();
        due.forEach((item) => {
          const card = document.createElement("div");
          card.className = "review-card";
          card.dataset.reviewId = item.id;

          const meta = document.createElement("p");
          meta.className = "meta-line";
          meta.textContent = `${item.kind === "jp" ? "中译日回译" : "中译英回译"} · 学于 ${item.completed_date} · 第 ${(item.passed_count || 0) + 1} 轮`;

          const promptWrap = document.createElement("div");
          promptWrap.className = "prompt-stage";
          const prompt = document.createElement("p");
          prompt.className = "prompt-cn";
          prompt.textContent = item.prompt || "";
          promptWrap.appendChild(prompt);

          const box = document.createElement("textarea");
          box.className = "draft-box";
          box.rows = 3;
          if (item.kind === "jp") box.lang = "ja";
          box.placeholder = "合书盲写回译（写完展开参考核对）...";
          if (preservedDrafts.has(item.id)) {
            box.value = preservedDrafts.get(item.id);
          }

          const details = document.createElement("details");
          details.className = "reveal-box";
          const summary = document.createElement("summary");
          summary.textContent = "核对参考答案与当时草稿";
          const refP = document.createElement("p");
          refP.className = "ref-text";
          if (item.kind === "jp") refP.lang = "ja";
          refP.textContent = item.reference || "";
          details.appendChild(summary);
          details.appendChild(refP);
          if (item.hint_note) {
            const noteP = document.createElement("p");
            noteP.className = "muted-note";
            noteP.textContent = item.hint_note;
            details.appendChild(noteP);
          }
          if (item.user_draft) {
            const draftP = document.createElement("p");
            draftP.className = "muted-note";
            if (item.kind === "jp") draftP.lang = "ja";
            draftP.textContent = `上次作答：${item.user_draft}`;
            details.appendChild(draftP);
          }

          const gradeWrap = document.createElement("div");
          gradeWrap.className = "grade-result";
          gradeWrap.hidden = true;

          const actions = document.createElement("div");
          actions.className = "action-row";
          const gradeBtn = document.createElement("button");
          gradeBtn.type = "button";
          gradeBtn.className = "copy-btn";
          gradeBtn.textContent = "AI 拆骨批改";
          gradeBtn.addEventListener("click", async () => {
            const draft = (box.value || "").trim();
            if (!draft) {
              box.focus();
              return;
            }
            const origLabel = gradeBtn.textContent;
            gradeBtn.disabled = true;
            gradeBtn.textContent = "批改中...";
            const gMode = item.kind === "jp" ? "jp" : "en";
            const isEssayCard =
              gMode === "en" &&
              (item.writing_mode === "essay" || String(item.id || "").startsWith("en_essay_"));
            try {
              const payload = {
                mode: gMode,
                prompt_cn: item.prompt || "",
                user_draft: draft,
                reference: item.reference || "",
                is_retest: isEssayCard,
              };
              if (gMode === "jp") {
                payload.japanese_week = Number(item.japanese_week || JAPANESE_WEEK);
                payload.japanese_level = String(item.japanese_level || JAPANESE_LEVEL);
              }
              if (isEssayCard) {
                payload.writing_mode = "essay";
                payload.task_type =
                  item.task_type ||
                  (/write an email/i.test(String(item.prompt || ""))
                    ? "write_email"
                    : "academic_discussion");
                payload.scenario_text = item.scenario_text || item.prompt || "";
              }
              const resp = await callGeminiGrade(payload);
              renderGradeResult(gradeWrap, resp.result, gMode, {
                model: resp.model,
                userDraft: draft,
                japaneseWeek: payload.japanese_week,
                japaneseLevel: payload.japanese_level,
              });
            } catch (err) {
              renderGradeError(gradeWrap, err?.message || "批改请求失败");
            } finally {
              gradeBtn.disabled = false;
              gradeBtn.textContent = origLabel;
            }
          });

          const passBtn = document.createElement("button");
          passBtn.type = "button";
          passBtn.className = "tool-toggle";
          passBtn.textContent = "零报错通过 ✓";
          passBtn.addEventListener("click", () => {
            const intervals = [1, 3, 7, 14, 30];
            const nextCount = (item.passed_count || 0) + 1;
            const graduated = nextCount >= intervals.length;
            const days = intervals[Math.min(nextCount, intervals.length - 1)];
            upsertStudyHistory({
              id: item.id,
              passed_count: nextCount,
              archived: graduated,
              interval_days: days,
              next_review_date: graduated ? "" : addDays(RUN_DATE, days),
            });
            renderReviewQueue();
          });

          const retryBtn = document.createElement("button");
          retryBtn.type = "button";
          retryBtn.className = "tool-toggle";
          retryBtn.textContent = "没想起，明天再练";
          retryBtn.addEventListener("click", () => {
            upsertStudyHistory({
              id: item.id,
              passed_count: 0,
              interval_days: 1,
              next_review_date: addDays(RUN_DATE, 1),
            });
            renderReviewQueue();
          });

          actions.appendChild(gradeBtn);
          actions.appendChild(passBtn);
          actions.appendChild(retryBtn);

          card.appendChild(meta);
          card.appendChild(promptWrap);
          card.appendChild(box);
          card.appendChild(actions);
          card.appendChild(gradeWrap);
          card.appendChild(details);
          listFrag.appendChild(card);
        });
        listEl.appendChild(listFrag);
      }

      if (histListEl) {
        histListEl.innerHTML = "";
        if (!history.length && !cloudHasMoreArchived) {
          const p = document.createElement("p");
          p.className = "muted-note";
          p.textContent = "暂无已收录的复习卡片。";
          histListEl.appendChild(p);
        } else {
          const histFrag = document.createDocumentFragment();
          const ARCHIVE_FOLD_LIMIT = 20;
          let archivedShown = 0;
          let archivedSkipped = 0;
          history.slice().reverse().forEach((item) => {
            if (item.archived && !reviewArchivedExpanded && archivedShown >= ARCHIVE_FOLD_LIMIT) {
              archivedSkipped += 1;
              return;
            }
            if (item.archived) archivedShown += 1;
            const row = document.createElement("div");
            row.className = "review-history-row";
            const statusText = item.archived
              ? "已掌握毕业 ✓"
              : `下次复习：${item.next_review_date || "待定"}`;
            row.textContent = `[${item.completed_date}] ${item.kind === "jp" ? "日语" : "英语"}：${item.prompt}（${statusText}）`;
            histFrag.appendChild(row);
          });
          if (!reviewArchivedExpanded && (archivedSkipped > 0 || cloudHasMoreArchived)) {
            const expandBtn = document.createElement("button");
            expandBtn.type = "button";
            expandBtn.className = "tool-toggle";
            expandBtn.id = "expand-archived-btn";
            expandBtn.textContent = loadingAllArchived
              ? "加载全部归档中..."
              : `展开全部归档记录（共 ${effectiveArchivedTotal} 条）`;
            expandBtn.disabled = loadingAllArchived;
            expandBtn.addEventListener("click", async () => {
              if (cloudHasMoreArchived && cloudEnabled) {
                if (loadingAllArchived) return;
                loadingAllArchived = true;
                expandBtn.disabled = true;
                expandBtn.textContent = "加载全部归档中...";
                try {
                  const resp = await fetch(`/api/sync?date=${encodeURIComponent(RUN_DATE)}&include_archived=1`, {
                    cache: "no-store",
                  });
                  const fullData = await resp.json().catch(() => ({}));
                  if (resp.ok && fullData?.ok && Array.isArray(fullData.history)) {
                    mergeCloudHistoryList(fullData.history);
                    cloudHasMoreArchived = Boolean(fullData.has_more_archived);
                    if (fullData.archived_total !== undefined) {
                      cloudArchivedTotal = Number(fullData.archived_total || 0);
                    }
                  }
                } catch (_) {}
                loadingAllArchived = false;
              }
              reviewArchivedExpanded = true;
              renderReviewQueue();
            });
            histFrag.appendChild(expandBtn);
          }
          histListEl.appendChild(histFrag);
        }
      }
    }

    const completeEnBtn = document.getElementById("complete-en-output");
    if (completeEnBtn) {
      completeEnBtn.addEventListener("click", () => {
        const draftBox = document.getElementById("en-draft-box");
        const statusEl = document.getElementById("en-output-status");
        const draft = (draftBox?.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先试写英文草稿，再加入明日复习队列。";
          if (draftBox) draftBox.focus();
          return;
        }
        const data = loadTodayStudyData();
        const en = data?.en_translation || {};
        upsertStudyHistory({
          id: `en_${RUN_DATE}`,
          kind: "en",
          source_date: RUN_DATE,
          prompt: en.cn_prompt || (document.getElementById("en-cn-prompt")?.textContent || "").trim(),
          reference: en.reference_en || "",
          hint_note: (en.lego_blocks || []).join(" / "),
          user_draft: draft,
          completed_date: RUN_DATE,
          next_review_date: addDays(RUN_DATE, 1),
          interval_days: 1,
          passed_count: 0,
        });
        markTaskCompleted("en_output");
        renderReviewQueue();
        if (statusEl) statusEl.textContent = "已加入明日复习队列 ✓";
      });
    }

    const completeJpBtn = document.getElementById("complete-jp-output");
    if (completeJpBtn) {
      completeJpBtn.addEventListener("click", () => {
        const statusEl = document.getElementById("jp-output-status");
        const data = loadTodayStudyData();
        const jpList = Array.isArray(data?.jp_translation) ? data.jp_translation : [];
        const boxes = jpList.map((_, i) => document.querySelector(`[data-draft-key="today_jp_${i}"]`));
        const drafts = boxes.map((el) => (el?.value || "").trim());
        if (!drafts.some(Boolean)) {
          if (statusEl) statusEl.textContent = "请先完成日语造句再提交";
          if (boxes[0]) boxes[0].focus();
          return;
        }
        const entriesToSave = [];
        jpList.forEach((item, i) => {
          if (!drafts[i]) return;
          entriesToSave.push({
            id: `jp_${RUN_DATE}_${i}`,
            kind: "jp",
            source_date: RUN_DATE,
            prompt: item.cn_prompt || "",
            reference: `${item.polite_jp || ""}${item.polite_kana ? "（" + item.polite_kana + "）" : ""}`,
            hint_note: item.particle_breakdown_cn || "",
            user_draft: drafts[i],
            japanese_week: JAPANESE_WEEK,
            japanese_level: JAPANESE_LEVEL,
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, 1),
            interval_days: 1,
            passed_count: 0,
          });
        });
        if (entriesToSave.length) {
          const rawHist = loadJSON(historyKey, []);
          const arr = Array.isArray(rawHist) ? rawHist : [];
          entriesToSave.forEach((entry) => {
            const idx = arr.findIndex((it) => it && it.id === entry.id);
            if (idx >= 0) {
              arr[idx] = { ...arr[idx], ...entry };
            } else {
              arr.push({ ...entry });
            }
          });
          saveJSON(historyKey, arr);
          syncToCloud({ action: "bulk_import", history: entriesToSave });
        }
        const filled = drafts.filter(Boolean).length;
        if (jpList.length > 0 && drafts.every(Boolean)) {
          markTaskCompleted("jp_output");
          if (statusEl) statusEl.textContent = "已加入明日复习队列 ✓";
        } else {
          const firstEmpty = boxes.find((el, i) => !drafts[i] && el);
          if (statusEl) {
            statusEl.textContent = `已保存 ${filled}/${jpList.length} 句到明日复习；写完剩余 ${jpList.length - filled} 句后自动打卡「中译日助词造句」`;
          }
          if (firstEmpty) firstEmpty.focus();
        }
        renderReviewQueue();
        renderTaskSubProgress();
      });
    }

