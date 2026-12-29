import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import vm from "node:vm";

function loadAppBundle() {
  const dirUrl = new URL("../digest_app/web_assets/modules/", import.meta.url);
  const files = readdirSync(dirUrl).filter((f) => f.endsWith(".js")).sort();
  assert.ok(files.length >= 7, `Expected >=7 frontend modules, found ${files.length}`);
  const body = files.map((f) => readFileSync(new URL(f, dirUrl), "utf8")).join("\n");
  return `(() => {\n"use strict";\n${body}\n})();\n`;
}

import {
  mergeDailyProgress,
  computeEnInputProgress,
  computeEnBuilderProgress,
  computeToeflBandProfile,
  gradeJpBuilderOrder,
  shiftIsoDate,
  daysBetweenIsoDates,
  initFsrsState,
  previewFsrsIntervals,
  scheduleFsrsCard,
  archiveReviewCard,
  relearnReviewCard,
  getEffectiveReviewReps,
  compareReviewCards,
  mergeReviewCard,
  mergeReviewCardLists,
  escapeAnkiTsvField,
  buildAnkiTsv,
  resolveCardType,
  resolveCardSubKind,
  cleanMcqReference,
  recoverLegacyJpVocabOptions,
} from "../functions/_lib/sync_merge.js";
import { onRequestPost, onRequestGet } from "../functions/api/sync.js";

function createMockDb(initialRows = {}, initialCards = [], options = {}) {
  const rows = new Map();
  for (const [key, val] of Object.entries(initialRows)) {
    rows.set(key, {
      payload: JSON.stringify(val),
      updated_at: val.updated_at ?? null,
    });
  }
  const cards = initialCards.map((c) => ({ ...c }));
  const streakDates = new Set(options.streakDates || []);
  let batchCalls = 0;
  let conflictHookUsed = false;

  function makeStmt(sql) {
    let bindings = [];
    return {
      sql,
      bind(...args) {
        bindings = args;
        return this;
      },
      async first() {
        if (sql.includes("FROM daily_progress")) {
          const [userId, studyDate, kind] = bindings;
          return rows.get(`${userId}:${studyDate}:${kind}`) || null;
        }
        if (sql.includes("COUNT(*) AS cnt") && sql.includes("FROM review_cards")) {
          const [userId] = bindings;
          const cnt = cards.filter((c) => c.user_id === userId && Number(c.archived) === 1).length;
          return { cnt };
        }
        if (sql.includes("FROM review_cards") && sql.includes("AND id = ?")) {
          const [userId, cardId] = bindings;
          return cards.find((c) => c.user_id === userId && c.id === cardId) || null;
        }
        return null;
      },
      async all() {
        if (sql.includes("FROM daily_progress")) {
          const [userId, studyDate] = bindings;
          if (sql.includes("kind = 'en_metrics'") || sql.includes("kind = 'jp_metrics'")) {
            const targetKind = sql.includes("kind = 'jp_metrics'") ? "jp_metrics" : "en_metrics";
            const limit = targetKind === "jp_metrics" ? 30 : 14;
            const out = [];
            for (const [k, v] of rows.entries()) {
              const parts = k.split(":");
              if (parts[0] === userId && parts[2] === targetKind) {
                out.push({ study_date: parts[1], payload: v.payload });
              }
            }
            out.sort((a, b) => b.study_date.localeCompare(a.study_date));
            return { results: out.slice(0, limit) };
          }
          const results = [];
          for (const [k, v] of rows.entries()) {
            if (k.startsWith(`${userId}:${studyDate}:`)) {
              results.push({ kind: k.split(":")[2], payload: v.payload });
            }
          }
          return { results };
        }
        if (sql.includes("FROM streak_dates")) {
          let list = Array.from(streakDates).sort();
          if (sql.includes("ORDER BY study_date DESC")) {
            list.reverse();
          }
          if (sql.includes("LIMIT 400")) {
            list = list.slice(0, 400);
          }
          return { results: list.map((study_date) => ({ study_date })) };
        }
        if (sql.includes("FROM review_cards")) {
          const [userId] = bindings;
          let filtered = cards.filter((c) => c.user_id === userId);
          if (sql.includes("archived = 0")) {
            filtered = filtered.filter((c) => Number(c.archived) === 0);
          } else if (sql.includes("archived = 1")) {
            filtered = filtered.filter((c) => Number(c.archived) === 1);
          }
          if (sql.includes("ORDER BY completed_date DESC")) {
            filtered.sort((a, b) =>
              b.completed_date !== a.completed_date
                ? b.completed_date.localeCompare(a.completed_date)
                : b.id.localeCompare(a.id)
            );
          } else {
            filtered.sort((a, b) =>
              a.completed_date !== b.completed_date
                ? a.completed_date.localeCompare(b.completed_date)
                : a.id.localeCompare(b.id)
            );
          }
          if (sql.includes("LIMIT 30")) {
            filtered = filtered.slice(0, 30);
          }
          return { results: filtered };
        }
        return { results: [] };
      },
      async run() {
        if (sql.includes("INSERT OR REPLACE INTO daily_progress")) {
          const [userId, studyDate, kind, serialized, updatedAt] = bindings;
          rows.set(`${userId}:${studyDate}:${kind}`, {
            payload: serialized,
            updated_at: updatedAt,
          });
          return { success: true, meta: { changes: 1 } };
        }
        if (sql.includes("INSERT OR IGNORE INTO daily_progress")) {
          const [userId, studyDate, kind, serialized, updatedAt] = bindings;
          const k = `${userId}:${studyDate}:${kind}`;
          if (rows.has(k)) {
            return { success: true, meta: { changes: 0 } };
          }
          rows.set(k, { payload: serialized, updated_at: updatedAt });
          return { success: true, meta: { changes: 1 } };
        }
        if (sql.includes("UPDATE daily_progress")) {
          const serialized = bindings[0];
          const updatedAt = bindings[1];
          const userId = bindings[2];
          const studyDate = bindings[3];
          const kind = bindings[4];
          const k = `${userId}:${studyDate}:${kind}`;
          if (!conflictHookUsed && typeof options.onFirstUpdate === "function") {
            conflictHookUsed = true;
            options.onFirstUpdate(rows);
          }
          const cur = rows.get(k);
          if (!cur) return { success: true, meta: { changes: 0 } };
          const expectNull = sql.includes("updated_at IS NULL");
          const matched = expectNull
            ? cur.updated_at === null || cur.updated_at === undefined
            : cur.updated_at === bindings[5];
          if (!matched) {
            return { success: true, meta: { changes: 0 } };
          }
          rows.set(k, { payload: serialized, updated_at: updatedAt });
          return { success: true, meta: { changes: 1 } };
        }
        if (sql.includes("INSERT OR IGNORE INTO streak_dates") || sql.includes("INSERT OR REPLACE INTO streak_dates")) {
          streakDates.add(bindings[1]);
          return { success: true, meta: { changes: 1 } };
        }
        if (sql.includes("DELETE FROM daily_progress") && sql.includes("kind = 'en_metrics'")) {
          const [userId] = bindings;
          let changes = 0;
          for (const k of Array.from(rows.keys())) {
            const parts = k.split(":");
            if (parts[0] === userId && parts[2] === "en_metrics") {
              rows.delete(k);
              changes += 1;
            }
          }
          return { success: true, meta: { changes } };
        }
        if (sql.includes("DELETE FROM streak_dates")) {
          streakDates.delete(bindings[1]);
          return { success: true, meta: { changes: 1 } };
        }
        if (sql.includes("INSERT OR REPLACE INTO review_cards")) {
          const [
            user_id, id, kind, source_date, prompt, reference, hint_note,
            user_draft, completed_date, next_review_date, interval_days,
            passed_count, archived, japanese_week, japanese_level, writing_mode, scenario_text,
            card_type, sub_kind, reference_kana, card_payload,
            fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date,
            updated_at,
          ] = bindings;
          const record = {
            user_id, id, kind, source_date, prompt, reference, hint_note,
            user_draft, completed_date, next_review_date, interval_days,
            passed_count, archived, japanese_week, japanese_level, writing_mode, scenario_text,
            card_type, sub_kind, reference_kana, card_payload,
            fsrs_stability, fsrs_difficulty, fsrs_reps, fsrs_lapses, last_review_date,
            updated_at,
          };
          const idx = cards.findIndex((c) => c.user_id === user_id && c.id === id);
          if (idx >= 0) cards[idx] = record;
          else cards.push(record);
          return { success: true, meta: { changes: 1 } };
        }
        return { success: true, meta: { changes: 1 } };
      },
    };
  }

  return {
    rows,
    cards,
    streakDates,
    get batchCalls() { return batchCalls; },
    prepare(sql) {
      return makeStmt(sql);
    },
    async batch(stmts) {
      batchCalls += 1;
      const results = [];
      for (const stmt of stmts || []) {
        results.push(await stmt.run());
      }
      return results;
    },
  };
}

test("mergeDailyProgress: completed-wins prevents stale false from overwriting completed en_input", () => {
  // Device A completes en_input; Device B with stale cache submits { en_input: false, jp_grammar: true }
  const afterA = mergeDailyProgress("tasks", {}, { en_input: true });
  assert.equal(afterA.en_input, true);

  const afterB = mergeDailyProgress("tasks", afterA, { en_input: false, jp_grammar: true });
  assert.equal(afterB.en_input, true);
  assert.equal(afterB.jp_grammar, true);
});

test("mergeDailyProgress: tolerates legacy records missing updated_at", () => {
  const legacyExisting = { en_input: true };
  const merged = mergeDailyProgress("tasks", legacyExisting, {
    en_input: false,
    jp_input: true,
  });
  assert.equal(merged.en_input, true);
  assert.equal(merged.jp_input, true);

  // Explicit newer reset unchecks only when reset_at > existing_ts
  const timestampedExisting = { en_input: true, _updated_at: { en_input: 1000 } };
  const resetMerged = mergeDailyProgress("tasks", timestampedExisting, {
    en_input: false,
    _reset_at: { en_input: 2000 },
  });
  assert.equal(resetMerged.en_input, false);
});

test("mergeDailyProgress: partial or empty payload preserves existing fields like jp_output", () => {
  const afterA = mergeDailyProgress("tasks", {}, { en_input: true, jp_output: true });
  const afterEmpty = mergeDailyProgress("tasks", afterA, {});
  assert.equal(afterEmpty.en_input, true);
  assert.equal(afterEmpty.jp_output, true);

  const draftA = mergeDailyProgress("drafts", {}, {
    today_jp_0: "私は図書館で勉強します。",
    _ts: { today_jp_0: 1000 },
  });
  const draftB = mergeDailyProgress("drafts", draftA, {
    today_en_0: "Although laptops are useful...",
    _ts: { today_en_0: 1500 },
  });
  assert.equal(draftB.today_jp_0, "私は図書館で勉強します。");
  assert.equal(draftB.today_en_0, "Although laptops are useful...");
});

