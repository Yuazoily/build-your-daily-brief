import { useMemo, useState } from "react";
import { BookmarkPlus, CheckCircle2, Eye, EyeOff, RotateCcw, Sparkles, XCircle } from "lucide-react";
import { useAppState } from "../../context/AppStateContext";
import { gradeWriting, type GradeResult } from "../../lib/api";
import type { QuizQuestion } from "../../types/brief";
import { AudioBar } from "../AudioBar";
import { ShadowRecorder } from "../ShadowRecorder";

function McqBlock({
  scopeKey,
  items,
  track,
  subKind,
  autoCheckTask,
}: {
  scopeKey: string;
  items: QuizQuestion[];
  track: "english" | "japanese";
  subKind: string;
  autoCheckTask?: string;
}) {
  const { brief, store, recordQuizAnswer, toggleTask } = useAppState();
  const answers = store.quizAnswers[scopeKey] ?? {};

  return (
    <div className="space-y-4">
      {items.map((q, qIdx) => {
        const chosen = answers[String(qIdx)];
        const answered = typeof chosen === "number";
        const isCorrect = answered && chosen === q.answer_index;
        return (
          <div key={qIdx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
            <div className="text-sm font-medium leading-relaxed text-[var(--db-ink)]">
              <span className="mr-1.5 font-mono text-xs text-[var(--db-ink-muted)]">{qIdx + 1}.</span>
              {q.question}
            </div>
            <div className="mt-3 space-y-2">
              {q.options.map((opt, oIdx) => {
                const letter = String.fromCharCode(65 + oIdx);
                const selected = chosen === oIdx;
                const isRightOpt = oIdx === q.answer_index;
                let cls = "border-[var(--db-line)] bg-[var(--db-surface)] hover:border-[var(--db-line-strong)]";
                if (answered) {
                  if (isRightOpt) cls = "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]";
                  else if (selected && !isRightOpt) cls = "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]";
                  else cls = "border-[var(--db-line)] bg-[var(--db-surface-2)]/40 opacity-75";
                }
                return (
                  <button
                    key={oIdx}
                    type="button"
                    disabled={answered}
                    onClick={() => {
                      recordQuizAnswer(scopeKey, qIdx, oIdx, oIdx === q.answer_index, {
                        id: `${scopeKey}-q${qIdx}`,
                        kind: track,
                        source_date: brief?.date ?? "",
                        prompt: q.question,
                        reference: q.options[q.answer_index] ?? "",
                        hint_note: q.explanation_cn,
                        sub_kind: subKind,
                        card_payload: {
                          type: "mcq",
                          options: q.options,
                          answer: q.options[q.answer_index] ?? "",
                        },
                      });
                      if (autoCheckTask && items.length > 0) {
                        const nextCount = Object.keys({ ...answers, [String(qIdx)]: oIdx }).length;
                        if (nextCount >= items.length) toggleTask(autoCheckTask, true);
                      }
                    }}
                    className={`flex w-full items-start gap-2.5 rounded-lg border px-3 py-2.5 text-left text-sm transition ${cls}`}
                  >
                    <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded border border-current/25 font-mono text-[11px] font-semibold">
                      {letter}
                    </span>
                    <span className="flex-1">{opt}</span>
                  </button>
                );
              })}
            </div>
            {answered && (
              <div className="mt-3 space-y-1.5 rounded-lg bg-[var(--db-surface-2)]/70 p-3 text-xs leading-relaxed">
                <div className={`flex items-center gap-1.5 font-semibold ${isCorrect ? "text-[var(--db-ok)]" : "text-[var(--db-err)]"}`}>
                  {isCorrect ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
                  {isCorrect ? "回答正确" : `正确答案：${String.fromCharCode(65 + q.answer_index)}（已自动收录至 FSRS 复习）`}
                </div>
                {q.evidence_quote && (
                  <div className="rounded border-l-2 border-[var(--db-accent)] bg-[var(--db-surface)] px-2.5 py-1.5 italic text-[var(--db-ink-muted)]">
                    原文定位：“{q.evidence_quote}”
                  </div>
                )}
                <p className="text-[var(--db-ink)]">{q.explanation_cn}</p>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function EnglishView() {
  const {
    brief,
    effectiveConfig,
    enSubtab,
    setEnSubtab,
    store,
    setCwAnswer,
    markCwChecked,
    markBuilderDone,
    setDraft,
    addReviewCard,
    toggleTask,
  } = useAppState();

  const [showTranscript, setShowTranscript] = useState(false);
  const [builderPicked, setBuilderPicked] = useState<Record<number, string[]>>({});
  const [builderMsg, setBuilderMsg] = useState<Record<number, { ok: boolean; text: string }>>({});
  const [gradeRes, setGradeRes] = useState<GradeResult | null>(null);
  const [grading, setGrading] = useState(false);
  const [showRefWriting, setShowRefWriting] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string>("");

  const en = brief?.english;
  const mods = effectiveConfig?.tracks.english.modules;

  const tabs = useMemo(() => {
    if (!mods) return [];
    const list: Array<{ id: string; label: string }> = [];
    if (mods.reading || mods.word_completion) list.push({ id: "reading", label: "阅读与补全" });
    if (mods.listening) list.push({ id: "listening", label: "听力精练" });
    if (mods.sentence_builder || mods.writing) list.push({ id: "writing", label: "连词与写作" });
    if (mods.speaking) list.push({ id: "speaking", label: "口语跟读" });
    list.push({ id: "extensive", label: "拓展泛读" });
    return list;
  }, [mods]);

  if (!brief || !effectiveConfig || !en || !mods) {
    return <div className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-6 text-sm text-[var(--db-ink-muted)]">当前未启用英语模块。</div>;
  }

  const activeSub = tabs.some((t) => t.id === enSubtab) ? enSubtab : (tabs[0]?.id ?? "reading");
  const date = brief.date;
  const isDemo = brief.mode === "demo";
  const presetMeta = effectiveConfig.tracks.english.preset_meta;

  const flashSave = (msg: string) => {
    setSavedNotice(msg);
    window.setTimeout(() => setSavedNotice(""), 2000);
  };

  return (
    <div className="space-y-5">
      {/* Header & Sub-tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-1">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setEnSubtab(t.id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activeSub === t.id
                  ? "bg-[var(--db-en-soft)] text-[var(--db-en-ink)]"
                  : "text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2 text-xs text-[var(--db-ink-muted)]">
          {presetMeta && (
            <span className="rounded-md bg-[var(--db-en-soft)] px-2 py-0.5 font-medium text-[var(--db-en-ink)]">
              {presetMeta.name}
            </span>
          )}
          {savedNotice && <span className="font-medium text-[var(--db-ok)]">{savedNotice}</span>}
        </div>
      </div>

      {/* 1. READING & WORD COMPLETION */}
      {activeSub === "reading" && (
        <div className="space-y-6">
          {mods.reading && en.reading_passage?.title && (
            <div className="grid gap-5 lg:grid-cols-12">
              <article className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5 lg:sticky lg:top-5 lg:col-span-6 lg:self-start">
                <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--db-en-ink)]">
                  {en.reading_passage.topic_cn || "Academic Reading"}
                </div>
                <h2 className="mt-1.5 font-serif text-xl font-semibold leading-snug">
                  {en.reading_passage.title}
                </h2>
                <div className="mt-4 space-y-3 font-serif text-[15px] leading-relaxed text-[var(--db-ink)]">
                  {en.reading_passage.texts?.length
                    ? en.reading_passage.texts.map((t, i) => (
                        <div key={t.id ?? i} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/40 p-3.5">
                          <div className="flex flex-wrap items-center justify-between gap-2 font-sans text-xs">
                            <span className="font-semibold text-[var(--db-en-ink)]">{t.kind_label || t.id || `Text ${i + 1}`}</span>
                            {t.meta && <span className="text-[var(--db-ink-muted)]">{t.meta}</span>}
                          </div>
                          {t.title && <h3 className="mt-1 font-sans text-sm font-semibold">{t.title}</h3>}
                          <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed">{t.body}</p>
                        </div>
                      ))
                    : (en.reading_passage.paragraphs ?? []).map((p, i) => (
                        <p key={i}>
                          <span className="mr-2 rounded bg-[var(--db-surface-2)] px-1.5 py-0.5 font-sans font-mono text-[10px] text-[var(--db-ink-muted)]">
                            P{i + 1}
                          </span>
                          {p}
                        </p>
                      ))}
                </div>
              </article>

              <div className="space-y-4 lg:col-span-6">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold">阅读自测（{en.reading_quiz?.length ?? 0} 题）</h3>
                  <button
                    type="button"
                    onClick={() => toggleTask("en_reading", true)}
                    className="rounded-md border border-[var(--db-line)] px-2.5 py-1 text-xs text-[var(--db-ink-muted)] hover:border-[var(--db-ok)] hover:text-[var(--db-ok)]"
                  >
                    标记阅读完成
                  </button>
                </div>
                <McqBlock
                  scopeKey={`en-read-${date}`}
                  items={en.reading_quiz ?? []}
                  track="english"
                  subKind="en_quote"
                  autoCheckTask="en_reading"
                />
              </div>
            </div>
          )}

          {/* Word Completion */}
          {mods.word_completion && en.reading_word_completion?.segments?.length ? (
            <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">{en.reading_word_completion.title_cn || "补全单词训练"}</h3>
                  <p className="mt-0.5 text-xs text-[var(--db-ink-muted)]">
                    {en.reading_word_completion.instruction_cn || "根据首字母提示补全剩余字母。"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const drillId = `en-cw-${date}`;
                    const ansMap = store.cwAnswers[drillId] ?? {};
                    const blanks = (en.reading_word_completion?.segments ?? []).filter((s) => s.type === "blank");
                    const mistakes = blanks
                      .filter((b) => (ansMap[String(b.id)] ?? "").trim().toLowerCase() !== (b.answer ?? "").toLowerCase())
                      .map((b) => ({
                        id: `${drillId}-b${b.id}`,
                        kind: "english" as const,
                        source_date: date,
                        prompt: `补全单词：${b.prefix}${"_".repeat(b.length ?? 3)}`,
                        reference: b.full_word ?? `${b.prefix}${b.answer}`,
                        hint_note: `补全部分：${b.answer}`,
                        sub_kind: "en_cw",
                        card_payload: {
                          type: "cw" as const,
                          prefix: b.prefix,
                          answer: b.answer,
                        },
                      }));
                    markCwChecked(drillId, mistakes.length === 0, mistakes);
                    flashSave(mistakes.length === 0 ? "全部正确！" : `已收录 ${mistakes.length} 个词到 FSRS 复习`);
                  }}
                  className="rounded-lg bg-[var(--db-en)] px-3 py-1.5 text-xs font-medium text-white hover:opacity-90"
                >
                  核对答案
                </button>
              </div>
              <div className="mt-4 font-serif text-[15px] leading-loose">
                {en.reading_word_completion.segments.map((seg, i) => {
                  if (seg.type === "text") return <span key={i}>{seg.text}</span>;
                  const drillId = `en-cw-${date}`;
                  const val = store.cwAnswers[drillId]?.[String(seg.id)] ?? "";
                  const checked = Boolean(store.cwChecked[drillId]);
                  const ok = val.trim().toLowerCase() === (seg.answer ?? "").toLowerCase();
                  return (
                    <span key={i} className="mx-0.5 inline-flex items-baseline font-sans">
                      <span className="font-mono text-sm font-medium">{seg.prefix}</span>
                      <input
                        type="text"
                        aria-label={`补全单词 ${seg.prefix}`}
                        value={val}
                        onChange={(e) => setCwAnswer(drillId, String(seg.id), e.target.value)}
                        style={{ width: `${Math.max(3, (seg.length ?? 3) + 1)}ch` }}
                        className={`mx-0.5 rounded border px-1 py-0.5 font-mono text-xs ${
                          checked
                            ? ok
                              ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                              : "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                            : "border-[var(--db-line-strong)] bg-[var(--db-surface-2)]/60"
                        }`}
                      />
                      {checked && !ok && (
                        <span className="mr-1 font-mono text-[11px] font-semibold text-[var(--db-ok)]">
                          ({seg.answer})
                        </span>
                      )}
                    </span>
                  );
                })}
              </div>
            </section>
          ) : null}

          {/* Writing Blocks */}
          {en.writing_blocks?.length ? (
            <section className="grid gap-3 sm:grid-cols-3">
              {en.writing_blocks.map((blk, i) => (
                <div key={i} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                  <div className="font-mono text-xs font-semibold text-[var(--db-en-ink)]">{blk.pattern}</div>
                  <div className="mt-1 text-xs text-[var(--db-ink-muted)]">{blk.meaning_cn}</div>
                  <p className="mt-2 font-serif text-xs italic text-[var(--db-ink)]">{blk.example}</p>
                  <button
                    type="button"
                    onClick={() => {
                      const ok = addReviewCard({
                        id: `en-blk-${date}-${i}`,
                        kind: "english",
                        source_date: date,
                        prompt: blk.meaning_cn,
                        reference: blk.pattern,
                        hint_note: blk.example,
                        sub_kind: "en_builder",
                      });
                      flashSave(ok ? "已加入复习" : "已在复习队列中");
                    }}
                    className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-[var(--db-en-ink)] hover:underline"
                  >
                    <BookmarkPlus className="h-3 w-3" />
                    加入复习
                  </button>
                </div>
              ))}
            </section>
          ) : null}
        </div>
      )}

      {/* 2. LISTENING */}
      {activeSub === "listening" && mods.listening && en.listening && (
        <div className="space-y-5">
          <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="text-[11px] font-medium text-[var(--db-en-ink)]">
                  {en.listening.part_label || en.listening.part || "Listening Practice"}
                </div>
                <h2 className="mt-1 text-lg font-semibold">{en.listening.title}</h2>
                {en.listening.scenario_cn && (
                  <p className="mt-1 text-xs text-[var(--db-ink-muted)]">{en.listening.scenario_cn}</p>
                )}
              </div>
              <button
                type="button"
                onClick={() => setShowTranscript((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-3 py-1.5 text-xs font-medium"
              >
                {showTranscript ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                {showTranscript ? "隐藏原文" : "显示原文"}
              </button>
            </div>
            <div className="mt-4">
              <AudioBar src={en.listening.audio_path} label={en.listening.accent_summary || "Neural Audio"} />
            </div>
            {en.listening.keywords?.length ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {en.listening.keywords.map((kw, i) => (
                  <span key={i} className="rounded-md bg-[var(--db-en-soft)] px-2 py-0.5 text-[11px] text-[var(--db-en-ink)]">
                    {kw}
                  </span>
                ))}
              </div>
            ) : null}
            {showTranscript && (
              <div className="mt-4 space-y-2 rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/50 p-4 font-serif text-sm">
                {(en.listening.lines ?? []).map((ln, i) => (
                  <div key={i}>
                    <span className="mr-2 font-sans text-xs font-semibold text-[var(--db-en-ink)]">{ln.speaker}:</span>
                    <span>{ln.text}</span>
                  </div>
                ))}
              </div>
            )}
          </section>

          <McqBlock
            scopeKey={`en-listen-${date}`}
            items={en.listening_quiz ?? []}
            track="english"
            subKind="en_quote"
            autoCheckTask="en_listen"
          />

          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => {
                toggleTask("en_listen", true);
                flashSave("听力打卡完成 ✓");
              }}
              className="rounded-lg border border-[var(--db-ok)] bg-[var(--db-ok-soft)] px-3 py-1.5 text-xs font-medium text-[var(--db-ok)]"
            >
              标记听力已完成
            </button>
          </div>
        </div>
      )}

      {/* 3. SENTENCE BUILDER & WRITING */}
      {activeSub === "writing" && (
        <div className="space-y-6">
          {mods.sentence_builder && en.sentence_builder?.length ? (
            <section className="space-y-3">
              <h2 className="text-base font-semibold">连词成句热身（点击词块按顺序拼装）</h2>
              {en.sentence_builder.map((item, idx) => {
                const picked = builderPicked[idx] ?? [];
                const remaining = item.chunks.filter((c) => !picked.includes(c));
                const msg = builderMsg[idx];
                const done = Boolean(store.enBuilderDone[date]?.[String(idx)]);
                return (
                  <div key={idx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                    <div className="text-xs font-medium text-[var(--db-ink-muted)]">{item.context_cn}</div>
                    {item.prompt_en && <div className="mt-1 text-sm font-medium">{item.prompt_en}</div>}
                    <div className="mt-3 flex min-h-[44px] flex-wrap items-center gap-1.5 rounded-lg border border-dashed border-[var(--db-line-strong)] bg-[var(--db-surface-2)]/50 p-2">
                      {item.fixed_prefix && (
                        <span className="px-1 text-sm font-medium text-[var(--db-ink-muted)]">{item.fixed_prefix}</span>
                      )}
                      {picked.map((tok, ti) => (
                        <button
                          key={ti}
                          type="button"
                          onClick={() =>
                            setBuilderPicked((p) => ({
                              ...p,
                              [idx]: (p[idx] ?? []).filter((x) => x !== tok),
                            }))
                          }
                          className="rounded-md bg-[var(--db-en)] px-2.5 py-1 text-xs font-medium text-white"
                        >
                          {tok}
                        </button>
                      ))}
                      {item.fixed_suffix && (
                        <span className="px-1 text-sm font-medium text-[var(--db-ink-muted)]">{item.fixed_suffix}</span>
                      )}
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {remaining.map((tok, ti) => (
                        <button
                          key={ti}
                          type="button"
                          onClick={() =>
                            setBuilderPicked((p) => ({
                              ...p,
                              [idx]: [...(p[idx] ?? []), tok],
                            }))
                          }
                          className="rounded-md border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1 text-xs font-medium hover:border-[var(--db-en)]"
                        >
                          {tok}
                        </button>
                      ))}
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          const ok = picked.join(" ").toLowerCase() === item.answer.join(" ").toLowerCase();
                          setBuilderMsg((p) => ({
                            ...p,
                            [idx]: {
                              ok,
                              text: ok ? "拼写正确！" : `正确顺序：${item.answer.join(" ")} — ${item.explanation_cn}`,
                            },
                          }));
                          markBuilderDone("en", String(idx), ok, !ok ? {
                            id: `en-bld-${date}-${idx}`,
                            kind: "english",
                            source_date: date,
                            prompt: item.context_cn || item.prompt_en || "连词成句",
                            reference: `${item.fixed_prefix ?? ""} ${item.answer.join(" ")} ${item.fixed_suffix ?? ""}`.trim(),
                            hint_note: item.explanation_cn,
                            sub_kind: "en_builder",
                          } : undefined);
                        }}
                        className="rounded-lg bg-[var(--db-en)] px-3 py-1 text-xs font-medium text-white"
                      >
                        提交检查
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setBuilderPicked((p) => ({ ...p, [idx]: [] }));
                          setBuilderMsg((p) => {
                            const next = { ...p };
                            delete next[idx];
                            return next;
                          });
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line)] px-2.5 py-1 text-xs text-[var(--db-ink-muted)]"
                      >
                        <RotateCcw className="h-3 w-3" />
                        重排
                      </button>
                      {(msg || done) && (
                        <span className={`text-xs font-medium ${(msg?.ok ?? done) ? "text-[var(--db-ok)]" : "text-[var(--db-err)]"}`}>
                          {msg?.text ?? "已完成 ✓"}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </section>
          ) : null}

          {mods.writing && en.writing && (
            <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="rounded bg-[var(--db-en-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--db-en-ink)]">
                    {presetMeta?.writing_rubric_label || "Writing Practice"}
                  </span>
                  <h2 className="mt-1.5 text-base font-semibold">{en.writing.topic || "每日写作实战"}</h2>
                </div>
                <button
                  type="button"
                  onClick={() => setShowRefWriting((v) => !v)}
                  className="rounded-lg border border-[var(--db-line-strong)] px-3 py-1.5 text-xs font-medium"
                >
                  {showRefWriting ? "收起参考范文" : "查看参考范文"}
                </button>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-[var(--db-ink)]">{en.writing.cn_prompt}</p>
              {en.writing.hints?.length ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {en.writing.hints.map((h, i) => (
                    <span key={i} className="rounded bg-[var(--db-surface-2)] px-2 py-0.5 text-[11px] text-[var(--db-ink-muted)]">
                      {h}
                    </span>
                  ))}
                </div>
              ) : null}

              <textarea
                value={store.drafts[`en-write-${date}`] ?? ""}
                onChange={(e) => setDraft(`en-write-${date}`, e.target.value)}
                rows={7}
                placeholder="在这里直接输入你的英文作答..."
                className="mt-4 w-full rounded-xl border border-[var(--db-line-strong)] bg-[var(--db-bg)] p-3 text-sm leading-relaxed text-[var(--db-ink)]"
              />
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-xs text-[var(--db-ink-muted)]">
                  词数：{(store.drafts[`en-write-${date}`] ?? "").trim().split(/\s+/).filter(Boolean).length}
                </span>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={grading}
                    onClick={async () => {
                      const draft = (store.drafts[`en-write-${date}`] ?? "").trim();
                      if (!draft) return;
                      setGrading(true);
                      const res = await gradeWriting(
                        {
                          mode: "en_essay",
                          prompt: en.writing?.cn_prompt ?? "",
                          answer: draft,
                          reference: en.writing?.reference_en,
                          preset_id: effectiveConfig.tracks.english.preset,
                          rubric_label: presetMeta?.writing_rubric_label,
                          writing_mode: en.writing?.task_type,
                        },
                        isDemo,
                      );
                      setGradeRes(res);
                      setGrading(false);
                      toggleTask("en_output", true);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--db-ink)] px-3.5 py-2 text-xs font-medium text-[var(--db-bg)] disabled:opacity-60"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    {grading ? "批改中..." : "AI 防虚高精批"}
                  </button>
                </div>
              </div>

              {gradeRes && (
                <div className="mt-4 rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/60 p-4 text-xs leading-relaxed">
                  {gradeRes.available ? (
                    <div className="space-y-2">
                      {gradeRes.toefl_score_band && (
                        <span className="inline-flex rounded bg-[var(--db-en-soft)] px-2 py-0.5 font-mono font-semibold text-[var(--db-en-ink)]">
                          评分：{gradeRes.toefl_score_band}
                        </span>
                      )}
                      {gradeRes.rubric_cn && <p>{gradeRes.rubric_cn}</p>}
                      {gradeRes.bugs?.map((b, i) => (
                        <div key={i} className="rounded border-l-2 border-[var(--db-err)] bg-[var(--db-surface)] p-2">
                          <span className="font-semibold text-[var(--db-err)]">[{b.tag}]</span> {b.original} → <strong>{b.fix}</strong> · {b.reason_cn}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-[var(--db-ink-muted)]">{gradeRes.message}</p>
                  )}
                </div>
              )}

              {(showRefWriting || (gradeRes && !gradeRes.available)) && (
                <div className="mt-4 rounded-xl border border-[var(--db-line)] bg-[var(--db-en-soft)]/50 p-4">
                  <div className="text-[11px] font-semibold text-[var(--db-en-ink)]">参考示范</div>
                  <p className="mt-1.5 whitespace-pre-wrap font-serif text-sm leading-relaxed text-[var(--db-ink)]">
                    {en.writing.reference_en}
                  </p>
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* 4. SPEAKING */}
      {activeSub === "speaking" && mods.speaking && (
        <div className="space-y-6">
          {en.speaking_repeat?.length ? (
            <section className="space-y-3">
              <h2 className="text-base font-semibold">跟读复述（Listen &amp; Repeat）</h2>
              {en.speaking_repeat.map((item, i) => (
                <div key={i} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                  <div className="text-sm font-medium">{item.text}</div>
                  <div className="mt-2">
                    <AudioBar src={item.audio_path} compact />
                  </div>
                  <ShadowRecorder
                    referenceText={item.text}
                    originalAudioSrc={item.audio_path}
                    mode="en_repeat"
                    isDemo={isDemo}
                  />
                </div>
              ))}
            </section>
          ) : null}

          {en.speaking_interview?.questions?.length ? (
            <section className="space-y-3">
              <h2 className="text-base font-semibold">模拟面试：{en.speaking_interview.topic_cn}</h2>
              {en.speaking_interview.questions.map((q, i) => {
                const text = q.question_en || q.question || "";
                return (
                  <div key={i} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                    <div className="text-xs font-medium text-[var(--db-en-ink)]">Q{i + 1} · {q.intent_cn}</div>
                    <div className="mt-1 font-serif text-sm font-medium">{text}</div>
                    <div className="mt-2">
                      <AudioBar src={q.audio_path} compact />
                    </div>
                    <ShadowRecorder
                      referenceText={text}
                      originalAudioSrc={q.audio_path}
                      mode="en_interview"
                      isDemo={isDemo}
                      maxSeconds={45}
                    />
                  </div>
                );
              })}
            </section>
          ) : null}
        </div>
      )}

      {/* 5. EXTENSIVE */}
      {activeSub === "extensive" && (
        <div className="grid gap-4 md:grid-cols-2">
          <section className="space-y-3">
            <h2 className="text-sm font-semibold">拓展泛听推荐</h2>
            {(en.extensive_listening ?? []).map((item, i) => (
              <a
                key={i}
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                className="block rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4 hover:border-[var(--db-en)]"
              >
                <div className="text-[11px] text-[var(--db-ink-muted)]">{item.source} · {item.level}</div>
                <div className="mt-1 text-sm font-medium">{item.title}</div>
                {item.summary && <p className="mt-1 text-xs text-[var(--db-ink-muted)]">{item.summary}</p>}
              </a>
            ))}
          </section>
          <section className="space-y-3">
            <h2 className="text-sm font-semibold">拓展泛读推荐</h2>
            {(en.extensive_reading ?? []).map((item, i) => (
              <a
                key={i}
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                className="block rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4 hover:border-[var(--db-en)]"
              >
                <div className="text-[11px] text-[var(--db-ink-muted)]">{item.source} · {item.level}</div>
                <div className="mt-1 text-sm font-medium">{item.title}</div>
                {item.summary && <p className="mt-1 text-xs text-[var(--db-ink-muted)]">{item.summary}</p>}
              </a>
            ))}
          </section>
        </div>
      )}
    </div>
  );
}
