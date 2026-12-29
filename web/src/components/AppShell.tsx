import { useState, type ReactNode } from "react";
import {
  BookOpen,
  CalendarCheck,
  Cloud,
  ExternalLink,
  HardDrive,
  Headphones,
  Layers,
  Newspaper,
  SlidersHorizontal,
  Sparkles,
  SunMedium,
  X,
} from "lucide-react";
import { useAppState } from "../context/AppStateContext";
import type { AppTab, ThemeId } from "../types/brief";

const THEMES: ReadonlyArray<{ id: ThemeId; label: string }> = [
  { id: "paper-ink", label: "纸墨" },
  { id: "warm-study", label: "暖纸" },
  { id: "midnight", label: "暗夜" },
  { id: "sakura-zen", label: "浅樱" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const {
    brief,
    presets,
    effectiveConfig,
    activeTab,
    setActiveTab,
    enSubtab,
    jpSubtab,
    jumpTo,
    theme,
    setTheme,
    syncState,
    dueReviewCount,
    unreadNewsCount,
    activeScenarioId,
    applyStarterScenario,
    clearConfigOverride,
  } = useAppState();
  const [ribbonOpen, setRibbonOpen] = useState(true);

  if (!brief || !effectiveConfig) return null;

  const tracks = effectiveConfig.tracks;
  const navItems: Array<{
    id: AppTab;
    label: string;
    short: string;
    icon: typeof CalendarCheck;
    badge?: number;
  }> = [{ id: "today", label: "今日", short: "今日", icon: CalendarCheck }];

  if (tracks.review.enabled) {
    navItems.push({ id: "review", label: "间隔复习", short: "复习", icon: Layers, badge: dueReviewCount });
  }
  if (tracks.english.enabled) {
    navItems.push({ id: "english", label: "英语精练", short: "英语", icon: Headphones });
  }
  if (tracks.japanese.enabled) {
    navItems.push({ id: "japanese", label: "日语特训", short: "日语", icon: BookOpen });
  }
  if (tracks.news.enabled) {
    navItems.push({ id: "news", label: "双语资讯", short: "资讯", icon: Newspaper, badge: unreadNewsCount });
  }

  const enModules = tracks.english.modules;
  const jpModules = tracks.japanese.modules;
  const enOutline = [
    (enModules.reading || enModules.word_completion) && { id: "reading", label: "阅读与补全" },
    enModules.listening && { id: "listening", label: "听力精练" },
    (enModules.sentence_builder || enModules.writing) && { id: "writing", label: "连词与写作" },
    enModules.speaking && { id: "speaking", label: "口语跟读" },
    { id: "extensive", label: "拓展泛读" },
  ].filter(Boolean) as Array<{ id: string; label: string }>;

  const jpOutline = [
    jpModules.vocab_reading && { id: "vocab", label: "词汇·读解" },
    jpModules.grammar_builder && { id: "grammar", label: "语法·拼句" },
    jpModules.drill_translation && { id: "output", label: "变形·造句" },
    jpModules.listening_phonetics && { id: "listening", label: "听解·辨音" },
  ].filter(Boolean) as Array<{ id: string; label: string }>;

  return (
    <div className="min-h-screen bg-[var(--db-bg)] text-[var(--db-ink)]">
      {/* Demo Scenario Switcher Ribbon (only in demo mode) */}
      {brief.mode === "demo" && ribbonOpen && (
        <div className="border-b border-[var(--db-line)] bg-[var(--db-surface-2)]/90 px-3 py-2 text-xs">
          <div className="mx-auto flex max-w-[1360px] flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 font-semibold text-[var(--db-ink)]">
                <Sparkles className="h-3.5 w-3.5 text-[var(--db-accent)]" />
                交互演示
              </span>
              <span className="text-[var(--db-ink-muted)]">· 秒切体验：</span>
              {(presets?.starters ?? []).map((st) => {
                const isActive = (activeScenarioId ?? "dual-exam") === st.id;
                return (
                  <button
                    key={st.id}
                    type="button"
                    onClick={() => applyStarterScenario(st)}
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
                      isActive
                        ? "border-[var(--db-accent)] bg-[var(--db-accent)] text-white"
                        : "border-[var(--db-line-strong)] bg-[var(--db-surface)] text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
                    }`}
                  >
                    {st.name_zh.replace("（默认）", "")}
                  </button>
                );
              })}
              {activeScenarioId && (
                <button
                  type="button"
                  onClick={clearConfigOverride}
                  className="text-[11px] text-[var(--db-ink-muted)] underline hover:text-[var(--db-ink)]"
                >
                  重置
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("studio")}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--db-ink)] hover:border-[var(--db-accent)]"
              >
                <SlidersHorizontal className="h-3 w-3" />
                配置向导
              </button>
              <a
                href="https://github.com/Yuazoily/build-your-daily-brief/generate"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-md bg-[var(--db-ink)] px-2.5 py-1 text-[11px] font-medium text-[var(--db-bg)]"
              >
                Use this template
                <ExternalLink className="h-3 w-3" />
              </a>
              <button
                type="button"
                aria-label="关闭演示提示条"
                onClick={() => setRibbonOpen(false)}
                className="rounded p-0.5 text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Mobile Top Header (zero transform/filter so fixed bottom nav stays safe) */}
      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-[var(--db-line)] bg-[var(--db-surface)] px-4 py-2.5 lg:hidden">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--db-ink)] text-[11px] font-bold text-[var(--db-bg)]">
            DB
          </span>
          <div className="leading-tight">
            <div className="text-sm font-semibold">{effectiveConfig.site.title}</div>
            <div className="text-[11px] text-[var(--db-ink-muted)]">{brief.date}</div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setActiveTab("studio")}
            aria-label="打开配置向导"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--db-line)] bg-[var(--db-surface-2)] text-[var(--db-ink-muted)]"
          >
            <SlidersHorizontal className="h-4 w-4" />
          </button>
          <button
            type="button"
            aria-label="切换主题"
            onClick={() => {
              const idx = THEMES.findIndex((t) => t.id === theme);
              setTheme(THEMES[(idx + 1) % THEMES.length].id);
            }}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--db-line)] bg-[var(--db-surface-2)] text-[var(--db-ink-muted)]"
          >
            <SunMedium className="h-4 w-4" />
          </button>
        </div>
      </header>

      <div className="mx-auto flex max-w-[1360px]">
        {/* Desktop Editorial Sidebar */}
        <aside className="sticky top-0 hidden max-h-screen w-[248px] shrink-0 flex-col border-r border-[var(--db-line)] bg-[var(--db-surface)] px-3 py-4 lg:flex">
          <div className="mb-4 flex items-center gap-2.5 px-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--db-ink)] text-xs font-bold text-[var(--db-bg)]">
              DB
            </span>
            <div className="min-w-0 leading-tight">
              <div className="truncate text-sm font-semibold">{effectiveConfig.site.title}</div>
              <div className="truncate font-mono text-[11px] text-[var(--db-ink-muted)]">{brief.date}</div>
            </div>
          </div>

          <nav className="space-y-1" aria-label="主导航">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-sm font-medium transition ${
                    active
                      ? "bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]"
                      : "text-[var(--db-ink-muted)] hover:bg-[var(--db-surface-2)] hover:text-[var(--db-ink)]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </span>
                  {typeof item.badge === "number" && item.badge > 0 && (
                    <span className="rounded-full bg-[var(--db-surface)] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--db-ink)] ring-1 ring-[var(--db-line)]">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => setActiveTab("studio")}
              className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition ${
                activeTab === "studio"
                  ? "bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]"
                  : "text-[var(--db-ink-muted)] hover:bg-[var(--db-surface-2)] hover:text-[var(--db-ink)]"
              }`}
            >
              <SlidersHorizontal className="h-4 w-4" />
              配置向导
            </button>
          </nav>

          {/* Dynamic Sub-Section Outline */}
          <div className="mt-5 flex-1 space-y-4 overflow-y-auto px-2">
            {tracks.english.enabled && (
              <div>
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--db-ink-muted)]">
                  English
                </div>
                <div className="space-y-0.5">
                  {enOutline.map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      onClick={() => jumpTo("english", o.id)}
                      className={`block w-full rounded-md px-2 py-1 text-left text-xs transition ${
                        activeTab === "english" && enSubtab === o.id
                          ? "bg-[var(--db-en-soft)] font-medium text-[var(--db-en-ink)]"
                          : "text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
                      }`}
                    >
                      • {o.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {tracks.japanese.enabled && (
              <div>
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--db-ink-muted)]">
                  Japanese
                </div>
                <div className="space-y-0.5">
                  {jpOutline.map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      onClick={() => jumpTo("japanese", o.id)}
                      className={`block w-full rounded-md px-2 py-1 text-left text-xs transition ${
                        activeTab === "japanese" && jpSubtab === o.id
                          ? "bg-[var(--db-jp-soft)] font-medium text-[var(--db-jp-ink)]"
                          : "text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
                      }`}
                    >
                      • {o.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Theme Switcher + Sync Status */}
          <div className="mt-4 space-y-2 border-t border-[var(--db-line)] pt-3">
            <div className="grid grid-cols-4 gap-1 px-1">
              {THEMES.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setTheme(t.id)}
                  className={`rounded-md border px-1 py-1 text-[11px] font-medium transition ${
                    theme === t.id
                      ? "border-[var(--db-accent)] bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]"
                      : "border-[var(--db-line)] bg-[var(--db-surface-2)]/50 text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-1.5 px-2 text-[11px] text-[var(--db-ink-muted)]">
              {syncState.mode === "cloud" ? (
                <>
                  <Cloud className="h-3.5 w-3.5 text-[var(--db-ok)]" />
                  <span>Cloudflare 云同步已开启</span>
                </>
              ) : (
                <>
                  <HardDrive className="h-3.5 w-3.5" />
                  <span>{brief.mode === "demo" ? "演示模式 · 本地保存" : "纯静态云端版 · 本地保存"}</span>
                </>
              )}
            </div>
          </div>
        </aside>

        {/* Main Content */}
        <main className="min-w-0 flex-1 px-4 pb-28 pt-5 sm:px-6 lg:px-8 lg:pb-12 lg:pt-6">
          <div className="mx-auto max-w-[1040px]">{children}</div>
        </main>
      </div>

      {/* Mobile Fixed Bottom Nav */}
      <nav
        aria-label="移动端主导航"
        className="fixed bottom-0 left-0 right-0 z-30 flex items-center justify-around border-t border-[var(--db-line)] bg-[var(--db-surface)] px-1 pb-[calc(6px+env(safe-area-inset-bottom))] pt-1.5 lg:hidden"
      >
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`relative flex min-h-[44px] min-w-[54px] flex-col items-center justify-center rounded-lg px-2 text-[11px] font-medium transition ${
                active ? "text-[var(--db-accent)]" : "text-[var(--db-ink-muted)]"
              }`}
            >
              <Icon className="h-4.5 w-4.5" />
              <span className="mt-0.5">{item.short}</span>
              {typeof item.badge === "number" && item.badge > 0 && (
                <span className="absolute right-0.5 top-0 inline-flex h-[15px] min-w-[15px] items-center justify-center rounded-full bg-[var(--db-accent)] px-1 text-[9px] font-bold leading-none text-white ring-1 ring-[var(--db-surface)]">
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
}