test("functions/api/sync POST daily_patch performs read-merge-write and returns merged state", async () => {
  const db = createMockDb({
    "owner:2026-12-17:tasks": { en_input: true, jp_output: true },
  });
  const req = new Request("https://example.test/api/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      action: "daily_patch",
      date: "2026-12-17",
      kind: "tasks",
      patch: { en_input: false, jp_grammar: true },
    }),
  });
  const resp = await onRequestPost({ env: { DB: db }, request: req });
  assert.equal(resp.status, 200);
  const body = await resp.json();
  assert.equal(body.ok, true);
  assert.equal(body.merged.en_input, true);
  assert.equal(body.merged.jp_grammar, true);
  assert.equal(body.merged.jp_output, true);

  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-17"),
  });
  const getBody = await getResp.json();
  assert.equal(getBody.daily.tasks.en_input, true);
  assert.equal(getBody.daily.tasks.jp_grammar, true);
  assert.equal(getBody.daily.tasks.jp_output, true);
});

test("computeEnInputProgress: guards listening_blanks === [], undefined, and null with zero NaN", () => {
  for (const blanks of [[], undefined, null]) {
    const res = computeEnInputProgress({
      listenDone: 4,
      listenTotal: 4,
      blankDone: 0,
      listeningBlanks: blanks,
      readDone: 4,
      readTotal: 4,
    });
    assert.equal(Number.isNaN(res.ratio), false);
    assert.equal(res.blankTotal, 0);
    assert.equal(res.blankDone, 0);
    assert.equal(res.allDone, true);
    assert.equal(res.ratio, 1);
  }
  const emptyAll = computeEnInputProgress({});
  assert.equal(Number.isNaN(emptyAll.ratio), false);
  assert.equal(emptyAll.ratio, 0);
  assert.equal(emptyAll.allDone, false);
});

test("app.js quiz gate audio-ended hint is non-blocking and updates hint on audio ended", () => {
  const js = loadAppBundle();
  assert.ok(js.includes("toefl-audio-done-hint"));
  assert.ok(js.includes('dataset.audioCompleted = "true"'));
  assert.ok(!js.includes("gate.disabled = true"));
  assert.ok(js.includes("getEnReadingProgress()"));
  assert.ok(js.includes("getEnListenProgress()"));
  assert.ok(js.includes("__SYNC_MERGE__"));
  assert.ok(js.includes("tasksCacheByDate"));
  assert.ok(js.includes("createDocumentFragment"));
  assert.ok(js.includes("include_archived=1"));
});

test("concatenated web_assets/modules/*.js IIFE bundle passes vm.Script syntax check", () => {
  const bundle = loadAppBundle();
  assert.ok(bundle.startsWith('(() => {\n"use strict";\n'));
  assert.doesNotThrow(() => new vm.Script(bundle, { filename: "app.bundle.js" }));
});

test("functions/api/sync GET paginates archived review_cards (30 cap) and returns full list on include_archived=1", async () => {
  const cards = [];
  for (let i = 1; i <= 35; i += 1) {
    const day = String(((i - 1) % 28) + 1).padStart(2, "0");
    cards.push({
      user_id: "owner",
      id: `arch_${String(i).padStart(2, "0")}`,
      kind: "en",
      source_date: `2026-11-${day}`,
      prompt: `Archived ${i}`,
      reference: "Ref",
      hint_note: "",
      user_draft: "Draft",
      completed_date: `2026-11-${day}`,
      next_review_date: "",
      interval_days: 30,
      passed_count: 5,
      archived: 1,
    });
  }
  cards.push(
    {
      user_id: "owner",
      id: "active_1",
      kind: "en",
      source_date: "2026-12-16",
      prompt: "Active EN",
      reference: "Ref",
      hint_note: "",
      user_draft: "Draft",
      completed_date: "2026-12-16",
      next_review_date: "2026-12-17",
      interval_days: 1,
      passed_count: 0,
      archived: 0,
    },
    {
      user_id: "owner",
      id: "active_2",
      kind: "jp",
      source_date: "2026-12-17",
      prompt: "Active JP",
      reference: "Ref",
      hint_note: "",
      user_draft: "Draft",
      completed_date: "2026-12-17",
      next_review_date: "2026-12-18",
      interval_days: 1,
      passed_count: 0,
      archived: 0,
    }
  );
  const db = createMockDb({}, cards);

  const pagedResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-17"),
  });
  assert.equal(pagedResp.status, 200);
  const pagedBody = await pagedResp.json();
  assert.equal(pagedBody.archived_total, 35);
  assert.equal(pagedBody.has_more_archived, true);
  // 2 active + 30 latest archived = 32 returned
  assert.equal(pagedBody.history.length, 32);
  assert.equal(pagedBody.history.filter((c) => !c.archived).length, 2);
  assert.equal(pagedBody.history.filter((c) => c.archived).length, 30);

  const fullResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-17&include_archived=1"),
  });
  assert.equal(fullResp.status, 200);
  const fullBody = await fullResp.json();
  assert.equal(fullBody.archived_total, 35);
  assert.equal(fullBody.has_more_archived, false);
  assert.equal(fullBody.history.length, 37);
});

test("functions/api/sync POST daily_patch retries on CAS conflict and preserves concurrent draft", async () => {
  const db = createMockDb(
    {
      "owner:2026-12-17:drafts": {
        today_en_0: "Initial draft",
        _ts: { today_en_0: 1000 },
        updated_at: "2026-12-17T01:00:00.000Z",
      },
    },
    [],
    {
      onFirstUpdate(rows) {
        // Simulate another device writing today_jp_0 concurrently before our UPDATE lands
        rows.set("owner:2026-12-17:drafts", {
          payload: JSON.stringify({
            today_en_0: "Initial draft",
            today_jp_0: " concurrent japanese draft",
            _ts: { today_en_0: 1000, today_jp_0: 2500 },
          }),
          updated_at: "2026-12-17T01:00:05.000Z",
        });
      },
    }
  );
  // Set updated_at column properly on initial row (separate from JSON payload field)
  db.rows.set("owner:2026-12-17:drafts", {
    payload: JSON.stringify({
      today_en_0: "Initial draft",
      _ts: { today_en_0: 1000 },
    }),
    updated_at: "2026-12-17T01:00:00.000Z",
  });

  const req = new Request("https://example.test/api/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      action: "daily_patch",
      date: "2026-12-17",
      kind: "drafts",
      patch: { today_en_0: "Updated EN draft", _ts: { today_en_0: 2000 } },
    }),
  });
  const resp = await onRequestPost({ env: { DB: db }, request: req });
  assert.equal(resp.status, 200);
  const body = await resp.json();
  assert.equal(body.ok, true);
  assert.equal(body.merged.today_en_0, "Updated EN draft");
  assert.equal(body.merged.today_jp_0, " concurrent japanese draft");
});

test("gradeJpBuilderOrder handles exact, swappable_groups permutations, invalid verb/particle splits, and legacy fallback", () => {
  const chunks = ["私は", "きのう", "食堂で", "友達と", "ラーメンを", "食べました。"];
  const swappable = [["きのう", "食堂で", "友達と"]];
  const accepted = [["きのう", "私は", "食堂で", "友達と", "ラーメンを", "食べました。"]];

  // 1) Standard exact order
  const exactRes = gradeJpBuilderOrder(chunks, chunks, accepted, swappable);
  assert.equal(exactRes.isOk, true);
  assert.equal(exactRes.matchType, "exact");

  // 2) Reproduced real user case: 友達と / きのう / 食堂で permutation
  const reproRes = gradeJpBuilderOrder(
    ["私は", "友達と", "きのう", "食堂で", "ラーメンを", "食べました。"],
    chunks,
    accepted,
    swappable
  );
  assert.equal(reproRes.isOk, true);
  assert.equal(reproRes.matchType, "equivalent");
  assert.ok(reproRes.message.includes("语法正确！教材推荐语序：私はきのう食堂で友達とラーメンを食べました。"));

  // 3) Another valid permutation + accepted_orders match
  const permRes = gradeJpBuilderOrder(
    ["私は", "食堂で", "友達と", "きのう", "ラーメンを", "食べました。"],
    chunks,
    accepted,
    swappable
  );
  assert.equal(permRes.isOk, true);
  assert.equal(permRes.matchType, "equivalent");
  assert.equal(
    gradeJpBuilderOrder(accepted[0], chunks, accepted, swappable).isOk,
    true
  );

  // 4) Reject verb NOT at sentence end even if chunks match
  const verbFront = gradeJpBuilderOrder(
    ["食べました。", "私は", "きのう", "食堂で", "友達と", "ラーメンを"],
    chunks,
    accepted,
    swappable
  );
  assert.equal(verbFront.isOk, false);
  assert.equal(verbFront.matchType, "wrong");

  // 5) Reject particle detached from noun
  const splitChunks = ["私は", "食堂", "で", "きのう", "食べました。"];
  const badParticleOrder = gradeJpBuilderOrder(
    ["私は", "で", "食堂", "きのう", "食べました。"],
    splitChunks,
    [],
    [["食堂", "で"]]
  );
  assert.equal(badParticleOrder.isOk, false);

  // 6) Backward compatibility when swappableGroups & acceptedOrders are missing
  const legacyOk = gradeJpBuilderOrder(chunks, chunks, undefined, undefined);
  assert.equal(legacyOk.isOk, true);
  const legacyWrong = gradeJpBuilderOrder(
    ["私は", "友達と", "きのう", "食堂で", "ラーメンを", "食べました。"],
    chunks,
    undefined,
    undefined
  );
  assert.equal(legacyWrong.isOk, false);
});

test("Today 8-task sync backward compatibility (7-key legacy client <-> 8-key server) and en_builder kind", async () => {
  const legacySevenTasks = {
    en_vocab: true,
    en_input: true,
    en_output: false,
    jp_vocab: true,
    jp_grammar: false,
    jp_input: false,
    jp_output: false,
  };
  const eightTaskServer = {
    en_vocab: true,
    en_input: false,
    en_builder: true,
    en_output: false,
    jp_vocab: false,
    jp_grammar: false,
    jp_input: false,
    jp_output: false,
  };

  // Merging legacy 7-key payload into 8-key server keeps en_builder:true and completed keys
  const merged = mergeDailyProgress("tasks", eightTaskServer, legacySevenTasks);
  assert.equal(merged.en_vocab, true);
  assert.equal(merged.en_input, true);
  assert.equal(merged.en_builder, true);
  assert.equal(merged.jp_vocab, true);
  assert.equal(merged.en_output, false);

  // Merging 8-key server back onto 7-key client preserves completed keys and receives en_builder
  const reverseMerged = mergeDailyProgress("tasks", legacySevenTasks, eightTaskServer);
  assert.equal(reverseMerged.en_input, true);
  assert.equal(reverseMerged.en_builder, true);
  assert.equal(reverseMerged.jp_vocab, true);

  // computeEnBuilderProgress
  assert.deepEqual(computeEnBuilderProgress({ done: 5, total: 5 }), { done: 5, total: 5, allDone: true });
  assert.deepEqual(computeEnBuilderProgress({ done: 4, total: 5 }), { done: 4, total: 5, allDone: false });

  // functions/api/sync supports kind="en_builder" daily_patch and initializes en_builder in GET
  const db = createMockDb();
  const postResp = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "daily_patch",
        date: "2026-12-17",
        kind: "en_builder",
        patch: { 0: [1, 0, 2, 3, 4] },
      }),
    }),
  });
  assert.equal(postResp.status, 200);
  const postBody = await postResp.json();
  assert.equal(postBody.ok, true);
  assert.deepEqual(postBody.merged["0"], [1, 0, 2, 3, 4]);

  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-17"),
  });
  const getBody = await getResp.json();
  assert.deepEqual(getBody.daily.en_builder["0"], [1, 0, 2, 3, 4]);
});

