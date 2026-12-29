import { compareReviewCards, mergeDailyProgress, parseTs } from "../_lib/sync_merge.js";
import {
  checkSiteAccessToken,
  isAllowedOrigin,
  isPlainObject,
  jsonResponse,
  readJsonWithLimit,
} from "../_lib/security.js";

const USER_ID = "owner";
const MAX_JSON_BODY_BYTES = 256 * 1024;
const BULK_BATCH_SIZE = 50;
const DAILY_KINDS = [
  "tasks",
  "quiz",
  "blanks",
  "phon",
  "bugs",
  "warmup",
  "drafts",
  "cw",
  "en_builder",
  "jp_builder",
  "jp_cloze",
  "jp_drill",
  "en_metrics",
  "jp_metrics",
  "trans_done",
];
const NEWS_STATE_DATE = "0000-00-00";
const NEWS_STATE_KIND = "news_state";
const EN_METRICS_META_KIND = "en_metrics_meta";
const ALLOWED_DAILY_KINDS = new Set([...DAILY_KINDS, NEWS_STATE_KIND, EN_METRICS_META_KIND]);

const SCHEMA_STATEMENTS = [
  `CREATE TABLE IF NOT EXISTS daily_progress (
    user_id TEXT NOT NULL DEFAULT 'owner',
    study_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, study_date, kind)
  )`,
  `CREATE TABLE IF NOT EXISTS streak_dates (
    user_id TEXT NOT NULL DEFAULT 'owner',
    study_date TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, study_date)
  )`,
  `CREATE TABLE IF NOT EXISTS review_cards (
    user_id TEXT NOT NULL DEFAULT 'owner',
    id TEXT NOT NULL,
    kind TEXT NOT NULL,
    source_date TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    reference TEXT NOT NULL DEFAULT '',
    hint_note TEXT NOT NULL DEFAULT '',
    user_draft TEXT NOT NULL DEFAULT '',
    completed_date TEXT NOT NULL,
    next_review_date TEXT NOT NULL DEFAULT '',
    interval_days INTEGER NOT NULL DEFAULT 1,
    passed_count INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    japanese_week INTEGER NOT NULL DEFAULT 0,
    japanese_level TEXT NOT NULL DEFAULT '',
    writing_mode TEXT NOT NULL DEFAULT '',
    scenario_text TEXT NOT NULL DEFAULT '',
    card_type TEXT,
    sub_kind TEXT,
    reference_kana TEXT,
    card_payload TEXT,
    fsrs_stability REAL NOT NULL DEFAULT 0,
    fsrs_difficulty REAL NOT NULL DEFAULT 0,
    fsrs_reps INTEGER NOT NULL DEFAULT 0,
    fsrs_lapses INTEGER NOT NULL DEFAULT 0,
    last_review_date TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, id)
  )`,
  `CREATE INDEX IF NOT EXISTS idx_daily_progress_user_kind_date ON daily_progress (user_id, kind, study_date DESC)`,
  `CREATE INDEX IF NOT EXISTS idx_review_cards_due ON review_cards (user_id, archived, next_review_date)`,
  `CREATE INDEX IF NOT EXISTS idx_review_cards_completed ON review_cards (user_id, archived, completed_date, id)`,
];

const REVIEW_CARD_MIGRATIONS = [
  { col: "japanese_week", sql: "ALTER TABLE review_cards ADD COLUMN japanese_week INTEGER NOT NULL DEFAULT 0" },
  { col: "japanese_level", sql: "ALTER TABLE review_cards ADD COLUMN japanese_level TEXT NOT NULL DEFAULT ''" },
  { col: "writing_mode", sql: "ALTER TABLE review_cards ADD COLUMN writing_mode TEXT NOT NULL DEFAULT ''" },
  { col: "scenario_text", sql: "ALTER TABLE review_cards ADD COLUMN scenario_text TEXT NOT NULL DEFAULT ''" },
  { col: "fsrs_stability", sql: "ALTER TABLE review_cards ADD COLUMN fsrs_stability REAL NOT NULL DEFAULT 0" },
  { col: "fsrs_difficulty", sql: "ALTER TABLE review_cards ADD COLUMN fsrs_difficulty REAL NOT NULL DEFAULT 0" },
  { col: "fsrs_reps", sql: "ALTER TABLE review_cards ADD COLUMN fsrs_reps INTEGER NOT NULL DEFAULT 0" },
  { col: "fsrs_lapses", sql: "ALTER TABLE review_cards ADD COLUMN fsrs_lapses INTEGER NOT NULL DEFAULT 0" },
  { col: "last_review_date", sql: "ALTER TABLE review_cards ADD COLUMN last_review_date TEXT NOT NULL DEFAULT ''" },
  { col: "card_type", sql: "ALTER TABLE review_cards ADD COLUMN card_type TEXT" },
  { col: "sub_kind", sql: "ALTER TABLE review_cards ADD COLUMN sub_kind TEXT" },
  { col: "reference_kana", sql: "ALTER TABLE review_cards ADD COLUMN reference_kana TEXT" },
  { col: "card_payload", sql: "ALTER TABLE review_cards ADD COLUMN card_payload TEXT" },
];

