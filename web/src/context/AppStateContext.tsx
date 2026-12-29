import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { audioHub } from "../lib/audio";
import { createReviewCard, scheduleFsrsCard, type FsrsRating } from "../lib/fsrs";
import {
  loadLocalStore,
  saveLocalStore,
  type LocalStoreData,
} from "../lib/storage";
import { probeCloudSync, pushCloudSync } from "../lib/sync";
import type {
  AppTab,
  BriefPayload,
  DailyTaskDef,
  JpBanksData,
  PresetsManifest,
  PublicConfig,
  ReviewCard,
  StarterPresetMeta,
  SyncState,
  ThemeId,
} from "../types/brief";

export interface AppContextValue {
  brief: BriefPayload | null;
  jpBanks: JpBanksData | null;
  presets: PresetsManifest | null;
  loading: boolean;
  error: string | null;
  effectiveConfig: PublicConfig | null;
  effectiveTasks: DailyTaskDef[];
  activeTab: AppTab;
  setActiveTab: (tab: AppTab) => void;
  enSubtab: string;
  setEnSubtab: (sub: string) => void;
  jpSubtab: string;
  setJpSubtab: (sub: string) => void;
  jumpTo: (tab: AppTab, subtab?: string) => void;
  theme: ThemeId;
  setTheme: (theme: ThemeId) => void;
  syncState: SyncState;
  store: LocalStoreData;
  todayTasks: Record<string, boolean>;
  streakDays: number;
  dueReviewCount: number;
  unreadNewsCount: number;
  activeScenarioId: string | null;
  applyStarterScenario: (starter: StarterPresetMeta) => void;
  applyConfigOverride: (next: PublicConfig) => void;
  clearConfigOverride: () => void;
  toggleTask: (taskKey: string, value?: boolean) => void;
  recordQuizAnswer: (scopeKey: string, qIdx: number, optIdx: number, isCorrect: boolean, mistakeCard?: Parameters<typeof createReviewCard>[0]) => void;
  setCwAnswer: (drillId: string, blankId: string, value: string) => void;
  markCwChecked: (drillId: string, allCorrect: boolean, mistakes?: Array<Parameters<typeof createReviewCard>[0]>) => void;
  markBuilderDone: (track: "en" | "jp", itemKey: string, done: boolean, mistakeCard?: Parameters<typeof createReviewCard>[0]) => void;
  markClozeDone: (itemKey: string, done: boolean, mistakeCard?: Parameters<typeof createReviewCard>[0]) => void;
  recordPhonAnswer: (itemKey: string, choiceIdx: number) => void;
  setDraft: (draftKey: string, text: string) => void;
  markTransDone: (itemKey: string, done: boolean) => void;
  addReviewCard: (card: Parameters<typeof createReviewCard>[0]) => boolean;
  rateReviewCard: (cardId: string, rating: FsrsRating) => void;
  toggleArchiveCard: (cardId: string, archived: boolean) => void;
  toggleBookmark: (urlKey: string) => void;
  toggleReadArticle: (urlKey: string, forceValue?: boolean) => void;
  replaceLocalStore: (next: LocalStoreData) => void;
}

const AppStateContext = createContext<AppContextValue | null>(null);

function computeStreak(streakDates: string[], todayIso: string): number {
  const set = new Set(streakDates);
  if (!set.size) return 0;
  let count = 0;
  let cursor = new Date(`${todayIso}T00:00:00Z`);
  if (!set.has(todayIso)) {
    cursor = new Date(cursor.getTime() - 86_400_000);
  }
  while (set.has(cursor.toISOString().slice(0, 10))) {
    count += 1;
    cursor = new Date(cursor.getTime() - 86_400_000);
  }
  return count;
}

