function isPlainObj(val) {
  return Boolean(val) && typeof val === "object" && !Array.isArray(val);
}

export function parseTs(val) {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  if (typeof val === "string" && val.trim()) {
    const asNum = Number(val);
    if (Number.isFinite(asNum)) return asNum;
    const parsed = Date.parse(val);
    if (Number.isFinite(parsed)) return parsed;
  }
  return 0;
}

function isEmptyEntry(val) {
  if (val === undefined || val === null || val === "") return true;
  if (Array.isArray(val) && val.length === 0) return true;
  return false;
}

/**
 * Field-level idempotent concurrent merge for Cloudflare D1 daily_progress rows.
 * Preserves completed state across out-of-order/stale clients unless an explicit newer reset exists.
 */
export function mergeDailyProgress(kind, existingObj, incomingObj) {
  const existing = isPlainObj(existingObj) ? existingObj : {};
  const incoming = isPlainObj(incomingObj) ? incomingObj : {};

  if (kind === "tasks") {
    const merged = {};
    const existingUpdatedMap = isPlainObj(existing._updated_at) ? existing._updated_at : {};
    const incomingUpdatedMap = isPlainObj(incoming._updated_at) ? incoming._updated_at : {};
    const existingResetMap = isPlainObj(existing._reset_at) ? existing._reset_at : {};
    const incomingResetMap = isPlainObj(incoming._reset_at) ? incoming._reset_at : {};
    const updatedOut = {};
    const resetOut = {};

    const keys = new Set([
      ...Object.keys(existing).filter((k) => !k.startsWith("_") && k !== "updated_at" && k !== "reset_at"),
      ...Object.keys(incoming).filter((k) => !k.startsWith("_") && k !== "updated_at" && k !== "reset_at"),
    ]);

    for (const k of keys) {
      const oldVal = Boolean(existing[k]);
      const hasIncoming = incoming[k] !== undefined;
      const newVal = hasIncoming ? Boolean(incoming[k]) : false;

      const existingTs = Math.max(
        parseTs(existingUpdatedMap[k]),
        parseTs(existing.updated_at)
      );
      const oldResetTs = parseTs(existingResetMap[k]);
      const incomingUpdatedTs = Math.max(
        parseTs(incomingUpdatedMap[k]),
        parseTs(incoming.updated_at)
      );
      const explicitResetTs = Math.max(
        parseTs(incomingResetMap[k]),
        parseTs(incoming.reset_at)
      );
      const hasExplicitReset =
        hasIncoming &&
        incoming[k] === false &&
        (incomingResetMap[k] !== undefined || incoming.reset_at !== undefined) &&
        explicitResetTs > existingTs;

      if (hasExplicitReset) {
        merged[k] = false;
        resetOut[k] = explicitResetTs;
        if (existingTs > 0) updatedOut[k] = existingTs;
      } else if (
        !oldVal &&
        newVal &&
        oldResetTs > 0 &&
        incomingUpdatedTs > 0 &&
        incomingUpdatedTs <= oldResetTs
      ) {
        merged[k] = false;
        resetOut[k] = oldResetTs;
        if (existingTs > 0) updatedOut[k] = existingTs;
      } else {
        const completed = oldVal || newVal;
        merged[k] = completed;
        const bestTs = Math.max(existingTs, incomingUpdatedTs);
        if (completed && bestTs > 0) updatedOut[k] = bestTs;
        if (oldResetTs > 0 && !(completed && bestTs > oldResetTs)) {
          resetOut[k] = oldResetTs;
        }
      }
    }

    if (Object.keys(updatedOut).length) merged._updated_at = updatedOut;
    if (Object.keys(resetOut).length) merged._reset_at = resetOut;
    return merged;
  }

  if (kind === "jp_drill") {
    const merged = { ...existing };
    for (const [k, v] of Object.entries(incoming)) {
      if (k === "solved" || k === "correct" || k === "rounds_completed") continue;
      if (v !== undefined) merged[k] = v;
    }
    for (const field of ["solved", "correct", "rounds_completed"]) {
      const prev = Number(existing[field] || 0);
      const next = Number(incoming[field] || 0);
      merged[field] = Math.max(
        Number.isFinite(prev) ? prev : 0,
        Number.isFinite(next) ? next : 0
      );
    }
    return merged;
  }

  if (kind === "drafts") {
    const merged = {};
    const existingTsMap = isPlainObj(existing._ts) ? existing._ts : {};
    const incomingTsMap = isPlainObj(incoming._ts) ? incoming._ts : {};
    const tsOut = {};
    const keys = new Set([
      ...Object.keys(existing).filter((k) => !k.startsWith("_") && k !== "updated_at"),
      ...Object.keys(incoming).filter((k) => !k.startsWith("_") && k !== "updated_at"),
    ]);

    for (const k of keys) {
      const hasOld = existing[k] !== undefined;
      const hasNew = incoming[k] !== undefined;
      const oldTs = Math.max(parseTs(existingTsMap[k]), parseTs(existing.updated_at));
      const newTs = Math.max(parseTs(incomingTsMap[k]), parseTs(incoming.updated_at));

      if (!hasNew) {
        merged[k] = existing[k];
        if (oldTs > 0) tsOut[k] = oldTs;
      } else if (!hasOld) {
        merged[k] = incoming[k];
        if (newTs > 0) tsOut[k] = newTs;
      } else if (newTs > oldTs) {
        merged[k] = incoming[k];
        tsOut[k] = newTs;
      } else if (oldTs > newTs) {
        merged[k] = existing[k];
        tsOut[k] = oldTs;
      } else {
        merged[k] = !isEmptyEntry(incoming[k]) ? incoming[k] : existing[k];
        if (Math.max(oldTs, newTs) > 0) tsOut[k] = Math.max(oldTs, newTs);
      }
    }
    if (Object.keys(tsOut).length) merged._ts = tsOut;
    return merged;
  }

  if (kind === "en_metrics") {
    const merged = { ...existing };
    const mergeUniqueCap = (a, b, cap = 20) => {
      const out = [];
      const seen = new Set();
      for (const list of [Array.isArray(a) ? a : [], Array.isArray(b) ? b : []]) {
        for (const raw of list) {
          const val = String(raw ?? "").trim();
          if (!val) continue;
          const key = val.toLowerCase();
          if (seen.has(key)) continue;
          seen.add(key);
          out.push(val);
        }
      }
      return out.slice(-cap);
    };
    const numMax = (a, b) => Math.max(Number(a || 0) || 0, Number(b || 0) || 0);
    for (const secKey of ["reading", "listening", "cw", "builder"]) {
      const prev = isPlainObj(existing[secKey]) ? existing[secKey] : {};
      const next = isPlainObj(incoming[secKey]) ? incoming[secKey] : null;
      if (!next) continue;
      const out = {
        done: numMax(prev.done, next.done),
        correct: numMax(prev.correct, next.correct),
        total: numMax(prev.total, next.total),
      };
      if (prev.wrong_tags || next.wrong_tags) {
        out.wrong_tags = mergeUniqueCap(prev.wrong_tags, next.wrong_tags, 20);
      }
      if (prev.wrong_words || next.wrong_words) {
        out.wrong_words = mergeUniqueCap(prev.wrong_words, next.wrong_words, 20);
      }
      merged[secKey] = out;
    }
    if (isPlainObj(incoming.writing)) {
      const prevW = isPlainObj(existing.writing) ? existing.writing : {};
      const nextW = incoming.writing;
      const nextBand = Number(nextW.band);
      const prevBand = Number(prevW.band);
      merged.writing = {
        ...prevW,
        ...nextW,
        band: Number.isFinite(nextBand) && nextBand > 0
          ? nextBand
          : (Number.isFinite(prevBand) && prevBand > 0 ? prevBand : 0),
        mode: String(nextW.mode || prevW.mode || "translation"),
      };
    }
    if (isPlainObj(incoming.speaking)) {
      const prevS = isPlainObj(existing.speaking) ? existing.speaking : {};
      const nextS = incoming.speaking;
      const nextBand = Number(nextS.band);
      const prevBand = Number(prevS.band);
      merged.speaking = {
        ...prevS,
        ...nextS,
        band: Number.isFinite(nextBand) && nextBand > 0
          ? nextBand
          : (Number.isFinite(prevBand) && prevBand > 0 ? prevBand : 0),
        pron_score: numMax(prevS.pron_score, nextS.pron_score),
        red_words: mergeUniqueCap(prevS.red_words, nextS.red_words, 20),
      };
    }
    return merged;
  }

  if (kind === "news_state") {
    const capMapNewest = (mapObj, limit) =>
      Object.fromEntries(
        Object.entries(mapObj)
          .filter(([u, ts]) => Boolean(u) && Number(ts) > 0)
          .sort((a, b) => Number(b[1]) - Number(a[1]))
          .slice(0, limit)
      );
    const sanitizeSaved = (raw) => {
      if (!isPlainObj(raw)) return null;
      const url = String(raw.url || "").trim().slice(0, 320);
      if (!url) return null;
      const rawTerms = Array.isArray(raw.key_terms) ? raw.key_terms : [];
      const keyTerms = rawTerms
        .map((t) => String(t || "").trim().slice(0, 48))
        .filter(Boolean)
        .slice(0, 2);
      const ts = parseTs(raw.updated_at) || parseTs(raw.saved_at) || 1;
      return {
        url,
        title: String(raw.title || "").trim().slice(0, 140),
        original_title: String(raw.original_title || "").trim().slice(0, 160),
        category: String(raw.category || "").trim().slice(0, 24),
        why_it_matters: String(raw.why_it_matters || "").trim().slice(0, 200),
        key_terms: keyTerms,
        saved_at: String(raw.saved_at || "").trim().slice(0, 10),
        updated_at: ts,
      };
    };

    const removed = {};
    for (const src of [existing, incoming]) {
      const rm = isPlainObj(src.removed_saved) ? src.removed_saved : {};
      for (const [u, ts] of Object.entries(rm)) {
        const key = String(u || "").trim().slice(0, 320);
        const val = parseTs(ts);
        if (key && val > 0 && val > (removed[key] || 0)) removed[key] = val;
      }
    }

    const savedMap = new Map();
    for (const src of [existing, incoming]) {
      const list = Array.isArray(src.saved) ? src.saved : [];
      for (const rawItem of list) {
        const item = sanitizeSaved(rawItem);
        if (!item) continue;
        const prev = savedMap.get(item.url);
        if (!prev || item.updated_at >= prev.updated_at) {
          savedMap.set(item.url, item);
        }
      }
    }

    const keptSaved = [];
    for (const item of savedMap.values()) {
      const rmTs = removed[item.url] || 0;
      if (rmTs >= item.updated_at) continue;
      if (rmTs > 0 && item.updated_at > rmTs) delete removed[item.url];
      keptSaved.push(item);
    }
    keptSaved.sort((a, b) => Number(b.updated_at) - Number(a.updated_at));
    const savedOut = keptSaved.slice(0, 40);

    const readMap = {};
    const unreadMap = {};
    const ingestReadMap = (src) => {
      if (isPlainObj(src.read_map)) {
        for (const [u, ts] of Object.entries(src.read_map)) {
          const key = String(u || "").trim().slice(0, 320);
          const val = parseTs(ts) || 1;
          if (key && val > (readMap[key] || 0)) readMap[key] = val;
        }
      }
      if (Array.isArray(src.read)) {
        for (const rawU of src.read) {
          const key = String(rawU || "").trim().slice(0, 320);
          if (key && !(readMap[key] > 0)) readMap[key] = 1;
        }
      }
      if (isPlainObj(src.unread_map)) {
        for (const [u, ts] of Object.entries(src.unread_map)) {
          const key = String(u || "").trim().slice(0, 320);
          const val = parseTs(ts) || 1;
          if (key && val > (unreadMap[key] || 0)) unreadMap[key] = val;
        }
      }
    };
    ingestReadMap(existing);
    ingestReadMap(incoming);

    for (const [u, uTs] of Object.entries(unreadMap)) {
      const rTs = readMap[u] || 0;
      if (uTs >= rTs) delete readMap[u];
      else delete unreadMap[u];
    }

    let readOut = capMapNewest(readMap, 120);
    let unreadOut = capMapNewest(unreadMap, 60);
    let removedOut = capMapNewest(removed, 100);
    let out = {
      saved: savedOut,
      removed_saved: removedOut,
      read_map: readOut,
      unread_map: unreadOut,
    };

    const trimOldest = (obj, dropCount) =>
      Object.fromEntries(
        Object.entries(obj)
          .sort((a, b) => Number(b[1]) - Number(a[1]))
          .slice(0, Math.max(0, Object.keys(obj).length - dropCount))
      );
    while (JSON.stringify(out).length > 21000 && Object.keys(readOut).length > 0) {
      readOut = trimOldest(readOut, Math.min(10, Object.keys(readOut).length));
      out = { saved: savedOut, removed_saved: removedOut, read_map: readOut, unread_map: unreadOut };
    }
    while (JSON.stringify(out).length > 21000 && Object.keys(removedOut).length > 0) {
      removedOut = trimOldest(removedOut, Math.min(10, Object.keys(removedOut).length));
      out = { saved: savedOut, removed_saved: removedOut, read_map: readOut, unread_map: unreadOut };
    }
    while (JSON.stringify(out).length > 21000 && Object.keys(unreadOut).length > 0) {
      unreadOut = trimOldest(unreadOut, Math.min(10, Object.keys(unreadOut).length));
      out = { saved: savedOut, removed_saved: removedOut, read_map: readOut, unread_map: unreadOut };
    }
    return out;
  }

  if (kind === "jp_metrics") {
    const merged = { ...existing };
    const prevTs = parseTs(existing.updated_at);
    const nextTs = parseTs(incoming.updated_at);
    const incomingStage = String(incoming.stage_key || "").trim();
    const existingStage = String(existing.stage_key || "").trim();
    if (incomingStage && (!existingStage || nextTs >= prevTs)) {
      merged.stage_key = incomingStage;
    } else if (existingStage) {
      merged.stage_key = existingStage;
    }
    const numMax = (a, b) => Math.max(Number(a || 0) || 0, Number(b || 0) || 0);
    for (const secKey of ["vocab", "reading", "listening", "phon", "builder", "cloze"]) {
      const prev = isPlainObj(existing[secKey]) ? existing[secKey] : {};
      const next = isPlainObj(incoming[secKey]) ? incoming[secKey] : null;
      if (!next) continue;
      const prevDone = Number(prev.done || 0) || 0;
      const nextDone = Number(next.done || 0) || 0;
      const prevOk = Number(prev.correct || 0) || 0;
      const nextOk = Number(next.correct || 0) || 0;
      merged[secKey] = {
        done: numMax(prevDone, nextDone),
        correct: nextDone > prevDone ? nextOk : prevDone > nextDone ? prevOk : Math.max(prevOk, nextOk),
        total: numMax(prev.total, next.total),
      };
    }
    const bestTs = Math.max(prevTs, nextTs);
    if (bestTs > 0) merged.updated_at = bestTs;
    return merged;
  }

  if (kind === "bugs" || kind === "warmup") {
    const merged = { ...existing };
    for (const [k, v] of Object.entries(incoming)) {
      if (k.startsWith("_") || k === "updated_at" || k === "reset_at") continue;
      if (typeof v === "boolean" || typeof existing[k] === "boolean") {
        merged[k] = Boolean(existing[k]) || Boolean(v);
      } else if (v !== undefined) {
        merged[k] = v;
      }
    }
    return merged;
  }

  if (kind === "cw") {
    const existingResetTs = parseTs(existing.reset_at);
    const incomingResetTs = parseTs(incoming.reset_at);
    const existingUpdTs = parseTs(existing.updated_at);
    const incomingUpdTs = parseTs(incoming.updated_at);
    const explicitClear =
      incoming.answers === null ||
      (incomingResetTs > 0 && incomingResetTs >= Math.max(existingUpdTs, existingResetTs));
    if (explicitClear) {
      const ts = Math.max(incomingResetTs, incomingUpdTs, Date.now());
      return {
        answers: {},
        checked: false,
        reset_at: incomingResetTs > 0 ? incomingResetTs : ts,
        updated_at: ts,
      };
    }
    if (existingResetTs > 0 && (incomingUpdTs === 0 || incomingUpdTs <= existingResetTs)) {
      return {
        answers: isPlainObj(existing.answers) ? { ...existing.answers } : {},
        checked: Boolean(existing.checked),
        reset_at: existingResetTs,
        ...(existingUpdTs > 0 ? { updated_at: existingUpdTs } : {}),
      };
    }
    const prevAns = isPlainObj(existing.answers) ? existing.answers : {};
    const nextAns = isPlainObj(incoming.answers) ? incoming.answers : {};
    const mergedAns = { ...prevAns };
    for (const [k, v] of Object.entries(nextAns)) {
      if (v === undefined || v === null) continue;
      const val = String(v);
      if (isEmptyEntry(mergedAns[k]) && !isEmptyEntry(val)) {
        mergedAns[k] = val;
      } else if (!isEmptyEntry(val) && incomingUpdTs > existingUpdTs) {
        mergedAns[k] = val;
      }
    }
    const out = {
      answers: mergedAns,
      checked: Boolean(existing.checked) || Boolean(incoming.checked),
    };
    if (existingResetTs > 0) out.reset_at = existingResetTs;
    const bestTs = Math.max(existingUpdTs, incomingUpdTs);
    if (bestTs > 0) out.updated_at = bestTs;
    return out;
  }

  // quiz, blanks, phon, en_builder, jp_builder, jp_cloze:
  // preserve existing answers; incoming fills missing/empty slots (explicit null clears builders).
  const allowBuilderReset = kind === "jp_builder" || kind === "en_builder";
  const merged = { ...existing };
  for (const [k, v] of Object.entries(incoming)) {
    if (k.startsWith("_") || k === "updated_at" || k === "reset_at") continue;
    if (allowBuilderReset && v === null) {
      delete merged[k];
    } else if (isEmptyEntry(merged[k]) && !isEmptyEntry(v)) {
      merged[k] = v;
    }
  }
  return merged;
}