test("en_speaking check-in task merges cleanly and remains backward compatible with legacy 8-task payloads", () => {
  const legacyEightTasks = {
    en_vocab: true,
    en_input: true,
    en_builder: true,
    en_output: false,
    jp_vocab: true,
    jp_grammar: false,
    jp_input: false,
    jp_output: false,
  };
  const nineTaskServer = {
    ...legacyEightTasks,
    en_speaking: true,
    en_input: false,
  };
  const mergedIntoServer = mergeDailyProgress("tasks", nineTaskServer, legacyEightTasks);
  assert.equal(mergedIntoServer.en_speaking, true);
  assert.equal(mergedIntoServer.en_input, true);
  assert.equal(mergedIntoServer.en_builder, true);

  const mergedIntoLegacy = mergeDailyProgress("tasks", legacyEightTasks, nineTaskServer);
  assert.equal(mergedIntoLegacy.en_speaking, true);
  assert.equal(mergedIntoLegacy.en_input, true);
  assert.equal(mergedIntoLegacy.jp_vocab, true);
});

test("B1: mergeDailyProgress('tasks') prevents stale true from overriding newer explicit _reset_at", () => {
  const afterReset = {
    en_input: false,
    _reset_at: { en_input: 5000 },
    _updated_at: { en_input: 2000 },
  };
  const staleIncoming = {
    en_input: true,
    _updated_at: { en_input: 4000 },
  };
  const merged = mergeDailyProgress("tasks", afterReset, staleIncoming);
  assert.equal(merged.en_input, false);
  assert.equal(merged._reset_at.en_input, 5000);

  // Newer explicit re-completion still wins
  const freshIncoming = {
    en_input: true,
    _updated_at: { en_input: 6000 },
  };
  const recompleted = mergeDailyProgress("tasks", afterReset, freshIncoming);
  assert.equal(recompleted.en_input, true);
});

test("B2: mergeDailyProgress clears jp_builder and en_builder keys on explicit null", () => {
  for (const kind of ["jp_builder", "en_builder"]) {
    const existing = { 0: [1, 0, 2], 1: [0, 1] };
    const cleared = mergeDailyProgress(kind, existing, { 0: null });
    assert.equal(cleared[0], undefined);
    assert.deepEqual(cleared[1], [0, 1]);
  }
  // Quiz still preserves existing answer on null
  const quizMerged = mergeDailyProgress("quiz", { "en_listen-0": 2 }, { "en_listen-0": null });
  assert.equal(quizMerged["en_listen-0"], 2);
});

test("B4 & P1: sync GET returns newest 400 streak_dates ascending and bulk_import uses batching", async () => {
  const allDates = [];
  const base = Date.UTC(2025, 0, 1);
  for (let i = 0; i < 420; i += 1) {
    allDates.push(new Date(base + i * 86400000).toISOString().slice(0, 10));
  }
  const db = createMockDb({}, [], { streakDates: allDates.slice(0, 360) });

  // bulk_import 60 new streak dates + 2 review cards (should batch in chunks of 50)
  const importResp = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "bulk_import",
        streak_dates: allDates.slice(360),
        history: [
          { id: "c1", kind: "en", completed_date: "2026-01-01", passed_count: 1, archived: false },
          { id: "c2", kind: "jp", completed_date: "2026-01-02", passed_count: 0, archived: false },
        ],
      }),
    }),
  });
  assert.equal(importResp.status, 200);
  assert.ok(db.batchCalls >= 2);
  assert.equal(db.cards.length, 2);

  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-02-24"),
  });
  const getBody = await getResp.json();
  assert.equal(getBody.streak_dates.length, 400);
  assert.equal(getBody.streak_dates[0], allDates[20]);
  assert.equal(getBody.streak_dates[399], allDates[419]);
});

test("en_metrics merge, computeToeflBandProfile (2026 1.0–6.0 rounding), and sync GET recent_en_metrics", async () => {
  const m1 = mergeDailyProgress(
    "en_metrics",
    { reading: { done: 2, correct: 1, total: 4, wrong_tags: ["[Inference]"] } },
    {
      reading: { done: 4, correct: 3, total: 4, wrong_tags: ["[Inference]", "[Negative Factual]"] },
      speaking: { band: 4.5, pron_score: 82, red_words: ["schedule"] },
    }
  );
  assert.equal(m1.reading.done, 4);
  assert.equal(m1.reading.correct, 3);
  assert.deepEqual(m1.reading.wrong_tags, ["[Inference]", "[Negative Factual]"]);
  assert.equal(m1.speaking.band, 4.5);

  const profile = computeToeflBandProfile([
    {
      date: "2026-12-19",
      metrics: {
        reading: { done: 4, correct: 4, total: 4, wrong_tags: [] },
        listening: { done: 4, correct: 3, total: 4, wrong_tags: ["[Function]"] },
        writing: { band: 5.0, mode: "essay" },
        speaking: { band: 4.5, pron_score: 85, red_words: ["architecture"] },
        cw: { done: 10, correct: 8, total: 10, wrong_words: ["sedimentation"] },
      },
    },
    {
      date: "2026-12-20",
      metrics: {
        listening: { done: 4, correct: 3, total: 4, wrong_tags: ["[Function]"] },
      },
    },
  ]);
  assert.equal(profile.days, 2);
  assert.ok(profile.overall >= 4.5 && profile.overall <= 5.5);
  assert.equal((profile.overall * 2) % 1, 0);
  assert.equal(profile.weakTags[0].tag, "[Function]");
  assert.equal(profile.weakTags[0].count, 2);
  assert.deepEqual(profile.wrongWords, ["sedimentation"]);
  assert.deepEqual(profile.redWords, ["architecture"]);

  const db = createMockDb({
    "owner:2026-12-19:en_metrics": { listening: { done: 4, correct: 2, total: 4, wrong_tags: ["[Function]"] } },
    "owner:2026-12-20:en_metrics": { reading: { done: 4, correct: 4, total: 4, wrong_tags: [] } },
  });
  const resp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-20"),
  });
  const body = await resp.json();
  assert.equal(body.recent_en_metrics.length, 2);
  assert.equal(body.recent_en_metrics[0].date, "2026-12-19");
  assert.equal(body.recent_en_metrics[1].date, "2026-12-20");
});

test("cw nested daily merge, computeEnInputProgress backwards compatibility, and review_cards metadata round-trip", async () => {
  // 1) Nested cw merge preserves partial answers across devices & OR-merges checked
  const mergedCw = mergeDailyProgress(
    "cw",
    { answers: { 0: "abc", 1: "" }, checked: false, updated_at: 100 },
    { answers: { 1: "def", 2: "ghi" }, checked: true, updated_at: 200 }
  );
  assert.deepEqual(mergedCw.answers, { 0: "abc", 1: "def", 2: "ghi" });
  assert.equal(mergedCw.checked, true);

  // Explicit reset clears answers and checked; stale older payload does not resurrect
  const clearedCw = mergeDailyProgress(
    "cw",
    mergedCw,
    { answers: null, checked: false, reset_at: 300, updated_at: 300 }
  );
  assert.deepEqual(clearedCw.answers, {});
  assert.equal(clearedCw.checked, false);
  const afterStale = mergeDailyProgress(
    "cw",
    clearedCw,
    { answers: { 0: "old" }, checked: true, updated_at: 250 }
  );
  assert.deepEqual(afterStale.answers, {});
  assert.equal(afterStale.checked, false);

  // 2) computeEnInputProgress backwards-compatible without cwTotal & includes cw when provided
  const legacy = computeEnInputProgress({ listenDone: 4, listenTotal: 4, readDone: 4, readTotal: 4 });
  assert.equal(legacy.total, 8);
  assert.equal(legacy.done, 8);
  assert.equal(legacy.cwTotal, 0);
  assert.equal(legacy.allDone, true);

  const withCw = computeEnInputProgress({
    listenDone: 4, listenTotal: 4, readDone: 4, readTotal: 4, cwDone: 6, cwTotal: 10,
  });
  assert.equal(withCw.total, 18);
  assert.equal(withCw.done, 14);
  assert.equal(withCw.allDone, false);

  // 3) sync.js persists & round-trips japanese_week, writing_mode, scenario_text + cw kind
  const db = createMockDb();
  await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "upsert_card",
        card: {
          id: "jp_2026-12-22_0",
          kind: "jp",
          prompt: "我在图书馆看书。",
          reference: "図書館で本を読みます。",
          completed_date: "2026-12-22",
          japanese_week: 1,
        },
      }),
    }),
  });
  await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "upsert_card",
        card: {
          id: "en_essay_2026-12-22",
          kind: "en",
          prompt: "Write an email",
          reference: "Dear Professor...",
          completed_date: "2026-12-22",
          writing_mode: "essay",
          scenario_text: "Ask for a lab extension.",
        },
      }),
    }),
  });
  await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "daily_patch",
        date: "2026-12-22",
        kind: "cw",
        patch: { answers: { 0: "ing" }, checked: true, updated_at: 500 },
      }),
    }),
  });
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-22"),
  });
  const body = await getResp.json();
  const jpCard = body.history.find((c) => c.id === "jp_2026-12-22_0");
  const essayCard = body.history.find((c) => c.id === "en_essay_2026-12-22");
  assert.equal(jpCard.japanese_week, 1);
  assert.equal(essayCard.writing_mode, "essay");
  assert.equal(essayCard.scenario_text, "Ask for a lab extension.");
  assert.deepEqual(body.daily.cw.answers, { 0: "ing" });
  assert.equal(body.daily.cw.checked, true);
});

test("post-audit regressions: ensureSchema handles err.cause duplicate column & cw blocks untimestamped stale payloads", async () => {
  // 1) Untimestamped stale incoming cw payload must NOT resurrect cleared state after reset_at
  const cleared = { answers: {}, checked: false, reset_at: 1000, updated_at: 1000 };
  const afterUntimestamped = mergeDailyProgress("cw", cleared, {
    answers: { 0: "old_word" },
    checked: true,
  });
  assert.deepEqual(afterUntimestamped.answers, {});
  assert.equal(afterUntimestamped.checked, false);
  assert.equal(afterUntimestamped.reset_at, 1000);

  // 2) Cloudflare D1 wrapped Error('D1_ERROR', { cause: Error('SQLITE_ERROR: duplicate column name: ...') })
  const freshSync = await import("../functions/api/sync.js?test-d1-cause=1");
  const baseDb = createMockDb();
  const batchSqls = [];
  const wrappedAlterDb = {
    async batch(stmts) {
      for (const s of stmts) batchSqls.push(s.sql || "");
      return baseDb.batch(stmts);
    },
    prepare(sql) {
      if (String(sql).startsWith("ALTER TABLE")) {
        return {
          bind() { return this; },
          async run() {
            const err = new Error("D1_ERROR");
            err.cause = new Error("SQLITE_ERROR: duplicate column name: japanese_week");
            throw err;
          },
        };
      }
      return baseDb.prepare(sql);
    },
  };
  const resp = await freshSync.onRequestGet({
    env: { DB: wrappedAlterDb },
    request: new Request("https://example.test/api/sync?date=2026-12-22"),
  });
  assert.equal(resp.status, 200);
  const body = await resp.json();
  assert.equal(body.ok, true);
  assert.ok(
    batchSqls.some((sql) =>
      sql.includes("idx_daily_progress_user_kind_date") &&
      sql.includes("daily_progress (user_id, kind, study_date DESC)")
    ),
    "ensureSchema must create idx_daily_progress_user_kind_date composite index"
  );
});