// Ephemeral per-day practice rows safe to prune after retention window; never includes tasks, en_metrics, jp_metrics, or news_state.
const EPHEMERAL_DAILY_KINDS = [
  "quiz",
  "blanks",
  "phon",
  "bugs",
  "warmup",
  "drafts",
  "cw",
  "en_builder",
  "jp_builder",
  "jp_cloze",
  "jp_drill",
  "trans_done",
];
const EPHEMERAL_RETENTION_DAYS = 45;

let schemaReady = false;
let lastPruneDate = "";

function isValidDate(value) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value);
}

function shiftDateUtc(dateStr, deltaDays) {
  const [y, m, d] = String(dateStr).split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  const yy = dt.getUTCFullYear();
  const mm = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(dt.getUTCDate()).padStart(2, "0");
  return `${yy}-${mm}-${dd}`;
}

export async function pruneOldEphemeralProgress(db, referenceDate, retentionDays = EPHEMERAL_RETENTION_DAYS) {
  if (!db || !isValidDate(referenceDate)) return 0;
  const days = Math.max(7, Math.floor(Number(retentionDays) || EPHEMERAL_RETENTION_DAYS));
  const cutoffDate = shiftDateUtc(referenceDate, -days);
  const placeholders = EPHEMERAL_DAILY_KINDS.map(() => "?").join(", ");
  const res = await db
    .prepare(
      `DELETE FROM daily_progress
       WHERE user_id = ?
         AND study_date < ?
         AND study_date != ?
         AND kind IN (${placeholders})`
    )
    .bind(USER_ID, cutoffDate, NEWS_STATE_DATE, ...EPHEMERAL_DAILY_KINDS)
    .run();
  return Number(res?.meta?.changes ?? 0) || 0;
}

function safeParseObject(raw) {
  if (!raw || typeof raw !== "string") return {};
  try {
    const parsed = JSON.parse(raw);
    return isPlainObject(parsed) ? parsed : {};
  } catch (_) {
    return {};
  }
}

function serializeCardPayload(raw) {
  let obj = null;
  if (isPlainObject(raw)) {
    obj = raw;
  } else if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (isPlainObject(parsed)) obj = parsed;
    } catch (_) {
      return null;
    }
  }
  if (!obj) return null;
  try {
    const serialized = JSON.stringify(obj);
    return serialized.length <= 4000 ? serialized : null;
  } catch (_) {
    return null;
  }
}

function parseCardPayload(raw) {
  if (isPlainObject(raw)) return raw;
  if (typeof raw !== "string" || !raw.trim()) return null;
  try {
    const parsed = JSON.parse(raw);
    return isPlainObject(parsed) ? parsed : null;
  } catch (_) {
    return null;
  }
}

async function ensureSchema(db) {
  if (schemaReady) return;
  const stmts = SCHEMA_STATEMENTS.map((sql) => db.prepare(sql));
  await db.batch(stmts);
  let existingCols = null;
  try {
    const pragmaRes = await db.prepare("PRAGMA table_info(review_cards)").all();
    if (Array.isArray(pragmaRes?.results) && pragmaRes.results.length > 0) {
      existingCols = new Set(pragmaRes.results.map((r) => String(r?.name || "")));
    }
  } catch (_) {
    existingCols = null;
  }
  const pendingMigrations = existingCols
    ? REVIEW_CARD_MIGRATIONS.filter((m) => !existingCols.has(m.col))
    : REVIEW_CARD_MIGRATIONS;
  for (const mig of pendingMigrations) {
    try {
      await db.prepare(mig.sql).run();
    } catch (err) {
      const msg = `${err?.message || ""} ${err?.cause?.message || ""} ${String(err || "")}`.toLowerCase();
      if (!msg.includes("duplicate column") && !msg.includes("already exists")) {
        throw err;
      }
    }
  }
  schemaReady = true;
}