function buildDynamicTasks(
  cfg: PublicConfig,
  baseTasks: DailyTaskDef[],
): DailyTaskDef[] {
  const out: DailyTaskDef[] = [];
  const labelMap = new Map(baseTasks.map((t) => [t.key, t]));

  if (cfg.tracks.english.enabled) {
    const m = cfg.tracks.english.modules;
    const labels = cfg.tracks.english.preset_meta?.task_labels ?? {};
    if (m.reading || m.word_completion) {
      out.push(labelMap.get("en_reading") ?? { key: "en_reading", track: "english", label: labels.en_reading || "英语阅读 + 补全单词", tab: "english", subtab: "reading", external: false });
    }
    if (m.listening) {
      out.push(labelMap.get("en_listen") ?? { key: "en_listen", track: "english", label: labels.en_listen || "英语听力精练", tab: "english", subtab: "listening", external: false });
    }
    if (m.sentence_builder || m.writing) {
      out.push(labelMap.get("en_output") ?? { key: "en_output", track: "english", label: labels.en_output || "英语连词成句 + 写作输出", tab: "english", subtab: "writing", external: false });
    }
    if (m.speaking) {
      out.push(labelMap.get("en_speaking") ?? { key: "en_speaking", track: "english", label: labels.en_speaking || "英语口语跟读 / 面试", tab: "english", subtab: "speaking", external: false });
    }
    if (m.external_vocab) {
      out.push(labelMap.get("en_vocab") ?? { key: "en_vocab", track: "english", label: cfg.tracks.english.external_vocab.label, desc: cfg.tracks.english.external_vocab.desc, tab: "today", subtab: "", external: true });
    }
  }
  if (cfg.tracks.japanese.enabled) {
    const m = cfg.tracks.japanese.modules;
    const labels = cfg.tracks.japanese.preset_meta?.task_labels ?? {};
    if (m.vocab_reading) {
      out.push(labelMap.get("jp_read") ?? { key: "jp_read", track: "japanese", label: labels.jp_read || "日语词汇·读解", tab: "japanese", subtab: "vocab", external: false });
    }
    if (m.grammar_builder) {
      out.push(labelMap.get("jp_grammar") ?? { key: "jp_grammar", track: "japanese", label: labels.jp_grammar || "日语语法·拼句", tab: "japanese", subtab: "grammar", external: false });
    }
    if (m.drill_translation) {
      out.push(labelMap.get("jp_output") ?? { key: "jp_output", track: "japanese", label: labels.jp_output || "日语变形·造句", tab: "japanese", subtab: "output", external: false });
    }
    if (m.listening_phonetics) {
      out.push(labelMap.get("jp_listen") ?? { key: "jp_listen", track: "japanese", label: labels.jp_listen || "日语听解·辨音", tab: "japanese", subtab: "listening", external: false });
    }
    if (m.external_vocab) {
      out.push(labelMap.get("jp_vocab") ?? { key: "jp_vocab", track: "japanese", label: cfg.tracks.japanese.external_vocab.label, desc: cfg.tracks.japanese.external_vocab.desc, tab: "today", subtab: "", external: true });
    }
  }
  return out;
}