test("jp_metrics merges per-section progress cleanly and sync GET returns 30-day recent_jp_metrics", async () => {
  const merged = mergeDailyProgress(
    "jp_metrics",
    {
      stage_key: "N5-W1",
      updated_at: 1000,
      vocab: { done: 2, correct: 1, total: 4 },
      reading: { done: 2, correct: 2, total: 2 },
    },
    {
      stage_key: "N5-W1",
      updated_at: 2000,
      vocab: { done: 4, correct: 3, total: 4 },
      listening: { done: 3, correct: 3, total: 3 },
    }
  );
  assert.equal(merged.stage_key, "N5-W1");
  assert.deepEqual(merged.vocab, { done: 4, correct: 3, total: 4 });
  assert.deepEqual(merged.reading, { done: 2, correct: 2, total: 2 });
  assert.deepEqual(merged.listening, { done: 3, correct: 3, total: 3 });

  const db = createMockDb();
  await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "daily_patch",
        date: "2026-12-24",
        kind: "jp_metrics",
        patch: { stage_key: "N5-W1", vocab: { done: 4, correct: 4, total: 4 }, updated_at: 3000 },
      }),
    }),
  });
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-24"),
  });
  assert.equal(getResp.status, 200);
  const body = await getResp.json();
  assert.ok(Array.isArray(body.recent_jp_metrics));
  assert.equal(body.recent_jp_metrics.length, 1);
  assert.equal(body.recent_jp_metrics[0].date, "2026-12-24");
  assert.equal(body.recent_jp_metrics[0].metrics.stage_key, "N5-W1");
  assert.deepEqual(body.recent_jp_metrics[0].metrics.vocab, { done: 4, correct: 4, total: 4 });
});

test("review_cards persists and round-trips japanese_level for N4/N3 cards", async () => {
  const db = createMockDb();
  const postResp = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "bulk_import",
        history: [
          {
            id: "jp_2026-12-24_0",
            kind: "jp",
            source_date: "2026-12-24",
            prompt: "请学姐帮我修改演讲稿。",
            reference: "先輩に発表の原稿を直してもらいました。",
            user_draft: "先輩に直してもらいました。",
            japanese_week: 4,
            japanese_level: "N4",
            completed_date: "2026-12-24",
            next_review_date: "2026-12-25",
            interval_days: 1,
            passed_count: 0,
          },
        ],
      }),
    }),
  });
  assert.equal(postResp.status, 200);
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-24"),
  });
  const body = await getResp.json();
  const card = body.history.find((c) => c.id === "jp_2026-12-24_0");
  assert.ok(card);
  assert.equal(card.japanese_week, 4);
  assert.equal(card.japanese_level, "N4");
});

test("news_state merges bookmarks/tombstones/read state with 21KB cap and round-trips via /api/sync", async () => {
  // 1) Tombstone blocks stale saved item, newer re-bookmark overrides tombstone, read/unread resolve by timestamp
  const existing = {
    saved: [
      { url: "https://a.test/1", title: "A1", category: "AI与工程", key_terms: ["AI · 人工智能"], updated_at: 1000 },
      { url: "https://a.test/2", title: "A2", category: "日本动态", updated_at: 1000 },
    ],
    removed_saved: { "https://a.test/2": 2000 },
    read_map: { "https://a.test/1": 1500, "https://a.test/3": 1000 },
    unread_map: {},
  };
  const incoming = {
    saved: [
      { url: "https://a.test/2", title: "A2 stale", updated_at: 1500 },
      { url: "https://a.test/4", title: "A4 new", updated_at: 3000 },
    ],
    removed_saved: { "https://a.test/4": 2500 },
    read_map: { "https://a.test/4": 3100 },
    unread_map: { "https://a.test/3": 2000 },
  };
  const merged = mergeDailyProgress("news_state", existing, incoming);
  const urls = merged.saved.map((x) => x.url);
  assert.deepEqual(urls, ["https://a.test/4", "https://a.test/1"]);
  assert.equal(merged.removed_saved["https://a.test/2"], 2000);
  assert.equal(merged.removed_saved["https://a.test/4"], undefined);
  assert.ok(merged.read_map["https://a.test/1"] > 0);
  assert.ok(merged.read_map["https://a.test/4"] > 0);
  assert.equal(merged.read_map["https://a.test/3"], undefined);

  // 2) Auto-trims below 21KB when bloated
  const bigRead = {};
  for (let i = 0; i < 120; i += 1) {
    bigRead[`https://example.com/very-long-article-path-segment-${i}-${"x".repeat(220)}`] = 1000 + i;
  }
  const trimmed = mergeDailyProgress("news_state", {}, { read_map: bigRead });
  assert.ok(JSON.stringify(trimmed).length <= 21000);

  // 3) Round-trips through /api/sync POST daily_patch (0000-00-00, news_state) and GET
  const db = createMockDb();
  const postResp = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "daily_patch",
        date: "0000-00-00",
        kind: "news_state",
        patch: {
          saved: [{ url: "https://itmedia.co.jp/1", title: "半導体ニュース", category: "日本动态", key_terms: ["半導体 · 半导体"], updated_at: 5000 }],
          read_map: { "https://itmedia.co.jp/1": 5100 },
        },
      }),
    }),
  });
  assert.equal(postResp.status, 200);
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-24"),
  });
  assert.equal(getResp.status, 200);
  const body = await getResp.json();
  assert.equal(body.news_state.saved.length, 1);
  assert.equal(body.news_state.saved[0].url, "https://itmedia.co.jp/1");
  assert.equal(body.news_state.read_map["https://itmedia.co.jp/1"], 5100);
});

test("backend hardening: GET /api/sync auth/origin, PRAGMA skips redundant ALTERs, and ephemeral pruning preserves durable data", async () => {
  const { pruneOldEphemeralProgress } = await import("../functions/api/sync.js");
  const baseDb = createMockDb();

  // 1) GET /api/sync enforces Origin whitelist (403) and SITE_ACCESS_TOKEN (401 / 200)
  const r403 = await onRequestGet({
    env: { DB: baseDb },
    request: new Request("https://demo.example/api/sync?date=2026-12-24", {
      headers: { Origin: "https://evil.example" },
    }),
  });
  assert.equal(r403.status, 403);

  const r401 = await onRequestGet({
    env: { DB: baseDb, SITE_ACCESS_TOKEN: "secret-123" },
    request: new Request("https://demo.example/api/sync?date=2026-12-24"),
  });
  assert.equal(r401.status, 401);

  const r200Bearer = await onRequestGet({
    env: { DB: baseDb, SITE_ACCESS_TOKEN: "secret-123" },
    request: new Request("https://demo.example/api/sync?date=2026-12-24", {
      headers: { Authorization: "Bearer secret-123" },
    }),
  });
  assert.equal(r200Bearer.status, 200);

  const r200Header = await onRequestGet({
    env: { DB: baseDb, SITE_ACCESS_TOKEN: "secret-123" },
    request: new Request("https://demo.example/api/sync?date=2026-12-24", {
      headers: { "X-Site-Access-Token": "secret-123" },
    }),
  });
  assert.equal(r200Header.status, 200);

  // 2) ensureSchema keeps PRAGMA out of batch() and skips all ALTER TABLE calls when columns exist
  const freshSync = await import("../functions/api/sync.js?test-pragma-skip=1");
  let alterCalls = 0;
  let pragmaCalls = 0;
  const pragmaDb = {
    async batch(stmts) {
      const out = [];
      for (const s of stmts) {
        assert.equal(
          String(s.sql || "").toUpperCase().includes("PRAGMA"),
          false,
          "PRAGMA must never be sent inside db.batch()"
        );
        out.push(await s.run());
      }
      return out;
    },
    prepare(sql) {
      if (String(sql).includes("PRAGMA table_info(review_cards)")) {
        pragmaCalls += 1;
        return {
          async all() {
            return {
              results: [
                { name: "id" },
                { name: "japanese_week" },
                { name: "japanese_level" },
                { name: "writing_mode" },
                { name: "scenario_text" },
                { name: "card_type" },
                { name: "sub_kind" },
                { name: "reference_kana" },
                { name: "card_payload" },
                { name: "fsrs_stability" },
                { name: "fsrs_difficulty" },
                { name: "fsrs_reps" },
                { name: "fsrs_lapses" },
                { name: "last_review_date" },
              ],
            };
          },
        };
      }
      if (String(sql).startsWith("ALTER TABLE")) {
        alterCalls += 1;
        return {
          bind() { return this; },
          async run() { throw new Error("ALTER should have been skipped"); },
        };
      }
      return baseDb.prepare(sql);
    },
  };
  const pragmaResp = await freshSync.onRequestGet({
    env: { DB: pragmaDb },
    request: new Request("https://example.test/api/sync?date=2026-12-24"),
  });
  assert.equal(pragmaResp.status, 200);
  assert.equal(pragmaCalls, 1);
  assert.equal(alterCalls, 0);

  // 2b) ensureSchema gracefully falls back to ALTER TABLE loop if standalone PRAGMA throws
  const fallbackSync = await import("../functions/api/sync.js?test-pragma-throw=1");
  let fallbackAlterCalls = 0;
  const throwingPragmaDb = {
    async batch(stmts) {
      const out = [];
      for (const s of stmts) {
        assert.equal(String(s.sql || "").toUpperCase().includes("PRAGMA"), false);
        out.push(await s.run());
      }
      return out;
    },
    prepare(sql) {
      if (String(sql).includes("PRAGMA table_info(review_cards)")) {
        return {
          async all() {
            throw new Error("D1_ERROR: PRAGMA not supported");
          },
        };
      }
      if (String(sql).startsWith("ALTER TABLE")) {
        fallbackAlterCalls += 1;
        return {
          bind() { return this; },
          async run() {
            const err = new Error("D1_ERROR");
            err.cause = new Error("SQLITE_ERROR: duplicate column name: x");
            throw err;
          },
        };
      }
      return baseDb.prepare(sql);
    },
  };
  const fbResp = await fallbackSync.onRequestGet({
    env: { DB: throwingPragmaDb },
    request: new Request("https://example.test/api/sync?date=2026-12-24"),
  });
  assert.equal(fbResp.status, 200);
  assert.equal(fallbackAlterCalls, 13);

  // 3) pruneOldEphemeralProgress removes >45d ephemeral rows and keeps tasks/metrics/news_state/recent rows
  const pruneMap = new Map([
    ["owner:2026-10-01:quiz", "{}"],
    ["owner:2026-10-01:drafts", "{}"],
    ["owner:2026-10-01:cw", "{}"],
    ["owner:2026-10-01:tasks", "{}"],
    ["owner:2026-10-01:en_metrics", "{}"],
    ["owner:2026-10-01:jp_metrics", "{}"],
    ["owner:0000-00-00:news_state", "{}"],
    ["owner:2026-12-20:quiz", "{}"],
  ]);
  const pruneDb = {
    prepare(sql) {
      return {
        sql,
        bindings: [],
        bind(...args) {
          this.bindings = args;
          return this;
        },
        async run() {
          const [userId, cutoffDate, newsDate, ...kinds] = this.bindings;
          const kindSet = new Set(kinds);
          let changes = 0;
          for (const key of Array.from(pruneMap.keys())) {
            const [u, dt, kind] = key.split(":");
            if (u === userId && dt < cutoffDate && dt !== newsDate && kindSet.has(kind)) {
              pruneMap.delete(key);
              changes += 1;
            }
          }
          return { meta: { changes } };
        },
      };
    },
  };
  const deleted = await pruneOldEphemeralProgress(pruneDb, "2026-12-24", 45);
  assert.equal(deleted, 3);
  assert.equal(pruneMap.has("owner:2026-10-01:quiz"), false);
  assert.equal(pruneMap.has("owner:2026-10-01:drafts"), false);
  assert.equal(pruneMap.has("owner:2026-10-01:cw"), false);
  assert.equal(pruneMap.has("owner:2026-10-01:tasks"), true);
  assert.equal(pruneMap.has("owner:2026-10-01:en_metrics"), true);
  assert.equal(pruneMap.has("owner:2026-10-01:jp_metrics"), true);
  assert.equal(pruneMap.has("owner:0000-00-00:news_state"), true);
  assert.equal(pruneMap.has("owner:2026-12-20:quiz"), true);
});

