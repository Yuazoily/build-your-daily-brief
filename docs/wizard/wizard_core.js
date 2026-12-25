/* Pure zero-build logic core for the Daily Brief Visual Configurator.
 * Works both in browsers (window.DailyBriefWizardCore) and Node tests (module.exports).
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.DailyBriefWizardCore = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const CATEGORIES = [
    { key: "AI与工程", en: "AI & Engineering", zh: "AI与工程" },
    { key: "全球与经济", en: "World & Economy", zh: "全球与经济" },
    { key: "科学前沿", en: "Science Frontier", zh: "科学前沿" },
    { key: "日本动态", en: "Japan Watch", zh: "日本动态" },
  ];

  const BUILTIN_FEEDS = [
    { id: "hn", name: "Hacker News Frontpage", url: "https://hnrss.org/frontpage?points=100", category: "AI与工程", limit: 20, lang: "EN" },
    { id: "ieee", name: "IEEE Spectrum", url: "https://spectrum.ieee.org/feeds/feed.rss", category: "AI与工程", limit: 20, lang: "EN" },
    { id: "mittr", name: "MIT Technology Review", url: "https://www.technologyreview.com/feed/", category: "AI与工程", limit: 15, lang: "EN" },
    {
      id: "verge",
      name: "The Verge",
      url: "https://www.theverge.com/rss/index.xml",
      category: "AI与工程",
      limit: 15,
      lang: "EN",
      exclude_keywords: ["deal", "deals", "off", "discount", "sale", "save $", "promo", "prime day", "black friday", "cyber monday", "coupon", "gift guide", "best buy", "amazon"],
    },
    {
      id: "bbc_world",
      name: "BBC World",
      url: "https://feeds.bbci.co.uk/news/world/rss.xml",
      category: "全球与经济",
      limit: 20,
      lang: "EN",
      exclude_keywords: ["divorce", "landslide", "earthquake", "flood", "wildfire", "celebrity", "murder", "shooting", "actor", "actress", "football", "soccer", "cricket", "tennis", "royal family"],
    },
    {
      id: "cnbc",
      name: "CNBC Economy",
      url: "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
      category: "全球与经济",
      limit: 20,
      lang: "EN",
      exclude_keywords: ["wine", "winemaker", "weather"],
    },
    { id: "conv_global", name: "The Conversation Global", url: "https://theconversation.com/global/articles.atom", category: "全球与经济", limit: 20, lang: "EN" },
    { id: "mw", name: "MarketWatch Top Stories", url: "https://feeds.content.dowjones.io/public/rss/mw_topstories", category: "全球与经济", limit: 15, lang: "EN" },
    { id: "sd_sci", name: "ScienceDaily Top Science", url: "https://www.sciencedaily.com/rss/top/science.xml", category: "科学前沿", limit: 20, lang: "EN" },
    { id: "quanta", name: "Quanta Magazine", url: "https://www.quantamagazine.org/feed/", category: "科学前沿", limit: 15, lang: "EN" },
    { id: "nature", name: "Nature News", url: "https://www.nature.com/nature.rss", category: "科学前沿", limit: 20, lang: "EN" },
    { id: "bbc_sci", name: "BBC Science & Environment", url: "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", category: "科学前沿", limit: 20, lang: "EN" },
    { id: "itmedia", name: "ITmedia AI+", url: "https://rss.itmedia.co.jp/rss/2.0/aiplus.xml", category: "日本动态", limit: 20, lang: "JP" },
    { id: "cnet_jp", name: "CNET Japan", url: "https://feeds.japan.cnet.com/rss/cnet/all.rdf", category: "日本动态", limit: 20, lang: "JP" },
    { id: "nippon", name: "Nippon.com", url: "https://www.nippon.com/en/feed/", category: "日本动态", limit: 15, lang: "EN" },
    {
      id: "bbc_asia",
      name: "BBC Asia",
      url: "https://feeds.bbci.co.uk/news/world/asia/rss.xml",
      category: "日本动态",
      limit: 20,
      lang: "EN",
      include_keywords: ["japan", "japanese", "tokyo", "osaka", "kyoto", "korea", "taiwan", "asia", "china", "yen", "university", "tech", "chip", "semiconductor", "policy"],
      exclude_keywords: ["divorce", "landslide", "earthquake", "flood", "celebrity", "murder", "actor", "actress", "cricket"],
    },
    {
      id: "tia",
      name: "Tech in Asia",
      url: "https://www.techinasia.com/feed",
      category: "日本动态",
      limit: 20,
      lang: "EN",
      include_keywords: ["japan", "japanese", "tokyo", "softbank", "rakuten", "sony", "ai", "chip", "semiconductor", "startup", "university", "korea", "taiwan", "tsmc", "singapore"],
    },
  ];

  const DEFAULT_LISTENING_SOURCES = [
    { name: "TED-Ed (YouTube)", url: "https://www.youtube.com/feeds/videos.xml?channel_id=UCsooa4yRKGN_zEE8iknghZA", level: "B2", minutes: 5, require_playable_audio: false, primary_eligible: false, media_type: "video", captions: true, proxy_required: true, skip_shorts: true },
    { name: "Kurzgesagt – In a Nutshell (YouTube)", url: "https://www.youtube.com/feeds/videos.xml?channel_id=UCsXVk37bltHxD1rDPwtNM8Q", level: "B2-C1", minutes: 8, require_playable_audio: false, primary_eligible: false, media_type: "video", captions: true, proxy_required: true, skip_shorts: true },
    { name: "The Economist (YouTube)", url: "https://www.youtube.com/feeds/videos.xml?channel_id=UC0p5jTq6Xx_DosDFxVXnWaQ", level: "B2-C1", minutes: 6, require_playable_audio: false, primary_eligible: false, media_type: "video", captions: true, proxy_required: true, skip_shorts: true },
    { name: "Vox (YouTube)", url: "https://www.youtube.com/feeds/videos.xml?channel_id=UCLXo7UDZvByw2ixzpQCufnA", level: "B2", minutes: 7, require_playable_audio: false, primary_eligible: false, media_type: "video", captions: true, proxy_required: true, skip_shorts: true },
    { name: "SciShow (YouTube)", url: "https://www.youtube.com/feeds/videos.xml?channel_id=UCZYTClx2T1of7BRZ86-8fow", level: "B2", minutes: 6, require_playable_audio: false, primary_eligible: false, media_type: "video", captions: true, proxy_required: true, skip_shorts: true },
    { name: "Breaking News English", url: "https://breakingnewsenglish.com/rss.xml", level: "B1", minutes: 2, toefl_part: "短新闻精听", primary_eligible: false, primary_fallback: true, require_playable_audio: true, has_transcript: true },
  ];

  const DEFAULT_READING_SOURCES = [
    { name: "The Conversation", url: "https://theconversation.com/global/articles.atom", level: "B2-C1" },
    { name: "ScienceDaily", url: "https://www.sciencedaily.com/rss/top.xml", level: "B2-C1" },
    { name: "Smithsonian Magazine", url: "https://www.smithsonianmag.com/rss/latest_articles/", level: "B2" },
    { name: "CGTN Business", url: "https://www.cgtn.com/subscribe/rss/section/business.xml", level: "B2" },
    { name: "CGTN Culture", url: "https://www.cgtn.com/subscribe/rss/section/culture.xml", level: "B2" },
    { name: "TechCrunch", url: "https://techcrunch.com/feed/", level: "B2" },
  ];

  const THEMES = {
    notion_cobalt: {
      id: "notion_cobalt",
      nameZh: "极简浅灰 · 钴蓝",
      nameEn: "Minimal Cobalt",
      bg: "#f8f9fb",
      surface: "#ffffff",
      surface2: "#f1f3f5",
      ink: "#111827",
      muted: "#525866",
      line: "#e5e7eb",
      accent: "#1d4ed8",
      accentHover: "#1e40af",
      accentSoft: "#eff6ff",
      accentBorder: "#bfdbfe",
    },
    warm_forest: {
      id: "warm_forest",
      nameZh: "暖纸护眼 · 墨绿",
      nameEn: "Warm Paper Forest",
      bg: "#f7f5f0",
      surface: "#fffdf9",
      surface2: "#efeae0",
      ink: "#1f2421",
      muted: "#5b6159",
      line: "#e2dccf",
      accent: "#166534",
      accentHover: "#14532d",
      accentSoft: "#ecfdf5",
      accentBorder: "#bbf7d0",
    },
    slate_indigo: {
      id: "slate_indigo",
      nameZh: "清冷石板 · 靛青",
      nameEn: "Slate Indigo",
      bg: "#f4f6fa",
      surface: "#ffffff",
      surface2: "#e8edf5",
      ink: "#0f172a",
      muted: "#475569",
      line: "#dbe3ee",
      accent: "#4338ca",
      accentHover: "#3730a3",
      accentSoft: "#eef2ff",
      accentBorder: "#c7d2fe",
    },
    kyoto_matcha: {
      id: "kyoto_matcha",
      nameZh: "和纸抹茶 · 青苔",
      nameEn: "Kyoto Matcha",
      bg: "#f6f7f3",
      surface: "#fcfcf9",
      surface2: "#eaece4",
      ink: "#222922",
      muted: "#586258",
      line: "#dce0d5",
      accent: "#3f6212",
      accentHover: "#365314",
      accentSoft: "#f7fee7",
      accentBorder: "#d9f99d",
    },
    espresso_terracotta: {
      id: "espresso_terracotta",
      nameZh: "晨读赤陶 · 暖棕",
      nameEn: "Espresso Terracotta",
      bg: "#faf6f3",
      surface: "#fffdfb",
      surface2: "#f1e8e2",
      ink: "#291e1a",
      muted: "#69564e",
      line: "#e6d8cf",
      accent: "#b45309",
      accentHover: "#92400e",
      accentSoft: "#fffbeb",
      accentBorder: "#fde68a",
    },
  };

  const TIMEZONE_OPTIONS = [
    { id: "Asia/Shanghai", labelZh: "北京时间 (UTC+8)", labelEn: "Beijing / Shanghai (UTC+8)", offsetHours: 8 },
    { id: "Asia/Tokyo", labelZh: "东京时间 (UTC+9)", labelEn: "Tokyo (UTC+9)", offsetHours: 9 },
    { id: "America/New_York", labelZh: "美东时间 (EST, UTC-5)", labelEn: "New York (EST, UTC-5)", offsetHours: -5 },
    { id: "America/Los_Angeles", labelZh: "美西时间 (PST, UTC-8)", labelEn: "Los Angeles (PST, UTC-8)", offsetHours: -8 },
    { id: "Europe/London", labelZh: "伦敦时间 (GMT, UTC+0)", labelEn: "London (GMT, UTC+0)", offsetHours: 0 },
    { id: "UTC", labelZh: "UTC 标准时间", labelEn: "UTC", offsetHours: 0 },
  ];

  const PRESETS = {
    dual_exam: {
      id: "dual_exam",
      titleZh: "英日双语备考（默认）",
      titleEn: "EN + JP Dual Exam Prep",
      descZh: "托福/雅思 + JLPT N5–N4 + 4 类双语资讯",
      descEn: "TOEFL/IELTS + JLPT N5–N4 + 4 bilingual categories",
      time: "25–40 min",
      patch: {
        enableEnglish: true,
        enableJapanese: true,
        enableReview: true,
        englishGoal: "TOEFL iBT 100+ / IELTS 7.0",
        japaneseLevel: "N5-starter",
        japaneseWeek: 1,
        dailyMinutes: 25,
        themeId: "notion_cobalt",
        customAccent: "",
        aiProvider: "deepseek",
        enableD1Sync: true,
        enabledFeedIds: BUILTIN_FEEDS.map((f) => f.id),
      },
    },
    en_exam: {
      id: "en_exam",
      titleZh: "英语单语冲刺（考研/雅思）",
      titleEn: "English-Only Exam Prep",
      descZh: "关掉日语模块，专注听读同义替换与写作精批",
      descEn: "English listening, reading paraphrases & strict essay grading",
      time: "30 min",
      patch: {
        enableEnglish: true,
        enableJapanese: false,
        enableReview: true,
        englishGoal: "IELTS 7.0 / Kaoyan English I 75+",
        dailyMinutes: 30,
        themeId: "warm_forest",
        customAccent: "",
        aiProvider: "deepseek",
        enableD1Sync: true,
        enabledFeedIds: ["hn", "ieee", "mittr", "bbc_world", "cnbc", "conv_global", "sd_sci", "quanta", "nature"],
      },
    },
    commuter: {
      id: "commuter",
      titleZh: "通勤双语简报 + 轻量英语",
      titleEn: "Commuter Tech Briefing",
      descZh: "15 分钟短听读 + 高信噪比科技商业早报",
      descEn: "15 min light EN practice + curated tech & macro brief",
      time: "15 min",
      patch: {
        enableEnglish: true,
        enableJapanese: false,
        enableReview: false,
        englishGoal: "B1–B2 Workplace & Technical Reading Fluency",
        dailyMinutes: 15,
        themeId: "slate_indigo",
        customAccent: "",
        aiProvider: "deepseek",
        enableD1Sync: true,
        enabledFeedIds: ["hn", "ieee", "mittr", "verge", "cnbc", "mw", "bbc_world", "tia"],
      },
    },
    jp_learner: {
      id: "jp_learner",
      titleZh: "日语专项自学者",
      titleEn: "Japanese Self-Learner",
      descZh: "拼句/助词/变形反射/盲听 + 日本科技动态",
      descEn: "JLPT ordering, particles, conjugation drills & Japan news",
      time: "20 min",
      patch: {
        enableEnglish: false,
        enableJapanese: true,
        enableReview: true,
        japaneseLevel: "N5-starter",
        japaneseWeek: 2,
        dailyMinutes: 20,
        themeId: "kyoto_matcha",
        customAccent: "",
        aiProvider: "deepseek",
        enableD1Sync: true,
        enabledFeedIds: ["itmedia", "cnet_jp", "nippon", "bbc_asia", "tia", "hn", "mittr"],
      },
    },
    news_only: {
      id: "news_only",
      titleZh: "纯净双语早报（零刷题）",
      titleEn: "News-Only Digest",
      descZh: "只留今日要点 + 跨天去重双语新闻 + 收藏",
      descEn: "Zero quizzes — 3 takeaways, deduped news & bookmarks",
      time: "5 min",
      patch: {
        enableEnglish: false,
        enableJapanese: false,
        enableReview: false,
        dailyMinutes: 5,
        themeId: "espresso_terracotta",
        customAccent: "",
        aiProvider: "gemini",
        enableD1Sync: false,
        enabledFeedIds: BUILTIN_FEEDS.map((f) => f.id),
      },
    },
  };

  function createDefaultState() {
    return {
      presetId: "dual_exam",
      enableEnglish: true,
      enableJapanese: true,
      enableReview: true,
      englishGoal: "TOEFL iBT 100+ / IELTS 7.0",
      japaneseLevel: "N5-starter",
      japaneseWeek: 1,
      dailyMinutes: 25,
      maxItemsPerCategory: 5,
      enabledFeedIds: BUILTIN_FEEDS.map((f) => f.id),
      customFeeds: [],
      themeId: "notion_cobalt",
      customAccent: "",
      aiProvider: "deepseek",
      deepseekModel: "deepseek-flash",
      geminiModel: "gemini-4-hydrogen",
      enableD1Sync: true,
      projectName: "my-daily-brief",
      timezone: "Asia/Shanghai",
      refreshHour: 7,
    };
  }

  function hexToRgb(hex) {
    const clean = String(hex || "").trim().replace(/^#/, "");
    if (!/^[0-9a-fA-F]{6}$/.test(clean)) return null;
    return {
      r: parseInt(clean.slice(0, 2), 16),
      g: parseInt(clean.slice(2, 4), 16),
      b: parseInt(clean.slice(4, 6), 16),
    };
  }

  function mixHex(hex, targetHex, ratio) {
    const a = hexToRgb(hex);
    const b = hexToRgb(targetHex);
    if (!a || !b) return hex;
    const t = Math.max(0, Math.min(1, ratio));
    const chan = (x, y) => Math.round(x + (y - x) * t).toString(16).padStart(2, "0");
    return `#${chan(a.r, b.r)}${chan(a.g, b.g)}${chan(a.b, b.b)}`;
  }

  function resolveThemeTokens(state) {
    const base = THEMES[state.themeId] || THEMES.notion_cobalt;
    const custom = String(state.customAccent || "").trim();
    if (!hexToRgb(custom)) {
      return { ...base };
    }
    return {
      ...base,
      accent: custom.toLowerCase(),
      accentHover: mixHex(custom, "#000000", 0.16),
      accentSoft: mixHex(custom, "#ffffff", 0.9),
      accentBorder: mixHex(custom, "#ffffff", 0.65),
    };
  }

  function validateCustomFeed(feed) {
    const name = String(feed?.name || "").trim();
    const url = String(feed?.url || "").trim();
    const category = String(feed?.category || "").trim();
    if (!name) return { ok: false, error: "Name is required." };
    if (!category || !CATEGORIES.some((c) => c.key === category)) {
      return { ok: false, error: "Choose one of the 4 supported categories." };
    }
    let parsed;
    try {
      parsed = new URL(url);
    } catch (_) {
      return { ok: false, error: "Enter a valid https:// RSS or Atom URL." };
    }
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      return { ok: false, error: "Feed URL must use https:// or http://." };
    }
    return {
      ok: true,
      feed: {
        name,
        url: parsed.toString(),
        category,
        limit: 15,
      },
    };
  }

  function computeCronForTimezone(timezoneId, localHour) {
    const tz = TIMEZONE_OPTIONS.find((item) => item.id === timezoneId) || TIMEZONE_OPTIONS[0];
    const hourNum = Math.max(0, Math.min(23, Math.floor(Number(localHour) || 0)));
    const utcHour = (((hourNum - tz.offsetHours) % 24) + 24) % 24;
    return {
      tz: tz.id,
      localHour: hourNum,
      utcHour,
      cron: `0 ${utcHour} * * *`,
    };
  }

  function getSelectedSources(state) {
    const enabledSet = new Set(Array.isArray(state.enabledFeedIds) ? state.enabledFeedIds : []);
    const builtIns = BUILTIN_FEEDS.filter((f) => enabledSet.has(f.id)).map((f) => {
      const entry = {
        name: f.name,
        url: f.url,
        category: f.category,
        limit: f.limit,
      };
      if (Array.isArray(f.include_keywords) && f.include_keywords.length) {
        entry.include_keywords = [...f.include_keywords];
      }
      if (Array.isArray(f.exclude_keywords) && f.exclude_keywords.length) {
        entry.exclude_keywords = [...f.exclude_keywords];
      }
      return entry;
    });
    const custom = (Array.isArray(state.customFeeds) ? state.customFeeds : []).map((f) => ({
      name: f.name,
      url: f.url,
      category: f.category,
      limit: Number(f.limit) || 15,
    }));
    return [...builtIns, ...custom];
  }

  function buildConfigJson(state) {
    const learningEnabled = Boolean(state.enableEnglish || state.enableJapanese);
    const provider = state.aiProvider === "gemini" ? "gemini" : "deepseek";
    const projectName = String(state.projectName || "my-daily-brief").trim() || "my-daily-brief";
    return {
      max_article_age_hours: 72,
      max_items_per_category: Math.max(2, Math.min(8, Number(state.maxItemsPerCategory) || 5)),
      request_timeout_seconds: 15,
      translation: {
        enabled: true,
        timeout_seconds: 8,
        max_summary_chars: 180,
        use_gemini_batch: true,
      },
      network: {
        wait_seconds: 180,
        probe_url: "https://www.baidu.com",
      },
      learning: {
        enabled: learningEnabled,
        toefl_listening_enabled: Boolean(state.enableEnglish),
        daily_minutes: Math.max(5, Math.min(90, Number(state.dailyMinutes) || 25)),
        japanese_level: String(state.japaneseLevel || "N5-starter"),
        japanese_week: Math.max(1, Math.min(4, Number(state.japaneseWeek) || 1)),
        ai_enabled: learningEnabled,
        ai_provider: provider,
        deepseek_model: String(state.deepseekModel || "deepseek-flash"),
        ai_model: String(state.geminiModel || "gemini-4-hydrogen"),
        ai_fallback_model: "gemini-3.8-flash",
        ai_timeout_seconds: 90,
        live_site_url: "",
        max_listening_options: 5,
        max_reading_options: 4,
        listening_sources: DEFAULT_LISTENING_SOURCES,
        reading_sources: DEFAULT_READING_SOURCES,
      },
      local_site: {
        enabled: true,
        directory: "site",
        port: 8090,
      },
      cloudflare_pages: {
        enabled: true,
        project_name: projectName,
        branch: "main",
        command: "auto",
      },
      user_agent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
      sources: getSelectedSources(state),
    };
  }

  function buildThemeCssSnippet(state) {
    const tokens = resolveThemeTokens(state);
    return [
      ":root {",
      `  --bg: ${tokens.bg};`,
      `  --surface: ${tokens.surface};`,
      `  --surface-2: ${tokens.surface2};`,
      `  --ink: ${tokens.ink};`,
      `  --muted: ${tokens.muted};`,
      `  --line: ${tokens.line};`,
      `  --accent: ${tokens.accent};`,
      `  --accent-hover: ${tokens.accentHover};`,
      `  --accent-soft: ${tokens.accentSoft};`,
      `  --accent-border: ${tokens.accentBorder};`,
      "}",
    ].join("\n");
  }

  function buildActiveTabs(state) {
    const tabs = ["Today"];
    if (state.enableReview && (state.enableEnglish || state.enableJapanese)) {
      tabs.push("Review");
    }
    if (state.enableEnglish) tabs.push("English");
    if (state.enableJapanese) tabs.push("Japanese");
    tabs.push("News");
    return tabs;
  }

  function buildChecklistPreview(state) {
    const items = [];
    if (state.enableEnglish) {
      items.push("英语核心词汇 15 新词");
      items.push("英语听读 + 即点做题");
      if (state.dailyMinutes >= 20) {
        items.push("英语连词成句热身");
        items.push("中译英积木实战");
      }
    }
    if (state.enableJapanese) {
      items.push(`日语核心词汇（${state.japaneseLevel} · W${state.japaneseWeek}）`);
      items.push("日语拼句助词 + 变形反射");
      items.push("日语听解 + 造句");
    }
    if (!items.length) {
      items.push("浏览今日 3 分钟脉络");
      items.push("阅读并收藏双语资讯");
    }
    return items;
  }

  function buildAiPrompt(state, uiLang) {
    const isEn = uiLang === "en";
    const tokens = resolveThemeTokens(state);
    const themeObj = THEMES[state.themeId] || THEMES.notion_cobalt;
    const sources = getSelectedSources(state);
    const catCounts = {};
    sources.forEach((s) => {
      catCounts[s.category] = (catCounts[s.category] || 0) + 1;
    });
    const catSummary = CATEGORIES
      .filter((c) => catCounts[c.key])
      .map((c) => `${isEn ? c.en : c.zh} (${catCounts[c.key]})`)
      .join(" / ");
    const schedule = computeCronForTimezone(state.timezone, state.refreshHour);

    const tracks = [];
    if (state.enableEnglish) tracks.push(isEn ? "English" : "英语");
    if (state.enableJapanese) tracks.push(isEn ? `Japanese (${state.japaneseLevel}, Week ${state.japaneseWeek})` : `日语 (${state.japaneseLevel} · Week ${state.japaneseWeek})`);
    const trackText = tracks.length
      ? `${tracks.join(" + ")} (${state.dailyMinutes} min/day${state.enableReview ? "" : isEn ? ", review tab off" : "，关闭复习页签"})`
      : (isEn ? "News only (disable English, Japanese, and Review tabs)" : "仅保留纯净新闻早报（关掉英语、日语与复习页签）");

    const providerText = state.aiProvider === "gemini"
      ? `Gemini (${state.geminiModel})`
      : state.aiProvider === "both"
        ? `DeepSeek (${state.deepseekModel}) + Gemini (${state.geminiModel}) fallback`
        : `DeepSeek (${state.deepseekModel})`;

    if (isEn) {
      return [
        "Read CUSTOMIZE_WITH_AI.md first, then customize this real Daily Brief template in place without removing existing guardrails or adding heavy frameworks:",
        "",
        `1. Study track(s) & daily time: ${trackText}`,
        `2. Target goal: ${state.enableEnglish ? state.englishGoal : (state.enableJapanese ? `${state.japaneseLevel} Week ${state.japaneseWeek}` : "No exam target; concise bilingual news scanning")}`,
        `3. News categories & feeds (${sources.length} feeds total): ${catSummary || "Use default 4 categories"}`,
        `4. Visual theme & accent: ${themeObj.nameEn} (bg ${tokens.bg}, surface ${tokens.surface}, accent ${tokens.accent})`,
        `5. Preferred AI provider: ${providerText}`,
        `6. Optional cloud sync: ${state.enableD1Sync ? "Yes (Cloudflare D1 free tier)" : "No (local static browser storage only)"}`,
        `7. Daily refresh schedule: ${String(schedule.localHour).padStart(2, "0")}:00 ${schedule.tz} (cron: "${schedule.cron}")`,
        "",
        "Also keep config.json synced with the selected feeds (you can import my downloaded config.json directly) and apply the :root theme tokens in digest_app/web_assets/style.css while preserving overflow-x: clip and strict CSP.",
        "Run all verification checks listed in CUSTOMIZE_WITH_AI.md and reply in plain language with what changed and my exact next deployment steps from DEPLOY_GUIDE.md.",
      ].join("\n");
    }

    return [
      "请先完整阅读仓库里的 CUSTOMIZE_WITH_AI.md，再按我的个人需求直接在这个真实项目里做原地定制（不要删掉现有防翻车校验，也不要新增多余框架）：",
      "",
      `1. 我想学什么：${trackText}`,
      `2. 当前水平与目标：${state.enableEnglish ? state.englishGoal : (state.enableJapanese ? `${state.japaneseLevel} Week ${state.japaneseWeek}` : "无考试目标，聚焦高质量双语资讯阅读与术语积累")}`,
      `3. 每天想看的新闻方向（共 ${sources.length} 个订阅源）：${catSummary || "保留默认 4 类"}`,
      `4. 喜欢的界面风格与主色调：${themeObj.nameZh}（背景 ${tokens.bg} / 卡片 ${tokens.surface} / 主色 ${tokens.accent}）`,
      `5. 常用 AI 服务：${providerText}`,
      `6. 是否需要多端云同步：${state.enableD1Sync ? "需要（Cloudflare D1 免费版）" : "先只要纯静态本地版（收藏存浏览器即可）"}`,
      `7. 每日自动刷新时间：${schedule.tz} 每天 ${String(schedule.localHour).padStart(2, "0")}:00（GitHub Actions cron: "${schedule.cron}"）`,
      "",
      "请同步更新 config.json（如我附带下载的 config.json，请直接合并使用）以及 digest_app/web_assets/style.css 中的 :root 配色变量（保留 overflow-x: clip 与严格 CSP）。",
      "改完后帮我跑通全部自检，并用大白话告诉我改了什么、下一步照 DEPLOY_GUIDE.md 怎么点几下上线。",
    ].join("\n");
  }

  function buildDeployChecklist(state, uiLang) {
    const isEn = uiLang === "en";
    const schedule = computeCronForTimezone(state.timezone, state.refreshHour);
    const keyName = state.aiProvider === "gemini" ? "GEMINI_API_KEY" : "DEEPSEEK_API_KEY";
    const proj = String(state.projectName || "my-daily-brief").trim() || "my-daily-brief";

    if (isEn) {
      const steps = [
        "Click 'Use this template' on GitHub and create a new Private repository.",
        "Replace config.json with the downloaded file (or paste the AI prompt into your coding assistant).",
        `Update .github/workflows/daily-refresh.yml: set TZ to "${schedule.tz}" and cron to "${schedule.cron}".`,
        `Add repository secret ${keyName}${state.aiProvider === "both" ? " (and GEMINI_API_KEY)" : ""} under Settings → Secrets → Actions.`,
        `Create a Cloudflare Pages project named "${proj}" and add CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID secrets.`,
      ];
      if (state.enableD1Sync) {
        steps.push("Create a free Cloudflare D1 database, run schema.sql, and bind it in Pages Settings → Functions as variable name DB.");
      }
      steps.push("Run Actions → Daily Brief Refresh manually once to verify your live site URL.");
      return steps;
    }

    const steps = [
      "在 GitHub 点击 Use this template，创建一个属于你自己的 Private（私有）仓库。",
      "用右上角下载的 config.json 覆盖仓库根目录文件（或把「AI 定制指令」发给任意 AI 原地改好）。",
      `打开 .github/workflows/daily-refresh.yml，把 TZ 改成 "${schedule.tz}"，cron 改成 "${schedule.cron}"。`,
      `在仓库 Settings → Secrets → Actions 中填入 ${keyName}${state.aiProvider === "both" ? "（及备用的 GEMINI_API_KEY）" : ""}。`,
      `在 Cloudflare Pages 新建项目 "${proj}"，并将 CLOUDFLARE_API_TOKEN 与 CLOUDFLARE_ACCOUNT_ID 配进 GitHub Secrets。`,
    ];
    if (state.enableD1Sync) {
      steps.push("在 Cloudflare 免费创建 D1 数据库，导入 schema.sql，并在 Pages 设置 → Functions 中绑定变量名 DB。");
    }
    steps.push("去 GitHub Actions 手动点一次 Run workflow，几分钟后即可在手机上打开并添加到主屏幕。");
    return steps;
  }

  return {
    CATEGORIES,
    BUILTIN_FEEDS,
    THEMES,
    TIMEZONE_OPTIONS,
    PRESETS,
    createDefaultState,
    resolveThemeTokens,
    validateCustomFeed,
    computeCronForTimezone,
    buildConfigJson,
    buildThemeCssSnippet,
    buildActiveTabs,
    buildChecklistPreview,
    buildAiPrompt,
    buildDeployChecklist,
  };
});