function emptyDailyMap() {
  const map = {};
  for (const kind of DAILY_KINDS) {
    map[kind] = {};
  }
  return map;
}

function nextMonotonicIso(prevTsRaw, baseIso) {
  const baseMs = Date.parse(baseIso);
  const prevMs = prevTsRaw ? Date.parse(prevTsRaw) : NaN;
  const fallbackMs = Number.isFinite(baseMs) ? baseMs : Date.now();
  const nextMs = Number.isFinite(prevMs) ? Math.max(Date.now(), fallbackMs, prevMs + 1) : fallbackMs;
  return new Date(nextMs).toISOString();
}

async function upsertDailyPatch(db, studyDate, kind, patch, nowIso) {
  const MAX_CAS_RETRIES = 3;
  for (let attempt = 0; attempt < MAX_CAS_RETRIES; attempt += 1) {
    const existingRow = await db
      .prepare(
        "SELECT payload, updated_at FROM daily_progress WHERE user_id = ? AND study_date = ? AND kind = ?"
      )
      .bind(USER_ID, studyDate, kind)
      .first();
    const merged = mergeDailyProgress(
      kind,
      safeParseObject(existingRow?.payload),
      patch
    );
    const serialized = JSON.stringify(merged);
    if (serialized.length > 24000) {
      throw new Error("每日进度数据超出单类大小限制（24KB）。");
    }
    const writeIso = nextMonotonicIso(existingRow?.updated_at, nowIso);
    if (existingRow) {
      const hasPrevTs = existingRow.updated_at !== null && existingRow.updated_at !== undefined;
      const updateSql = hasPrevTs
        ? "UPDATE daily_progress SET payload = ?, updated_at = ? WHERE user_id = ? AND study_date = ? AND kind = ? AND updated_at = ?"
        : "UPDATE daily_progress SET payload = ?, updated_at = ? WHERE user_id = ? AND study_date = ? AND kind = ? AND updated_at IS NULL";
      const stmt = db.prepare(updateSql);
      const res = hasPrevTs
        ? await stmt.bind(serialized, writeIso, USER_ID, studyDate, kind, existingRow.updated_at).run()
        : await stmt.bind(serialized, writeIso, USER_ID, studyDate, kind).run();
      if ((res?.meta?.changes ?? 1) > 0) {
        return merged;
      }
    } else {
      const res = await db
        .prepare(
          "INSERT OR IGNORE INTO daily_progress (user_id, study_date, kind, payload, updated_at) VALUES (?, ?, ?, ?, ?)"
        )
        .bind(USER_ID, studyDate, kind, serialized, writeIso)
        .run();
      if ((res?.meta?.changes ?? 1) > 0) {
        return merged;
      }
    }
  }

  const latestRow = await db
    .prepare(
      "SELECT payload, updated_at FROM daily_progress WHERE user_id = ? AND study_date = ? AND kind = ?"
    )
    .bind(USER_ID, studyDate, kind)
    .first();
  const finalMerged = mergeDailyProgress(
    kind,
    safeParseObject(latestRow?.payload),
    patch
  );
  const finalSerialized = JSON.stringify(finalMerged);
  if (finalSerialized.length > 24000) {
    throw new Error("每日进度数据超出单类大小限制（24KB）。");
  }
  const finalIso = nextMonotonicIso(latestRow?.updated_at, nowIso);
  await db
    .prepare(
      "INSERT OR REPLACE INTO daily_progress (user_id, study_date, kind, payload, updated_at) VALUES (?, ?, ?, ?, ?)"
    )
    .bind(USER_ID, studyDate, kind, finalSerialized, finalIso)
    .run();
  return finalMerged;
}