test("GET /api/sync pruning ignores forged future client date and uses server UTC clock", async () => {
  const freshSync = await import("../functions/api/sync.js?test-server-clock=1");
  const baseDb = createMockDb();
  const recentDate = new Date(Date.now() - 5 * 86400 * 1000).toISOString().slice(0, 10);
  const recordedCutoffs = [];
  const spyDb = {
    async batch(stmts) { return baseDb.batch(stmts); },
    prepare(sql) {
      const s = String(sql);
      if (s.includes("DELETE FROM daily_progress")) {
        return {
          bind(...args) {
            recordedCutoffs.push(args[1]);
            return this;
          },
          async run() { return { meta: { changes: 0 } }; },
        };
      }
      return baseDb.prepare(sql);
    },
  };
  const resp = await freshSync.onRequestGet({
    env: { DB: spyDb },
    request: new Request("https://example.test/api/sync?date=2099-01-01"),
  });
  assert.equal(resp.status, 200);
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(recordedCutoffs.length, 1);
  assert.ok(
    recordedCutoffs[0] < recentDate,
    `cutoff ${recordedCutoffs[0]} must be strictly older than recent date ${recentDate}`
  );
});

test("mergeDailyProgress(tasks) clears stale _reset_at after a newer completion", () => {
  let state = mergeDailyProgress("tasks", {}, {
    en_input: true,
    _updated_at: { en_input: 1000 },
  });
  assert.equal(state.en_input, true);

  state = mergeDailyProgress("tasks", state, {
    en_input: false,
    _reset_at: { en_input: 2000 },
  });
  assert.equal(state.en_input, false);
  assert.equal(state._reset_at?.en_input, 2000);

  state = mergeDailyProgress("tasks", state, {
    en_input: true,
    _updated_at: { en_input: 3000 },
  });
  assert.equal(state.en_input, true);
  assert.equal(state._updated_at?.en_input, 3000);
  assert.equal(state._reset_at?.en_input, undefined);

  // Older reset must NOT revert newer completion
  const afterStaleReset = mergeDailyProgress("tasks", state, {
    en_input: false,
    _reset_at: { en_input: 2500 },
  });
  assert.equal(afterStaleReset.en_input, true);
  assert.equal(afterStaleReset._reset_at?.en_input, undefined);

  // Newer explicit reset DOES uncheck again
  const afterNewReset = mergeDailyProgress("tasks", afterStaleReset, {
    en_input: false,
    _reset_at: { en_input: 4000 },
  });
  assert.equal(afterNewReset.en_input, false);
  assert.equal(afterNewReset._reset_at?.en_input, 4000);
});

