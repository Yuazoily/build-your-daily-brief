(function () {
  "use strict";

  const core = window.DailyBriefWizardCore;
  if (!core) return;

  let uiLang = "zh";
  const state = core.createDefaultState();

  const UI_COPY = {
    zh: {
      headerSubtitle: "可视化定制向导",
      backToDemo: "← 返回交互演示",
      heroTitle: "30 秒配出你专属的每日学习 & 双语早报",
      heroDesc: "无需手改 JSON 或死记参数。勾选目标、订阅源、配色与时区，右侧实时预览效果，一键复制给任意 AI 或下载 config.json。",
      secTracks: "1. 学习模块与每日节奏",
      lblEnglish: "英语模块（听读 / 连词 / 写作 / 口语）",
      lblJapanese: "日语模块（JLPT N5–N4 拼句 / 变形 / 听解）",
      lblReview: "艾宾浩斯间隔复习（Review）",
      lblEnGoal: "英语备考目标",
      lblDailyMin: "每日投入时长（分钟）",
      lblJpLevel: "日语阶段",
      lblJpWeek: "日语周进度（Week 1–4）",
      secNews: "2. 双语新闻源（17 个免费精选 + 自定义 RSS）",
      lblPerCat: "每类展示条数",
      selectAll: "全选",
      clearAll: "清空",
      lblAddFeed: "添加自定义 RSS / Atom 源",
      addBtn: "添加",
      secTheme: "3. 界面配色与强调色",
      lblCustomAccent: "自定义主色",
      resetAccent: "恢复预设色",
      secDeploy: "4. AI 服务、云同步与刷新时间",
      lblAiProvider: "主力 AI 服务",
      lblProjName: "Cloudflare Pages 项目名",
      lblTimezone: "所在时区",
      lblHour: "每日自动刷新时间",
      lblD1Sync: "启用 Cloudflare D1 免费多端云同步（手机/电脑共享进度与复习队列）",
      previewTitle: "实时效果预览",
      tabPrompt: "AI 定制指令",
      tabConfig: "config.json & CSS",
      tabChecklist: "上线清单",
      copyPrompt: "复制 AI 定制指令",
      downloadConfig: "下载 config.json",
      copyConfig: "复制 JSON",
      copyCss: "复制主题 CSS",
      copied: "已复制 ✓",
      localOnly: "仅本地存储",
      d1SyncOn: "D1 云同步",
    },
    en: {
      headerSubtitle: "Visual Configurator",
      backToDemo: "← Back to Live Demo",
      heroTitle: "Build your custom Daily Brief in 30 seconds",
      heroDesc: "Skip hand-editing JSON. Pick study tracks, free RSS feeds, palette, and schedule — preview live and copy a ready-to-run AI prompt or config.json.",
      secTracks: "1. Study Tracks & Daily Pace",
      lblEnglish: "English track (Listening / Reading / Builder / Writing / Speaking)",
      lblJapanese: "Japanese track (JLPT N5–N4 Ordering / Drills / Listening)",
      lblReview: "Spaced-Repetition Review Queue",
      lblEnGoal: "English Target Goal",
      lblDailyMin: "Daily Minutes",
      lblJpLevel: "Japanese Level",
      lblJpWeek: "Japanese Week (1–4)",
      secNews: "2. Bilingual News Feeds (17 Free + Custom RSS)",
      lblPerCat: "Items per category",
      selectAll: "Select all",
      clearAll: "Clear",
      lblAddFeed: "Add Custom RSS / Atom Feed",
      addBtn: "Add",
      secTheme: "3. Visual Theme & Accent Color",
      lblCustomAccent: "Custom Accent",
      resetAccent: "Reset Preset",
      secDeploy: "4. AI Provider, Cloud Sync & Schedule",
      lblAiProvider: "AI Provider",
      lblProjName: "Cloudflare Pages Project",
      lblTimezone: "Timezone",
      lblHour: "Daily Refresh Hour",
      lblD1Sync: "Enable optional Cloudflare D1 free cloud sync across devices",
      previewTitle: "Live Mini Preview",
      tabPrompt: "AI Prompt",
      tabConfig: "config.json & CSS",
      tabChecklist: "Deploy Checklist",
      copyPrompt: "Copy AI Prompt",
      downloadConfig: "Download config.json",
      copyConfig: "Copy JSON",
      copyCss: "Copy Theme CSS",
      copied: "Copied ✓",
      localOnly: "Local storage",
      d1SyncOn: "D1 Sync",
    },
  };

  const el = (id) => document.getElementById(id);

  function setText(id, text) {
    const node = el(id);
    if (node) node.textContent = text;
  }

  function applyCopy() {
    const c = UI_COPY[uiLang];
    setText("header-subtitle", c.headerSubtitle);
    setText("back-to-demo", c.backToDemo);
    setText("hero-title", c.heroTitle);
    setText("hero-desc", c.heroDesc);
    setText("sec-tracks-title", c.secTracks);
    setText("lbl-english", c.lblEnglish);
    setText("lbl-japanese", c.lblJapanese);
    setText("lbl-review", c.lblReview);
    setText("lbl-en-goal", c.lblEnGoal);
    setText("lbl-daily-min", c.lblDailyMin);
    setText("lbl-jp-level", c.lblJpLevel);
    setText("lbl-jp-week", c.lblJpWeek);
    setText("sec-news-title", c.secNews);
    setText("lbl-per-cat", c.lblPerCat);
    setText("feeds-select-all", c.selectAll);
    setText("feeds-clear-all", c.clearAll);
    setText("lbl-add-feed", c.lblAddFeed);
    setText("cf-add-btn", c.addBtn);
    setText("sec-theme-title", c.secTheme);
    setText("lbl-custom-accent", c.lblCustomAccent);
    setText("reset-accent-btn", c.resetAccent);
    setText("sec-deploy-title", c.secDeploy);
    setText("lbl-ai-provider", c.lblAiProvider);
    setText("lbl-proj-name", c.lblProjName);
    setText("lbl-timezone", c.lblTimezone);
    setText("lbl-hour", c.lblHour);
    setText("lbl-d1-sync", c.lblD1Sync);
    setText("preview-title", c.previewTitle);
    setText("tab-out-prompt", c.tabPrompt);
    setText("tab-out-config", c.tabConfig);
    setText("tab-out-checklist", c.tabChecklist);
    setText("copy-prompt-btn", c.copyPrompt);
    setText("download-config-btn", c.downloadConfig);
    setText("copy-config-btn", c.copyConfig);
    setText("copy-css-btn", c.copyCss);
  }

  function renderPresets() {
    const grid = el("preset-grid");
    grid.textContent = "";
    Object.values(core.PRESETS).forEach((preset) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `wiz-preset-btn${state.presetId === preset.id ? " active" : ""}`;
      const top = document.createElement("div");
      top.className = "wiz-preset-top";
      const title = document.createElement("strong");
      title.textContent = uiLang === "en" ? preset.titleEn : preset.titleZh;
      const badge = document.createElement("span");
      badge.textContent = preset.time;
      top.appendChild(title);
      top.appendChild(badge);
      const desc = document.createElement("div");
      desc.className = "wiz-preset-desc";
      desc.textContent = uiLang === "en" ? preset.descEn : preset.descZh;
      btn.appendChild(top);
      btn.appendChild(desc);
      btn.addEventListener("click", () => {
        state.presetId = preset.id;
        Object.entries(preset.patch).forEach(([k, v]) => {
          state[k] = Array.isArray(v) ? [...v] : v;
        });
        syncInputsFromState();
        renderAll();
      });
      grid.appendChild(btn);
    });
  }

  function renderFeedGroups() {
    const wrap = el("feed-groups");
    wrap.textContent = "";
    const enabled = new Set(state.enabledFeedIds);
    core.CATEGORIES.forEach((cat) => {
      const grp = document.createElement("div");
      grp.className = "wiz-feed-group";
      const h = document.createElement("h3");
      h.textContent = uiLang === "en" ? cat.en : cat.zh;
      grp.appendChild(h);
      core.BUILTIN_FEEDS.filter((f) => f.category === cat.key).forEach((feed) => {
        const row = document.createElement("div");
        row.className = "wiz-feed-item";
        const lbl = document.createElement("label");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = enabled.has(feed.id);
        cb.addEventListener("change", () => {
          const next = new Set(state.enabledFeedIds);
          if (cb.checked) next.add(feed.id);
          else next.delete(feed.id);
          state.enabledFeedIds = Array.from(next);
          state.presetId = "";
          renderOutputsAndPreview();
          renderPresets();
        });
        const nameSpan = document.createElement("span");
        nameSpan.textContent = feed.name;
        lbl.appendChild(cb);
        lbl.appendChild(nameSpan);
        const lang = document.createElement("span");
        lang.className = "wiz-feed-lang";
        lang.textContent = feed.lang;
        row.appendChild(lbl);
        row.appendChild(lang);
        grp.appendChild(row);
      });
      wrap.appendChild(grp);
    });

    const cfCat = el("cf-cat");
    const prevCat = cfCat.value;
    cfCat.textContent = "";
    core.CATEGORIES.forEach((cat) => {
      const opt = document.createElement("option");
      opt.value = cat.key;
      opt.textContent = uiLang === "en" ? cat.en : cat.zh;
      cfCat.appendChild(opt);
    });
    if (prevCat) cfCat.value = prevCat;

    const cfList = el("cf-list");
    cfList.textContent = "";
    state.customFeeds.forEach((cf, idx) => {
      const chip = document.createElement("span");
      chip.className = "wiz-cf-chip";
      chip.textContent = `${cf.name} (${cf.category})`;
      const rm = document.createElement("button");
      rm.type = "button";
      rm.setAttribute("aria-label", "Remove feed");
      rm.textContent = "×";
      rm.addEventListener("click", () => {
        state.customFeeds.splice(idx, 1);
        renderFeedGroups();
        renderOutputsAndPreview();
      });
      chip.appendChild(rm);
      cfList.appendChild(chip);
    });
  }

  function renderThemes() {
    const grid = el("theme-grid");
    grid.textContent = "";
    Object.values(core.THEMES).forEach((t) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `wiz-theme-btn${state.themeId === t.id ? " active" : ""}`;
      const sw = document.createElement("div");
      sw.className = "wiz-swatches";
      [t.bg, t.surface, t.accent, t.ink].forEach((hex) => {
        const dot = document.createElement("span");
        dot.style.background = hex;
        sw.appendChild(dot);
      });
      const nm = document.createElement("div");
      nm.className = "wiz-theme-name";
      nm.textContent = uiLang === "en" ? t.nameEn : t.nameZh;
      btn.appendChild(sw);
      btn.appendChild(nm);
      btn.addEventListener("click", () => {
        state.themeId = t.id;
        state.customAccent = "";
        el("opt-custom-accent").value = t.accent;
        renderThemes();
        renderOutputsAndPreview();
      });
      grid.appendChild(btn);
    });
  }

  function populateSelects() {
    const tzSel = el("opt-timezone");
    tzSel.textContent = "";
    core.TIMEZONE_OPTIONS.forEach((tz) => {
      const opt = document.createElement("option");
      opt.value = tz.id;
      opt.textContent = uiLang === "en" ? tz.labelEn : tz.labelZh;
      tzSel.appendChild(opt);
    });
    tzSel.value = state.timezone;

    const hrSel = el("opt-hour");
    if (!hrSel.options.length) {
      for (let h = 0; h < 24; h += 1) {
        const opt = document.createElement("option");
        opt.value = String(h);
        opt.textContent = `${String(h).padStart(2, "0")}:00`;
        hrSel.appendChild(opt);
      }
    }
    hrSel.value = String(state.refreshHour);
  }

  function syncInputsFromState() {
    el("opt-english").checked = state.enableEnglish;
    el("opt-japanese").checked = state.enableJapanese;
    el("opt-review").checked = state.enableReview;
    el("opt-en-goal").value = state.englishGoal;
    el("opt-daily-min").value = String(state.dailyMinutes);
    el("opt-jp-level").value = state.japaneseLevel;
    el("opt-jp-week").value = String(state.japaneseWeek);
    el("opt-per-cat").value = String(state.maxItemsPerCategory);
    el("opt-ai-provider").value = state.aiProvider;
    el("opt-proj-name").value = state.projectName;
    el("opt-timezone").value = state.timezone;
    el("opt-hour").value = String(state.refreshHour);
    el("opt-d1-sync").checked = state.enableD1Sync;
    const tokens = core.resolveThemeTokens(state);
    el("opt-custom-accent").value = tokens.accent;
    el("wrap-en-goal").hidden = !state.enableEnglish;
    el("wrap-jp-level").hidden = !state.enableJapanese;
    el("wrap-jp-week").hidden = !state.enableJapanese;
  }

  function renderOutputsAndPreview() {
    const c = UI_COPY[uiLang];
    const totalSelected = state.enabledFeedIds.length + state.customFeeds.length;
    setText("feed-count-badge", `${totalSelected} / ${core.BUILTIN_FEEDS.length + state.customFeeds.length}`);

    const schedule = core.computeCronForTimezone(state.timezone, state.refreshHour);
    setText("preview-cron-badge", schedule.cron);
    setText(
      "cron-hint",
      uiLang === "en"
        ? `GitHub Actions runs at UTC ${String(schedule.utcHour).padStart(2, "0")}:00 → cron: "${schedule.cron}".`
        : `对应 GitHub Actions UTC ${String(schedule.utcHour).padStart(2, "0")}:00 → cron: "${schedule.cron}"。`
    );

    // Mini preview theme
    const tokens = core.resolveThemeTokens(state);
    const mini = el("mini-app");
    mini.style.setProperty("--m-bg", tokens.bg);
    mini.style.setProperty("--m-surface", tokens.surface);
    mini.style.setProperty("--m-surface2", tokens.surface2);
    mini.style.setProperty("--m-ink", tokens.ink);
    mini.style.setProperty("--m-muted", tokens.muted);
    mini.style.setProperty("--m-line", tokens.line);
    mini.style.setProperty("--m-accent", tokens.accent);
    mini.style.setProperty("--m-accent-soft", tokens.accentSoft);

    const tabsWrap = el("mini-tabs");
    tabsWrap.textContent = "";
    core.buildActiveTabs(state).forEach((tab, idx) => {
      const span = document.createElement("span");
      span.className = `mini-tab${idx === 0 ? " active" : ""}`;
      span.textContent = tab;
      tabsWrap.appendChild(span);
    });

    setText("mini-pill", `${state.dailyMinutes} min/day`);
    setText("mini-sync", state.enableD1Sync ? c.d1SyncOn : c.localOnly);

    const list = el("mini-checklist");
    list.textContent = "";
    core.buildChecklistPreview(state).forEach((txt) => {
      const li = document.createElement("li");
      li.textContent = txt;
      list.appendChild(li);
    });

    const cfg = core.buildConfigJson(state);
    const catCounts = {};
    cfg.sources.forEach((s) => {
      catCounts[s.category] = (catCounts[s.category] || 0) + 1;
    });
    const newsBar = el("mini-news-bar");
    newsBar.textContent = "";
    core.CATEGORIES.forEach((cat) => {
      if (!catCounts[cat.key]) return;
      const chip = document.createElement("span");
      chip.className = "mini-news-pill";
      chip.textContent = `${uiLang === "en" ? cat.en : cat.zh} (${catCounts[cat.key]})`;
      newsBar.appendChild(chip);
    });

    // Outputs
    setText("out-prompt", core.buildAiPrompt(state, uiLang));
    setText("out-config", JSON.stringify(cfg, null, 2));
    setText("out-css", core.buildThemeCssSnippet(state));
    const ol = el("out-checklist");
    ol.textContent = "";
    core.buildDeployChecklist(state, uiLang).forEach((step) => {
      const li = document.createElement("li");
      li.textContent = step;
      ol.appendChild(li);
    });
  }

  function renderAll() {
    applyCopy();
    populateSelects();
    renderPresets();
    renderFeedGroups();
    renderThemes();
    renderOutputsAndPreview();
  }

  function copyText(text, toastId) {
    const toast = el(toastId);
    const done = () => {
      if (!toast) return;
      toast.textContent = UI_COPY[uiLang].copied;
      setTimeout(() => { toast.textContent = ""; }, 1800);
    };
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(done);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (_) {}
      ta.remove();
      done();
    }
  }

  function wireEvents() {
    document.querySelectorAll(".wiz-lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        uiLang = btn.dataset.uiLang === "en" ? "en" : "zh";
        document.querySelectorAll(".wiz-lang-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderAll();
      });
    });

    document.querySelectorAll(".wiz-out-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.outTab;
        document.querySelectorAll(".wiz-out-tab").forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".wiz-out-pane").forEach((p) => {
          p.hidden = p.dataset.outPane !== key;
        });
      });
    });

    const onChange = (id, handler) => {
      const node = el(id);
      if (node) node.addEventListener("change", () => { handler(node); state.presetId = ""; renderPresets(); syncInputsFromState(); renderOutputsAndPreview(); });
    };
    onChange("opt-english", (n) => { state.enableEnglish = n.checked; });
    onChange("opt-japanese", (n) => { state.enableJapanese = n.checked; });
    onChange("opt-review", (n) => { state.enableReview = n.checked; });
    onChange("opt-daily-min", (n) => { state.dailyMinutes = Number(n.value) || 25; });
    onChange("opt-jp-level", (n) => { state.japaneseLevel = n.value; });
    onChange("opt-jp-week", (n) => { state.japaneseWeek = Number(n.value) || 1; });
    onChange("opt-per-cat", (n) => { state.maxItemsPerCategory = Number(n.value) || 5; });
    onChange("opt-ai-provider", (n) => { state.aiProvider = n.value; });
    onChange("opt-timezone", (n) => { state.timezone = n.value; });
    onChange("opt-hour", (n) => { state.refreshHour = Number(n.value) || 0; });
    onChange("opt-d1-sync", (n) => { state.enableD1Sync = n.checked; });

    el("opt-en-goal").addEventListener("input", (e) => {
      state.englishGoal = e.target.value;
      renderOutputsAndPreview();
    });
    el("opt-proj-name").addEventListener("input", (e) => {
      state.projectName = e.target.value;
      renderOutputsAndPreview();
    });
    el("opt-custom-accent").addEventListener("input", (e) => {
      state.customAccent = e.target.value;
      renderOutputsAndPreview();
    });
    el("reset-accent-btn").addEventListener("click", () => {
      state.customAccent = "";
      el("opt-custom-accent").value = (core.THEMES[state.themeId] || core.THEMES.notion_cobalt).accent;
      renderOutputsAndPreview();
    });

    el("feeds-select-all").addEventListener("click", () => {
      state.enabledFeedIds = core.BUILTIN_FEEDS.map((f) => f.id);
      renderFeedGroups();
      renderOutputsAndPreview();
    });
    el("feeds-clear-all").addEventListener("click", () => {
      state.enabledFeedIds = [];
      renderFeedGroups();
      renderOutputsAndPreview();
    });

    el("cf-add-btn").addEventListener("click", () => {
      const errEl = el("cf-error");
      const res = core.validateCustomFeed({
        name: el("cf-name").value,
        category: el("cf-cat").value,
        url: el("cf-url").value,
      });
      if (!res.ok) {
        errEl.textContent = res.error;
        errEl.hidden = false;
        return;
      }
      errEl.hidden = true;
      state.customFeeds.push(res.feed);
      el("cf-name").value = "";
      el("cf-url").value = "";
      renderFeedGroups();
      renderOutputsAndPreview();
    });

    el("copy-prompt-btn").addEventListener("click", () => copyText(el("out-prompt").textContent, "copy-prompt-toast"));
    el("copy-config-btn").addEventListener("click", () => copyText(el("out-config").textContent, "copy-config-toast"));
    el("copy-css-btn").addEventListener("click", () => copyText(el("out-css").textContent, "copy-css-toast"));
    el("download-config-btn").addEventListener("click", () => {
      const blob = new Blob([el("out-config").textContent + "\n"], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "config.json";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  populateSelects();
  syncInputsFromState();
  wireEvents();
  renderAll();
})();