function prepareUpsertReviewCardStmt(db, card, nowIso) {
  const id = String(card?.id || "").trim().slice(0, 120);
  const completedDate = String(card?.completed_date || "").trim().slice(0, 20);
  if (!id || !completedDate) {
    throw new Error("review card 缺少必需字段 id 或 completed_date。");
  }
  const kind = card?.kind === "jp" ? "jp" : "en";
  const sourceDate = String(card?.source_date || completedDate).slice(0, 20);
  const prompt = String(card?.prompt || "").slice(0, 1000);
  const reference = String(card?.reference || "").slice(0, 1500);
  const hintNote = String(card?.hint_note || "").slice(0, 1500);
  const userDraft = String(card?.user_draft || "").slice(0, 2000);
  const nextReviewDate = String(card?.next_review_date || "").slice(0, 20);
  const intervalDays = Math.max(0, Number(card?.interval_days ?? 1) || 0);
  const passedCount = Math.max(0, Number(card?.passed_count ?? 0) || 0);
  const archived = card?.archived ? 1 : 0;
  const rawWeek = Number(card?.japanese_week ?? 0);
  const japaneseWeek = Number.isFinite(rawWeek) && rawWeek >= 1 && rawWeek <= 4 ? Math.floor(rawWeek) : 0;
  const japaneseLevel = String(card?.japanese_level || "").trim().slice(0, 32);
  const writingMode = String(card?.writing_mode || "").trim().slice(0, 32);
  const scenarioText = String(card?.scenario_text || "").slice(0, 2000);
  const rawCardType = String(card?.card_type || "").trim();
  const cardType = rawCardType === "atomic" || rawCardType === "writing" ? rawCardType : null;
  const rawSubKind = String(card?.sub_kind || "").trim().slice(0, 32);
  const subKind = rawSubKind || null;
  const referenceKana = String(card?.reference_kana || "").trim().slice(0, 1500) || null;
  const cardPayload = serializeCardPayload(card?.card_payload);
  const rawStab = Number(card?.fsrs_stability ?? 0);
  const fsrsStability = Number.isFinite(rawStab) && rawStab > 0 ? Math.min(3650, Math.round(rawStab * 100) / 100) : 0;
  const rawDiff = Number(card?.fsrs_difficulty ?? 0);
  const fsrsDifficulty = Number.isFinite(rawDiff) && rawDiff > 0 ? Math.min(10, Math.max(1, Math.round(rawDiff * 100) / 100)) : 0;
  const rawReps = Number(card?.fsrs_reps ?? 0);
  const fsrsReps = Number.isFinite(rawReps) && rawReps > 0 ? Math.floor(rawReps) : 0;
  const rawLapses = Number(card?.fsrs_lapses ?? 0);
  const fsrsLapses = Number.isFinite(rawLapses) && rawLapses > 0 ? Math.floor(rawLapses) : 0;
  const rawLastReview = String(card?.last_review_date || "").trim().slice(0, 20);
  const lastReviewDate = isValidDate(rawLastReview) ? rawLastReview : "";
  const incomingTs = parseTs(card?.updated_at);
  const updatedAtIso = incomingTs > 0 ? new Date(incomingTs).toISOString() : nowIso;

  return db
    .prepare(
      `INSERT OR REPLACE INTO review_cards (
        user_id, id, kind, source_date, prompt, reference, hint_note,
        user_draft, completed_date, next_review_date, interval_days,
        passed_count, archived, japanese_week, japanese_level, writing_mode, scenario_text,
        card_type, sub_kind, reference_kana, card_payload,
        fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    )
    .bind(
      USER_ID,
      id,
      kind,
      sourceDate,
      prompt,
      reference,
      hintNote,
      userDraft,
      completedDate,
      nextReviewDate,
      intervalDays,
      passedCount,
      archived,
      japaneseWeek,
      japaneseLevel,
      writingMode,
      scenarioText,
      cardType,
      subKind,
      referenceKana,
      cardPayload,
      fsrsStability,
      fsrsDifficulty,
      fsrsReps,
      fsrsLapses,
      lastReviewDate,
      updatedAtIso
    );
}

async function upsertReviewCard(db, card, nowIso) {
  const id = String(card?.id || "").trim().slice(0, 120);
  const completedDate = String(card?.completed_date || "").trim().slice(0, 20);
  if (!id || !completedDate) {
    throw new Error("review card 缺少必需字段 id 或 completed_date。");
  }
  const existing = await db
    .prepare(
      `SELECT id, kind, source_date, prompt, reference, hint_note, user_draft,
              completed_date, next_review_date, interval_days, passed_count, archived,
              japanese_week, japanese_level, writing_mode, scenario_text,
              card_type, sub_kind, reference_kana, card_payload,
              fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date, updated_at
       FROM review_cards
       WHERE user_id = ? AND id = ?`
    )
    .bind(USER_ID, id)
    .first();

  const incomingTs = parseTs(card?.updated_at);
  const incomingWithTs = incomingTs > 0 ? card : { ...card, updated_at: nowIso };
  if (existing && compareReviewCards(existing, incomingWithTs) < 0) {
    return formatReviewCardRow(existing);
  }
  await prepareUpsertReviewCardStmt(db, incomingWithTs, nowIso).run();
  return formatReviewCardRow({
    ...incomingWithTs,
    id,
    completed_date: completedDate,
    updated_at: incomingTs > 0 ? new Date(incomingTs).toISOString() : nowIso,
  });
}

async function runStatementsInBatches(db, stmts) {
  if (!stmts.length) return;
  if (typeof db.batch === "function") {
    for (let i = 0; i < stmts.length; i += BULK_BATCH_SIZE) {
      await db.batch(stmts.slice(i, i + BULK_BATCH_SIZE));
    }
    return;
  }
  for (const stmt of stmts) {
    await stmt.run();
  }
}

function formatReviewCardRow(row) {
  const out = {
    id: row.id,
    kind: row.kind,
    source_date: row.source_date,
    prompt: row.prompt,
    reference: row.reference,
    hint_note: row.hint_note,
    user_draft: row.user_draft,
    completed_date: row.completed_date,
    next_review_date: row.next_review_date,
    interval_days: Number(row.interval_days || 0),
    passed_count: Number(row.passed_count || 0),
    archived: Boolean(row.archived),
    fsrs_stability: Number(row.fsrs_stability || 0),
    fsrs_difficulty: Number(row.fsrs_difficulty || 0),
    fsrs_reps: Number(row.fsrs_reps || 0),
    fsrs_lapses: Number(row.fsrs_lapses || 0),
    last_review_date: String(row.last_review_date || ""),
  };
  if (row.updated_at) out.updated_at = String(row.updated_at);
  const jw = Number(row.japanese_week || 0);
  if (jw >= 1 && jw <= 4) out.japanese_week = jw;
  if (row.japanese_level) out.japanese_level = String(row.japanese_level);
  if (row.writing_mode) out.writing_mode = String(row.writing_mode);
  if (row.scenario_text) out.scenario_text = String(row.scenario_text);
  if (row.card_type === "atomic" || row.card_type === "writing") out.card_type = String(row.card_type);
  if (row.sub_kind) out.sub_kind = String(row.sub_kind);
  if (row.reference_kana) out.reference_kana = String(row.reference_kana);
  const parsedPayload = parseCardPayload(row.card_payload);
  if (parsedPayload) out.card_payload = parsedPayload;
  return out;
}

export async function onRequestGet(context) {
  const originCheck = isAllowedOrigin(context?.request, context?.env);
  if (!originCheck.ok) {
    return jsonResponse({ ok: false, error: "不允许的请求来源。" }, 403);
  }
  const authCheck = checkSiteAccessToken(context?.request, context?.env);
  if (!authCheck.ok) {
    return jsonResponse({ ok: false, error: "访问凭证无效或缺失。" }, 401);
  }

  const db = context.env?.DB;
  if (!db) {
    return jsonResponse(
      {
        ok: false,
        configured: false,
        error: "D1 数据库未绑定（请在 Cloudflare Pages Settings → Bindings 添加变量名 DB）。",
      },
      503
    );
  }

  const reqUrl = new URL(context.request.url);
  const dateParam = (reqUrl.searchParams.get("date") || "").trim();
  const date = isValidDate(dateParam) ? dateParam : "";
  const includeArchived = reqUrl.searchParams.get("include_archived") === "1";

  try {
    await ensureSchema(db);
    const serverToday = new Date().toISOString().slice(0, 10);
    if (lastPruneDate !== serverToday) {
      lastPruneDate = serverToday;
      const pruneTask = pruneOldEphemeralProgress(db, serverToday, EPHEMERAL_RETENTION_DAYS).catch(() => {});
      if (typeof context?.waitUntil === "function") {
        context.waitUntil(pruneTask);
      }
    }

    const daily = emptyDailyMap();
    const dailyPromise = date
      ? db
          .prepare(
            "SELECT kind, payload FROM daily_progress WHERE user_id = ? AND study_date = ?"
          )
          .bind(USER_ID, date)
          .all()
      : Promise.resolve(null);
    const streakPromise = db
      .prepare(
        "SELECT study_date FROM streak_dates WHERE user_id = ? ORDER BY study_date DESC LIMIT 400"
      )
      .bind(USER_ID)
      .all();
    const metricsPromise = db
      .prepare(
        "SELECT study_date, payload FROM daily_progress WHERE user_id = ? AND kind = 'en_metrics' ORDER BY study_date DESC LIMIT 14"
      )
      .bind(USER_ID)
      .all();
    const jpMetricsPromise = db
      .prepare(
        "SELECT study_date, payload FROM daily_progress WHERE user_id = ? AND kind = 'jp_metrics' ORDER BY study_date DESC LIMIT 30"
      )
      .bind(USER_ID)
      .all();
    const newsStatePromise = db
      .prepare(
        "SELECT payload FROM daily_progress WHERE user_id = ? AND study_date = ? AND kind = ?"
      )
      .bind(USER_ID, NEWS_STATE_DATE, NEWS_STATE_KIND)
      .first();
    const enMetricsMetaPromise = db
      .prepare(
        "SELECT payload FROM daily_progress WHERE user_id = ? AND study_date = ? AND kind = ?"
      )
      .bind(USER_ID, NEWS_STATE_DATE, EN_METRICS_META_KIND)
      .first();

    let history = [];
    let archivedTotal = 0;
    let hasMoreArchived = false;

    const formatRecentMetrics = (res) =>
      (res?.results || [])
        .filter((r) => isValidDate(r?.study_date))
        .map((r) => ({ date: r.study_date, metrics: safeParseObject(r.payload) }))
        .reverse();

    if (includeArchived) {
      const [dailyRes, streakRes, metricsRes, jpMetricsRes, newsStateRow, enMetricsMetaRow, cardsRes] = await Promise.all([
        dailyPromise,
        streakPromise,
        metricsPromise,
        jpMetricsPromise,
        newsStatePromise,
        enMetricsMetaPromise,
        db
          .prepare(
            `SELECT id, kind, source_date, prompt, reference, hint_note, user_draft,
                    completed_date, next_review_date, interval_days, passed_count, archived,
                    japanese_week, japanese_level, writing_mode, scenario_text,
                    card_type, sub_kind, reference_kana, card_payload,
                    fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date, updated_at
             FROM review_cards
             WHERE user_id = ?
             ORDER BY completed_date ASC, id ASC`
          )
          .bind(USER_ID)
          .all(),
      ]);
      for (const row of dailyRes?.results || []) {
        if (ALLOWED_DAILY_KINDS.has(row.kind)) {
          daily[row.kind] = safeParseObject(row.payload);
        }
      }
      const streakDates = (streakRes?.results || [])
        .map((r) => r.study_date)
        .filter(isValidDate)
        .reverse();
      history = (cardsRes?.results || []).map(formatReviewCardRow);
      archivedTotal = history.filter((item) => item.archived).length;
      hasMoreArchived = false;
      return jsonResponse({
        ok: true,
        configured: true,
        user_id: USER_ID,
        date,
        daily,
        streak_dates: streakDates,
        recent_en_metrics: formatRecentMetrics(metricsRes),
        recent_jp_metrics: formatRecentMetrics(jpMetricsRes),
        en_metrics_reset_at: String(safeParseObject(enMetricsMetaRow?.payload)?.reset_at || ""),
        news_state: safeParseObject(newsStateRow?.payload),
        history,
        archived_total: archivedTotal,
        has_more_archived: hasMoreArchived,
      });
    }

    const [dailyRes, streakRes, metricsRes, jpMetricsRes, newsStateRow, enMetricsMetaRow, activeRes, recentArchivedRes, countRow] = await Promise.all([
      dailyPromise,
      streakPromise,
      metricsPromise,
      jpMetricsPromise,
      newsStatePromise,
      enMetricsMetaPromise,
      db
        .prepare(
          `SELECT id, kind, source_date, prompt, reference, hint_note, user_draft,
                  completed_date, next_review_date, interval_days, passed_count, archived,
                  japanese_week, japanese_level, writing_mode, scenario_text,
                  card_type, sub_kind, reference_kana, card_payload,
                  fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date, updated_at
           FROM review_cards
           WHERE user_id = ? AND archived = 0
           ORDER BY completed_date ASC, id ASC`
        )
        .bind(USER_ID)
        .all(),
      db
        .prepare(
          `SELECT id, kind, source_date, prompt, reference, hint_note, user_draft,
                  completed_date, next_review_date, interval_days, passed_count, archived,
                  japanese_week, japanese_level, writing_mode, scenario_text,
                  card_type, sub_kind, reference_kana, card_payload,
                  fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date, updated_at
           FROM review_cards
           WHERE user_id = ? AND archived = 1
           ORDER BY completed_date DESC, id DESC
           LIMIT 30`
        )
        .bind(USER_ID)
        .all(),
      db
        .prepare(
          "SELECT COUNT(*) AS cnt FROM review_cards WHERE user_id = ? AND archived = 1"
        )
        .bind(USER_ID)
        .first(),
    ]);
    for (const row of dailyRes?.results || []) {
      if (ALLOWED_DAILY_KINDS.has(row.kind)) {
        daily[row.kind] = safeParseObject(row.payload);
      }
    }
    const streakDates = (streakRes?.results || [])
      .map((r) => r.study_date)
      .filter(isValidDate)
      .reverse();
    const activeCards = (activeRes?.results || []).map(formatReviewCardRow);
    const recentArchived = (recentArchivedRes?.results || []).map(formatReviewCardRow).reverse();
    archivedTotal = Number(countRow?.cnt ?? recentArchived.length) || 0;
    hasMoreArchived = archivedTotal > recentArchived.length;
    history = [...activeCards, ...recentArchived];

    return jsonResponse({
      ok: true,
      configured: true,
      user_id: USER_ID,
      date,
      daily,
      streak_dates: streakDates,
      recent_en_metrics: formatRecentMetrics(metricsRes),
      recent_jp_metrics: formatRecentMetrics(jpMetricsRes),
      en_metrics_reset_at: String(safeParseObject(enMetricsMetaRow?.payload)?.reset_at || ""),
      news_state: safeParseObject(newsStateRow?.payload),
      history,
      archived_total: archivedTotal,
      has_more_archived: hasMoreArchived,
    });
  } catch (err) {
    return jsonResponse(
      { ok: false, error: `D1 读取失败：${err?.message || "未知错误"}` },
      500
    );
  }
}

export async function onRequestPost(context) {
  const originCheck = isAllowedOrigin(context?.request, context?.env);
  if (!originCheck.ok) {
    return jsonResponse({ ok: false, error: "不允许的请求来源。" }, 403);
  }
  const authCheck = checkSiteAccessToken(context?.request, context?.env);
  if (!authCheck.ok) {
    return jsonResponse({ ok: false, error: "访问凭证无效或缺失。" }, 401);
  }

  const db = context.env?.DB;
  if (!db) {
    return jsonResponse(
      {
        ok: false,
        configured: false,
        error: "D1 数据库未绑定（请在 Cloudflare Pages Settings → Bindings 添加变量名 DB）。",
      },
      503
    );
  }

  const parsedBody = await readJsonWithLimit(context.request, MAX_JSON_BODY_BYTES);
  if (!parsedBody.ok) {
    return jsonResponse({ ok: false, error: parsedBody.error }, parsedBody.status);
  }
  const body = parsedBody.data;

  const action = String(body?.action || "").trim();
  const nowIso = new Date().toISOString();

  try {
    await ensureSchema(db);

    if (action === "daily_patch") {
      const date = String(body?.date || "").trim();
      const kind = String(body?.kind || "").trim();
      const patch = body?.patch;
      if (!isValidDate(date)) {
        return jsonResponse({ ok: false, error: "无效的日期格式（需 YYYY-MM-DD）。" }, 400);
      }
      if (!ALLOWED_DAILY_KINDS.has(kind)) {
        return jsonResponse({ ok: false, error: `不支持的 kind: ${kind}` }, 400);
      }
      if (!isPlainObject(patch)) {
        return jsonResponse({ ok: false, error: "patch 必须是 JSON 对象。" }, 400);
      }
      if (JSON.stringify(patch).length > 24000) {
        return jsonResponse({ ok: false, error: "patch 体积超出 24KB 限制。" }, 400);
      }
      const merged = await upsertDailyPatch(db, date, kind, patch, nowIso);
      return jsonResponse({ ok: true, kind, merged });
    }

    if (action === "reset_en_metrics") {
      await db
        .prepare("DELETE FROM daily_progress WHERE user_id = ? AND kind = 'en_metrics'")
        .bind(USER_ID)
        .run();
      await db
        .prepare(
          "INSERT OR REPLACE INTO daily_progress (user_id, study_date, kind, payload, updated_at) VALUES (?, ?, ?, ?, ?)"
        )
        .bind(USER_ID, NEWS_STATE_DATE, EN_METRICS_META_KIND, JSON.stringify({ reset_at: nowIso }), nowIso)
        .run();
      return jsonResponse({ ok: true, en_metrics_reset_at: nowIso });
    }

    if (action === "set_streak_date") {
      const date = String(body?.date || "").trim();
      if (!isValidDate(date)) {
        return jsonResponse({ ok: false, error: "无效的日期格式（需 YYYY-MM-DD）。" }, 400);
      }
      if (body?.completed) {
        await db
          .prepare(
            "INSERT OR REPLACE INTO streak_dates (user_id, study_date, completed_at) VALUES (?, ?, ?)"
          )
          .bind(USER_ID, date, nowIso)
          .run();
      } else {
        await db
          .prepare("DELETE FROM streak_dates WHERE user_id = ? AND study_date = ?")
          .bind(USER_ID, date)
          .run();
      }
      return jsonResponse({ ok: true });
    }

    if (action === "upsert_card") {
      if (!isPlainObject(body?.card)) {
        return jsonResponse({ ok: false, error: "card 必须是 JSON 对象。" }, 400);
      }
      const card = await upsertReviewCard(db, body.card, nowIso);
      return jsonResponse({ ok: true, card });
    }

    if (action === "bulk_import") {
      const batchStmts = [];
      const incomingDates = Array.isArray(body?.streak_dates) ? body.streak_dates : [];
      for (const dt of incomingDates) {
        if (isValidDate(dt)) {
          batchStmts.push(
            db
              .prepare(
                "INSERT OR IGNORE INTO streak_dates (user_id, study_date, completed_at) VALUES (?, ?, ?)"
              )
              .bind(USER_ID, dt, nowIso)
          );
        }
      }

      const incomingHistory = Array.isArray(body?.history) ? body.history : [];
      if (incomingHistory.length) {
        const existingRes = await db
          .prepare(
            "SELECT id, passed_count, archived, fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date, updated_at FROM review_cards WHERE user_id = ?"
          )
          .bind(USER_ID)
          .all();
        const existingMap = new Map();
        for (const row of existingRes?.results || []) {
          existingMap.set(row.id, {
            passed_count: Number(row.passed_count || 0),
            archived: Boolean(row.archived),
            fsrs_stability: Number(row.fsrs_stability || 0),
            fsrs_difficulty: Number(row.fsrs_difficulty || 0),
            fsrs_reps: Number(row.fsrs_reps || 0),
            fsrs_lapses: Number(row.fsrs_lapses || 0),
            last_review_date: String(row.last_review_date || ""),
            updated_at: String(row.updated_at || ""),
          });
        }
        for (const card of incomingHistory) {
          if (!isPlainObject(card) || !card.id || !card.completed_date) continue;
          const cardId = String(card.id).trim();
          const prev = existingMap.get(cardId);
          if (!prev || compareReviewCards(prev, card) > 0) {
            batchStmts.push(prepareUpsertReviewCardStmt(db, card, nowIso));
            existingMap.set(cardId, {
              passed_count: Math.max(0, Number(card.passed_count || 0) || 0),
              archived: Boolean(card.archived),
              fsrs_stability: Number(card.fsrs_stability || 0) || 0,
              fsrs_difficulty: Number(card.fsrs_difficulty || 0) || 0,
              fsrs_reps: Math.max(0, Number(card.fsrs_reps || 0) || 0),
              fsrs_lapses: Math.max(0, Number(card.fsrs_lapses || 0) || 0),
              last_review_date: String(card.last_review_date || ""),
              updated_at: String(card.updated_at || nowIso),
            });
          }
        }
      }

      await runStatementsInBatches(db, batchStmts);

      const date = String(body?.date || "").trim();
      if (isValidDate(date) && isPlainObject(body?.today_tasks)) {
        await upsertDailyPatch(db, date, "tasks", body.today_tasks, nowIso);
      }
      return jsonResponse({ ok: true });
    }

    return jsonResponse({ ok: false, error: `未知 action: ${action}` }, 400);
  } catch (err) {
    const status = /格式|必须|缺少|限制/.test(err?.message || "") ? 400 : 500;
    return jsonResponse(
      { ok: false, error: err?.message || "D1 写入失败。" },
      status
    );
  }
}