test("app.js simulated-DOM harness: boots cleanly across canonical NEXT_PRIORITY prefixes, handles check -> uncheck -> auto-complete, legacy keys, and next-CTA progression", async () => {
  const appSrc = loadAppBundle();
  const nextPriority = [
    "en_reading", "en_listen", "en_output", "en_speaking",
    "jp_read", "jp_grammar", "jp_output", "jp_listen",
    "en_vocab", "jp_vocab",
  ];

  function makeEl(tag, attrs = {}) {
    const listeners = {};
    const classSet = new Set((attrs.className || "").split(/\s+/).filter(Boolean));
    return {
      tagName: tag.toUpperCase(),
      id: attrs.id || "",
      dataset: { ...(attrs.dataset || {}) },
      checked: Boolean(attrs.checked),
      hidden: Boolean(attrs.hidden),
      disabled: false,
      value: attrs.value || "",
      textContent: attrs.textContent || "",
      innerHTML: "",
      title: "",
      style: {},
      children: [],
      attributes: {},
      classList: {
        add: (...cs) => cs.forEach((c) => classSet.add(c)),
        remove: (...cs) => cs.forEach((c) => classSet.delete(c)),
        toggle: (c, force) => (force === undefined ? (classSet.has(c) ? classSet.delete(c) : classSet.add(c)) : (force ? classSet.add(c) : classSet.delete(c))),
        contains: (c) => classSet.has(c),
      },
      setAttribute(k, v) { this.attributes[k] = String(v); },
      getAttribute(k) { return this.attributes[k] ?? null; },
      appendChild(c) { this.children.push(c); return c; },
      remove() {},
      focus() {},
      scrollIntoView() {},
      querySelector() { return null; },
      querySelectorAll() { return []; },
      addEventListener(ev, fn) { (listeners[ev] ||= []).push(fn); },
      dispatch(ev, payload = {}) {
        for (const fn of listeners[ev] || []) {
          fn({ target: this, preventDefault() {}, stopPropagation() {}, ...payload });
        }
      },
    };
  }

  function bootWithTasks(initialTasks, options = {}) {
    const store = new Map([["db_tasks_2026-12-25", JSON.stringify(initialTasks)]]);
    if (options.history) store.set("db_study_history_v1", JSON.stringify(options.history));
    const localStorage = {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
      get length() { return store.size; },
      key: (i) => Array.from(store.keys())[i] || null,
    };
    const checkEls = nextPriority.map((k) => makeEl("input", { className: "daily-check", dataset: { taskKey: k } }));
    const checkByKey = new Map(checkEls.map((el) => [el.dataset.taskKey, el]));
    const cwInput = makeEl("input", { className: "cw-input", dataset: { cwIdx: "0", answer: "test", fullWord: "test" } });
    const cwScore = makeEl("span", { id: "cw-score-badge" });
    const cwCheckBtn = makeEl("button", { id: "cw-check-btn" });
    const enBuilderCard = makeEl("div", {
      dataset: {
        enBuilderCard: "0",
        enChunks: JSON.stringify(["We", "go"]),
        enPrefix: "",
        enSuffix: "",
        enAnswer: "We go",
        enAccepted: "[]",
        enDistractor: "",
      },
    });
    const enBuilderCheck = makeEl("button", { dataset: { enBuilderCheck: "0" } });
    const enBuilderSlots = makeEl("div", { dataset: { enBuilderSlots: "0" } });
    const enBuilderFb = makeEl("div", { dataset: { enBuilderFeedback: "0" }, hidden: true });
    enBuilderFb.querySelector = () => makeEl("strong");
    const enBuilderPool = makeEl("div", { dataset: { enBuilderPool: "0" } });
    const enBuilderChips = [
      makeEl("button", { dataset: { enChunkIdx: "0" }, textContent: "We" }),
      makeEl("button", { dataset: { enChunkIdx: "1" }, textContent: "go" }),
    ];
    enBuilderPool.querySelectorAll = (sel) => (sel === "[data-en-chunk-idx]" ? enBuilderChips : []);
    enBuilderCard.querySelector = () => null;

    const ctaButtons = [
      ...["reading", "listen", "en_output", "speaking", "extensive"].map((k) =>
        makeEl("button", { className: "subtab-next-btn", dataset: { subtabNextGroup: "english", subtabNextFrom: k } })
      ),
      ...["jp_read", "jp_grammar", "jp_output", "jp_listen"].map((k) =>
        makeEl("button", { className: "subtab-next-btn", dataset: { subtabNextGroup: "japanese", subtabNextFrom: k } })
      ),
    ];
    const ctaByKey = new Map(ctaButtons.map((b) => [`${b.dataset.subtabNextGroup}:${b.dataset.subtabNextFrom}`, b]));
    const jpSubtabBtns = ["jp_read", "jp_grammar", "jp_output", "jp_listen"].map((k) =>
      makeEl("button", { className: "option-button", dataset: { subtabGroup: "japanese", subtabKey: k } })
    );
    const jpSubtabPanels = ["jp_read", "jp_grammar", "jp_output", "jp_listen"].map((k) =>
      makeEl("div", { dataset: { subtabPanel: "japanese", subtabKey: k }, hidden: k !== "jp_read" })
    );
    let scrollCalls = 0;

    const byId = {
      "daily-brief-config": makeEl("script", { textContent: JSON.stringify({ run_date: "2026-12-25", japanese_week: 1, japanese_level: "N5-starter", jp_stage: { stage_key: "N5-W1", label: "Week 1" } }) }),
      "panel-today": makeEl("section"),
      "panel-review": makeEl("section"),
      "panel-english": makeEl("section"),
      "panel-japanese": makeEl("section"),
      "panel-news": makeEl("section"),
      "next-action-title": makeEl("strong"),
      "next-action-desc": makeEl("p"),
      "next-action-btn": makeEl("button"),
      "progress-fill": makeEl("div"),
      "progress-label": makeEl("span"),
      "streak-count": makeEl("strong"),
      "streak-hint": makeEl("small"),
      "cloud-sync-pill": makeEl("span"),
      "cw-score-badge": cwScore,
      "cw-check-btn": cwCheckBtn,
    };
    const document = {
      visibilityState: "visible",
      body: makeEl("body"),
      activeElement: null,
      getElementById: (id) => byId[id] || null,
      querySelector(sel) {
        if (sel === '[data-en-builder-card="0"]') return enBuilderCard;
        if (sel === '[data-en-builder-slots="0"]') return enBuilderSlots;
        if (sel === '[data-en-builder-check="0"]') return enBuilderCheck;
        if (sel === '[data-en-builder-feedback="0"]') return enBuilderFb;
        if (sel === '[data-en-builder-pool="0"]') return enBuilderPool;
        return null;
      },
      querySelectorAll(sel) {
        if (sel === ".daily-check") return checkEls;
        if (sel === "[data-en-builder-card]") return options.withEnBuilder ? [enBuilderCard] : [];
        if (sel === ".cw-input") return options.withCw ? [cwInput] : [];
        if (sel === ".subtab-next-btn[data-subtab-next-group]") return ctaButtons;
        if (sel === '.option-button[data-subtab-group="japanese"]') return jpSubtabBtns;
        if (sel === '[data-subtab-panel="japanese"]') return jpSubtabPanels;
        return [];
      },
      createElement: (tag) => makeEl(tag),
      createDocumentFragment: () => makeEl("frag"),
      createTextNode: (t) => ({ textContent: t }),
      addEventListener() {},
    };
    const pendingFetches = [];
    const fetchFn = options.fetchFn
      ? (url, init) => options.fetchFn(url, init, pendingFetches)
      : async () => ({ ok: false, status: 503, json: async () => ({ configured: false }) });

    const sandbox = {
      window: null,
      document,
      localStorage,
      location: { protocol: options.protocol || "file:", hash: "" },
      history: { replaceState() {} },
      navigator: {},
      scrollTo() { scrollCalls += 1; },
      HTMLAudioElement: class {},
      fetch: fetchFn,
      setTimeout,
      clearTimeout,
      setInterval: () => 1,
      clearInterval() {},
      requestAnimationFrame: (fn) => fn(),
      console, Date, Math, JSON, Map, Set, WeakMap, WeakSet, Array, Object, Number, String, Boolean, RegExp, Error, Promise,
      encodeURIComponent, URL,
      Blob: class {}, FileReader: class {}, FormData: class {}, DataView, ArrayBuffer, SpeechSynthesisUtterance: class {},
    };
    sandbox.window = sandbox;
    sandbox.globalThis = sandbox;
    sandbox.__SYNC_MERGE__ = {
      parseTs: (v) => Number(Date.parse(v) || 0),
      mergeDailyProgress,
      computeEnInputProgress,
      computeEnBuilderProgress,
      computeToeflBandProfile,
      gradeJpBuilderOrder,
      shiftIsoDate,
      daysBetweenIsoDates,
      initFsrsState,
      previewFsrsIntervals,
      scheduleFsrsCard,
      archiveReviewCard,
      relearnReviewCard,
      getEffectiveReviewReps,
      compareReviewCards,
      mergeReviewCard,
      mergeReviewCardLists,
      escapeAnkiTsvField,
      buildAnkiTsv,
      resolveCardType,
      resolveCardSubKind,
      cleanMcqReference,
      recoverLegacyJpVocabOptions,
    };
    vm.runInNewContext(appSrc, sandbox, { filename: "app.js" });
    return {
      checkByKey,
      store,
      enBuilderChips,
      enBuilderCheck,
      cwInput,
      byId,
      ctaByKey,
      jpSubtabBtns,
      jpSubtabPanels,
      getScrollCalls: () => scrollCalls,
      pendingFetches,
    };
  }

  // 1. Every prefix of canonical NEXT_PRIORITY (4 EN tasks done -> nextKey === "jp_read") boots with zero errors!
  for (let n = 0; n <= nextPriority.length; n += 1) {
    const tasks = {};
    for (let i = 0; i < n; i += 1) tasks[nextPriority[i]] = true;
    const res = bootWithTasks(tasks);
    if (n === 4) {
      assert.equal(res.byId["next-action-title"].textContent, "日语词汇·读解");
    }
    if (n === 10) {
      assert.equal(res.byId["progress-label"].textContent, "今日进度 10 / 10");
      assert.equal(res.ctaByKey.get("english:reading").dataset.targetTab, "today");
      assert.equal(res.ctaByKey.get("japanese:jp_listen").dataset.targetTab, "today");
    }
  }

  // 2. Next-CTA states: in-progress secondary -> completed primary -> wrap-around skipped -> module done #today
  const hCta = bootWithTasks({ jp_read: true, jp_output: true });
  assert.equal(hCta.ctaByKey.get("japanese:jp_read").textContent, "本页已完成 · 前往 语法·拼句 →");
  assert.equal(hCta.ctaByKey.get("japanese:jp_read").classList.contains("is-primary"), true);
  assert.equal(hCta.ctaByKey.get("japanese:jp_grammar").textContent, "下一项：变形·造句 →");
  assert.equal(hCta.ctaByKey.get("japanese:jp_grammar").classList.contains("is-primary"), false);
  // jp_output done + jp_listen unfinished -> jumps to jp_listen
  assert.equal(hCta.ctaByKey.get("japanese:jp_output").dataset.targetSubtab, "jp_listen");
  // Click CTA switches subtab, updates ARIA, and scrolls to top
  const beforeScroll = hCta.getScrollCalls();
  hCta.ctaByKey.get("japanese:jp_read").dispatch("click");
  assert.equal(hCta.jpSubtabPanels.find((p) => p.dataset.subtabKey === "jp_grammar").hidden, false);
  assert.equal(hCta.jpSubtabBtns.find((b) => b.dataset.subtabKey === "jp_grammar").getAttribute("aria-selected"), "true");
  assert.ok(hCta.getScrollCalls() > beforeScroll);

  // Wrap-around: jp_listen done while jp_grammar was skipped -> jumps back to jp_grammar
  const hWrap = bootWithTasks({ jp_read: true, jp_output: true, jp_listen: true });
  assert.equal(hWrap.ctaByKey.get("japanese:jp_listen").textContent, "本页已完成 · 前往 语法·拼句 →");
  assert.equal(hWrap.ctaByKey.get("japanese:jp_listen").dataset.targetSubtab, "jp_grammar");

  // All 4 JP sub-tabs done -> module complete CTA points to today even if jp_vocab app check is still unchecked
  const hJpDone = bootWithTasks({ jp_read: true, jp_grammar: true, jp_output: true, jp_listen: true });
  assert.equal(hJpDone.ctaByKey.get("japanese:jp_grammar").textContent, "本模块已完成 · 返回今日打卡 →");
  assert.equal(hJpDone.ctaByKey.get("japanese:jp_grammar").dataset.targetTab, "today");

  // 3. Legacy keys (en_input/jp_input) hydrate seamlessly without overriding explicit resets or double-counting
  const hLegacy = bootWithTasks({ en_input: true, jp_input: true, en_listen: false, _reset_at: { en_listen: 5000 } });
  assert.equal(hLegacy.checkByKey.get("en_reading").checked, true);
  assert.equal(hLegacy.checkByKey.get("en_listen").checked, false);
  assert.equal(hLegacy.checkByKey.get("jp_read").checked, true);
  assert.equal(hLegacy.checkByKey.get("jp_listen").checked, true);
  assert.equal(hLegacy.byId["progress-label"].textContent, "今日进度 3 / 10");

  // 4. Accidental check -> immediate uncheck -> true completion via en_output (builder + writing done) + stale cloud response must stay checked!
  let resolveStaleUncheck = null;
  const h = bootWithTasks({}, {
    protocol: "https:",
    withEnBuilder: true,
    history: [{ id: "en_2026-12-25", completed_date: "2026-12-25", kind: "en" }],
    fetchFn(url, init) {
      if (String(url).includes("/api/sync") && (!init || !init.method || init.method === "GET")) {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ ok: true, daily: {} }) });
      }
      const body = init?.body ? JSON.parse(init.body) : {};
      if (body?.kind === "tasks" && body?.patch?.en_output === false) {
        return new Promise((resolve) => { resolveStaleUncheck = resolve; });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ ok: true, merged: { en_output: true, _updated_at: { en_output: body?.patch?._updated_at?.en_output || Date.now() } } }),
      });
    },
  });

  const cb = h.checkByKey.get("en_output");
  cb.checked = true;
  cb.dispatch("change");
  assert.equal(cb.checked, true);

  cb.checked = false;
  cb.dispatch("change");
  assert.equal(cb.checked, false);
  const afterUncheck = JSON.parse(h.store.get("db_tasks_2026-12-25"));
  assert.equal(afterUncheck.en_output, false);
  assert.ok(afterUncheck._reset_at?.en_output > 0);

  // Now finish final en_builder card with today's writing already saved -> must auto-check en_output & clear _reset_at!
  h.enBuilderChips[0].dispatch("click");
  h.enBuilderChips[1].dispatch("click");
  h.enBuilderCheck.dispatch("click");
  assert.equal(cb.checked, true);
  const afterComplete = JSON.parse(h.store.get("db_tasks_2026-12-25"));
  assert.equal(afterComplete.en_output, true);
  assert.equal(afterComplete._reset_at?.en_output, undefined);

  // Resolve the earlier out-of-order uncheck response -> must NOT revert cb.checked!
  if (resolveStaleUncheck) {
    resolveStaleUncheck({
      ok: true,
      status: 200,
      json: async () => ({
        ok: true,
        merged: { en_output: false, _reset_at: { en_output: afterUncheck._reset_at.en_output } },
      }),
    });
    await new Promise((r) => setTimeout(r, 20));
  }
  assert.equal(cb.checked, true);
  assert.equal(JSON.parse(h.store.get("db_tasks_2026-12-25")).en_output, true);

  // 5. Filling the final Complete-the-Words blank auto-checks en_reading (1:1 with reading sub-tab)
  const hCw = bootWithTasks({}, { withCw: true });
  hCw.cwInput.value = "test";
  hCw.cwInput.dispatch("input");
  assert.equal(hCw.checkByKey.get("en_reading").checked, true);
});

