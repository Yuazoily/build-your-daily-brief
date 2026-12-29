import { ArrowRight, CheckCircle2, Circle, Flame, Layers, Newspaper, Sparkles } from "lucide-react";
import { useAppState } from "../../context/AppStateContext";
import type { AppTab, DailyTaskDef } from "../../types/brief";

export function TodayView() {
  const {
    brief,
    effectiveConfig,
    effectiveTasks,
    todayTasks,
    toggleTask,
    jumpTo,
    streakDays,
    dueReviewCount,
    unreadNewsCount,
    store,
  } = useAppState();

  if (!brief || !effectiveConfig) return null;

  const studyEnabled = effectiveConfig.tracks.english.enabled || effectiveConfig.tracks.japanese.enabled;
  const completedCount = effectiveTasks.filter((t) => Boolean(todayTasks[t.key])).length;
  const totalCount = effectiveTasks.length;
  const pct = totalCount > 0 ? Math.round((completedCount / totalCount) * 100) : 0;

  const enTasks = effectiveTasks.filter((t) => t.track === "english");
  const jpTasks = effectiveTasks.filter((t) => t.track === "japanese");
  const nextTask: DailyTaskDef | undefined = effectiveTasks.find((t) => !todayTasks[t.key]);
  const enPreset = effectiveConfig.tracks.english.preset_meta;
  const jpPreset = effectiveConfig.tracks.japanese.preset_meta;

  // News-only editorial cover when both study tracks are disabled
  if (!studyEnabled) {
    const newsCount = brief.news?.articles.length ?? 0;
    const bookmarkedCount = Object.keys(store.bookmarks).length;
    return (
      <div className="space-y-5">
        <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-6 sm:p-8">
          <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--db-ink-muted)]">
            <span className="inline-flex items-center gap-1 rounded-full bg-[var(--db-accent-soft)] px-2.5 py-0.5 font-medium text-[var(--db-accent-ink)]">
              <Sparkles className="h-3 w-3" />
              今日双语早报
            </span>
            <span className="font-mono">{brief.date}</span>
          </div>
          <h1 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">
            {effectiveConfig.site.title}
          </h1>
          <p className="mt-1.5 text-sm text-[var(--db-ink-muted)]">
            当前已切换为纯净双语资讯模式——零刷题干扰，快速掌握今日要点与专业术语。
          </p>
          <div className="mt-5 grid grid-cols-3 gap-3">
            <div className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/60 p-3">
              <div className="text-[11px] text-[var(--db-ink-muted)]">今日精选</div>
              <div className="mt-1 font-mono text-xl font-semibold">{newsCount}</div>
            </div>
            <div className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/60 p-3">
              <div className="text-[11px] text-[var(--db-ink-muted)]">未读篇目</div>
              <div className="mt-1 font-mono text-xl font-semibold">{unreadNewsCount}</div>
            </div>
            <div className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/60 p-3">
              <div className="text-[11px] text-[var(--db-ink-muted)]">我的收藏</div>
              <div className="mt-1 font-mono text-xl font-semibold">{bookmarkedCount}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => jumpTo("news")}
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-[var(--db-ink)] px-4 py-2.5 text-sm font-medium text-[var(--db-bg)] transition hover:opacity-90"
          >
            <Newspaper className="h-4 w-4" />
            开始阅读今日资讯
            <ArrowRight className="h-4 w-4" />
          </button>
        </section>

        {brief.today.takeaways.length > 0 && (
          <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <h2 className="text-sm font-semibold">今日 3 分钟脉络</h2>
            <ol className="mt-3 space-y-2 text-sm leading-relaxed text-[var(--db-ink)]">
              {brief.today.takeaways.map((item, idx) => (
                <li key={idx} className="flex gap-2.5">
                  <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--db-surface-2)] font-mono text-[11px] font-semibold text-[var(--db-ink-muted)]">
                    {idx + 1}
                  </span>
                  <span>{item}</span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header + Progress */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              今日 {totalCount} 项核心打卡
            </h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-[var(--db-ink-muted)]">
              <span className="font-mono">{brief.date}</span>
              {effectiveConfig.tracks.english.enabled && enPreset && (
                <span className="rounded-md border border-[var(--db-line)] bg-[var(--db-en-soft)] px-2 py-0.5 font-medium text-[var(--db-en-ink)]">
                  {enPreset.name_zh}
                </span>
              )}
              {effectiveConfig.tracks.japanese.enabled && jpPreset && (
                <span className="rounded-md border border-[var(--db-line)] bg-[var(--db-jp-soft)] px-2 py-0.5 font-medium text-[var(--db-jp-ink)]">
                  {jpPreset.name}
                  {jpPreset.supports_weeks ? ` · W${effectiveConfig.tracks.japanese.week}` : ""}
                </span>
              )}
            </div>
          </div>

          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--db-line)] bg-[var(--db-surface)] px-3.5 py-1.5 text-xs">
            <Flame className={`h-3.5 w-3.5 ${streakDays > 0 ? "text-[var(--db-warn)]" : "text-[var(--db-ink-muted)]"}`} />
            <strong className="font-mono text-sm">{streakDays} 天</strong>
            <span className="text-[var(--db-ink-muted)]">
              {completedCount === totalCount ? "今日全部达标" : `还差 ${totalCount - completedCount} 项`}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-[var(--db-surface-2)]">
            <div
              className="h-full rounded-full bg-[var(--db-ok)] transition-all duration-300"
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="shrink-0 font-mono text-xs font-medium text-[var(--db-ink-muted)]">
            {completedCount} / {totalCount} ({pct}%)
          </span>
        </div>
      </section>

      {/* Next Action Hero CTA */}
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5 shadow-xs">
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--db-ink-muted)]">
            {nextTask ? "下一步 · 打开即练" : "今日圆满完成"}
          </div>
          <h2 className="mt-1 text-base font-semibold">
            {nextTask ? nextTask.label : "全部核心练习已打卡"}
          </h2>
          <p className="mt-1 text-xs text-[var(--db-ink-muted)]">
            {nextTask
              ? nextTask.desc || "睡醒无需找资料，点击右侧按钮直接进入今日题目与真人语音。"
              : "去间隔复习巩固错题，或浏览今日双语资讯积累地道表达。"}
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            if (nextTask && !nextTask.external) {
              jumpTo(nextTask.tab as AppTab, nextTask.subtab);
            } else if (effectiveConfig.tracks.review.enabled && dueReviewCount > 0) {
              jumpTo("review");
            } else if (effectiveConfig.tracks.news.enabled) {
              jumpTo("news");
            }
          }}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[var(--db-ink)] px-4 py-2.5 text-sm font-medium text-[var(--db-bg)] transition hover:opacity-90"
        >
          {nextTask ? (nextTask.external ? "去查看" : "开始练习") : "去复习 / 看资讯"}
          <ArrowRight className="h-4 w-4" />
        </button>
      </section>

      {/* Track Checklist Cards (renders ONLY enabled tracks) */}
      <div className={`grid gap-4 ${enTasks.length > 0 && jpTasks.length > 0 ? "md:grid-cols-2" : "grid-cols-1"}`}>
        {enTasks.length > 0 && (
          <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-[var(--db-en-ink)]">
                English · {enPreset?.name_zh ?? "英语精练"}
              </h3>
              <span className="font-mono text-xs text-[var(--db-ink-muted)]">
                {enTasks.filter((t) => todayTasks[t.key]).length}/{enTasks.length}
              </span>
            </div>
            <div className="divide-y divide-[var(--db-line)]">
              {enTasks.map((t) => {
                const done = Boolean(todayTasks[t.key]);
                return (
                  <div key={t.key} className="flex items-center justify-between gap-2 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleTask(t.key)}
                      className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                    >
                      {done ? (
                        <CheckCircle2 className="h-4.5 w-4.5 shrink-0 text-[var(--db-ok)]" />
                      ) : (
                        <Circle className="h-4.5 w-4.5 shrink-0 text-[var(--db-line-strong)]" />
                      )}
                      <span className={`truncate text-sm ${done ? "text-[var(--db-ink-muted)] line-through" : "text-[var(--db-ink)]"}`}>
                        {t.label}
                      </span>
                    </button>
                    {!t.external ? (
                      <button
                        type="button"
                        onClick={() => jumpTo(t.tab as AppTab, t.subtab)}
                        className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-[var(--db-en-ink)] hover:bg-[var(--db-en-soft)]"
                      >
                        去练 →
                      </button>
                    ) : (
                      <span className="shrink-0 rounded border border-[var(--db-line)] px-1.5 py-0.5 text-[10px] text-[var(--db-ink-muted)]">
                        自检
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {jpTasks.length > 0 && (
          <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-[var(--db-jp-ink)]">
                Japanese · {jpPreset?.name_zh ?? "日语特训"}
              </h3>
              <span className="font-mono text-xs text-[var(--db-ink-muted)]">
                {jpTasks.filter((t) => todayTasks[t.key]).length}/{jpTasks.length}
              </span>
            </div>
            <div className="divide-y divide-[var(--db-line)]">
              {jpTasks.map((t) => {
                const done = Boolean(todayTasks[t.key]);
                return (
                  <div key={t.key} className="flex items-center justify-between gap-2 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleTask(t.key)}
                      className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                    >
                      {done ? (
                        <CheckCircle2 className="h-4.5 w-4.5 shrink-0 text-[var(--db-ok)]" />
                      ) : (
                        <Circle className="h-4.5 w-4.5 shrink-0 text-[var(--db-line-strong)]" />
                      )}
                      <span className={`truncate text-sm ${done ? "text-[var(--db-ink-muted)] line-through" : "text-[var(--db-ink)]"}`}>
                        {t.label}
                      </span>
                    </button>
                    {!t.external ? (
                      <button
                        type="button"
                        onClick={() => jumpTo(t.tab as AppTab, t.subtab)}
                        className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-[var(--db-jp-ink)] hover:bg-[var(--db-jp-soft)]"
                      >
                        去练 →
                      </button>
                    ) : (
                      <span className="shrink-0 rounded border border-[var(--db-line)] px-1.5 py-0.5 text-[10px] text-[var(--db-ink-muted)]">
                        自检
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>

      {/* Bottom Insights Row: Dynamic Preset Score Card + FSRS Due Widget */}
      <div className="grid gap-4 md:grid-cols-3">
        {effectiveConfig.tracks.english.enabled && enPreset?.score_scale.enabled && (
          <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5 md:col-span-2">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">{enPreset.score_scale.label} 目标面板</h3>
                <p className="mt-0.5 text-xs text-[var(--db-ink-muted)]">
                  目标：{enPreset.score_scale.target} · 区间 {enPreset.score_scale.min}–{enPreset.score_scale.max}
                </p>
              </div>
              <span className="rounded-full bg-[var(--db-en-soft)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--db-en-ink)]">
                {enPreset.level}
              </span>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              {["Reading", "Listening", "Writing", "Speaking"].map((sec) => (
                <div key={sec} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/50 p-3">
                  <div className="text-[11px] text-[var(--db-ink-muted)]">{sec}</div>
                  <div className="mt-1 font-mono text-lg font-semibold">--</div>
                  <div className="text-[10px] text-[var(--db-ink-muted)]">持续积累中</div>
                </div>
              ))}
            </div>
          </section>
        )}

        {effectiveConfig.tracks.review.enabled && (
          <section className={`rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5 ${!(effectiveConfig.tracks.english.enabled && enPreset?.score_scale.enabled) ? "md:col-span-3" : ""}`}>
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold">
                <Layers className="h-4 w-4 text-[var(--db-accent)]" />
                FSRS-5 间隔复习
              </h3>
              <span className="rounded-full bg-[var(--db-surface-2)] px-2 py-0.5 font-mono text-xs font-semibold">
                {dueReviewCount} 待复习
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-[var(--db-ink-muted)]">
              做错的选择题、拼句、补全单词和收藏的表达会自动收录为交互式闪卡，按记忆曲线科学调度。
            </p>
            <button
              type="button"
              onClick={() => jumpTo("review")}
              className="mt-4 inline-flex items-center gap-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface-2)]/60 px-3 py-1.5 text-xs font-medium text-[var(--db-ink)] hover:border-[var(--db-accent)]"
            >
              进入复习队列 →
            </button>
          </section>
        )}
      </div>
    </div>
  );
}
