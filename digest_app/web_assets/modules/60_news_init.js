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

    if (typeof initQuestionStepper === "function" && jpVocabCards.length > 1) {
      initQuestionStepper({
        groupId: "jp_voca",
        cards: jpVocabCards,
        isLocked: (c) => c.dataset.locked === "1",
        isCorrect: (c) => c.dataset.answeredCorrect === "1",
      });
    }
    initialHydrating = false;
    reconcileCompletedTasks();
    if (typeof refreshTranslationDecisionUI === "function") refreshTranslationDecisionUI();
    if (typeof syncAllQuestionSteppers === "function") syncAllQuestionSteppers(true);
    renderToeflProfileCard();
    renderTaskSubProgress();
    activate(location.hash.slice(1) || "today");
    if (NO_SYNC_SANDBOX) {
      setSyncPill("沙盒测试（不入云）", "当前处于 ?nosync=1 沙盒测试模式，做题不写入云端也不计入能力画像");
    } else if (DEMO_MODE) {
      setSyncPill("交互演示模式（本地保存）", "纯静态交互演示版；部署至 Cloudflare 后支持多端 D1 云同步");
    } else {
      hydrateFromCloud(true);
    }