test("FSRS-5 scheduling: 4-rating monotonicity, same-day review, and smooth growth up to 365d without forced 90d graduation", () => {
  const freshCard = {
    id: "en_2026-12-20",
    kind: "en",
    prompt: "虽然很难，但我坚持下来了。",
    reference: "Although it was hard, I kept going.",
    completed_date: "2026-12-20",
    next_review_date: "2026-12-21",
    interval_days: 1,
    passed_count: 0,
    archived: false,
  };

  // New card preview is strictly monotonic across 1..4
  const p0 = previewFsrsIntervals(freshCard, "2026-12-21");
  assert.equal(p0[1].interval_days, 1);
  assert.ok(p0[1].fsrs_stability < p0[2].fsrs_stability);
  assert.ok(p0[2].fsrs_stability < p0[3].fsrs_stability);
  assert.ok(p0[3].fsrs_stability < p0[4].fsrs_stability);
  assert.ok(p0[1].interval_days <= p0[2].interval_days);
  assert.ok(p0[2].interval_days <= p0[3].interval_days);
  assert.ok(p0[3].interval_days <= p0[4].interval_days);
  assert.ok(p0[1].fsrs_difficulty >= p0[4].fsrs_difficulty);

  // scheduleFsrsCard matches preview exactly and increments fsrs_reps
  const c1 = scheduleFsrsCard(freshCard, 3, "2026-12-21", "2026-12-21T08:00:00.000Z");
  assert.equal(c1.fsrs_stability, p0[3].fsrs_stability);
  assert.equal(c1.fsrs_difficulty, p0[3].fsrs_difficulty);
  assert.equal(c1.interval_days, p0[3].interval_days);
  assert.equal(c1.next_review_date, p0[3].next_review_date);
  assert.equal(c1.fsrs_reps, 1);
  assert.equal(c1.fsrs_lapses, 0);
  assert.equal(c1.passed_count, 1);
  assert.equal(c1.last_review_date, "2026-12-21");
  assert.equal(c1.archived, false);

  // Invalid rating throws RangeError
  assert.throws(() => scheduleFsrsCard(c1, 5, "2026-12-25"), RangeError);
  assert.throws(() => scheduleFsrsCard(c1, 0, "2026-12-25"), RangeError);

  // Subsequent review after interval preserves monotonicity and grows stability
  const reviewDate = c1.next_review_date;
  const p1 = previewFsrsIntervals(c1, reviewDate);
  assert.ok(p1[1].fsrs_stability < p1[2].fsrs_stability);
  assert.ok(p1[2].fsrs_stability < p1[3].fsrs_stability);
  assert.ok(p1[3].fsrs_stability < p1[4].fsrs_stability);
  assert.ok(p1[3].fsrs_stability > c1.fsrs_stability);

  // Same-day review (elapsed === 0) uses short-term formula safely with no NaN
  const pSame = previewFsrsIntervals(c1, "2026-12-21");
  assert.ok(Number.isFinite(pSame[3].fsrs_stability) && pSame[3].fsrs_stability > 0);
  assert.ok(pSame[2].fsrs_stability <= pSame[3].fsrs_stability);
  assert.ok(pSame[3].fsrs_stability <= pSame[4].fsrs_stability);

  // Again increments fsrs_reps and fsrs_lapses, resets passed_count, shrinks stability & sets interval 1
  const lapsed = scheduleFsrsCard(c1, 1, reviewDate, "2026-12-24T09:00:00.000Z");
  assert.equal(lapsed.fsrs_reps, 2);
  assert.equal(lapsed.fsrs_lapses, 1);
  assert.equal(lapsed.passed_count, 0);
  assert.equal(lapsed.interval_days, 1);
  assert.equal(lapsed.next_review_date, shiftIsoDate(reviewDate, 1));
  assert.ok(lapsed.fsrs_stability <= c1.fsrs_stability);

  // No forced auto-archiving at 90 days stability; intervals grow smoothly up to FSRS_MAX_INTERVAL (365)
  let strong = { ...freshCard };
  let cursor = "2026-12-21";
  let passed90 = false;
  for (let i = 0; i < 10; i += 1) {
    strong = scheduleFsrsCard(strong, 4, cursor, `2026-12-21T0${i}:00:00.000Z`);
    assert.equal(strong.archived, false);
    assert.ok(strong.interval_days <= 365);
    assert.ok(strong.next_review_date && strong.next_review_date > cursor);
    if (strong.fsrs_stability >= 90) passed90 = true;
    cursor = strong.next_review_date;
  }
  assert.equal(passed90, true);
  assert.equal(strong.archived, false);
  assert.ok(strong.interval_days === 365);
  assert.equal(daysBetweenIsoDates(strong.last_review_date, strong.next_review_date), 365);

  // Manual archive sets archived=true and preserves FSRS metrics
  const manuallyArchived = archiveReviewCard(strong, "2027-01-05", "2027-01-05T10:00:00.000Z");
  assert.equal(manuallyArchived.archived, true);
  assert.equal(manuallyArchived.next_review_date, "");
  assert.equal(manuallyArchived.fsrs_reps, strong.fsrs_reps);
  assert.ok(manuallyArchived.updated_at > strong.updated_at);

  // Manual relearn keeps fsrs_reps & lapses monotonic and resets due date to today
  const relearned = relearnReviewCard(manuallyArchived, "2027-01-10", "2027-01-10T10:00:00.000Z");
  assert.equal(relearned.archived, false);
  assert.equal(relearned.fsrs_reps, strong.fsrs_reps);
  assert.equal(relearned.passed_count, 0);
  assert.equal(relearned.interval_days, 1);
  assert.equal(relearned.next_review_date, "2027-01-10");
  assert.ok(relearned.updated_at > manuallyArchived.updated_at);
});

test("FSRS legacy card migration initializes smoothly without losing progress", () => {
  const legacy = {
    id: "en_legacy_1",
    kind: "en",
    prompt: "老卡片测试",
    reference: "Legacy card test.",
    completed_date: "2026-12-01",
    next_review_date: "2026-12-22",
    interval_days: 14,
    passed_count: 3,
    archived: false,
  };
  const st = initFsrsState(legacy);
  assert.equal(st.is_new, false);
  assert.equal(st.fsrs_stability, 14);
  assert.equal(st.fsrs_reps, 3);
  assert.equal(st.fsrs_lapses, 0);
  assert.equal(st.last_review_date, "2026-12-08");
  assert.ok(st.fsrs_difficulty >= 1.0 && st.fsrs_difficulty <= 10.0);

  // Original legacy card object must remain unmutated
  assert.equal(legacy.fsrs_reps, undefined);
  assert.equal(legacy.passed_count, 3);
  assert.equal(legacy.interval_days, 14);

  // Scheduling a migrated legacy card preserves & increments its progress
  const next = scheduleFsrsCard(legacy, 3, "2026-12-22", "2026-12-22T08:00:00.000Z");
  assert.equal(next.fsrs_reps, 4);
  assert.equal(next.passed_count, 4);
  assert.ok(next.fsrs_stability > 14);
  assert.ok(next.interval_days > 14);
  assert.equal(daysBetweenIsoDates("2026-12-22", next.next_review_date), next.interval_days);
});

test("FSRS cross-device merge: Again lapse (higher fsrs_reps) defeats stale higher passed_count on both client & /api/sync", async () => {
  // Device B holds stale card with passed_count=4 (pre-FSRS or older session)
  const staleDeviceB = {
    id: "jp_merge_1",
    kind: "jp",
    prompt: "図書館で勉強します。",
    reference: "図書館で勉強します。",
    completed_date: "2026-12-01",
    next_review_date: "2027-01-01",
    interval_days: 30,
    passed_count: 4,
    archived: false,
    fsrs_stability: 30,
    fsrs_difficulty: 4.3,
    fsrs_reps: 4,
    fsrs_lapses: 0,
    last_review_date: "2026-12-02",
    updated_at: "2026-12-20T12:00:00.000Z",
  };
  // Device A clicks Again -> fsrs_reps becomes 5, passed_count drops to 0, interval shrinks to 1
  const afterAgainA = scheduleFsrsCard(staleDeviceB, 1, "2026-12-25", "2026-12-25T08:00:00.000Z");
  assert.equal(afterAgainA.fsrs_reps, 5);
  assert.equal(afterAgainA.passed_count, 0);
  assert.equal(afterAgainA.interval_days, 1);

  // Even if Device B has a newer wall-clock timestamp, monotonic fsrs_reps MUST win!
  const staleWithNewerClock = { ...staleDeviceB, updated_at: "2026-12-26T23:59:59.000Z" };
  assert.ok(compareReviewCards(afterAgainA, staleWithNewerClock) < 0);
  assert.ok(compareReviewCards(staleWithNewerClock, afterAgainA) > 0);
  const mergedList = mergeReviewCardLists([afterAgainA], [staleWithNewerClock]);
  assert.equal(mergedList[0].fsrs_reps, 5);
  assert.equal(mergedList[0].passed_count, 0);
  assert.equal(mergedList[0].interval_days, 1);
  assert.equal(mergedList[0].fsrs_lapses, 1);

  // Equal fsrs_reps breaks ties by updated_at (e.g. manual archive/relearn)
  const relearned = relearnReviewCard(afterAgainA, "2026-12-25", "2026-12-25T09:00:00.000Z");
  const archivedSameReps = archiveReviewCard(afterAgainA, "2026-12-25", "2026-12-25T08:30:00.000Z");
  assert.equal(mergeReviewCard(archivedSameReps, relearned).archived, false);

  // Verify /api/sync POST upsert_card and bulk_import both protect Again from stale overwrite
  const db = createMockDb();
  const r1 = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "upsert_card", card: afterAgainA }),
    }),
  });
  assert.equal(r1.status, 200);

  // Stale upsert_card must NOT overwrite afterAgainA
  const r2 = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "upsert_card", card: staleWithNewerClock }),
    }),
  });
  assert.equal(r2.status, 200);
  const r2Body = await r2.json();
  assert.equal(r2Body.card.fsrs_reps, 5);
  assert.equal(r2Body.card.passed_count, 0);

  // Stale bulk_import must NOT overwrite afterAgainA
  const r3 = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "bulk_import", history: [staleWithNewerClock] }),
    }),
  });
  assert.equal(r3.status, 200);

  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-25"),
  });
  const body = await getResp.json();
  const saved = body.history.find((c) => c.id === "jp_merge_1");
  assert.ok(saved);
  assert.equal(saved.fsrs_reps, 5);
  assert.equal(saved.fsrs_lapses, 1);
  assert.equal(saved.passed_count, 0);
  assert.equal(saved.interval_days, 1);
  assert.equal(saved.last_review_date, "2026-12-25");
  assert.equal(saved.fsrs_stability, afterAgainA.fsrs_stability);
  assert.equal(saved.fsrs_difficulty, afterAgainA.fsrs_difficulty);
});

test("D1 incremental migration adds only the 5 missing FSRS columns outside db.batch()", async () => {
  const fsrsSync = await import("../functions/api/sync.js?test-fsrs-mig=1");
  const baseDb = createMockDb();
  const alterSqls = [];
  const migDb = {
    async batch(stmts) {
      for (const s of stmts) {
        assert.equal(String(s.sql || "").toUpperCase().includes("PRAGMA"), false);
      }
      return baseDb.batch(stmts);
    },
    prepare(sql) {
      const s = String(sql);
      if (s.includes("PRAGMA table_info(review_cards)")) {
        return {
          async all() {
            return {
              results: [
                { name: "id" },
                { name: "japanese_week" },
                { name: "japanese_level" },
                { name: "writing_mode" },
                { name: "scenario_text" },
              ],
            };
          },
        };
      }
      if (s.startsWith("ALTER TABLE")) {
        alterSqls.push(s);
        return {
          bind() { return this; },
          async run() {
            if (s.includes("last_review_date")) {
              const err = new Error("D1_ERROR");
              err.cause = new Error("SQLITE_ERROR: duplicate column name: last_review_date");
              throw err;
            }
            return { success: true, meta: { changes: 0 } };
          },
        };
      }
      return baseDb.prepare(sql);
    },
  };
  const resp = await fsrsSync.onRequestGet({
    env: { DB: migDb },
    request: new Request("https://example.test/api/sync?date=2026-12-25"),
  });
  assert.equal(resp.status, 200);
  assert.equal(migDb && alterSqls.length, 9);
  for (const col of ["card_type", "sub_kind", "reference_kana", "card_payload", "fsrs_stability", "fsrs_difficulty", "fsrs_reps", "fsrs_lapses", "last_review_date"]) {
    assert.ok(alterSqls.some((sql) => sql.includes(col)), `Expected ALTER for ${col}`);
  }
});