/**
 * Pure progress calculator for English input task, guarding listening_blanks === [] / null / undefined.
 */
export function computeEnInputProgress(input = {}) {
  const safe = isPlainObj(input) ? input : {};
  const toNonNegInt = (val) => {
    const n = Number(val);
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
  };
  const listenTotal = toNonNegInt(safe.listenTotal);
  const listenDone = Math.min(toNonNegInt(safe.listenDone), listenTotal);
  const blanksFromArray = Array.isArray(safe.listeningBlanks)
    ? safe.listeningBlanks.length
    : 0;
  const blankTotal =
    safe.blankTotal !== undefined ? toNonNegInt(safe.blankTotal) : blanksFromArray;
  const blankDone = blankTotal > 0 ? Math.min(toNonNegInt(safe.blankDone), blankTotal) : 0;
  const readTotal = toNonNegInt(safe.readTotal);
  const readDone = Math.min(toNonNegInt(safe.readDone), readTotal);
  const cwTotal = toNonNegInt(safe.cwTotal);
  const cwDone = cwTotal > 0 ? Math.min(toNonNegInt(safe.cwDone), cwTotal) : 0;

  const total = listenTotal + blankTotal + readTotal + cwTotal;
  const done = listenDone + blankDone + readDone + cwDone;
  const ratio = total > 0 ? done / total : 0;
  const allDone =
    total > 0 &&
    listenDone === listenTotal &&
    (blankTotal === 0 || blankDone === blankTotal) &&
    readDone === readTotal &&
    (cwTotal === 0 || cwDone === cwTotal);

  return {
    listenDone,
    listenTotal,
    blankDone,
    blankTotal,
    readDone,
    readTotal,
    cwDone,
    cwTotal,
    done,
    total,
    ratio,
    allDone,
  };
}

