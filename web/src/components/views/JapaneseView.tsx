import { useMemo, useState } from "react";
import { CheckCircle2, Eye, EyeOff, RotateCcw, Sparkles, XCircle } from "lucide-react";
import { useAppState } from "../../context/AppStateContext";
import { gradeWriting, type GradeResult } from "../../lib/api";
import type { RubySegment } from "../../types/brief";
import { AudioBar } from "../AudioBar";
import { ShadowRecorder } from "../ShadowRecorder";

function RubyText({ segments, fallback, showRuby }: { segments?: RubySegment[]; fallback: string; showRuby: boolean }) {
  if (!segments?.length || !showRuby) return <span>{fallback}</span>;
  return (
    <span>
      {segments.map((seg, i) =>
        seg.ruby ? (
          <ruby key={i}>
            {seg.text}
            <rt className="text-[10px] text-[var(--db-jp-ink)]">{seg.ruby}</rt>
          </ruby>
        ) : (
          <span key={i}>{seg.text}</span>
        ),
      )}
    </span>
  );
}

const VERB_FORMS = [
  { key: "masu", label: "ます形" },
  { key: "masen", label: "ません形" },
  { key: "te", label: "て形" },
  { key: "nai", label: "ない形" },
  { key: "ta", label: "た形" },
] as const;