test("buildAnkiTsv escapes tabs, newlines, and HTML entities cleanly for Anki UTF-8 import", () => {
  assert.deepEqual(buildAnkiTsv([]), { tsv: "", count: 0 });
  assert.equal(escapeAnkiTsvField("a\tb\r\nc <d> & e\nf"), "a b<br>c &lt;d&gt; &amp; e<br>f");

  const { tsv, count } = buildAnkiTsv([
    {
      id: "jp_1",
      kind: "jp",
      japanese_level: "N5-starter",
      prompt: "我每天\t在图书馆看书。\n注意助词。",
      reference: "毎日図書館で\t本を読みます。\r\n<polite>",
      hint_note: "場所 + で\t宾语 + を",
    },
    {
      id: "en_essay_1",
      kind: "en",
      writing_mode: "essay",
      prompt: "Write an email to Prof. <Lee>",
      reference: "Dear Prof. Lee,\nThank you for your guidance.",
      hint_note: "正式开头 & 礼貌结语",
    },
  ]);
  assert.equal(count, 2);
  assert.equal(tsv.startsWith("#separator:tab\n#html:true\n#tags column:3\n"), true);
  assert.equal(tsv.charCodeAt(0) === 0xfeff, false);

  const lines = tsv.trimEnd().split("\n");
  assert.equal(lines.length, 5);

  const row1 = lines[3].split("\t");
  assert.equal(row1.length, 3);
  assert.equal(row1[0], "[日语·N5] 我每天 在图书馆看书。<br>注意助词。");
  assert.equal(row1[1], "毎日図書館で 本を読みます。<br>&lt;polite&gt;<br><small>提示：場所 + で 宾语 + を</small>");
  assert.equal(row1[2], "daily-brief::jp::writing n5");

  const row2 = lines[4].split("\t");
  assert.equal(row2.length, 3);
  assert.equal(row2[0], "[英语·写作] Write an email to Prof. &lt;Lee&gt;");
  assert.equal(row2[1], "Dear Prof. Lee,<br>Thank you for your guidance.<br><small>提示：正式开头 &amp; 礼貌结语</small>");
  assert.equal(row2[2], "daily-brief::en::writing essay");

  const atomicRes = buildAnkiTsv([
    { id: "en_cw_1", kind: "en", card_type: "atomic", sub_kind: "en_cw", prompt: "We need to pre___ data.", reference: "predict" },
    { id: "jp_cloze_1", kind: "jp", card_type: "atomic", sub_kind: "jp_cloze", prompt: "駅（___）行きます。", reference: "駅へ行きます。" },
  ]);
  const aLines = atomicRes.tsv.trimEnd().split("\n");
  assert.equal(aLines[3].split("\t")[2], "daily-brief::en::cw");
  assert.equal(aLines[4].split("\t")[2], "daily-brief::jp::cloze");
});

test("card_type and sub_kind survive /api/sync round-trip and legacy cards default cleanly", async () => {
  const db = createMockDb();
  await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "bulk_import",
        history: [
          {
            id: "en_cw_2026-12-27_predict",
            kind: "en",
            card_type: "atomic",
            sub_kind: "en_cw",
            prompt: "Scientists pre___ rapid warming.",
            reference: "predict",
            completed_date: "2026-12-27",
            next_review_date: "2026-12-28",
          },
          {
            id: "en_legacy_no_meta",
            kind: "en",
            prompt: "旧版造句卡",
            reference: "Legacy writing card.",
            completed_date: "2026-12-20",
            next_review_date: "2026-12-27",
          },
        ],
      }),
    }),
  });
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-27"),
  });
  const body = await getResp.json();
  const atomicCard = body.history.find((c) => c.id === "en_cw_2026-12-27_predict");
  const legacyCard = body.history.find((c) => c.id === "en_legacy_no_meta");
  assert.equal(atomicCard.card_type, "atomic");
  assert.equal(atomicCard.sub_kind, "en_cw");
  assert.equal(resolveCardType(legacyCard), "writing");
  assert.equal(resolveCardSubKind(legacyCard), "en_translation");
});

test("en_metrics weak-item caps retain up to 50 unique entries across wrong_tags, wrong_words, and red_words", () => {
  const tagsA = Array.from({ length: 30 }, (_, i) => `[Tag${i}]`);
  const tagsB = Array.from({ length: 30 }, (_, i) => `[Tag${i + 20}]`);
  const words = Array.from({ length: 55 }, (_, i) => `word${i}`);
  const merged = mergeDailyProgress(
    "en_metrics",
    {
      reading: { done: 4, correct: 0, total: 4, wrong_tags: tagsA },
      cw: { done: 10, correct: 0, total: 10, wrong_words: words.slice(0, 35) },
      speaking: { band: 3.5, pron_score: 60, red_words: words.slice(0, 30) },
    },
    {
      reading: { done: 4, correct: 0, total: 4, wrong_tags: tagsB },
      cw: { done: 10, correct: 0, total: 10, wrong_words: words.slice(30) },
      speaking: { band: 4.0, pron_score: 70, red_words: words.slice(25) },
    }
  );
  assert.equal(merged.reading.wrong_tags.length, 50);
  assert.equal(merged.cw.wrong_words.length, 50);
  assert.equal(merged.speaking.red_words.length, 50);
  assert.equal(merged.cw.wrong_words[49], "word54");
});

test("reference_kana survives /api/sync round-trip and legacy cards omit it cleanly", async () => {
  const db = createMockDb();
  await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "bulk_import",
        history: [
          {
            id: "jp_kana_roundtrip_1",
            kind: "jp",
            card_type: "writing",
            sub_kind: "jp_translation",
            prompt: "我每天坐电车去学校。",
            reference: "毎日電車で学校へ行きます。",
            reference_kana: "まいにちでんしゃでがっこうへいきます。",
            completed_date: "2026-12-27",
            next_review_date: "2026-12-28",
          },
          {
            id: "jp_legacy_no_kana",
            kind: "jp",
            prompt: "旧版日语卡片",
            reference: "駅へ行きます。（えきへいきます。）",
            completed_date: "2026-12-20",
            next_review_date: "2026-12-27",
          },
        ],
      }),
    }),
  });
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-27"),
  });
  const body = await getResp.json();
  const withKana = body.history.find((c) => c.id === "jp_kana_roundtrip_1");
  const withoutKana = body.history.find((c) => c.id === "jp_legacy_no_kana");
  assert.equal(withKana.reference, "毎日電車で学校へ行きます。");
  assert.equal(withKana.reference_kana, "まいにちでんしゃでがっこうへいきます。");
  assert.equal(Object.hasOwn(withoutKana, "reference_kana"), false);
});

test("trans_done syncs via /api/sync daily_patch and merges across devices", async () => {
  const db = createMockDb();
  const r1 = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "daily_patch",
        date: "2026-12-28",
        kind: "trans_done",
        patch: { jp_0: "checkin" },
      }),
    }),
  });
  assert.equal(r1.status, 200);
  const r2 = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "daily_patch",
        date: "2026-12-28",
        kind: "trans_done",
        patch: { jp_1: "review_4d" },
      }),
    }),
  });
  assert.equal(r2.status, 200);
  const body = await r2.json();
  assert.equal(body.merged.jp_0, "checkin");
  assert.equal(body.merged.jp_1, "review_4d");
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-28"),
  });
  const getBody = await getResp.json();
  assert.equal(getBody.daily.trans_done.jp_0, "checkin");
  assert.equal(getBody.daily.trans_done.jp_1, "review_4d");
});

test("reset_en_metrics deletes all en_metrics rows, sets tombstone, and preserves tasks/jp_metrics", async () => {
  const db = createMockDb({
    "owner:2026-12-27:en_metrics": { reading: { done: 4, correct: 2, total: 4 } },
    "owner:2026-12-28:en_metrics": { listening: { done: 4, correct: 3, total: 4 } },
    "owner:2026-12-28:tasks": { en_reading: true },
    "owner:2026-12-28:jp_metrics": { vocab: { done: 4, correct: 4, total: 4 } },
  });
  const resetResp = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "reset_en_metrics" }),
    }),
  });
  assert.equal(resetResp.status, 200);
  const resetBody = await resetResp.json();
  assert.equal(resetBody.ok, true);
  assert.ok(typeof resetBody.en_metrics_reset_at === "string" && resetBody.en_metrics_reset_at.length > 0);

  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-28"),
  });
  const getBody = await getResp.json();
  assert.equal(getBody.recent_en_metrics.length, 0);
  assert.equal(getBody.en_metrics_reset_at, resetBody.en_metrics_reset_at);
  assert.equal(getBody.daily.tasks.en_reading, true);
  assert.equal(getBody.recent_jp_metrics.length, 1);
});

test("cleanMcqReference, recoverLegacyJpVocabOptions, and buildAnkiTsv jp_vocab options", async () => {
  assert.equal(cleanMcqReference("B 中"), "中");
  assert.equal(cleanMcqReference("B\n  中"), "中");
  assert.equal(cleanMcqReference("食べます"), "食べます");

  assert.deepEqual(
    recoverLegacyJpVocabOptions(
      "B 中",
      "本棚在房间里，用「部屋の中に」；「上／下／前」表示具体方位，与句意不自然。"
    ),
    ["中", "上", "下", "前"]
  );
  assert.deepEqual(
    recoverLegacyJpVocabOptions("A 静か", "A「静か」正确；B「高い」贵；C「安い」便宜；D「古い」旧"),
    ["静か", "高い", "安い", "古い"]
  );
  assert.equal(recoverLegacyJpVocabOptions("B 中", "这是一段没有选项列表的普通解析。"), null);

  const { tsv, count } = buildAnkiTsv([
    {
      id: "jp_vocab_1",
      kind: "jp",
      card_type: "atomic",
      sub_kind: "jp_vocab",
      prompt: "わたしの部屋の（ ）に小さい本棚があります。",
      reference: "B 中",
      hint_note: "本棚在房间里",
      card_payload: { type: "mcq", options: ["上", "中", "下", "前"], answer_index: 1 },
    },
  ]);
  assert.equal(count, 1);
  const row = tsv.trim().split("\n")[3];
  const [front, back, tags] = row.split("\t");
  assert.ok(front.includes("A. 上 / B. 中 / C. 下 / D. 前"));
  assert.equal(back.startsWith("中<br>"), true);
  assert.equal(back.includes("B 中"), false);
  assert.ok(tags.includes("daily-brief::jp::vocab"));

  // Round-trip card_payload through /api/sync
  const db = createMockDb();
  const payloadObj = { type: "mcq", options: ["上", "中", "下", "前"], answer_index: 1 };
  const postResp = await onRequestPost({
    env: { DB: db },
    request: new Request("https://example.test/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "upsert_card",
        card: {
          id: "jp_vocab_payload_rt",
          kind: "jp",
          card_type: "atomic",
          sub_kind: "jp_vocab",
          prompt: "わたしの部屋の（ ）に小さい本棚があります。",
          reference: "中",
          card_payload: payloadObj,
          completed_date: "2026-12-28",
          next_review_date: "2026-12-29",
        },
      }),
    }),
  });
  assert.equal(postResp.status, 200);
  const getResp = await onRequestGet({
    env: { DB: db },
    request: new Request("https://example.test/api/sync?date=2026-12-28"),
  });
  const body = await getResp.json();
  const rtCard = body.history.find((c) => c.id === "jp_vocab_payload_rt");
  assert.deepEqual(rtCard.card_payload, payloadObj);
});
