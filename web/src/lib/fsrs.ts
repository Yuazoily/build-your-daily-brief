import type { ReviewCard } from "../types/brief";

/**
 * Pure TypeScript FSRS-5 scheduler matching functions/_lib/sync_merge.js weights.
 */
export const FSRS_W = [
  0.40255, 1.18385, 3.173, 15.69105,
  7.1949, 0.5345, 1.4604, 0.0046,
  1.54575, 0.1192, 1.01925, 1.9395,
  0.11, 0.29605, 2.2698, 0.2315,
  2.9898, 0.51655, 0.6621,
] as const;

const FSRS_FACTOR = 19 / 81;
const FSRS_DECAY = -0.5;
const FSRS_MAX_INTERVAL = 365;
const DAY_MS = 86_400_000;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export type FsrsRating = 1 | 2 | 3 | 4;

export interface FsrsPreviewItem {
  rating: FsrsRating;
  fsrs_stability: number;
  fsrs_difficulty: number;
  interval_days: number;
  next_review_date: string;
}

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

function round2(v: number): number {
  return Math.round(v * 100) / 100;
}

function parseIsoMs(iso: string): number | null {
  if (!ISO_DATE_RE.test(iso)) return null;
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

export function shiftIsoDate(isoDate: string, deltaDays: number): string {
  const base = parseIsoMs(isoDate);
  if (base === null) return isoDate;
  return new Date(base + Math.round(deltaDays) * DAY_MS).toISOString().slice(0, 10);
}

export function daysBetweenIsoDates(fromDate: string, toDate: string): number {
  const a = parseIsoMs(fromDate);
  const b = parseIsoMs(toDate);
  if (a === null || b === null) return 0;
  return Math.round((b - a) / DAY_MS);
}

function initialDifficulty(rating: FsrsRating): number {
  return clamp(FSRS_W[4] - Math.exp(FSRS_W[5] * (rating - 1)) + 1, 1.0, 10.0);
}

export function previewFsrsIntervals(card: ReviewCard, todayIso: string): Record<FsrsRating, FsrsPreviewItem> {
  const isNew = card.fsrs_reps <= 0 && card.fsrs_stability <= 0;
  const d0Easy = initialDifficulty(4);
  const raw = {} as Record<FsrsRating, { s: number; d: number }>;

  for (const g of [1, 2, 3, 4] as const) {
    let nextS: number;
    let nextD: number;
    if (isNew) {
      nextS = clamp(FSRS_W[g - 1], 0.1, 3650);
      nextD = initialDifficulty(g);
    } else {
      const baseDate = card.last_review_date || card.completed_date || todayIso;
      const elapsed = Math.max(0, daysBetweenIsoDates(baseDate, todayIso));
      const stab = clamp(card.fsrs_stability || 1.0, 0.1, 3650);
      const diff = clamp(card.fsrs_difficulty || 5.0, 1.0, 10.0);
      const retrievability = Math.pow(1 + FSRS_FACTOR * (elapsed / stab), FSRS_DECAY);
      const deltaD = -FSRS_W[6] * (g - 3);
      const dPrime = diff + deltaD * ((10 - diff) / 9);
      nextD = clamp(FSRS_W[7] * d0Easy + (1 - FSRS_W[7]) * dPrime, 1.0, 10.0);

      if (g === 1) {
        const sForget =
          FSRS_W[11] *
          Math.pow(diff, -FSRS_W[12]) *
          (Math.pow(stab + 1, FSRS_W[13]) - 1) *
          Math.exp(FSRS_W[14] * (1 - retrievability));
        nextS = clamp(Math.min(stab, sForget), 0.1, 3650);
      } else if (elapsed === 0) {
        nextS = clamp(stab * Math.exp(FSRS_W[17] * (g - 3 + FSRS_W[18])), 0.1, 3650);
      } else {
        const modifier = g === 2 ? FSRS_W[15] : g === 4 ? FSRS_W[16] : 1;
        const growth =
          Math.exp(FSRS_W[8]) *
          (11 - diff) *
          Math.pow(stab, -FSRS_W[9]) *
          (Math.exp(FSRS_W[10] * (1 - retrievability)) - 1) *
          modifier;
        nextS = clamp(stab * (1 + Math.max(0, growth)), 0.1, 3650);
      }
    }
    raw[g] = { s: round2(nextS), d: round2(nextD) };
  }

  const hardDays = clamp(Math.round(raw[2].s), 1, FSRS_MAX_INTERVAL);
  const goodDays = clamp(Math.max(Math.round(raw[3].s), hardDays), 1, FSRS_MAX_INTERVAL);
  const easyDays = clamp(Math.max(Math.round(raw[4].s), goodDays), 1, FSRS_MAX_INTERVAL);
  const daysMap: Record<FsrsRating, number> = { 1: 1, 2: hardDays, 3: goodDays, 4: easyDays };

  return {
    1: { rating: 1, fsrs_stability: raw[1].s, fsrs_difficulty: raw[1].d, interval_days: daysMap[1], next_review_date: shiftIsoDate(todayIso, daysMap[1]) },
    2: { rating: 2, fsrs_stability: raw[2].s, fsrs_difficulty: raw[2].d, interval_days: daysMap[2], next_review_date: shiftIsoDate(todayIso, daysMap[2]) },
    3: { rating: 3, fsrs_stability: raw[3].s, fsrs_difficulty: raw[3].d, interval_days: daysMap[3], next_review_date: shiftIsoDate(todayIso, daysMap[3]) },
    4: { rating: 4, fsrs_stability: raw[4].s, fsrs_difficulty: raw[4].d, interval_days: daysMap[4], next_review_date: shiftIsoDate(todayIso, daysMap[4]) },
  };
}

export function scheduleFsrsCard(card: ReviewCard, rating: FsrsRating, todayIso: string): ReviewCard {
  const preview = previewFsrsIntervals(card, todayIso)[rating];
  const nowIso = new Date().toISOString();
  return {
    ...card,
    fsrs_stability: preview.fsrs_stability,
    fsrs_difficulty: preview.fsrs_difficulty,
    fsrs_reps: card.fsrs_reps + 1,
    fsrs_lapses: rating === 1 ? card.fsrs_lapses + 1 : card.fsrs_lapses,
    last_review_date: todayIso,
    interval_days: preview.interval_days,
    next_review_date: preview.next_review_date,
    passed_count: rating >= 2 ? card.passed_count + 1 : card.passed_count,
    updated_at: nowIso,
  };
}

export function createReviewCard(input: {
  id: string;
  kind: ReviewCard["kind"];
  source_date: string;
  prompt: string;
  reference: string;
  reference_kana?: string;
  hint_note?: string;
  sub_kind?: string;
  card_payload?: ReviewCard["card_payload"];
}): ReviewCard {
  const nowIso = new Date().toISOString();
  return {
    id: input.id,
    kind: input.kind,
    source_date: input.source_date,
    prompt: input.prompt,
    reference: input.reference,
    reference_kana: input.reference_kana,
    hint_note: input.hint_note,
    completed_date: input.source_date,
    next_review_date: input.source_date,
    interval_days: 1,
    passed_count: 0,
    archived: false,
    sub_kind: input.sub_kind,
    card_payload: input.card_payload,
    fsrs_stability: 0,
    fsrs_difficulty: 0,
    fsrs_reps: 0,
    fsrs_lapses: 0,
    last_review_date: "",
    updated_at: nowIso,
  };
}

function escapeTsv(value: string): string {
  return String(value || "")
    .replace(/\r?\n/g, "<br>")
    .replace(/\t/g, " ");
}

export function buildAnkiTsv(cards: ReviewCard[]): { tsv: string; count: number } {
  const active = cards.filter((c) => !c.archived && c.prompt && c.reference);
  if (!active.length) return { tsv: "", count: 0 };
  const rows = active.map((c) => {
    const back = [
      c.reference,
      c.reference_kana ? `(${c.reference_kana})` : "",
      c.hint_note ? `<br><small>${c.hint_note}</small>` : "",
    ]
      .filter(Boolean)
      .join(" ");
    const tags = `daily-brief ${c.kind}${c.sub_kind ? ` ${c.sub_kind}` : ""}`;
    return `${escapeTsv(c.prompt)}\t${escapeTsv(back)}\t${escapeTsv(tags)}`;
  });
  return { tsv: rows.join("\n"), count: rows.length };
}
