    const STUDY_SUBTAB_FLOW = {
      english: [
        { subtab: "reading", taskKey: "en_reading", label: "阅读" },
        { subtab: "listen", taskKey: "en_listen", label: "听力" },
        { subtab: "en_output", taskKey: "en_output", label: "写作" },
        { subtab: "speaking", taskKey: "en_speaking", label: "口语" },
      ],
      japanese: [
        { subtab: "jp_read", taskKey: "jp_read", label: "词汇·读解" },
        { subtab: "jp_grammar", taskKey: "jp_grammar", label: "语法·拼句" },
        { subtab: "jp_output", taskKey: "jp_output", label: "变形·造句" },
        { subtab: "jp_listen", taskKey: "jp_listen", label: "听解·辨音" },
      ],
    };
    const LEGACY_TASK_ALIASES = {
      en_reading: ["en_input"],
      en_listen: ["en_input"],
      jp_read: ["jp_input"],
      jp_listen: ["jp_input"],
    };
    function isTaskCheckedEffective(taskObj, taskKey) {
      if (!taskObj || typeof taskObj !== "object" || !taskKey) return false;
      if (taskObj[taskKey] !== undefined) return Boolean(taskObj[taskKey]);
      if (Number(taskObj._reset_at?.[taskKey] || 0) > 0) return false;
      const aliases = LEGACY_TASK_ALIASES[taskKey];
      return Boolean(aliases && aliases.some((oldKey) => Boolean(taskObj[oldKey])));
    }
    function isPastDayAllDone(pastObj, taskKeys) {
      if (!pastObj || typeof pastObj !== "object" || !taskKeys.length) return false;
      if (taskKeys.every((tk) => isTaskCheckedEffective(pastObj, tk))) return true;
      const hasEnApp = Boolean(pastObj.en_vocab);
      const legacyCore = ["en_input", "en_output", "en_speaking", "jp_vocab", "jp_grammar", "jp_input", "jp_output"];
      return hasEnApp && legacyCore.every((k) => Boolean(pastObj[k]));
    }
    const NEXT_ACTION_META = {
      en_reading: {
        title: "英语阅读 + 补全单词",
        desc: "先完成短文阅读与补全单词，进入状态。",
        tab: "english",
        subtab: "reading",
        anchor: "",
        cta: "去阅读 →"
      },
      en_listen: {
        title: "英语听力精练",
        desc: "先盲听今日精听音频并完成听力自测，迅速练出语感。",
        tab: "english",
        subtab: "listen",
        anchor: "",
        cta: "去听力 →"
      },
      en_output: {
        title: "英语连词成句 + 写作输出",
        desc: "完成本页连词成句并提交中译英热身或真题整篇，全部完成后自动打卡。",
        tab: "english",
        subtab: "en_output",
        anchor: "",
        cta: "去写作 →"
      },
      en_speaking: {
        title: "英语口语跟读 / 面试",
        desc: "前往 English → 口语完成跟读复述或模拟面试并录音评测。",
        tab: "english",
        subtab: "speaking",
        anchor: "",
        cta: "去口语 →"
      },
      jp_read: {
        title: "日语词汇·读解",
        desc: "按 JLPT 顺序完成文字词汇与读解热身。",
        tab: "japanese",
        subtab: "jp_read",
        anchor: "",
        cta: "去练词读 →"
      },
      jp_grammar: {
        title: "日语语法·拼句",
        desc: "完成本页拼句与助词填空后自动打卡。",
        tab: "japanese",
        subtab: "jp_grammar",
        anchor: "",
        cta: "去拼句 →"
      },
      jp_output: {
        title: "日语变形·造句",
        desc: "完成本页 1 轮变形反射并提交中译日造句后自动打卡。",
        tab: "japanese",
        subtab: "jp_output",
        anchor: "",
        cta: "去练造句 →"
      },
      jp_listen: {
        title: "日语听解·辨音",
        desc: "完成当日听解（对话或即时应答）及长促音辨音。",
        tab: "japanese",
        subtab: "jp_listen",
        anchor: "",
        cta: "去听解 →"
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
    function getNextActionMeta(key) {
      const base = NEXT_ACTION_META[key];
      if (!base) return null;
      const extSource = loadTodayStudyData()?.external_tasks || EXTERNAL_TASKS_CFG || {};
      if ((key === "en_vocab" || key === "jp_vocab") && extSource[key]) {
        return {
          ...base,
          title: extSource[key].title || base.title,
          desc: extSource[key].desc || base.desc,
        };
      }
      if (key === "en_reading") {
        const p = getEnReadingProgress();
        const parts = [];
        if (p.readTotal > 0) parts.push(`短文阅读 ${p.readTotal} 题`);
        if (p.cwTotal > 0) parts.push(`${p.cwTotal} 空补全单词`);
        return {
          ...base,
          desc: parts.length
            ? `先完成${parts.join("与")}，进入状态。`
            : base.desc,
        };
      }
      if (key === "en_listen") {
        const p = getEnListenProgress();
        const parts = [];
        if (p.listenTotal > 0) parts.push(`盲听精练 ${p.listenTotal} 题`);
        if (p.blankTotal > 0) parts.push(`听写 ${p.blankTotal} 空`);
        return {
          ...base,
          title: base.title,
          desc: parts.length
            ? `完成今日${parts.join("与")}，迅速练出语感。`
            : base.desc,
        };
      }
      if (key === "en_output") {
        const p = getEnOutputProgress();
        return {
          ...base,
          desc: p.bTotal > 0
            ? `完成本页 ${p.bTotal} 道连词成句并提交中译英热身或真题整篇，全部完成后自动打卡。`
            : base.desc,
        };
      }
      if (key === "jp_read") {
        const p = getJpReadProgress();
        const parts = [];
        if (p.vocabTotal > 0) parts.push(`文字词汇 ${p.vocabTotal} 题`);
        if (p.readTotal > 0) parts.push(`读解 ${p.readTotal} 题`);
        return {
          ...base,
          desc: parts.length ? `完成${parts.join("与")}，按 JLPT 顺序热身。` : base.desc,
        };
      }
      if (key === "jp_grammar") {
        const p = getJpGrammarProgress();
        const parts = [];
        if (p.bTotal > 0) parts.push(`拼句 ${p.bTotal} 题`);
        if (p.cTotal > 0) parts.push(`助词 ${p.cTotal} 题`);
        return {
          ...base,
          desc: parts.length ? `完成本页${parts.join("与")}后自动打卡。` : base.desc,
        };
      }
      if (key === "jp_output") {
        const p = getJpOutputProgress();
        return {
          ...base,
          desc: p.total > 0
            ? `完成本页 1 轮变形反射并提交 ${p.total} 句中译日造句后自动打卡。`
            : base.desc,
        };
      }
      if (key === "jp_listen") {
        const p = getJpListenProgress();
        const parts = [];
        if (p.listenTotal > 0) parts.push(`${p.useQr ? "即时应答" : "对话理解"} ${p.listenTotal} 题`);
        if (p.phonTotal > 0) parts.push(`${p.phonTotal} 组长促音辨音`);
        return {
          ...base,
          desc: parts.length ? `完成当日${parts.join("及")}。` : base.desc,
        };
      }
      return base;
    }
    const NEXT_PRIORITY = ["en_reading", "en_listen", "en_output", "en_speaking", "jp_read", "jp_grammar", "jp_output", "jp_listen", "en_vocab", "jp_vocab"];
    let enWritingSubmittedToday = false;
    let jpOutputSubmittedToday = false;
    let jpDrillStatsCache = null;
    function getJpDrillStats() {
      if (!jpDrillStatsCache) {
        const raw = loadJSON(jpDrillKey, { solved: 0, correct: 0, rounds_completed: 0 });
        jpDrillStatsCache = raw && typeof raw === "object" ? raw : { solved: 0, correct: 0, rounds_completed: 0 };
      }
      return jpDrillStatsCache;
    }

    function getEnReadingProgress() {
      const readTotal = enReadCards.length;
      const cwAllInputs = Array.from(document.querySelectorAll(".cw-input"));
      const cwTotal = cwAllInputs.length;
      const readDone = enReadCards.filter((c) => c.dataset.locked === "1").length;
      const cwDone = cwTotal > 0 ? cwAllInputs.filter((inp) => String(inp.value || "").trim().length > 0).length : 0;
      const total = readTotal + cwTotal;
      const allDone =
        total > 0 &&
        readDone === readTotal &&
        (cwTotal === 0 || cwDone === cwTotal);
      return { readDone, readTotal, cwDone, cwTotal, total, allDone };
    }

    function getEnListenProgress() {
      const listenTotal = enListenCards.length;
      const blankTotal = enBlankCards.length;
      const listenDone = enListenCards.filter((c) => c.dataset.locked === "1").length;
      const blankDone = blankTotal > 0 ? enBlankCards.filter((c) => c.dataset.locked === "1").length : 0;
      const total = listenTotal + blankTotal;
      const allDone =
        total > 0 &&
        listenDone === listenTotal &&
        (blankTotal === 0 || blankDone === blankTotal);
      return { listenDone, listenTotal, blankDone, blankTotal, total, allDone };
    }

    function isEnWritingDoneToday() {
      if (enWritingSubmittedToday) return true;
      const doneMap = loadJSON(transDoneKey, {});
      if (doneMap && doneMap.en) return true;
      const raw = loadJSON(historyKey, []);
      if (!Array.isArray(raw)) return false;
      const trId = `en_${RUN_DATE}`;
      const essayId = `en_essay_${RUN_DATE}`;
      return raw.some((item) => item && (item.id === trId || item.id === essayId) && item.completed_date === RUN_DATE);
    }

    function getEnOutputProgress() {
      const bTotal = enBuilderCards.length;
      const bDone = enBuilderCards.filter((c) => c.dataset.locked === "1").length;
      const writingDone = isEnWritingDoneToday();
      const allDone = (bTotal === 0 || bDone === bTotal) && writingDone;
      return { bDone, bTotal, writingDone, allDone };
    }

    function getJpReadProgress() {
      const vocabTotal = jpVocabCards.length;
      const readTotal = jpReadCards.length;
      const vocabDone = jpVocabCards.filter((c) => c.dataset.locked === "1").length;
      const readDone = jpReadCards.filter((c) => c.dataset.locked === "1").length;
      const total = vocabTotal + readTotal;
      const allDone =
        total > 0 &&
        vocabDone === vocabTotal &&
        readDone === readTotal;
      return { vocabDone, vocabTotal, readDone, readTotal, total, allDone };
    }

    function getJpGrammarProgress() {
      const bTotal = jpBuilderCards.length;
      const cTotal = jpClozeCards.length;
      const bDone = jpBuilderCards.filter((c) => c.dataset.locked === "1").length;
      const cDone = jpClozeCards.filter((c) => c.dataset.answeredCorrect === "0" || c.dataset.answeredCorrect === "1").length;
      const total = bTotal + cTotal;
      const allDone = total > 0 && bDone === bTotal && cDone === cTotal;
      return { bDone, bTotal, cDone, cTotal, total, allDone };
    }

    function isJpSentencesSubmittedToday() {
      if (jpOutputSubmittedToday) return true;
      const total = jpDraftBoxes.length;
      if (!total) return true;
      const doneMap = loadJSON(transDoneKey, {}) || {};
      const raw = loadJSON(historyKey, []);
      const ids = new Set(
        (Array.isArray(raw) ? raw : [])
          .filter((it) => it && it.completed_date === RUN_DATE)
          .map((it) => it.id)
      );
      for (let i = 0; i < total; i += 1) {
        if (!doneMap[`jp_${i}`] && !ids.has(`jp_${RUN_DATE}_${i}`)) return false;
      }
      return true;
    }

    function getJpOutputProgress() {
      const total = jpDraftBoxes.length;
      const filled = jpDraftBoxes.filter((b) => String(b.value || "").trim().length > 0).length;
      const drillSaved = getJpDrillStats();
      const roundsCompleted = Number(drillSaved.rounds_completed || 0);
      const hasDrill = Boolean(document.getElementById("jp-conjugation-drill"));
      const submitted = isJpSentencesSubmittedToday();
      const allDone = (hasDrill || total > 0) && (!hasDrill || roundsCompleted >= 1) && (total === 0 || submitted);
      return { filled, total, roundsCompleted, hasDrill, submitted, allDone };
    }

    function getJpListenProgress() {
      const useQr = jpQrCards.length > 0;
      const listenCards = useQr ? jpQrCards : jpDlgCards;
      const listenTotal = listenCards.length;
      const listenDone = listenCards.filter((c) => c.dataset.locked === "1").length;
      const phonTotal = jpPhonCards.length;
      const phonDone = jpPhonCards.filter((c) => c.dataset.locked === "1").length;
      const total = listenTotal + phonTotal;
      const allDone =
        total > 0 &&
        listenDone === listenTotal &&
        phonDone === phonTotal;
      return { listenDone, listenTotal, useQr, phonDone, phonTotal, total, allDone };
    }

    function maybeCompleteEnOutput(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getEnOutputProgress().allDone) {
        markTaskCompleted("en_output");
      }
    }

    function maybeCompleteJpOutput(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getJpOutputProgress().allDone) {
        markTaskCompleted("jp_output");
      }
    }

    function reconcileCompletedTasks() {
      const currentTasks = loadJSON(checkKey, {});
      const checks = [
        ["en_reading", getEnReadingProgress],
        ["en_listen", getEnListenProgress],
        ["en_output", getEnOutputProgress],
        ["jp_read", getJpReadProgress],
        ["jp_grammar", getJpGrammarProgress],
        ["jp_output", getJpOutputProgress],
        ["jp_listen", getJpListenProgress],
      ];
      let reconciled = 0;
      checks.forEach(([key, getProgress]) => {
        if (!dailyCheckByKey.has(key)) return;
        if (isTaskCheckedEffective(currentTasks, key)) return;
        if (Number(currentTasks?._reset_at?.[key] || 0) > 0) return;
        if (Boolean(getProgress()?.allDone)) {
          markTaskCompleted(key);
          reconciled += 1;
        }
      });
      return reconciled;
    }

    function updateSubtabNextCtas(doneMap) {
      const safeDone = doneMap && typeof doneMap === "object" ? doneMap : {};
      document.querySelectorAll(".subtab-next-btn[data-subtab-next-group]").forEach((btn) => {
        const group = btn.dataset.subtabNextGroup;
        const fromSubtab = btn.dataset.subtabNextFrom;
        const flow = STUDY_SUBTAB_FLOW[group];
        if (!Array.isArray(flow) || !flow.length) return;
        const curIdx = flow.findIndex((s) => s.subtab === fromSubtab);
        if (curIdx === -1) {
          const nextUnfinished = flow.find((s) => !safeDone[s.taskKey]);
          if (nextUnfinished) {
            btn.textContent = `前往 ${nextUnfinished.label} →`;
            btn.dataset.targetTab = group;
            btn.dataset.targetSubtab = nextUnfinished.subtab;
            btn.classList.remove("is-primary", "is-module-done");
          } else {
            btn.textContent = "本模块已完成 · 返回今日打卡 →";
            btn.dataset.targetTab = "today";
            btn.dataset.targetSubtab = "";
            btn.classList.add("is-primary", "is-module-done");
          }
          return;
        }
        const curDone = Boolean(safeDone[flow[curIdx].taskKey]);
        let nextUnfinished = null;
        for (let offset = 1; offset < flow.length; offset += 1) {
          const cand = flow[(curIdx + offset) % flow.length];
          if (!safeDone[cand.taskKey]) {
            nextUnfinished = cand;
            break;
          }
        }
        if (curDone && !nextUnfinished) {
          btn.textContent = "本模块已完成 · 返回今日打卡 →";
          btn.dataset.targetTab = "today";
          btn.dataset.targetSubtab = "";
          btn.classList.add("is-primary", "is-module-done");
          return;
        }
        if (curDone && nextUnfinished) {
          btn.textContent = `本页已完成 · 前往 ${nextUnfinished.label} →`;
          btn.dataset.targetTab = group;
          btn.dataset.targetSubtab = nextUnfinished.subtab;
          btn.classList.add("is-primary");
          btn.classList.remove("is-module-done");
          return;
        }
        // Current sub-tab is still in progress -> subtle secondary button to next exam step
        const isLast = curIdx === flow.length - 1;
        const targetItem = isLast ? nextUnfinished : flow[curIdx + 1];
        if (targetItem) {
          btn.textContent = `下一项：${targetItem.label} →`;
          btn.dataset.targetTab = group;
          btn.dataset.targetSubtab = targetItem.subtab;
        } else {
          btn.textContent = "返回今日打卡 →";
          btn.dataset.targetTab = "today";
          btn.dataset.targetSubtab = "";
        }
        btn.classList.remove("is-primary", "is-module-done");
      });
    }

    function renderTaskSubProgress() {
      if (initialHydrating) return;
      const setSubText = (key, text) => {
        const el = taskProgressByKey.get(key);
        if (el) el.textContent = text;
      };
      const enr = getEnReadingProgress();
      const enrParts = [`阅读 ${enr.readDone}/${enr.readTotal}`];
      if (enr.cwTotal > 0) enrParts.push(`补全 ${enr.cwDone}/${enr.cwTotal}`);
      setSubText("en_reading", enrParts.join(" · "));

      const enl = getEnListenProgress();
      const enlParts = [`听力 ${enl.listenDone}/${enl.listenTotal}`];
      if (enl.blankTotal > 0) enlParts.push(`听写 ${enl.blankDone}/${enl.blankTotal}`);
      setSubText("en_listen", enlParts.join(" · "));

      const eno = getEnOutputProgress();
      const enoParts = [];
      if (eno.bTotal > 0) enoParts.push(`连词 ${eno.bDone}/${eno.bTotal}`);
      enoParts.push(`写作 ${eno.writingDone ? 1 : 0}/1`);
      setSubText("en_output", enoParts.join(" · "));

      const spDone = document.querySelectorAll('.en-repeat-playback:not([hidden]), [data-interview-playback]:not([hidden])').length;
      setSubText("en_speaking", spDone > 0 ? `已录 ${spDone} 段` : "跟读 / 面试");

      const jpr = getJpReadProgress();
      const jprParts = [];
      if (jpr.vocabTotal > 0) jprParts.push(`词汇 ${jpr.vocabDone}/${jpr.vocabTotal}`);
      if (jpr.readTotal > 0) jprParts.push(`读解 ${jpr.readDone}/${jpr.readTotal}`);
      setSubText("jp_read", jprParts.join(" · "));

      const jpg = getJpGrammarProgress();
      setSubText("jp_grammar", `拼句 ${jpg.bDone}/${jpg.bTotal} · 助词 ${jpg.cDone}/${jpg.cTotal}`);

      const jpo = getJpOutputProgress();
      setSubText("jp_output", `变形 ${jpo.roundsCompleted}/1 轮 · 造句 ${jpo.filled}/${jpo.total} 句`);

      const jpl = getJpListenProgress();
      const jplParts = [];
      if (jpl.listenTotal > 0) jplParts.push(`${jpl.useQr ? "快反" : "对话"} ${jpl.listenDone}/${jpl.listenTotal}`);
      jplParts.push(`辨音 ${jpl.phonDone}/${jpl.phonTotal}`);
      setSubText("jp_listen", jplParts.join(" · "));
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
      if (typeof syncSidebarTaskDots === "function") syncSidebarTaskDots(doneMap);
      const total = dailyChecks.length;
      const pct = total > 0 ? Math.round((doneCount / total) * 100) : 0;
      const fill = document.getElementById("progress-fill");
      const label = document.getElementById("progress-label");
      if (fill) fill.style.width = `${pct}%`;
      if (label) label.textContent = `今日进度 ${doneCount} / ${total}`;

      const nextTitle = document.getElementById("next-action-title");
      const nextDesc = document.getElementById("next-action-desc");
      const nextBtn = document.getElementById("next-action-btn");
      const nextKey = NEXT_PRIORITY.find((k) => dailyCheckByKey.has(k) && !doneMap[k]);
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
          const meta = getNextActionMeta(nextKey);
          nextTitle.textContent = meta.title;
          nextDesc.textContent = meta.desc;
          if (meta.tab) {
            nextBtn.textContent = meta.cta;
            nextBtn.dataset.jumpTab = meta.tab;
            nextBtn.dataset.jumpSubtab = meta.subtab;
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
          if (dt !== RUN_DATE && isPastDayAllDone(pastObj, taskKeys)) {
            dates.add(dt);
          }
        });
      }
      if (total > 0 && doneCount === total) {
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
      saveJSON(streakKey, { count: streak, dates: sorted.slice(-365) });
      if (syncStreak) {
        syncToCloud({
          action: "set_streak_date",
          date: RUN_DATE,
          completed: total > 0 && doneCount === total,
        });
      }
      const streakEl = document.getElementById("streak-count");
      if (streakEl) streakEl.textContent = `${streak} 天`;
      const streakHintEl = document.getElementById("streak-hint");
      if (streakHintEl) {
        streakHintEl.textContent = total > 0 && doneCount === total
          ? "今日已达标 ✓"
          : `今日还差 ${Math.max(0, total - doneCount)} 项达标`;
      }
      updateSubtabNextCtas(doneMap);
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
      cb.checked = isTaskCheckedEffective(savedTasks, cb.dataset.taskKey);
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
    function pruneEphemeralStorage(keepDays = 45) {
      const cutoff = addDays(RUN_DATE, -keepDays);
      const taskKeys = dailyChecks.map((cb) => cb.dataset.taskKey).filter(Boolean);
      const toRemove = [];
      const streakData = loadJSON(streakKey, { count: 0, dates: [] });
      const dateSet = new Set(Array.isArray(streakData.dates) ? streakData.dates : []);
      let datesChanged = false;
      try {
        for (let i = 0; i < localStorage.length; i += 1) {
          const k = localStorage.key(i) || "";
          const m = k.match(/^db_(tasks|draft|draft_ts|bugs|warmup|quiz|blanks|phon|en_builder|en_cw|en_metrics|jp_builder|jp_cloze|jp_drill|jp_metrics|trans_done)_(\d{4}-\d{2}-\d{2})(?:_.*)?$/);
          if (!m) continue;
          const kind = m[1];
          const dt = m[2];
          if (kind === "tasks") {
            const obj = loadJSON(k, {});
            tasksCacheByDate.set(dt, obj);
            if (isPastDayAllDone(obj, taskKeys) && !dateSet.has(dt)) {
              dateSet.add(dt);
              datesChanged = true;
            }
          }
          if (dt < cutoff) {
            toRemove.push({ key: k, kind, dt });
          }
        }
        if (datesChanged) {
          saveJSON(streakKey, { count: streakData.count || 0, dates: Array.from(dateSet).sort().slice(-365) });
        }
        toRemove.forEach(({ key, kind, dt }) => {
          localStorage.removeItem(key);
          if (kind === "tasks") tasksCacheByDate.delete(dt);
        });
      } catch (_) {}
    }
    pruneEphemeralStorage(45);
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
    function nextCardUpdatedAt(prevUpdatedAt) {
      const prevMs = window.__SYNC_MERGE__?.parseTs
        ? window.__SYNC_MERGE__.parseTs(prevUpdatedAt)
        : (prevUpdatedAt ? Date.parse(prevUpdatedAt) : 0);
      const nextMs = Number.isFinite(prevMs) && prevMs > 0
        ? Math.max(Date.now(), prevMs + 1)
        : Date.now();
      return new Date(nextMs).toISOString();
    }
    function upsertStudyHistory(entry, persistCloud = true) {
      const list = loadJSON(historyKey, []);
      const arr = Array.isArray(list) ? list : [];
      const idx = arr.findIndex((item) => item && item.id === entry.id);
      let savedEntry;
      if (idx >= 0) {
        const prev = arr[idx] || {};
        savedEntry = {
          ...prev,
          ...entry,
          fsrs_stability: entry.fsrs_stability !== undefined ? entry.fsrs_stability : Number(prev.fsrs_stability || 0),
          fsrs_difficulty: entry.fsrs_difficulty !== undefined ? entry.fsrs_difficulty : Number(prev.fsrs_difficulty || 0),
          fsrs_reps: entry.fsrs_reps !== undefined ? entry.fsrs_reps : Number(prev.fsrs_reps || 0),
          fsrs_lapses: entry.fsrs_lapses !== undefined ? entry.fsrs_lapses : Number(prev.fsrs_lapses || 0),
          last_review_date: entry.last_review_date !== undefined ? entry.last_review_date : String(prev.last_review_date || ""),
          updated_at: entry.updated_at || nextCardUpdatedAt(prev.updated_at),
        };
        arr[idx] = savedEntry;
      } else {
        savedEntry = {
          fsrs_stability: 0,
          fsrs_difficulty: 0,
          fsrs_reps: 0,
          fsrs_lapses: 0,
          last_review_date: "",
          ...entry,
          updated_at: entry.updated_at || nextCardUpdatedAt(""),
        };
        arr.push(savedEntry);
      }
      saveJSON(historyKey, arr);
      if (persistCloud && savedEntry && savedEntry.id && savedEntry.completed_date) {
        syncToCloud({ action: "upsert_card", card: savedEntry });
      }
    }
