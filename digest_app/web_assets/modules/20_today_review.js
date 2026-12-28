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
    let reviewArchivedExpanded = false;
    let cloudHasMoreArchived = false;
    let cloudArchivedTotal = 0;
    let loadingAllArchived = false;
    let activeReviewFilter = "all";
    const reviewUnsavedDrafts = new Map();
    const ATOMIC_SUB_KIND_LABELS = {
      en_cw: "补全单词",
      en_builder: "英语连词",
      en_quote: "阅读定位句",
      jp_vocab: "日语词汇",
      jp_cloze: "日语助词",
      jp_builder: "日语拼句",
      jp_drill: "日语变形",
      jp_quote: "听力/读解定位句",
    };
    function getEffectiveCardType(item) {
      if (window.__SYNC_MERGE__?.resolveCardType) {
        return window.__SYNC_MERGE__.resolveCardType(item);
      }
      return item?.card_type === "atomic" ? "atomic" : "writing";
    }
    function getEffectiveSubKind(item) {
      if (window.__SYNC_MERGE__?.resolveCardSubKind) {
        return window.__SYNC_MERGE__.resolveCardSubKind(item);
      }
      if (item?.sub_kind) return String(item.sub_kind);
      if (item?.kind === "jp") return "jp_translation";
      return item?.writing_mode === "essay" || String(item?.id || "").startsWith("en_essay_")
        ? "en_essay"
        : "en_translation";
    }
    function syncQuoteBookmarkButtons(historyOpt) {
      const btns = Array.from(document.querySelectorAll(".quote-bookmark-btn[data-quote-id]"));
      if (!btns.length) return;
      const list = Array.isArray(historyOpt) ? historyOpt : loadJSON(historyKey, []);
      const ids = new Set((Array.isArray(list) ? list : []).filter((x) => x && x.id).map((x) => x.id));
      btns.forEach((btn) => {
        const subKind = btn.dataset.quoteSubKind || "en_quote";
        const qId = `${subKind}_${RUN_DATE}_${btn.dataset.quoteId}`;
        const saved = ids.has(qId);
        btn.classList.toggle("is-saved", saved);
        btn.textContent = saved ? "已加入复习 ✓" : "+ 收藏定位句到复习";
      });
    }
    const reviewFilterBar = document.getElementById("review-filter-bar");
    if (reviewFilterBar) {
      reviewFilterBar.querySelectorAll("[data-review-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeReviewFilter = btn.dataset.reviewFilter || "all";
          renderReviewQueue();
        });
      });
    }

    function mergeHistoryLists(localList, incomingList) {
      if (window.__SYNC_MERGE__?.mergeReviewCardLists) {
        return window.__SYNC_MERGE__.mergeReviewCardLists(localList, incomingList);
      }
      const histMap = new Map();
      (Array.isArray(localList) ? localList : []).forEach((it) => { if (it && it.id) histMap.set(it.id, it); });
      (Array.isArray(incomingList) ? incomingList : []).forEach((it) => {
        if (!it || !it.id) return;
        const prev = histMap.get(it.id);
        const prevReps = Math.max(Number(prev?.fsrs_reps || 0), Number(prev?.passed_count || 0));
        const nextReps = Math.max(Number(it.fsrs_reps || 0), Number(it.passed_count || 0));
        if (!prev || nextReps > prevReps || (nextReps === prevReps && (it.archived || !prev.archived))) {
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

    function splitJpReferenceKana(referenceText, explicitKana = "") {
      const rawRef = String(referenceText || "").trim();
      const rawKana = String(explicitKana || "").trim();
      if (rawKana) {
        return { jp: rawRef, kana: rawKana };
      }
      const m = rawRef.match(/^(.*?)[（(]([\u3040-\u30ff\u3000\s、。！？ー・]+)[）)]\s*$/);
      if (m && m[1].trim() && m[2].trim()) {
        return { jp: m[1].trim(), kana: m[2].trim() };
      }
      return { jp: rawRef, kana: "" };
    }

    function appendReviewReference(container, item) {
      const refP = document.createElement("p");
      refP.className = "ref-text";
      if (item.kind === "jp") {
        refP.lang = "ja";
        const { jp, kana } = splitJpReferenceKana(item.reference, item.reference_kana);
        refP.textContent = jp;
        container.appendChild(refP);
        if (kana) {
          const toggleBtn = document.createElement("button");
          toggleBtn.type = "button";
          toggleBtn.className = "tool-toggle review-kana-toggle";
          toggleBtn.setAttribute("aria-expanded", "false");
          toggleBtn.textContent = "显示假名读音";
          const kanaP = document.createElement("p");
          kanaP.className = "muted-note review-kana-text";
          kanaP.lang = "ja";
          kanaP.hidden = true;
          kanaP.textContent = kana;
          toggleBtn.addEventListener("click", () => {
            const show = kanaP.hidden;
            kanaP.hidden = !show;
            toggleBtn.setAttribute("aria-expanded", show ? "true" : "false");
            toggleBtn.textContent = show ? "隐藏假名读音" : "显示假名读音";
          });
          container.appendChild(toggleBtn);
          container.appendChild(kanaP);
        }
        return;
      }
      refP.textContent = item.reference || "";
      container.appendChild(refP);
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
      const writingDue = due.filter((x) => getEffectiveCardType(x) === "writing");
      const enAtomicDue = due.filter((x) => getEffectiveCardType(x) === "atomic" && x.kind !== "jp");
      const jpAtomicDue = due.filter((x) => getEffectiveCardType(x) === "atomic" && x.kind === "jp");
      const filteredDue = activeReviewFilter === "writing"
        ? writingDue
        : activeReviewFilter === "en_atomic"
          ? enAtomicDue
          : activeReviewFilter === "jp_atomic"
            ? jpAtomicDue
            : due;
      const localArchivedCount = history.filter((x) => x.archived).length;
      const effectiveArchivedTotal = Math.max(localArchivedCount, cloudArchivedTotal);
      const hiddenArchivedGap = Math.max(0, effectiveArchivedTotal - localArchivedCount);
      const effectiveTotalCount = history.length + hiddenArchivedGap;

      const filterCounts = {
        all: due.length,
        writing: writingDue.length,
        en_atomic: enAtomicDue.length,
        jp_atomic: jpAtomicDue.length,
      };
      const filterLabels = {
        all: `全部 (${filterCounts.all})`,
        writing: `写作·造句 (${filterCounts.writing})`,
        en_atomic: `英语错题 (${filterCounts.en_atomic})`,
        jp_atomic: `日语错题 (${filterCounts.jp_atomic})`,
      };
      const fBar = document.getElementById("review-filter-bar");
      if (fBar) {
        fBar.querySelectorAll("[data-review-filter]").forEach((btn) => {
          const fk = btn.dataset.reviewFilter || "all";
          const on = fk === activeReviewFilter;
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-selected", on ? "true" : "false");
          if (filterLabels[fk]) btn.textContent = filterLabels[fk];
        });
      }

      if (pillEl) pillEl.textContent = `${due.length} 题待复习`;
      if (badgeEl) {
        badgeEl.textContent = String(due.length);
        badgeEl.hidden = due.length === 0;
      }
      const teaserCard = document.getElementById("today-review-summary");
      if (teaserCard) teaserCard.classList.toggle("has-due", due.length > 0);
      if (teaserEl) {
        if (due.length) {
          const parts = [];
          if (writingDue.length) parts.push(`写作·造句 ${writingDue.length}`);
          if (enAtomicDue.length) parts.push(`英语错题 ${enAtomicDue.length}`);
          if (jpAtomicDue.length) parts.push(`日语错题 ${jpAtomicDue.length}`);
          teaserEl.textContent = `今日待复习 ${due.length} 题（${parts.join(" · ")}）`;
        } else {
          teaserEl.textContent = "今日暂无待复习内容，可在句子自查或 AI 批改后按需加入复习，错题也会自动收录。";
        }
      }
      if (emptyEl) emptyEl.hidden = filteredDue.length > 0;
      if (histCountEl) histCountEl.textContent = String(effectiveTotalCount);
      syncQuoteBookmarkButtons(history);

      if (listEl) {
        listEl.querySelectorAll(".review-card[data-review-id]").forEach((existingCard) => {
          const boxEl = existingCard.querySelector("textarea.draft-box");
          if (boxEl && existingCard.dataset.reviewId) {
            reviewUnsavedDrafts.set(existingCard.dataset.reviewId, boxEl.value);
          }
        });
        listEl.innerHTML = "";
        const listFrag = document.createDocumentFragment();
        filteredDue.forEach((item) => {
          const isAtomic = getEffectiveCardType(item) === "atomic";
          const subKind = getEffectiveSubKind(item);
          const card = document.createElement("div");
          card.className = isAtomic ? "review-card review-card--atomic" : "review-card";
          card.dataset.reviewId = item.id;
          card.dataset.cardType = isAtomic ? "atomic" : "writing";
          card.dataset.subKind = subKind;

          const fsrsApi = window.__SYNC_MERGE__;
          const fsrsState = fsrsApi?.initFsrsState
            ? fsrsApi.initFsrsState(item)
            : {
                fsrs_stability: Number(item.fsrs_stability || 0),
                fsrs_difficulty: Number(item.fsrs_difficulty || 0),
                fsrs_reps: Number(item.fsrs_reps || item.passed_count || 0),
                fsrs_lapses: Number(item.fsrs_lapses || 0),
                is_new: !(Number(item.fsrs_reps || 0) > 0 || Number(item.fsrs_stability || 0) > 0 || Number(item.passed_count || 0) > 0),
              };
          const stabLabel = fsrsState.is_new
            ? "新卡"
            : `稳定度 ${fsrsState.fsrs_stability >= 10 ? Math.round(fsrsState.fsrs_stability) : fsrsState.fsrs_stability.toFixed(1)} 天`;
          const lapseLabel = fsrsState.fsrs_lapses > 0 ? ` · 遗忘 ${fsrsState.fsrs_lapses} 次` : "";

          const preview = fsrsApi?.previewFsrsIntervals
            ? fsrsApi.previewFsrsIntervals(item, RUN_DATE)
            : {
                1: { interval_days: 1, graduated: false },
                2: { interval_days: 1, graduated: false },
                3: { interval_days: 3, graduated: false },
                4: { interval_days: 7, graduated: false },
              };

          const buildRatingBar = (getDraftValue) => {
            const bar = document.createElement("div");
            bar.className = "fsrs-rating-bar";
            const btns = [];
            const ratingSpecs = [
              { rating: 1, label: "忘了 Again", cls: "fsrs-again" },
              { rating: 2, label: "吃力 Hard", cls: "fsrs-hard" },
              { rating: 3, label: "记住了 Good", cls: "fsrs-good" },
              { rating: 4, label: "秒答 Easy", cls: "fsrs-easy" },
            ];
            ratingSpecs.forEach(({ rating, label, cls }) => {
              const step = preview[rating] || { interval_days: 1, graduated: false };
              const btn = document.createElement("button");
              btn.type = "button";
              btn.className = `tool-toggle fsrs-btn ${cls}`;
              btn.dataset.fsrsRating = String(rating);
              const lblSpan = document.createElement("span");
              lblSpan.className = "fsrs-label";
              lblSpan.textContent = label;
              const ivlSpan = document.createElement("small");
              ivlSpan.className = "fsrs-interval";
              ivlSpan.textContent = `(${step.interval_days}天)`;
              btn.appendChild(lblSpan);
              btn.appendChild(ivlSpan);
              btn.addEventListener("click", () => {
                const latestDraft = getDraftValue ? String(getDraftValue() || "").trim() : "";
                const baseCard = latestDraft ? { ...item, user_draft: latestDraft } : item;
                const updated = fsrsApi?.scheduleFsrsCard
                  ? fsrsApi.scheduleFsrsCard(baseCard, rating, RUN_DATE)
                  : {
                      ...baseCard,
                      passed_count: rating === 1 ? 0 : (item.passed_count || 0) + 1,
                      fsrs_reps: (fsrsState.fsrs_reps || 0) + 1,
                      fsrs_lapses: (fsrsState.fsrs_lapses || 0) + (rating === 1 ? 1 : 0),
                      last_review_date: RUN_DATE,
                      interval_days: step.interval_days,
                      archived: false,
                      next_review_date: addDays(RUN_DATE, step.interval_days),
                      updated_at: nextCardUpdatedAt(item.updated_at),
                    };
                reviewUnsavedDrafts.delete(item.id);
                upsertStudyHistory(updated);
                renderReviewQueue();
              });
              btns.push(btn);
              bar.appendChild(btn);
            });
            return { bar, btns };
          };

          const archiveBtn = document.createElement("button");
          archiveBtn.type = "button";
          archiveBtn.className = "tool-toggle";
          archiveBtn.textContent = "归档";
          archiveBtn.addEventListener("click", () => {
            const archivedCard = fsrsApi?.archiveReviewCard
              ? fsrsApi.archiveReviewCard(item, RUN_DATE)
              : { ...item, archived: true, next_review_date: "", updated_at: nextCardUpdatedAt(item.updated_at) };
            reviewUnsavedDrafts.delete(item.id);
            upsertStudyHistory(archivedCard);
            renderReviewQueue();
          });

          if (isAtomic) {
            const head = document.createElement("div");
            head.className = "atomic-card-head";
            const badge = document.createElement("span");
            badge.className = item.kind === "jp" ? "atomic-badge is-jp" : "atomic-badge";
            badge.textContent = ATOMIC_SUB_KIND_LABELS[subKind] || (item.kind === "jp" ? "日语错题" : "英语错题");
            const stabTag = document.createElement("span");
            stabTag.className = "badge-tag";
            stabTag.textContent = `${stabLabel}${lapseLabel}`;
            head.appendChild(badge);
            head.appendChild(stabTag);

            const promptWrap = document.createElement("div");
            promptWrap.className = "prompt-stage";
            const promptP = document.createElement("p");
            promptP.className = "atomic-prompt";
            if (item.kind === "jp") promptP.lang = "ja";
            promptP.textContent = item.prompt || "";
            promptWrap.appendChild(promptP);

            const revealRow = document.createElement("div");
            revealRow.className = "action-row";
            const revealBtn = document.createElement("button");
            revealBtn.type = "button";
            revealBtn.className = "copy-btn atomic-reveal-btn";
            revealBtn.textContent = "查看答案与解析";
            revealRow.appendChild(revealBtn);

            const answerBox = document.createElement("div");
            answerBox.className = "atomic-answer-box";
            answerBox.hidden = true;
            appendReviewReference(answerBox, item);
            if (item.hint_note) {
              const noteP = document.createElement("p");
              noteP.className = "muted-note";
              noteP.textContent = item.hint_note;
              answerBox.appendChild(noteP);
            }
            const { bar: atomicRatingBar } = buildRatingBar(null);
            const atomicActions = document.createElement("div");
            atomicActions.className = "action-row";
            atomicActions.appendChild(archiveBtn);
            answerBox.appendChild(atomicRatingBar);
            answerBox.appendChild(atomicActions);

            revealBtn.addEventListener("click", () => {
              const show = answerBox.hidden;
              answerBox.hidden = !show;
              revealBtn.textContent = show ? "收起答案与解析" : "查看答案与解析";
            });

            card.appendChild(head);
            card.appendChild(promptWrap);
            card.appendChild(revealRow);
            card.appendChild(answerBox);
            listFrag.appendChild(card);
            return;
          }

          const meta = document.createElement("p");
          meta.className = "meta-line";
          meta.textContent = `${item.kind === "jp" ? "中译日回译" : "中译英回译"} · 学于 ${item.completed_date} · 第 ${fsrsState.fsrs_reps + 1} 轮 · ${stabLabel}${lapseLabel}`;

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
          if (reviewUnsavedDrafts.has(item.id)) {
            box.value = reviewUnsavedDrafts.get(item.id);
          }
          box.addEventListener("input", () => {
            reviewUnsavedDrafts.set(item.id, box.value);
          });

          const details = document.createElement("details");
          details.className = "reveal-box";
          const summary = document.createElement("summary");
          summary.textContent = "核对参考答案与当时草稿";
          details.appendChild(summary);
          appendReviewReference(details, item);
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

          const recHint = document.createElement("p");
          recHint.className = "fsrs-rec-hint";
          recHint.hidden = true;

          const { bar: ratingBar, btns: ratingBtns } = buildRatingBar(() => box.value);

          const actions = document.createElement("div");
          actions.className = "action-row";
          const gradeBtn = document.createElement("button");
          gradeBtn.type = "button";
          gradeBtn.className = "copy-btn";
          gradeBtn.textContent = "AI 批改";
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
              const resBugs = Array.isArray(resp.result?.bugs) ? resp.result.bugs : [];
              const isZeroBug = Boolean(resp.result?.is_zero_bug) && resBugs.length === 0;
              const recSet = isZeroBug ? new Set(["3", "4"]) : new Set(["1", "2"]);
              ratingBtns.forEach((b) => {
                b.classList.toggle("is-recommended", recSet.has(b.dataset.fsrsRating));
              });
              recHint.hidden = false;
              recHint.textContent = isZeroBug
                ? "AI 判定零硬伤：推荐点「记住了 Good / 秒答 Easy」（可自由选择任意档位）"
                : "AI 拆出硬伤：推荐点「忘了 Again / 吃力 Hard」（可自由选择任意档位）";
            } catch (err) {
              renderGradeError(gradeWrap, err?.message || "批改请求失败");
            } finally {
              gradeBtn.disabled = false;
              gradeBtn.textContent = origLabel;
            }
          });

          actions.appendChild(gradeBtn);
          actions.appendChild(archiveBtn);

          card.appendChild(meta);
          card.appendChild(promptWrap);
          card.appendChild(box);
          card.appendChild(actions);
          card.appendChild(recHint);
          card.appendChild(ratingBar);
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
            const fsrsApi = window.__SYNC_MERGE__;
            const st = fsrsApi?.initFsrsState
              ? fsrsApi.initFsrsState(item)
              : { fsrs_stability: Number(item.fsrs_stability || 0), fsrs_reps: Number(item.fsrs_reps || item.passed_count || 0), is_new: !(Number(item.fsrs_stability || 0) > 0) };
            const stabPart = st.is_new ? "新卡" : `稳定度 ${st.fsrs_stability >= 10 ? Math.round(st.fsrs_stability) : st.fsrs_stability.toFixed(1)} 天`;
            const statusText = item.archived
              ? `已掌握归档 ✓ · ${stabPart}`
              : `下次复习：${item.next_review_date || "待定"} · 第 ${st.fsrs_reps + 1} 轮 · ${stabPart}`;
            const textSpan = document.createElement("span");
            textSpan.className = "review-history-text";
            textSpan.textContent = `[${item.completed_date}] ${item.kind === "jp" ? "日语" : "英语"}：${item.prompt}（${statusText}）`;
            const toggleBtn = document.createElement("button");
            toggleBtn.type = "button";
            toggleBtn.className = "tool-toggle review-row-action";
            toggleBtn.textContent = item.archived ? "重学" : "归档";
            toggleBtn.addEventListener("click", () => {
              const nextCard = item.archived
                ? (fsrsApi?.relearnReviewCard
                    ? fsrsApi.relearnReviewCard(item, RUN_DATE)
                    : { ...item, archived: false, passed_count: 0, interval_days: 1, next_review_date: RUN_DATE, updated_at: nextCardUpdatedAt(item.updated_at) })
                : (fsrsApi?.archiveReviewCard
                    ? fsrsApi.archiveReviewCard(item, RUN_DATE)
                    : { ...item, archived: true, next_review_date: "", updated_at: nextCardUpdatedAt(item.updated_at) });
              upsertStudyHistory(nextCard);
              renderReviewQueue();
            });
            row.appendChild(textSpan);
            row.appendChild(toggleBtn);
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

    const TRANS_ACTION_LABELS = {
      checkin: "已打卡 ✓",
      review_4d: "已排入 4 天后复习 ✓",
      review_1d: "已排入明日复习 ✓",
    };

    function refreshTranslationDecisionUI() {
      const doneMap = loadJSON(transDoneKey, {}) || {};
      document.querySelectorAll(".trans-decision-row[data-trans-decision-row]").forEach((row) => {
        const key = row.dataset.transDecisionRow || "";
        const chosen = doneMap[key] || "";
        row.querySelectorAll(".trans-decision-btn").forEach((btn) => {
          const active = Boolean(chosen) && btn.dataset.transAction === chosen;
          btn.classList.toggle("active", active);
          btn.classList.toggle("is-selected", active);
          btn.setAttribute("aria-pressed", active ? "true" : "false");
        });
      });
      document.querySelectorAll(".grade-decision-bar[data-grade-decision-key]").forEach((bar) => {
        const key = bar.dataset.gradeDecisionKey || "";
        const chosen = doneMap[key] || "";
        bar.querySelectorAll(".grade-decision-btn").forEach((btn) => {
          const active = Boolean(chosen) && btn.dataset.gradeDecisionAction === chosen;
          btn.classList.toggle("is-selected", active);
          btn.setAttribute("aria-pressed", active ? "true" : "false");
        });
        const statusSpan = bar.querySelector(".grade-decision-status");
        if (statusSpan && chosen && TRANS_ACTION_LABELS[chosen] && !statusSpan.textContent) {
          statusSpan.textContent = TRANS_ACTION_LABELS[chosen];
        }
      });
      if (doneMap.en) {
        const enStatus = document.getElementById("en-output-status");
        if (enStatus && !enStatus.textContent && TRANS_ACTION_LABELS[doneMap.en]) {
          enStatus.textContent = TRANS_ACTION_LABELS[doneMap.en];
        }
      }
      jpDraftBoxes.forEach((_, idx) => {
        const chosen = doneMap[`jp_${idx}`];
        if (!chosen) return;
        const st = document.querySelector(`[data-jp-decision-status="${idx}"]`);
        if (st && !st.textContent && TRANS_ACTION_LABELS[chosen]) {
          st.textContent = TRANS_ACTION_LABELS[chosen];
        }
      });
    }

    function commitTranslationDecision(mode, idx, action, inlineStatusEl = null) {
      if (!TRANS_ACTION_LABELS[action]) return;
      const safeMode = mode === "jp" ? "jp" : "en";
      const safeIdx = Number.isFinite(Number(idx)) ? Number(idx) : 0;
      const key = safeMode === "jp" ? `jp_${safeIdx}` : "en";
      const doneMap = loadJSON(transDoneKey, {}) || {};
      doneMap[key] = action;
      saveJSON(transDoneKey, doneMap);
      syncToCloud({
        action: "daily_patch",
        date: RUN_DATE,
        kind: "trans_done",
        patch: { [key]: action },
      });

      const baseLabel = TRANS_ACTION_LABELS[action];
      const data = loadTodayStudyData();
      if (action === "review_4d" || action === "review_1d") {
        const days = action === "review_4d" ? 4 : 1;
        if (safeMode === "en") {
          const en = data?.en_translation || {};
          const draftBox = document.getElementById("en-draft-box");
          upsertStudyHistory({
            id: `en_${RUN_DATE}`,
            kind: "en",
            card_type: "writing",
            sub_kind: "en_translation",
            source_date: RUN_DATE,
            prompt: en.cn_prompt || (document.getElementById("en-cn-prompt")?.textContent || "").trim(),
            reference: en.reference_en || "",
            hint_note: (en.skeleton_patterns || en.lego_blocks || []).join(" / "),
            user_draft: String(draftBox?.value || "").trim(),
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, days),
            interval_days: days,
            passed_count: 0,
          });
        } else {
          const jpList = Array.isArray(data?.jp_translation) ? data.jp_translation : [];
          const item = jpList[safeIdx] || {};
          const draftBox = document.querySelector(`[data-draft-key="today_jp_${safeIdx}"]`);
          upsertStudyHistory({
            id: `jp_${RUN_DATE}_${safeIdx}`,
            kind: "jp",
            card_type: "writing",
            sub_kind: "jp_translation",
            source_date: RUN_DATE,
            prompt: item.cn_prompt || "",
            reference: String(item.polite_jp || "").trim(),
            reference_kana: String(item.polite_kana || "").trim(),
            hint_note: item.particle_breakdown_cn || "",
            user_draft: String(draftBox?.value || "").trim(),
            japanese_week: JAPANESE_WEEK,
            japanese_level: JAPANESE_LEVEL,
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, days),
            interval_days: days,
            passed_count: 0,
          });
        }
        renderReviewQueue();
      }

      if (safeMode === "en") {
        enWritingSubmittedToday = true;
        const eno = getEnOutputProgress();
        maybeCompleteEnOutput(true);
        const statusEl = document.getElementById("en-output-status");
        const msg = eno.allDone
          ? baseLabel
          : `${baseLabel}；完成本页剩余 ${eno.bTotal - eno.bDone} 道连词成句后自动打卡`;
        if (statusEl) statusEl.textContent = msg;
        if (inlineStatusEl) inlineStatusEl.textContent = msg;
      } else {
        const allJpDone = isJpSentencesSubmittedToday();
        if (allJpDone) {
          jpOutputSubmittedToday = true;
          maybeCompleteJpOutput(true);
        } else {
          renderTaskSubProgress();
        }
        const statusEl = document.querySelector(`[data-jp-decision-status="${safeIdx}"]`);
        const jpo = getJpOutputProgress();
        const msg = !allJpDone
          ? `${baseLabel}（其余句子完成后自动打卡）`
          : (jpo.allDone ? baseLabel : `${baseLabel}；完成 1 轮变形反射后自动打卡`);
        if (statusEl) statusEl.textContent = msg;
        if (inlineStatusEl) inlineStatusEl.textContent = msg;
      }
      refreshTranslationDecisionUI();
    }

    document.querySelectorAll(".trans-decision-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.transMode === "jp" ? "jp" : "en";
        const idx = mode === "jp" ? Number(btn.dataset.transIdx || "0") : 0;
        const action = btn.dataset.transAction || "";
        commitTranslationDecision(mode, idx, action);
      });
    });
    refreshTranslationDecisionUI();

