import { useRef, useState } from "react";
import { Archive, Download, RotateCcw, Upload } from "lucide-react";
import { useAppState } from "../../context/AppStateContext";
import { buildAnkiTsv, previewFsrsIntervals, type FsrsRating } from "../../lib/fsrs";
import { downloadTextFile, exportBackupJson, parseBackupJson } from "../../lib/storage";

const RATING_BUTTONS: ReadonlyArray<{ rating: FsrsRating; label: string; tone: string }> = [
  { rating: 1, label: "忘记", tone: "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]" },
  { rating: 2, label: "困难", tone: "border-[var(--db-warn)] bg-[var(--db-warn-soft)] text-[var(--db-warn)]" },
  { rating: 3, label: "良好", tone: "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]" },
  { rating: 4, label: "轻松", tone: "border-[var(--db-accent)] bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]" },
];

export function ReviewView() {
  const { brief, store, rateReviewCard, toggleArchiveCard, replaceLocalStore } = useAppState();
  const [scope, setScope] = useState<"due" | "active" | "archived">("due");
  const [trackFilter, setTrackFilter] = useState<"all" | "english" | "japanese" | "news">("all");
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [pickedOpt, setPickedOpt] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);

  if (!brief) return null;
  const todayIso = brief.date;

  const filtered = store.reviewCards.filter((c) => {
    if (trackFilter !== "all" && c.kind !== trackFilter) return false;
    if (scope === "archived") return c.archived;
    if (c.archived) return false;
    if (scope === "due") return !c.next_review_date || c.next_review_date <= todayIso;
    return true;
  });

  const flash = (msg: string) => {
    setNotice(msg);
    window.setTimeout(() => setNotice(""), 2400);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">FSRS-5 间隔复习</h1>
          <p className="mt-0.5 text-xs text-[var(--db-ink-muted)]">
            错题与收藏表达自动收录，按记忆稳定性科学排期，可随时导出 Anki。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              const { tsv, count } = buildAnkiTsv(store.reviewCards);
              if (!count) {
                flash("暂无可导出的活跃卡片");
                return;
              }
              downloadTextFile(`daily-brief-anki-${todayIso}.tsv`, tsv, "text/tab-separated-values;charset=utf-8");
              flash(`已导出 ${count} 张 Anki 卡片`);
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1.5 text-xs font-medium hover:border-[var(--db-accent)]"
          >
            <Download className="h-3.5 w-3.5" />
            导出 Anki
          </button>
          <button
            type="button"
            onClick={() => {
              downloadTextFile(`daily-brief-backup-${todayIso}.json`, exportBackupJson(store), "application/json");
              flash("已导出本地备份 JSON");
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1.5 text-xs font-medium hover:border-[var(--db-accent)]"
          >
            备份 JSON
          </button>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1.5 text-xs font-medium hover:border-[var(--db-accent)]"
          >
            <Upload className="h-3.5 w-3.5" />
            恢复
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".json,application/json"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              f.text().then((txt) => {
                const parsed = parseBackupJson(txt);
                if (!parsed) {
                  flash("备份文件格式无效");
                  return;
                }
                replaceLocalStore(parsed);
                flash("已恢复本地学习进度 ✓");
              });
              e.target.value = "";
            }}
          />
        </div>
      </div>

      {notice && (
        <div className="rounded-lg border border-[var(--db-ok)]/40 bg-[var(--db-ok-soft)] px-3 py-2 text-xs font-medium text-[var(--db-ok)]">
          {notice}
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-1 rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-1">
          {([
            ["due", "今日待复习"],
            ["active", "全部活跃"],
            ["archived", "已归档"],
          ] as const).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setScope(id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                scope === id ? "bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]" : "text-[var(--db-ink-muted)]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex gap-1">
          {(["all", "english", "japanese", "news"] as const).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setTrackFilter(k)}
              className={`rounded-md border px-2.5 py-1 text-xs ${
                trackFilter === k
                  ? "border-[var(--db-accent)] bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]"
                  : "border-[var(--db-line)] text-[var(--db-ink-muted)]"
              }`}
            >
              {k === "all" ? "全部" : k === "english" ? "英语" : k === "japanese" ? "日语" : "术语"}
            </button>
          ))}
        </div>
      </div>

      {/* Cards */}
      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[var(--db-line-strong)] bg-[var(--db-surface)] p-10 text-center text-sm text-[var(--db-ink-muted)]">
          当前队列为空。做题答错或点击“加入复习”收藏表达式后，卡片会自动出现在这里。
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map((card) => {
            const isShown = Boolean(revealed[card.id]);
            const previews = previewFsrsIntervals(card, todayIso);
            const mcqOpts = card.card_payload?.type === "mcq" ? card.card_payload.options : undefined;
            const picked = pickedOpt[card.id];
            return (
              <article key={card.id} className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
                <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--db-ink-muted)]">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-[var(--db-surface-2)] px-2 py-0.5 font-medium text-[var(--db-ink)]">
                      {card.kind === "english" ? "EN" : card.kind === "japanese" ? "JP" : "NEWS"}
                    </span>
                    <span className="font-mono">下次：{card.next_review_date || todayIso}</span>
                    <span>已练 {card.fsrs_reps} 次</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleArchiveCard(card.id, !card.archived)}
                    className="inline-flex items-center gap-1 rounded px-2 py-0.5 hover:bg-[var(--db-surface-2)]"
                  >
                    {card.archived ? <RotateCcw className="h-3 w-3" /> : <Archive className="h-3 w-3" />}
                    {card.archived ? "恢复" : "归档"}
                  </button>
                </div>

                <h3 className="mt-2.5 text-base font-medium leading-relaxed">{card.prompt}</h3>

                {/* Interactive MCQ Replay when card_payload carries options */}
                {mcqOpts?.length ? (
                  <div className="mt-3 grid gap-2 sm:grid-cols-2">
                    {mcqOpts.map((opt, oi) => {
                      const right = opt === card.reference;
                      return (
                        <button
                          key={oi}
                          type="button"
                          onClick={() => {
                            setPickedOpt((p) => ({ ...p, [card.id]: opt }));
                            setRevealed((r) => ({ ...r, [card.id]: true }));
                          }}
                          className={`rounded-lg border px-3 py-2 text-left text-xs transition ${
                            isShown && right
                              ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                              : isShown && picked === opt && !right
                                ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                                : "border-[var(--db-line)] hover:border-[var(--db-accent)]"
                          }`}
                        >
                          {opt}
                        </button>
                      );
                    })}
                  </div>
                ) : null}

                {!isShown ? (
                  <button
                    type="button"
                    onClick={() => setRevealed((r) => ({ ...r, [card.id]: true }))}
                    className="mt-4 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface-2)] px-4 py-2 text-xs font-medium hover:border-[var(--db-accent)]"
                  >
                    显示答案与解析
                  </button>
                ) : (
                  <div className="mt-4 space-y-3">
                    <div className="rounded-xl bg-[var(--db-surface-2)]/70 p-3.5 text-sm">
                      <div className="font-semibold text-[var(--db-ok)]">{card.reference}</div>
                      {card.reference_kana && <div className="mt-0.5 text-xs text-[var(--db-ink-muted)]">{card.reference_kana}</div>}
                      {card.hint_note && <p className="mt-1.5 text-xs text-[var(--db-ink-muted)]">{card.hint_note}</p>}
                    </div>
                    {!card.archived && (
                      <div className="grid grid-cols-4 gap-2">
                        {RATING_BUTTONS.map((btn) => (
                          <button
                            key={btn.rating}
                            type="button"
                            onClick={() => {
                              rateReviewCard(card.id, btn.rating);
                              setRevealed((r) => ({ ...r, [card.id]: false }));
                              flash(`已调度：${previews[btn.rating].interval_days} 天后复习`);
                            }}
                            className={`rounded-xl border px-2 py-2 text-center text-xs font-medium transition hover:opacity-90 ${btn.tone}`}
                          >
                            <div>{btn.label}</div>
                            <div className="mt-0.5 font-mono text-[10px] opacity-80">
                              {previews[btn.rating].interval_days} 天
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