export function JapaneseView() {
  const {
    brief,
    jpBanks,
    effectiveConfig,
    jpSubtab,
    setJpSubtab,
    store,
    recordQuizAnswer,
    markBuilderDone,
    markClozeDone,
    setDraft,
    markTransDone,
    addReviewCard,
    toggleTask,
  } = useAppState();

  // Furigana toggle is strictly scoped to reading passage & dialogue — NEVER leaks into kanji quiz!
  const [showRuby, setShowRuby] = useState(false);
  const [showDlgScript, setShowDlgScript] = useState(false);
  const [builderPick, setBuilderPick] = useState<Record<number, string[]>>({});
  const [builderRes, setBuilderRes] = useState<Record<number, { ok: boolean; text: string }>>({});
  const [clozePick, setClozePick] = useState<Record<string, string>>({});
  const [clozeChecked, setClozeChecked] = useState<Record<number, boolean>>({});
  const [drillIdx, setDrillIdx] = useState(0);
  const [drillChoice, setDrillChoice] = useState<string | null>(null);
  const [drillStreak, setDrillStreak] = useState(0);
  const [transGrade, setTransGrade] = useState<Record<number, GradeResult>>({});
  const [phonPick, setPhonPick] = useState<Record<number, string>>({});

  const jp = brief?.japanese;
  const mods = effectiveConfig?.tracks.japanese.modules;

  const tabs = useMemo(() => {
    if (!mods) return [];
    const list: Array<{ id: string; label: string }> = [];
    if (mods.vocab_reading) list.push({ id: "vocab", label: "词汇·读解" });
    if (mods.grammar_builder) list.push({ id: "grammar", label: "语法·拼句" });
    if (mods.drill_translation) list.push({ id: "output", label: "变形·造句" });
    if (mods.listening_phonetics) list.push({ id: "listening", label: "听解·辨音" });
    return list;
  }, [mods]);

  if (!brief || !effectiveConfig || !jp || !mods) {
    return <div className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-6 text-sm text-[var(--db-ink-muted)]">当前未启用日语模块。</div>;
  }

  const activeSub = tabs.some((t) => t.id === jpSubtab) ? jpSubtab : (tabs[0]?.id ?? "vocab");
  const date = brief.date;
  const isDemo = brief.mode === "demo";

  // Deterministic conjugation drill card from jp_banks.json
  const verbs = jpBanks?.verbs ?? [];
  const activeVerb = verbs.length ? verbs[drillIdx % verbs.length] : null;
  const activeForm = VERB_FORMS[drillIdx % VERB_FORMS.length];
  const drillAnswer = activeVerb ? activeVerb[activeForm.key] : "";
  const drillOptions = activeVerb
    ? Array.from(
        new Set(
          [drillAnswer, activeVerb.masu, activeVerb.te, activeVerb.nai, activeVerb.ta, activeVerb.masen].filter(Boolean),
        ),
      ).slice(0, 4)
    : [];

  return (
    <div className="space-y-5">
      {/* Sub-tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-1">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setJpSubtab(t.id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activeSub === t.id
                  ? "bg-[var(--db-jp-soft)] text-[var(--db-jp-ink)]"
                  : "text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <span className="rounded-md bg-[var(--db-jp-soft)] px-2.5 py-0.5 text-xs font-medium text-[var(--db-jp-ink)]">
          {effectiveConfig.tracks.japanese.preset_meta?.name ?? "JLPT"}
          {effectiveConfig.tracks.japanese.preset_meta?.supports_weeks ? ` · Week ${effectiveConfig.tracks.japanese.week}` : ""}
        </span>
      </div>

      {/* 1. VOCAB & READING (Strictly no furigana on vocab quiz!) */}
      {activeSub === "vocab" && mods.vocab_reading && (
        <div className="space-y-6">
          <section className="space-y-3">
            <h2 className="text-base font-semibold">文字・词汇（防剧透 · 不显示假名提示）</h2>
            {(jp.vocab ?? []).map((v, idx) => {
              const scopeKey = `jp-vocab-${date}`;
              const chosen = store.quizAnswers[scopeKey]?.[String(idx)];
              const answered = typeof chosen === "number";
              const ok = answered && chosen === v.answer_index;
              return (
                <div key={idx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                  <div className="text-[11px] text-[var(--db-jp-ink)]">第 {idx + 1} 题 · {v.target_word}</div>
                  <div className="mt-1 text-base font-medium leading-relaxed">{v.sentence_jp}</div>
                  <div className="mt-3 grid gap-2 sm:grid-cols-2">
                    {v.options.map((opt, oi) => {
                      let cls = "border-[var(--db-line)] bg-[var(--db-surface)] hover:border-[var(--db-jp)]";
                      if (answered) {
                        if (oi === v.answer_index) cls = "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]";
                        else if (chosen === oi) cls = "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]";
                      }
                      return (
                        <button
                          key={oi}
                          type="button"
                          disabled={answered}
                          onClick={() =>
                            recordQuizAnswer(scopeKey, idx, oi, oi === v.answer_index, {
                              id: `jp-v-${date}-${idx}`,
                              kind: "japanese",
                              source_date: date,
                              prompt: v.sentence_jp,
                              reference: v.options[v.answer_index] ?? "",
                              hint_note: v.explanation_cn,
                              sub_kind: "jp_vocab",
                              card_payload: { type: "mcq", options: v.options, answer: v.options[v.answer_index] ?? "" },
                            })
                          }
                          className={`rounded-lg border px-3 py-2 text-left text-sm transition ${cls}`}
                        >
                          <span className="mr-2 font-mono text-xs">{String.fromCharCode(65 + oi)}</span>
                          {opt}
                        </button>
                      );
                    })}
                  </div>
                  {answered && (
                    <div className="mt-3 rounded-lg bg-[var(--db-surface-2)]/70 p-2.5 text-xs">
                      <span className={`font-semibold ${ok ? "text-[var(--db-ok)]" : "text-[var(--db-err)]"}`}>
                        {ok ? "正确！" : "已加入 FSRS 复习 · "}
                      </span>
                      <span>{v.explanation_cn}</span>
                    </div>
                  )}
                </div>
              );
            })}
          </section>

          {jp.reading?.body_jp && (
            <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-[11px] font-medium text-[var(--db-jp-ink)]">{jp.reading.scene_cn || "短文読解"}</div>
                  <h3 className="text-base font-semibold">{jp.reading.title}</h3>
                </div>
                <button
                  type="button"
                  onClick={() => setShowRuby((v) => !v)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                    showRuby
                      ? "border-[var(--db-jp)] bg-[var(--db-jp-soft)] text-[var(--db-jp-ink)]"
                      : "border-[var(--db-line-strong)] bg-[var(--db-surface)] text-[var(--db-ink-muted)]"
                  }`}
                >
                  假名注音：{showRuby ? "开" : "关"}
                </button>
              </div>
              <div className="jp-reading-passage mt-4 rounded-xl bg-[var(--db-surface-2)]/50 p-4 text-[15px] leading-loose">
                <RubyText segments={jp.reading.segments} fallback={jp.reading.body_jp} showRuby={showRuby} />
              </div>
              <div className="mt-4 space-y-3">
                {(jp.reading.questions ?? []).map((q, qi) => {
                  const sk = `jp-read-${date}`;
                  const chosen = store.quizAnswers[sk]?.[String(qi)];
                  const answered = typeof chosen === "number";
                  return (
                    <div key={qi} className="rounded-xl border border-[var(--db-line)] p-3.5">
                      <div className="text-sm font-medium">{qi + 1}. {q.question}</div>
                      <div className="mt-2 space-y-1.5">
                        {q.options.map((opt, oi) => (
                          <button
                            key={oi}
                            type="button"
                            disabled={answered}
                            onClick={() => {
                              recordQuizAnswer(sk, qi, oi, oi === q.answer_index);
                              const nextDone = Object.keys({ ...(store.quizAnswers[sk] ?? {}), [String(qi)]: oi }).length;
                              if (nextDone >= (jp.reading?.questions?.length ?? 0)) toggleTask("jp_read", true);
                            }}
                            className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                              answered && oi === q.answer_index
                                ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                                : answered && chosen === oi
                                  ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                                  : "border-[var(--db-line)] hover:border-[var(--db-jp)]"
                            }`}
                          >
                            {String.fromCharCode(65 + oi)}. {opt}
                          </button>
                        ))}
                      </div>
                      {answered && (
                        <p className="mt-2 text-xs text-[var(--db-ink-muted)]">{q.explanation_cn}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}
        </div>
      )}

      {/* 2. GRAMMAR: JLPT STAR BUILDER & PARTICLE CLOZE */}
      {activeSub === "grammar" && mods.grammar_builder && (
        <div className="space-y-6">
          <section className="space-y-3">
            <h2 className="text-base font-semibold">JLPT 拼句排序（___ ___ ★ ___）</h2>
            {(jp.builder ?? []).map((item, idx) => {
              const picked = builderPick[idx] ?? [];
              const remaining = item.chunks.filter((c) => !picked.includes(c));
              const res = builderRes[idx];
              return (
                <div key={idx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                  <div className="text-sm font-medium">{item.cn_prompt}</div>
                  <div className="mt-3 flex flex-wrap items-center gap-1.5 rounded-lg border border-dashed border-[var(--db-line-strong)] bg-[var(--db-surface-2)]/50 p-2.5 text-sm">
                    <span>{item.prefix_jp}</span>
                    {item.chunks.map((_, slotIdx) => {
                      const val = picked[slotIdx];
                      const isStar = slotIdx === item.star_index;
                      return (
                        <button
                          key={slotIdx}
                          type="button"
                          onClick={() => val && setBuilderPick((p) => ({ ...p, [idx]: (p[idx] ?? []).filter((x) => x !== val) }))}
                          className={`min-w-[64px] rounded-md border px-2 py-1 text-xs font-medium ${
                            val
                              ? "border-[var(--db-jp)] bg-[var(--db-jp-soft)] text-[var(--db-jp-ink)]"
                              : isStar
                                ? "border-[var(--db-warn)] bg-[var(--db-warn-soft)] text-[var(--db-warn)]"
                                : "border-[var(--db-line-strong)] bg-[var(--db-surface)] text-[var(--db-ink-muted)]"
                          }`}
                        >
                          {val || (isStar ? "★" : "___")}
                        </button>
                      );
                    })}
                    <span>{item.suffix_jp}</span>
                  </div>
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {remaining.map((chunk, ci) => (
                      <button
                        key={ci}
                        type="button"
                        onClick={() => setBuilderPick((p) => ({ ...p, [idx]: [...(p[idx] ?? []), chunk] }))}
                        className="rounded-md border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1 text-xs hover:border-[var(--db-jp)]"
                      >
                        {chunk}
                      </button>
                    ))}
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const exact = picked.join("") === item.chunks.join("");
                        const inAlt = (item.accepted_orders ?? []).some((ord) => ord.join("") === picked.join(""));
                        const ok = exact || inAlt;
                        setBuilderRes((p) => ({
                          ...p,
                          [idx]: {
                            ok,
                            text: ok ? `正确！${item.grammar_tip_cn ?? ""}` : `参考顺序：${item.chunks.join(" ")} · ${item.grammar_tip_cn ?? ""}`,
                          },
                        }));
                        markBuilderDone("jp", String(idx), ok, !ok ? {
                          id: `jp-bld-${date}-${idx}`,
                          kind: "japanese",
                          source_date: date,
                          prompt: item.cn_prompt,
                          reference: `${item.prefix_jp}${item.chunks.join("")}${item.suffix_jp}`,
                          hint_note: item.grammar_tip_cn,
                          sub_kind: "jp_builder",
                        } : undefined);
                        toggleTask("jp_grammar", true);
                      }}
                      className="rounded-lg bg-[var(--db-jp)] px-3 py-1 text-xs font-medium text-white"
                    >
                      核对顺序
                    </button>
                    <button
                      type="button"
                      onClick={() => setBuilderPick((p) => ({ ...p, [idx]: [] }))}
                      className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line)] px-2.5 py-1 text-xs text-[var(--db-ink-muted)]"
                    >
                      <RotateCcw className="h-3 w-3" />
                      重置
                    </button>
                    {res && (
                      <span className={`text-xs font-medium ${res.ok ? "text-[var(--db-ok)]" : "text-[var(--db-err)]"}`}>
                        {res.text}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </section>

          <section className="space-y-3">
            <h2 className="text-base font-semibold">助词填空</h2>
            {(jp.particle_cloze ?? []).map((item, idx) => {
              const checked = Boolean(clozeChecked[idx]);
              return (
                <div key={idx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                  <div className="text-xs text-[var(--db-ink-muted)]">{item.cn_prompt}</div>
                  <div className="mt-1 text-base font-medium">{item.template_jp}</div>
                  <div className="mt-3 space-y-2">
                    {item.blanks.map((b, bi) => {
                      const key = `${idx}-${bi}`;
                      const picked = clozePick[key];
                      return (
                        <div key={bi} className="flex flex-wrap items-center gap-2">
                          <span className="text-xs text-[var(--db-ink-muted)]">空 {bi + 1}：</span>
                          {b.options.map((opt) => (
                            <button
                              key={opt}
                              type="button"
                              onClick={() => setClozePick((p) => ({ ...p, [key]: opt }))}
                              className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                                checked && opt === b.answer
                                  ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                                  : checked && picked === opt && opt !== b.answer
                                    ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                                    : picked === opt
                                      ? "border-[var(--db-jp)] bg-[var(--db-jp-soft)] text-[var(--db-jp-ink)]"
                                      : "border-[var(--db-line)] bg-[var(--db-surface)]"
                              }`}
                            >
                              {opt}
                            </button>
                          ))}
                          {checked && b.image_tip_cn && (
                            <span className="text-[11px] text-[var(--db-ink-muted)]">{b.image_tip_cn}</span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setClozeChecked((p) => ({ ...p, [idx]: true }));
                      const allOk = item.blanks.every((b, bi) => clozePick[`${idx}-${bi}`] === b.answer);
                      markClozeDone(String(idx), allOk, !allOk ? {
                        id: `jp-cz-${date}-${idx}`,
                        kind: "japanese",
                        source_date: date,
                        prompt: `${item.cn_prompt} (${item.template_jp})`,
                        reference: item.blanks.map((b) => b.answer).join(" / "),
                        sub_kind: "jp_cloze",
                      } : undefined);
                    }}
                    className="mt-3 rounded-lg bg-[var(--db-jp)] px-3 py-1 text-xs font-medium text-white"
                  >
                    检查助词
                  </button>
                </div>
              );
            })}
          </section>
        </div>
      )}

      {/* 3. CONJUGATION REFLEX DRILL & TRANSLATION */}
      {activeSub === "output" && mods.drill_translation && (
        <div className="space-y-6">
          {activeVerb && (
            <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold">动词变形反射训练</h2>
                <span className="rounded-full bg-[var(--db-jp-soft)] px-2.5 py-0.5 font-mono text-xs font-semibold text-[var(--db-jp-ink)]">
                  连对 {drillStreak} 题
                </span>
              </div>
              <div className="mt-4 rounded-xl bg-[var(--db-surface-2)]/60 p-4">
                <div className="text-xs text-[var(--db-ink-muted)]">
                  请写出下列动词的 <strong>{activeForm.label}</strong>（{activeVerb.cn} · {activeVerb.grp}类）
                </div>
                <div className="mt-1 text-2xl font-semibold">{activeVerb.dict}</div>
                <div className="mt-4 grid gap-2 sm:grid-cols-2">
                  {drillOptions.map((opt) => {
                    const answered = drillChoice !== null;
                    const isRight = opt === drillAnswer;
                    const isSelected = opt === drillChoice;
                    return (
                      <button
                        key={opt}
                        type="button"
                        disabled={answered}
                        onClick={() => {
                          setDrillChoice(opt);
                          if (isRight) {
                            setDrillStreak((s) => s + 1);
                          } else {
                            setDrillStreak(0);
                            addReviewCard({
                              id: `jp-drill-${activeVerb.dict}-${activeForm.key}`,
                              kind: "japanese",
                              source_date: date,
                              prompt: `${activeVerb.dict}（${activeVerb.cn}）→ ${activeForm.label}`,
                              reference: drillAnswer,
                              sub_kind: "jp_drill",
                            });
                          }
                        }}
                        className={`rounded-lg border px-3 py-2.5 text-sm font-medium transition ${
                          answered && isRight
                            ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                            : answered && isSelected
                              ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                              : "border-[var(--db-line)] bg-[var(--db-surface)] hover:border-[var(--db-jp)]"
                        }`}
                      >
                        {opt}
                      </button>
                    );
                  })}
                </div>
                {drillChoice !== null && (
                  <div className="mt-3 flex items-center justify-between">
                    <span className={`inline-flex items-center gap-1 text-xs font-semibold ${drillChoice === drillAnswer ? "text-[var(--db-ok)]" : "text-[var(--db-err)]"}`}>
                      {drillChoice === drillAnswer ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
                      {drillChoice === drillAnswer ? "反应漂亮！" : `正确变形：${drillAnswer}（已加入复习）`}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setDrillIdx((i) => i + 1);
                        setDrillChoice(null);
                      }}
                      className="rounded-lg bg-[var(--db-ink)] px-3 py-1 text-xs font-medium text-[var(--db-bg)]"
                    >
                      下一题 →
                    </button>
                  </div>
                )}
              </div>
            </section>
          )}

          <section className="space-y-3">
            <h2 className="text-base font-semibold">每日 2 句场景造句（中译日）</h2>
            {(jp.translation ?? []).map((item, idx) => {
              const draft = store.drafts[`jp-tr-${date}-${idx}`] ?? "";
              const done = Boolean(store.transDone[date]?.[String(idx)]);
              const g = transGrade[idx];
              return (
                <div key={idx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                  <div className="text-sm font-medium">{idx + 1}. {item.cn_prompt}</div>
                  {item.hints?.length ? (
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {item.hints.map((h, hi) => (
                        <span key={hi} className="rounded bg-[var(--db-surface-2)] px-2 py-0.5 text-[11px] text-[var(--db-ink-muted)]">
                          {h}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  <textarea
                    value={draft}
                    onChange={(e) => setDraft(`jp-tr-${date}-${idx}`, e.target.value)}
                    rows={2}
                    placeholder="输入日语造句..."
                    className="mt-3 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] p-2.5 text-sm"
                  />
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        const res = await gradeWriting(
                          { mode: "jp", prompt: item.cn_prompt, answer: draft, reference: item.polite_jp, level: effectiveConfig.tracks.japanese.preset, week: effectiveConfig.tracks.japanese.week },
                          isDemo,
                        );
                        setTransGrade((p) => ({ ...p, [idx]: res }));
                        markTransDone(String(idx), true);
                        toggleTask("jp_output", true);
                      }}
                      className="inline-flex items-center gap-1 rounded-lg bg-[var(--db-jp)] px-3 py-1.5 text-xs font-medium text-white"
                    >
                      <Sparkles className="h-3 w-3" />
                      提交 / 看参考
                    </button>
                    {done && <span className="text-xs font-medium text-[var(--db-ok)]">已打卡 ✓</span>}
                  </div>
                  {(done || g) && (
                    <div className="mt-3 space-y-1 rounded-lg bg-[var(--db-jp-soft)]/60 p-3 text-xs">
                      {g && !g.available && <p className="text-[var(--db-ink-muted)]">{g.message}</p>}
                      <div><strong>礼貌体：</strong>{item.polite_jp}</div>
                      {item.casual_jp && <div><strong>简体：</strong>{item.casual_jp}</div>}
                      {item.particle_breakdown_cn && <div className="text-[var(--db-ink-muted)]">{item.particle_breakdown_cn}</div>}
                      <ShadowRecorder referenceText={item.polite_jp} originalAudioSrc={item.audio_path} mode="jp_shadowing" isDemo={isDemo} />
                    </div>
                  )}
                </div>
              );
            })}
          </section>
        </div>
      )}

      {/* 4. LISTENING & PHONETICS */}
      {activeSub === "listening" && mods.listening_phonetics && (
        <div className="space-y-6">
          {jp.dialogue?.lines?.length ? (
            <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold">盲听对话：{jp.dialogue.title}</h2>
                  <p className="text-xs text-[var(--db-ink-muted)]">{jp.dialogue.scene_cn}</p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setShowDlgScript((v) => !v)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line-strong)] px-2.5 py-1.5 text-xs font-medium"
                  >
                    {showDlgScript ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    {showDlgScript ? "隐藏台词" : "查看台词"}
                  </button>
                </div>
              </div>
              <div className="mt-3">
                <AudioBar src={jp.dialogue.audio_path} label="盲听完整对话" />
              </div>
              {showDlgScript && (
                <div className="mt-4 space-y-2.5 rounded-xl bg-[var(--db-surface-2)]/50 p-4 text-sm">
                  {jp.dialogue.lines.map((ln, i) => (
                    <div key={i} className="rounded-lg border border-[var(--db-line)] bg-[var(--db-surface)] p-3">
                      <div className="flex items-start gap-2">
                        <span className="font-mono text-xs font-semibold text-[var(--db-jp-ink)]">{ln.speaker}:</span>
                        <div className="flex-1">
                          <div>{ln.jp_plain}</div>
                          {ln.cn && <div className="mt-0.5 text-xs text-[var(--db-ink-muted)]">{ln.cn}</div>}
                        </div>
                      </div>
                      <ShadowRecorder referenceText={ln.jp_plain} originalAudioSrc={ln.audio_path} mode="jp_shadowing" isDemo={isDemo} />
                    </div>
                  ))}
                </div>
              )}
              <div className="mt-4 space-y-2">
                {(jp.dialogue.questions ?? []).map((q, qi) => {
                  const sk = `jp-dlg-${date}`;
                  const chosen = store.quizAnswers[sk]?.[String(qi)];
                  const answered = typeof chosen === "number";
                  return (
                    <div key={qi} className="rounded-xl border border-[var(--db-line)] p-3.5">
                      <div className="text-sm font-medium">{qi + 1}. {q.question}</div>
                      <div className="mt-2 space-y-1.5">
                        {q.options.map((opt, oi) => (
                          <button
                            key={oi}
                            type="button"
                            disabled={answered}
                            onClick={() => {
                              recordQuizAnswer(sk, qi, oi, oi === q.answer_index);
                              const nextDone = Object.keys({ ...(store.quizAnswers[sk] ?? {}), [String(qi)]: oi }).length;
                              if (nextDone >= (jp.dialogue?.questions?.length ?? 0)) toggleTask("jp_listen", true);
                            }}
                            className={`w-full rounded-lg border px-3 py-2 text-left text-xs ${
                              answered && oi === q.answer_index
                                ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                                : answered && chosen === oi
                                  ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                                  : "border-[var(--db-line)]"
                            }`}
                          >
                            {String.fromCharCode(65 + oi)}. {opt}
                          </button>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}

          {jp.quick_response?.length ? (
            <section className="space-y-3">
              <h2 className="text-base font-semibold">即时应答听解（Quick Response）</h2>
              {jp.quick_response.map((qr, idx) => {
                const sk = `jp-qr-${date}`;
                const chosen = store.quizAnswers[sk]?.[String(idx)];
                const answered = typeof chosen === "number";
                return (
                  <div key={idx} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-medium text-[var(--db-jp-ink)]">应答题 {idx + 1}</span>
                      <span className="text-[11px] text-[var(--db-ink-muted)]">盲听后选择最自然的回应</span>
                    </div>
                    <div className="mt-2">
                      <AudioBar src={qr.audio_path} label={`题干音频 ${idx + 1}`} compact />
                    </div>
                    <div className="mt-3 space-y-1.5">
                      {qr.options.map((opt, oi) => (
                        <button
                          key={oi}
                          type="button"
                          disabled={answered}
                          onClick={() => {
                            recordQuizAnswer(sk, idx, oi, oi === qr.answer_index, {
                              id: `jp-qr-${date}-${idx}`,
                              kind: "japanese",
                              source_date: date,
                              prompt: qr.prompt_jp,
                              reference: qr.options[qr.answer_index] ?? "",
                              hint_note: qr.explanation_cn,
                              sub_kind: "jp_quote",
                              card_payload: { type: "mcq", options: qr.options, answer: qr.options[qr.answer_index] ?? "" },
                            });
                            const nextDone = Object.keys({ ...(store.quizAnswers[sk] ?? {}), [String(idx)]: oi }).length;
                            if (nextDone >= (jp.quick_response?.length ?? 0)) toggleTask("jp_listen", true);
                          }}
                          className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                            answered && oi === qr.answer_index
                              ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                              : answered && chosen === oi
                                ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                                : "border-[var(--db-line)] hover:border-[var(--db-jp)]"
                          }`}
                        >
                          {String.fromCharCode(65 + oi)}. {opt}
                        </button>
                      ))}
                    </div>
                    {answered && (
                      <div className="mt-2.5 space-y-1 rounded-lg bg-[var(--db-surface-2)]/70 p-2.5 text-xs">
                        <div><strong>原句：</strong>{qr.prompt_jp}{qr.prompt_cn ? `（${qr.prompt_cn}）` : ""}</div>
                        {qr.explanation_cn && <div className="text-[var(--db-ink-muted)]">{qr.explanation_cn}</div>}
                      </div>
                    )}
                  </div>
                );
              })}
            </section>
          ) : null}

          {jp.phonetics?.length ? (
            <section className="space-y-3">
              <h2 className="text-base font-semibold">长促音辨音特训</h2>
              <div className="grid gap-3 sm:grid-cols-3">
                {jp.phonetics.map((ph, i) => {
                  const picked = phonPick[i];
                  return (
                    <div key={i} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-4">
                      <span className="rounded bg-[var(--db-jp-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--db-jp-ink)]">
                        {ph.pair_type}
                      </span>
                      <div className="mt-2">
                        <AudioBar src={ph.sample_audio_path || ph.target_audio_path || ph.audio_path} compact />
                      </div>
                      <div className="mt-3 grid grid-cols-2 gap-1.5">
                        {[ph.target_word, ph.distractor_word].map((w) => (
                          <button
                            key={w}
                            type="button"
                            onClick={() => setPhonPick((p) => ({ ...p, [i]: w }))}
                            className={`rounded-lg border px-2 py-1.5 text-xs font-medium ${
                              picked
                                ? w === (ph.sample_word || ph.target_word)
                                  ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]"
                                  : picked === w
                                    ? "border-[var(--db-err)] bg-[var(--db-err-soft)] text-[var(--db-err)]"
                                    : "border-[var(--db-line)] opacity-60"
                                : "border-[var(--db-line)] hover:border-[var(--db-jp)]"
                            }`}
                          >
                            {w}
                          </button>
                        ))}
                      </div>
                      {picked && ph.tip_cn && <p className="mt-2 text-[11px] text-[var(--db-ink-muted)]">{ph.tip_cn}</p>}
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}
        </div>
      )}
    </div>
  );
}