export function computeEnBuilderProgress(input = {}) {
  const safe = isPlainObj(input) ? input : {};
  const totalRaw = Number(safe.total);
  const doneRaw = Number(safe.done);
  const total = Number.isFinite(totalRaw) && totalRaw > 0 ? Math.floor(totalRaw) : 0;
  const done = Math.min(
    Number.isFinite(doneRaw) && doneRaw > 0 ? Math.floor(doneRaw) : 0,
    total
  );
  return {
    done,
    total,
    allDone: total > 0 && done === total,
  };
}

const JP_BARE_PARTICLES = new Set([
  "は", "が", "を", "に", "へ", "で", "と", "から", "まで", "より", "の", "も", "や", "ね", "よ", "か",
]);

/**
 * Pure grading logic for Japanese word-order builder (jp_builder).
 * Priority:
 *  1) exact match -> pass ("语序完全正确 ✓")
 *  2) accepted_orders or swappable_groups (contiguous non-final slices without bare particles;
 *     non-swappable positions match exact, swappable slice matches permutation) -> pass with note
 *  3) else -> fail
 */
export function gradeJpBuilderOrder(
  userChunks,
  targetChunks,
  acceptedOrders = [],
  swappableGroups = []
) {
  const user = Array.isArray(userChunks) ? userChunks.map((c) => String(c ?? "")) : [];
  const target = Array.isArray(targetChunks) ? targetChunks.map((c) => String(c ?? "")) : [];
  const standardSentence = target.join("");

  if (!target.length || user.length !== target.length) {
    return {
      isOk: false,
      matchType: "wrong",
      standardSentence,
      message: "语序有误：请核对「助词紧跟名词 + 动词垫底」规律与修饰关系",
    };
  }

  const exactMatch = user.every((c, i) => c === target[i]);
  if (exactMatch) {
    return {
      isOk: true,
      matchType: "exact",
      standardSentence,
      message: "语序完全正确 ✓",
    };
  }

  const userJoined = user.join("");
  const altMatch =
    Array.isArray(acceptedOrders) &&
    acceptedOrders.some((alt) => {
      if (!Array.isArray(alt) || alt.length !== user.length) return false;
      return alt.every((c, i) => String(c) === user[i]) || alt.join("") === userJoined;
    });

  let swappableMatch = false;
  if (!altMatch && Array.isArray(swappableGroups) && swappableGroups.length > 0 && target.length >= 3) {
    const usedIndices = new Set();
    const ranges = [];
    const maxNonFinal = target.length - 1;
    const finalChunk = target[target.length - 1];

    for (const group of swappableGroups) {
      if (!Array.isArray(group) || group.length < 2) continue;
      const members = group.map((c) => String(c ?? "").trim()).filter(Boolean);
      if (members.length !== group.length || new Set(members).size !== members.length) continue;
      if (members.some((m) => JP_BARE_PARTICLES.has(m) || m === finalChunk)) continue;

      const memberSet = new Set(members);
      const span = members.length;
      for (let start = 0; start <= maxNonFinal - span; start += 1) {
        let validWindow = true;
        const seenInWindow = new Set();
        for (let k = start; k < start + span; k += 1) {
          const val = target[k];
          if (
            usedIndices.has(k) ||
            !memberSet.has(val) ||
            seenInWindow.has(val) ||
            (k + 1 < target.length && JP_BARE_PARTICLES.has(target[k + 1]))
          ) {
            validWindow = false;
            break;
          }
          seenInWindow.add(val);
        }
        if (validWindow) {
          for (let k = start; k < start + span; k += 1) usedIndices.add(k);
          ranges.push({ start, span, memberSet });
          break;
        }
      }
    }

    if (ranges.length > 0) {
      let fixedOk = true;
      for (let i = 0; i < target.length; i += 1) {
        if (!usedIndices.has(i) && user[i] !== target[i]) {
          fixedOk = false;
          break;
        }
      }
      if (fixedOk) {
        swappableMatch = ranges.every(({ start, span, memberSet }) => {
          const seenUser = new Set();
          for (let k = start; k < start + span; k += 1) {
            const val = user[k];
            if (!memberSet.has(val) || seenUser.has(val)) return false;
            seenUser.add(val);
          }
          return true;
        });
      }
    }
  }

  if (altMatch || swappableMatch) {
    return {
      isOk: true,
      matchType: "equivalent",
      standardSentence,
      message: `语法正确！教材推荐语序：${standardSentence}`,
    };
  }

  return {
    isOk: false,
    matchType: "wrong",
    standardSentence,
    message: "语序有误：请核对「助词紧跟名词 + 动词垫底」规律与修饰关系",
  };
}

