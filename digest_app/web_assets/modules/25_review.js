    let reviewArchivedExpanded = false;
    let cloudHasMoreArchived = false;
    let cloudArchivedTotal = 0;
    let loadingAllArchived = false;
    let activeReviewFilter = "all";
    const reviewUnsavedDrafts = new Map();
    const reviewAtomicStates = new Map();
    const ATOMIC_SUB_KIND_LABELS = {
      en_cw: "补全单词",
      en_builder: "英语连词",
      en_quote: "阅读定位句",
      jp_vocab: "日语词汇",
      jp_cloze: "日语助词",
      jp_builder: "日语拼句",
      jp_drill: "日语变形",
      jp_quote: "听力/读解定位句",
    };

    function cleanAtomicMcqRef(raw) {
      if (window.__SYNC_MERGE__?.cleanMcqReference) {
        return window.__SYNC_MERGE__.cleanMcqReference(raw);
      }
      return String(raw ?? "").trim().replace(/^[A-D]\s+/, "").trim();
    }

    function stripAtomicReadingHint(text) {
      return String(text || "").replace(/\(.*?\)|（.*?）/g, "").trim();
    }

    function shuffleAtomicCopy(arr) {
      const copy = Array.isArray(arr) ? arr.slice() : [];
      for (let i = copy.length - 1; i > 0; i -= 1) {
        const j = Math.floor(Math.random() * (i + 1));
        const tmp = copy[i];
        copy[i] = copy[j];
        copy[j] = tmp;
      }
      return copy;
    }

    function normAtomicJp(str) {
      return String(str || "")
        .trim()
        .replace(/[\s\u3000]+/g, "")
        .replace(/[。．.、，！？!?]+$/g, "");
    }

    function normAtomicEn(str) {
      if (typeof normalizeEnSentence === "function") return normalizeEnSentence(str);
      return String(str || "")
        .toLowerCase()
        .replace(/[.,!?;:"'()]+/g, " ")
        .replace(/\s+/g, " ")
        .trim();
    }

    function getAtomicState(itemId) {
      let st = reviewAtomicStates.get(itemId);
      if (!st) {
        st = {
          revealed: false,
          answered: false,
          isCorrect: null,
          verdict: "",
          mode: "",
          shuffledOptions: null,
          selectedOption: null,
          typedValue: "",
          clozeLocked: {},
          clozeOk: {},
          clozeValues: {},
          clozeShuffled: null,
          builderOrder: null,
          builderPool: null,
        };
        reviewAtomicStates.set(itemId, st);
      }
      return st;
    }

    function buildDrillAcceptedAnswers(rawAns, verbEntry) {
      const accepted = new Set();
      const addCand = (s) => {
        const n = normAtomicJp(s);
        if (n) accepted.add(n);
      };
      const raw = String(rawAns || "").trim();
      addCand(raw);
      const stripped = stripAtomicReadingHint(raw);
      addCand(stripped);
      const parenMatches = raw.match(/[（(]([^）)]+)[）)]/g) || [];
      parenMatches.forEach((m) => addCand(m.slice(1, -1)));
      if (verbEntry && verbEntry.dict && verbEntry.kana) {
        const dict = String(verbEntry.dict);
        const kana = String(verbEntry.kana);
        let sufLen = 0;
        while (
          sufLen < dict.length &&
          sufLen < kana.length &&
          dict[dict.length - 1 - sufLen] === kana[kana.length - 1 - sufLen]
        ) {
          sufLen += 1;
        }
        const kanjiPre = dict.slice(0, dict.length - sufLen);
        const kanaPre = kana.slice(0, kana.length - sufLen);
        if (kanjiPre && kanaPre && stripped.startsWith(kanjiPre)) {
          addCand(kanaPre + stripped.slice(kanjiPre.length));
        }
      }
      return accepted;
    }

    function resolveJpVocabSpec(item) {
      const answer = cleanAtomicMcqRef(item.reference);
      const payload = item.card_payload && typeof item.card_payload === "object" ? item.card_payload : null;
      if (payload && payload.type === "mcq" && Array.isArray(payload.options) && payload.options.length >= 2) {
        return {
          options: payload.options.map((o) => String(o || "").trim()).filter(Boolean),
          answer,
          vocabKind: String(payload.vocab_kind || "context_vocab"),
          targetWord: String(payload.target_word || "").trim(),
          recovered: false,
        };
      }
      const todayData = typeof loadTodayStudyData === "function" ? loadTodayStudyData() : null;
      const todayVocab = Array.isArray(todayData?.jp_vocab) ? todayData.jp_vocab : [];
      const promptStr = String(item.prompt || "").trim();
      const matched = todayVocab.find(
        (v) => v && String(v.sentence_jp || "").trim() === promptStr && Array.isArray(v.options) && v.options.length >= 2
      );
      if (matched) {
        return {
          options: matched.options.map((o) => String(o || "").trim()).filter(Boolean),
          answer,
          vocabKind: String(matched.kind || "context_vocab"),
          targetWord: String(matched.target_word || "").trim(),
          recovered: true,
        };
      }
      const recoveredOpts = window.__SYNC_MERGE__?.recoverLegacyJpVocabOptions
        ? window.__SYNC_MERGE__.recoverLegacyJpVocabOptions(item.reference, item.hint_note)
        : null;
      if (Array.isArray(recoveredOpts) && recoveredOpts.length >= 2) {
        return {
          options: recoveredOpts,
          answer,
          vocabKind: "context_vocab",
          targetWord: "",
          recovered: true,
        };
      }
      return {
        options: null,
        answer,
        vocabKind: "context_vocab",
        targetWord: "",
        recovered: false,
      };
    }

    function resolveJpDrillSpec(item) {
      const promptStr = String(item.prompt || "");
      const firstLine = promptStr.split(/\r?\n/)[0] || "";
      const head = firstLine.split(/[（(]/)[0].trim();
      const adjEntry = JP_ADJ_BANK.find((a) => a && a.word === head) || null;
      const verbEntry = JP_VERB_BANK.find((v) => v && v.dict === head) || null;
      const payload = item.card_payload && typeof item.card_payload === "object" ? item.card_payload : null;
      const answer = String(payload?.answer || item.reference || "").trim();
      const tts = String(payload?.tts || stripAtomicReadingHint(answer)).trim();
      if (payload && payload.type === "drill" && Array.isArray(payload.choices) && payload.choices.length >= 2) {
        return {
          choices: payload.choices.map((c) => String(c || "").trim()).filter(Boolean),
          answer,
          tts,
          verbEntry,
        };
      }
      if (adjEntry) {
        const raw = [adjEntry.pres, adjEntry.neg, adjEntry.past, adjEntry.pastNeg];
        const unique = Array.from(new Set(raw.map((s) => String(s || "").trim()).filter(Boolean)));
        if (answer && !unique.includes(answer)) unique[unique.length - 1] = answer;
        return { choices: unique, answer, tts, verbEntry: null };
      }
      if (verbEntry) {
        if (/动词分类/.test(promptStr)) {
          return {
            choices: ["一类动词", "二类动词", "三类动词"],
            answer,
            tts: String(verbEntry.dict || tts),
            verbEntry,
          };
        }
        const isPoliteAns = /(ます|ません|ました)$/.test(stripAtomicReadingHint(answer));
        const pool = isPoliteAns
          ? [verbEntry.masu, verbEntry.masen, verbEntry.mashita, verbEntry.te, verbEntry.nai, verbEntry.ta]
          : [verbEntry.te, verbEntry.nai, verbEntry.ta, verbEntry.potential, verbEntry.volitional, verbEntry.ba, verbEntry.passive, verbEntry.causative, verbEntry.masu, verbEntry.masen, verbEntry.mashita];
        const ansKey = stripAtomicReadingHint(answer);
        const seenKeys = new Set([ansKey]);
        const choices = answer ? [answer] : [];
        for (const cand of pool) {
          const s = String(cand || "").trim();
          const k = stripAtomicReadingHint(s);
          if (!s || !k || seenKeys.has(k)) continue;
          seenKeys.add(k);
          choices.push(s);
          if (choices.length >= 4) break;
        }
        return { choices: choices.length >= 2 ? choices : null, answer, tts, verbEntry };
      }
      return { choices: null, answer, tts, verbEntry: null };
    }

    function resolveJpClozeSpec(item) {
      const payload = item.card_payload && typeof item.card_payload === "object" ? item.card_payload : null;
      if (
        payload &&
        payload.type === "cloze" &&
        Array.isArray(payload.segments) &&
        Array.isArray(payload.slots) &&
        payload.slots.length > 0 &&
        payload.segments.length === payload.slots.length + 1
      ) {
        return { mode: "pills", segments: payload.segments, slots: payload.slots };
      }
      const promptStr = String(item.prompt || "");
      const refStr = String(item.reference || "");
      const parts = promptStr.split(/（___）|___/);
      if (parts.length >= 2 && refStr) {
        const answers = [];
        let cursor = 0;
        let ok = true;
        for (let i = 0; i < parts.length - 1; i += 1) {
          const left = parts[i];
          const right = parts[i + 1];
          const leftIdx = left ? refStr.indexOf(left, cursor) : cursor;
          if (leftIdx === -1) { ok = false; break; }
          const ansStart = leftIdx + left.length;
          let ansEnd = refStr.length;
          if (right) {
            const rightIdx = refStr.indexOf(right, ansStart);
            if (rightIdx === -1) { ok = false; break; }
            ansEnd = rightIdx;
          }
          const ans = refStr.slice(ansStart, ansEnd).trim();
          if (!ans || ans.length > 10) { ok = false; break; }
          answers.push(ans);
          cursor = ansEnd;
        }
        if (ok && answers.length === parts.length - 1) {
          return { mode: "inline_input", segments: parts, answers };
        }
      }
      return { mode: "single_input", answer: refStr };
    }

    function resolveJpBuilderSpec(item) {
      const payload = item.card_payload && typeof item.card_payload === "object" ? item.card_payload : null;
      if (payload && payload.type === "jp_builder" && Array.isArray(payload.chunks) && payload.chunks.length >= 2) {
        return {
          prefix_jp: String(payload.prefix_jp || ""),
          suffix_jp: String(payload.suffix_jp || ""),
          chunks: payload.chunks.map((c) => String(c || "")),
          accepted_orders: Array.isArray(payload.accepted_orders) ? payload.accepted_orders : [],
          swappable_groups: Array.isArray(payload.swappable_groups) ? payload.swappable_groups : [],
          star_index: Number.isFinite(Number(payload.star_index)) ? Number(payload.star_index) : -1,
          cn_prompt: String(payload.cn_prompt || ""),
        };
      }
      const lines = String(item.prompt || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      const chunkLine = lines.find((l) => /^词块[:：]/.test(l));
      if (!chunkLine) return null;
      const chunks = chunkLine.replace(/^词块[:：]\s*/, "").split(/\s*\/\s*/).map((c) => c.trim()).filter(Boolean);
      if (chunks.length < 2) return null;
      const cnLines = lines.filter((l) => l !== chunkLine);
      const refStr = String(item.reference || "").trim();
      const joined = chunks.join("");
      let prefixJp = "";
      let suffixJp = "";
      const pos = joined ? refStr.indexOf(joined) : -1;
      if (pos >= 0) {
        prefixJp = refStr.slice(0, pos);
        suffixJp = refStr.slice(pos + joined.length);
      }
      return {
        prefix_jp: prefixJp,
        suffix_jp: suffixJp,
        chunks,
        accepted_orders: [],
        swappable_groups: [],
        star_index: -1,
        cn_prompt: cnLines.join(" "),
      };
    }

    function resolveEnBuilderSpec(item) {
      const payload = item.card_payload && typeof item.card_payload === "object" ? item.card_payload : null;
      if (payload && payload.type === "en_builder" && Array.isArray(payload.chunks) && payload.chunks.length >= 2) {
        return {
          context: String(payload.context || ""),
          prefix: String(payload.prefix || ""),
          suffix: String(payload.suffix || ""),
          chunks: payload.chunks.map((c) => String(c || "")),
          distractor: String(payload.distractor || ""),
          answer: String(payload.answer || item.reference || "").trim(),
          accepted: Array.isArray(payload.accepted) && payload.accepted.length
            ? payload.accepted.map((a) => String(a || ""))
            : [String(payload.answer || item.reference || "").trim()],
        };
      }
      const lines = String(item.prompt || "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      const chunkLine = lines.find((l) => /^词块[:：]/.test(l));
      if (!chunkLine) return null;
      const chunks = chunkLine.replace(/^词块[:：]\s*/, "").split(/\s*\/\s*/).map((c) => c.trim()).filter(Boolean);
      if (chunks.length < 2) return null;
      const ctxLines = lines.filter((l) => l !== chunkLine);
      const distMatch = String(item.hint_note || "").match(/多余干扰词[:：]\s*([^；;。\n]+)/);
      const ans = String(item.reference || "").trim();
      return {
        context: ctxLines.join(" "),
        prefix: "",
        suffix: "",
        chunks,
        distractor: distMatch ? distMatch[1].trim() : "",
        answer: ans,
        accepted: [ans],
      };
    }

    function resolveEnCwSpec(item) {
      const payload = item.card_payload && typeof item.card_payload === "object" ? item.card_payload : null;
      if (payload && payload.type === "cw" && payload.full_word) {
        return {
          sentence: String(payload.sentence || item.prompt || ""),
          prefix: String(payload.prefix || ""),
          answer: String(payload.answer || ""),
          full_word: String(payload.full_word || item.reference || "").trim(),
        };
      }
      const sent = String(item.prompt || "");
      const fullWord = String(item.reference || "").trim();
      const m = sent.match(/([A-Za-z]*)_{3,}/);
      if (!m || !fullWord) return null;
      const prefix = m[1] || "";
      const answer = prefix && fullWord.toLowerCase().startsWith(prefix.toLowerCase())
        ? fullWord.slice(prefix.length)
        : fullWord;
      return {
        sentence: sent,
        prefix,
        answer,
        full_word: fullWord,
      };
    }

    function playAtomicJpAudio(text) {
      const clean = stripAtomicReadingHint(text);
      if (!clean) return;
      if (typeof clearJpPlaybackUI === "function") clearJpPlaybackUI();
      if (typeof pauseAllAudioElements === "function") pauseAllAudioElements();
      const clipSrc = JP_DRILL_AUDIO_MAP[clean] || JP_DRILL_AUDIO_MAP[String(text || "").trim()] || "";
      if (clipSrc && typeof playClip === "function") {
        playClip(clipSrc, 1.0, null, null, () => {
          if (typeof speakJP === "function") speakJP(clean, 1.0);
        });
        return;
      }
      if (typeof speakJP === "function") speakJP(clean, 1.0);
    }

    function buildJpVocabStemEl(stemText, targetWord) {
      const p = document.createElement("p");
      p.className = "atomic-prompt jp-vocab-stem";
      p.lang = "ja";
      const stem = String(stemText || "");
      if (targetWord && stem.includes(targetWord)) {
        const idx = stem.indexOf(targetWord);
        p.appendChild(document.createTextNode(stem.slice(0, idx)));
        const u = document.createElement("u");
        u.className = "jp-target-kanji";
        u.textContent = targetWord;
        p.appendChild(u);
        p.appendChild(document.createTextNode(stem.slice(idx + targetWord.length)));
        return p;
      }
      const blankRe = /[（(][\u3000\s]*[）)]/;
      const m = stem.match(blankRe);
      if (m && m.index !== undefined) {
        p.appendChild(document.createTextNode(stem.slice(0, m.index)));
        const span = document.createElement("span");
        span.className = "jp-vocab-blank";
        span.textContent = "（　）";
        p.appendChild(span);
        p.appendChild(document.createTextNode(stem.slice(m.index + m[0].length)));
        return p;
      }
      p.textContent = stem;
      return p;
    }
    function getEffectiveCardType(item) {
      if (window.__SYNC_MERGE__?.resolveCardType) {
        return window.__SYNC_MERGE__.resolveCardType(item);
      }
      return item?.card_type === "atomic" ? "atomic" : "writing";
    }
    function getEffectiveSubKind(item) {
      if (window.__SYNC_MERGE__?.resolveCardSubKind) {
        return window.__SYNC_MERGE__.resolveCardSubKind(item);
      }
      if (item?.sub_kind) return String(item.sub_kind);
      if (item?.kind === "jp") return "jp_translation";
      return item?.writing_mode === "essay" || String(item?.id || "").startsWith("en_essay_")
        ? "en_essay"
        : "en_translation";
    }
    function syncQuoteBookmarkButtons(historyOpt) {
      const btns = Array.from(document.querySelectorAll(".quote-bookmark-btn[data-quote-id]"));
      if (!btns.length) return;
      const list = Array.isArray(historyOpt) ? historyOpt : loadJSON(historyKey, []);
      const ids = new Set((Array.isArray(list) ? list : []).filter((x) => x && x.id).map((x) => x.id));
      btns.forEach((btn) => {
        const subKind = btn.dataset.quoteSubKind || "en_quote";
        const qId = `${subKind}_${RUN_DATE}_${btn.dataset.quoteId}`;
        const saved = ids.has(qId);
        btn.classList.toggle("is-saved", saved);
        btn.textContent = saved ? "已加入复习 ✓" : "+ 收藏定位句到复习";
      });
    }
    const reviewFilterBar = document.getElementById("review-filter-bar");
    if (reviewFilterBar) {
      reviewFilterBar.querySelectorAll("[data-review-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeReviewFilter = btn.dataset.reviewFilter || "all";
          renderReviewQueue();
        });
      });
    }

    function mergeHistoryLists(localList, incomingList) {
      if (window.__SYNC_MERGE__?.mergeReviewCardLists) {
        return window.__SYNC_MERGE__.mergeReviewCardLists(localList, incomingList);
      }
      const histMap = new Map();
      (Array.isArray(localList) ? localList : []).forEach((it) => { if (it && it.id) histMap.set(it.id, it); });
      (Array.isArray(incomingList) ? incomingList : []).forEach((it) => {
        if (!it || !it.id) return;
        const prev = histMap.get(it.id);
        const prevReps = Math.max(Number(prev?.fsrs_reps || 0), Number(prev?.passed_count || 0));
        const nextReps = Math.max(Number(it.fsrs_reps || 0), Number(it.passed_count || 0));
        if (!prev || nextReps > prevReps || (nextReps === prevReps && (it.archived || !prev.archived))) {
          histMap.set(it.id, it);
        }
      });
      return Array.from(histMap.values());
    }

    function mergeCloudHistoryList(cloudHist, localHistOpt) {
      const localHist = Array.isArray(localHistOpt) ? localHistOpt : loadJSON(historyKey, []);
      const mergedList = mergeHistoryLists(localHist, cloudHist);
      saveJSON(historyKey, mergedList);
      return mergedList;
    }

    function splitJpReferenceKana(referenceText, explicitKana = "") {
      const rawRef = String(referenceText || "").trim();
      const rawKana = String(explicitKana || "").trim();
      if (rawKana) {
        return { jp: rawRef, kana: rawKana };
      }
      const m = rawRef.match(/^(.*?)[（(]([\u3040-\u30ff\u3000\s、。！？ー・]+)[）)]\s*$/);
      if (m && m[1].trim() && m[2].trim()) {
        return { jp: m[1].trim(), kana: m[2].trim() };
      }
      return { jp: rawRef, kana: "" };
    }

    function appendReviewReference(container, item) {
      const refP = document.createElement("p");
      refP.className = "ref-text";
      const subKind = getEffectiveSubKind(item);
      if (item.kind === "jp") {
        refP.lang = "ja";
        const baseRef = subKind === "jp_vocab" ? cleanAtomicMcqRef(item.reference) : item.reference;
        const { jp, kana } = splitJpReferenceKana(baseRef, item.reference_kana);
        refP.textContent = jp;
        container.appendChild(refP);
        if (kana) {
          const toggleBtn = document.createElement("button");
          toggleBtn.type = "button";
          toggleBtn.className = "tool-toggle review-kana-toggle";
          toggleBtn.setAttribute("aria-expanded", "false");
          toggleBtn.textContent = "显示假名读音";
          const kanaP = document.createElement("p");
          kanaP.className = "muted-note review-kana-text";
          kanaP.lang = "ja";
          kanaP.hidden = true;
          kanaP.textContent = kana;
          toggleBtn.addEventListener("click", () => {
            const show = kanaP.hidden;
            kanaP.hidden = !show;
            toggleBtn.setAttribute("aria-expanded", show ? "true" : "false");
            toggleBtn.textContent = show ? "隐藏假名读音" : "显示假名读音";
          });
          container.appendChild(toggleBtn);
          container.appendChild(kanaP);
        }
        return;
      }
      refP.textContent = item.reference || "";
      container.appendChild(refP);
    }

    function renderReviewQueue() {
      const listEl = document.getElementById("review-queue-list");
      const emptyEl = document.getElementById("review-empty-state");
      const pillEl = document.getElementById("review-count-pill");
      const badgeEl = document.getElementById("review-nav-badge");
      const teaserEl = document.getElementById("today-review-text");
      const histListEl = document.getElementById("review-history-list");
      const histCountEl = document.getElementById("review-history-count");

      const raw = loadJSON(historyKey, []);
      const history = Array.isArray(raw) ? raw.filter((x) => x && x.id && x.completed_date) : [];
      const due = history.filter((x) => !x.archived && x.next_review_date && x.next_review_date <= RUN_DATE);
      const writingDue = due.filter((x) => getEffectiveCardType(x) === "writing");
      const enAtomicDue = due.filter((x) => getEffectiveCardType(x) === "atomic" && x.kind !== "jp");
      const jpAtomicDue = due.filter((x) => getEffectiveCardType(x) === "atomic" && x.kind === "jp");
      const filteredDue = activeReviewFilter === "writing"
        ? writingDue
        : activeReviewFilter === "en_atomic"
          ? enAtomicDue
          : activeReviewFilter === "jp_atomic"
            ? jpAtomicDue
            : due;
      const localArchivedCount = history.filter((x) => x.archived).length;
      const effectiveArchivedTotal = Math.max(localArchivedCount, cloudArchivedTotal);
      const hiddenArchivedGap = Math.max(0, effectiveArchivedTotal - localArchivedCount);
      const effectiveTotalCount = history.length + hiddenArchivedGap;

      const filterCounts = {
        all: due.length,
        writing: writingDue.length,
        en_atomic: enAtomicDue.length,
        jp_atomic: jpAtomicDue.length,
      };
      const filterLabels = {
        all: `全部 (${filterCounts.all})`,
        writing: `写作·造句 (${filterCounts.writing})`,
        en_atomic: `英语错题 (${filterCounts.en_atomic})`,
        jp_atomic: `日语错题 (${filterCounts.jp_atomic})`,
      };
      const fBar = document.getElementById("review-filter-bar");
      if (fBar) {
        fBar.querySelectorAll("[data-review-filter]").forEach((btn) => {
          const fk = btn.dataset.reviewFilter || "all";
          const on = fk === activeReviewFilter;
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-selected", on ? "true" : "false");
          if (filterLabels[fk]) btn.textContent = filterLabels[fk];
        });
      }

      if (pillEl) pillEl.textContent = `${due.length} 题待复习`;
      if (badgeEl) {
        badgeEl.textContent = String(due.length);
        badgeEl.hidden = due.length === 0;
      }
      const teaserCard = document.getElementById("today-review-summary");
      if (teaserCard) teaserCard.classList.toggle("has-due", due.length > 0);
      if (teaserEl) {
        if (due.length) {
          const parts = [];
          if (writingDue.length) parts.push(`写作·造句 ${writingDue.length}`);
          if (enAtomicDue.length) parts.push(`英语错题 ${enAtomicDue.length}`);
          if (jpAtomicDue.length) parts.push(`日语错题 ${jpAtomicDue.length}`);
          teaserEl.textContent = `今日待复习 ${due.length} 题（${parts.join(" · ")}）`;
        } else {
          teaserEl.textContent = "今日暂无待复习内容，可在句子自查或 AI 批改后按需加入复习，错题也会自动收录。";
        }
      }
      if (emptyEl) emptyEl.hidden = filteredDue.length > 0;
      if (histCountEl) histCountEl.textContent = String(effectiveTotalCount);
      syncQuoteBookmarkButtons(history);

      if (listEl) {
        listEl.querySelectorAll(".review-card[data-review-id]").forEach((existingCard) => {
          const boxEl = existingCard.querySelector("textarea.draft-box");
          if (boxEl && existingCard.dataset.reviewId) {
            reviewUnsavedDrafts.set(existingCard.dataset.reviewId, boxEl.value);
          }
        });
        listEl.innerHTML = "";
        const listFrag = document.createDocumentFragment();
        filteredDue.forEach((item) => {
          const isAtomic = getEffectiveCardType(item) === "atomic";
          const subKind = getEffectiveSubKind(item);
          const card = document.createElement("div");
          card.className = isAtomic ? "review-card review-card--atomic" : "review-card";
          card.dataset.reviewId = item.id;
          card.dataset.cardType = isAtomic ? "atomic" : "writing";
          card.dataset.subKind = subKind;

          const fsrsApi = window.__SYNC_MERGE__;
          const fsrsState = fsrsApi?.initFsrsState
            ? fsrsApi.initFsrsState(item)
            : {
                fsrs_stability: Number(item.fsrs_stability || 0),
                fsrs_difficulty: Number(item.fsrs_difficulty || 0),
                fsrs_reps: Number(item.fsrs_reps || item.passed_count || 0),
                fsrs_lapses: Number(item.fsrs_lapses || 0),
                is_new: !(Number(item.fsrs_reps || 0) > 0 || Number(item.fsrs_stability || 0) > 0 || Number(item.passed_count || 0) > 0),
              };
          const stabLabel = fsrsState.is_new
            ? "新卡"
            : `稳定度 ${fsrsState.fsrs_stability >= 10 ? Math.round(fsrsState.fsrs_stability) : fsrsState.fsrs_stability.toFixed(1)} 天`;
          const lapseLabel = fsrsState.fsrs_lapses > 0 ? ` · 遗忘 ${fsrsState.fsrs_lapses} 次` : "";

          const preview = fsrsApi?.previewFsrsIntervals
            ? fsrsApi.previewFsrsIntervals(item, RUN_DATE)
            : {
                1: { interval_days: 1, graduated: false },
                2: { interval_days: 1, graduated: false },
                3: { interval_days: 3, graduated: false },
                4: { interval_days: 7, graduated: false },
              };

          const buildRatingBar = (getDraftValue) => {
            const bar = document.createElement("div");
            bar.className = "fsrs-rating-bar";
            const btns = [];
            const ratingSpecs = [
              { rating: 1, label: "忘了 Again", cls: "fsrs-again" },
              { rating: 2, label: "吃力 Hard", cls: "fsrs-hard" },
              { rating: 3, label: "记住了 Good", cls: "fsrs-good" },
              { rating: 4, label: "秒答 Easy", cls: "fsrs-easy" },
            ];
            ratingSpecs.forEach(({ rating, label, cls }) => {
              const step = preview[rating] || { interval_days: 1, graduated: false };
              const btn = document.createElement("button");
              btn.type = "button";
              btn.className = `tool-toggle fsrs-btn ${cls}`;
              btn.dataset.fsrsRating = String(rating);
              const lblSpan = document.createElement("span");
              lblSpan.className = "fsrs-label";
              lblSpan.textContent = label;
              const ivlSpan = document.createElement("small");
              ivlSpan.className = "fsrs-interval";
              ivlSpan.textContent = `(${step.interval_days}天)`;
              btn.appendChild(lblSpan);
              btn.appendChild(ivlSpan);
              btn.addEventListener("click", () => {
                const latestDraft = getDraftValue ? String(getDraftValue() || "").trim() : "";
                const baseCard = latestDraft ? { ...item, user_draft: latestDraft } : item;
                const updated = fsrsApi?.scheduleFsrsCard
                  ? fsrsApi.scheduleFsrsCard(baseCard, rating, RUN_DATE)
                  : {
                      ...baseCard,
                      passed_count: rating === 1 ? 0 : (item.passed_count || 0) + 1,
                      fsrs_reps: (fsrsState.fsrs_reps || 0) + 1,
                      fsrs_lapses: (fsrsState.fsrs_lapses || 0) + (rating === 1 ? 1 : 0),
                      last_review_date: RUN_DATE,
                      interval_days: step.interval_days,
                      archived: false,
                      next_review_date: addDays(RUN_DATE, step.interval_days),
                      updated_at: nextCardUpdatedAt(item.updated_at),
                    };
                reviewUnsavedDrafts.delete(item.id);
                reviewAtomicStates.delete(item.id);
                upsertStudyHistory(updated);
                renderReviewQueue();
              });
              btns.push(btn);
              bar.appendChild(btn);
            });
            return { bar, btns };
          };

          const archiveBtn = document.createElement("button");
          archiveBtn.type = "button";
          archiveBtn.className = "tool-toggle";
          archiveBtn.textContent = "归档";
          archiveBtn.addEventListener("click", () => {
            const archivedCard = fsrsApi?.archiveReviewCard
              ? fsrsApi.archiveReviewCard(item, RUN_DATE)
              : { ...item, archived: true, next_review_date: "", updated_at: nextCardUpdatedAt(item.updated_at) };
            reviewUnsavedDrafts.delete(item.id);
            reviewAtomicStates.delete(item.id);
            upsertStudyHistory(archivedCard);
            renderReviewQueue();
          });

          if (isAtomic) {
            const aState = getAtomicState(item.id);
            const isInteractiveKind = ["jp_vocab", "jp_drill", "jp_cloze", "jp_builder", "en_builder", "en_cw"].includes(subKind);

            const head = document.createElement("div");
            head.className = "atomic-card-head";
            const headLeft = document.createElement("div");
            headLeft.className = "atomic-head-left";
            const badge = document.createElement("span");
            badge.className = item.kind === "jp" ? "atomic-badge is-jp" : "atomic-badge";
            badge.textContent = ATOMIC_SUB_KIND_LABELS[subKind] || (item.kind === "jp" ? "日语错题" : "英语错题");
            headLeft.appendChild(badge);
            const stabTag = document.createElement("span");
            stabTag.className = "badge-tag";
            stabTag.textContent = `${stabLabel}${lapseLabel}`;
            head.appendChild(headLeft);
            head.appendChild(stabTag);

            const promptWrap = document.createElement("div");
            promptWrap.className = "prompt-stage";

            const interactStage = document.createElement("div");
            interactStage.className = "atomic-interact-stage";
            interactStage.hidden = true;

            const verdictEl = document.createElement("p");
            verdictEl.className = "atomic-verdict";
            verdictEl.hidden = true;

            const revealRow = document.createElement("div");
            revealRow.className = "action-row";
            const revealBtn = document.createElement("button");
            revealBtn.type = "button";
            revealBtn.className = "copy-btn atomic-reveal-btn";
            const defaultRevealLabel = isInteractiveKind ? "直接看答案" : "查看答案与解析";
            revealBtn.textContent = aState.revealed ? "收起答案与解析" : defaultRevealLabel;
            revealRow.appendChild(revealBtn);

            const retryBtn = document.createElement("button");
            retryBtn.type = "button";
            retryBtn.className = "tool-toggle atomic-retry-btn";
            retryBtn.textContent = "重做本题";
            retryBtn.hidden = !aState.answered;
            retryBtn.addEventListener("click", () => {
              reviewAtomicStates.delete(item.id);
              renderReviewQueue();
            });
            if (isInteractiveKind) revealRow.appendChild(retryBtn);

            const answerBox = document.createElement("div");
            answerBox.className = "atomic-answer-box";
            answerBox.hidden = !aState.revealed;
            appendReviewReference(answerBox, item);
            if (item.hint_note) {
              const noteP = document.createElement("p");
              noteP.className = "muted-note";
              noteP.textContent = item.hint_note;
              answerBox.appendChild(noteP);
            }

            const atomicRecHint = document.createElement("p");
            atomicRecHint.className = "fsrs-rec-hint";
            atomicRecHint.hidden = true;

            const { bar: atomicRatingBar, btns: atomicRatingBtns } = buildRatingBar(null);
            const atomicActions = document.createElement("div");
            atomicActions.className = "action-row";
            atomicActions.appendChild(archiveBtn);
            answerBox.appendChild(atomicRecHint);
            answerBox.appendChild(atomicRatingBar);
            answerBox.appendChild(atomicActions);

            const applyAtomicRecommendation = () => {
              if (!aState.answered || aState.isCorrect === null) {
                atomicRatingBtns.forEach((b) => b.classList.remove("is-recommended"));
                atomicRecHint.hidden = true;
                verdictEl.hidden = true;
                retryBtn.hidden = true;
                return;
              }
              const recSet = aState.isCorrect ? new Set(["3", "4"]) : new Set(["1", "2"]);
              atomicRatingBtns.forEach((b) => {
                b.classList.toggle("is-recommended", recSet.has(b.dataset.fsrsRating));
              });
              atomicRecHint.hidden = false;
              atomicRecHint.textContent = aState.isCorrect
                ? "本题答对：推荐点「记住了 Good / 秒答 Easy」（可自由选择任意档位）"
                : "本题答错：推荐点「忘了 Again / 吃力 Hard」（可自由选择任意档位）";
              verdictEl.textContent = aState.verdict;
              verdictEl.className = `atomic-verdict ${aState.isCorrect ? "is-correct" : "is-wrong"}`;
              verdictEl.hidden = false;
              retryBtn.hidden = false;
            };

            const finishAtomicAttempt = (isOk, verdictMsg) => {
              aState.answered = true;
              aState.isCorrect = Boolean(isOk);
              aState.verdict = verdictMsg;
              aState.revealed = true;
              answerBox.hidden = false;
              revealBtn.textContent = "收起答案与解析";
              applyAtomicRecommendation();
            };

            const attachTypingControls = (placeholder, submitLabel, checkFn) => {
              const row = document.createElement("div");
              row.className = "atomic-input-row";
              const inp = document.createElement("input");
              inp.type = "text";
              inp.className = "atomic-text-input";
              if (item.kind === "jp") inp.lang = "ja";
              inp.placeholder = placeholder;
              inp.value = aState.typedValue || "";
              inp.disabled = aState.answered;
              if (aState.answered && aState.isCorrect !== null) {
                inp.classList.add(aState.isCorrect ? "is-correct" : "is-wrong");
              }
              const submitBtn = document.createElement("button");
              submitBtn.type = "button";
              submitBtn.className = "copy-btn atomic-check-btn";
              submitBtn.textContent = submitLabel;
              submitBtn.disabled = aState.answered;
              const runCheck = () => {
                if (aState.answered) return;
                const val = String(inp.value || "").trim();
                if (!val) { inp.focus(); return; }
                aState.typedValue = val;
                const ok = Boolean(checkFn(val));
                inp.disabled = true;
                submitBtn.disabled = true;
                inp.classList.remove("is-correct", "is-wrong");
                inp.classList.add(ok ? "is-correct" : "is-wrong");
                finishAtomicAttempt(ok, ok ? "回答正确 ✓" : "回答有误，请对照下方答案");
              };
              inp.addEventListener("input", () => { aState.typedValue = inp.value; });
              inp.addEventListener("keydown", (ev) => {
                if (ev.key === "Enter" && !ev.isComposing) {
                  ev.preventDefault();
                  runCheck();
                }
              });
              submitBtn.addEventListener("click", runCheck);
              row.appendChild(inp);
              row.appendChild(submitBtn);
              interactStage.appendChild(row);
              interactStage.hidden = false;
            };

            if (subKind === "jp_vocab") {
              const spec = resolveJpVocabSpec(item);
              promptWrap.appendChild(buildJpVocabStemEl(item.prompt || "", spec.targetWord));
              if (Array.isArray(spec.options) && spec.options.length >= 2) {
                if (!Array.isArray(aState.shuffledOptions) || aState.shuffledOptions.length !== spec.options.length) {
                  aState.shuffledOptions = shuffleAtomicCopy(spec.options);
                }
                const optWrap = document.createElement("div");
                optWrap.className = "quiz-options atomic-quiz-options";
                optWrap.lang = "ja";
                const optBtns = [];
                aState.shuffledOptions.forEach((optText, optIdx) => {
                  const btn = document.createElement("button");
                  btn.type = "button";
                  btn.className = "quiz-option";
                  const letter = document.createElement("span");
                  letter.className = "opt-letter";
                  letter.textContent = String.fromCharCode(65 + optIdx);
                  const txtSpan = document.createElement("span");
                  txtSpan.lang = "ja";
                  txtSpan.textContent = optText;
                  btn.appendChild(letter);
                  btn.appendChild(txtSpan);
                  const isAns = optText === spec.answer;
                  if (aState.answered) {
                    btn.disabled = true;
                    if (isAns) btn.classList.add("is-correct");
                    else if (aState.selectedOption === optText) btn.classList.add("is-wrong");
                  }
                  btn.addEventListener("click", () => {
                    if (aState.answered) return;
                    aState.selectedOption = optText;
                    optBtns.forEach((b, i) => {
                      b.disabled = true;
                      const val = aState.shuffledOptions[i];
                      if (val === spec.answer) b.classList.add("is-correct");
                      else if (val === optText) b.classList.add("is-wrong");
                    });
                    finishAtomicAttempt(isAns, isAns ? "选择正确 ✓" : `选错了，正解是：${spec.answer}`);
                  });
                  optBtns.push(btn);
                  optWrap.appendChild(btn);
                });
                interactStage.appendChild(optWrap);
                interactStage.hidden = false;
              } else {
                const legacyNote = document.createElement("p");
                legacyNote.className = "muted-note atomic-legacy-hint";
                legacyNote.textContent = "旧版错题未收录原选项，可盲填核对或直接看答案";
                interactStage.appendChild(legacyNote);
                attachTypingControls("输入空格词汇或读音（回车核对）...", "核对答案", (val) => {
                  return normAtomicJp(val) === normAtomicJp(spec.answer);
                });
              }
            } else if (subKind === "jp_drill") {
              const pLines = String(item.prompt || "").split(/\r?\n/);
              pLines.forEach((ln, li) => {
                const p = document.createElement("p");
                p.className = li === 0 ? "atomic-prompt" : "atomic-subprompt";
                p.lang = "ja";
                p.textContent = ln;
                promptWrap.appendChild(p);
              });
              const spec = resolveJpDrillSpec(item);
              const acceptedSet = buildDrillAcceptedAnswers(spec.answer, spec.verbEntry);
              const hasChoices = Array.isArray(spec.choices) && spec.choices.length >= 2;
              if (!aState.mode) aState.mode = hasChoices ? "mcq" : "type";
              if (hasChoices) {
                const modeToggle = document.createElement("button");
                modeToggle.type = "button";
                modeToggle.className = "tool-toggle atomic-mode-toggle";
                modeToggle.textContent = aState.mode === "mcq" ? "切换盲打" : "切换选项";
                modeToggle.addEventListener("click", () => {
                  aState.mode = aState.mode === "mcq" ? "type" : "mcq";
                  aState.answered = false;
                  aState.isCorrect = null;
                  aState.verdict = "";
                  aState.selectedOption = null;
                  aState.typedValue = "";
                  renderReviewQueue();
                });
                headLeft.appendChild(modeToggle);
              }
              if (aState.mode === "mcq" && hasChoices) {
                if (!Array.isArray(aState.shuffledOptions) || aState.shuffledOptions.length !== spec.choices.length) {
                  aState.shuffledOptions = shuffleAtomicCopy(spec.choices);
                }
                const grid = document.createElement("div");
                grid.className = "drill-choices atomic-drill-choices";
                const choiceBtns = [];
                aState.shuffledOptions.forEach((choice) => {
                  const b = document.createElement("button");
                  b.type = "button";
                  b.className = "drill-choice";
                  b.lang = "ja";
                  b.textContent = choice;
                  const isAns = choice === spec.answer || stripAtomicReadingHint(choice) === stripAtomicReadingHint(spec.answer);
                  if (aState.answered) {
                    b.disabled = true;
                    if (isAns) b.classList.add("is-correct");
                    else if (aState.selectedOption === choice) b.classList.add("is-wrong");
                  }
                  b.addEventListener("click", () => {
                    if (aState.answered) return;
                    aState.selectedOption = choice;
                    choiceBtns.forEach((el, i) => {
                      el.disabled = true;
                      const val = aState.shuffledOptions[i];
                      const elAns = val === spec.answer || stripAtomicReadingHint(val) === stripAtomicReadingHint(spec.answer);
                      if (elAns) el.classList.add("is-correct");
                      else if (val === choice) el.classList.add("is-wrong");
                    });
                    finishAtomicAttempt(isAns, isAns ? "反射准确 ✓" : `选错了，正解是：${spec.answer}`);
                  });
                  choiceBtns.push(b);
                  grid.appendChild(b);
                });
                interactStage.appendChild(grid);
                interactStage.hidden = false;
              } else {
                attachTypingControls("输入变形结果（支持汉字或平假名，回车核对）...", "核对答案", (val) => {
                  return acceptedSet.has(normAtomicJp(val));
                });
              }
              if (spec.tts) {
                const audioBtn = document.createElement("button");
                audioBtn.type = "button";
                audioBtn.className = "tool-toggle atomic-audio-btn";
                audioBtn.textContent = "🔊 听发音";
                audioBtn.addEventListener("click", () => playAtomicJpAudio(spec.tts));
                answerBox.insertBefore(audioBtn, answerBox.firstChild?.nextSibling || null);
              }
            } else if (subKind === "jp_cloze") {
              const spec = resolveJpClozeSpec(item);
              if (spec.mode === "pills") {
                const promptLabel = document.createElement("p");
                promptLabel.className = "muted-note atomic-subprompt";
                promptLabel.textContent = "点击正确助词填入空格：";
                promptWrap.appendChild(promptLabel);
                if (!Array.isArray(aState.clozeShuffled)) {
                  aState.clozeShuffled = spec.slots.map((sl) => shuffleAtomicCopy(sl.options || []));
                }
                const inline = document.createElement("div");
                inline.className = "cloze-inline atomic-cloze-inline";
                inline.lang = "ja";
                const totalSlots = spec.slots.length;
                spec.segments.forEach((seg, sIdx) => {
                  if (seg) {
                    const segSpan = document.createElement("span");
                    segSpan.className = "cloze-seg";
                    segSpan.textContent = seg;
                    inline.appendChild(segSpan);
                  }
                  if (sIdx < totalSlots) {
                    const sl = spec.slots[sIdx];
                    const opts = aState.clozeShuffled[sIdx] || sl.options || [];
                    const grp = document.createElement("span");
                    grp.className = "cloze-slot-group";
                    const pillBtns = [];
                    opts.forEach((optVal) => {
                      const pill = document.createElement("button");
                      pill.type = "button";
                      pill.className = "cloze-pill";
                      pill.textContent = optVal;
                      const lockedVal = aState.clozeLocked[sIdx];
                      if (lockedVal !== undefined) {
                        pill.disabled = true;
                        if (optVal === sl.answer) pill.classList.add("is-correct");
                        else if (optVal === lockedVal) pill.classList.add("is-wrong");
                      }
                      pill.addEventListener("click", () => {
                        if (aState.clozeLocked[sIdx] !== undefined || aState.answered) return;
                        aState.clozeLocked[sIdx] = optVal;
                        aState.clozeOk[sIdx] = optVal === sl.answer;
                        pillBtns.forEach((pb) => {
                          pb.disabled = true;
                          if (pb.textContent === sl.answer) pb.classList.add("is-correct");
                          else if (pb === pill) pb.classList.add("is-wrong");
                        });
                        if (Object.keys(aState.clozeLocked).length === totalSlots) {
                          const allOk = spec.slots.every((_, idx) => Boolean(aState.clozeOk[idx]));
                          finishAtomicAttempt(allOk, allOk ? "助词全部精准 ✓" : "有空位选混了，对照下方解析");
                        }
                      });
                      pillBtns.push(pill);
                      grp.appendChild(pill);
                    });
                    inline.appendChild(grp);
                  }
                });
                interactStage.appendChild(inline);
                interactStage.hidden = false;
              } else if (spec.mode === "inline_input") {
                const promptLabel = document.createElement("p");
                promptLabel.className = "muted-note atomic-subprompt";
                promptLabel.textContent = "在空格中填入正确助词：";
                promptWrap.appendChild(promptLabel);
                const inline = document.createElement("div");
                inline.className = "cloze-inline atomic-cloze-inline";
                inline.lang = "ja";
                const inputs = [];
                spec.segments.forEach((seg, sIdx) => {
                  if (seg) {
                    const segSpan = document.createElement("span");
                    segSpan.className = "cloze-seg";
                    segSpan.textContent = seg;
                    inline.appendChild(segSpan);
                  }
                  if (sIdx < spec.answers.length) {
                    const inp = document.createElement("input");
                    inp.type = "text";
                    inp.className = "atomic-inline-input";
                    inp.lang = "ja";
                    inp.size = Math.max(2, spec.answers[sIdx].length + 1);
                    inp.value = aState.clozeValues[sIdx] || "";
                    inp.disabled = aState.answered;
                    if (aState.answered) {
                      inp.classList.add(aState.clozeOk[sIdx] ? "is-correct" : "is-wrong");
                    }
                    inp.addEventListener("input", () => { aState.clozeValues[sIdx] = inp.value; });
                    inputs.push({ inp, ans: spec.answers[sIdx], idx: sIdx });
                    inline.appendChild(inp);
                  }
                });
                const checkBtn = document.createElement("button");
                checkBtn.type = "button";
                checkBtn.className = "copy-btn atomic-check-btn";
                checkBtn.textContent = "核对助词";
                checkBtn.disabled = aState.answered;
                const runCheck = () => {
                  if (aState.answered) return;
                  let allOk = true;
                  inputs.forEach(({ inp, ans, idx }) => {
                    const ok = normAtomicJp(inp.value) === normAtomicJp(ans);
                    aState.clozeValues[idx] = inp.value;
                    aState.clozeOk[idx] = ok;
                    inp.disabled = true;
                    inp.classList.remove("is-correct", "is-wrong");
                    inp.classList.add(ok ? "is-correct" : "is-wrong");
                    if (!ok) allOk = false;
                  });
                  checkBtn.disabled = true;
                  finishAtomicAttempt(allOk, allOk ? "助词全部精准 ✓" : "有空位填错了，对照下方答案");
                };
                inputs.forEach(({ inp }) => {
                  inp.addEventListener("keydown", (ev) => {
                    if (ev.key === "Enter" && !ev.isComposing) { ev.preventDefault(); runCheck(); }
                  });
                });
                checkBtn.addEventListener("click", runCheck);
                const actRow = document.createElement("div");
                actRow.className = "action-row";
                actRow.appendChild(checkBtn);
                interactStage.appendChild(inline);
                interactStage.appendChild(actRow);
                interactStage.hidden = false;
              } else {
                const promptP = document.createElement("p");
                promptP.className = "atomic-prompt";
                promptP.lang = "ja";
                promptP.textContent = item.prompt || "";
                promptWrap.appendChild(promptP);
                attachTypingControls("输入完整句子（回车核对）...", "核对助词", (val) => {
                  return normAtomicJp(val) === normAtomicJp(spec.answer);
                });
              }
            } else if (subKind === "jp_builder") {
              const spec = resolveJpBuilderSpec(item);
              if (spec && spec.chunks.length >= 2) {
                if (spec.cn_prompt) {
                  const cnP = document.createElement("p");
                  cnP.className = "atomic-prompt";
                  cnP.textContent = spec.cn_prompt;
                  promptWrap.appendChild(cnP);
                } else {
                  const lbl = document.createElement("p");
                  lbl.className = "muted-note atomic-subprompt";
                  lbl.textContent = "点击下方日语词块按正确语序拼句：";
                  promptWrap.appendChild(lbl);
                }
                if (!Array.isArray(aState.builderPool)) {
                  aState.builderPool = shuffleAtomicCopy(spec.chunks.map((_, i) => i));
                }
                if (!Array.isArray(aState.builderOrder)) {
                  aState.builderOrder = [];
                }
                const frame = document.createElement("div");
                frame.className = "jlpt-builder-frame atomic-builder-frame";
                frame.lang = "ja";
                if (spec.prefix_jp) {
                  const pre = document.createElement("span");
                  pre.className = "builder-fixed";
                  pre.textContent = spec.prefix_jp;
                  frame.appendChild(pre);
                }
                const slotsEl = document.createElement("div");
                slotsEl.className = "builder-slots atomic-builder-slots";
                if (aState.answered && aState.isCorrect !== null) {
                  slotsEl.classList.add(aState.isCorrect ? "is-correct" : "is-wrong");
                }
                frame.appendChild(slotsEl);
                if (spec.suffix_jp) {
                  const suf = document.createElement("span");
                  suf.className = "builder-fixed";
                  suf.textContent = spec.suffix_jp;
                  frame.appendChild(suf);
                }
                const poolEl = document.createElement("div");
                poolEl.className = "builder-pool atomic-builder-pool";
                poolEl.lang = "ja";
                const checkBtn = document.createElement("button");
                checkBtn.type = "button";
                checkBtn.className = "copy-btn atomic-check-btn";
                checkBtn.textContent = "核对语序";
                checkBtn.disabled = aState.answered;
                const resetBtn = document.createElement("button");
                resetBtn.type = "button";
                resetBtn.className = "tool-toggle";
                resetBtn.textContent = "重置";
                resetBtn.disabled = aState.answered;
                const renderLocalBuilder = () => {
                  slotsEl.innerHTML = "";
                  if (!aState.builderOrder.length) {
                    const ph = document.createElement("span");
                    ph.className = "builder-placeholder";
                    ph.textContent = `点击下方词块拼出句子（0/${spec.chunks.length}）`;
                    slotsEl.appendChild(ph);
                  } else {
                    aState.builderOrder.forEach((origIdx, pos) => {
                      const chip = document.createElement("button");
                      chip.type = "button";
                      chip.className = "builder-chip in-slot";
                      chip.textContent = spec.chunks[origIdx] || "";
                      chip.disabled = aState.answered;
                      chip.addEventListener("click", () => {
                        if (aState.answered) return;
                        aState.builderOrder.splice(pos, 1);
                        renderLocalBuilder();
                      });
                      slotsEl.appendChild(chip);
                    });
                  }
                  const used = new Set(aState.builderOrder);
                  poolEl.innerHTML = "";
                  aState.builderPool.forEach((origIdx) => {
                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "builder-chip";
                    btn.textContent = spec.chunks[origIdx] || "";
                    btn.disabled = aState.answered || used.has(origIdx);
                    btn.classList.toggle("is-used", used.has(origIdx));
                    btn.addEventListener("click", () => {
                      if (aState.answered || used.has(origIdx)) return;
                      aState.builderOrder.push(origIdx);
                      renderLocalBuilder();
                    });
                    poolEl.appendChild(btn);
                  });
                };
                checkBtn.addEventListener("click", () => {
                  if (aState.answered || aState.builderOrder.length < spec.chunks.length) return;
                  const userChunks = aState.builderOrder.map((ci) => spec.chunks[ci] || "");
                  const assembled = `${spec.prefix_jp}${userChunks.join("")}${spec.suffix_jp}`;
                  const exactMatch = normAtomicJp(assembled) === normAtomicJp(item.reference);
                  let isOk = exactMatch;
                  let msg = exactMatch ? "语序完全正确 ✓" : "语序有误：请核对参考句与解析";
                  if (!exactMatch && window.__SYNC_MERGE__?.gradeJpBuilderOrder) {
                    const gr = window.__SYNC_MERGE__.gradeJpBuilderOrder(
                      userChunks,
                      spec.chunks,
                      spec.accepted_orders,
                      spec.swappable_groups
                    );
                    isOk = Boolean(gr.isOk);
                    if (gr.message) msg = gr.message;
                  }
                  checkBtn.disabled = true;
                  resetBtn.disabled = true;
                  slotsEl.classList.add(isOk ? "is-correct" : "is-wrong");
                  renderLocalBuilder();
                  finishAtomicAttempt(isOk, msg);
                });
                resetBtn.addEventListener("click", () => {
                  if (aState.answered) return;
                  aState.builderOrder = [];
                  renderLocalBuilder();
                });
                renderLocalBuilder();
                const actRow = document.createElement("div");
                actRow.className = "action-row";
                actRow.appendChild(checkBtn);
                actRow.appendChild(resetBtn);
                interactStage.appendChild(frame);
                interactStage.appendChild(poolEl);
                interactStage.appendChild(actRow);
                interactStage.hidden = false;
              } else {
                const promptP = document.createElement("p");
                promptP.className = "atomic-prompt";
                promptP.lang = "ja";
                promptP.textContent = item.prompt || "";
                promptWrap.appendChild(promptP);
              }
            } else if (subKind === "en_builder") {
              const spec = resolveEnBuilderSpec(item);
              if (spec && spec.chunks.length >= 2) {
                if (spec.context) {
                  const ctxP = document.createElement("p");
                  ctxP.className = "atomic-prompt";
                  ctxP.textContent = spec.context;
                  promptWrap.appendChild(ctxP);
                } else {
                  const lbl = document.createElement("p");
                  lbl.className = "muted-note atomic-subprompt";
                  lbl.textContent = "点击下方英文词块按自然语序拼句：";
                  promptWrap.appendChild(lbl);
                }
                const requiredCount = Math.max(1, spec.chunks.length - (spec.distractor ? 1 : 0));
                if (!Array.isArray(aState.builderPool)) {
                  aState.builderPool = shuffleAtomicCopy(spec.chunks.map((_, i) => i));
                }
                if (!Array.isArray(aState.builderOrder)) {
                  aState.builderOrder = [];
                }
                const slotsEl = document.createElement("div");
                slotsEl.className = "builder-slots atomic-builder-slots";
                if (aState.answered && aState.isCorrect !== null) {
                  slotsEl.classList.add(aState.isCorrect ? "is-correct" : "is-wrong");
                }
                const poolEl = document.createElement("div");
                poolEl.className = "builder-pool atomic-builder-pool";
                const checkBtn = document.createElement("button");
                checkBtn.type = "button";
                checkBtn.className = "copy-btn atomic-check-btn";
                checkBtn.textContent = "核对语序";
                checkBtn.disabled = aState.answered;
                const resetBtn = document.createElement("button");
                resetBtn.type = "button";
                resetBtn.className = "tool-toggle";
                resetBtn.textContent = "重置";
                resetBtn.disabled = aState.answered;
                const renderLocalEnBuilder = () => {
                  slotsEl.innerHTML = "";
                  if (!aState.builderOrder.length) {
                    const ph = document.createElement("span");
                    ph.className = "builder-placeholder";
                    ph.textContent = `点击下方英文词块拼出句子（0/${requiredCount}）`;
                    slotsEl.appendChild(ph);
                  } else {
                    aState.builderOrder.forEach((origIdx, pos) => {
                      const chip = document.createElement("button");
                      chip.type = "button";
                      chip.className = "builder-chip in-slot";
                      chip.textContent = spec.chunks[origIdx] || "";
                      chip.disabled = aState.answered;
                      chip.addEventListener("click", () => {
                        if (aState.answered) return;
                        aState.builderOrder.splice(pos, 1);
                        renderLocalEnBuilder();
                      });
                      slotsEl.appendChild(chip);
                    });
                  }
                  const used = new Set(aState.builderOrder);
                  poolEl.innerHTML = "";
                  aState.builderPool.forEach((origIdx) => {
                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "builder-chip";
                    btn.textContent = spec.chunks[origIdx] || "";
                    btn.hidden = used.has(origIdx);
                    btn.disabled = aState.answered;
                    btn.addEventListener("click", () => {
                      if (aState.answered || used.has(origIdx)) return;
                      aState.builderOrder.push(origIdx);
                      renderLocalEnBuilder();
                    });
                    poolEl.appendChild(btn);
                  });
                };
                checkBtn.addEventListener("click", () => {
                  if (aState.answered || aState.builderOrder.length < requiredCount) return;
                  const parts = aState.builderOrder.map((ci) => spec.chunks[ci] || "").filter(Boolean);
                  const assembled = [spec.prefix, ...parts, spec.suffix].filter(Boolean).join(" ");
                  const normUser = normAtomicEn(assembled);
                  const isOk = spec.accepted.some((cand) => normAtomicEn(cand) === normUser);
                  checkBtn.disabled = true;
                  resetBtn.disabled = true;
                  slotsEl.classList.add(isOk ? "is-correct" : "is-wrong");
                  renderLocalEnBuilder();
                  finishAtomicAttempt(isOk, isOk ? "语序完全正确 ✓" : "语序有误：请核对参考句与解析");
                });
                resetBtn.addEventListener("click", () => {
                  if (aState.answered) return;
                  aState.builderOrder = [];
                  renderLocalEnBuilder();
                });
                renderLocalEnBuilder();
                const actRow = document.createElement("div");
                actRow.className = "action-row";
                actRow.appendChild(checkBtn);
                actRow.appendChild(resetBtn);
                interactStage.appendChild(slotsEl);
                interactStage.appendChild(poolEl);
                interactStage.appendChild(actRow);
                interactStage.hidden = false;
              } else {
                const promptP = document.createElement("p");
                promptP.className = "atomic-prompt";
                promptP.textContent = item.prompt || "";
                promptWrap.appendChild(promptP);
              }
            } else if (subKind === "en_cw") {
              const spec = resolveEnCwSpec(item);
              if (spec) {
                const sentP = document.createElement("p");
                sentP.className = "atomic-prompt atomic-cw-sentence";
                const m = spec.sentence.match(/([A-Za-z]*)_{3,}/);
                if (m && m.index !== undefined) {
                  sentP.appendChild(document.createTextNode(spec.sentence.slice(0, m.index)));
                  const tok = document.createElement("span");
                  tok.className = "cw-token";
                  if (spec.prefix) {
                    const pre = document.createElement("span");
                    pre.className = "cw-prefix";
                    pre.textContent = spec.prefix;
                    tok.appendChild(pre);
                  }
                  const inp = document.createElement("input");
                  inp.type = "text";
                  inp.className = "atomic-inline-input cw-review-input";
                  inp.size = Math.max(4, spec.answer.length + 1);
                  inp.autocomplete = "off";
                  inp.spellcheck = false;
                  inp.placeholder = "...";
                  inp.value = aState.typedValue || "";
                  inp.disabled = aState.answered;
                  if (aState.answered && aState.isCorrect !== null) {
                    inp.classList.add(aState.isCorrect ? "is-correct" : "is-wrong");
                  }
                  tok.appendChild(inp);
                  sentP.appendChild(tok);
                  sentP.appendChild(document.createTextNode(spec.sentence.slice(m.index + m[0].length)));
                  const checkBtn = document.createElement("button");
                  checkBtn.type = "button";
                  checkBtn.className = "copy-btn atomic-check-btn";
                  checkBtn.textContent = "核对拼写";
                  checkBtn.disabled = aState.answered;
                  const runCheck = () => {
                    if (aState.answered) return;
                    const rawVal = String(inp.value || "").trim().toLowerCase();
                    if (!rawVal) { inp.focus(); return; }
                    aState.typedValue = inp.value;
                    const ansLow = spec.answer.toLowerCase();
                    const fullLow = spec.full_word.toLowerCase();
                    const ok = rawVal === ansLow || rawVal === fullLow;
                    inp.disabled = true;
                    checkBtn.disabled = true;
                    inp.classList.remove("is-correct", "is-wrong");
                    inp.classList.add(ok ? "is-correct" : "is-wrong");
                    finishAtomicAttempt(ok, ok ? `拼写正确 ✓（${spec.full_word}）` : `拼写有误，正解是：${spec.full_word}`);
                  };
                  inp.addEventListener("input", () => { aState.typedValue = inp.value; });
                  inp.addEventListener("keydown", (ev) => {
                    if (ev.key === "Enter" && !ev.isComposing) { ev.preventDefault(); runCheck(); }
                  });
                  checkBtn.addEventListener("click", runCheck);
                  const actRow = document.createElement("div");
                  actRow.className = "action-row";
                  actRow.appendChild(checkBtn);
                  interactStage.appendChild(actRow);
                  interactStage.hidden = false;
                } else {
                  sentP.textContent = spec.sentence;
                }
                promptWrap.appendChild(sentP);
              } else {
                const promptP = document.createElement("p");
                promptP.className = "atomic-prompt";
                promptP.textContent = item.prompt || "";
                promptWrap.appendChild(promptP);
              }
            } else {
              const promptP = document.createElement("p");
              promptP.className = "atomic-prompt";
              if (item.kind === "jp") promptP.lang = "ja";
              promptP.textContent = item.prompt || "";
              promptWrap.appendChild(promptP);
            }

            applyAtomicRecommendation();

            revealBtn.addEventListener("click", () => {
              const show = answerBox.hidden;
              aState.revealed = show;
              answerBox.hidden = !show;
              revealBtn.textContent = show ? "收起答案与解析" : defaultRevealLabel;
            });

            card.appendChild(head);
            card.appendChild(promptWrap);
            if (!interactStage.hidden) card.appendChild(interactStage);
            card.appendChild(verdictEl);
            card.appendChild(revealRow);
            card.appendChild(answerBox);
            listFrag.appendChild(card);
            return;
          }

          const meta = document.createElement("p");
          meta.className = "meta-line";
          meta.textContent = `${item.kind === "jp" ? "中译日回译" : "中译英回译"} · 学于 ${item.completed_date} · 第 ${fsrsState.fsrs_reps + 1} 轮 · ${stabLabel}${lapseLabel}`;

          const promptWrap = document.createElement("div");
          promptWrap.className = "prompt-stage";
          const prompt = document.createElement("p");
          prompt.className = "prompt-cn";
          prompt.textContent = item.prompt || "";
          promptWrap.appendChild(prompt);

          const box = document.createElement("textarea");
          box.className = "draft-box";
          box.rows = 3;
          if (item.kind === "jp") box.lang = "ja";
          box.placeholder = "合书盲写回译（写完展开参考核对）...";
          if (reviewUnsavedDrafts.has(item.id)) {
            box.value = reviewUnsavedDrafts.get(item.id);
          }
          box.addEventListener("input", () => {
            reviewUnsavedDrafts.set(item.id, box.value);
          });

          const details = document.createElement("details");
          details.className = "reveal-box";
          const summary = document.createElement("summary");
          summary.textContent = "核对参考答案与当时草稿";
          details.appendChild(summary);
          appendReviewReference(details, item);
          if (item.hint_note) {
            const noteP = document.createElement("p");
            noteP.className = "muted-note";
            noteP.textContent = item.hint_note;
            details.appendChild(noteP);
          }
          if (item.user_draft) {
            const draftP = document.createElement("p");
            draftP.className = "muted-note";
            if (item.kind === "jp") draftP.lang = "ja";
            draftP.textContent = `上次作答：${item.user_draft}`;
            details.appendChild(draftP);
          }

          const gradeWrap = document.createElement("div");
          gradeWrap.className = "grade-result";
          gradeWrap.hidden = true;

          const recHint = document.createElement("p");
          recHint.className = "fsrs-rec-hint";
          recHint.hidden = true;

          const { bar: ratingBar, btns: ratingBtns } = buildRatingBar(() => box.value);

          const actions = document.createElement("div");
          actions.className = "action-row";
          const gradeBtn = document.createElement("button");
          gradeBtn.type = "button";
          gradeBtn.className = "copy-btn";
          gradeBtn.textContent = "AI 批改";
          gradeBtn.addEventListener("click", async () => {
            const draft = (box.value || "").trim();
            if (!draft) {
              box.focus();
              return;
            }
            const origLabel = gradeBtn.textContent;
            gradeBtn.disabled = true;
            gradeBtn.textContent = "批改中...";
            const gMode = item.kind === "jp" ? "jp" : "en";
            const isEssayCard =
              gMode === "en" &&
              (item.writing_mode === "essay" || String(item.id || "").startsWith("en_essay_"));
            try {
              const payload = {
                mode: gMode,
                prompt_cn: item.prompt || "",
                user_draft: draft,
                reference: item.reference || "",
                is_retest: isEssayCard,
              };
              if (gMode === "jp") {
                payload.japanese_week = Number(item.japanese_week || JAPANESE_WEEK);
                payload.japanese_level = String(item.japanese_level || JAPANESE_LEVEL);
              }
              if (isEssayCard) {
                payload.writing_mode = "essay";
                payload.task_type =
                  item.task_type ||
                  (/write an email/i.test(String(item.prompt || ""))
                    ? "write_email"
                    : "academic_discussion");
                payload.scenario_text = item.scenario_text || item.prompt || "";
              }
              const resp = await callGeminiGrade(payload);
              renderGradeResult(gradeWrap, resp.result, gMode, {
                model: resp.model,
                userDraft: draft,
                japaneseWeek: payload.japanese_week,
                japaneseLevel: payload.japanese_level,
              });
              const resBugs = Array.isArray(resp.result?.bugs) ? resp.result.bugs : [];
              const isZeroBug = Boolean(resp.result?.is_zero_bug) && resBugs.length === 0;
              const recSet = isZeroBug ? new Set(["3", "4"]) : new Set(["1", "2"]);
              ratingBtns.forEach((b) => {
                b.classList.toggle("is-recommended", recSet.has(b.dataset.fsrsRating));
              });
              recHint.hidden = false;
              recHint.textContent = isZeroBug
                ? "AI 判定零硬伤：推荐点「记住了 Good / 秒答 Easy」（可自由选择任意档位）"
                : "AI 拆出硬伤：推荐点「忘了 Again / 吃力 Hard」（可自由选择任意档位）";
            } catch (err) {
              renderGradeError(gradeWrap, err?.message || "批改请求失败");
            } finally {
              gradeBtn.disabled = false;
              gradeBtn.textContent = origLabel;
            }
          });

          actions.appendChild(gradeBtn);
          actions.appendChild(archiveBtn);

          card.appendChild(meta);
          card.appendChild(promptWrap);
          card.appendChild(box);
          card.appendChild(actions);
          card.appendChild(recHint);
          card.appendChild(ratingBar);
          card.appendChild(gradeWrap);
          card.appendChild(details);
          listFrag.appendChild(card);
        });
        listEl.appendChild(listFrag);
      }

      if (histListEl) {
        histListEl.innerHTML = "";
        if (!history.length && !cloudHasMoreArchived) {
          const p = document.createElement("p");
          p.className = "muted-note";
          p.textContent = "暂无已收录的复习卡片。";
          histListEl.appendChild(p);
        } else {
          const histFrag = document.createDocumentFragment();
          const ARCHIVE_FOLD_LIMIT = 20;
          let archivedShown = 0;
          let archivedSkipped = 0;
          history.slice().reverse().forEach((item) => {
            if (item.archived && !reviewArchivedExpanded && archivedShown >= ARCHIVE_FOLD_LIMIT) {
              archivedSkipped += 1;
              return;
            }
            if (item.archived) archivedShown += 1;
            const row = document.createElement("div");
            row.className = "review-history-row";
            const fsrsApi = window.__SYNC_MERGE__;
            const st = fsrsApi?.initFsrsState
              ? fsrsApi.initFsrsState(item)
              : { fsrs_stability: Number(item.fsrs_stability || 0), fsrs_reps: Number(item.fsrs_reps || item.passed_count || 0), is_new: !(Number(item.fsrs_stability || 0) > 0) };
            const stabPart = st.is_new ? "新卡" : `稳定度 ${st.fsrs_stability >= 10 ? Math.round(st.fsrs_stability) : st.fsrs_stability.toFixed(1)} 天`;
            const statusText = item.archived
              ? `已掌握归档 ✓ · ${stabPart}`
              : `下次复习：${item.next_review_date || "待定"} · 第 ${st.fsrs_reps + 1} 轮 · ${stabPart}`;
            const textSpan = document.createElement("span");
            textSpan.className = "review-history-text";
            textSpan.textContent = `[${item.completed_date}] ${item.kind === "jp" ? "日语" : "英语"}：${item.prompt}（${statusText}）`;
            const toggleBtn = document.createElement("button");
            toggleBtn.type = "button";
            toggleBtn.className = "tool-toggle review-row-action";
            toggleBtn.textContent = item.archived ? "重学" : "归档";
            toggleBtn.addEventListener("click", () => {
              const nextCard = item.archived
                ? (fsrsApi?.relearnReviewCard
                    ? fsrsApi.relearnReviewCard(item, RUN_DATE)
                    : { ...item, archived: false, passed_count: 0, interval_days: 1, next_review_date: RUN_DATE, updated_at: nextCardUpdatedAt(item.updated_at) })
                : (fsrsApi?.archiveReviewCard
                    ? fsrsApi.archiveReviewCard(item, RUN_DATE)
                    : { ...item, archived: true, next_review_date: "", updated_at: nextCardUpdatedAt(item.updated_at) });
              upsertStudyHistory(nextCard);
              renderReviewQueue();
            });
            row.appendChild(textSpan);
            row.appendChild(toggleBtn);
            histFrag.appendChild(row);
          });
          if (!reviewArchivedExpanded && (archivedSkipped > 0 || cloudHasMoreArchived)) {
            const expandBtn = document.createElement("button");
            expandBtn.type = "button";
            expandBtn.className = "tool-toggle";
            expandBtn.id = "expand-archived-btn";
            expandBtn.textContent = loadingAllArchived
              ? "加载全部归档中..."
              : `展开全部归档记录（共 ${effectiveArchivedTotal} 条）`;
            expandBtn.disabled = loadingAllArchived;
            expandBtn.addEventListener("click", async () => {
              if (cloudHasMoreArchived && cloudEnabled) {
                if (loadingAllArchived) return;
                loadingAllArchived = true;
                expandBtn.disabled = true;
                expandBtn.textContent = "加载全部归档中...";
                try {
                  const resp = await fetch(`/api/sync?date=${encodeURIComponent(RUN_DATE)}&include_archived=1`, {
                    cache: "no-store",
                  });
                  const fullData = await resp.json().catch(() => ({}));
                  if (resp.ok && fullData?.ok && Array.isArray(fullData.history)) {
                    mergeCloudHistoryList(fullData.history);
                    cloudHasMoreArchived = Boolean(fullData.has_more_archived);
                    if (fullData.archived_total !== undefined) {
                      cloudArchivedTotal = Number(fullData.archived_total || 0);
                    }
                  }
                } catch (_) {}
                loadingAllArchived = false;
              }
              reviewArchivedExpanded = true;
              renderReviewQueue();
            });
            histFrag.appendChild(expandBtn);
          }
          histListEl.appendChild(histFrag);
        }
      }
    }

    const TRANS_ACTION_LABELS = {
      checkin: "已打卡 ✓",
      review_4d: "已排入 4 天后复习 ✓",
      review_1d: "已排入明日复习 ✓",
    };

    function refreshTranslationDecisionUI() {
      const doneMap = loadJSON(transDoneKey, {}) || {};
      document.querySelectorAll(".trans-decision-row[data-trans-decision-row]").forEach((row) => {
        const key = row.dataset.transDecisionRow || "";
        const chosen = doneMap[key] || "";
        row.querySelectorAll(".trans-decision-btn").forEach((btn) => {
          const active = Boolean(chosen) && btn.dataset.transAction === chosen;
          btn.classList.toggle("active", active);
          btn.classList.toggle("is-selected", active);
          btn.setAttribute("aria-pressed", active ? "true" : "false");
        });
      });
      document.querySelectorAll(".grade-decision-bar[data-grade-decision-key]").forEach((bar) => {
        const key = bar.dataset.gradeDecisionKey || "";
        const chosen = doneMap[key] || "";
        bar.querySelectorAll(".grade-decision-btn").forEach((btn) => {
          const active = Boolean(chosen) && btn.dataset.gradeDecisionAction === chosen;
          btn.classList.toggle("is-selected", active);
          btn.setAttribute("aria-pressed", active ? "true" : "false");
        });
        const statusSpan = bar.querySelector(".grade-decision-status");
        if (statusSpan && chosen && TRANS_ACTION_LABELS[chosen] && !statusSpan.textContent) {
          statusSpan.textContent = TRANS_ACTION_LABELS[chosen];
        }
      });
      if (doneMap.en) {
        const enStatus = document.getElementById("en-output-status");
        if (enStatus && !enStatus.textContent && TRANS_ACTION_LABELS[doneMap.en]) {
          enStatus.textContent = TRANS_ACTION_LABELS[doneMap.en];
        }
      }
      jpDraftBoxes.forEach((_, idx) => {
        const chosen = doneMap[`jp_${idx}`];
        if (!chosen) return;
        const st = document.querySelector(`[data-jp-decision-status="${idx}"]`);
        if (st && !st.textContent && TRANS_ACTION_LABELS[chosen]) {
          st.textContent = TRANS_ACTION_LABELS[chosen];
        }
      });
    }

    function commitTranslationDecision(mode, idx, action, inlineStatusEl = null) {
      if (!TRANS_ACTION_LABELS[action]) return;
      const safeMode = mode === "jp" ? "jp" : "en";
      const safeIdx = Number.isFinite(Number(idx)) ? Number(idx) : 0;
      const key = safeMode === "jp" ? `jp_${safeIdx}` : "en";
      const doneMap = loadJSON(transDoneKey, {}) || {};
      doneMap[key] = action;
      saveJSON(transDoneKey, doneMap);
      syncToCloud({
        action: "daily_patch",
        date: RUN_DATE,
        kind: "trans_done",
        patch: { [key]: action },
      });

      const baseLabel = TRANS_ACTION_LABELS[action];
      const data = loadTodayStudyData();
      if (action === "review_4d" || action === "review_1d") {
        const days = action === "review_4d" ? 4 : 1;
        if (safeMode === "en") {
          const en = data?.en_translation || {};
          const draftBox = document.getElementById("en-draft-box");
          upsertStudyHistory({
            id: `en_${RUN_DATE}`,
            kind: "en",
            card_type: "writing",
            sub_kind: "en_translation",
            source_date: RUN_DATE,
            prompt: en.cn_prompt || (document.getElementById("en-cn-prompt")?.textContent || "").trim(),
            reference: en.reference_en || "",
            hint_note: (en.skeleton_patterns || en.lego_blocks || []).join(" / "),
            user_draft: String(draftBox?.value || "").trim(),
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, days),
            interval_days: days,
            passed_count: 0,
          });
        } else {
          const jpList = Array.isArray(data?.jp_translation) ? data.jp_translation : [];
          const item = jpList[safeIdx] || {};
          const draftBox = document.querySelector(`[data-draft-key="today_jp_${safeIdx}"]`);
          upsertStudyHistory({
            id: `jp_${RUN_DATE}_${safeIdx}`,
            kind: "jp",
            card_type: "writing",
            sub_kind: "jp_translation",
            source_date: RUN_DATE,
            prompt: item.cn_prompt || "",
            reference: String(item.polite_jp || "").trim(),
            reference_kana: String(item.polite_kana || "").trim(),
            hint_note: item.particle_breakdown_cn || "",
            user_draft: String(draftBox?.value || "").trim(),
            japanese_week: JAPANESE_WEEK,
            japanese_level: JAPANESE_LEVEL,
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, days),
            interval_days: days,
            passed_count: 0,
          });
        }
        renderReviewQueue();
      }

      if (safeMode === "en") {
        enWritingSubmittedToday = true;
        const eno = getEnOutputProgress();
        maybeCompleteEnOutput(true);
        const statusEl = document.getElementById("en-output-status");
        const msg = eno.allDone
          ? baseLabel
          : `${baseLabel}；完成本页剩余 ${eno.bTotal - eno.bDone} 道连词成句后自动打卡`;
        if (statusEl) statusEl.textContent = msg;
        if (inlineStatusEl) inlineStatusEl.textContent = msg;
      } else {
        const allJpDone = isJpSentencesSubmittedToday();
        if (allJpDone) {
          jpOutputSubmittedToday = true;
          maybeCompleteJpOutput(true);
        } else {
          renderTaskSubProgress();
        }
        const statusEl = document.querySelector(`[data-jp-decision-status="${safeIdx}"]`);
        const jpo = getJpOutputProgress();
        const msg = !allJpDone
          ? `${baseLabel}（其余句子完成后自动打卡）`
          : (jpo.allDone ? baseLabel : `${baseLabel}；完成 1 轮变形反射后自动打卡`);
        if (statusEl) statusEl.textContent = msg;
        if (inlineStatusEl) inlineStatusEl.textContent = msg;
      }
      refreshTranslationDecisionUI();
    }

    document.querySelectorAll(".trans-decision-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.transMode === "jp" ? "jp" : "en";
        const idx = mode === "jp" ? Number(btn.dataset.transIdx || "0") : 0;
        const action = btn.dataset.transAction || "";
        commitTranslationDecision(mode, idx, action);
      });
    });
    refreshTranslationDecisionUI();

