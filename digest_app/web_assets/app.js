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
    const DEMO_MODE = Boolean(_DB_CONFIG.demo_mode);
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
        syncJpDrillVisibilityState();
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
      }
      if (subtabKey) activateSubtab(name, subtabKey);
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

    // News category filtering, reading language toggle, saved bookmarks & read state
    const newsLangKey = "db_news_lang_v1";
    const newsSavedKey = "db_news_saved_v1";
    const newsReadKey = "db_news_read_v1";
    const newsStateMetaKey = "db_news_state_meta_v1";
    const newsUnreadOnlyKey = "db_news_unread_only_v1";
    const NEWS_STATE_DATE = "0000-00-00";
    const newsPanelEl = document.getElementById("panel-news");
    const newsSavedFilterBtn = document.getElementById("news-saved-filter-btn");
    const newsSavedListEl = document.getElementById("news-saved-list");
    const newsUnreadOnlyBtn = document.getElementById("news-unread-only-btn");

    function loadNewsSaved() {
      try {
        const raw = JSON.parse(localStorage.getItem(newsSavedKey) || "[]");
        return Array.isArray(raw) ? raw.filter((x) => x && x.url) : [];
      } catch (_) {
        return [];
      }
    }
    function saveNewsSaved(list) {
      const trimmed = (Array.isArray(list) ? list : []).slice(0, 40);
      try { localStorage.setItem(newsSavedKey, JSON.stringify(trimmed)); } catch (_) {}
      return trimmed;
    }
    function loadNewsReadSet() {
      try {
        const raw = JSON.parse(localStorage.getItem(newsReadKey) || "[]");
        return new Set(Array.isArray(raw) ? raw.map(String) : []);
      } catch (_) {
        return new Set();
      }
    }
    function saveNewsReadSet(readSet) {
      const arr = Array.from(readSet).slice(-120);
      try { localStorage.setItem(newsReadKey, JSON.stringify(arr)); } catch (_) {}
    }
    function loadNewsStateMeta() {
      try {
        const raw = JSON.parse(localStorage.getItem(newsStateMetaKey) || "{}");
        return {
          removed_saved: raw && raw.removed_saved && typeof raw.removed_saved === "object" ? raw.removed_saved : {},
          read_map: raw && raw.read_map && typeof raw.read_map === "object" ? raw.read_map : {},
          unread_map: raw && raw.unread_map && typeof raw.unread_map === "object" ? raw.unread_map : {},
        };
      } catch (_) {
        return { removed_saved: {}, read_map: {}, unread_map: {} };
      }
    }
    function saveNewsStateMeta(meta) {
      try { localStorage.setItem(newsStateMetaKey, JSON.stringify(meta)); } catch (_) {}
    }
    function getLocalNewsState() {
      const meta = loadNewsStateMeta();
      const readMap = { ...meta.read_map };
      loadNewsReadSet().forEach((u) => {
        if (!readMap[u] && !meta.unread_map[u]) readMap[u] = 1;
      });
      return {
        saved: loadNewsSaved(),
        removed_saved: meta.removed_saved,
        read_map: readMap,
        unread_map: meta.unread_map,
      };
    }
    function applyMergedNewsState(merged) {
      if (!merged || typeof merged !== "object") return;
      saveNewsSaved(Array.isArray(merged.saved) ? merged.saved : []);
      const readMap = merged.read_map && typeof merged.read_map === "object" ? merged.read_map : {};
      saveNewsReadSet(new Set(Object.keys(readMap)));
      saveNewsStateMeta({
        removed_saved: merged.removed_saved && typeof merged.removed_saved === "object" ? merged.removed_saved : {},
        read_map: readMap,
        unread_map: merged.unread_map && typeof merged.unread_map === "object" ? merged.unread_map : {},
      });
    }
    function pushNewsStatePatch(patch) {
      syncToCloud({ action: "daily_patch", date: NEWS_STATE_DATE, kind: "news_state", patch });
    }
    function refreshNewsAllReadNotes() {
      const onlyUnread = newsPanelEl?.dataset?.newsUnreadOnly === "1";
      document.querySelectorAll(".news-cat-panel:not(#news-saved-panel)").forEach((sec) => {
        const note = sec.querySelector(".news-all-read-note");
        if (!note) return;
        const cards = Array.from(sec.querySelectorAll(".story[data-news-url]"));
        const allRead = cards.length > 0 && cards.every((c) => c.classList.contains("is-read"));
        note.hidden = !(onlyUnread && allRead);
      });
    }
    function applyNewsUnreadFilter(on, persist = false) {
      const enabled = Boolean(on);
      if (newsPanelEl) newsPanelEl.dataset.newsUnreadOnly = enabled ? "1" : "0";
      if (newsUnreadOnlyBtn) {
        newsUnreadOnlyBtn.classList.toggle("active", enabled);
        newsUnreadOnlyBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
      }
      if (persist) {
        try { localStorage.setItem(newsUnreadOnlyKey, enabled ? "1" : "0"); } catch (_) {}
      }
      refreshNewsAllReadNotes();
    }
    function renderNewsSavedPanel() {
      const saved = loadNewsSaved();
      if (newsSavedFilterBtn) {
        newsSavedFilterBtn.textContent = `已收藏 (${saved.length})`;
      }
      const savedUrls = new Set(saved.map((x) => x.url));
      document.querySelectorAll(".story[data-news-url]").forEach((card) => {
        const isSaved = savedUrls.has(card.dataset.newsUrl);
        const btn = card.querySelector("[data-news-save]");
        if (btn) {
          btn.classList.toggle("is-saved", isSaved);
          btn.setAttribute("aria-pressed", isSaved ? "true" : "false");
          btn.textContent = isSaved ? "已收藏" : "收藏";
        }
      });
      if (!newsSavedListEl) return;
      newsSavedListEl.innerHTML = "";
      if (!saved.length) {
        const p = document.createElement("p");
        p.className = "empty";
        p.textContent = "还没有收藏文章，点击任意卡片上的「收藏」即可加入。";
        newsSavedListEl.appendChild(p);
        return;
      }
      saved.forEach((item) => {
        const art = document.createElement("article");
        art.className = "story";
        const meta = document.createElement("div");
        meta.className = "story-meta";
        const catSpan = document.createElement("span");
        catSpan.textContent = String(item.category || "");
        const dateSpan = document.createElement("span");
        dateSpan.textContent = String(item.saved_at || "").slice(0, 10);
        meta.appendChild(catSpan);
        if (dateSpan.textContent) meta.appendChild(dateSpan);
        const h3 = document.createElement("h3");
        const a = document.createElement("a");
        a.href = item.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = String(item.title || item.original_title || item.url);
        h3.appendChild(a);
        const actions = document.createElement("div");
        actions.className = "story-actions";
        const openA = document.createElement("a");
        openA.className = "story-link";
        openA.href = item.url;
        openA.target = "_blank";
        openA.rel = "noopener noreferrer";
        openA.textContent = "阅读原文 →";
        const rmBtn = document.createElement("button");
        rmBtn.type = "button";
        rmBtn.className = "story-save-btn is-saved";
        rmBtn.textContent = "取消收藏";
        rmBtn.addEventListener("click", () => {
          const ts = Date.now();
          const next = loadNewsSaved().filter((x) => x.url !== item.url);
          saveNewsSaved(next);
          const meta = loadNewsStateMeta();
          meta.removed_saved[item.url] = ts;
          saveNewsStateMeta(meta);
          renderNewsSavedPanel();
          pushNewsStatePatch({ removed_saved: { [item.url]: ts } });
        });
        actions.appendChild(openA);
        actions.appendChild(rmBtn);
        art.appendChild(meta);
        art.appendChild(h3);
        if (item.original_title && item.original_title !== item.title) {
          const orig = document.createElement("div");
          orig.className = "original";
          orig.textContent = String(item.original_title);
          art.appendChild(orig);
        }
        if (item.why_it_matters) {
          const insight = document.createElement("p");
          insight.className = "news-insight";
          const lbl = document.createElement("strong");
          lbl.textContent = "背景 / 影响：";
          insight.appendChild(lbl);
          insight.appendChild(document.createTextNode(String(item.why_it_matters)));
          art.appendChild(insight);
        }
        if (Array.isArray(item.key_terms) && item.key_terms.length) {
          const termsWrap = document.createElement("div");
          termsWrap.className = "news-terms";
          item.key_terms.slice(0, 2).forEach((t) => {
            const chip = document.createElement("span");
            chip.className = "news-term-chip";
            chip.textContent = String(t);
            termsWrap.appendChild(chip);
          });
          art.appendChild(termsWrap);
        }
        art.appendChild(actions);
        newsSavedListEl.appendChild(art);
      });
    }
    function applyNewsLang(mode, persist = false) {
      const valid = mode === "bilingual" || mode === "en" ? mode : "zh";
      if (newsPanelEl) newsPanelEl.dataset.newsLang = valid;
      document.querySelectorAll("[data-news-lang]").forEach((b) => {
        const active = b.dataset.newsLang === valid;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", active ? "true" : "false");
      });
      if (persist) {
        try { localStorage.setItem(newsLangKey, valid); } catch (_) {}
      }
    }
    function applyNewsReadState() {
      const readSet = loadNewsReadSet();
      document.querySelectorAll(".story[data-news-url]").forEach((card) => {
        const isRead = readSet.has(card.dataset.newsUrl);
        card.classList.toggle("is-read", isRead);
        const btn = card.querySelector("[data-news-mark-read]");
        if (btn) btn.textContent = isRead ? "已读" : "标记已读";
      });
      refreshNewsAllReadNotes();
    }

    document.querySelectorAll("[data-news-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.newsCat;
        document.querySelectorAll("[data-news-cat]").forEach((b) => {
          const active = b.dataset.newsCat === target;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        document.querySelectorAll(".news-cat-panel").forEach((sec) => {
          if (target === "all") {
            sec.hidden = sec.dataset.newsPanel === "saved";
          } else {
            sec.hidden = sec.dataset.newsPanel !== target;
          }
        });
        if (target === "saved") renderNewsSavedPanel();
      });
    });
    document.querySelectorAll("[data-news-lang]").forEach((btn) => {
      btn.addEventListener("click", () => applyNewsLang(btn.dataset.newsLang, true));
    });
    if (newsUnreadOnlyBtn) {
      newsUnreadOnlyBtn.addEventListener("click", () => {
        const nextOn = newsPanelEl?.dataset?.newsUnreadOnly !== "1";
        applyNewsUnreadFilter(nextOn, true);
      });
    }
    document.querySelectorAll(".story[data-news-url]").forEach((card) => {
      const url = card.dataset.newsUrl;
      const saveBtn = card.querySelector("[data-news-save]");
      if (saveBtn) {
        saveBtn.addEventListener("click", () => {
          const ts = Date.now();
          const cur = loadNewsSaved();
          const exists = cur.some((x) => x.url === url);
          const meta = loadNewsStateMeta();
          if (exists) {
            saveNewsSaved(cur.filter((x) => x.url !== url));
            meta.removed_saved[url] = ts;
            saveNewsStateMeta(meta);
            renderNewsSavedPanel();
            pushNewsStatePatch({ removed_saved: { [url]: ts } });
          } else {
            let parsedTerms = [];
            try {
              const rawT = JSON.parse(card.dataset.newsTerms || "[]");
              if (Array.isArray(rawT)) parsedTerms = rawT.slice(0, 2);
            } catch (_) {}
            const entry = {
              url,
              title: card.dataset.newsTitle || "",
              original_title: card.dataset.newsOrigTitle || "",
              category: card.dataset.newsCategory || "",
              why_it_matters: card.dataset.newsWhy || "",
              key_terms: parsedTerms,
              saved_at: new Date().toISOString().slice(0, 10),
              updated_at: ts,
            };
            delete meta.removed_saved[url];
            saveNewsStateMeta(meta);
            saveNewsSaved([entry, ...cur.filter((x) => x.url !== url)]);
            renderNewsSavedPanel();
            pushNewsStatePatch({ saved: [entry] });
          }
        });
      }
      const markRead = () => {
        const ts = Date.now();
        const readSet = loadNewsReadSet();
        readSet.add(url);
        saveNewsReadSet(readSet);
        const meta = loadNewsStateMeta();
        meta.read_map[url] = ts;
        delete meta.unread_map[url];
        saveNewsStateMeta(meta);
        applyNewsReadState();
        pushNewsStatePatch({ read_map: { [url]: ts } });
      };
      card.querySelectorAll("[data-news-read-link]").forEach((lnk) => {
        lnk.addEventListener("click", markRead);
      });
      const readBtn = card.querySelector("[data-news-mark-read]");
      if (readBtn) {
        readBtn.addEventListener("click", () => {
          const ts = Date.now();
          const readSet = loadNewsReadSet();
          const meta = loadNewsStateMeta();
          if (readSet.has(url)) {
            readSet.delete(url);
            delete meta.read_map[url];
            meta.unread_map[url] = ts;
            saveNewsReadSet(readSet);
            saveNewsStateMeta(meta);
            applyNewsReadState();
            pushNewsStatePatch({ unread_map: { [url]: ts } });
          } else {
            readSet.add(url);
            meta.read_map[url] = ts;
            delete meta.unread_map[url];
            saveNewsReadSet(readSet);
            saveNewsStateMeta(meta);
            applyNewsReadState();
            pushNewsStatePatch({ read_map: { [url]: ts } });
          }
        });
      }
    });
    try {
      applyNewsLang(localStorage.getItem(newsLangKey) || "zh", false);
    } catch (_) {
      applyNewsLang("zh", false);
    }
    try {
      applyNewsUnreadFilter(localStorage.getItem(newsUnreadOnlyKey) === "1", false);
    } catch (_) {
      applyNewsUnreadFilter(false, false);
    }
    renderNewsSavedPanel();
    applyNewsReadState();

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
    const jpMetricsKey = `db_jp_metrics_${RUN_DATE}`;
    const jpMetricsHistoryKey = "db_jp_metrics_history_v1";
    const enProfileKey = "db_en_profile_v1";
    const enExamModeKey = "db_en_exam_mode_v1";
    const jpDrillKey = `db_jp_drill_${RUN_DATE}`;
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
    let cloudEnabled = !DEMO_MODE && (location.protocol === "http:" || location.protocol === "https:");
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
              cb.checked = Boolean(reconciled[cb.dataset.taskKey]);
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

    // Gemini Bone-Crushing Grader (/api/grade)
    async function buildDemoGradeResponse(payload) {
      await new Promise((r) => setTimeout(r, 320));
      const mode = payload?.mode === "jp" ? "jp" : "en";
      const isEssay = mode === "en" && payload?.writing_mode === "essay";
      const isRetest = Boolean(payload?.is_retest);
      const draft = String(payload?.user_draft || "").trim();
      const ref = String(payload?.reference || "").trim();
      const modelLabel = "Demo 模拟批改（部署后接入 DeepSeek/Gemini）";
      if (mode === "jp") {
        const same = normalizeGradeComparable(draft) !== "" && normalizeGradeComparable(draft) === normalizeGradeComparable(ref);
        const hasPunct = /[。！？]$/.test(draft);
        const bugs = [];
        if (!same && draft.length < 6) {
          bugs.push({
            type: "结构不完整",
            original: draft || "（空白）",
            fixed: ref || "毎日少しずつ日本語を勉強します。",
            reason: "演示模式检测到句子偏短，建议补全主语/地点/动作与句末です・ます体。",
          });
        } else if (!same && !hasPunct) {
          bugs.push({
            type: "标点规范",
            original: draft,
            fixed: `${draft}。`,
            reason: "正式日语句末建议补上句号「。」，养成书面输出规范。",
          });
        }
        return {
          ok: true,
          model: modelLabel,
          result: {
            praise_cn: bugs.length === 0 ? "语序与助词骨架准确，这是静态演示模式的模拟通关反馈。" : "主干表达已成型，修正以下小细节会更地道。",
            is_zero_bug: bugs.length === 0,
            bugs,
            corrected_jp: ref || (hasPunct ? draft : `${draft}。`),
            corrected_kana: "",
            natural_upgrade_jp: "",
            retest_skeleton_cn: isRetest ? "" : "时间 + 場所 で 宾语 を 动词ます",
            retest_cn: isRetest ? "" : "我每天晚上在书房读日文小说。",
          },
        };
      }
      const words = draft.split(/\s+/).filter(Boolean);
      const endsPunct = /[.!?]$/.test(draft);
      const startsCap = /^[A-Z]/.test(draft);
      const bugs = [];
      if (draft && !startsCap) {
        bugs.push({
          type: "大小写",
          original: words[0] || draft.slice(0, 8),
          fixed: (words[0] || draft.slice(0, 8)).replace(/^./, (c) => c.toUpperCase()),
          reason: "英文句首字母需大写。",
        });
      }
      if (draft && !endsPunct) {
        bugs.push({
          type: "标点",
          original: draft.slice(-16),
          fixed: `${draft.slice(-16)}.`,
          reason: "句末缺少结束标点，正式写作中会被扣分。",
        });
      }
      if (isEssay && words.length < 40) {
        bugs.push({
          type: "篇幅不足",
          original: `${words.length} 词`,
          fixed: "建议至少 80–120 词",
          reason: "演示模式下检测到篇幅较短，真实部署后会启用防虚高字数硬封顶评分。",
        });
      }
      const simBand = isEssay ? (words.length >= 80 ? 4.5 : words.length >= 40 ? 3.5 : 2.5) : 0;
      const fixedEn = ref || (draft ? `${startsCap ? draft : draft[0].toUpperCase() + draft.slice(1)}${endsPunct ? "" : "."}` : "Although digital tools simplify note-taking, writing by hand still helps learners organize their thoughts.");
      return {
        ok: true,
        model: modelLabel,
        result: {
          praise_cn: bugs.length === 0 ? "句子结构清晰，大小写与标点规范（演示模式模拟反馈）。" : "核心意思已经传达，修掉下面这些硬伤即可更自然。",
          is_zero_bug: bugs.length === 0,
          bugs,
          corrected_en: fixedEn,
          rubric_cn: isEssay ? "演示模式估算分：部署后将由 DeepSeek / Gemini 按 2026 TOEFL 1.0–6.0 评分标准逐项打分。" : "句子级快检（演示模式）：部署后自动接入真实大模型拆骨批改。",
          toefl_band_6: isEssay && simBand ? `${simBand.toFixed(1)} / 6.0` : "",
          toefl_score_band: isEssay ? "" : (bugs.length === 0 ? "5.0 / 5.0" : "3.5 / 5.0"),
          retest_skeleton_cn: isRetest || isEssay ? "" : "Although [A], [B] still holds practical value for [C].",
          retest_cn: isRetest || isEssay ? "" : "虽然在线课程非常灵活，但线下讨论对培养团队协作能力仍有实际价值。",
        },
      };
    }

    async function callGeminiGrade(payload) {
      if (DEMO_MODE) return buildDemoGradeResponse(payload);
      const resp = await fetch("/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data || !data.ok) {
        throw new Error(data?.error || `批改服务异常（HTTP ${resp.status}）`);
      }
      return data;
    }

    function renderGradeError(container, message) {
      if (!container) return;
      container.hidden = false;
      container.innerHTML = "";
      const box = document.createElement("div");
      box.className = "grade-err";
      box.textContent = message;
      container.appendChild(box);
    }

    function normalizeGradeComparable(text) {
      return String(text || "")
        .trim()
        .toLowerCase()
        .replace(/[\s\u3000.,!?;:'"()\[\]{}。、，？！；：「」『』（）]/g, "");
    }

    function renderGradeResult(container, res, mode, meta) {
      if (!container || !res) return;
      container.hidden = false;
      container.innerHTML = "";

      const bugs = Array.isArray(res.bugs) ? res.bugs : [];
      const isZero = Boolean(res.is_zero_bug) && bugs.length === 0;
      const fixedText = mode === "jp" ? (res.corrected_jp || "") : (res.corrected_en || "");
      const sameAsDraft = isZero && Boolean(fixedText) &&
        normalizeGradeComparable(meta?.userDraft) !== "" &&
        normalizeGradeComparable(meta?.userDraft) === normalizeGradeComparable(fixedText);

      const head = document.createElement("div");
      head.className = "grade-head";
      const badge = document.createElement("span");
      badge.className = isZero ? "grade-badge-ok" : "grade-badge-bug";
      badge.textContent = sameAsDraft
        ? "原句已达标，无需改写 ✓"
        : (isZero ? "0 报错通关 ✓" : (bugs.length === 0 ? "建议优化表达" : `拆出 ${bugs.length} 处硬伤`));
      head.appendChild(badge);
      if (meta?.model) {
        const mTag = document.createElement("span");
        mTag.className = "grade-model-tag";
        mTag.textContent = meta.model;
        head.appendChild(mTag);
      }
      container.appendChild(head);

      if (mode === "en" && (res.toefl_band_6 || res.toefl_score_band || res.rubric_cn)) {
        const rubricBar = document.createElement("div");
        rubricBar.className = "grade-rubric-bar";
        if (res.toefl_band_6 || res.toefl_score_band) {
          const scorePill = document.createElement("span");
          scorePill.className = "grade-score-pill";
          scorePill.textContent = res.toefl_band_6
            ? `2026 TOEFL 估分：${res.toefl_band_6}`
            : `单句语言质量：${res.toefl_score_band}`;
          rubricBar.appendChild(scorePill);
        }
        if (res.rubric_cn) {
          const rubricText = document.createElement("span");
          rubricText.className = "grade-rubric-text";
          rubricText.textContent = res.rubric_cn;
          rubricBar.appendChild(rubricText);
        }
        container.appendChild(rubricBar);
      }

      if (mode === "en" && (res.task_fulfillment_cn || res.coherence_cn || res.language_cn)) {
        const rGrid = document.createElement("div");
        rGrid.className = "essay-rubric-grid";
        [
          ["任务完成度", res.task_fulfillment_cn],
          ["逻辑与得体性", res.coherence_cn],
          ["语言与词汇", res.language_cn],
        ].forEach(([lbl, txt]) => {
          if (!txt) return;
          const item = document.createElement("div");
          item.className = "essay-rubric-item";
          const s = document.createElement("strong");
          s.textContent = lbl;
          const p = document.createElement("span");
          p.textContent = txt;
          item.appendChild(s);
          item.appendChild(p);
          rGrid.appendChild(item);
        });
        if (rGrid.childNodes.length) container.appendChild(rGrid);
      }

      if (res.praise_cn) {
        const praise = document.createElement("p");
        praise.className = "grade-praise";
        praise.textContent = res.praise_cn;
        container.appendChild(praise);
      }

      if (bugs.length) {
        const list = document.createElement("div");
        list.className = "grade-bug-list";
        bugs.forEach((b) => {
          const item = document.createElement("div");
          item.className = "grade-bug-item";
          const tag = document.createElement("span");
          tag.className = "grade-bug-tag";
          tag.textContent = b.tag || "语法修正";
          item.appendChild(tag);

          const diff = document.createElement("div");
          diff.className = "grade-bug-diff";
          if (b.original) {
            const del = document.createElement("span");
            del.className = "grade-del";
            if (mode === "jp") del.lang = "ja";
            del.textContent = b.original;
            diff.appendChild(del);
            const arrow = document.createTextNode(" → ");
            diff.appendChild(arrow);
          }
          const fix = document.createElement("span");
          fix.className = "grade-fix";
          if (mode === "jp") fix.lang = "ja";
          fix.textContent = b.fix || "";
          diff.appendChild(fix);
          item.appendChild(diff);

          if (b.reason_cn) {
            const reason = document.createElement("p");
            reason.className = "muted-note";
            reason.textContent = b.reason_cn;
            item.appendChild(reason);
          }
          list.appendChild(item);
        });
        container.appendChild(list);
      }

      const fixedBox = document.createElement("div");
      fixedBox.className = "grade-fixed-box";
      const fixedTitle = document.createElement("strong");
      const jpStageLbl = /N3/i.test(String(meta?.japaneseLevel || JAPANESE_LEVEL))
        ? "N3"
        : /N4/i.test(String(meta?.japaneseLevel || JAPANESE_LEVEL))
          ? "N4"
          : "N5";
      fixedTitle.textContent = sameAsDraft
        ? "原句已达标，无需改写（保留原表达对照）"
        : (mode === "jp" ? `零报错修正版（${jpStageLbl} 礼貌体）` : "零报错高分修正版");
      fixedBox.appendChild(fixedTitle);
      const fixedLine = document.createElement("p");
      if (mode === "jp") fixedLine.lang = "ja";
      fixedLine.textContent = fixedText;
      fixedBox.appendChild(fixedLine);

      if (mode === "jp") {
        if (res.corrected_kana) {
          const kanaP = document.createElement("p");
          kanaP.className = "muted-note";
          kanaP.lang = "ja";
          kanaP.textContent = `平假名：${res.corrected_kana}`;
          fixedBox.appendChild(kanaP);
        }
        if (res.casual_jp) {
          const casP = document.createElement("p");
          casP.className = "muted-note";
          casP.lang = "ja";
          casP.textContent = `简体口语：${res.casual_jp}`;
          fixedBox.appendChild(casP);
        }
      }
      container.appendChild(fixedBox);

      if (mode === "en" && Array.isArray(res.lego_blocks) && res.lego_blocks.length) {
        const chips = document.createElement("div");
        chips.className = "chips";
        chips.style.marginTop = "10px";
        res.lego_blocks.forEach((blk) => {
          const chip = document.createElement("span");
          chip.className = "chip";
          chip.textContent = blk;
          chips.appendChild(chip);
        });
        container.appendChild(chips);
      }

      if (mode === "jp" && Array.isArray(res.phonetics_alerts) && res.phonetics_alerts.length) {
        const phonWrap = document.createElement("div");
        phonWrap.className = "grade-phon-list";
        res.phonetics_alerts.forEach((pa) => {
          const pill = document.createElement("span");
          pill.className = "grade-phon-pill";
          pill.lang = "ja";
          pill.textContent = `【${pa.kind || "长/促音"}】${pa.word || ""}：${pa.tip_cn || "朗读两拍"}`;
          phonWrap.appendChild(pill);
        });
        container.appendChild(phonWrap);
      }

      if (res.retest_cn && (!meta?.isRetest || !isZero)) {
        const retestBox = document.createElement("div");
        retestBox.className = "grade-retest-box";
        const rTitle = document.createElement("strong");
        rTitle.textContent = "15 秒同骨架换词复测";
        retestBox.appendChild(rTitle);

        if (res.retest_skeleton_cn) {
          const rSkel = document.createElement("p");
          rSkel.className = "muted-note";
          rSkel.textContent = `同骨架目标：${res.retest_skeleton_cn}`;
          retestBox.appendChild(rSkel);
        }

        const rCn = document.createElement("p");
        rCn.className = "grade-retest-cn";
        rCn.textContent = res.retest_cn;
        retestBox.appendChild(rCn);

        const rRow = document.createElement("div");
        rRow.className = "blank-row";
        const rInput = document.createElement("input");
        rInput.type = "text";
        rInput.className = "blank-input";
        if (mode === "jp") rInput.lang = "ja";
        rInput.placeholder = mode === "jp" ? "直接写出你的日文复测句..." : "Write your English retest sentence...";
        const rBtn = document.createElement("button");
        rBtn.type = "button";
        rBtn.className = "copy-btn";
        rBtn.textContent = "提交复测";
        rRow.appendChild(rInput);
        rRow.appendChild(rBtn);
        retestBox.appendChild(rRow);

        const rOut = document.createElement("div");
        rOut.className = "grade-retest-result";
        rOut.hidden = true;
        retestBox.appendChild(rOut);

        const submitRetest = async () => {
          const val = (rInput.value || "").trim();
          if (!val) {
            rInput.focus();
            return;
          }
          rBtn.disabled = true;
          rBtn.textContent = "验收中...";
          try {
            const payload = {
              mode,
              prompt_cn: res.retest_cn,
              user_draft: val,
              reference: "",
              is_retest: true,
            };
            if (mode === "jp") {
              payload.japanese_week = Number(meta?.japaneseWeek || JAPANESE_WEEK);
              payload.japanese_level = String(meta?.japaneseLevel || JAPANESE_LEVEL);
            }
            const resp = await callGeminiGrade(payload);
            renderGradeResult(rOut, resp.result, mode, {
              model: resp.model,
              isRetest: true,
              userDraft: val,
              japaneseWeek: payload.japanese_week,
              japaneseLevel: payload.japanese_level,
            });
          } catch (err) {
            renderGradeError(rOut, err?.message || "复测请求失败");
          } finally {
            rBtn.disabled = false;
            rBtn.textContent = "提交复测";
          }
        };
        rBtn.addEventListener("click", submitRetest);
        rInput.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            submitRetest();
          }
        });
        container.appendChild(retestBox);
      }
    }

    const gradeEnBtn = document.getElementById("grade-en-btn");
    if (gradeEnBtn) {
      gradeEnBtn.addEventListener("click", async () => {
        const draftBox = document.getElementById("en-draft-box");
        const statusEl = document.getElementById("en-output-status");
        const outEl = document.getElementById("en-grade-result");
        const draft = (draftBox?.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写出英文草稿，再点批改。";
          if (draftBox) draftBox.focus();
          return;
        }
        const data = loadTodayStudyData();
        const en = data?.en_translation || {};
        const promptCn = en.cn_prompt || (document.getElementById("en-cn-prompt")?.textContent || "").trim();
        gradeEnBtn.disabled = true;
        if (statusEl) statusEl.textContent = "AI 正在拆骨批改...";
        try {
          const resp = await callGeminiGrade({
            mode: "en",
            task_type: en.task_type || "academic_discussion",
            prompt_cn: promptCn,
            user_draft: draft,
            reference: en.reference_en || "",
            is_retest: false,
          });
          if (statusEl) {
            const doneCb = dailyCheckByKey.get("en_output");
            statusEl.textContent = doneCb && doneCb.checked
              ? ""
              : "批改完成；点击「完成本题并加入明日复习队列」即可收录复习并打卡";
          }
          renderGradeResult(outEl, resp.result, "en", { model: resp.model, userDraft: draft });
          const bandNum = Number(resp.result?.band_6_num);
          if (Number.isFinite(bandNum) && bandNum > 0 && typeof recordEnMetricsPatch === "function") {
            recordEnMetricsPatch({ writing: { band: bandNum, mode: "translation" } });
          }
        } catch (err) {
          if (statusEl) statusEl.textContent = "";
          renderGradeError(outEl, err?.message || "批改请求失败");
        } finally {
          gradeEnBtn.disabled = false;
        }
      });
    }

    document.querySelectorAll(".jp-grade-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = btn.dataset.jpGradeIdx;
        const draftBox = document.querySelector(`[data-draft-key="today_jp_${idx}"]`);
        const statusEl = document.querySelector(`[data-jp-grade-status="${idx}"]`);
        const outEl = document.querySelector(`[data-jp-grade-result="${idx}"]`);
        const draft = (draftBox?.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写出日文句子，再点批改。";
          if (draftBox) draftBox.focus();
          return;
        }
        btn.disabled = true;
        if (statusEl) statusEl.textContent = "AI 正在拆骨批改...";
        try {
          const resp = await callGeminiGrade({
            mode: "jp",
            prompt_cn: btn.dataset.cnPrompt || "",
            user_draft: draft,
            reference: btn.dataset.refJp || "",
            is_retest: false,
            japanese_week: JAPANESE_WEEK,
            japanese_level: JAPANESE_LEVEL,
          });
          if (statusEl) {
            const doneCb = dailyCheckByKey.get("jp_output");
            statusEl.textContent = doneCb && doneCb.checked
              ? ""
              : "批改完成；点击「完成本题并加入明日复习队列」即可收录复习并打卡";
          }
          renderGradeResult(outEl, resp.result, "jp", {
            model: resp.model,
            userDraft: draft,
            japaneseWeek: JAPANESE_WEEK,
            japaneseLevel: JAPANESE_LEVEL,
          });
        } catch (err) {
          if (statusEl) statusEl.textContent = "";
          renderGradeError(outEl, err?.message || "批改请求失败");
        } finally {
          btn.disabled = false;
        }
      });
    });

    // Multiple-choice grading with lock-after-submit & persistence
    const savedQuiz = loadJSON(quizKey, {});
    function maybeCompleteEnInput(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getEnInputProgress().allDone) {
        markTaskCompleted("en_input");
      }
    }
    function maybeCompleteJpInput(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getJpInputProgress().allDone) {
        markTaskCompleted("jp_input");
      }
    }
    function updateQuizScore(quizId, allowAutoComplete = true) {
      const cards = document.querySelectorAll(`[data-quiz-card^="${quizId}-"]`);
      let correct = 0;
      cards.forEach((card) => {
        if (card.dataset.answeredCorrect === "1") correct += 1;
      });
      const scoreEl = document.querySelector(`[data-quiz-score="${quizId}"]`);
      if (scoreEl) scoreEl.textContent = `${correct} / ${cards.length}`;
      if (quizId === "en_listen") {
        const cardArr = Array.from(cards);
        const gate = document.querySelector("details.toefl-quiz-gate");
        if (gate && cardArr.some((card) => card.dataset.locked === "1")) {
          gate.open = true;
        }
        if (cardArr.length > 0 && cardArr.every((card) => card.dataset.locked === "1")) {
          if (examAudioLocked && typeof setExamAudioLockedState === "function") {
            setExamAudioLockedState(false, true);
          }
        }
      }
      if (quizId === "en_listen" || quizId === "en_read") {
        maybeCompleteEnInput(allowAutoComplete);
      }
      if (quizId === "jp_read") {
        const cardArr = Array.from(cards);
        const transBox = document.getElementById("jp-reading-trans");
        if (transBox && cardArr.length > 0 && cardArr.every((c) => c.dataset.locked === "1")) {
          transBox.hidden = false;
        }
      }
      if (quizId === "jp_dlg" || quizId === "jp_qr" || quizId === "jp_voca" || quizId === "jp_read") {
        maybeCompleteJpInput(allowAutoComplete);
      }
    }
    function gradeQuizButton(btn, persist) {
      const quizId = btn.dataset.quizId;
      const qIdx = btn.dataset.qIndex;
      const chosen = Number(btn.dataset.optIndex);
      const correctIdx = Number(btn.dataset.correctIndex);
      const card = document.querySelector(`[data-quiz-card="${quizId}-${qIdx}"]`);
      if (!card) return;
      if (card.dataset.locked === "1") return;
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = chosen === correctIdx ? "1" : "0";
      card.querySelectorAll(".quiz-option").forEach((el) => {
        el.classList.remove("is-correct", "is-wrong");
        el.disabled = true;
        const idx = Number(el.dataset.optIndex);
        if (idx === correctIdx) el.classList.add("is-correct");
        else if (idx === chosen) el.classList.add("is-wrong");
        if (quizId === "jp_qr" && el.dataset.revealText) {
          const lbl = el.querySelector(".qr-opt-label");
          if (lbl) lbl.textContent = el.dataset.revealText;
        }
      });
      const fb = card.querySelector(".quiz-feedback");
      const verdict = card.querySelector(".quiz-verdict");
      if (fb && verdict) {
        fb.hidden = false;
        const correctLabel = quizId === "jp_qr"
          ? String(correctIdx + 1)
          : String.fromCharCode(65 + correctIdx);
        verdict.textContent = chosen === correctIdx ? "回答正确 ✓" : `选错了，正确答案是 ${correctLabel}`;
      }
      if (persist) {
        const keyId = `${quizId}-${qIdx}`;
        const next = loadJSON(quizKey, {});
        next[keyId] = chosen;
        saveJSON(quizKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "quiz",
          patch: { [keyId]: chosen },
        });
        if ((quizId === "en_listen" || quizId === "en_read") && typeof recordEnMetricsPatch === "function") {
          const secKey = quizId === "en_listen" ? "listening" : "reading";
          const allCards = quizId === "en_listen" ? enListenCards : enReadCards;
          const wrongTags = [];
          let doneN = 0;
          let okN = 0;
          allCards.forEach((c) => {
            if (c.dataset.locked === "1") {
              doneN += 1;
              if (c.dataset.answeredCorrect === "1") okN += 1;
              else if (c.dataset.qTag) wrongTags.push(c.dataset.qTag);
            }
          });
          recordEnMetricsPatch({
            [secKey]: { done: doneN, correct: okN, total: allCards.length, wrong_tags: wrongTags },
          });
        }
        if ((quizId === "jp_voca" || quizId === "jp_read" || quizId === "jp_dlg" || quizId === "jp_qr") && typeof recordJpMetricsPatch === "function") {
          const secKey = quizId === "jp_voca" ? "vocab" : quizId === "jp_read" ? "reading" : "listening";
          const allCards = Array.from(document.querySelectorAll(`[data-quiz-card^="${quizId}-"]`));
          let doneN = 0;
          let okN = 0;
          allCards.forEach((c) => {
            if (c.dataset.locked === "1") {
              doneN += 1;
              if (c.dataset.answeredCorrect === "1") okN += 1;
            }
          });
          recordJpMetricsPatch({ [secKey]: { done: doneN, correct: okN, total: allCards.length } });
        }
      }
      updateQuizScore(quizId, persist);
    }
    document.querySelectorAll(".quiz-option").forEach((btn) => {
      const id = `${btn.dataset.quizId}-${btn.dataset.qIndex}`;
      if (savedQuiz[id] !== undefined && Number(btn.dataset.optIndex) === Number(savedQuiz[id])) {
        gradeQuizButton(btn, false);
      }
      btn.addEventListener("click", () => gradeQuizButton(btn, true));
    });

    // Keyword dictation blanks with lock-after-submit & persistence
    const savedBlanks = loadJSON(blanksKey, {});
    function normalizeBlank(val) {
      return String(val || "")
        .trim()
        .toLowerCase()
        .replace(/[.,!?;:"'()]+$/g, "")
        .replace(/\s+/g, " ");
    }
    function updateBlanksScore(allowAutoComplete = true) {
      const cards = document.querySelectorAll("[data-blank-card]");
      let correct = 0;
      cards.forEach((card) => {
        if (card.dataset.answeredCorrect === "1") correct += 1;
      });
      const el = document.getElementById("blanks-score");
      if (el) el.textContent = `${correct} / ${cards.length}`;
      maybeCompleteEnInput(allowAutoComplete);
    }
    function gradeBlank(idx, userRaw, persist) {
      const card = document.querySelector(`[data-blank-card="${idx}"]`);
      const input = document.querySelector(`[data-blank-input="${idx}"]`);
      const btn = document.querySelector(`[data-blank-check="${idx}"]`);
      if (!card || !input || !btn) return;
      if (card.dataset.locked === "1") return;
      const val = normalizeBlank(userRaw);
      if (!val) {
        if (persist) input.focus();
        return;
      }
      let accepted = [];
      try { accepted = JSON.parse(card.dataset.accepted || "[]"); } catch (_) {}
      const normAccepted = accepted.map(normalizeBlank);
      const ok = normAccepted.includes(val);
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = ok ? "1" : "0";
      input.value = String(userRaw).trim();
      input.disabled = true;
      btn.disabled = true;
      input.classList.remove("is-correct", "is-wrong");
      input.classList.add(ok ? "is-correct" : "is-wrong");
      const slot = card.querySelector(`[data-blank-slot="${idx}"]`);
      if (slot) slot.textContent = ok ? input.value : (card.dataset.answer || input.value);
      const fb = card.querySelector(".quiz-feedback");
      const verdict = card.querySelector(".quiz-verdict");
      if (fb && verdict) {
        fb.hidden = false;
        verdict.textContent = ok ? "拼写正确 ✓" : "再对照原文听一次：";
      }
      if (persist) {
        const trimmed = String(userRaw).trim();
        const next = loadJSON(blanksKey, {});
        next[idx] = trimmed;
        saveJSON(blanksKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "blanks",
          patch: { [idx]: trimmed },
        });
      }
      updateBlanksScore(persist);
    }
    document.querySelectorAll("[data-blank-check]").forEach((btn) => {
      const idx = btn.dataset.blankCheck;
      const input = document.querySelector(`[data-blank-input="${idx}"]`);
      if (savedBlanks[idx] !== undefined && savedBlanks[idx] !== "") {
        gradeBlank(idx, savedBlanks[idx], false);
      }
      btn.addEventListener("click", () => gradeBlank(idx, input ? input.value : "", true));
      if (input) {
        input.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            gradeBlank(idx, input.value, true);
          }
        });
      }
    });

    // TOEFL interactive transcript & targeted audio-slice replay
    let examAudioLocked = false;
    let examAudioPlayedOnce = false;
    let examMaxPlayedSec = 0;
    let lastTimeUpdateWallMs = 0;
    let setExamAudioLockedState = null;
    const quizItemMaxPlayed = new WeakMap();
    const quizItemLastWallMs = new WeakMap();
    const quizItemPlayedOnce = new WeakSet();
    function notifyExamAudioLocked() {
      const badge = document.getElementById("en-listen-exam-badge");
      if (!badge) return;
      badge.hidden = false;
      const span = badge.querySelector("span");
      if (span) {
        if (!span.dataset.baseText) span.dataset.baseText = span.textContent || "";
        span.textContent = "模考锁定中：暂不可拖动或重听片段，完成全部 4 题或点击「切回精听复盘」后解锁。";
        clearTimeout(notifyExamAudioLocked._t);
        notifyExamAudioLocked._t = setTimeout(() => {
          if (examAudioLocked && span.dataset.baseText) span.textContent = span.dataset.baseText;
        }, 2600);
      }
    }
    document.querySelectorAll(".quiz-item-audio").forEach((el) => {
      el.addEventListener("timeupdate", () => {
        if (!examAudioLocked || el.ended || el.paused || el.seeking) return;
        const nowSec = el.currentTime || 0;
        const nowWall = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        const prevMax = quizItemMaxPlayed.get(el) || 0;
        const prevWall = quizItemLastWallMs.get(el) || 0;
        const elapsedSec = prevWall > 0 ? Math.max(0, (nowWall - prevWall) / 1000) : 0;
        const allowedDelta = Math.max(2.0, elapsedSec * (el.playbackRate || 1) + 1.5);
        if (nowSec > prevMax && nowSec - prevMax <= allowedDelta) {
          quizItemMaxPlayed.set(el, nowSec);
        }
        quizItemLastWallMs.set(el, nowWall);
      });
      el.addEventListener("seeking", () => {
        if (!examAudioLocked) return;
        const maxSec = quizItemMaxPlayed.get(el) || 0;
        if (Math.abs((el.currentTime || 0) - maxSec) > 1.5) {
          try { el.currentTime = maxSec; } catch (_) {}
          notifyExamAudioLocked();
        }
      });
      el.addEventListener("ended", () => {
        if (examAudioLocked) quizItemPlayedOnce.add(el);
      });
      el.addEventListener("play", () => {
        const nowWall = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        quizItemLastWallMs.set(el, nowWall);
        if (examAudioLocked && quizItemPlayedOnce.has(el)) {
          el.pause();
          notifyExamAudioLocked();
        }
      });
      el.addEventListener("pause", () => {
        quizItemLastWallMs.set(el, 0);
      });
    });
    const primaryEnAudio = document.getElementById("primary-listening-audio");
    const toeflQuizGate = document.querySelector("details.toefl-quiz-gate");
    const toeflAudioDoneHint = document.getElementById("toefl-audio-done-hint");
    const toeflTranscriptList = document.getElementById("toefl-transcript-list");
    if (primaryEnAudio) {
      primaryEnAudio.addEventListener("ended", () => {
        if (toeflQuizGate) toeflQuizGate.dataset.audioCompleted = "true";
        if (toeflAudioDoneHint) toeflAudioDoneHint.hidden = false;
      });
      const toeflLines = toeflTranscriptList
        ? Array.from(toeflTranscriptList.querySelectorAll(".toefl-line, .ielts-line"))
        : [];
      const toeflLineBounds = toeflLines.map((el) => ({
        start: Number(el.dataset.start || "0"),
        end: Number(el.dataset.end || "0"),
      }));
      let activeLineIdx = -1;
      let repeatTargetStart = null;
      let repeatTargetEnd = null;
      let activeRepeatBtn = null;
      let activeRepeatIdleLabel = "复读本句";
      let activeRepeatItemIdx = null;
      let repeatRafId = null;

      function stopRepeatWatcher() {
        if (repeatRafId !== null) {
          cancelAnimationFrame(repeatRafId);
          repeatRafId = null;
        }
      }

      function clearRepeatState(finishedNormally = false) {
        stopRepeatWatcher();
        repeatTargetStart = null;
        repeatTargetEnd = null;
        const doneIdx = finishedNormally ? activeRepeatItemIdx : null;
        activeRepeatItemIdx = null;
        if (activeRepeatBtn) {
          activeRepeatBtn.classList.remove("is-repeating");
          activeRepeatBtn.textContent = activeRepeatIdleLabel;
          activeRepeatBtn = null;
        }
        if (doneIdx !== null && doneIdx !== undefined && doneIdx !== "") {
          startRepeatCountdown(doneIdx);
        }
      }

      function syncActiveLine(nowSec) {
        if (!toeflLines.length) return;
        let nextIdx = -1;
        for (let i = 0; i < toeflLineBounds.length; i++) {
          const b = toeflLineBounds[i];
          if (nowSec >= b.start && nowSec < b.end) {
            nextIdx = i;
            break;
          }
        }
        if (nextIdx === -1 && nowSec > 0 && nowSec >= toeflLineBounds[toeflLineBounds.length - 1].end) {
          nextIdx = toeflLineBounds.length - 1;
        }
        if (nextIdx === activeLineIdx) return;
        if (activeLineIdx >= 0 && toeflLines[activeLineIdx]) {
          toeflLines[activeLineIdx].classList.remove("is-active");
        }
        if (nextIdx >= 0 && toeflLines[nextIdx]) {
          toeflLines[nextIdx].classList.add("is-active");
        }
        activeLineIdx = nextIdx;
      }

      function startRepeatWatcher() {
        stopRepeatWatcher();
        if (repeatTargetEnd === null || primaryEnAudio.paused || primaryEnAudio.ended) return;
        const tick = () => {
          if (repeatTargetEnd === null || primaryEnAudio.paused || primaryEnAudio.ended) {
            repeatRafId = null;
            return;
          }
          const nowSec = primaryEnAudio.currentTime || 0;
          syncActiveLine(nowSec);
          if (nowSec >= repeatTargetEnd - 0.03) {
            clearRepeatState(true);
            primaryEnAudio.pause();
            return;
          }
          repeatRafId = requestAnimationFrame(tick);
        };
        repeatRafId = requestAnimationFrame(tick);
      }

      function seekAndPlay(startSec, endSecOrNull, btnOrNull, playingLabel = "复读中") {
        if (examAudioLocked) {
          notifyExamAudioLocked();
          return;
        }
        clearRepeatState(false);
        if (endSecOrNull !== null && btnOrNull) {
          repeatTargetStart = startSec;
          repeatTargetEnd = endSecOrNull;
          activeRepeatBtn = btnOrNull;
          activeRepeatItemIdx = btnOrNull.classList.contains("en-repeat-play-btn")
            ? (btnOrNull.dataset.repeatIdx ?? null)
            : null;
          activeRepeatIdleLabel = btnOrNull.dataset.idleLabel || btnOrNull.textContent || "复读本句";
          btnOrNull.dataset.idleLabel = activeRepeatIdleLabel;
          btnOrNull.classList.add("is-repeating");
          btnOrNull.textContent = playingLabel;
        }
        const startPlay = () => {
          try {
            primaryEnAudio.currentTime = Math.max(0, startSec);
          } catch (_) {}
          const p = primaryEnAudio.play();
          if (p && typeof p.catch === "function") p.catch(() => {});
          if (repeatTargetEnd !== null) startRepeatWatcher();
        };
        if (primaryEnAudio.readyState >= 1) {
          startPlay();
        } else {
          primaryEnAudio.addEventListener("loadedmetadata", startPlay, { once: true });
          primaryEnAudio.load();
        }
      }

      primaryEnAudio.addEventListener("play", () => {
        lastTimeUpdateWallMs = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        if (repeatTargetEnd !== null) startRepeatWatcher();
      });
      primaryEnAudio.addEventListener("pause", () => {
        lastTimeUpdateWallMs = 0;
        if (repeatTargetEnd !== null) clearRepeatState();
        else stopRepeatWatcher();
      });
      primaryEnAudio.addEventListener("seeked", () => {
        if (repeatTargetEnd === null) return;
        const nowSec = primaryEnAudio.currentTime || 0;
        const minBound = Math.max(0, (repeatTargetStart || 0) - 0.15);
        if (nowSec < minBound || nowSec >= repeatTargetEnd - 0.03) {
          clearRepeatState();
        }
      });
      primaryEnAudio.addEventListener("timeupdate", () => {
        const nowSec = primaryEnAudio.currentTime || 0;
        const nowWall = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        if (examAudioLocked && !primaryEnAudio.ended && !primaryEnAudio.paused && !primaryEnAudio.seeking) {
          const elapsedSec = lastTimeUpdateWallMs > 0 ? Math.max(0, (nowWall - lastTimeUpdateWallMs) / 1000) : 0;
          const allowedDelta = Math.max(2.0, elapsedSec * (primaryEnAudio.playbackRate || 1) + 1.5);
          if (nowSec > examMaxPlayedSec && nowSec - examMaxPlayedSec <= allowedDelta) {
            examMaxPlayedSec = nowSec;
          }
        }
        lastTimeUpdateWallMs = nowWall;
        syncActiveLine(nowSec);
        if (repeatTargetEnd !== null && nowSec >= repeatTargetEnd - 0.03) {
          clearRepeatState(true);
          primaryEnAudio.pause();
        }
      });
      primaryEnAudio.addEventListener("seeking", () => {
        if (!examAudioLocked) return;
        const target = primaryEnAudio.currentTime || 0;
        if (Math.abs(target - examMaxPlayedSec) > 1.2) {
          try { primaryEnAudio.currentTime = examMaxPlayedSec; } catch (_) {}
          notifyExamAudioLocked();
        }
      });
      primaryEnAudio.addEventListener("ended", () => {
        clearRepeatState();
        if (activeLineIdx >= 0 && toeflLines[activeLineIdx]) {
          toeflLines[activeLineIdx].classList.remove("is-active");
        }
        activeLineIdx = -1;
        if (examAudioLocked) {
          examAudioPlayedOnce = true;
        }
      });
      primaryEnAudio.addEventListener("play", () => {
        if (examAudioLocked && examAudioPlayedOnce) {
          primaryEnAudio.pause();
          notifyExamAudioLocked();
        }
      });

      document.querySelectorAll(".quiz-replay-btn").forEach((btn) => {
        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const startSec = Number(btn.dataset.replayStart || "0");
          const endSec = Number(btn.dataset.replayEnd || "0");
          if (!(endSec > startSec)) return;
          if (activeRepeatBtn === btn && !primaryEnAudio.paused) {
            primaryEnAudio.pause();
            clearRepeatState();
            return;
          }
          seekAndPlay(startSec, endSec, btn, "片段重听中...");
        });
      });

      if (toeflTranscriptList) {
        toeflLines.forEach((lineEl) => {
          const startSec = Number(lineEl.dataset.start || "0");
          lineEl.addEventListener("click", () => {
            seekAndPlay(startSec, null, null);
          });
          lineEl.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" || ev.key === " ") {
              ev.preventDefault();
              seekAndPlay(startSec, null, null);
            }
          });
        });

        toeflTranscriptList.querySelectorAll(".toefl-repeat-btn, .ielts-repeat-btn").forEach((btn) => {
          btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            const startSec = Number(btn.dataset.start || "0");
            const endSec = Number(btn.dataset.end || "0");
            if (activeRepeatBtn === btn && !primaryEnAudio.paused) {
              primaryEnAudio.pause();
              clearRepeatState();
              return;
            }
            seekAndPlay(startSec, endSec, btn, "复读中");
          });
        });
      }
    }

    const paraHighlightTimers = new WeakMap();
    document.querySelectorAll("[data-jump-para]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const paraNum = String(btn.dataset.jumpPara || "").trim();
        if (!paraNum) return;
        const paraEl = document.getElementById(`reading-para-${paraNum}`);
        if (!paraEl) return;
        paraEl.scrollIntoView({ behavior: "smooth", block: "center" });
        paraEl.classList.add("para-highlight");
        const prevTimer = paraHighlightTimers.get(paraEl);
        if (prevTimer) clearTimeout(prevTimer);
        paraHighlightTimers.set(
          paraEl,
          setTimeout(() => {
            paraEl.classList.remove("para-highlight");
            paraHighlightTimers.delete(paraEl);
          }, 2000)
        );
      });
    });

    // Japanese reading Furigana toggle (strictly scoped to #jp-reading-box; never touches kanji_reading vocab!)
    const jpReadBox = document.getElementById("jp-reading-box");
    const toggleJpReadRuby = document.getElementById("toggle-jp-read-ruby");
    if (toggleJpReadRuby && jpReadBox) {
      toggleJpReadRuby.addEventListener("click", () => {
        const nowHidden = jpReadBox.classList.toggle("hide-ruby");
        toggleJpReadRuby.classList.toggle("active", !nowHidden);
        toggleJpReadRuby.setAttribute("aria-pressed", nowHidden ? "false" : "true");
        toggleJpReadRuby.textContent = nowHidden ? "假名注音：关" : "假名注音：开";
      });
    }

    // Japanese dialogue toggles & Web Speech TTS
    const dlgBox = document.getElementById("jp-dialogue-box");
    const toggleRuby = document.getElementById("toggle-ruby");
    const toggleJpCn = document.getElementById("toggle-jp-cn");
    if (toggleRuby && dlgBox) {
      toggleRuby.addEventListener("click", () => {
        const hide = dlgBox.classList.toggle("hide-ruby");
        toggleRuby.classList.toggle("active", !hide);
        toggleRuby.textContent = hide ? "假名注音：关" : "假名注音：开";
      });
    }
    if (toggleJpCn && dlgBox) {
      let showCn = false;
      toggleJpCn.addEventListener("click", () => {
        showCn = !showCn;
        toggleJpCn.classList.toggle("active", showCn);
        toggleJpCn.textContent = showCn ? "中文与语法提示：开" : "中文与语法提示：关";
        dlgBox.querySelectorAll(".jp-cn, .jp-note").forEach((el) => {
          el.hidden = !showCn;
        });
      });
    }
    let jpAudio = null;
    let jpPlaylistTimer = null;
    let jpPlaybackSeq = 0;
    let jpActiveUtter = null;
    function clearJpPlaybackUI() {
      jpPlaybackSeq += 1;
      if (jpPlaylistTimer) {
        clearTimeout(jpPlaylistTimer);
        jpPlaylistTimer = null;
      }
      if (jpAudio) {
        jpAudio.onended = null;
        jpAudio.onerror = null;
        try { jpAudio.pause(); } catch (_) {}
        jpAudio = null;
      }
      if (jpActiveUtter) {
        jpActiveUtter.onend = null;
        jpActiveUtter.onerror = null;
        jpActiveUtter = null;
      }
      if ("speechSynthesis" in window) {
        try { window.speechSynthesis.cancel(); } catch (_) {}
      }
      document.querySelectorAll(".jp-line.is-speaking").forEach((el) => el.classList.remove("is-speaking"));
      document.querySelectorAll(".tts-btn.is-playing, .tts-mini.is-playing, .qr-option-row.is-playing").forEach((el) => el.classList.remove("is-playing"));
    }
    function speakJP(text, rate, seq, onDone) {
      const activeSeq = seq ?? jpPlaybackSeq;
      if (!("speechSynthesis" in window) || !text) {
        if (activeSeq === jpPlaybackSeq && onDone) onDone();
        return;
      }
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = "ja-JP";
      utter.rate = rate || 1.0;
      const voices = window.speechSynthesis.getVoices();
      const jpVoice = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("ja"));
      if (jpVoice) utter.voice = jpVoice;
      let settled = false;
      const finish = () => {
        if (settled || activeSeq !== jpPlaybackSeq) return;
        settled = true;
        if (jpActiveUtter === utter) jpActiveUtter = null;
        if (onDone) onDone();
      };
      jpActiveUtter = utter;
      utter.onend = finish;
      utter.onerror = finish;
      try {
        window.speechSynthesis.speak(utter);
      } catch (_) {
        finish();
      }
    }
    function playClip(src, rate, lineIdx, onDone, onFail, seq) {
      const activeSeq = seq ?? jpPlaybackSeq;
      const cacheBusted = src.includes("?") ? src : `${src}?v=${encodeURIComponent(RUN_DATE)}`;
      const audio = new Audio(cacheBusted);
      jpAudio = audio;
      audio.playbackRate = rate || 1.0;
      if ("preservesPitch" in audio) audio.preservesPitch = true;
      const lineEl = lineIdx !== undefined && lineIdx !== null
        ? document.querySelector(`.jp-line[data-dlg-line="${lineIdx}"]`)
        : null;
      if (lineEl) lineEl.classList.add("is-speaking");
      let settled = false;
      const doneOnce = () => {
        if (settled || activeSeq !== jpPlaybackSeq) return;
        settled = true;
        if (lineEl) lineEl.classList.remove("is-speaking");
        if (onDone) onDone();
      };
      const failOnce = () => {
        if (settled || activeSeq !== jpPlaybackSeq) return;
        settled = true;
        if (lineEl) lineEl.classList.remove("is-speaking");
        if (onFail) onFail();
      };
      audio.onended = doneOnce;
      audio.onerror = failOnce;
      const p = audio.play();
      if (p && typeof p.catch === "function") {
        p.catch(failOnce);
      }
    }
    document.querySelectorAll("[data-tts-text]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rate = Number(btn.dataset.ttsRate || "1.0");
        const text = btn.dataset.ttsText || "";
        const playlistRaw = btn.dataset.audioPlaylist || "";
        const audioSrc = btn.dataset.audioSrc || "";
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        const seq = jpPlaybackSeq;
        if (playlistRaw) {
          let queue = [];
          try { queue = JSON.parse(playlistRaw); } catch (_) {}
          if (Array.isArray(queue) && queue.length) {
            btn.classList.add("is-playing");
            let pos = 0;
            const step = () => {
              if (seq !== jpPlaybackSeq) return;
              if (pos >= queue.length) {
                btn.classList.remove("is-playing");
                return;
              }
              const entry = queue[pos];
              pos += 1;
              playClip(
                entry.src,
                rate,
                entry.line,
                () => {
                  if (seq !== jpPlaybackSeq) return;
                  jpPlaylistTimer = setTimeout(() => { if (seq === jpPlaybackSeq) step(); }, 360);
                },
                () => {
                  if (seq !== jpPlaybackSeq) return;
                  clearJpPlaybackUI();
                  speakJP(text, rate, jpPlaybackSeq);
                },
                seq
              );
            };
            step();
            return;
          }
        }
        if (audioSrc) {
          btn.classList.add("is-playing");
          playClip(
            audioSrc,
            rate,
            btn.dataset.dlgLine,
            () => { if (seq === jpPlaybackSeq) btn.classList.remove("is-playing"); },
            () => {
              if (seq !== jpPlaybackSeq) return;
              clearJpPlaybackUI();
              speakJP(text, rate, jpPlaybackSeq);
            },
            seq
          );
          return;
        }
        speakJP(text, rate, seq);
      });
    });

    // Sequential blind-audio player for JLPT 即時応答 (prompt -> opt 0 -> opt 1 -> opt 2)
    document.querySelectorAll("[data-qr-play-all]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wasPlaying = btn.classList.contains("is-playing");
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        if (wasPlaying) return;
        let items = [];
        try { items = JSON.parse(btn.dataset.qrPlaylist || "[]"); } catch (_) {}
        if (!Array.isArray(items) || !items.length) return;
        const seq = jpPlaybackSeq;
        btn.classList.add("is-playing");
        const qIdx = btn.dataset.qrPlayAll;
        let pos = 0;
        const step = () => {
          if (seq !== jpPlaybackSeq) return;
          if (pos >= items.length) {
            clearJpPlaybackUI();
            return;
          }
          const entry = items[pos];
          const optIdx = pos - 1;
          pos += 1;
          document.querySelectorAll(".qr-option-row.is-playing").forEach((el) => el.classList.remove("is-playing"));
          if (entry.kind === "opt") {
            const optBtn = document.querySelector(`[data-qr-opt-audio="${qIdx}-${optIdx}"]`);
            if (optBtn && optBtn.closest(".qr-option-row")) {
              optBtn.closest(".qr-option-row").classList.add("is-playing");
            }
          }
          const onDone = () => {
            if (seq !== jpPlaybackSeq) return;
            jpPlaylistTimer = setTimeout(() => { if (seq === jpPlaybackSeq) step(); }, 450);
          };
          if (entry.src) {
            playClip(entry.src, 1.0, null, onDone, () => {
              if (seq !== jpPlaybackSeq) return;
              speakJP(entry.text, 1.0, seq, onDone);
            }, seq);
          } else {
            speakJP(entry.text, 1.0, seq, onDone);
          }
        };
        step();
      });
    });

    // Japanese phonetics minimal-pair grading with lock-after-submit
    const savedPhon = loadJSON(phonKey, {});
    function updatePhonScore(allowAutoComplete = true) {
      const cards = document.querySelectorAll("[data-phon-card]");
      let correct = 0;
      cards.forEach((card) => {
        if (card.dataset.answeredCorrect === "1") correct += 1;
      });
      const el = document.getElementById("phon-score");
      if (el) el.textContent = `${correct} / ${cards.length}`;
      maybeCompleteJpInput(allowAutoComplete);
    }
    function gradePhonButton(btn, persist) {
      const idx = btn.dataset.phonIdx;
      const isTarget = btn.dataset.isTarget === "1";
      const card = document.querySelector(`[data-phon-card="${idx}"]`);
      if (!card) return;
      if (card.dataset.locked === "1") return;
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = isTarget ? "1" : "0";
      card.querySelectorAll(".phon-choice").forEach((el) => {
        el.classList.remove("is-correct", "is-wrong");
        el.disabled = true;
        if (el.dataset.isTarget === "1") el.classList.add("is-correct");
        else if (el === btn) el.classList.add("is-wrong");
      });
      const fb = card.querySelector(".quiz-feedback");
      const verdict = card.querySelector(".quiz-verdict");
      if (fb && verdict) {
        fb.hidden = false;
        verdict.textContent = isTarget ? "辨音准确 ✓" : "听混啦，对比下方长/促音差异：";
      }
      if (persist) {
        const val = isTarget ? "1" : "0";
        const next = loadJSON(phonKey, {});
        next[idx] = val;
        saveJSON(phonKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "phon",
          patch: { [idx]: val },
        });
        if (typeof recordJpMetricsPatch === "function") {
          const allPhon = Array.from(document.querySelectorAll("[data-phon-card]"));
          const doneN = allPhon.filter((c) => c.dataset.locked === "1").length;
          const okN = allPhon.filter((c) => c.dataset.answeredCorrect === "1").length;
          recordJpMetricsPatch({ phon: { done: doneN, correct: okN, total: allPhon.length } });
        }
      }
      updatePhonScore(persist);
    }
    document.querySelectorAll(".phon-choice").forEach((btn) => {
      const idx = btn.dataset.phonIdx;
      if (savedPhon[idx] !== undefined && btn.dataset.isTarget === savedPhon[idx]) {
        gradePhonButton(btn, false);
      }
      btn.addEventListener("click", () => gradePhonButton(btn, true));
    });

    renderReviewQueue();

    // Japanese Cheat-Sheet Drawer tab switcher
    document.querySelectorAll("[data-cheat-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.cheatTab;
        document.querySelectorAll("[data-cheat-tab]").forEach((b) => {
          const on = b.dataset.cheatTab === key;
          b.classList.toggle("active", on);
          b.setAttribute("aria-selected", on ? "true" : "false");
        });
        document.querySelectorAll("[data-cheat-panel]").forEach((p) => {
          p.hidden = p.dataset.cheatPanel !== key;
        });
      });
    });

    // Japanese Word-Order Builder (JLPT 文の組み立て: ___ ___ ★ ___)
    const savedBuilder = loadJSON(builderKey, {});
    const builderSelected = {};
    const jpBuilderPoolBtnMap = new Map();
    function maybeCompleteJpGrammar(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getJpGrammarProgress().allDone) {
        markTaskCompleted("jp_grammar");
      }
    }
    function updateBuilderScore() {
      let ok = 0;
      jpBuilderCards.forEach((c) => {
        if (c.dataset.answeredCorrect === "1") ok += 1;
      });
      const el = document.getElementById("jp-builder-score");
      if (el) el.textContent = `${ok} / ${jpBuilderCards.length}`;
    }
    function getBuilderTargetLen(card) {
      try {
        const arr = JSON.parse(card.dataset.targetChunks || "[]");
        return Array.isArray(arr) ? arr.length : 4;
      } catch (_) {
        return 4;
      }
    }
    function renderBuilderSlots(idx) {
      const card = document.querySelector(`[data-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-builder-slots="${idx}"]`);
      const poolMap = jpBuilderPoolBtnMap.get(String(idx));
      if (!card || !slotsEl || !poolMap) return;
      const total = getBuilderTargetLen(card);
      const starIdx = Number(card.dataset.starIndex ?? 2);
      const order = Array.isArray(builderSelected[idx]) ? builderSelected[idx] : [];
      const selectedSet = new Set(order.filter((v) => v !== null && v !== undefined));
      slotsEl.innerHTML = "";
      for (let pos = 0; pos < total; pos += 1) {
        const origIdx = order[pos];
        const isFilled = origIdx !== null && origIdx !== undefined;
        const slotBtn = document.createElement("button");
        slotBtn.type = "button";
        slotBtn.className = "jlpt-slot" + (pos === starIdx ? " is-star" : "") + (isFilled ? " is-filled" : "");
        slotBtn.dataset.slotPos = String(pos);
        const badge = document.createElement("span");
        badge.className = "jlpt-slot-num";
        badge.textContent = pos === starIdx ? "★" : String(pos + 1);
        slotBtn.appendChild(badge);
        if (isFilled) {
          const srcBtn = poolMap.get(Number(origIdx));
          const labelSpan = document.createElement("span");
          labelSpan.textContent = srcBtn ? (srcBtn.querySelector("span:last-child")?.textContent || srcBtn.textContent) : "";
          slotBtn.appendChild(labelSpan);
          slotBtn.addEventListener("click", () => {
            if (card.dataset.locked === "1") return;
            builderSelected[idx][pos] = null;
            renderBuilderSlots(idx);
          });
        }
        slotsEl.appendChild(slotBtn);
      }
      poolMap.forEach((btn, chipIdx) => {
        btn.disabled = selectedSet.has(chipIdx);
        btn.classList.toggle("is-used", selectedSet.has(chipIdx));
      });
      const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
      if (tipEl && order.every((v) => v !== null && v !== undefined) && order.length === total) {
        tipEl.hidden = true;
      }
    }
    function gradeBuilderCard(idx, selectedIndices, persist) {
      const card = document.querySelector(`[data-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-builder-slots="${idx}"]`);
      const checkBtn = document.querySelector(`[data-builder-check="${idx}"]`);
      const fb = document.querySelector(`[data-builder-feedback="${idx}"]`);
      if (!card || !slotsEl || !checkBtn || !fb) return;
      if (card.dataset.locked === "1") return;
      let targetChunks = [];
      try { targetChunks = JSON.parse(card.dataset.targetChunks || "[]"); } catch (_) {}
      const order = Array.isArray(selectedIndices) ? selectedIndices.map(Number) : [];
      if (order.length !== targetChunks.length || !targetChunks.length || order.some((n) => !Number.isInteger(n) || n < 0 || n >= targetChunks.length)) return;
      builderSelected[idx] = order;
      renderBuilderSlots(idx);

      const userChunks = order.map((origIdx) => targetChunks[origIdx] || "");
      let acceptedOrders = [];
      try { acceptedOrders = JSON.parse(card.dataset.acceptedOrders || "[]"); } catch (_) {}
      let swappableGroups = [];
      try { swappableGroups = JSON.parse(card.dataset.swappableGroups || "[]"); } catch (_) {}
      const gradeRes = window.__SYNC_MERGE__?.gradeJpBuilderOrder
        ? window.__SYNC_MERGE__.gradeJpBuilderOrder(userChunks, targetChunks, acceptedOrders, swappableGroups)
        : (() => {
            const exact = userChunks.length === targetChunks.length && userChunks.every((c, i) => c === targetChunks[i]);
            const alt = !exact && Array.isArray(acceptedOrders) && acceptedOrders.some(
              (a) => Array.isArray(a) && a.length === userChunks.length && (a.every((c, i) => String(c) === userChunks[i]) || a.join("") === userChunks.join(""))
            );
            const std = targetChunks.join("");
            return {
              isOk: exact || alt,
              message: exact ? "语序完全正确 ✓" : (alt ? `语法正确！推荐语序：${std}` : "语序有误：请核对句首/句尾接续与助词搭配"),
            };
          })();
      const isOk = Boolean(gradeRes.isOk);
      const starLetter = String(card.dataset.starLetter || "").trim();

      card.dataset.locked = "1";
      card.dataset.answeredCorrect = isOk ? "1" : "0";
      slotsEl.classList.remove("is-correct", "is-wrong");
      slotsEl.classList.add(isOk ? "is-correct" : "is-wrong");
      checkBtn.disabled = true;
      const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
      if (tipEl) tipEl.hidden = true;
      const verdict = fb.querySelector(".quiz-verdict");
      if (verdict) {
        verdict.textContent = starLetter ? `${gradeRes.message} ｜ ★ = ${starLetter}` : gradeRes.message;
      }
      fb.hidden = false;
      if (persist) {
        const next = loadJSON(builderKey, {});
        next[idx] = order;
        saveJSON(builderKey, next);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_builder", patch: { [idx]: order } });
        if (typeof recordJpMetricsPatch === "function") {
          const doneN = jpBuilderCards.filter((c) => c.dataset.locked === "1").length;
          const okN = jpBuilderCards.filter((c) => c.dataset.answeredCorrect === "1").length;
          recordJpMetricsPatch({ builder: { done: doneN, correct: okN, total: jpBuilderCards.length } });
        }
        maybeCompleteJpGrammar(true);
      } else {
        maybeCompleteJpGrammar(false);
      }
      updateBuilderScore();
    }
    jpBuilderCards.forEach((card) => {
      const idx = card.dataset.builderCard;
      const total = getBuilderTargetLen(card);
      builderSelected[idx] = new Array(total).fill(null);
      const poolMap = new Map();
      jpBuilderPoolBtnMap.set(String(idx), poolMap);
      const poolEl = document.querySelector(`[data-builder-pool="${idx}"]`);
      if (poolEl) {
        poolEl.querySelectorAll("[data-builder-chip]").forEach((btn) => {
          poolMap.set(Number(btn.dataset.chunkOrigIdx), btn);
          btn.addEventListener("click", () => {
            if (card.dataset.locked === "1") return;
            const origIdx = Number(btn.dataset.chunkOrigIdx);
            if (builderSelected[idx].includes(origIdx)) return;
            const emptyPos = builderSelected[idx].findIndex((v) => v === null || v === undefined);
            if (emptyPos === -1) return;
            builderSelected[idx][emptyPos] = origIdx;
            renderBuilderSlots(idx);
          });
        });
      }
      renderBuilderSlots(idx);
      const resetBtn = document.querySelector(`[data-builder-reset="${idx}"]`);
      if (resetBtn) {
        resetBtn.addEventListener("click", () => {
          card.dataset.locked = "";
          card.dataset.answeredCorrect = "";
          builderSelected[idx] = new Array(total).fill(null);
          const slotsEl = document.querySelector(`[data-builder-slots="${idx}"]`);
          if (slotsEl) slotsEl.classList.remove("is-correct", "is-wrong");
          const checkBtn = document.querySelector(`[data-builder-check="${idx}"]`);
          if (checkBtn) checkBtn.disabled = false;
          const fb = document.querySelector(`[data-builder-feedback="${idx}"]`);
          if (fb) fb.hidden = true;
          const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
          if (tipEl) tipEl.hidden = true;
          renderBuilderSlots(idx);
          const next = loadJSON(builderKey, {});
          delete next[idx];
          saveJSON(builderKey, next);
          syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_builder", patch: { [idx]: null } });
          updateBuilderScore();
          renderTaskSubProgress();
        });
      }
      const checkBtn = document.querySelector(`[data-builder-check="${idx}"]`);
      if (checkBtn) {
        checkBtn.addEventListener("click", () => {
          const filled = (builderSelected[idx] || []).filter((v) => v !== null && v !== undefined);
          if (filled.length < total) {
            const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
            if (tipEl) tipEl.hidden = false;
            return;
          }
          gradeBuilderCard(idx, builderSelected[idx], true);
        });
      }
      if (Array.isArray(savedBuilder[idx]) && savedBuilder[idx].length === total) {
        gradeBuilderCard(idx, savedBuilder[idx], false);
      }
    });

    // Japanese Particle Cloze (jp_particle_cloze)
    const savedCloze = loadJSON(clozeKey, {});
    function updateClozeScore() {
      const cards = document.querySelectorAll("[data-cloze-card]");
      let ok = 0;
      cards.forEach((c) => {
        if (c.dataset.answeredCorrect === "1") ok += 1;
      });
      const el = document.getElementById("jp-cloze-score");
      if (el) el.textContent = `${ok} / ${cards.length}`;
    }
    function gradeClozePill(btn, persist) {
      const cIdx = btn.dataset.clozeCardIdx;
      const slot = btn.dataset.clozeSlot;
      const opt = btn.dataset.clozeOpt;
      const ans = btn.dataset.clozeAns;
      const group = document.querySelector(`[data-cloze-group="${cIdx}-${slot}"]`);
      const card = document.querySelector(`[data-cloze-card="${cIdx}"]`);
      if (!group || !card || group.dataset.locked === "1") return;
      group.dataset.locked = "1";
      group.dataset.slotOk = opt === ans ? "1" : "0";
      group.querySelectorAll(".cloze-pill").forEach((p) => {
        p.disabled = true;
        if (p.dataset.clozeOpt === ans) p.classList.add("is-correct");
        else if (p === btn) p.classList.add("is-wrong");
      });
      const totalSlots = Number(card.dataset.slotTotal || "1");
      const allGroups = Array.from(card.querySelectorAll("[data-cloze-group]"));
      const lockedGroups = allGroups.filter((g) => g.dataset.locked === "1");
      if (lockedGroups.length === totalSlots) {
        const allOk = allGroups.every((g) => g.dataset.slotOk === "1");
        card.dataset.answeredCorrect = allOk ? "1" : "0";
        const fb = document.querySelector(`[data-cloze-feedback="${cIdx}"]`);
        if (fb) {
          const verdict = fb.querySelector(".quiz-verdict");
          if (verdict) verdict.textContent = allOk ? "助词全部精准 ✓" : "有空位选混啦，对照下方核心意象：";
          fb.hidden = false;
        }
        updateClozeScore();
      }
      if (persist) {
        const keyId = `${cIdx}-${slot}`;
        const next = loadJSON(clozeKey, {});
        next[keyId] = opt;
        saveJSON(clozeKey, next);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_cloze", patch: { [keyId]: opt } });
        if (lockedGroups.length === totalSlots) {
          if (typeof recordJpMetricsPatch === "function") {
            const doneN = jpClozeCards.filter((c) => c.dataset.answeredCorrect === "0" || c.dataset.answeredCorrect === "1").length;
            const okN = jpClozeCards.filter((c) => c.dataset.answeredCorrect === "1").length;
            recordJpMetricsPatch({ cloze: { done: doneN, correct: okN, total: jpClozeCards.length } });
          }
          maybeCompleteJpGrammar(true);
        }
      } else if (lockedGroups.length === totalSlots) {
        maybeCompleteJpGrammar(false);
      }
    }
    document.querySelectorAll(".cloze-pill").forEach((btn) => {
      const keyId = `${btn.dataset.clozeCardIdx}-${btn.dataset.clozeSlot}`;
      if (savedCloze[keyId] !== undefined && btn.dataset.clozeOpt === savedCloze[keyId]) {
        gradeClozePill(btn, false);
      }
      btn.addEventListener("click", () => gradeClozePill(btn, true));
    });

    // Offline N5 Conjugation & Grammar 3-Second Reflex Drill (#jp-conjugation-drill)
    let jpDrillWeek = Number(JAPANESE_WEEK || 1);
    let jpDrillMode = "mcq";
    let jpDrillTimerOn = true;
    let jpDrillRoundRecorded = false;
    let jpDrillPaceId = null;
    let jpDrillQueue = [];
    let jpDrillIndex = 0;
    let jpDrillFirstCorrect = 0;
    let jpDrillFirstAttempted = 0;
    let jpDrillAnsweredCurrent = false;
    let jpDrillLastOutcome = null;

    function pickRand(arr) {
      return arr[Math.floor(Math.random() * arr.length)];
    }
    function shuffleCopy(arr) {
      const copy = arr.slice();
      for (let i = copy.length - 1; i > 0; i -= 1) {
        const j = Math.floor(Math.random() * (i + 1));
        const tmp = copy[i];
        copy[i] = copy[j];
        copy[j] = tmp;
      }
      return copy;
    }
    function stripReadingHint(text) {
      return String(text || "").replace(/\(.*?\)|（.*?）/g, "").trim();
    }
    function buildDrillChoices(ans, rawWrong, backupPool) {
      const ansKey = stripReadingHint(ans);
      const seenKeys = new Set([ansKey]);
      const distractors = [];
      for (const cand of [...rawWrong, ...(backupPool || [])]) {
        const s = String(cand || "").trim();
        const k = stripReadingHint(s);
        if (!s || !k || seenKeys.has(k)) continue;
        seenKeys.add(k);
        distractors.push(s);
        if (distractors.length >= 3) break;
      }
      return shuffleCopy([ans, ...distractors]);
    }
    const jpDrillHistoryKey = "db_jp_drill_history";
    function loadDrillHistory() {
      const raw = loadJSON(jpDrillHistoryKey, { seen: {}, wrong: {} });
      const cutoff = addDays(RUN_DATE, -7);
      const seen = {};
      if (raw && raw.seen && typeof raw.seen === "object") {
        Object.entries(raw.seen).forEach(([k, dt]) => {
          if (typeof dt === "string" && dt >= cutoff && dt <= RUN_DATE) {
            seen[k] = dt;
          }
        });
      }
      const wrong = raw && raw.wrong && typeof raw.wrong === "object" ? { ...raw.wrong } : {};
      return { seen, wrong };
    }
    function recordDrillOutcome(drillKey, isOk) {
      if (!drillKey) return;
      const hist = loadDrillHistory();
      if (isOk) {
        hist.seen[drillKey] = RUN_DATE;
        delete hist.wrong[drillKey];
      } else {
        hist.wrong[drillKey] = true;
      }
      saveJSON(jpDrillHistoryKey, hist);
    }
    function buildDrillQuestion(weekMode) {
      const w = weekMode === 4 ? (1 + Math.floor(Math.random() * 4)) : weekMode;
      if (w === 1) {
        const v = pickRand(JP_VERB_BANK);
        const specs = [
          { target: "礼貌肯定（ます形）", ans: v.masu, wrong: [v.masen, v.mashita, v.te] },
          { target: "礼貌否定（ません）", ans: v.masen, wrong: [v.masu, v.mashita, v.nai] },
          { target: "礼貌过去（ました）", ans: v.mashita, wrong: [v.masu, v.masen, v.ta] },
        ];
        const sp = pickRand(specs);
        return {
          drillKey: `${v.dict}::${sp.target}`,
          badge: "W1 动词礼貌体",
          prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
          target: `请变出：${sp.target}`,
          answer: sp.ans,
          choices: buildDrillChoices(sp.ans, sp.wrong, [v.masu, v.masen, v.mashita, v.te, v.nai, v.ta]),
          tts: stripReadingHint(sp.ans),
          tip: `${v.grp}动词：${v.dict} → ${sp.ans}`,
        };
      }
      if (w === 2) {
        const a = pickRand(JP_ADJ_BANK);
        const specs = [
          { target: "现在否定", ans: a.neg, wrong: [a.pres, a.past, a.pastNeg] },
          { target: "过去肯定", ans: a.past, wrong: [a.pres, a.neg, a.pastNeg] },
          { target: "过去否定", ans: a.pastNeg, wrong: [a.pres, a.neg, a.past] },
        ];
        const sp = pickRand(specs);
        return {
          drillKey: `${a.word}::${sp.target}`,
          badge: `W2 ${a.kind}`,
          prompt: `${a.word}（${a.cn}）`,
          target: `请变出：${sp.target}`,
          answer: sp.ans,
          choices: buildDrillChoices(sp.ans, sp.wrong, [a.pres, a.neg, a.past, a.pastNeg]),
          tts: sp.ans,
          tip: a.kind === "い形" ? "い形：否定くない / 过去かった / 过否くなかった" : "な形：否定じゃありません / 过去でした / 过否じゃありませんでした",
        };
      }
      if (w === 3) {
        const v = pickRand(JP_VERB_BANK);
        if (Math.random() < 0.35) {
          const allGrps = ["一类动词", "二类动词", "三类动词"];
          const ansGrp = `${v.grp}动词`;
          return {
            drillKey: `${v.dict}::动词分类`,
            badge: "W3 动词分类反射",
            prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
            target: "1 秒判断它属于哪一类动词：",
            answer: ansGrp,
            choices: allGrps,
            tts: v.dict,
            tip: `${v.dict} 是 ${ansGrp}，ます形为 ${v.masu}，て形为 ${v.te}。`,
          };
        }
        const rawWrong = [
          v.dict.slice(0, -1) + "て",
          v.dict.slice(0, -1) + "って",
          v.dict.slice(0, -1) + "んで",
          v.dict.slice(0, -1) + "いて",
          v.ta,
          v.nai,
        ];
        return {
          drillKey: `${v.dict}::て形`,
          badge: "W3 动词て形",
          prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
          target: "请变出：て形（连接 / てください）",
          answer: v.te,
          choices: buildDrillChoices(v.te, rawWrong, [v.masu, v.masen, v.mashita]),
          tts: stripReadingHint(v.te),
          tip: `${v.grp}动词：${v.dict} → ${v.te}`,
        };
      }
      const v = pickRand(JP_VERB_BANK);
      const useNai = Math.random() < 0.5;
      const ans = useNai ? v.nai : v.ta;
      const wrongPool = useNai
        ? [v.masen, v.te, v.ta, v.dict.slice(0, -1) + "ない"]
        : [v.te, v.mashita, v.nai, v.dict.slice(0, -1) + "た"];
      return {
        drillKey: `${v.dict}::${useNai ? "ない形" : "た形"}`,
        badge: useNai ? "W4 ない形" : "W4 た形",
        prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
        target: useNai ? "请变出：ない形（简体否定 / ないでください）" : "请变出：た形（经验・たり）",
        answer: ans,
        choices: buildDrillChoices(ans, wrongPool, [v.masu, v.masen, v.mashita]),
        tts: stripReadingHint(ans),
        tip: `${v.grp}动词：${v.dict} → ${ans}`,
      };
    }
    function buildDedupedDrillRound(weekMode, count = 10) {
      const hist = loadDrillHistory();
      const roundKeys = new Set();
      const fallbackKeys = new Set();
      const fresh = [];
      const fallbackSeen = [];
      const maxAttempts = count * 20;
      for (let attempt = 0; attempt < maxAttempts && fresh.length < count; attempt += 1) {
        const q = buildDrillQuestion(weekMode);
        const key = q.drillKey || `${q.prompt}::${q.target}`;
        if (roundKeys.has(key)) continue;
        const recentlySeen = Boolean(hist.seen[key]) && !hist.wrong[key];
        if (!recentlySeen) {
          roundKeys.add(key);
          fresh.push(q);
        } else if (fallbackSeen.length < count && !fallbackKeys.has(key)) {
          fallbackKeys.add(key);
          fallbackSeen.push(q);
        }
      }
      const picked = [...fresh];
      for (const q of fallbackSeen) {
        if (picked.length >= count) break;
        const key = q.drillKey || `${q.prompt}::${q.target}`;
        if (roundKeys.has(key)) continue;
        roundKeys.add(key);
        picked.push(q);
      }
      return picked;
    }
    function updateDrillStatsUI(deltaSolved = 0, deltaCorrect = 0, deltaRounds = 0) {
      const saved = getJpDrillStats();
      const next = {
        solved: Number(saved.solved || 0) + deltaSolved,
        correct: Number(saved.correct || 0) + deltaCorrect,
        rounds_completed: Number(saved.rounds_completed || 0) + deltaRounds,
      };
      if (deltaSolved || deltaCorrect || deltaRounds) {
        jpDrillStatsCache = next;
        saveJSON(jpDrillKey, next);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_drill", patch: next });
      }
      const statEl = document.getElementById("jp-drill-daily-stat");
      if (statEl) statEl.textContent = `今日已刷 ${next.solved} 题（对 ${next.correct}）`;
      const progEl = document.getElementById("drill-round-progress");
      if (progEl) progEl.textContent = jpDrillQueue.length ? `第 ${Math.min(jpDrillIndex + 1, jpDrillQueue.length)} / ${jpDrillQueue.length} 题` : "本轮已通关";
      const accEl = document.getElementById("drill-round-accuracy");
      if (accEl) accEl.textContent = `本轮首次正确：${jpDrillFirstCorrect} / ${jpDrillFirstAttempted}`;
    }
    function stopDrillPaceBar(resetToFull = false) {
      if (jpDrillPaceId) {
        clearInterval(jpDrillPaceId);
        jpDrillPaceId = null;
      }
      if (resetToFull) {
        const fill = document.getElementById("drill-pace-fill");
        if (fill) fill.style.width = jpDrillTimerOn ? "100%" : "0%";
      }
    }
    function startDrillPaceBar() {
      stopDrillPaceBar(false);
      const fill = document.getElementById("drill-pace-fill");
      if (!fill) return;
      if (!jpDrillTimerOn) {
        fill.style.width = "0%";
        return;
      }
      if (!isJpDrillVisible() || jpDrillAnsweredCurrent || jpDrillIndex >= jpDrillQueue.length) {
        fill.style.width = "100%";
        return;
      }
      const started = Date.now();
      fill.style.width = "100%";
      jpDrillPaceId = setInterval(() => {
        if (!isJpDrillVisible()) {
          stopDrillPaceBar(false);
          return;
        }
        const pct = Math.max(0, 100 - ((Date.now() - started) / 3000) * 100);
        fill.style.width = `${pct.toFixed(1)}%`;
        if (pct <= 0) {
          stopDrillPaceBar(false);
        }
      }, 60);
    }
    function renderCurrentDrillCard(keepOutcome = false) {
      const stage = document.getElementById("drill-stage");
      if (!stage) return;
      stopDrillPaceBar(false);
      stage.innerHTML = "";
      if (jpDrillIndex >= jpDrillQueue.length) {
        const done = document.createElement("div");
        done.className = "drill-card";
        const h = document.createElement("strong");
        h.textContent = `本轮全部攻克 ✓（首次正确 ${jpDrillFirstCorrect} / ${jpDrillFirstAttempted}）`;
        const p = document.createElement("p");
        p.className = "muted-note";
        p.textContent = "所有错题已重刷通过！可以点「新开一轮 (10题)」继续强化条件反射。";
        done.appendChild(h);
        done.appendChild(p);
        stage.appendChild(done);
        if (jpDrillQueue.length > 0 && jpDrillFirstAttempted > 0 && !jpDrillRoundRecorded) {
          jpDrillRoundRecorded = true;
          updateDrillStatsUI(0, 0, 1);
          maybeCompleteJpGrammar(true);
        } else {
          updateDrillStatsUI(0, 0, 0);
        }
        return;
      }
      const q = jpDrillQueue[jpDrillIndex];
      const preserved = Boolean(keepOutcome && jpDrillAnsweredCurrent && jpDrillLastOutcome);
      if (!preserved) {
        jpDrillAnsweredCurrent = false;
        jpDrillLastOutcome = null;
      }
      const card = document.createElement("div");
      card.className = "drill-card";

      const head = document.createElement("div");
      head.className = "sub-card-head";
      const badge = document.createElement("span");
      badge.className = "badge-tag";
      badge.textContent = q.isRetry ? `${q.badge} · 错题重刷` : q.badge;
      const ttsBtn = document.createElement("button");
      ttsBtn.type = "button";
      ttsBtn.className = "tts-btn";
      ttsBtn.textContent = "朗读答案";
      ttsBtn.addEventListener("click", () => {
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        const audioSrc = JP_DRILL_AUDIO_MAP[q.tts] || "";
        if (audioSrc) {
          ttsBtn.classList.add("is-playing");
          playClip(
            audioSrc,
            1.0,
            null,
            () => { ttsBtn.classList.remove("is-playing"); },
            () => { clearJpPlaybackUI(); speakJP(q.tts, 1.0); }
          );
          return;
        }
        speakJP(q.tts, 1.0);
      });
      head.appendChild(badge);
      head.appendChild(ttsBtn);
      card.appendChild(head);

      const wordEl = document.createElement("div");
      wordEl.className = "drill-prompt-word";
      wordEl.lang = "ja";
      wordEl.textContent = q.prompt;
      const targetEl = document.createElement("p");
      targetEl.className = "scene-sub";
      targetEl.textContent = q.target;
      card.appendChild(wordEl);
      card.appendChild(targetEl);

      const fb = document.createElement("div");
      fb.className = "quiz-feedback";
      fb.hidden = true;
      const verdict = document.createElement("strong");
      verdict.className = "quiz-verdict";
      const tipP = document.createElement("p");
      tipP.className = "muted-note";
      tipP.textContent = q.tip;
      const nextBtn = document.createElement("button");
      nextBtn.type = "button";
      nextBtn.className = "copy-btn";
      nextBtn.style.marginTop = "8px";
      nextBtn.textContent = "下一题 →";
      nextBtn.addEventListener("click", () => {
        jpDrillIndex += 1;
        renderCurrentDrillCard();
      });
      fb.appendChild(verdict);
      fb.appendChild(tipP);
      fb.appendChild(nextBtn);

      const finishAttempt = (isOk, msg) => {
        if (jpDrillAnsweredCurrent) return;
        jpDrillAnsweredCurrent = true;
        jpDrillLastOutcome = { isOk, msg };
        stopDrillPaceBar(false);
        if (!q.isRetry) {
          jpDrillFirstAttempted += 1;
          if (isOk) jpDrillFirstCorrect += 1;
          recordDrillOutcome(q.drillKey, isOk);
        }
        if (!isOk) {
          jpDrillQueue.push({ ...q, isRetry: true });
        }
        updateDrillStatsUI(1, isOk ? 1 : 0);
        verdict.textContent = msg;
        fb.hidden = false;
      };

      if (jpDrillMode === "mcq") {
        const grid = document.createElement("div");
        grid.className = "drill-choices";
        q.choices.forEach((choice) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "drill-choice";
          b.lang = "ja";
          b.textContent = choice;
          b.addEventListener("click", () => {
            if (jpDrillAnsweredCurrent) return;
            const ok = choice === q.answer;
            grid.querySelectorAll(".drill-choice").forEach((el) => {
              el.disabled = true;
              if (el.textContent === q.answer) el.classList.add("is-correct");
              else if (el === b) el.classList.add("is-wrong");
            });
            finishAttempt(ok, ok ? "反射准确 ✓" : `选错了，正解是：${q.answer}（已加入本轮末尾重刷）`);
          });
          grid.appendChild(b);
        });
        card.appendChild(grid);
      } else {
        const ansBox = document.createElement("div");
        ansBox.className = "grade-fixed-box";
        ansBox.hidden = true;
        const ansStrong = document.createElement("strong");
        ansStrong.textContent = "正确答案：";
        const ansPara = document.createElement("p");
        ansPara.lang = "ja";
        ansPara.textContent = String(q.answer || "");
        ansBox.appendChild(ansStrong);
        ansBox.appendChild(ansPara);
        const revealBtn = document.createElement("button");
        revealBtn.type = "button";
        revealBtn.className = "copy-btn";
        revealBtn.textContent = "心中默念完 → 核对答案";
        const judgeRow = document.createElement("div");
        judgeRow.className = "action-row";
        judgeRow.hidden = true;
        const okBtn = document.createElement("button");
        okBtn.type = "button";
        okBtn.className = "tool-toggle";
        okBtn.textContent = "脱口而出对了 ✓";
        okBtn.addEventListener("click", () => {
          okBtn.disabled = true;
          ngBtn.disabled = true;
          finishAttempt(true, "已掌握 ✓");
        });
        const ngBtn = document.createElement("button");
        ngBtn.type = "button";
        ngBtn.className = "tool-toggle";
        ngBtn.textContent = "卡壳了，再刷一次";
        ngBtn.addEventListener("click", () => {
          okBtn.disabled = true;
          ngBtn.disabled = true;
          finishAttempt(false, "已加入本轮末尾重刷");
        });
        judgeRow.appendChild(okBtn);
        judgeRow.appendChild(ngBtn);
        revealBtn.addEventListener("click", () => {
          revealBtn.hidden = true;
          ansBox.hidden = false;
          judgeRow.hidden = false;
        });
        const wrap = document.createElement("div");
        wrap.className = "action-row";
        wrap.appendChild(revealBtn);
        card.appendChild(wrap);
        card.appendChild(ansBox);
        card.appendChild(judgeRow);
      }

      if (preserved && jpDrillLastOutcome) {
        card.querySelectorAll(".drill-choice").forEach((el) => {
          el.disabled = true;
          if (el.textContent === q.answer) el.classList.add("is-correct");
        });
        card.querySelectorAll(".copy-btn, .tool-toggle").forEach((el) => {
          if (el !== nextBtn && el !== ttsBtn) el.disabled = true;
        });
        verdict.textContent = jpDrillLastOutcome.msg;
        fb.hidden = false;
      }
      card.appendChild(fb);
      stage.appendChild(card);
      updateDrillStatsUI(0, 0);
      if (!preserved) startDrillPaceBar();
    }
    function startNewDrillRound() {
      jpDrillQueue = buildDedupedDrillRound(jpDrillWeek, 10);
      jpDrillIndex = 0;
      jpDrillFirstCorrect = 0;
      jpDrillFirstAttempted = 0;
      jpDrillRoundRecorded = false;
      renderCurrentDrillCard();
    }
    document.querySelectorAll("[data-drill-week]").forEach((btn) => {
      btn.addEventListener("click", () => {
        jpDrillWeek = Number(btn.dataset.drillWeek || "1");
        document.querySelectorAll("[data-drill-week]").forEach((b) => {
          b.classList.toggle("active", b === btn);
        });
        startNewDrillRound();
      });
    });
    const drillModeBtn = document.getElementById("drill-mode-toggle");
    if (drillModeBtn) {
      drillModeBtn.addEventListener("click", () => {
        jpDrillMode = jpDrillMode === "mcq" ? "self" : "mcq";
        drillModeBtn.textContent = jpDrillMode === "mcq" ? "模式：四选一" : "模式：快速自测";
        renderCurrentDrillCard(true);
      });
    }
    const drillTimerBtn = document.getElementById("drill-timer-toggle");
    if (drillTimerBtn) {
      drillTimerBtn.addEventListener("click", () => {
        jpDrillTimerOn = !jpDrillTimerOn;
        drillTimerBtn.classList.toggle("active", jpDrillTimerOn);
        drillTimerBtn.textContent = jpDrillTimerOn ? "3 秒节奏条：开" : "3 秒节奏条：关";
        startDrillPaceBar();
      });
    }
    const drillRestartBtn = document.getElementById("drill-restart-btn");
    if (drillRestartBtn) {
      drillRestartBtn.addEventListener("click", () => startNewDrillRound());
    }
    if (document.getElementById("jp-conjugation-drill")) {
      startNewDrillRound();
    }

    // JSON Backup Export / Import (supports PC <-> Android transfer & data preservation)
    const exportBtn = document.getElementById("export-study-data");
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
            const mergedDatesList = Array.from(mergedDatesSet).sort().slice(-90);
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
          cb.checked = Boolean(mergedTasks[cb.dataset.taskKey]);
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
        const unionDates = Array.from(new Set([...localDates, ...cloudDates])).sort().slice(-90);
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

        // 4b. 14-day TOEFL en_metrics merge & profile refresh
        if (typeof mergeRecentEnMetrics === "function") {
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
        (Array.isArray(localHist) ? localHist : []).forEach((loc) => {
          if (!loc || !loc.id) return;
          const cld = cloudHistMap.get(loc.id);
          if (!cld) {
            if (!(loc.archived && cloudHasMoreArchived)) {
              localOnlyCards.push(loc);
            }
          } else if (!cld.archived && (loc.archived || (loc.passed_count || 0) > (cld.passed_count || 0))) {
            localOnlyCards.push(loc);
          }
        });
        mergeCloudHistoryList(cloudHist, localHist);

        updateChecklistUI(false);
        renderReviewQueue();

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

    // 2026 Complete the Words interactive check & cross-device sync
    const cwInputs = Array.from(document.querySelectorAll(".cw-input"));
    let applyCwStateFromObject = null;
    if (cwInputs.length) {
      const cwScoreEl = document.getElementById("cw-score-badge");
      const cwCheckBtn = document.getElementById("cw-check-btn");
      const cwClearBtn = document.getElementById("cw-clear-btn");
      let cwSyncTimer = null;

      function persistCwState(checkedFlag, pushCloud = true) {
        const answers = {};
        cwInputs.forEach((inp) => {
          answers[inp.dataset.cwIdx] = inp.value;
        });
        const payload = { answers, checked: Boolean(checkedFlag), updated_at: Date.now() };
        saveJSON(cwKey, payload);
        maybeCompleteEnInput(Boolean(checkedFlag) || getEnInputProgress().allDone);
        if (pushCloud) {
          clearTimeout(cwSyncTimer);
          cwSyncTimer = setTimeout(() => {
            syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "cw", patch: payload });
          }, checkedFlag ? 0 : 600);
        }
      }

      function gradeCwAll(persist) {
        let okCount = 0;
        const wrongWords = [];
        cwInputs.forEach((inp) => {
          const idx = inp.dataset.cwIdx;
          const ans = String(inp.dataset.answer || "").trim().toLowerCase();
          const fullWord = String(inp.dataset.fullWord || "");
          const val = String(inp.value || "").trim().toLowerCase();
          const revEl = document.querySelector(`[data-cw-reveal="${idx}"]`);
          const isOk = Boolean(val) && val === ans;
          inp.classList.remove("is-correct", "is-wrong");
          inp.classList.add(isOk ? "is-correct" : "is-wrong");
          if (revEl) {
            if (!isOk && fullWord) {
              revEl.textContent = `→ ${fullWord}`;
              revEl.hidden = false;
            } else {
              revEl.textContent = "";
              revEl.hidden = true;
            }
          }
          if (isOk) okCount += 1;
          else if (fullWord) wrongWords.push(fullWord.toLowerCase());
        });
        if (cwScoreEl) cwScoreEl.textContent = `${okCount} / ${cwInputs.length}`;
        if (persist) {
          persistCwState(true, true);
          if (typeof recordEnMetricsPatch === "function") {
            recordEnMetricsPatch({
              cw: { done: cwInputs.length, correct: okCount, total: cwInputs.length, wrong_words: wrongWords },
            });
          }
        }
      }

      applyCwStateFromObject = (obj) => {
        const ansMap = obj?.answers && typeof obj.answers === "object" ? obj.answers : {};
        cwInputs.forEach((inp) => {
          const idx = inp.dataset.cwIdx;
          if (ansMap[idx] !== undefined) {
            inp.value = String(ansMap[idx]);
          } else if (obj?.reset_at) {
            inp.value = "";
            inp.classList.remove("is-correct", "is-wrong");
            const revEl = document.querySelector(`[data-cw-reveal="${idx}"]`);
            if (revEl) { revEl.textContent = ""; revEl.hidden = true; }
          }
        });
        if (obj?.checked) {
          gradeCwAll(false);
        } else if (obj?.reset_at && cwScoreEl) {
          cwScoreEl.textContent = `0 / ${cwInputs.length}`;
        }
        renderTaskSubProgress();
      };

      const savedCw = loadJSON(cwKey, {});
      cwInputs.forEach((inp) => {
        const idx = inp.dataset.cwIdx;
        inp.addEventListener("input", () => {
          inp.classList.remove("is-correct", "is-wrong");
          const revEl = document.querySelector(`[data-cw-reveal="${idx}"]`);
          if (revEl) { revEl.textContent = ""; revEl.hidden = true; }
          persistCwState(false, true);
        });
      });
      applyCwStateFromObject(savedCw);
      if (cwCheckBtn) {
        cwCheckBtn.addEventListener("click", () => gradeCwAll(true));
      }
      if (cwClearBtn) {
        cwClearBtn.addEventListener("click", () => {
          clearTimeout(cwSyncTimer);
          cwInputs.forEach((inp) => {
            inp.value = "";
            inp.classList.remove("is-correct", "is-wrong");
            const revEl = document.querySelector(`[data-cw-reveal="${inp.dataset.cwIdx}"]`);
            if (revEl) { revEl.textContent = ""; revEl.hidden = true; }
          });
          if (cwScoreEl) cwScoreEl.textContent = `0 / ${cwInputs.length}`;
          const resetTs = Date.now();
          saveJSON(cwKey, { answers: {}, checked: false, reset_at: resetTs, updated_at: resetTs });
          syncToCloud({
            action: "daily_patch",
            date: RUN_DATE,
            kind: "cw",
            patch: { answers: null, checked: false, reset_at: resetTs, updated_at: resetTs },
          });
          renderTaskSubProgress();
        });
      }
    }

    // 2026 Build a Sentence (English 5-item warm-up) & Listen & Repeat local practice
    const enBuilderScoreEl = document.getElementById("en-builder-score");
    const enBuilderSelected = {};
    const enBuilderPoolBtnMap = new Map();

    function normalizeEnSentence(str) {
      return String(str || "").toLowerCase().replace(/[^a-z0-9\s']/g, " ").replace(/\s+/g, " ").trim();
    }

    function maybeCompleteEnBuilder(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getEnBuilderProgress().allDone) {
        markTaskCompleted("en_builder");
      }
    }

    function updateEnBuilderScore(allowAutoComplete = false) {
      let ok = 0;
      enBuilderCards.forEach((c) => {
        if (c.dataset.answeredCorrect === "1") ok += 1;
      });
      if (enBuilderScoreEl) enBuilderScoreEl.textContent = `${ok} / ${enBuilderCards.length}`;
      maybeCompleteEnBuilder(allowAutoComplete);
    }

    function renderEnBuilderSlots(idx) {
      const card = document.querySelector(`[data-en-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-en-builder-slots="${idx}"]`);
      const poolMap = enBuilderPoolBtnMap.get(String(idx));
      if (!card || !slotsEl || !poolMap) return;
      const order = enBuilderSelected[idx] || [];
      const selectedSet = new Set(order);
      slotsEl.innerHTML = "";
      if (!order.length) {
        const ph = document.createElement("span");
        ph.className = "builder-placeholder";
        ph.textContent = "点击下方英文词块按自然语序拼出句子...";
        slotsEl.appendChild(ph);
      } else {
        order.forEach((origIdx, pos) => {
          const srcBtn = poolMap.get(Number(origIdx));
          const chip = document.createElement("button");
          chip.type = "button";
          chip.className = "builder-chip in-slot";
          chip.textContent = srcBtn ? srcBtn.textContent : "";
          chip.addEventListener("click", () => {
            if (card.dataset.locked === "1") return;
            enBuilderSelected[idx].splice(pos, 1);
            const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
            if (warnEl) { warnEl.textContent = ""; warnEl.hidden = true; }
            renderEnBuilderSlots(idx);
          });
          slotsEl.appendChild(chip);
        });
      }
      poolMap.forEach((btn, chipIdx) => {
        btn.hidden = selectedSet.has(chipIdx);
      });
    }

    function gradeEnBuilderCard(idx, selectedIndices, persist) {
      const card = document.querySelector(`[data-en-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-en-builder-slots="${idx}"]`);
      const checkBtn = document.querySelector(`[data-en-builder-check="${idx}"]`);
      const fb = document.querySelector(`[data-en-builder-feedback="${idx}"]`);
      const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
      if (!card || !slotsEl || !checkBtn || !fb) return;
      if (card.dataset.locked === "1") return;
      let chunks = [];
      try { chunks = JSON.parse(card.dataset.enChunks || "[]"); } catch (_) {}
      const order = Array.isArray(selectedIndices) ? selectedIndices.map(Number) : [];
      if (!chunks.length) return;
      if (!persist && !order.length) return;
      const hasDistractor = Boolean(String(card.dataset.enDistractor || "").trim());
      const requiredCount = Math.max(1, chunks.length - (hasDistractor ? 1 : 0));
      if (persist && order.length < requiredCount) {
        if (warnEl) {
          warnEl.textContent =
            order.length === 0
              ? `请先点击下方词块拼句，再核对（当前 0/${requiredCount}）`
              : `请先放完所有词块再核对（当前 ${order.length}/${requiredCount}）`;
          warnEl.hidden = false;
        }
        return;
      }
      if (warnEl) {
        warnEl.textContent = "";
        warnEl.hidden = true;
      }
      enBuilderSelected[idx] = order;
      renderEnBuilderSlots(idx);
      const fixedPrefix = String(card.dataset.enPrefix || "").trim();
      const fixedSuffix = String(card.dataset.enSuffix || "").trim();
      const selectedParts = order.map((ci) => chunks[ci] || "").filter(Boolean);
      const assembled = [fixedPrefix, ...selectedParts, fixedSuffix].filter(Boolean).join(" ");
      const normUser = normalizeEnSentence(assembled);
      const validAnswers = [String(card.dataset.enAnswer || "")];
      try {
        const extras = JSON.parse(card.dataset.enAccepted || "[]");
        if (Array.isArray(extras)) {
          extras.forEach((alt) => { if (alt) validAnswers.push(String(alt)); });
        }
      } catch (_) {}
      const isOk = validAnswers.some((cand) => normalizeEnSentence(cand) === normUser);
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = isOk ? "1" : "0";
      slotsEl.classList.remove("is-correct", "is-wrong");
      slotsEl.classList.add(isOk ? "is-correct" : "is-wrong");
      checkBtn.disabled = true;
      const verdict = fb.querySelector(".quiz-verdict");
      if (verdict) verdict.textContent = isOk ? "语序完全正确 ✓（全对得分）" : "语序有误：请核对参考句与干扰词提示";
      fb.hidden = false;
      if (persist) {
        const saved = loadJSON(enBuilderKey, {});
        saved[idx] = order;
        saveJSON(enBuilderKey, saved);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "en_builder", patch: { [idx]: order } });
        if (typeof recordEnMetricsPatch === "function") {
          let bDone = 0;
          let bOk = 0;
          enBuilderCards.forEach((c) => {
            if (c.dataset.locked === "1") {
              bDone += 1;
              if (c.dataset.answeredCorrect === "1") bOk += 1;
            }
          });
          recordEnMetricsPatch({ builder: { done: bDone, correct: bOk, total: enBuilderCards.length } });
        }
      }
      updateEnBuilderScore(Boolean(persist));
    }

    if (enBuilderCards.length) {
      const savedEnBuilder = loadJSON(enBuilderKey, {});
      enBuilderCards.forEach((card) => {
        const idx = card.dataset.enBuilderCard;
        enBuilderSelected[idx] = [];
        const poolMap = new Map();
        enBuilderPoolBtnMap.set(String(idx), poolMap);
        const poolEl = document.querySelector(`[data-en-builder-pool="${idx}"]`);
        if (poolEl) {
          poolEl.querySelectorAll("[data-en-chunk-idx]").forEach((btn) => {
            poolMap.set(Number(btn.dataset.enChunkIdx), btn);
            btn.addEventListener("click", () => {
              if (card.dataset.locked === "1") return;
              enBuilderSelected[idx].push(Number(btn.dataset.enChunkIdx));
              const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
              if (warnEl) { warnEl.textContent = ""; warnEl.hidden = true; }
              renderEnBuilderSlots(idx);
            });
          });
        }
        const checkBtn = document.querySelector(`[data-en-builder-check="${idx}"]`);
        if (checkBtn) {
          checkBtn.addEventListener("click", () => gradeEnBuilderCard(idx, enBuilderSelected[idx], true));
        }
        const resetBtn = document.querySelector(`[data-en-builder-reset="${idx}"]`);
        if (resetBtn) {
          resetBtn.addEventListener("click", () => {
            enBuilderSelected[idx] = [];
            card.dataset.locked = "";
            card.dataset.answeredCorrect = "";
            const slotsEl = document.querySelector(`[data-en-builder-slots="${idx}"]`);
            if (slotsEl) slotsEl.classList.remove("is-correct", "is-wrong");
            if (checkBtn) checkBtn.disabled = false;
            const fb = document.querySelector(`[data-en-builder-feedback="${idx}"]`);
            if (fb) fb.hidden = true;
            const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
            if (warnEl) { warnEl.textContent = ""; warnEl.hidden = true; }
            renderEnBuilderSlots(idx);
            const saved = loadJSON(enBuilderKey, {});
            delete saved[idx];
            saveJSON(enBuilderKey, saved);
            syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "en_builder", patch: { [idx]: null } });
            updateEnBuilderScore(false);
          });
        }
        if (Array.isArray(savedEnBuilder[idx]) && savedEnBuilder[idx].length) {
          gradeEnBuilderCard(idx, savedEnBuilder[idx], false);
        }
      });
    }

    document.querySelectorAll(".en-repeat-text-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = btn.dataset.repeatToggle;
        const textEl = document.querySelector(`[data-repeat-text="${idx}"]`);
        if (!textEl) return;
        const willShow = textEl.hidden;
        textEl.hidden = !willShow;
        btn.textContent = willShow ? "隐藏原文" : "显示原文";
      });
    });

    // Pure browser local Listen & Repeat 10s countdown + MediaRecorder & Take an Interview 45s mock
    // + Azure AI Speech Pronunciation Assessment (/api/pronunciation) with graceful fallback
    const canRecordRepeat = Boolean(navigator.mediaDevices?.getUserMedia && typeof window.MediaRecorder === "function");
    const SpeechRecCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
    const repeatRecorders = new Map();
    const repeatTimerIds = new Map();
    const recordedBlobs = new Map(); // key: `${mode}-${idx}` -> Blob
    const recordedTranscripts = new Map(); // key: `${mode}-${idx}` -> live ASR text
    const lastSpeechRecErrors = new Map(); // key: `${mode}-${idx}` -> non-aborted SpeechRecognition error code
    const activeRecognizers = new Map();
    let repeatStandaloneAudio = null;
    let activeRepeatStandaloneBtn = null;
    let pronunciationBusy = false;

    function playReadyBeep() {
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = 660;
        gain.gain.value = 0.08;
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.14);
        setTimeout(() => { try { ctx.close(); } catch (_) {} }, 250);
      } catch (_) {}
    }

    function stopRepeatStandaloneAudio() {
      if (repeatStandaloneAudio) {
        repeatStandaloneAudio.onended = null;
        repeatStandaloneAudio.onerror = null;
        try { repeatStandaloneAudio.pause(); } catch (_) {}
        repeatStandaloneAudio = null;
      }
      if (activeRepeatStandaloneBtn) {
        activeRepeatStandaloneBtn.classList.remove("is-repeating");
        activeRepeatStandaloneBtn.textContent = "播这一句";
        activeRepeatStandaloneBtn = null;
      }
    }

    function providerDisplayLabel(provider) {
      const map = {
        gemini_audio: "Gemini 原生听音评测",
        azure_ai_coach: "Azure 发音 + AI 教练",
        cf_whisper: "Cloudflare Whisper 逐词比对",
        cf_whisper_deepseek: "Whisper + DeepSeek 教练",
        browser_asr_diff: "浏览器转写逐词比对",
        browser_asr_deepseek: "转写 + DeepSeek 口语教练",
        demo_mode: "Demo 模拟评测（部署后接入 Gemini/Workers AI）",
      };
      return map[provider] || "AI 语音评测";
    }

    function writeAscii(view, offset, str) {
      for (let i = 0; i < str.length; i += 1) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    }

    async function encodeBlobToWav16k(blob, maxSeconds = 60) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const OfflineCtx = window.OfflineAudioContext || window.webkitOfflineAudioContext;
      if (!AudioCtx || !OfflineCtx) {
        throw new Error("当前浏览器不支持本地音频重采样编码。");
      }
      const arrayBuf = await blob.arrayBuffer();
      const ctx = new AudioCtx();
      let decoded;
      try {
        decoded = await ctx.decodeAudioData(arrayBuf.slice(0));
      } finally {
        try { await ctx.close(); } catch (_) {}
      }
      const targetRate = 16000;
      const clampedDuration = Math.min(decoded.duration || 0, maxSeconds);
      if (clampedDuration <= 0.05) {
        throw new Error("录音时长过短，请重新录制。");
      }
      const targetLength = Math.max(1, Math.ceil(clampedDuration * targetRate));
      const offline = new OfflineCtx(1, targetLength, targetRate);
      const src = offline.createBufferSource();
      src.buffer = decoded;
      src.connect(offline.destination);
      src.start(0, 0, clampedDuration);
      const rendered = await offline.startRendering();
      const samples = rendered.getChannelData(0);

      const dataByteLen = samples.length * 2;
      const wavBuf = new ArrayBuffer(44 + dataByteLen);
      const view = new DataView(wavBuf);
      writeAscii(view, 0, "RIFF");
      view.setUint32(4, 36 + dataByteLen, true);
      writeAscii(view, 8, "WAVE");
      writeAscii(view, 12, "fmt ");
      view.setUint32(16, 16, true); // PCM chunk size
      view.setUint16(20, 1, true); // PCM format
      view.setUint16(22, 1, true); // mono
      view.setUint32(24, targetRate, true);
      view.setUint32(28, targetRate * 2, true); // byte rate
      view.setUint16(32, 2, true); // block align
      view.setUint16(34, 16, true); // bits per sample
      writeAscii(view, 36, "data");
      view.setUint32(40, dataByteLen, true);

      let offset = 44;
      for (let i = 0; i < samples.length; i += 1) {
        const s = Math.max(-1, Math.min(1, samples[i]));
        view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        offset += 2;
      }
      return {
        wavBlob: new Blob([wavBuf], { type: "audio/wav" }),
        truncated: (decoded.duration || 0) > maxSeconds,
      };
    }

    function setPronunciationButtonsBusy(busy, activeBtn) {
      pronunciationBusy = busy;
      document.querySelectorAll(".pron-eval-btn").forEach((btn) => {
        if (!btn.dataset.idleLabel) btn.dataset.idleLabel = btn.textContent;
        btn.disabled = busy;
        if (busy && btn === activeBtn) {
          btn.textContent = "评测中...";
        } else {
          btn.textContent = btn.dataset.idleLabel;
        }
      });
    }

    function scoreBadgeClass(val) {
      const n = Number(val) || 0;
      if (n >= 80) return "is-good";
      if (n >= 60) return "is-warn";
      return "is-bad";
    }

    function renderPronunciationNote(panel, message, isWarn = false) {
      if (!panel) return;
      panel.hidden = false;
      panel.textContent = "";
      const p = document.createElement("p");
      p.className = isWarn ? "pron-note is-warn" : "pron-note";
      p.textContent = String(message || "");
      panel.appendChild(p);
    }

    function renderPronunciationResult(panel, data, mode, truncated) {
      if (!panel) return;
      panel.hidden = false;
      panel.textContent = "";

      const scores = data?.scores || {};
      const badgeWrap = document.createElement("div");
      badgeWrap.className = "pron-scores";
      if (data?.provider) {
        const pBadge = document.createElement("span");
        pBadge.className = "pron-provider-tag";
        pBadge.textContent = providerDisplayLabel(data.provider);
        badgeWrap.appendChild(pBadge);
      }
      if (data?.toefl_band) {
        const tBadge = document.createElement("span");
        tBadge.className = "pron-score-badge";
        tBadge.textContent = `2026 TOEFL ${Number(data.toefl_band).toFixed(1)}/6.0`;
        badgeWrap.appendChild(tBadge);
      }
      const items = [
        ["综合", scores.pronunciation],
        ["准确", scores.accuracy],
        ["流利", scores.fluency],
        ...(mode === "scripted" ? [["完整", scores.completeness]] : []),
      ];
      items.forEach(([label, val]) => {
        const badge = document.createElement("span");
        badge.className = `pron-score-badge ${scoreBadgeClass(val)}`;
        badge.textContent = `${label} ${Number(val || 0)}`;
        badgeWrap.appendChild(badge);
      });
      panel.appendChild(badgeWrap);

      if (data?.delivery_tip_cn) {
        const tipP = document.createElement("p");
        tipP.className = "pron-note";
        tipP.style.marginBottom = "6px";
        tipP.textContent = `表达与发音建议：${data.delivery_tip_cn}`;
        panel.appendChild(tipP);
      }

      if (truncated) {
        const truncNote = document.createElement("p");
        truncNote.className = "pron-note is-warn";
        truncNote.textContent = "录音超过 60 秒，仅评测前 60 秒内容。";
        panel.appendChild(truncNote);
      }

      if (mode === "scripted" && Array.isArray(data?.words) && data.words.length) {
        const wordsWrap = document.createElement("div");
        wordsWrap.className = "pron-words";
        data.words.forEach((w) => {
          const span = document.createElement("span");
          const errType = String(w?.errorType || "None");
          const acc = Number(w?.accuracy ?? 0);
          span.className = "pron-word";
          if (errType === "Omission") {
            span.classList.add("pron-word--omission");
            span.textContent = `${String(w?.word || "")} (漏读)`;
          } else if (errType === "Insertion") {
            span.classList.add("pron-word--insertion");
            span.textContent = `${String(w?.word || "")} (多读)`;
          } else if (acc < 60 || errType === "Mispronunciation") {
            span.classList.add("pron-word--bad");
            span.textContent = String(w?.word || "");
            span.title = `准确度 ${acc}`;
          } else if (acc < 80) {
            span.classList.add("pron-word--warn");
            span.textContent = String(w?.word || "");
            span.title = `准确度 ${acc}`;
          } else {
            span.classList.add("pron-word--ok");
            span.textContent = String(w?.word || "");
            span.title = `准确度 ${acc}`;
          }
          wordsWrap.appendChild(span);
        });
        panel.appendChild(wordsWrap);
      } else {
        const transcript = String(data?.recognizedText || "").trim();
        const txP = document.createElement("p");
        txP.className = "pron-transcript";
        txP.textContent = transcript ? `识别转写：${transcript}` : "未识别到清晰英文语音，请靠近麦克风重试。";
        panel.appendChild(txP);
      }

      const fb = data?.interview_feedback;
      if (mode === "interview" && fb && typeof fb === "object") {
        const coachWrap = document.createElement("div");
        coachWrap.className = "pron-interview-coach";
        if (fb.delivery_cn || fb.language_cn || fb.topic_cn) {
          const grid = document.createElement("div");
          grid.className = "essay-rubric-grid";
          [
            ["流利与语音", fb.delivery_cn],
            ["语法与词汇", fb.language_cn],
            ["切题与展开", fb.topic_cn],
          ].forEach(([lbl, txt]) => {
            if (!txt) return;
            const item = document.createElement("div");
            item.className = "essay-rubric-item";
            const st = document.createElement("strong");
            st.textContent = lbl;
            const sp = document.createElement("span");
            sp.textContent = txt;
            item.appendChild(st);
            item.appendChild(sp);
            grid.appendChild(item);
          });
          if (grid.childNodes.length) coachWrap.appendChild(grid);
        }
        if (Array.isArray(fb.bugs) && fb.bugs.length) {
          const bugList = document.createElement("div");
          bugList.className = "grade-bug-list";
          fb.bugs.forEach((b) => {
            const bi = document.createElement("div");
            bi.className = "grade-bug-item";
            const tg = document.createElement("span");
            tg.className = "grade-bug-tag";
            tg.textContent = b.tag || "语法";
            bi.appendChild(tg);
            const diff = document.createElement("div");
            diff.className = "grade-bug-diff";
            if (b.original) {
              const del = document.createElement("span");
              del.className = "grade-del";
              del.textContent = b.original;
              diff.appendChild(del);
              diff.appendChild(document.createTextNode(" → "));
            }
            const fix = document.createElement("span");
            fix.className = "grade-fix";
            fix.textContent = b.fix || "";
            diff.appendChild(fix);
            bi.appendChild(diff);
            if (b.reason_cn) {
              const r = document.createElement("p");
              r.className = "muted-note";
              r.textContent = b.reason_cn;
              bi.appendChild(r);
            }
            bugList.appendChild(bi);
          });
          coachWrap.appendChild(bugList);
        }
        if (fb.model_answer_en) {
          const mBox = document.createElement("div");
          mBox.className = "pron-model-box";
          const mTitle = document.createElement("strong");
          mTitle.textContent = "45 秒 5.5 分地道示范回答：";
          const mText = document.createElement("p");
          mText.style.margin = "0";
          mText.textContent = fb.model_answer_en;
          mBox.appendChild(mTitle);
          mBox.appendChild(mText);
          coachWrap.appendChild(mBox);
        }
        if (Array.isArray(fb.upgraded_phrases) && fb.upgraded_phrases.length) {
          const chips = document.createElement("div");
          chips.className = "chips";
          fb.upgraded_phrases.forEach((ph) => {
            const c = document.createElement("span");
            c.className = "chip";
            c.textContent = ph;
            chips.appendChild(c);
          });
          coachWrap.appendChild(chips);
        }
        panel.appendChild(coachWrap);
      }
    }

    async function runPronunciationEval(mode, idx, btn, forceTranscriptOnly = false) {
      if (pronunciationBusy) return;
      const storeKey = `${mode}-${idx}`;
      const blob = recordedBlobs.get(storeKey);
      const txWrap = document.querySelector(`[data-pron-tx-wrap="${storeKey}"]`);
      const txInput = document.querySelector(`[data-pron-tx-input="${storeKey}"]`);
      const manualTx = String(txInput?.value || recordedTranscripts.get(storeKey) || "").trim();
      const panel = document.querySelector(`[data-pron-result="${storeKey}"]`);
      if (!forceTranscriptOnly && !blob) {
        if (manualTx) {
          forceTranscriptOnly = true;
        } else {
          renderPronunciationNote(panel, "请先完成录音后再发起评测。", true);
          return;
        }
      }
      if (forceTranscriptOnly && !manualTx) {
        if (txWrap) txWrap.hidden = false;
        if (txInput) txInput.focus();
        renderPronunciationNote(panel, "请先输入或确认你说出的英文转写文本。", true);
        return;
      }
      const refText = mode === "scripted" ? String(btn?.dataset?.pronRef || "").trim() : "";
      const questionEn = mode === "interview" ? String(btn?.dataset?.pronQuestion || "").trim() : "";
      setPronunciationButtonsBusy(true, btn);
      if (DEMO_MODE) {
        await new Promise((r) => setTimeout(r, 280));
        const sampleText = manualTx || refText || "Today I focused on speaking clearly with natural rhythm and pauses.";
        const refWords = String(refText || sampleText).replace(/[^a-zA-Z0-9'\s-]/g, " ").split(/\s+/).filter(Boolean);
        const hypSet = new Set(String(sampleText).toLowerCase().replace(/[^a-zA-Z0-9'\s-]/g, " ").split(/\s+/).filter(Boolean));
        const wordItems = refWords.slice(0, 28).map((w, i) => {
          const hit = hypSet.has(w.toLowerCase());
          const acc = hit ? Math.max(76, 94 - (i % 4) * 5) : 48;
          return {
            word: w,
            accuracy: acc,
            errorType: hit ? "None" : "Omission",
          };
        });
        const avgAcc = wordItems.length ? Math.round(wordItems.reduce((a, b) => a + b.accuracy, 0) / wordItems.length) : 82;
        const demoPron = {
          ok: true,
          provider: "demo_mode",
          toefl_band: avgAcc >= 85 ? 4.5 : avgAcc >= 70 ? 3.5 : 2.5,
          transcript: sampleText,
          scores: {
            pronunciation: avgAcc,
            accuracy: avgAcc,
            fluency: Math.min(95, avgAcc + 3),
            completeness: Math.min(98, avgAcc + 4),
          },
          words: wordItems,
          delivery_tip_cn: "演示模式根据你的文本生成了模拟逐词评测结果；部署到 Cloudflare Pages 并配置密钥后将启用真实音频多模态评测。",
        };
        renderPronunciationResult(panel, demoPron, mode, false);
        markTaskCompleted("en_speaking");
        if (speakingDoneBtn) speakingDoneBtn.textContent = "已打卡口语 ✓";
        setPronunciationButtonsBusy(false, null);
        return;
      }
      renderPronunciationNote(panel, forceTranscriptOnly ? "正在按转写文本提交 AI 口语批改..." : "正在本地转码 WAV 并提交免 Azure 双引擎评测...", false);
      try {
        const form = new FormData();
        let truncated = false;
        if (!forceTranscriptOnly && blob) {
          const encoded = await encodeBlobToWav16k(blob, 60);
          truncated = encoded.truncated;
          if (encoded.wavBlob.size > 2 * 1024 * 1024) {
            renderPronunciationNote(panel, "音频超过 2MB 上限，请缩短录音后重试。", true);
            return;
          }
          form.append("audio", encoded.wavBlob, "recording.wav");
        } else {
          form.append("transcript_only", "1");
        }
        form.append("mode", mode);
        if (mode === "scripted") form.append("reference_text", refText);
        if (mode === "interview" && questionEn) form.append("question_en", questionEn);
        if (manualTx) form.append("client_transcript", manualTx);
        const resp = await fetch("/api/pronunciation", {
          method: "POST",
          body: form,
        });
        const data = await resp.json().catch(() => ({}));
        if (resp.status === 503) {
          renderPronunciationNote(panel, data?.message || "尚未配置语音评测密钥，当前保留本地录音回放。", false);
          return;
        }
        if (resp.status === 422 && data?.error === "transcript_required") {
          if (txWrap) txWrap.hidden = false;
          if (txInput && manualTx) txInput.value = manualTx;
          const diagParts = [];
          const srErr = lastSpeechRecErrors.get(storeKey);
          if (srErr) diagParts.push(`浏览器语音识别: ${srErr}`);
          if (data?.asr_error) diagParts.push(`云端转写: ${data.asr_error}`);
          const baseMsg = data?.message || "请补充转写文本后点击「按转写评分」。";
          const fullMsg = diagParts.length
            ? `${baseMsg}（自动转写失败原因：${diagParts.join("；")}）`
            : baseMsg;
          renderPronunciationNote(panel, fullMsg, true);
          return;
        }
        if (resp.status === 429) {
          renderPronunciationNote(panel, data?.message || "当前评测请求繁忙或免费额度已用完，请稍后重试。", true);
          return;
        }
        if (!resp.ok || !data?.ok) {
          renderPronunciationNote(panel, data?.message || `评测失败（HTTP ${resp.status}），不影响本地录音回放。`, true);
          return;
        }
        renderPronunciationResult(panel, data, mode, truncated);
        markTaskCompleted("en_speaking");
        if (speakingDoneBtn) speakingDoneBtn.textContent = "已打卡口语 ✓";
        if (typeof recordEnMetricsPatch === "function") {
          const redWords = Array.isArray(data.words)
            ? data.words
                .filter((w) => w && (w.errorType === "Mispronunciation" || w.errorType === "Omission" || Number(w.accuracy) < 60))
                .map((w) => String(w.word || "").trim().toLowerCase())
                .filter(Boolean)
            : [];
          recordEnMetricsPatch({
            speaking: {
              band: Number(data.toefl_band || 0),
              pron_score: Number(data.scores?.pronunciation || 0),
              red_words: redWords,
            },
          });
        }
      } catch (err) {
        renderPronunciationNote(panel, `${err?.message || "网络异常"}（本地录音回放不受影响）`, true);
      } finally {
        setPronunciationButtonsBusy(false, null);
      }
    }

    document.querySelectorAll(".pron-eval-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = String(btn.dataset.pronMode || "scripted");
        const idx = String(btn.dataset.pronIdx || "");
        runPronunciationEval(mode, idx, btn, false);
      });
    });
    document.querySelectorAll(".pron-tx-eval-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = String(btn.dataset.pronMode || "scripted");
        const idx = String(btn.dataset.pronIdx || "");
        runPronunciationEval(mode, idx, btn, true);
      });
    });

    function stopRepeatCountdown(idx) {
      const tid = repeatTimerIds.get(String(idx));
      if (tid) {
        clearInterval(tid);
        repeatTimerIds.delete(String(idx));
      }
      const activeRec = repeatRecorders.get(String(idx));
      if (activeRec) {
        if (activeRec.pending) {
          activeRec.cancelled = true;
        } else {
          try { activeRec.recorder.stop(); } catch (_) {}
        }
      }
    }

    async function startControlledRecording(idx, recMap, playbackSelector, onStopExtra, pronMode = "") {
      if (!canRecordRepeat) return false;
      const key = String(idx);
      if (recMap.has(key)) return true;
      const pendingEntry = { pending: true, cancelled: false };
      recMap.set(key, pendingEntry);
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (pendingEntry.cancelled || recMap.get(key) !== pendingEntry) {
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          if (recMap.get(key) === pendingEntry) recMap.delete(key);
          return false;
        }
        const chunks = [];
        const recorder = new MediaRecorder(stream);
        recMap.set(key, { recorder, stream });
        recorder.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) chunks.push(ev.data);
        };
        const storeKey = pronMode ? `${pronMode}-${key}` : "";
        if (storeKey && SpeechRecCtor) {
          try {
            const rec = new SpeechRecCtor();
            rec.lang = "en-US";
            rec.continuous = true;
            rec.interimResults = false;
            let buf = "";
            rec.onresult = (ev) => {
              for (let ri = ev.resultIndex; ri < ev.results.length; ri += 1) {
                if (ev.results[ri].isFinal) {
                  buf += (buf ? " " : "") + String(ev.results[ri][0]?.transcript || "").trim();
                }
              }
              if (buf) {
                recordedTranscripts.set(storeKey, buf);
                const txInput = document.querySelector(`[data-pron-tx-input="${storeKey}"]`);
                if (txInput) txInput.value = buf;
              }
            };
            rec.onerror = (ev) => {
              const code = String(ev?.error || "").trim();
              if (code && code !== "aborted" && code !== "no-speech") {
                lastSpeechRecErrors.set(storeKey, code);
              }
            };
            lastSpeechRecErrors.delete(storeKey);
            rec.start();
            activeRecognizers.set(storeKey, rec);
          } catch (_) {}
        }
        recorder.onstop = () => {
          if (storeKey && activeRecognizers.has(storeKey)) {
            try { activeRecognizers.get(storeKey).stop(); } catch (_) {}
            activeRecognizers.delete(storeKey);
          }
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          recMap.delete(key);
          if (onStopExtra) onStopExtra();
          if (!chunks.length) return;
          const recordedBlob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
          const audioEl = document.querySelector(playbackSelector);
          if (audioEl) {
            const prevUrl = audioEl.dataset.blobUrl;
            if (prevUrl) { try { URL.revokeObjectURL(prevUrl); } catch (_) {} }
            const url = URL.createObjectURL(recordedBlob);
            audioEl.dataset.blobUrl = url;
            audioEl.src = url;
            audioEl.hidden = false;
            audioEl.play().catch(() => {});
          }
          if (pronMode) {
            const storeKey = `${pronMode}-${key}`;
            recordedBlobs.set(storeKey, recordedBlob);
            const evalBtn = document.querySelector(`.pron-eval-btn[data-pron-mode="${pronMode}"][data-pron-idx="${key}"]`);
            if (evalBtn) {
              evalBtn.hidden = false;
              const autoToggle = document.getElementById("pron-auto-eval-toggle");
              if (pronMode === "scripted" && autoToggle?.checked && !pronunciationBusy) {
                runPronunciationEval(pronMode, key, evalBtn);
              }
            }
            renderTaskSubProgress();
          }
        };
        recorder.start();
        return true;
      } catch (_) {
        if (recMap.get(key) === pendingEntry) recMap.delete(key);
        return false;
      }
    }

    function startRepeatCountdown(idx) {
      const key = String(idx);
      stopRepeatCountdown(key);
      const timerWrap = document.querySelector(`[data-repeat-timer="${key}"]`);
      const secEl = document.querySelector(`[data-repeat-sec="${key}"]`);
      const fillEl = document.querySelector(`[data-repeat-fill="${key}"]`);
      const recBtn = document.querySelector(`.en-repeat-rec-btn[data-repeat-rec="${key}"]`);
      if (!timerWrap || !secEl || !fillEl) return;
      timerWrap.hidden = false;
      secEl.textContent = "10.0s";
      fillEl.style.width = "100%";

      if (canRecordRepeat) {
        startControlledRecording(
          key,
          repeatRecorders,
          `[data-repeat-playback="${key}"]`,
          () => {
            if (recBtn) {
              recBtn.textContent = "录音回听";
              recBtn.classList.remove("is-repeating");
            }
          },
          "scripted"
        ).then((started) => {
          if (started && recBtn) {
            recBtn.textContent = "录音中...";
            recBtn.classList.add("is-repeating");
          }
        });
      }

      const durationMs = 10000;
      const startedAt = Date.now();
      const tid = setInterval(() => {
        const elapsed = Date.now() - startedAt;
        const leftMs = Math.max(0, durationMs - elapsed);
        secEl.textContent = leftMs > 0 ? `${(leftMs / 1000).toFixed(1)}s` : "0.0s · 已完成";
        fillEl.style.width = `${((leftMs / durationMs) * 100).toFixed(1)}%`;
        if (leftMs <= 0) {
          stopRepeatCountdown(key);
        }
      }, 100);
      repeatTimerIds.set(key, tid);
    }

    document.querySelectorAll(".en-repeat-standalone-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.repeatIdx || "");
        const audioSrc = String(btn.dataset.repeatAudioSrc || "").trim();
        const text = String(btn.dataset.repeatTts || "").trim();
        if (activeRepeatStandaloneBtn === btn && repeatStandaloneAudio && !repeatStandaloneAudio.paused) {
          stopRepeatStandaloneAudio();
          return;
        }
        stopRepeatStandaloneAudio();
        pauseAllAudioElements();
        clearJpPlaybackUI();
        stopInterviewPromptAudio();
        if ("speechSynthesis" in window) {
          try { window.speechSynthesis.cancel(); } catch (_) {}
        }
        const runTtsFallback = () => {
          if ("speechSynthesis" in window && text) {
            const utter = new SpeechSynthesisUtterance(text);
            utter.lang = "en-US";
            utter.rate = 0.98;
            activeRepeatStandaloneBtn = btn;
            btn.classList.add("is-repeating");
            btn.textContent = "播放中...";
            const done = () => {
              if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
              btn.classList.remove("is-repeating");
              btn.textContent = "播这一句";
              startRepeatCountdown(idx);
            };
            utter.onend = done;
            utter.onerror = done;
            window.speechSynthesis.speak(utter);
          } else {
            startRepeatCountdown(idx);
          }
        };
        if (audioSrc) {
          const srcUrl = audioSrc.includes("?") ? audioSrc : `${audioSrc}?v=${encodeURIComponent(RUN_DATE)}`;
          const audio = new Audio(srcUrl);
          repeatStandaloneAudio = audio;
          activeRepeatStandaloneBtn = btn;
          btn.classList.add("is-repeating");
          btn.textContent = "播放中...";
          audio.onended = () => {
            if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
            repeatStandaloneAudio = null;
            btn.classList.remove("is-repeating");
            btn.textContent = "播这一句";
            startRepeatCountdown(idx);
          };
          audio.onerror = () => {
            if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
            repeatStandaloneAudio = null;
            btn.classList.remove("is-repeating");
            btn.textContent = "播这一句";
            runTtsFallback();
          };
          const p = audio.play();
          if (p && typeof p.catch === "function") {
            p.catch(() => {
              if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
              repeatStandaloneAudio = null;
              btn.classList.remove("is-repeating");
              btn.textContent = "播这一句";
              runTtsFallback();
            });
          }
          return;
        }
        runTtsFallback();
      });
    });

    if (canRecordRepeat) {
      document.querySelectorAll(".en-repeat-rec-wrap").forEach((el) => { el.hidden = false; });
      document.querySelectorAll(".en-repeat-rec-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const idx = String(btn.dataset.repeatRec || "");
          const active = repeatRecorders.get(idx);
          if (active) {
            if (active.pending) {
              active.cancelled = true;
            } else {
              try { active.recorder.stop(); } catch (_) {}
            }
            return;
          }
          const started = await startControlledRecording(
            idx,
            repeatRecorders,
            `[data-repeat-playback="${idx}"]`,
            () => {
              btn.textContent = "录音回听";
              btn.classList.remove("is-repeating");
            },
            "scripted"
          );
          if (started) {
            btn.textContent = "停止录音";
            btn.classList.add("is-repeating");
          } else {
            document.querySelectorAll(".en-repeat-rec-wrap").forEach((el) => { el.hidden = true; });
          }
        });
      });
    }

    // Take an Interview (4 questions x 45s unprepped speaking countdown)
    const interviewRecorders = new Map();
    const interviewTimerIds = new Map();
    let interviewPromptAudio = null;
    let activeInterviewBtn = null;

    function stopInterviewPromptAudio() {
      if (interviewPromptAudio) {
        interviewPromptAudio.onended = null;
        interviewPromptAudio.onerror = null;
        try { interviewPromptAudio.pause(); } catch (_) {}
        interviewPromptAudio = null;
      }
      if (activeInterviewBtn) {
        activeInterviewBtn.textContent = "听面试官提问";
        activeInterviewBtn.disabled = false;
        activeInterviewBtn = null;
      }
    }

    function stopInterviewQuestion(idx) {
      const key = String(idx);
      const tid = interviewTimerIds.get(key);
      if (tid) {
        clearInterval(tid);
        interviewTimerIds.delete(key);
      }
      const stopBtn = document.querySelector(`[data-interview-stop="${key}"]`);
      if (stopBtn) stopBtn.hidden = true;
      const activeRec = interviewRecorders.get(key);
      if (activeRec) {
        if (activeRec.pending) {
          activeRec.cancelled = true;
        } else {
          try { activeRec.recorder.stop(); } catch (_) {}
        }
      }
    }

    function startInterviewCountdown(idx) {
      const key = String(idx);
      stopInterviewQuestion(key);
      const timerWrap = document.querySelector(`[data-interview-timer="${key}"]`);
      const secEl = document.querySelector(`[data-interview-sec="${key}"]`);
      const fillEl = document.querySelector(`[data-interview-fill="${key}"]`);
      const stopBtn = document.querySelector(`[data-interview-stop="${key}"]`);
      if (!timerWrap || !secEl || !fillEl) return;
      timerWrap.hidden = false;
      if (stopBtn) stopBtn.hidden = false;
      secEl.textContent = "45.0s";
      fillEl.style.width = "100%";

      if (canRecordRepeat) {
        playReadyBeep();
        startControlledRecording(key, interviewRecorders, `[data-interview-playback="${key}"]`, null, "interview");
      }

      const durationMs = 45000;
      const startedAt = Date.now();
      const tid = setInterval(() => {
        const elapsed = Date.now() - startedAt;
        const leftMs = Math.max(0, durationMs - elapsed);
        secEl.textContent = leftMs > 0 ? `${(leftMs / 1000).toFixed(1)}s` : "0.0s · 本题作答结束";
        fillEl.style.width = `${((leftMs / durationMs) * 100).toFixed(1)}%`;
        if (leftMs <= 0) {
          stopInterviewQuestion(key);
        }
      }, 100);
      interviewTimerIds.set(key, tid);
    }

    document.querySelectorAll(".en-interview-q-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.interviewQToggle || "");
        const qEl = document.querySelector(`[data-interview-q="${idx}"]`);
        if (!qEl) return;
        const willShow = qEl.hidden;
        qEl.hidden = !willShow;
        btn.textContent = willShow ? "隐藏题干" : "显示题干";
      });
    });

    document.querySelectorAll(".en-interview-stop-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.interviewStop || "");
        const secEl = document.querySelector(`[data-interview-sec="${idx}"]`);
        if (secEl) secEl.textContent = "已结束作答";
        stopInterviewQuestion(idx);
      });
    });

    document.querySelectorAll(".en-interview-play-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.interviewPlay || "");
        const audioSrc = String(btn.dataset.audioSrc || "").trim();
        const questionEn = String(btn.dataset.questionEn || "").trim();
        stopInterviewQuestion(idx);
        stopInterviewPromptAudio();
        pauseAllAudioElements();
        clearJpPlaybackUI();
        if ("speechSynthesis" in window) {
          try { window.speechSynthesis.cancel(); } catch (_) {}
        }

        const runSpeechFallback = () => {
          if ("speechSynthesis" in window && questionEn) {
            const utter = new SpeechSynthesisUtterance(questionEn);
            utter.lang = "en-US";
            utter.rate = 1.0;
            activeInterviewBtn = btn;
            btn.textContent = "提问播放中...";
            btn.disabled = true;
            const done = () => {
              if (activeInterviewBtn === btn) activeInterviewBtn = null;
              btn.textContent = "听面试官提问";
              btn.disabled = false;
              startInterviewCountdown(idx);
            };
            utter.onend = done;
            utter.onerror = done;
            window.speechSynthesis.speak(utter);
          } else {
            startInterviewCountdown(idx);
          }
        };

        if (audioSrc) {
          const srcUrl = audioSrc.includes("?") ? audioSrc : `${audioSrc}?v=${encodeURIComponent(RUN_DATE)}`;
          const audio = new Audio(srcUrl);
          interviewPromptAudio = audio;
          activeInterviewBtn = btn;
          btn.textContent = "提问播放中...";
          btn.disabled = true;
          audio.onended = () => {
            if (activeInterviewBtn === btn) activeInterviewBtn = null;
            interviewPromptAudio = null;
            btn.textContent = "听面试官提问";
            btn.disabled = false;
            startInterviewCountdown(idx);
          };
          audio.onerror = () => {
            if (activeInterviewBtn === btn) activeInterviewBtn = null;
            interviewPromptAudio = null;
            btn.textContent = "听面试官提问";
            btn.disabled = false;
            runSpeechFallback();
          };
          const p = audio.play();
          if (p && typeof p.catch === "function") {
            p.catch(() => {
              if (activeInterviewBtn === btn) activeInterviewBtn = null;
              interviewPromptAudio = null;
              btn.textContent = "听面试官提问";
              btn.disabled = false;
              runSpeechFallback();
            });
          }
          return;
        }
        runSpeechFallback();
      });
    });

    // 2026 TOEFL iBT Metrics Loop, 1.0–6.0 Profile Dashboard, Exam Mode & Dual-Mode Essay Writing
    function formatTimerMMSS(sec) {
      const s = Math.max(0, Math.floor(sec));
      return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    }

    function createCountdownController(displayId, barId, startBtnId, resetBtnId, durationSec) {
      const displayEl = document.getElementById(displayId);
      const barEl = document.getElementById(barId);
      const startBtn = document.getElementById(startBtnId);
      const resetBtn = document.getElementById(resetBtnId);
      let leftSec = durationSec;
      let tid = null;
      const paint = () => {
        if (displayEl) displayEl.textContent = leftSec <= 0 ? "00:00 · 时间到" : formatTimerMMSS(leftSec);
        if (barEl) barEl.classList.toggle("is-warn", leftSec <= Math.min(30, Math.floor(durationSec * 0.2)));
      };
      const stop = () => {
        if (tid) {
          clearInterval(tid);
          tid = null;
        }
        if (startBtn) startBtn.textContent = leftSec > 0 && leftSec < durationSec ? "继续计时" : "开始计时";
      };
      const reset = () => {
        stop();
        leftSec = durationSec;
        paint();
        if (startBtn) startBtn.textContent = "开始计时";
      };
      if (startBtn) {
        startBtn.addEventListener("click", () => {
          if (tid) {
            stop();
            return;
          }
          if (leftSec <= 0) leftSec = durationSec;
          startBtn.textContent = "暂停计时";
          tid = setInterval(() => {
            leftSec -= 1;
            paint();
            if (leftSec <= 0) stop();
          }, 1000);
        });
      }
      if (resetBtn) resetBtn.addEventListener("click", reset);
      paint();
      return { stop, reset };
    }

    const studyMeta = loadTodayStudyData() || {};
    const readTimerCtrl = createCountdownController(
      "en-read-timer-display",
      "en-read-timer-bar",
      "en-read-timer-start",
      "en-read-timer-reset",
      studyMeta.reading_task_type === "daily_life" ? 180 : 240
    );
    const cwTimerCtrl = createCountdownController(
      "cw-timer-display",
      "cw-timer-bar",
      "cw-timer-start",
      "cw-timer-reset",
      120
    );
    const essayPromptBox = document.getElementById("en-essay-prompt-box");
    const essayTaskType = essayPromptBox?.dataset?.essayTask || "academic_discussion";
    createCountdownController(
      "en-essay-timer-display",
      "en-essay-timer-bar",
      "en-essay-timer-start",
      "en-essay-timer-reset",
      essayTaskType === "write_email" ? 420 : 600
    );

    // Writing dual-mode switcher (translation warm-up vs 2026 TOEFL full essay)
    const writingTransPane = document.getElementById("en-writing-translation-pane");
    const writingEssayPane = document.getElementById("en-writing-essay-pane");
    const writingModeBtns = Array.from(document.querySelectorAll("[data-writing-mode]"));
    function setWritingMode(mode) {
      const isEssay = mode === "essay";
      if (writingTransPane) writingTransPane.hidden = isEssay;
      if (writingEssayPane) writingEssayPane.hidden = !isEssay;
      writingModeBtns.forEach((b) => {
        const on = b.dataset.writingMode === mode;
        b.classList.toggle("active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
      });
    }
    writingModeBtns.forEach((btn) => {
      btn.addEventListener("click", () => setWritingMode(btn.dataset.writingMode));
    });

    const essayBoxEl = document.getElementById("en-essay-box");
    const essayWordCountEl = document.getElementById("en-essay-word-count");
    let latestEssayCorrectedEn = "";
    function updateEssayWordCount() {
      if (!essayBoxEl || !essayWordCountEl) return;
      const wc = String(essayBoxEl.value || "").trim().split(/\s+/).filter(Boolean).length;
      essayWordCountEl.textContent = `${wc} 词`;
    }
    if (essayBoxEl) {
      essayBoxEl.addEventListener("input", updateEssayWordCount);
      updateEssayWordCount();
    }

    const gradeEssayBtn = document.getElementById("grade-en-essay-btn");
    if (gradeEssayBtn && essayBoxEl) {
      gradeEssayBtn.addEventListener("click", async () => {
        const statusEl = document.getElementById("en-essay-status");
        const outEl = document.getElementById("en-essay-grade-result");
        const draft = String(essayBoxEl.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写出英文邮件或讨论回复，再提交评分。";
          essayBoxEl.focus();
          return;
        }
        gradeEssayBtn.disabled = true;
        if (statusEl) statusEl.textContent = "AI 正在按 2026 托福 1.0–6.0 标准评分...";
        try {
          const resp = await callGeminiGrade({
            mode: "en",
            writing_mode: "essay",
            task_type: essayTaskType,
            scenario_text: essayPromptBox?.dataset?.essayScenario || "",
            user_draft: draft,
            is_retest: true,
          });
          if (statusEl) {
            const doneCb = dailyCheckByKey.get("en_output");
            statusEl.textContent = doneCb && doneCb.checked
              ? ""
              : "批改完成；点击「完成本题并加入明日复习队列」即可收录复习并打卡";
          }
          renderGradeResult(outEl, resp.result, "en", { model: resp.model, userDraft: draft });
          if (resp.result?.corrected_en) {
            latestEssayCorrectedEn = String(resp.result.corrected_en).trim();
          }
          const bandNum = Number(resp.result?.band_6_num);
          if (Number.isFinite(bandNum) && bandNum > 0) {
            recordEnMetricsPatch({ writing: { band: bandNum, mode: "essay" } });
          }
        } catch (err) {
          if (statusEl) statusEl.textContent = "";
          renderGradeError(outEl, err?.message || "整篇评分请求失败");
        } finally {
          gradeEssayBtn.disabled = false;
        }
      });
    }

    const completeEssayBtn = document.getElementById("complete-en-essay-btn");
    if (completeEssayBtn && essayBoxEl) {
      completeEssayBtn.addEventListener("click", () => {
        const statusEl = document.getElementById("en-essay-status");
        const draft = String(essayBoxEl.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写完作文再加入复习队列。";
          essayBoxEl.focus();
          return;
        }
        const essayScenario = essayPromptBox?.dataset?.essayScenario || "";
        const essayRef =
          latestEssayCorrectedEn ||
          String(studyMeta.en_writing_task?.sample_response || "").trim() ||
          "";
        upsertStudyHistory({
          id: `en_essay_${RUN_DATE}`,
          kind: "en",
          writing_mode: "essay",
          task_type: essayTaskType,
          scenario_text: essayScenario.slice(0, 2000),
          source_date: RUN_DATE,
          prompt: `[2026 ${essayTaskType === "write_email" ? "Write an Email" : "Academic Discussion"}] ${essayScenario}`.slice(0, 600),
          reference: essayRef,
          hint_note: "整篇真题写作（可回看升格范文）",
          user_draft: draft.slice(0, 1800),
          completed_date: RUN_DATE,
          next_review_date: addDays(RUN_DATE, 1),
          interval_days: 1,
          passed_count: 0,
        });
        markTaskCompleted("en_output");
        renderReviewQueue();
        if (statusEl) statusEl.textContent = "已加入明日复习队列并打卡 ✓";
      });
    }

    // Progressive exam mode toggle
    const examModeBtn = document.getElementById("en-exam-mode-toggle");
    const examModeBar = document.getElementById("en-exam-mode-bar");
    const examModeDesc = document.getElementById("en-exam-mode-desc");
    const listenExamBadge = document.getElementById("en-listen-exam-badge");
    const readTimerBar = document.getElementById("en-read-timer-bar");
    const cwTimerBar = document.getElementById("cw-timer-bar");
    const unlockListenBtn = document.getElementById("en-listen-unlock-review");

    function applyExamMode(on, persist = false) {
      const listenCompleted =
        enListenCards.length > 0 && enListenCards.every((c) => c.dataset.locked === "1");
      const shouldLockAudio = Boolean(on) && !listenCompleted;
      examAudioLocked = shouldLockAudio;
      if (examModeBtn) {
        examModeBtn.classList.toggle("active", on);
        examModeBtn.setAttribute("aria-pressed", on ? "true" : "false");
        examModeBtn.textContent = on ? "托福实战模式：开" : "托福实战模式：关";
      }
      if (examModeBar) examModeBar.classList.toggle("is-exam", on);
      if (examModeDesc) {
        examModeDesc.textContent = on
          ? "托福实战已开启：听力锁进度条只播 1 遍，阅读/补全限时已就绪，写作已切换为整篇模式。"
          : "轻量日练（不限时、可复听）；开启后锁听力进度条并启用限时与整篇写作。";
      }
      if (listenExamBadge) listenExamBadge.hidden = !shouldLockAudio;
      if (readTimerBar) readTimerBar.hidden = !on;
      if (cwTimerBar) cwTimerBar.hidden = !on;
      if (!on) {
        readTimerCtrl.stop();
        cwTimerCtrl.stop();
      } else {
        setWritingMode("essay");
      }
      if (persist) saveJSON(enExamModeKey, { on: Boolean(on) });
    }
    if (examModeBtn) {
      examModeBtn.addEventListener("click", () => {
        const nextOn = examModeBtn.getAttribute("aria-pressed") !== "true";
        applyExamMode(nextOn, true);
      });
    }
    setExamAudioLockedState = (locked, autoUnlocked = false) => {
      examAudioLocked = Boolean(locked);
      if (listenExamBadge) {
        listenExamBadge.hidden = !examAudioLocked;
        const span = listenExamBadge.querySelector("span");
        if (span && span.dataset.baseText && examAudioLocked) {
          span.textContent = span.dataset.baseText;
        }
      }
      if (!examAudioLocked && autoUnlocked && toeflAudioDoneHint) {
        toeflAudioDoneHint.textContent = "✓ 4 题作答完成，已自动解锁音频拖动与精听复盘。";
        toeflAudioDoneHint.hidden = false;
      }
    };
    if (unlockListenBtn) {
      unlockListenBtn.addEventListener("click", () => {
        setExamAudioLockedState(false, false);
      });
    }
    if (loadJSON(enExamModeKey, { on: false })?.on) {
      applyExamMode(true, false);
    }

    // 14-day en_metrics storage & 1.0–6.0 TOEFL profile dashboard
    function renderToeflProfileCard(recentRowsOpt) {
      const card = document.getElementById("toefl-profile-card");
      if (!card) return;
      const rows = Array.isArray(recentRowsOpt) ? recentRowsOpt : loadJSON(enProfileKey, []);
      const profile = window.__SYNC_MERGE__?.computeToeflBandProfile
        ? window.__SYNC_MERGE__.computeToeflBandProfile(rows)
        : null;
      if (!profile) return;
      const fmtB = (v) => (v !== null && Number.isFinite(v) ? Number(v).toFixed(1) : "--");
      const overallEl = document.getElementById("toefl-overall-band");
      const cefrEl = document.getElementById("toefl-overall-cefr");
      const metaEl = document.getElementById("toefl-profile-meta");
      if (overallEl) overallEl.textContent = fmtB(profile.overall);
      if (cefrEl) {
        cefrEl.textContent = profile.overall !== null
          ? `${profile.cefr} · 约 ${profile.legacyRange}`
          : "待积累";
      }
      if (metaEl && profile.days > 0) {
        metaEl.textContent = `已汇总近 ${profile.days} 天真实数据 · 2026 ETS 1.0–6.0 半分制`;
      }
      const secPairs = [
        ["reading", profile.sections.reading, profile.accuracy.reading !== null ? `正确率 ${profile.accuracy.reading}%` : "尚无记录"],
        ["listening", profile.sections.listening, profile.accuracy.listening !== null ? `正确率 ${profile.accuracy.listening}%` : "尚无记录"],
        ["writing", profile.sections.writing, profile.sections.writing !== null ? "AI 评分均值" : (profile.accuracy.builder !== null ? `连词 ${profile.accuracy.builder}%` : "尚无记录")],
        ["speaking", profile.sections.speaking, profile.sections.speaking !== null ? "AI 评测均值" : "尚无记录"],
      ];
      secPairs.forEach(([sec, val, sub]) => {
        const bEl = document.getElementById(`toefl-band-${sec}`);
        const aEl = document.getElementById(`toefl-acc-${sec}`);
        if (bEl) bEl.textContent = fmtB(val);
        if (aEl) aEl.textContent = sub;
      });
      const weakEl = document.getElementById("toefl-weak-summary");
      if (weakEl) {
        weakEl.innerHTML = "";
        const hasWeak = (profile.weakTags?.length || 0) > 0 || (profile.wrongWords?.length || 0) > 0 || (profile.redWords?.length || 0) > 0;
        if (!hasWeak) {
          const p = document.createElement("p");
          p.className = "muted-note";
          p.textContent = "完成今日听读、补全单词、写作或口语评测后，这里会自动沉淀错题型与易错词。";
          weakEl.appendChild(p);
        } else {
          if (profile.weakTags?.length) {
            const row = document.createElement("div");
            row.className = "toefl-weak-chips";
            profile.weakTags.forEach((wt) => {
              const s = document.createElement("span");
              s.className = "toefl-weak-chip";
              s.textContent = `${wt.tag} ×${wt.count}`;
              row.appendChild(s);
            });
            weakEl.appendChild(row);
          }
          const words = [...(profile.wrongWords || []), ...(profile.redWords || [])];
          if (words.length) {
            const row = document.createElement("div");
            row.className = "toefl-weak-chips";
            Array.from(new Set(words)).slice(0, 14).forEach((w) => {
              const s = document.createElement("span");
              s.className = "toefl-weak-chip is-word";
              s.textContent = w;
              row.appendChild(s);
            });
            weakEl.appendChild(row);
          }
        }
      }
    }

    function mergeRecentEnMetrics(cloudRecent, localTodayObj) {
      const byDate = new Map();
      const stored = loadJSON(enProfileKey, []);
      (Array.isArray(stored) ? stored : []).forEach((it) => {
        if (it && it.date && it.metrics) byDate.set(it.date, it.metrics);
      });
      (Array.isArray(cloudRecent) ? cloudRecent : []).forEach((it) => {
        if (!it || !it.date || !it.metrics) return;
        const prev = byDate.get(it.date) || {};
        byDate.set(
          it.date,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", prev, it.metrics)
            : { ...prev, ...it.metrics }
        );
      });
      if (localTodayObj && typeof localTodayObj === "object" && Object.keys(localTodayObj).length) {
        const prev = byDate.get(RUN_DATE) || {};
        byDate.set(
          RUN_DATE,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", prev, localTodayObj)
            : { ...prev, ...localTodayObj }
        );
      }
      const nextRows = Array.from(byDate.entries())
        .sort((a, b) => a[0].localeCompare(b[0]))
        .slice(-14)
        .map(([date, metrics]) => ({ date, metrics }));
      saveJSON(enProfileKey, nextRows);
      renderToeflProfileCard(nextRows);
      return nextRows;
    }

    function recordEnMetricsPatch(patch) {
      if (!patch || typeof patch !== "object") return;
      const prev = loadJSON(enMetricsKey, {});
      const merged = window.__SYNC_MERGE__?.mergeDailyProgress
        ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", prev, patch)
        : { ...prev, ...patch };
      saveJSON(enMetricsKey, merged);
      mergeRecentEnMetrics([], merged);
      syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "en_metrics", patch });
    }

    // 30-day JLPT jp_metrics storage & calm stage-readiness banner (filtered strictly by stage_key)
    function renderJpReadinessBanner(recentRowsOpt) {
      const el = document.getElementById("jp-readiness-banner");
      if (!el) return;
      const curKey = String(JP_STAGE.stage_key || `N5-W${JAPANESE_WEEK}`);
      const cutoffDate = addDays(RUN_DATE, -29);
      const rows = Array.isArray(recentRowsOpt) ? recentRowsOpt : loadJSON(jpMetricsHistoryKey, []);
      let activeDays = 0;
      let totalDone = 0;
      let totalOk = 0;
      (Array.isArray(rows) ? rows : []).forEach((row) => {
        if (!row || !row.date || String(row.date) < cutoffDate) return;
        const m = row.metrics && typeof row.metrics === "object" ? row.metrics : null;
        if (!m || String(m.stage_key || "") !== curKey) return;
        let dayDone = 0;
        let dayOk = 0;
        ["vocab", "reading", "listening", "phon", "builder", "cloze"].forEach((k) => {
          const s = m[k];
          if (s && typeof s === "object") {
            dayDone += Math.max(0, Number(s.done || 0) || 0);
            dayOk += Math.max(0, Number(s.correct || 0) || 0);
          }
        });
        if (dayDone > 0) {
          activeDays += 1;
          totalDone += dayDone;
          totalOk += dayOk;
        }
      });
      const minDays = Number(JP_STAGE.readiness_min_days || 7);
      const minItems = Number(JP_STAGE.readiness_min_items || 25);
      const minAcc = Number(JP_STAGE.readiness_min_acc || 0.8);
      const acc = totalDone > 0 ? totalOk / totalDone : 0;
      const isReady = activeDays >= minDays && totalDone >= minItems && acc >= minAcc;
      const dismissKey = `db_jp_ready_dismissed_${curKey}`;
      let dismissed = false;
      try { dismissed = localStorage.getItem(dismissKey) === "1"; } catch (_) {}
      if (isReady && !dismissed) {
        el.innerHTML = "";
        const txt = document.createElement("span");
        const nextLbl = String(JP_STAGE.next_stage_label || "").trim();
        txt.textContent = nextLbl
          ? `当前阶段（${JP_STAGE.label || curKey}）已累计 ${activeDays} 天 / 正确率 ${Math.round(acc * 100)}%（${totalOk}/${totalDone}），基础很稳，准备好后可升档至「${nextLbl}」。`
          : `当前阶段（${JP_STAGE.label || curKey}）已累计 ${activeDays} 天 / 正确率 ${Math.round(acc * 100)}%（${totalOk}/${totalDone}），本阶段已非常稳固，可继续保持日常巩固。`;
        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.className = "tool-toggle";
        closeBtn.textContent = "知道了";
        closeBtn.addEventListener("click", () => {
          try { localStorage.setItem(dismissKey, "1"); } catch (_) {}
          el.hidden = true;
        });
        el.appendChild(txt);
        el.appendChild(closeBtn);
        el.classList.add("is-ready");
        el.hidden = false;
      } else if (totalDone > 0) {
        el.innerHTML = "";
        const txt = document.createElement("span");
        txt.textContent = `当前阶段：${JP_STAGE.label || curKey} · 近 30 天已练 ${activeDays} 天 / ${totalOk}/${totalDone}（${Math.round(acc * 100)}%）`;
        el.appendChild(txt);
        el.classList.remove("is-ready");
        el.hidden = false;
      } else {
        el.hidden = true;
      }
    }

    function mergeRecentJpMetrics(cloudRows, localTodayObj) {
      const byDate = new Map();
      const stored = loadJSON(jpMetricsHistoryKey, []);
      (Array.isArray(stored) ? stored : []).forEach((it) => {
        if (it && it.date && it.metrics) byDate.set(it.date, it.metrics);
      });
      (Array.isArray(cloudRows) ? cloudRows : []).forEach((it) => {
        if (!it || !it.date || !it.metrics) return;
        const prev = byDate.get(it.date) || {};
        byDate.set(
          it.date,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", prev, it.metrics)
            : { ...prev, ...it.metrics }
        );
      });
      if (localTodayObj && typeof localTodayObj === "object" && Object.keys(localTodayObj).length) {
        const prev = byDate.get(RUN_DATE) || {};
        byDate.set(
          RUN_DATE,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", prev, localTodayObj)
            : { ...prev, ...localTodayObj }
        );
      }
      const nextRows = Array.from(byDate.entries())
        .sort((a, b) => a[0].localeCompare(b[0]))
        .slice(-30)
        .map(([date, metrics]) => ({ date, metrics }));
      saveJSON(jpMetricsHistoryKey, nextRows);
      renderJpReadinessBanner(nextRows);
      return nextRows;
    }

    function recordJpMetricsPatch(patch) {
      if (!patch || typeof patch !== "object") return;
      const stamped = { ...patch, stage_key: String(JP_STAGE.stage_key || `N5-W${JAPANESE_WEEK}`), updated_at: Date.now() };
      const prev = loadJSON(jpMetricsKey, {});
      const merged = window.__SYNC_MERGE__?.mergeDailyProgress
        ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", prev, stamped)
        : { ...prev, ...stamped };
      saveJSON(jpMetricsKey, merged);
      mergeRecentJpMetrics([], merged);
      syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_metrics", patch: stamped });
    }
    renderJpReadinessBanner();

    const speakingDoneBtn = document.getElementById("speaking-mark-done-btn");
    if (speakingDoneBtn) {
      speakingDoneBtn.addEventListener("click", () => {
        markTaskCompleted("en_speaking");
        speakingDoneBtn.textContent = "已打卡口语 ✓";
      });
    }

    initialHydrating = false;
    renderToeflProfileCard();
    renderTaskSubProgress();
    activate(location.hash.slice(1) || "today");
    if (DEMO_MODE) {
      setSyncPill("交互演示模式（本地保存）", "纯静态交互演示版；部署至 Cloudflare 后支持多端 D1 云同步");
    } else {
      hydrateFromCloud(true);
    }