export function AppStateProvider({ children }: { children: ReactNode }) {
  const [brief, setBrief] = useState<BriefPayload | null>(null);
  const [jpBanks, setJpBanks] = useState<JpBanksData | null>(null);
  const [presets, setPresets] = useState<PresetsManifest | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [overrideConfig, setOverrideConfig] = useState<PublicConfig | null>(null);
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);

  const [store, setStore] = useState<LocalStoreData>(() => loadLocalStore());
  const [theme, setThemeState] = useState<ThemeId>(() => loadLocalStore().theme ?? "paper-ink");
  const [activeTab, setActiveTabRaw] = useState<AppTab>("today");
  const [enSubtab, setEnSubtab] = useState("reading");
  const [jpSubtab, setJpSubtab] = useState("vocab");
  const [syncState, setSyncState] = useState<SyncState>({ mode: "local", status: "idle" });

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const res = await fetch("./data/brief.json");
        if (!res.ok) throw new Error(`Failed to load brief.json (HTTP ${res.status})`);
        const payload = (await res.json()) as BriefPayload;
        if (cancelled) return;
        setBrief(payload);

        const savedTheme = loadLocalStore().theme;
        const initTheme = savedTheme ?? payload.config.site.theme ?? "paper-ink";
        setThemeState(initTheme);
        document.documentElement.setAttribute("data-theme", initTheme);

        // Load optional jp_banks.json and presets.json in parallel
        const [banksRes, presetsRes, syncRes] = await Promise.all([
          payload.config.tracks.japanese.enabled ? fetch("./data/jp_banks.json").catch(() => null) : Promise.resolve(null),
          fetch("./data/presets.json").catch(() => null),
          probeCloudSync(payload.mode === "demo"),
        ]);
        if (cancelled) return;
        if (banksRes?.ok) {
          setJpBanks((await banksRes.json()) as JpBanksData);
        }
        if (presetsRes?.ok) {
          setPresets((await presetsRes.json()) as PresetsManifest);
        }
        setSyncState(syncRes);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to initialize Daily Brief.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const effectiveConfig = overrideConfig ?? brief?.config ?? null;
  const effectiveTasks = useMemo(() => {
    if (!effectiveConfig || !brief) return [];
    return buildDynamicTasks(effectiveConfig, brief.today.tasks);
  }, [effectiveConfig, brief]);

  // Keep active tab valid when scenario switches disable a track
  useEffect(() => {
    if (!effectiveConfig) return;
    if (activeTab === "english" && !effectiveConfig.tracks.english.enabled) {
      setActiveTabRaw("today");
    } else if (activeTab === "japanese" && !effectiveConfig.tracks.japanese.enabled) {
      setActiveTabRaw("today");
    } else if (activeTab === "review" && !effectiveConfig.tracks.review.enabled) {
      setActiveTabRaw("today");
    } else if (activeTab === "news" && !effectiveConfig.tracks.news.enabled) {
      setActiveTabRaw("today");
    }
  }, [effectiveConfig, activeTab]);

  const setActiveTab = useCallback((tab: AppTab) => {
    audioHub.stopAll();
    setActiveTabRaw(tab);
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, []);

  const jumpTo = useCallback((tab: AppTab, subtab?: string) => {
    audioHub.stopAll();
    if (tab === "english" && subtab) setEnSubtab(subtab);
    if (tab === "japanese" && subtab) setJpSubtab(subtab);
    setActiveTabRaw(tab);
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, []);

  const persistStore = useCallback(
    (updater: (prev: LocalStoreData) => LocalStoreData) => {
      setStore((prev) => {
        const next = updater(prev);
        saveLocalStore(next);
        if (syncState.mode === "cloud" && brief) {
          void pushCloudSync(next, brief.date);
        }
        return next;
      });
    },
    [syncState.mode, brief],
  );

  const setTheme = useCallback(
    (nextTheme: ThemeId) => {
      setThemeState(nextTheme);
      persistStore((prev) => ({ ...prev, theme: nextTheme }));
    },
    [persistStore],
  );

  const applyStarterScenario = useCallback(
    (starter: StarterPresetMeta) => {
      if (!brief) return;
      const base = structuredClone(brief.config);
      const patch = starter.patch as {
        site?: { theme?: ThemeId };
        tracks?: {
          english?: { enabled?: boolean; preset?: string; daily_minutes?: number; modules?: Partial<PublicConfig["tracks"]["english"]["modules"]> };
          japanese?: { enabled?: boolean; preset?: string; week?: number; modules?: Partial<PublicConfig["tracks"]["japanese"]["modules"]> };
          review?: { enabled?: boolean };
          news?: { enabled?: boolean; max_items_per_category?: number };
        };
      };
      if (patch.site?.theme) {
        setThemeState(patch.site.theme);
        base.site.theme = patch.site.theme;
      }
      if (patch.tracks?.english) {
        const pe = patch.tracks.english;
        if (typeof pe.enabled === "boolean") base.tracks.english.enabled = pe.enabled;
        if (pe.preset) {
          base.tracks.english.preset = pe.preset;
          const found = presets?.english.find((p) => p.id === pe.preset);
          if (found) base.tracks.english.preset_meta = found;
        }
        if (typeof pe.daily_minutes === "number") base.tracks.english.daily_minutes = pe.daily_minutes;
        if (pe.modules) base.tracks.english.modules = { ...base.tracks.english.modules, ...pe.modules };
      }
      if (patch.tracks?.japanese) {
        const pj = patch.tracks.japanese;
        if (typeof pj.enabled === "boolean") base.tracks.japanese.enabled = pj.enabled;
        if (pj.preset) {
          base.tracks.japanese.preset = pj.preset;
          const found = presets?.japanese.find((p) => p.id === pj.preset);
          if (found) base.tracks.japanese.preset_meta = found;
        }
        if (typeof pj.week === "number") base.tracks.japanese.week = pj.week;
        if (pj.modules) base.tracks.japanese.modules = { ...base.tracks.japanese.modules, ...pj.modules };
      }
      if (typeof patch.tracks?.review?.enabled === "boolean") {
        base.tracks.review.enabled = patch.tracks.review.enabled;
      }
      if (typeof patch.tracks?.news?.enabled === "boolean") {
        base.tracks.news.enabled = patch.tracks.news.enabled;
      }
      setOverrideConfig(base);
      setActiveScenarioId(starter.id);
    },
    [brief, presets],
  );

  const todayIso = brief?.date ?? new Date().toISOString().slice(0, 10);
  const todayTasks = store.tasksByDate[todayIso] ?? {};

  const updateTaskAndStreak = useCallback(
    (prev: LocalStoreData, date: string, key: string, value: boolean): LocalStoreData => {
      const nextDay = { ...(prev.tasksByDate[date] ?? {}), [key]: value };
      const allDone =
        effectiveTasks.length > 0 && effectiveTasks.every((t) => Boolean(nextDay[t.key]));
      const streakSet = new Set(prev.streakDates);
      if (allDone) streakSet.add(date);
      else streakSet.delete(date);
      return {
        ...prev,
        tasksByDate: { ...prev.tasksByDate, [date]: nextDay },
        streakDates: Array.from(streakSet).sort(),
      };
    },
    [effectiveTasks],
  );

  const toggleTask = useCallback(
    (taskKey: string, value?: boolean) => {
      persistStore((prev) => {
        const cur = Boolean(prev.tasksByDate[todayIso]?.[taskKey]);
        return updateTaskAndStreak(prev, todayIso, taskKey, value ?? !cur);
      });
    },
    [persistStore, todayIso, updateTaskAndStreak],
  );

  const upsertCard = useCallback((cards: ReviewCard[], input: Parameters<typeof createReviewCard>[0]): ReviewCard[] => {
    if (cards.some((c) => c.id === input.id)) return cards;
    return [createReviewCard(input), ...cards];
  }, []);

  const addReviewCard = useCallback(
    (input: Parameters<typeof createReviewCard>[0]): boolean => {
      let added = false;
      persistStore((prev) => {
        if (prev.reviewCards.some((c) => c.id === input.id)) return prev;
        added = true;
        return { ...prev, reviewCards: upsertCard(prev.reviewCards, input) };
      });
      return added;
    },
    [persistStore, upsertCard],
  );

  const recordQuizAnswer = useCallback(
    (
      scopeKey: string,
      qIdx: number,
      optIdx: number,
      isCorrect: boolean,
      mistakeCard?: Parameters<typeof createReviewCard>[0],
    ) => {
      persistStore((prev) => {
        const scoped = { ...(prev.quizAnswers[scopeKey] ?? {}), [String(qIdx)]: optIdx };
        let cards = prev.reviewCards;
        if (!isCorrect && mistakeCard) {
          cards = upsertCard(cards, mistakeCard);
        }
        return {
          ...prev,
          quizAnswers: { ...prev.quizAnswers, [scopeKey]: scoped },
          reviewCards: cards,
        };
      });
    },
    [persistStore, upsertCard],
  );

  const setCwAnswer = useCallback(
    (drillId: string, blankId: string, value: string) => {
      persistStore((prev) => ({
        ...prev,
        cwAnswers: {
          ...prev.cwAnswers,
          [drillId]: { ...(prev.cwAnswers[drillId] ?? {}), [blankId]: value },
        },
      }));
    },
    [persistStore],
  );

  const markCwChecked = useCallback(
    (drillId: string, _allCorrect: boolean, mistakes?: Array<Parameters<typeof createReviewCard>[0]>) => {
      persistStore((prev) => {
        let cards = prev.reviewCards;
        if (mistakes?.length) {
          for (const m of mistakes) cards = upsertCard(cards, m);
        }
        return {
          ...prev,
          cwChecked: { ...prev.cwChecked, [drillId]: true },
          reviewCards: cards,
        };
      });
    },
    [persistStore, upsertCard],
  );

  const markBuilderDone = useCallback(
    (track: "en" | "jp", itemKey: string, done: boolean, mistakeCard?: Parameters<typeof createReviewCard>[0]) => {
      persistStore((prev) => {
        const field = track === "en" ? "enBuilderDone" : "jpBuilderDone";
        let cards = prev.reviewCards;
        if (!done && mistakeCard) cards = upsertCard(cards, mistakeCard);
        if (done && mistakeCard) cards = upsertCard(cards, mistakeCard);
        return {
          ...prev,
          [field]: {
            ...prev[field],
            [todayIso]: { ...(prev[field][todayIso] ?? {}), [itemKey]: done },
          },
          reviewCards: cards,
        };
      });
    },
    [persistStore, todayIso, upsertCard],
  );

  const markClozeDone = useCallback(
    (itemKey: string, done: boolean, mistakeCard?: Parameters<typeof createReviewCard>[0]) => {
      persistStore((prev) => {
        let cards = prev.reviewCards;
        if (mistakeCard) cards = upsertCard(cards, mistakeCard);
        return {
          ...prev,
          jpClozeDone: {
            ...prev.jpClozeDone,
            [todayIso]: { ...(prev.jpClozeDone[todayIso] ?? {}), [itemKey]: done },
          },
          reviewCards: cards,
        };
      });
    },
    [persistStore, todayIso, upsertCard],
  );

  const recordPhonAnswer = useCallback(
    (itemKey: string, choiceIdx: number) => {
      persistStore((prev) => ({
        ...prev,
        phonAnswers: {
          ...prev.phonAnswers,
          [todayIso]: { ...(prev.phonAnswers[todayIso] ?? {}), [itemKey]: choiceIdx },
        },
      }));
    },
    [persistStore, todayIso],
  );

  const setDraft = useCallback(
    (draftKey: string, text: string) => {
      persistStore((prev) => ({ ...prev, drafts: { ...prev.drafts, [draftKey]: text } }));
    },
    [persistStore],
  );

  const markTransDone = useCallback(
    (itemKey: string, done: boolean) => {
      persistStore((prev) => ({
        ...prev,
        transDone: {
          ...prev.transDone,
          [todayIso]: { ...(prev.transDone[todayIso] ?? {}), [itemKey]: done },
        },
      }));
    },
    [persistStore, todayIso],
  );

  const rateReviewCard = useCallback(
    (cardId: string, rating: FsrsRating) => {
      persistStore((prev) => ({
        ...prev,
        reviewCards: prev.reviewCards.map((c) => (c.id === cardId ? scheduleFsrsCard(c, rating, todayIso) : c)),
      }));
    },
    [persistStore, todayIso],
  );

  const toggleArchiveCard = useCallback(
    (cardId: string, archived: boolean) => {
      persistStore((prev) => ({
        ...prev,
        reviewCards: prev.reviewCards.map((c) =>
          c.id === cardId ? { ...c, archived, updated_at: new Date().toISOString() } : c,
        ),
      }));
    },
    [persistStore],
  );

  const toggleBookmark = useCallback(
    (urlKey: string) => {
      persistStore((prev) => {
        const next = { ...prev.bookmarks };
        if (next[urlKey]) delete next[urlKey];
        else next[urlKey] = true;
        return { ...prev, bookmarks: next };
      });
    },
    [persistStore],
  );

  const toggleReadArticle = useCallback(
    (urlKey: string, forceValue?: boolean) => {
      persistStore((prev) => {
        const next = { ...prev.readArticles };
        const target = forceValue ?? !next[urlKey];
        if (target) next[urlKey] = true;
        else delete next[urlKey];
        return { ...prev, readArticles: next };
      });
    },
    [persistStore],
  );

  const replaceLocalStore = useCallback((next: LocalStoreData) => {
    saveLocalStore(next);
    setStore(next);
    if (next.theme) setThemeState(next.theme);
  }, []);

  const streakDays = useMemo(() => computeStreak(store.streakDates, todayIso), [store.streakDates, todayIso]);
  const dueReviewCount = useMemo(
    () => store.reviewCards.filter((c) => !c.archived && (!c.next_review_date || c.next_review_date <= todayIso)).length,
    [store.reviewCards, todayIso],
  );
  const unreadNewsCount = useMemo(() => {
    const articles = brief?.news?.articles ?? [];
    return articles.filter((a) => !store.readArticles[a.url_key]).length;
  }, [brief?.news?.articles, store.readArticles]);

  const value: AppContextValue = {
    brief,
    jpBanks,
    presets,
    loading,
    error,
    effectiveConfig,
    effectiveTasks,
    activeTab,
    setActiveTab,
    enSubtab,
    setEnSubtab,
    jpSubtab,
    setJpSubtab,
    jumpTo,
    theme,
    setTheme,
    syncState,
    store,
    todayTasks,
    streakDays,
    dueReviewCount,
    unreadNewsCount,
    activeScenarioId,
    applyStarterScenario,
    applyConfigOverride: (next) => {
      setOverrideConfig(next);
      setActiveScenarioId("custom");
    },
    clearConfigOverride: () => {
      setOverrideConfig(null);
      setActiveScenarioId(null);
      if (brief) setThemeState(brief.config.site.theme);
    },
    toggleTask,
    recordQuizAnswer,
    setCwAnswer,
    markCwChecked,
    markBuilderDone,
    markClozeDone,
    recordPhonAnswer,
    setDraft,
    markTransDone,
    addReviewCard,
    rateReviewCard,
    toggleArchiveCard,
    toggleBookmark,
    toggleReadArticle,
    replaceLocalStore,
  };

  return <AppStateContext.Provider value={value}>{children}</AppStateContext.Provider>;
}

export function useAppState(): AppContextValue {
  const ctx = useContext(AppStateContext);
  if (!ctx) throw new Error("useAppState must be used inside AppStateProvider");
  return ctx;
}
