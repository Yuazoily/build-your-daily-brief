    const _DB_CONFIG = (() => {
      try {
        const el = typeof document !== "undefined" ? document.getElementById("daily-brief-config") : null;
        const parsed = el ? JSON.parse(el.textContent || "{}") : {};
        return parsed && typeof parsed === "object" ? parsed : {};
      } catch (_) {
        return {};
      }
    })();
    const _JP_BANKS = typeof window !== "undefined" && window.__JP_BANKS__ ? window.__JP_BANKS__ : {};
    const RUN_DATE = typeof _DB_CONFIG.run_date === "string" ? _DB_CONFIG.run_date : "";
    const JAPANESE_WEEK = Number(_DB_CONFIG.japanese_week) || 1;
    const JAPANESE_LEVEL = typeof _DB_CONFIG.japanese_level === "string" ? _DB_CONFIG.japanese_level : "N5-starter";
    const JP_STAGE = _DB_CONFIG.jp_stage && typeof _DB_CONFIG.jp_stage === "object" ? _DB_CONFIG.jp_stage : { stage_key: `N5-W${JAPANESE_WEEK}`, label: `Week ${JAPANESE_WEEK}`, next_stage_label: "", readiness_min_days: 7, readiness_min_acc: 0.8, readiness_min_items: 25 };
    const JP_LISTENING_MODE = typeof _DB_CONFIG.jp_listening_mode === "string" ? _DB_CONFIG.jp_listening_mode : "dialogue";
    const JP_VERB_BANK = Array.isArray(_JP_BANKS.verbs) ? _JP_BANKS.verbs : [];
    const JP_ADJ_BANK = Array.isArray(_JP_BANKS.adjs) ? _JP_BANKS.adjs : [];
    const JP_DRILL_AUDIO_MAP = _DB_CONFIG.jp_drill_audio_map && typeof _DB_CONFIG.jp_drill_audio_map === "object" ? _DB_CONFIG.jp_drill_audio_map : {};
    const EXTERNAL_TASKS_CFG = _DB_CONFIG.external_tasks && typeof _DB_CONFIG.external_tasks === "object" ? _DB_CONFIG.external_tasks : {};
    const DEMO_MODE = Boolean(_DB_CONFIG.demo_mode);
    const THEME_STORAGE_KEY = "db_theme_v1";
    const themeToggleBtn = document.getElementById("theme-toggle-btn");
    const metaThemeColorEl = document.getElementById("meta-theme-color");
    function applyTheme(theme, persist = false) {
      const next = theme === "dark" ? "dark" : "light";
      if (typeof document !== "undefined" && document.documentElement && document.documentElement.dataset) {
        document.documentElement.dataset.theme = next;
      }
      if (metaThemeColorEl && typeof metaThemeColorEl.setAttribute === "function") {
        metaThemeColorEl.setAttribute("content", next === "dark" ? "#111318" : "#ffffff");
      }
      if (themeToggleBtn) {
        themeToggleBtn.setAttribute("aria-pressed", next === "dark" ? "true" : "false");
        const labelEl = themeToggleBtn.querySelector(".theme-toggle-label");
        if (labelEl) labelEl.textContent = next === "dark" ? "深色" : "浅色";
      }
      if (persist) {
        try { localStorage.setItem(THEME_STORAGE_KEY, next); } catch (_) {}
      }
    }
    (() => {
      let savedTheme = "light";
      try { savedTheme = localStorage.getItem(THEME_STORAGE_KEY) || "light"; } catch (_) {}
      applyTheme(savedTheme, false);
    })();
    if (themeToggleBtn) {
      themeToggleBtn.addEventListener("click", () => {
        const cur = document.documentElement?.dataset?.theme === "dark" ? "dark" : "light";
        applyTheme(cur === "dark" ? "light" : "dark", true);
      });
    }
    const sidebarSubBtns = Array.from(document.querySelectorAll(".sidebar-subbtn"));
    function syncSidebarActive(activeTab, activeSubtab = "") {
      if (!sidebarSubBtns.length) return;
      let resolvedSub = activeSubtab;
      if (!resolvedSub && (activeTab === "english" || activeTab === "japanese")) {
        const currentBtn = document.querySelector(`.option-button[data-subtab-group="${activeTab}"].active`);
        if (currentBtn && currentBtn.dataset.subtabKey) resolvedSub = currentBtn.dataset.subtabKey;
      }
      sidebarSubBtns.forEach((btn) => {
        const isMatch = btn.dataset.sidebarTab === activeTab && (!resolvedSub || btn.dataset.sidebarSubtab === resolvedSub);
        btn.classList.toggle("is-active", isMatch);
      });
    }
    function syncSidebarTaskDots(doneMap) {
      if (!doneMap || typeof doneMap !== "object") return;
      sidebarSubBtns.forEach((btn) => {
        const taskKey = btn.dataset.sidebarTask;
        if (!taskKey) return;
        btn.classList.toggle("is-done", Boolean(doneMap[taskKey]));
      });
    }
    sidebarSubBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetTab = btn.dataset.sidebarTab || "";
        const targetSub = btn.dataset.sidebarSubtab || "";
        if (targetTab) activate(targetTab, false, targetSub);
      });
    });
    const demoRibbonCloseBtn = document.getElementById("demo-ribbon-close");
    if (demoRibbonCloseBtn) {
      demoRibbonCloseBtn.addEventListener("click", () => {
        const ribbon = document.getElementById("demo-ribbon");
        if (ribbon) ribbon.hidden = true;
      });
    }
    const buttons = Array.from(document.querySelectorAll(".nav-button"));
    const panels = {
      today: document.getElementById("panel-today"),
      review: document.getElementById("panel-review"),
      english: document.getElementById("panel-english"),
      japanese: document.getElementById("panel-japanese"),
      news: document.getElementById("panel-news")
    };
    const drillPanelEl = document.querySelector('[data-subtab-panel="japanese"][data-subtab-key="jp_output"]');
    const enListenCards = Array.from(document.querySelectorAll('[data-quiz-card^="en_listen-"]'));
    const enBlankCards = Array.from(document.querySelectorAll("[data-blank-card]"));
    const enReadCards = Array.from(document.querySelectorAll('[data-quiz-card^="en_read-"]'));
    const enBuilderCards = Array.from(document.querySelectorAll("[data-en-builder-card]"));
    const jpBuilderCards = Array.from(document.querySelectorAll("[data-builder-card]"));
    const jpClozeCards = Array.from(document.querySelectorAll("[data-cloze-card]"));
    const jpVocabCards = Array.from(document.querySelectorAll('[data-quiz-card^="jp_voca-"]'));
    const jpReadCards = Array.from(document.querySelectorAll('[data-quiz-card^="jp_read-"]'));
    const jpQrCards = Array.from(document.querySelectorAll('[data-quiz-card^="jp_qr-"]'));
    const jpDlgCards = Array.from(document.querySelectorAll('[data-quiz-card^="jp_dlg-"]'));
    const jpPhonCards = Array.from(document.querySelectorAll("[data-phon-card]"));
    const jpDraftBoxes = Array.from(document.querySelectorAll('[data-draft-key^="today_jp_"]'));
    const allDraftBoxes = Array.from(document.querySelectorAll(".draft-box"));
    const taskCardByKey = new Map();
    document.querySelectorAll("[data-task-card]").forEach((el) => {
      if (el.dataset.taskCard) taskCardByKey.set(el.dataset.taskCard, el);
    });
    const taskProgressByKey = new Map();
    document.querySelectorAll("[data-task-progress]").forEach((el) => {
      if (el.dataset.taskProgress) taskProgressByKey.set(el.dataset.taskProgress, el);
    });
    const dailyCheckByKey = new Map();
    function pauseAllAudioElements(exceptEl = null) {
      document.querySelectorAll("audio").forEach((el) => {
        if (el !== exceptEl && !el.paused) {
          try { el.pause(); } catch (_) {}
        }
      });
    }
    // Single-audio mutual exclusion across listening items, speaking playback, and JP clips
    document.addEventListener("play", (ev) => {
      const target = ev.target;
      if (!(target instanceof HTMLAudioElement)) return;
      pauseAllAudioElements(target);
      if (typeof clearJpPlaybackUI === "function") clearJpPlaybackUI();
      if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
      if (typeof stopActiveJpShadowRecording === "function") stopActiveJpShadowRecording();
    }, true);
    function isJpDrillVisible() {
      if (document.visibilityState !== "visible") return false;
      const jpPanel = panels.japanese;
      return Boolean(jpPanel && !jpPanel.hidden && drillPanelEl && !drillPanelEl.hidden);
    }
    function syncJpDrillVisibilityState() {
      if (typeof stopDrillPaceBar !== "function" || typeof startDrillPaceBar !== "function") return;
      if (isJpDrillVisible()) {
        if (!jpDrillAnsweredCurrent && jpDrillIndex < jpDrillQueue.length) {
          startDrillPaceBar();
        }
      } else {
        stopDrillPaceBar(false);
      }
    }
    function activateSubtab(group, key) {
      if (!group || !key) return;
      if (group === "japanese" && key === "jp_dlg") key = "jp_listen";
      const btns = document.querySelectorAll(`.option-button[data-subtab-group="${group}"]`);
      const subs = document.querySelectorAll(`[data-subtab-panel="${group}"]`);
      if (!subs.length) return;
      let changed = false;
      subs.forEach((p) => {
        const shouldHide = p.dataset.subtabKey !== key;
        if (p.hidden !== shouldHide) changed = true;
        p.hidden = shouldHide;
      });
      btns.forEach((b) => {
        const on = b.dataset.subtabKey === key;
        b.classList.toggle("active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
      });
      if (group === "japanese") {
        if (changed && typeof clearJpPlaybackUI === "function") clearJpPlaybackUI();
        if (changed && typeof stopActiveJpShadowRecording === "function") stopActiveJpShadowRecording();
        syncJpDrillVisibilityState();
      }
      if ((document.body.dataset.activeTab || "") === group) {
        syncSidebarActive(group, key);
      }
    }
    function activate(name, moveFocus = false, subtabKey = "") {
      if (name === "speaking") {
        name = "english";
        subtabKey = "speaking";
      }
      if (!panels[name]) name = "today";
      const prevTab = document.body.dataset.activeTab || "";
      document.body.dataset.activeTab = name;
      Object.entries(panels).forEach(([key, panel]) => {
        if (panel) panel.hidden = key !== name;
      });
      buttons.forEach((button) => {
        const active = button.dataset.tab === name;
        button.classList.toggle("active", active);
        button.setAttribute("aria-selected", active ? "true" : "false");
        if (active && moveFocus) button.focus();
      });
      if (prevTab && prevTab !== name && (prevTab === "japanese" || prevTab === "english")) {
        if (typeof clearJpPlaybackUI === "function") clearJpPlaybackUI();
        if (typeof stopActiveJpShadowRecording === "function") stopActiveJpShadowRecording();
      }
      if (subtabKey) activateSubtab(name, subtabKey);
      syncSidebarActive(name, subtabKey);
      syncJpDrillVisibilityState();
      history.replaceState(null, "", "#" + name);
      window.scrollTo(0, 0);
    }
    buttons.forEach((button) => {
      button.addEventListener("click", () => activate(button.dataset.tab));
    });
    document.querySelectorAll("[data-jump-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activate(btn.dataset.jumpTab, false, btn.dataset.jumpSubtab || "");
        const targetId = btn.dataset.jumpTarget;
        if (targetId) {
          requestAnimationFrame(() => {
            const targetEl = document.getElementById(targetId);
            if (targetEl) targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
          });
        }
      });
    });
    document.querySelectorAll(".option-button[data-subtab-group]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activateSubtab(btn.dataset.subtabGroup, btn.dataset.subtabKey);
      });
    });
    document.querySelectorAll(".subtab-next-btn[data-subtab-next-group]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetTab = btn.dataset.targetTab || btn.dataset.subtabNextGroup || "today";
        const targetSubtab = btn.dataset.targetSubtab || "";
        if (targetTab === "today") {
          activate("today");
          return;
        }
        activateSubtab(targetTab, targetSubtab);
        window.scrollTo(0, 0);
      });
    });

    function activateOption(group, index) {
      const optionButtons = document.querySelectorAll(`.option-button[data-option-group="${group}"]`);
      const optionPanels = document.querySelectorAll(`.option-panel[data-option-panel="${group}"]`);
      optionButtons.forEach((button) => {
        const active = button.dataset.optionIndex === String(index);
        button.classList.toggle("active", active);
        button.setAttribute("aria-selected", active ? "true" : "false");
      });
      optionPanels.forEach((panel) => {
        panel.hidden = panel.dataset.optionIndex !== String(index);
      });
    }
    document.querySelectorAll(".option-button[data-option-group]").forEach((button) => {
      button.addEventListener("click", () => {
        activateOption(button.dataset.optionGroup, Number(button.dataset.optionIndex));
      });
    });

    const questionSteppers = new Map();
    function initQuestionStepper({ groupId, cards, isLocked, isCorrect }) {
      const list = Array.isArray(cards) ? cards.filter(Boolean) : [];
      if (!groupId || list.length <= 1) return null;
      const firstCard = list[0];
      const lastCard = list[list.length - 1];
      const parent = firstCard.parentNode;
      if (!parent) return null;

      let activeIdx = 0;
      let expandAll = false;

      const bar = document.createElement("div");
      bar.className = "q-stepper-bar";
      bar.dataset.stepperGroup = groupId;

      const pillsWrap = document.createElement("div");
      pillsWrap.className = "q-stepper-pills";
      pillsWrap.setAttribute("role", "tablist");
      pillsWrap.setAttribute("aria-label", `${groupId} question navigation`);

      const pillBtns = list.map((_, i) => {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "q-stepper-pill";
        pill.dataset.stepperIdx = String(i);
        pill.setAttribute("role", "tab");
        pill.textContent = String(i + 1);
        pill.addEventListener("click", () => {
          activeIdx = i;
          sync(false);
          if (expandAll && typeof list[i].scrollIntoView === "function") {
            list[i].scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        });
        pillsWrap.appendChild(pill);
        return pill;
      });

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "tool-toggle q-stepper-toggle";
      toggleBtn.dataset.stepperToggle = groupId;
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.textContent = "展开全部";
      toggleBtn.addEventListener("click", () => {
        expandAll = !expandAll;
        sync(false);
      });

      const barTop = document.createElement("div");
      barTop.className = "q-stepper-top";
      barTop.appendChild(pillsWrap);
      barTop.appendChild(toggleBtn);

      const progTrack = document.createElement("div");
      progTrack.className = "q-stepper-progress-track";
      const progFill = document.createElement("div");
      progFill.className = "q-stepper-progress-fill";
      progTrack.appendChild(progFill);

      bar.appendChild(barTop);
      bar.appendChild(progTrack);
      parent.insertBefore(bar, firstCard);

      const footer = document.createElement("div");
      footer.className = "q-stepper-footer";
      footer.dataset.stepperFooter = groupId;

      const prevBtn = document.createElement("button");
      prevBtn.type = "button";
      prevBtn.className = "tool-toggle q-stepper-prev-btn";
      prevBtn.dataset.stepperPrev = groupId;
      prevBtn.textContent = "← 上一题";
      prevBtn.addEventListener("click", () => {
        if (activeIdx > 0) {
          activeIdx -= 1;
          sync(false);
        }
      });

      const counterEl = document.createElement("span");
      counterEl.className = "q-stepper-counter";
      counterEl.dataset.stepperCounter = groupId;

      const nextBtn = document.createElement("button");
      nextBtn.type = "button";
      nextBtn.className = "tool-toggle q-stepper-next-btn";
      nextBtn.dataset.stepperNext = groupId;
      nextBtn.textContent = "下一题 →";
      nextBtn.addEventListener("click", () => {
        if (activeIdx < list.length - 1) {
          activeIdx += 1;
          sync(false);
        }
      });

      footer.appendChild(prevBtn);
      footer.appendChild(counterEl);
      footer.appendChild(nextBtn);
      parent.insertBefore(footer, lastCard.nextSibling);

      function sync(selectFirstUnanswered = false) {
        if (selectFirstUnanswered) {
          const firstOpen = list.findIndex((c) => !isLocked(c));
          activeIdx = firstOpen >= 0 ? firstOpen : 0;
        }
        if (activeIdx < 0 || activeIdx >= list.length) activeIdx = 0;
        let answeredCount = 0;
        pillBtns.forEach((pill, i) => {
          const locked = Boolean(isLocked(list[i]));
          if (locked) answeredCount += 1;
          const ok = locked && Boolean(isCorrect(list[i]));
          const isActive = !expandAll && i === activeIdx;
          pill.classList.toggle("is-active", isActive);
          pill.classList.toggle("is-correct", locked && ok);
          pill.classList.toggle("is-wrong", locked && !ok);
          pill.setAttribute("aria-selected", isActive ? "true" : "false");
        });
        progFill.style.width = `${list.length > 0 ? Math.round((answeredCount / list.length) * 100) : 0}%`;
        list.forEach((card, i) => {
          card.hidden = !expandAll && i !== activeIdx;
        });
        toggleBtn.textContent = expandAll ? "单题模式" : "展开全部";
        toggleBtn.setAttribute("aria-pressed", expandAll ? "true" : "false");
        footer.hidden = expandAll;
        prevBtn.disabled = activeIdx <= 0;
        counterEl.textContent = `第 ${activeIdx + 1} / ${list.length} 题`;
        nextBtn.disabled = activeIdx >= list.length - 1;
        const currentAnswered = Boolean(isLocked(list[activeIdx]));
        nextBtn.classList.toggle("is-primary", currentAnswered && activeIdx < list.length - 1);
      }

      const api = { sync };
      questionSteppers.set(groupId, api);
      sync(true);
      return api;
    }
    function syncAllQuestionSteppers(selectFirstUnanswered = false) {
      questionSteppers.forEach((api) => api.sync(Boolean(selectFirstUnanswered)));
    }

    // Desktop keyboard shortcuts (safely disabled inside inputs/textareas/modifiers)
    document.addEventListener("keydown", (ev) => {
      if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.defaultPrevented) return;
      const target = ev.target;
      if (target && target.closest && target.closest("input, textarea, select, [contenteditable='true']")) return;

      const isVisible = (el) => Boolean(el && !el.hidden && el.offsetParent !== null);

      if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") {
        const footers = Array.from(document.querySelectorAll(".q-stepper-footer")).filter(isVisible);
        const footer = footers[0];
        if (!footer) return;
        const btn = footer.querySelector(ev.key === "ArrowLeft" ? ".q-stepper-prev-btn" : ".q-stepper-next-btn");
        if (btn && !btn.disabled) {
          ev.preventDefault();
          btn.click();
        }
        return;
      }

      const keyLower = ev.key.toLowerCase();
      let optIdx = -1;
      if (keyLower >= "1" && keyLower <= "4") optIdx = Number(keyLower) - 1;
      else if (keyLower >= "a" && keyLower <= "d") optIdx = keyLower.charCodeAt(0) - 97;

      if (optIdx >= 0) {
        const cards = Array.from(document.querySelectorAll(".quiz-card, [data-cloze-card]")).filter(
          (c) => isVisible(c) && c.dataset.locked !== "1"
        );
        const activeCard = cards[0];
        if (!activeCard) return;
        const opts = Array.from(activeCard.querySelectorAll(".quiz-option:not(:disabled), .cloze-pill:not(:disabled)"));
        if (opts[optIdx]) {
          ev.preventDefault();
          opts[optIdx].click();
        }
        return;
      }

      if (ev.key === " ") {
        const active = document.activeElement;
        if (active && active !== document.body && active.closest && active.closest("button, a, summary, audio")) return;
        const activeTab = document.body.dataset.activeTab || "today";
        const activePanel = panels[activeTab];
        if (!activePanel) return;
        const audio = Array.from(activePanel.querySelectorAll("audio")).find(isVisible);
        if (!audio) return;
        ev.preventDefault();
        if (audio.paused) {
          try { audio.play(); } catch (_) {}
        } else {
          try { audio.pause(); } catch (_) {}
        }
      }
    });

