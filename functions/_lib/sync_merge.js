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
    const mergeUniqueCap = (a, b, cap = 50) => {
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
        out.wrong_tags = mergeUniqueCap(prev.wrong_tags, next.wrong_tags, 50);
      }
      if (prev.wrong_words || next.wrong_words) {
        out.wrong_words = mergeUniqueCap(prev.wrong_words, next.wrong_words, 50);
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
        red_words: mergeUniqueCap(prevS.red_words, nextS.red_words, 50),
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

// ============================================================================
// Pure-JS FSRS-5 Scheduler, Monotonic Review Merge & Anki TSV Export
// Zero dependencies, zero node:* imports, UTC-safe YYYY-MM-DD math.
// ============================================================================

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const DAY_MS = 86400000;

export const FSRS_W = Object.freeze([
  0.40255, 1.18385, 3.173, 15.69105,
  7.1949, 0.5345, 1.4604, 0.0046,
  1.54575, 0.1192, 1.01925, 1.9395,
  0.11, 0.29605, 2.2698, 0.2315,
  2.9898, 0.51655, 0.6621,
]);
const FSRS_FACTOR = 19 / 81;
const FSRS_DECAY = -0.5;
const FSRS_MAX_INTERVAL = 365;
const LEGACY_INTERVALS = [1, 3, 7, 14, 30];

function clampNum(val, min, max) {
  return Math.min(max, Math.max(min, val));
}

function round2(val) {
  return Math.round(val * 100) / 100;
}

function toNonNegInt(val) {
  const n = Number(val);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
}

function parseIsoDateUtcMs(isoDate) {
  if (typeof isoDate !== "string" || !ISO_DATE_RE.test(isoDate)) return null;
  const [y, m, d] = isoDate.split("-").map(Number);
  const ms = Date.UTC(y, m - 1, d);
  return Number.isFinite(ms) ? ms : null;
}

export function shiftIsoDate(isoDate, deltaDays) {
  const baseMs = parseIsoDateUtcMs(String(isoDate || "").trim());
  if (baseMs === null) return String(isoDate || "");
  const delta = Math.round(Number(deltaDays) || 0);
  return new Date(baseMs + delta * DAY_MS).toISOString().slice(0, 10);
}

export function daysBetweenIsoDates(fromDate, toDate) {
  const a = parseIsoDateUtcMs(String(fromDate || "").trim());
  const b = parseIsoDateUtcMs(String(toDate || "").trim());
  if (a === null || b === null) return 0;
  return Math.round((b - a) / DAY_MS);
}

function fsrsInitialDifficulty(rating) {
  return clampNum(FSRS_W[4] - Math.exp(FSRS_W[5] * (rating - 1)) + 1, 1.0, 10.0);
}

function nextMonotonicIsoString(prevUpdatedAt, nowIso) {
  const baseMs = parseTs(nowIso) || Date.now();
  const prevMs = parseTs(prevUpdatedAt);
  const nextMs = prevMs > 0 ? Math.max(baseMs, prevMs + 1) : baseMs;
  return new Date(nextMs).toISOString();
}

/**
 * Pure, non-mutating FSRS state initializer.
 * Smoothly migrates legacy cards (interval_days / passed_count) without losing progress.
 */
export function initFsrsState(card) {
  const c = isPlainObj(card) ? card : {};
  const rawStab = Number(c.fsrs_stability);
  const rawDiff = Number(c.fsrs_difficulty);
  const rawReps = toNonNegInt(c.fsrs_reps);
  const rawLapses = toNonNegInt(c.fsrs_lapses);
  const rawLast = typeof c.last_review_date === "string" && ISO_DATE_RE.test(c.last_review_date.trim())
    ? c.last_review_date.trim()
    : "";
  const completedDate = typeof c.completed_date === "string" && ISO_DATE_RE.test(c.completed_date.trim())
    ? c.completed_date.trim()
    : "";
  const nextReviewDate = typeof c.next_review_date === "string" && ISO_DATE_RE.test(c.next_review_date.trim())
    ? c.next_review_date.trim()
    : "";
  const ivl = Number(c.interval_days);
  const validIvl = Number.isFinite(ivl) && ivl > 0 ? ivl : 0;

  if (rawReps > 0 || (Number.isFinite(rawStab) && rawStab > 0)) {
    const stab = clampNum(Number.isFinite(rawStab) && rawStab > 0 ? rawStab : 1.0, 0.1, 3650);
    const diff = clampNum(Number.isFinite(rawDiff) && rawDiff > 0 ? rawDiff : 5.0, 1.0, 10.0);
    let lastDate = rawLast;
    if (!lastDate) {
      if (nextReviewDate && validIvl > 0) {
        const inferred = shiftIsoDate(nextReviewDate, -Math.round(validIvl));
        lastDate = completedDate && inferred < completedDate ? completedDate : inferred;
      } else {
        lastDate = completedDate;
      }
    }
    return {
      fsrs_stability: round2(stab),
      fsrs_difficulty: round2(diff),
      fsrs_reps: rawReps > 0 ? rawReps : 1,
      fsrs_lapses: rawLapses,
      last_review_date: lastDate,
      is_new: false,
    };
  }

  const passed = toNonNegInt(c.passed_count);
  if (passed > 0 || validIvl > 1) {
    const fallbackStab = LEGACY_INTERVALS[Math.min(passed, LEGACY_INTERVALS.length - 1)] || 1;
    const stab = Math.max(1, validIvl > 1 ? validIvl : fallbackStab);
    const diff = clampNum(5.5 - Math.min(passed, 5) * 0.3, 1.0, 10.0);
    const reps = Math.max(passed, validIvl > 1 ? 1 : 0);
    let lastDate = completedDate;
    if (nextReviewDate && validIvl > 0) {
      const inferred = shiftIsoDate(nextReviewDate, -Math.round(validIvl));
      lastDate = completedDate && inferred < completedDate ? completedDate : inferred;
    }
    return {
      fsrs_stability: round2(stab),
      fsrs_difficulty: round2(diff),
      fsrs_reps: reps,
      fsrs_lapses: 0,
      last_review_date: lastDate,
      is_new: false,
    };
  }

  return {
    fsrs_stability: 0,
    fsrs_difficulty: 0,
    fsrs_reps: 0,
    fsrs_lapses: 0,
    last_review_date: "",
    is_new: true,
  };
}

/**
 * Preview next FSRS-5 state and interval_days for all 4 ratings (1=Again, 2=Hard, 3=Good, 4=Easy).
 */
export function previewFsrsIntervals(card, today) {
  const c = isPlainObj(card) ? card : {};
  const todayStr = typeof today === "string" && ISO_DATE_RE.test(today.trim())
    ? today.trim()
    : new Date().toISOString().slice(0, 10);
  const st = initFsrsState(c);
  const d0Easy = fsrsInitialDifficulty(4);

  const rawByRating = {};
  for (const g of [1, 2, 3, 4]) {
    let nextS;
    let nextD;
    if (st.is_new) {
      nextS = clampNum(FSRS_W[g - 1], 0.1, 3650);
      nextD = fsrsInitialDifficulty(g);
    } else {
      const baseDate = st.last_review_date || (typeof c.completed_date === "string" ? c.completed_date.trim() : "") || todayStr;
      const elapsed = Math.max(0, daysBetweenIsoDates(baseDate, todayStr));
      const retrievability = Math.pow(1 + FSRS_FACTOR * (elapsed / st.fsrs_stability), FSRS_DECAY);
      const deltaD = -FSRS_W[6] * (g - 3);
      const dPrime = st.fsrs_difficulty + deltaD * ((10 - st.fsrs_difficulty) / 9);
      nextD = clampNum(FSRS_W[7] * d0Easy + (1 - FSRS_W[7]) * dPrime, 1.0, 10.0);

      if (g === 1) {
        const sForget =
          FSRS_W[11] *
          Math.pow(st.fsrs_difficulty, -FSRS_W[12]) *
          (Math.pow(st.fsrs_stability + 1, FSRS_W[13]) - 1) *
          Math.exp(FSRS_W[14] * (1 - retrievability));
        nextS = clampNum(Math.min(st.fsrs_stability, sForget), 0.1, 3650);
      } else if (elapsed === 0) {
        nextS = clampNum(
          st.fsrs_stability * Math.exp(FSRS_W[17] * (g - 3 + FSRS_W[18])),
          0.1,
          3650
        );
      } else {
        const modifier = g === 2 ? FSRS_W[15] : (g === 4 ? FSRS_W[16] : 1);
        const growth =
          Math.exp(FSRS_W[8]) *
          (11 - st.fsrs_difficulty) *
          Math.pow(st.fsrs_stability, -FSRS_W[9]) *
          (Math.exp(FSRS_W[10] * (1 - retrievability)) - 1) *
          modifier;
        nextS = clampNum(st.fsrs_stability * (1 + Math.max(0, growth)), 0.1, 3650);
      }
    }
    rawByRating[g] = {
      fsrs_stability: round2(nextS),
      fsrs_difficulty: round2(nextD),
    };
  }

  const hardDays = clampNum(Math.round(rawByRating[2].fsrs_stability), 1, FSRS_MAX_INTERVAL);
  const goodDays = clampNum(Math.max(Math.round(rawByRating[3].fsrs_stability), hardDays), 1, FSRS_MAX_INTERVAL);
  const easyDays = clampNum(Math.max(Math.round(rawByRating[4].fsrs_stability), goodDays), 1, FSRS_MAX_INTERVAL);
  const daysMap = { 1: 1, 2: hardDays, 3: goodDays, 4: easyDays };

  const out = {};
  for (const g of [1, 2, 3, 4]) {
    const stab = rawByRating[g].fsrs_stability;
    const intervalDays = daysMap[g];
    out[g] = {
      rating: g,
      fsrs_stability: stab,
      fsrs_difficulty: rawByRating[g].fsrs_difficulty,
      interval_days: intervalDays,
      graduated: false,
      next_review_date: shiftIsoDate(todayStr, intervalDays),
    };
  }
  return out;
}

/**
 * Schedule a review card after a user rating (1=Again, 2=Hard, 3=Good, 4=Easy).
 * Returns a new card object with strictly incremented fsrs_reps and monotonic updated_at.
 */
export function scheduleFsrsCard(card, rating, today, nowIso) {
  const g = Number(rating);
  if (!Number.isInteger(g) || g < 1 || g > 4) {
    throw new RangeError(`Invalid FSRS rating: ${rating} (expected 1..4)`);
  }
  const c = isPlainObj(card) ? card : {};
  const todayStr = typeof today === "string" && ISO_DATE_RE.test(today.trim())
    ? today.trim()
    : new Date().toISOString().slice(0, 10);
  const st = initFsrsState(c);
  const step = previewFsrsIntervals(c, todayStr)[g];
  const prevPassed = toNonNegInt(c.passed_count);
  return {
    ...c,
    fsrs_stability: step.fsrs_stability,
    fsrs_difficulty: step.fsrs_difficulty,
    fsrs_reps: st.fsrs_reps + 1,
    fsrs_lapses: st.fsrs_lapses + (g === 1 ? 1 : 0),
    last_review_date: todayStr,
    interval_days: step.interval_days,
    passed_count: g === 1 ? 0 : prevPassed + 1,
    archived: false,
    next_review_date: step.next_review_date,
    updated_at: nextMonotonicIsoString(c.updated_at, nowIso),
  };
}

/**
 * Manually archive a review card while preserving FSRS metrics and monotonic updated_at.
 */
export function archiveReviewCard(card, _today, nowIso) {
  const c = isPlainObj(card) ? card : {};
  const st = initFsrsState(c);
  return {
    ...c,
    fsrs_stability: st.fsrs_stability,
    fsrs_difficulty: st.fsrs_difficulty,
    fsrs_reps: st.fsrs_reps,
    fsrs_lapses: st.fsrs_lapses,
    last_review_date: st.last_review_date,
    archived: true,
    next_review_date: "",
    updated_at: nextMonotonicIsoString(c.updated_at, nowIso),
  };
}

/**
 * Re-queue an archived or mastered card for immediate relearning without reducing fsrs_reps.
 */
export function relearnReviewCard(card, today, nowIso) {
  const c = isPlainObj(card) ? card : {};
  const todayStr = typeof today === "string" && ISO_DATE_RE.test(today.trim())
    ? today.trim()
    : new Date().toISOString().slice(0, 10);
  const st = initFsrsState(c);
  return {
    ...c,
    fsrs_stability: st.is_new ? 0 : round2(Math.min(st.fsrs_stability, 1)),
    fsrs_difficulty: st.fsrs_difficulty,
    fsrs_reps: st.fsrs_reps,
    fsrs_lapses: st.fsrs_lapses,
    last_review_date: st.last_review_date,
    archived: false,
    passed_count: 0,
    interval_days: 1,
    next_review_date: todayStr,
    updated_at: nextMonotonicIsoString(c.updated_at, nowIso),
  };
}

export function getEffectiveReviewReps(card) {
  if (!isPlainObj(card)) return 0;
  return Math.max(toNonNegInt(card.fsrs_reps), toNonNegInt(card.passed_count));
}

function hasFsrsMetrics(card) {
  if (!isPlainObj(card)) return false;
  return toNonNegInt(card.fsrs_reps) > 0 || Number(card.fsrs_stability) > 0;
}

/**
 * Compare two versions of the same review card for cross-device conflict resolution.
 * Returns >0 if incoming wins, <0 if existing wins, 0 if tied.
 * Priority: monotonic fsrs_reps (effective reps) -> updated_at -> legacy fallback.
 */
export function compareReviewCards(existing, incoming) {
  const hasExisting = isPlainObj(existing);
  const hasIncoming = isPlainObj(incoming);
  if (!hasExisting && !hasIncoming) return 0;
  if (!hasExisting) return 1;
  if (!hasIncoming) return -1;

  const existingReps = getEffectiveReviewReps(existing);
  const incomingReps = getEffectiveReviewReps(incoming);
  if (incomingReps !== existingReps) {
    return incomingReps > existingReps ? 1 : -1;
  }

  const existingTs = parseTs(existing.updated_at);
  const incomingTs = parseTs(incoming.updated_at);
  if (incomingTs !== existingTs) {
    return incomingTs > existingTs ? 1 : -1;
  }

  const existingArch = Boolean(existing.archived);
  const incomingArch = Boolean(incoming.archived);
  if (incomingArch !== existingArch) {
    return incomingArch ? 1 : -1;
  }

  const existingFsrs = hasFsrsMetrics(existing);
  const incomingFsrs = hasFsrsMetrics(incoming);
  if (incomingFsrs !== existingFsrs) {
    return incomingFsrs ? 1 : -1;
  }

  const existingPassed = toNonNegInt(existing.passed_count);
  const incomingPassed = toNonNegInt(incoming.passed_count);
  if (incomingPassed !== existingPassed) {
    return incomingPassed > existingPassed ? 1 : -1;
  }

  return 0;
}

export function mergeReviewCard(existing, incoming) {
  return compareReviewCards(existing, incoming) > 0 ? incoming : existing;
}

export function mergeReviewCardLists(baseList, incomingList) {
  const map = new Map();
  for (const item of Array.isArray(baseList) ? baseList : []) {
    if (isPlainObj(item) && item.id) {
      map.set(String(item.id), item);
    }
  }
  for (const item of Array.isArray(incomingList) ? incomingList : []) {
    if (!isPlainObj(item) || !item.id) continue;
    const id = String(item.id);
    const prev = map.get(id);
    if (!prev || compareReviewCards(prev, item) > 0) {
      map.set(id, item);
    }
  }
  return Array.from(map.values());
}

/**
 * Escape a field for Anki UTF-8 HTML-mode TSV import.
 * Neutralizes tabs, converts newlines to <br>, and escapes &, <, >.
 */
export function escapeAnkiTsvField(value) {
  return String(value ?? "")
    .replace(/[&<>]/g, (ch) => (ch === "&" ? "&amp;" : (ch === "<" ? "&lt;" : "&gt;")))
    .replace(/\t+/g, " ")
    .replace(/\r\n|\r|\n/g, "<br>")
    .trim();
}

const ALLOWED_CARD_TYPES = new Set(["writing", "atomic"]);
const ALLOWED_SUB_KINDS = new Set([
  "en_translation",
  "en_essay",
  "jp_translation",
  "en_cw",
  "en_builder",
  "jp_vocab",
  "jp_cloze",
  "jp_builder",
  "jp_drill",
  "en_quote",
  "jp_quote",
]);

export function resolveCardType(card) {
  if (!isPlainObj(card)) return "writing";
  const raw = String(card.card_type || "").trim();
  return ALLOWED_CARD_TYPES.has(raw) ? raw : "writing";
}

export function resolveCardSubKind(card) {
  if (!isPlainObj(card)) return "en_translation";
  const raw = String(card.sub_kind || "").trim();
  if (ALLOWED_SUB_KINDS.has(raw)) return raw;
  const isJp = card.kind === "jp";
  if (isJp) return "jp_translation";
  if (card.writing_mode === "essay" || String(card.id || "").startsWith("en_essay_")) {
    return "en_essay";
  }
  return "en_translation";
}

const SUB_KIND_TAG_MAP = Object.freeze({
  en_translation: "daily-brief::en::writing",
  en_essay: "daily-brief::en::writing",
  jp_translation: "daily-brief::jp::writing",
  en_cw: "daily-brief::en::cw",
  en_builder: "daily-brief::en::builder",
  en_quote: "daily-brief::en::quote",
  jp_vocab: "daily-brief::jp::vocab",
  jp_cloze: "daily-brief::jp::cloze",
  jp_builder: "daily-brief::jp::builder",
  jp_drill: "daily-brief::jp::drill",
  jp_quote: "daily-brief::jp::quote",
});

const SUB_KIND_BADGE_MAP = Object.freeze({
  en_essay: "[英语·写作]",
  en_translation: "[英语]",
  en_cw: "[英语·补全]",
  en_builder: "[英语·连词]",
  en_quote: "[英语·定位句]",
  jp_translation: "[日语]",
  jp_vocab: "[日语·词汇]",
  jp_cloze: "[日语·助词]",
  jp_builder: "[日语·拼句]",
  jp_drill: "[日语·变形]",
  jp_quote: "[日语·定位句]",
});

/**
 * Normalize prompt/reference text for near-duplicate detection.
 */
function normalizeDedupeText(text, { isJpRef = false } = {}) {
  let s = String(text ?? "");
  if (isJpRef) {
    s = s.replace(/（[^）]*）|\([^)]*\)/g, "");
  }
  return s
    .toLowerCase()
    .replace(/[\s\u3000.,!?;:'"()[\]{}<>/\\|~`@#$%^&*_+=\-。、，．！？；：「」『』（）［］【】｛｝〈〉《》・…—～]+/g, "");
}

function buildCharBigrams(norm) {
  const out = new Set();
  if (!norm) return out;
  if (norm.length === 1) {
    out.add(norm);
    return out;
  }
  for (let i = 0; i < norm.length - 1; i += 1) {
    out.add(norm.slice(i, i + 2));
  }
  return out;
}

function buildEnWordTokens(text) {
  const tokens = String(text ?? "")
    .toLowerCase()
    .replace(/[^a-z0-9']+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  return new Set(tokens);
}

function jaccardSimilarity(setA, setB) {
  if (!setA.size || !setB.size) return 0;
  let inter = 0;
  const [small, big] = setA.size <= setB.size ? [setA, setB] : [setB, setA];
  for (const item of small) {
    if (big.has(item)) inter += 1;
  }
  const union = setA.size + setB.size - inter;
  return union > 0 ? inter / union : 0;
}

function compareDuplicateSurvivors(a, b) {
  const repsA = toNonNegInt(a.fsrs_reps);
  const repsB = toNonNegInt(b.fsrs_reps);
  if (repsA !== repsB) return repsB - repsA;

  const stabA = Number(a.fsrs_stability || 0) || 0;
  const stabB = Number(b.fsrs_stability || 0) || 0;
  if (stabA !== stabB) return stabB - stabA;

  const tsA = parseTs(a.updated_at);
  const tsB = parseTs(b.updated_at);
  if (tsA !== tsB) return tsB - tsA;

  const srcA = String(a.source_date || a.completed_date || "");
  const srcB = String(b.source_date || b.completed_date || "");
  if (srcA !== srcB) return srcB.localeCompare(srcA);

  return String(a.id || "").localeCompare(String(b.id || ""));
}

/**
 * Detect near-duplicate active writing/translation review cards within the same kind.
 * Essays are isolated from single-sentence translations; atomic cards are ignored.
 */
export function findNearDuplicateReviewCards(cards) {
  const buckets = new Map();
  for (const card of Array.isArray(cards) ? cards : []) {
    if (!isPlainObj(card) || !card.id || card.archived) continue;
    if (resolveCardType(card) !== "writing") continue;
    const kind = card.kind === "jp" ? "jp" : "en";
    const subKind = resolveCardSubKind(card);
    const isEssay = subKind === "en_essay";
    const bucketKey = `${kind}:${isEssay ? "essay" : "translation"}`;
    const normPrompt = normalizeDedupeText(card.prompt || "");
    const normRef = normalizeDedupeText(card.reference || "", { isJpRef: kind === "jp" });
    const entry = {
      card,
      kind,
      normPrompt,
      promptBigrams: buildCharBigrams(normPrompt),
      normRef,
      refBigrams: kind === "jp" ? buildCharBigrams(normRef) : null,
      refTokens: kind === "en" ? buildEnWordTokens(card.reference || "") : null,
    };
    if (!buckets.has(bucketKey)) buckets.set(bucketKey, []);
    buckets.get(bucketKey).push(entry);
  }

  const clusters = [];
  const duplicateIds = [];

  for (const entries of buckets.values()) {
    const n = entries.length;
    if (n < 2) continue;
    const parent = Array.from({ length: n }, (_, i) => i);
    const find = (x) => {
      while (parent[x] !== x) {
        parent[x] = parent[parent[x]];
        x = parent[x];
      }
      return x;
    };
    const union = (a, b) => {
      const ra = find(a);
      const rb = find(b);
      if (ra !== rb) parent[rb] = ra;
    };

    for (let i = 0; i < n; i += 1) {
      for (let j = i + 1; j < n; j += 1) {
        const a = entries[i];
        const b = entries[j];
        let promptDup = false;
        if (a.normPrompt && b.normPrompt) {
          if (a.normPrompt === b.normPrompt) {
            promptDup = true;
          } else {
            const shorterLen = Math.min(a.normPrompt.length, b.normPrompt.length);
            if (shorterLen >= 6 && (a.normPrompt.includes(b.normPrompt) || b.normPrompt.includes(a.normPrompt))) {
              promptDup = true;
            } else if (jaccardSimilarity(a.promptBigrams, b.promptBigrams) >= 0.55) {
              promptDup = true;
            }
          }
        }
        let refDup = false;
        if (!promptDup && a.normRef && b.normRef) {
          if (a.kind === "jp") {
            refDup = a.normRef === b.normRef || jaccardSimilarity(a.refBigrams, b.refBigrams) >= 0.55;
          } else {
            refDup = a.normRef === b.normRef || jaccardSimilarity(a.refTokens, b.refTokens) >= 0.65;
          }
        }
        if (promptDup || refDup) union(i, j);
      }
    }

    const groups = new Map();
    for (let i = 0; i < n; i += 1) {
      const r = find(i);
      if (!groups.has(r)) groups.set(r, []);
      groups.get(r).push(entries[i].card);
    }

    for (const members of groups.values()) {
      if (members.length < 2) continue;
      members.sort(compareDuplicateSurvivors);
      const [survivor, ...duplicates] = members;
      clusters.push({ survivor, duplicates });
      for (const d of duplicates) duplicateIds.push(String(d.id));
    }
  }

  return { clusters, duplicateIds, count: duplicateIds.length };
}

/**
 * Archive near-duplicate active writing review cards while preserving the strongest survivor per cluster.
 * Returns cloud-sync-safe archived copies with monotonic updated_at.
 */
export function dedupeNearDuplicateReviewCards(cards, today, nowIso) {
  const list = Array.isArray(cards) ? cards : [];
  const detection = findNearDuplicateReviewCards(list);
  if (!detection.count) {
    return { nextCards: list.slice(), archivedCards: [], count: 0, clusters: [] };
  }
  const dupSet = new Set(detection.duplicateIds);
  const archivedCards = [];
  const nextCards = list.map((card) => {
    if (isPlainObj(card) && card.id && dupSet.has(String(card.id))) {
      const archived = archiveReviewCard(card, today, nowIso);
      archivedCards.push(archived);
      return archived;
    }
    return card;
  });
  return {
    nextCards,
    archivedCards,
    count: archivedCards.length,
    clusters: detection.clusters,
  };
}

/**
 * Build an Anki-ready UTF-8 TSV string (no BOM so #separator:tab starts at byte 0).
 * Columns: Front \t Back \t Tags
 */
export function buildAnkiTsv(cards) {
  const rows = [];
  for (const card of Array.isArray(cards) ? cards : []) {
    if (!isPlainObj(card)) continue;
    const prompt = String(card.prompt || "").trim();
    const reference = String(card.reference || "").trim();
    if (!prompt && !reference) continue;

    const isJp = card.kind === "jp";
    const subKind = resolveCardSubKind(card);
    const isEssay = subKind === "en_essay";
    const jpLevelMatch = isJp ? String(card.japanese_level || "").match(/N[1-5]/i) : null;
    const jpLevelTag = jpLevelMatch ? jpLevelMatch[0].toUpperCase() : "";

    const badge = isJp
      ? (subKind === "jp_translation" && jpLevelTag
          ? `[日语·${jpLevelTag}]`
          : (SUB_KIND_BADGE_MAP[subKind] || "[日语]"))
      : (SUB_KIND_BADGE_MAP[subKind] || (isEssay ? "[英语·写作]" : "[英语]"));
    const frontPrompt = escapeAnkiTsvField(prompt || "（无题目）");
    const front = `${badge} ${frontPrompt}`;

    const refEsc = escapeAnkiTsvField(reference || String(card.user_draft || "").trim());
    const hintEsc = escapeAnkiTsvField(card.hint_note || "");
    const back = hintEsc
      ? `${refEsc}<br><small>提示：${hintEsc}</small>`
      : refEsc;

    const hierarchicalTag = SUB_KIND_TAG_MAP[subKind] || (isJp ? "daily-brief::jp::writing" : "daily-brief::en::writing");
    const tagParts = [hierarchicalTag];
    if (jpLevelTag) tagParts.push(jpLevelTag.toLowerCase());
    if (isEssay) tagParts.push("essay");
    const tags = tagParts.join(" ");

    rows.push(`${front}\t${back}\t${tags}`);
  }

  if (!rows.length) {
    return { tsv: "", count: 0 };
  }
  const header = [
    "#separator:tab",
    "#html:true",
    "#tags column:3",
  ];
  return {
    tsv: `${header.join("\n")}\n${rows.join("\n")}\n`,
    count: rows.length,
  };
}