function roundToHalfBand(val) {
  if (!Number.isFinite(val) || val <= 0) return null;
  const clamped = Math.max(1.0, Math.min(6.0, val));
  return Math.round(clamped * 2) / 2;
}

function bandToCefr(band) {
  if (band === null || !Number.isFinite(band)) return "";
  if (band >= 5.5) return "C1+/C2";
  if (band >= 5.0) return "C1";
  if (band >= 4.0) return "B2";
  if (band >= 3.0) return "B1";
  return "A1–A2";
}

function bandToLegacyRange(band) {
  if (band === null || !Number.isFinite(band)) return "";
  if (band >= 5.5) return "108–120";
  if (band >= 5.0) return "96–107";
  if (band >= 4.5) return "84–95";
  if (band >= 4.0) return "72–83";
  if (band >= 3.5) return "60–71";
  if (band >= 3.0) return "46–59";
  return "< 46";
}

/**
 * Compute 14-day 2026 TOEFL iBT 1.0–6.0 section profile & aggregated weak areas.
 */
export function computeToeflBandProfile(recentMetricsList = []) {
  const rows = Array.isArray(recentMetricsList) ? recentMetricsList : [];
  let rCorrect = 0;
  let rDone = 0;
  let cwCorrect = 0;
  let cwDone = 0;
  let lCorrect = 0;
  let lDone = 0;
  let bCorrect = 0;
  let bDone = 0;
  const wBands = [];
  const sBands = [];
  const tagCounts = new Map();
  const wrongWordsSet = new Set();
  const redWordsSet = new Set();

  for (const row of rows) {
    const m = isPlainObj(row?.metrics) ? row.metrics : (isPlainObj(row) ? row : null);
    if (!m) continue;
    if (isPlainObj(m.reading)) {
      rCorrect += Number(m.reading.correct || 0) || 0;
      rDone += Number(m.reading.done || 0) || 0;
      for (const t of Array.isArray(m.reading.wrong_tags) ? m.reading.wrong_tags : []) {
        const key = String(t || "").trim();
        if (key) tagCounts.set(key, (tagCounts.get(key) || 0) + 1);
      }
    }
    if (isPlainObj(m.cw)) {
      cwCorrect += Number(m.cw.correct || 0) || 0;
      cwDone += Number(m.cw.done || 0) || 0;
      for (const w of Array.isArray(m.cw.wrong_words) ? m.cw.wrong_words : []) {
        const word = String(w || "").trim().toLowerCase();
        if (word) wrongWordsSet.add(word);
      }
    }
    if (isPlainObj(m.listening)) {
      lCorrect += Number(m.listening.correct || 0) || 0;
      lDone += Number(m.listening.done || 0) || 0;
      for (const t of Array.isArray(m.listening.wrong_tags) ? m.listening.wrong_tags : []) {
        const key = String(t || "").trim();
        if (key) tagCounts.set(key, (tagCounts.get(key) || 0) + 1);
      }
    }
    if (isPlainObj(m.builder)) {
      bCorrect += Number(m.builder.correct || 0) || 0;
      bDone += Number(m.builder.done || 0) || 0;
    }
    if (isPlainObj(m.writing)) {
      const wb = Number(m.writing.band);
      if (Number.isFinite(wb) && wb > 0) {
        wBands.push(wb);
      }
    }
    if (isPlainObj(m.speaking)) {
      const sb = Number(m.speaking.band);
      const ps = Number(m.speaking.pron_score);
      if (Number.isFinite(sb) && sb > 0) {
        sBands.push(sb);
      } else if (Number.isFinite(ps) && ps > 0) {
        sBands.push(1.0 + (Math.max(0, Math.min(100, ps)) / 100) * 5.0);
      }
      for (const w of Array.isArray(m.speaking.red_words) ? m.speaking.red_words : []) {
        const word = String(w || "").trim().toLowerCase();
        if (word) redWordsSet.add(word);
      }
    }
  }

  let reading = null;
  if (rDone > 0 || cwDone > 0) {
    const rRatio = rDone > 0 ? rCorrect / rDone : null;
    const cwRatio = cwDone > 0 ? cwCorrect / cwDone : null;
    const combined =
      rRatio !== null && cwRatio !== null
        ? rRatio * 0.7 + cwRatio * 0.3
        : (rRatio !== null ? rRatio : cwRatio);
    reading = roundToHalfBand(1.5 + Math.max(0, Math.min(1, combined)) * 4.5);
  }

  let listening = null;
  if (lDone > 0) {
    const lRatio = lCorrect / lDone;
    listening = roundToHalfBand(1.0 + Math.max(0, Math.min(1, lRatio)) * 5.0);
  }

  let writing = null;
  if (wBands.length > 0) {
    const avg = wBands.reduce((a, b) => a + b, 0) / wBands.length;
    writing = roundToHalfBand(avg);
  } else if (bDone > 0) {
    writing = roundToHalfBand(1.5 + Math.max(0, Math.min(1, bCorrect / bDone)) * 4.0);
  }

  let speaking = null;
  if (sBands.length > 0) {
    const avg = sBands.reduce((a, b) => a + b, 0) / sBands.length;
    speaking = roundToHalfBand(avg);
  }

  const available = [reading, listening, writing, speaking].filter((x) => x !== null);
  const overall = available.length > 0
    ? roundToHalfBand(available.reduce((a, b) => a + b, 0) / available.length)
    : null;

  const weakTags = Array.from(tagCounts.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6)
    .map(([tag, count]) => ({ tag, count }));

  return {
    days: rows.length,
    overall,
    cefr: bandToCefr(overall),
    legacyRange: bandToLegacyRange(overall),
    sections: { reading, listening, writing, speaking },
    accuracy: {
      reading: rDone > 0 ? Math.round((rCorrect / rDone) * 100) : null,
      cw: cwDone > 0 ? Math.round((cwCorrect / cwDone) * 100) : null,
      listening: lDone > 0 ? Math.round((lCorrect / lDone) * 100) : null,
      builder: bDone > 0 ? Math.round((bCorrect / bDone) * 100) : null,
    },
    weakTags,
    wrongWords: Array.from(wrongWordsSet).slice(-12),
    redWords: Array.from(redWordsSet).slice(-12),
  };
}
