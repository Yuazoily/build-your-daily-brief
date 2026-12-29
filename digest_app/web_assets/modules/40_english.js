    // TOEFL interactive transcript & targeted audio-slice replay
    let examAudioLocked = false;
    let examAudioPlayedOnce = false;
    let examMaxPlayedSec = 0;
    let lastTimeUpdateWallMs = 0;
    let setExamAudioLockedState = null;
    const quizItemMaxPlayed = new WeakMap();
    const quizItemLastWallMs = new WeakMap();
    const quizItemPlayedOnce = new WeakSet();
    function notifyExamAudioLocked() {
      const badge = document.getElementById("en-listen-exam-badge");
      if (!badge) return;
      badge.hidden = false;
      const span = badge.querySelector("span");
      if (span) {
        if (!span.dataset.baseText) span.dataset.baseText = span.textContent || "";
        span.textContent = "模考锁定中：暂不可拖动或重听片段，完成全部 4 题或点击「切回精听复盘」后解锁。";
        clearTimeout(notifyExamAudioLocked._t);
        notifyExamAudioLocked._t = setTimeout(() => {
          if (examAudioLocked && span.dataset.baseText) span.textContent = span.dataset.baseText;
        }, 2600);
      }
    }
    document.querySelectorAll(".quiz-item-audio").forEach((el) => {
      el.addEventListener("timeupdate", () => {
        if (!examAudioLocked || el.ended || el.paused || el.seeking) return;
        const nowSec = el.currentTime || 0;
        const nowWall = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        const prevMax = quizItemMaxPlayed.get(el) || 0;
        const prevWall = quizItemLastWallMs.get(el) || 0;
        const elapsedSec = prevWall > 0 ? Math.max(0, (nowWall - prevWall) / 1000) : 0;
        const allowedDelta = Math.max(2.0, elapsedSec * (el.playbackRate || 1) + 1.5);
        if (nowSec > prevMax && nowSec - prevMax <= allowedDelta) {
          quizItemMaxPlayed.set(el, nowSec);
        }
        quizItemLastWallMs.set(el, nowWall);
      });
      el.addEventListener("seeking", () => {
        if (!examAudioLocked) return;
        const maxSec = quizItemMaxPlayed.get(el) || 0;
        if (Math.abs((el.currentTime || 0) - maxSec) > 1.5) {
          try { el.currentTime = maxSec; } catch (_) {}
          notifyExamAudioLocked();
        }
      });
      el.addEventListener("ended", () => {
        if (examAudioLocked) quizItemPlayedOnce.add(el);
      });
      el.addEventListener("play", () => {
        const nowWall = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        quizItemLastWallMs.set(el, nowWall);
        if (examAudioLocked && quizItemPlayedOnce.has(el)) {
          el.pause();
          notifyExamAudioLocked();
        }
      });
      el.addEventListener("pause", () => {
        quizItemLastWallMs.set(el, 0);
      });
    });
    const primaryEnAudio = document.getElementById("primary-listening-audio");
    const toeflQuizGate = document.querySelector("details.toefl-quiz-gate");
    const toeflAudioDoneHint = document.getElementById("toefl-audio-done-hint");
    const toeflTranscriptList = document.getElementById("toefl-transcript-list");
    if (primaryEnAudio) {
      primaryEnAudio.addEventListener("ended", () => {
        if (toeflQuizGate) toeflQuizGate.dataset.audioCompleted = "true";
        if (toeflAudioDoneHint) toeflAudioDoneHint.hidden = false;
      });
      const toeflLines = toeflTranscriptList
        ? Array.from(toeflTranscriptList.querySelectorAll(".toefl-line, .ielts-line"))
        : [];
      const toeflLineBounds = toeflLines.map((el) => ({
        start: Number(el.dataset.start || "0"),
        end: Number(el.dataset.end || "0"),
      }));
      let activeLineIdx = -1;
      let repeatTargetStart = null;
      let repeatTargetEnd = null;
      let activeRepeatBtn = null;
      let activeRepeatIdleLabel = "复读本句";
      let activeRepeatItemIdx = null;
      let repeatRafId = null;

      function stopRepeatWatcher() {
        if (repeatRafId !== null) {
          cancelAnimationFrame(repeatRafId);
          repeatRafId = null;
        }
      }

      function clearRepeatState(finishedNormally = false) {
        stopRepeatWatcher();
        repeatTargetStart = null;
        repeatTargetEnd = null;
        const doneIdx = finishedNormally ? activeRepeatItemIdx : null;
        activeRepeatItemIdx = null;
        if (activeRepeatBtn) {
          activeRepeatBtn.classList.remove("is-repeating");
          activeRepeatBtn.textContent = activeRepeatIdleLabel;
          activeRepeatBtn = null;
        }
        if (doneIdx !== null && doneIdx !== undefined && doneIdx !== "") {
          startRepeatCountdown(doneIdx);
        }
      }

      function syncActiveLine(nowSec) {
        if (!toeflLines.length) return;
        let nextIdx = -1;
        for (let i = 0; i < toeflLineBounds.length; i++) {
          const b = toeflLineBounds[i];
          if (nowSec >= b.start && nowSec < b.end) {
            nextIdx = i;
            break;
          }
        }
        if (nextIdx === -1 && nowSec > 0 && nowSec >= toeflLineBounds[toeflLineBounds.length - 1].end) {
          nextIdx = toeflLineBounds.length - 1;
        }
        if (nextIdx === activeLineIdx) return;
        if (activeLineIdx >= 0 && toeflLines[activeLineIdx]) {
          toeflLines[activeLineIdx].classList.remove("is-active");
        }
        if (nextIdx >= 0 && toeflLines[nextIdx]) {
          toeflLines[nextIdx].classList.add("is-active");
        }
        activeLineIdx = nextIdx;
      }

      function startRepeatWatcher() {
        stopRepeatWatcher();
        if (repeatTargetEnd === null || primaryEnAudio.paused || primaryEnAudio.ended) return;
        const tick = () => {
          if (repeatTargetEnd === null || primaryEnAudio.paused || primaryEnAudio.ended) {
            repeatRafId = null;
            return;
          }
          const nowSec = primaryEnAudio.currentTime || 0;
          syncActiveLine(nowSec);
          if (nowSec >= repeatTargetEnd - 0.03) {
            clearRepeatState(true);
            primaryEnAudio.pause();
            return;
          }
          repeatRafId = requestAnimationFrame(tick);
        };
        repeatRafId = requestAnimationFrame(tick);
      }

      function seekAndPlay(startSec, endSecOrNull, btnOrNull, playingLabel = "复读中") {
        if (examAudioLocked) {
          notifyExamAudioLocked();
          return;
        }
        clearRepeatState(false);
        if (endSecOrNull !== null && btnOrNull) {
          repeatTargetStart = startSec;
          repeatTargetEnd = endSecOrNull;
          activeRepeatBtn = btnOrNull;
          activeRepeatItemIdx = btnOrNull.classList.contains("en-repeat-play-btn")
            ? (btnOrNull.dataset.repeatIdx ?? null)
            : null;
          activeRepeatIdleLabel = btnOrNull.dataset.idleLabel || btnOrNull.textContent || "复读本句";
          btnOrNull.dataset.idleLabel = activeRepeatIdleLabel;
          btnOrNull.classList.add("is-repeating");
          btnOrNull.textContent = playingLabel;
        }
        const startPlay = () => {
          try {
            primaryEnAudio.currentTime = Math.max(0, startSec);
          } catch (_) {}
          const p = primaryEnAudio.play();
          if (p && typeof p.catch === "function") p.catch(() => {});
          if (repeatTargetEnd !== null) startRepeatWatcher();
        };
        if (primaryEnAudio.readyState >= 1) {
          startPlay();
        } else {
          primaryEnAudio.addEventListener("loadedmetadata", startPlay, { once: true });
          primaryEnAudio.load();
        }
      }

      primaryEnAudio.addEventListener("play", () => {
        lastTimeUpdateWallMs = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        if (repeatTargetEnd !== null) startRepeatWatcher();
      });
      primaryEnAudio.addEventListener("pause", () => {
        lastTimeUpdateWallMs = 0;
        if (repeatTargetEnd !== null) clearRepeatState();
        else stopRepeatWatcher();
      });
      primaryEnAudio.addEventListener("seeked", () => {
        if (repeatTargetEnd === null) return;
        const nowSec = primaryEnAudio.currentTime || 0;
        const minBound = Math.max(0, (repeatTargetStart || 0) - 0.15);
        if (nowSec < minBound || nowSec >= repeatTargetEnd - 0.03) {
          clearRepeatState();
        }
      });
      primaryEnAudio.addEventListener("timeupdate", () => {
        const nowSec = primaryEnAudio.currentTime || 0;
        const nowWall = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
        if (examAudioLocked && !primaryEnAudio.ended && !primaryEnAudio.paused && !primaryEnAudio.seeking) {
          const elapsedSec = lastTimeUpdateWallMs > 0 ? Math.max(0, (nowWall - lastTimeUpdateWallMs) / 1000) : 0;
          const allowedDelta = Math.max(2.0, elapsedSec * (primaryEnAudio.playbackRate || 1) + 1.5);
          if (nowSec > examMaxPlayedSec && nowSec - examMaxPlayedSec <= allowedDelta) {
            examMaxPlayedSec = nowSec;
          }
        }
        lastTimeUpdateWallMs = nowWall;
        syncActiveLine(nowSec);
        if (repeatTargetEnd !== null && nowSec >= repeatTargetEnd - 0.03) {
          clearRepeatState(true);
          primaryEnAudio.pause();
        }
      });
      primaryEnAudio.addEventListener("seeking", () => {
        if (!examAudioLocked) return;
        const target = primaryEnAudio.currentTime || 0;
        if (Math.abs(target - examMaxPlayedSec) > 1.2) {
          try { primaryEnAudio.currentTime = examMaxPlayedSec; } catch (_) {}
          notifyExamAudioLocked();
        }
      });
      primaryEnAudio.addEventListener("ended", () => {
        clearRepeatState();
        if (activeLineIdx >= 0 && toeflLines[activeLineIdx]) {
          toeflLines[activeLineIdx].classList.remove("is-active");
        }
        activeLineIdx = -1;
        if (examAudioLocked) {
          examAudioPlayedOnce = true;
        }
      });
      primaryEnAudio.addEventListener("play", () => {
        if (examAudioLocked && examAudioPlayedOnce) {
          primaryEnAudio.pause();
          notifyExamAudioLocked();
        }
      });

      document.querySelectorAll(".quiz-replay-btn").forEach((btn) => {
        btn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const startSec = Number(btn.dataset.replayStart || "0");
          const endSec = Number(btn.dataset.replayEnd || "0");
          if (!(endSec > startSec)) return;
          if (activeRepeatBtn === btn && !primaryEnAudio.paused) {
            primaryEnAudio.pause();
            clearRepeatState();
            return;
          }
          seekAndPlay(startSec, endSec, btn, "片段重听中...");
        });
      });

      if (toeflTranscriptList) {
        toeflLines.forEach((lineEl) => {
          const startSec = Number(lineEl.dataset.start || "0");
          lineEl.addEventListener("click", () => {
            seekAndPlay(startSec, null, null);
          });
          lineEl.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" || ev.key === " ") {
              ev.preventDefault();
              seekAndPlay(startSec, null, null);
            }
          });
        });

        toeflTranscriptList.querySelectorAll(".toefl-repeat-btn, .ielts-repeat-btn").forEach((btn) => {
          btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            const startSec = Number(btn.dataset.start || "0");
            const endSec = Number(btn.dataset.end || "0");
            if (activeRepeatBtn === btn && !primaryEnAudio.paused) {
              primaryEnAudio.pause();
              clearRepeatState();
              return;
            }
            seekAndPlay(startSec, endSec, btn, "复读中");
          });
        });
      }
    }

    const paraHighlightTimers = new WeakMap();
    document.querySelectorAll("[data-jump-para]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const paraNum = String(btn.dataset.jumpPara || "").trim();
        if (!paraNum) return;
        const paraEl = document.getElementById(`reading-para-${paraNum}`);
        if (!paraEl) return;
        paraEl.scrollIntoView({ behavior: "smooth", block: "center" });
        paraEl.classList.add("para-highlight");
        const prevTimer = paraHighlightTimers.get(paraEl);
        if (prevTimer) clearTimeout(prevTimer);
        paraHighlightTimers.set(
          paraEl,
          setTimeout(() => {
            paraEl.classList.remove("para-highlight");
            paraHighlightTimers.delete(paraEl);
          }, 2000)
        );
      });
    });

    // 2026 Complete the Words interactive check & cross-device sync
    const cwInputs = Array.from(document.querySelectorAll(".cw-input"));
    let applyCwStateFromObject = null;
    if (cwInputs.length) {
      const cwScoreEl = document.getElementById("cw-score-badge");
      const cwCheckBtn = document.getElementById("cw-check-btn");
      const cwClearBtn = document.getElementById("cw-clear-btn");
      let cwSyncTimer = null;

      function persistCwState(checkedFlag, pushCloud = true) {
        const answers = {};
        cwInputs.forEach((inp) => {
          answers[inp.dataset.cwIdx] = inp.value;
        });
        const payload = { answers, checked: Boolean(checkedFlag), updated_at: Date.now() };
        saveJSON(cwKey, payload);
        maybeCompleteEnReading(Boolean(checkedFlag) || getEnReadingProgress().allDone);
        if (pushCloud) {
          clearTimeout(cwSyncTimer);
          cwSyncTimer = setTimeout(() => {
            syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "cw", patch: payload });
          }, checkedFlag ? 0 : 600);
        }
      }

      function extractCwSentence(targetInp, targetPrefix) {
        const passageEl = targetInp.closest(".cw-passage");
        if (!passageEl) return `${targetPrefix}___`;
        const marker = "___TARGET_CW_BLANK___";
        let fullText = "";
        Array.from(passageEl.childNodes || []).forEach((node) => {
          if (node.nodeType === 3) {
            fullText += node.textContent || "";
          } else if (node.classList?.contains("cw-token")) {
            const inp = node.querySelector(".cw-input");
            if (inp === targetInp) {
              fullText += `${targetPrefix}${marker}`;
            } else {
              fullText += String(inp?.dataset?.fullWord || node.textContent || "");
            }
          } else {
            fullText += node.textContent || "";
          }
        });
        const pos = fullText.indexOf(marker);
        if (pos === -1) return `${targetPrefix}___`;
        const before = fullText.slice(0, pos);
        const after = fullText.slice(pos + marker.length);
        const startIdx = Math.max(before.lastIndexOf(". "), before.lastIndexOf("? "), before.lastIndexOf("! "));
        const sentStart = startIdx >= 0 ? startIdx + 2 : 0;
        const endMatch = after.search(/[.!?](\s|$)/);
        const sentEnd = endMatch >= 0 ? endMatch + 1 : after.length;
        const sentence = `${fullText.slice(sentStart, pos)}${targetPrefix}___${after.slice(0, sentEnd)}`;
        return sentence.replace(/\s+/g, " ").trim();
      }

      function gradeCwAll(persist) {
        let okCount = 0;
        const wrongWords = [];
        let ingestedCw = false;
        cwInputs.forEach((inp) => {
          const idx = inp.dataset.cwIdx;
          const ans = String(inp.dataset.answer || "").trim().toLowerCase();
          const fullWord = String(inp.dataset.fullWord || "").trim();
          const userRaw = String(inp.value || "").trim();
          const val = userRaw.toLowerCase();
          const revEl = document.querySelector(`[data-cw-reveal="${idx}"]`);
          const isOk = Boolean(val) && val === ans;
          inp.classList.remove("is-correct", "is-wrong");
          inp.classList.add(isOk ? "is-correct" : "is-wrong");
          if (revEl) {
            if (!isOk && fullWord) {
              revEl.textContent = `→ ${fullWord}`;
              revEl.hidden = false;
            } else {
              revEl.textContent = "";
              revEl.hidden = true;
            }
          }
          if (isOk) {
            okCount += 1;
          } else if (fullWord) {
            wrongWords.push(fullWord.toLowerCase());
            if (persist && typeof upsertStudyHistory === "function") {
              const prefixEl = inp.closest?.(".cw-token")?.querySelector?.(".cw-prefix");
              const prefix = String(prefixEl?.textContent || fullWord.slice(0, Math.max(0, fullWord.length - ans.length)));
              const extractedSentence = extractCwSentence(inp, prefix);
              const hintNote = userRaw ? `补全单词错词（你填了：${prefix}${userRaw}）` : "补全单词错词";
              upsertStudyHistory({
                id: `en_cw_${RUN_DATE}_${fullWord.toLowerCase()}`,
                kind: "en",
                card_type: "atomic",
                sub_kind: "en_cw",
                source_date: RUN_DATE,
                prompt: extractedSentence,
                reference: fullWord,
                hint_note: hintNote,
                card_payload: {
                  type: "cw",
                  sentence: extractedSentence,
                  prefix,
                  answer: ans,
                  full_word: fullWord,
                },
                completed_date: RUN_DATE,
                next_review_date: addDays(RUN_DATE, 1),
                interval_days: 1,
                passed_count: 0,
              });
              ingestedCw = true;
            }
          }
        });
        if (cwScoreEl) cwScoreEl.textContent = `${okCount} / ${cwInputs.length}`;
        if (ingestedCw && typeof renderReviewQueue === "function") renderReviewQueue();
        if (persist) {
          persistCwState(true, true);
          if (typeof recordEnMetricsPatch === "function") {
            recordEnMetricsPatch({
              cw: { done: cwInputs.length, correct: okCount, total: cwInputs.length, wrong_words: wrongWords },
            });
          }
        }
      }

      applyCwStateFromObject = (obj) => {
        const ansMap = obj?.answers && typeof obj.answers === "object" ? obj.answers : {};
        cwInputs.forEach((inp) => {
          const idx = inp.dataset.cwIdx;
          if (ansMap[idx] !== undefined) {
            inp.value = String(ansMap[idx]);
          } else if (obj?.reset_at) {
            inp.value = "";
            inp.classList.remove("is-correct", "is-wrong");
            const revEl = document.querySelector(`[data-cw-reveal="${idx}"]`);
            if (revEl) { revEl.textContent = ""; revEl.hidden = true; }
          }
        });
        if (obj?.checked) {
          gradeCwAll(false);
        } else if (obj?.reset_at && cwScoreEl) {
          cwScoreEl.textContent = `0 / ${cwInputs.length}`;
        }
        renderTaskSubProgress();
      };

      const savedCw = loadJSON(cwKey, {});
      cwInputs.forEach((inp) => {
        const idx = inp.dataset.cwIdx;
        inp.addEventListener("input", () => {
          inp.classList.remove("is-correct", "is-wrong");
          const revEl = document.querySelector(`[data-cw-reveal="${idx}"]`);
          if (revEl) { revEl.textContent = ""; revEl.hidden = true; }
          persistCwState(false, true);
        });
      });
      applyCwStateFromObject(savedCw);
      if (cwCheckBtn) {
        cwCheckBtn.addEventListener("click", () => gradeCwAll(true));
      }
      if (cwClearBtn) {
        cwClearBtn.addEventListener("click", () => {
          clearTimeout(cwSyncTimer);
          cwInputs.forEach((inp) => {
            inp.value = "";
            inp.classList.remove("is-correct", "is-wrong");
            const revEl = document.querySelector(`[data-cw-reveal="${inp.dataset.cwIdx}"]`);
            if (revEl) { revEl.textContent = ""; revEl.hidden = true; }
          });
          if (cwScoreEl) cwScoreEl.textContent = `0 / ${cwInputs.length}`;
          const resetTs = Date.now();
          saveJSON(cwKey, { answers: {}, checked: false, reset_at: resetTs, updated_at: resetTs });
          syncToCloud({
            action: "daily_patch",
            date: RUN_DATE,
            kind: "cw",
            patch: { answers: null, checked: false, reset_at: resetTs, updated_at: resetTs },
          });
          renderTaskSubProgress();
        });
      }
    }

    // 2026 Build a Sentence (English 5-item warm-up) & Listen & Repeat local practice
    const enBuilderScoreEl = document.getElementById("en-builder-score");
    const enBuilderSelected = {};
    const enBuilderPoolBtnMap = new Map();

    function normalizeEnSentence(str) {
      return String(str || "").toLowerCase().replace(/[^a-z0-9\s']/g, " ").replace(/\s+/g, " ").trim();
    }

    function updateEnBuilderScore(allowAutoComplete = false) {
      let ok = 0;
      enBuilderCards.forEach((c) => {
        if (c.dataset.answeredCorrect === "1") ok += 1;
      });
      if (enBuilderScoreEl) enBuilderScoreEl.textContent = `${ok} / ${enBuilderCards.length}`;
      if (typeof questionSteppers !== "undefined") questionSteppers.get("en_builder")?.sync(false);
      maybeCompleteEnOutput(allowAutoComplete);
    }

    function renderEnBuilderSlots(idx) {
      const card = document.querySelector(`[data-en-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-en-builder-slots="${idx}"]`);
      const poolMap = enBuilderPoolBtnMap.get(String(idx));
      if (!card || !slotsEl || !poolMap) return;
      const order = enBuilderSelected[idx] || [];
      const selectedSet = new Set(order);
      slotsEl.innerHTML = "";
      if (!order.length) {
        const ph = document.createElement("span");
        ph.className = "builder-placeholder";
        ph.textContent = "点击下方英文词块按自然语序拼出句子...";
        slotsEl.appendChild(ph);
      } else {
        order.forEach((origIdx, pos) => {
          const srcBtn = poolMap.get(Number(origIdx));
          if (!srcBtn || !srcBtn.textContent.trim()) return;
          const chip = document.createElement("button");
          chip.type = "button";
          chip.className = "builder-chip in-slot";
          chip.textContent = srcBtn.textContent;
          chip.addEventListener("click", () => {
            if (card.dataset.locked === "1") return;
            enBuilderSelected[idx].splice(pos, 1);
            const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
            if (warnEl) { warnEl.textContent = ""; warnEl.hidden = true; }
            renderEnBuilderSlots(idx);
          });
          slotsEl.appendChild(chip);
        });
      }
      poolMap.forEach((btn, chipIdx) => {
        btn.hidden = selectedSet.has(chipIdx);
      });
    }

    function gradeEnBuilderCard(idx, selectedIndices, persist) {
      const card = document.querySelector(`[data-en-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-en-builder-slots="${idx}"]`);
      const checkBtn = document.querySelector(`[data-en-builder-check="${idx}"]`);
      const fb = document.querySelector(`[data-en-builder-feedback="${idx}"]`);
      const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
      if (!card || !slotsEl || !checkBtn || !fb) return;
      if (card.dataset.locked === "1") return;
      let chunks = [];
      try { chunks = JSON.parse(card.dataset.enChunks || "[]"); } catch (_) {}
      const order = Array.isArray(selectedIndices) ? selectedIndices.map(Number) : [];
      if (!chunks.length) return;
      if (!persist && !order.length) return;
      const hasDistractor = Boolean(String(card.dataset.enDistractor || "").trim());
      const requiredCount = Math.max(1, chunks.length - (hasDistractor ? 1 : 0));
      if (persist && order.length < requiredCount) {
        if (warnEl) {
          warnEl.textContent =
            order.length === 0
              ? `请先点击下方词块拼句，再核对（当前 0/${requiredCount}）`
              : `请先放完所有词块再核对（当前 ${order.length}/${requiredCount}）`;
          warnEl.hidden = false;
        }
        return;
      }
      if (warnEl) {
        warnEl.textContent = "";
        warnEl.hidden = true;
      }
      enBuilderSelected[idx] = order;
      renderEnBuilderSlots(idx);
      const fixedPrefix = String(card.dataset.enPrefix || "").trim();
      const fixedSuffix = String(card.dataset.enSuffix || "").trim();
      const selectedParts = order.map((ci) => chunks[ci] || "").filter(Boolean);
      const assembled = [fixedPrefix, ...selectedParts, fixedSuffix].filter(Boolean).join(" ");
      const normUser = normalizeEnSentence(assembled);
      const validAnswers = [String(card.dataset.enAnswer || "")];
      try {
        const extras = JSON.parse(card.dataset.enAccepted || "[]");
        if (Array.isArray(extras)) {
          extras.forEach((alt) => { if (alt) validAnswers.push(String(alt)); });
        }
      } catch (_) {}
      const isOk = validAnswers.some((cand) => normalizeEnSentence(cand) === normUser);
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = isOk ? "1" : "0";
      slotsEl.classList.remove("is-correct", "is-wrong");
      slotsEl.classList.add(isOk ? "is-correct" : "is-wrong");
      checkBtn.disabled = true;
      const verdict = fb.querySelector(".quiz-verdict");
      if (verdict) {
        const hasDist = Boolean(String(card.dataset.enDistractor || "").trim());
        verdict.textContent = isOk
          ? "语序完全正确 ✓（全对得分）"
          : (hasDist ? "语序有误：请核对参考句与干扰词提示" : "语序有误：请核对参考句与解析");
      }
      fb.hidden = false;
      if (persist) {
        const saved = loadJSON(enBuilderKey, {});
        saved[idx] = order;
        saveJSON(enBuilderKey, saved);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "en_builder", patch: { [idx]: order } });
        if (typeof recordEnMetricsPatch === "function") {
          let bDone = 0;
          let bOk = 0;
          enBuilderCards.forEach((c) => {
            if (c.dataset.locked === "1") {
              bDone += 1;
              if (c.dataset.answeredCorrect === "1") bOk += 1;
            }
          });
          recordEnMetricsPatch({ builder: { done: bDone, correct: bOk, total: enBuilderCards.length } });
        }
        if (!isOk && typeof upsertStudyHistory === "function") {
          const ctxEl = card.querySelector(".en-builder-context");
          const expEl = fb.querySelector(".muted-note");
          const distractor = String(card.dataset.enDistractor || "").trim();
          const ctxText = String(ctxEl?.textContent || "").trim();
          const promptText = [ctxText, `词块：${chunks.join(" / ")}`].filter(Boolean).join("\n");
          const hintParts = [];
          if (distractor) hintParts.push(`多余干扰词：${distractor}`);
          if (expEl?.textContent?.trim()) hintParts.push(expEl.textContent.trim());
          upsertStudyHistory({
            id: `en_builder_${RUN_DATE}_${idx}`,
            kind: "en",
            card_type: "atomic",
            sub_kind: "en_builder",
            source_date: RUN_DATE,
            prompt: promptText,
            reference: String(card.dataset.enAnswer || "").trim(),
            hint_note: hintParts.join("；"),
            card_payload: {
              type: "en_builder",
              context: ctxText,
              prefix: fixedPrefix,
              suffix: fixedSuffix,
              chunks: chunks.slice(),
              distractor,
              answer: String(card.dataset.enAnswer || "").trim(),
              accepted: validAnswers,
            },
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, 1),
            interval_days: 1,
            passed_count: 0,
          });
          if (typeof renderReviewQueue === "function") renderReviewQueue();
        }
      }
      updateEnBuilderScore(Boolean(persist));
    }

    if (enBuilderCards.length) {
      const savedEnBuilder = loadJSON(enBuilderKey, {});
      enBuilderCards.forEach((card) => {
        const idx = card.dataset.enBuilderCard;
        enBuilderSelected[idx] = [];
        const poolMap = new Map();
        enBuilderPoolBtnMap.set(String(idx), poolMap);
        const poolEl = document.querySelector(`[data-en-builder-pool="${idx}"]`);
        if (poolEl) {
          poolEl.querySelectorAll("[data-en-chunk-idx]").forEach((btn) => {
            poolMap.set(Number(btn.dataset.enChunkIdx), btn);
            btn.addEventListener("click", () => {
              if (card.dataset.locked === "1") return;
              enBuilderSelected[idx].push(Number(btn.dataset.enChunkIdx));
              const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
              if (warnEl) { warnEl.textContent = ""; warnEl.hidden = true; }
              renderEnBuilderSlots(idx);
            });
          });
        }
        const checkBtn = document.querySelector(`[data-en-builder-check="${idx}"]`);
        if (checkBtn) {
          checkBtn.addEventListener("click", () => gradeEnBuilderCard(idx, enBuilderSelected[idx], true));
        }
        const resetBtn = document.querySelector(`[data-en-builder-reset="${idx}"]`);
        if (resetBtn) {
          resetBtn.addEventListener("click", () => {
            enBuilderSelected[idx] = [];
            card.dataset.locked = "";
            card.dataset.answeredCorrect = "";
            const slotsEl = document.querySelector(`[data-en-builder-slots="${idx}"]`);
            if (slotsEl) slotsEl.classList.remove("is-correct", "is-wrong");
            if (checkBtn) checkBtn.disabled = false;
            const fb = document.querySelector(`[data-en-builder-feedback="${idx}"]`);
            if (fb) fb.hidden = true;
            const warnEl = card.querySelector(`[data-en-builder-warn="${idx}"]`);
            if (warnEl) { warnEl.textContent = ""; warnEl.hidden = true; }
            renderEnBuilderSlots(idx);
            const saved = loadJSON(enBuilderKey, {});
            delete saved[idx];
            saveJSON(enBuilderKey, saved);
            syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "en_builder", patch: { [idx]: null } });
            updateEnBuilderScore(false);
          });
        }
        if (Array.isArray(savedEnBuilder[idx]) && savedEnBuilder[idx].length) {
          gradeEnBuilderCard(idx, savedEnBuilder[idx], false);
        }
      });
      if (typeof initQuestionStepper === "function") {
        initQuestionStepper({
          groupId: "en_builder",
          cards: enBuilderCards,
          isLocked: (c) => c.dataset.locked === "1",
          isCorrect: (c) => c.dataset.answeredCorrect === "1",
        });
      }
    }

    document.querySelectorAll(".en-repeat-text-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = btn.dataset.repeatToggle;
        const textEl = document.querySelector(`[data-repeat-text="${idx}"]`);
        if (!textEl) return;
        const willShow = textEl.hidden;
        textEl.hidden = !willShow;
        btn.textContent = willShow ? "隐藏原文" : "显示原文";
      });
    });

    // Pure browser local Listen & Repeat 10s countdown + MediaRecorder & Take an Interview 45s mock
    // + Azure AI Speech Pronunciation Assessment (/api/pronunciation) with graceful fallback
    const canRecordRepeat = Boolean(navigator.mediaDevices?.getUserMedia && typeof window.MediaRecorder === "function");
    const SpeechRecCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
    const repeatRecorders = new Map();
    const repeatTimerIds = new Map();
    const recordedBlobs = new Map(); // key: `${mode}-${idx}` -> Blob
    const recordedTranscripts = new Map(); // key: `${mode}-${idx}` -> live ASR text
    const lastSpeechRecErrors = new Map(); // key: `${mode}-${idx}` -> non-aborted SpeechRecognition error code
    const activeRecognizers = new Map();
    let repeatStandaloneAudio = null;
    let activeRepeatStandaloneBtn = null;
    let pronunciationBusy = false;

    function playReadyBeep() {
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = 660;
        gain.gain.value = 0.08;
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.14);
        setTimeout(() => { try { ctx.close(); } catch (_) {} }, 250);
      } catch (_) {}
    }

    function stopRepeatStandaloneAudio() {
      if (repeatStandaloneAudio) {
        repeatStandaloneAudio.onended = null;
        repeatStandaloneAudio.onerror = null;
        try { repeatStandaloneAudio.pause(); } catch (_) {}
        repeatStandaloneAudio = null;
      }
      if (activeRepeatStandaloneBtn) {
        activeRepeatStandaloneBtn.classList.remove("is-repeating");
        activeRepeatStandaloneBtn.textContent = "播这一句";
        activeRepeatStandaloneBtn = null;
      }
    }

    function providerDisplayLabel(provider) {
      const map = {
        gemini_audio: "Gemini 原生听音评测",
        azure_ai_coach: "Azure 发音 + AI 教练",
        cf_whisper: "Cloudflare Whisper 逐词比对",
        cf_whisper_deepseek: "Whisper + DeepSeek 教练",
        browser_asr_diff: "浏览器转写逐词比对",
        browser_asr_deepseek: "转写 + DeepSeek 口语教练",
        demo_mode: "Demo 模拟评测（部署后接入 Gemini/Workers AI）",
      };
      return map[provider] || "AI 语音评测";
    }

    function writeAscii(view, offset, str) {
      for (let i = 0; i < str.length; i += 1) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    }

    async function encodeBlobToWav16k(blob, maxSeconds = 60) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const OfflineCtx = window.OfflineAudioContext || window.webkitOfflineAudioContext;
      if (!AudioCtx || !OfflineCtx) {
        throw new Error("当前浏览器不支持本地音频重采样编码。");
      }
      const arrayBuf = await blob.arrayBuffer();
      const ctx = new AudioCtx();
      let decoded;
      try {
        decoded = await ctx.decodeAudioData(arrayBuf.slice(0));
      } finally {
        try { await ctx.close(); } catch (_) {}
      }
      const targetRate = 16000;
      const clampedDuration = Math.min(decoded.duration || 0, maxSeconds);
      if (clampedDuration <= 0.05) {
        throw new Error("录音时长过短，请重新录制。");
      }
      const targetLength = Math.max(1, Math.ceil(clampedDuration * targetRate));
      const offline = new OfflineCtx(1, targetLength, targetRate);
      const src = offline.createBufferSource();
      src.buffer = decoded;
      src.connect(offline.destination);
      src.start(0, 0, clampedDuration);
      const rendered = await offline.startRendering();
      const samples = rendered.getChannelData(0);

      const dataByteLen = samples.length * 2;
      const wavBuf = new ArrayBuffer(44 + dataByteLen);
      const view = new DataView(wavBuf);
      writeAscii(view, 0, "RIFF");
      view.setUint32(4, 36 + dataByteLen, true);
      writeAscii(view, 8, "WAVE");
      writeAscii(view, 12, "fmt ");
      view.setUint32(16, 16, true); // PCM chunk size
      view.setUint16(20, 1, true); // PCM format
      view.setUint16(22, 1, true); // mono
      view.setUint32(24, targetRate, true);
      view.setUint32(28, targetRate * 2, true); // byte rate
      view.setUint16(32, 2, true); // block align
      view.setUint16(34, 16, true); // bits per sample
      writeAscii(view, 36, "data");
      view.setUint32(40, dataByteLen, true);

      let offset = 44;
      for (let i = 0; i < samples.length; i += 1) {
        const s = Math.max(-1, Math.min(1, samples[i]));
        view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        offset += 2;
      }
      return {
        wavBlob: new Blob([wavBuf], { type: "audio/wav" }),
        truncated: (decoded.duration || 0) > maxSeconds,
      };
    }

    function setPronunciationButtonsBusy(busy, activeBtn) {
      pronunciationBusy = busy;
      document.querySelectorAll(".pron-eval-btn").forEach((btn) => {
        if (!btn.dataset.idleLabel) btn.dataset.idleLabel = btn.textContent;
        btn.disabled = busy;
        if (busy && btn === activeBtn) {
          btn.textContent = "评测中...";
        } else {
          btn.textContent = btn.dataset.idleLabel;
        }
      });
    }

    function scoreBadgeClass(val) {
      const n = Number(val) || 0;
      if (n >= 80) return "is-good";
      if (n >= 60) return "is-warn";
      return "is-bad";
    }

    function renderPronunciationNote(panel, message, isWarn = false) {
      if (!panel) return;
      panel.hidden = false;
      panel.textContent = "";
      const p = document.createElement("p");
      p.className = isWarn ? "pron-note is-warn" : "pron-note";
      p.textContent = String(message || "");
      panel.appendChild(p);
    }

    function renderPronunciationResult(panel, data, mode, truncated) {
      if (!panel) return;
      panel.hidden = false;
      panel.textContent = "";

      const scores = data?.scores || {};
      const badgeWrap = document.createElement("div");
      badgeWrap.className = "pron-scores";
      if (data?.provider) {
        const pBadge = document.createElement("span");
        pBadge.className = "pron-provider-tag";
        pBadge.textContent = providerDisplayLabel(data.provider);
        badgeWrap.appendChild(pBadge);
      }
      if (data?.toefl_band) {
        const tBadge = document.createElement("span");
        tBadge.className = "pron-score-badge";
        tBadge.textContent = `TOEFL ${Number(data.toefl_band).toFixed(1)}/6.0`;
        badgeWrap.appendChild(tBadge);
      }
      const items = [
        ["综合", scores.pronunciation],
        ["准确", scores.accuracy],
        ["流利", scores.fluency],
        ...(mode === "scripted" ? [["完整", scores.completeness]] : []),
      ];
      items.forEach(([label, val]) => {
        const badge = document.createElement("span");
        badge.className = `pron-score-badge ${scoreBadgeClass(val)}`;
        badge.textContent = `${label} ${Number(val || 0)}`;
        badgeWrap.appendChild(badge);
      });
      panel.appendChild(badgeWrap);

      if (data?.delivery_tip_cn) {
        const tipP = document.createElement("p");
        tipP.className = "pron-note";
        tipP.style.marginBottom = "6px";
        tipP.textContent = `表达与发音建议：${data.delivery_tip_cn}`;
        panel.appendChild(tipP);
      }

      if (truncated) {
        const truncNote = document.createElement("p");
        truncNote.className = "pron-note is-warn";
        truncNote.textContent = "录音超过 60 秒，仅评测前 60 秒内容。";
        panel.appendChild(truncNote);
      }

      if (mode === "scripted" && Array.isArray(data?.words) && data.words.length) {
        const wordsWrap = document.createElement("div");
        wordsWrap.className = "pron-words";
        data.words.forEach((w) => {
          const span = document.createElement("span");
          const errType = String(w?.errorType || "None");
          const acc = Number(w?.accuracy ?? 0);
          span.className = "pron-word";
          if (errType === "Omission") {
            span.classList.add("pron-word--omission");
            span.textContent = `${String(w?.word || "")} (漏读)`;
          } else if (errType === "Insertion") {
            span.classList.add("pron-word--insertion");
            span.textContent = `${String(w?.word || "")} (多读)`;
          } else if (acc < 60 || errType === "Mispronunciation") {
            span.classList.add("pron-word--bad");
            span.textContent = String(w?.word || "");
            span.title = `准确度 ${acc}`;
          } else if (acc < 80) {
            span.classList.add("pron-word--warn");
            span.textContent = String(w?.word || "");
            span.title = `准确度 ${acc}`;
          } else {
            span.classList.add("pron-word--ok");
            span.textContent = String(w?.word || "");
            span.title = `准确度 ${acc}`;
          }
          wordsWrap.appendChild(span);
        });
        panel.appendChild(wordsWrap);
      } else {
        const transcript = String(data?.recognizedText || "").trim();
        const txP = document.createElement("p");
        txP.className = "pron-transcript";
        txP.textContent = transcript ? `识别转写：${transcript}` : "未识别到清晰英文语音，请靠近麦克风重试。";
        panel.appendChild(txP);
      }

      const fb = data?.interview_feedback;
      if (mode === "interview" && fb && typeof fb === "object") {
        const coachWrap = document.createElement("div");
        coachWrap.className = "pron-interview-coach";
        if (fb.delivery_cn || fb.language_cn || fb.topic_cn) {
          const grid = document.createElement("div");
          grid.className = "essay-rubric-grid";
          [
            ["流利与语音", fb.delivery_cn],
            ["语法与词汇", fb.language_cn],
            ["切题与展开", fb.topic_cn],
          ].forEach(([lbl, txt]) => {
            if (!txt) return;
            const item = document.createElement("div");
            item.className = "essay-rubric-item";
            const st = document.createElement("strong");
            st.textContent = lbl;
            const sp = document.createElement("span");
            sp.textContent = txt;
            item.appendChild(st);
            item.appendChild(sp);
            grid.appendChild(item);
          });
          if (grid.childNodes.length) coachWrap.appendChild(grid);
        }
        if (Array.isArray(fb.bugs) && fb.bugs.length) {
          const bugList = document.createElement("div");
          bugList.className = "grade-bug-list";
          fb.bugs.forEach((b) => {
            const bi = document.createElement("div");
            bi.className = "grade-bug-item";
            const tg = document.createElement("span");
            tg.className = "grade-bug-tag";
            tg.textContent = b.tag || "语法";
            bi.appendChild(tg);
            const diff = document.createElement("div");
            diff.className = "grade-bug-diff";
            if (b.original) {
              const del = document.createElement("span");
              del.className = "grade-del";
              del.textContent = b.original;
              diff.appendChild(del);
              diff.appendChild(document.createTextNode(" → "));
            }
            const fix = document.createElement("span");
            fix.className = "grade-fix";
            fix.textContent = b.fix || "";
            diff.appendChild(fix);
            bi.appendChild(diff);
            if (b.reason_cn) {
              const r = document.createElement("p");
              r.className = "muted-note";
              r.textContent = b.reason_cn;
              bi.appendChild(r);
            }
            bugList.appendChild(bi);
          });
          coachWrap.appendChild(bugList);
        }
        if (fb.model_answer_en) {
          const mBox = document.createElement("div");
          mBox.className = "pron-model-box";
          const mTitle = document.createElement("strong");
          mTitle.textContent = "45 秒 5.5 分地道示范回答：";
          const mText = document.createElement("p");
          mText.style.margin = "0";
          mText.textContent = fb.model_answer_en;
          mBox.appendChild(mTitle);
          mBox.appendChild(mText);
          coachWrap.appendChild(mBox);
        }
        if (Array.isArray(fb.upgraded_phrases) && fb.upgraded_phrases.length) {
          const chips = document.createElement("div");
          chips.className = "chips";
          fb.upgraded_phrases.forEach((ph) => {
            const c = document.createElement("span");
            c.className = "chip";
            c.textContent = ph;
            chips.appendChild(c);
          });
          coachWrap.appendChild(chips);
        }
        panel.appendChild(coachWrap);
      }
    }

    async function runPronunciationEval(mode, idx, btn, forceTranscriptOnly = false) {
      if (pronunciationBusy) return;
      const storeKey = `${mode}-${idx}`;
      const blob = recordedBlobs.get(storeKey);
      const txWrap = document.querySelector(`[data-pron-tx-wrap="${storeKey}"]`);
      const txInput = document.querySelector(`[data-pron-tx-input="${storeKey}"]`);
      const manualTx = String(txInput?.value || recordedTranscripts.get(storeKey) || "").trim();
      const panel = document.querySelector(`[data-pron-result="${storeKey}"]`);
      if (!forceTranscriptOnly && !blob) {
        if (manualTx) {
          forceTranscriptOnly = true;
        } else {
          renderPronunciationNote(panel, "请先完成录音后再发起评测。", true);
          return;
        }
      }
      if (forceTranscriptOnly && !manualTx) {
        if (txWrap) txWrap.hidden = false;
        if (txInput) txInput.focus();
        renderPronunciationNote(panel, "请先输入或确认你说出的英文转写文本。", true);
        return;
      }
      const refText = mode === "scripted" ? String(btn?.dataset?.pronRef || "").trim() : "";
      const questionEn = mode === "interview" ? String(btn?.dataset?.pronQuestion || "").trim() : "";
      setPronunciationButtonsBusy(true, btn);
      if (DEMO_MODE) {
        await new Promise((r) => setTimeout(r, 280));
        const sampleText = manualTx || refText || "Today I focused on speaking clearly with natural rhythm and pauses.";
        const refWords = String(refText || sampleText).replace(/[^a-zA-Z0-9'\s-]/g, " ").split(/\s+/).filter(Boolean);
        const hypSet = new Set(String(sampleText).toLowerCase().replace(/[^a-zA-Z0-9'\s-]/g, " ").split(/\s+/).filter(Boolean));
        const wordItems = refWords.slice(0, 28).map((w, i) => {
          const hit = hypSet.has(w.toLowerCase());
          const acc = hit ? Math.max(76, 94 - (i % 4) * 5) : 48;
          return {
            word: w,
            accuracy: acc,
            errorType: hit ? "None" : "Omission",
          };
        });
        const avgAcc = wordItems.length ? Math.round(wordItems.reduce((a, b) => a + b.accuracy, 0) / wordItems.length) : 82;
        const demoPron = {
          ok: true,
          provider: "demo_mode",
          toefl_band: avgAcc >= 85 ? 4.5 : avgAcc >= 70 ? 3.5 : 2.5,
          transcript: sampleText,
          scores: {
            pronunciation: avgAcc,
            accuracy: avgAcc,
            fluency: Math.min(95, avgAcc + 3),
            completeness: Math.min(98, avgAcc + 4),
          },
          words: wordItems,
          delivery_tip_cn: "演示模式根据你的文本生成了模拟逐词评测结果；部署到 Cloudflare Pages 并配置密钥后将启用真实音频多模态评测。",
        };
        renderPronunciationResult(panel, demoPron, mode, false);
        markTaskCompleted("en_speaking");
        if (speakingDoneBtn) speakingDoneBtn.textContent = "已打卡口语 ✓";
        setPronunciationButtonsBusy(false, null);
        return;
      }
      renderPronunciationNote(panel, forceTranscriptOnly ? "正在评分..." : "正在上传录音并评分...", false);
      try {
        const form = new FormData();
        let truncated = false;
        if (!forceTranscriptOnly && blob) {
          const encoded = await encodeBlobToWav16k(blob, 60);
          truncated = encoded.truncated;
          if (encoded.wavBlob.size > 2 * 1024 * 1024) {
            renderPronunciationNote(panel, "音频超过 2MB 上限，请缩短录音后重试。", true);
            return;
          }
          form.append("audio", encoded.wavBlob, "recording.wav");
        } else {
          form.append("transcript_only", "1");
        }
        form.append("mode", mode);
        if (mode === "scripted") form.append("reference_text", refText);
        if (mode === "interview" && questionEn) form.append("question_en", questionEn);
        if (manualTx) form.append("client_transcript", manualTx);
        const resp = await fetch("/api/pronunciation", {
          method: "POST",
          body: form,
        });
        const data = await resp.json().catch(() => ({}));
        if (resp.status === 503) {
          renderPronunciationNote(panel, data?.message || "尚未配置语音评测密钥，当前保留本地录音回放。", false);
          return;
        }
        if (resp.status === 422 && data?.error === "transcript_required") {
          if (txWrap) txWrap.hidden = false;
          if (txInput && manualTx) txInput.value = manualTx;
          const diagParts = [];
          const srErr = lastSpeechRecErrors.get(storeKey);
          if (srErr) diagParts.push(`浏览器语音识别: ${srErr}`);
          if (data?.asr_error) diagParts.push(`云端转写: ${data.asr_error}`);
          const baseMsg = data?.message || "请补充转写文本后点击「按转写评分」。";
          const fullMsg = diagParts.length
            ? `${baseMsg}（自动转写失败原因：${diagParts.join("；")}）`
            : baseMsg;
          renderPronunciationNote(panel, fullMsg, true);
          return;
        }
        if (resp.status === 429) {
          renderPronunciationNote(panel, data?.message || "当前评测请求繁忙或免费额度已用完，请稍后重试。", true);
          return;
        }
        if (!resp.ok || !data?.ok) {
          renderPronunciationNote(panel, data?.message || `评测失败（HTTP ${resp.status}），不影响本地录音回放。`, true);
          return;
        }
        renderPronunciationResult(panel, data, mode, truncated);
        markTaskCompleted("en_speaking");
        if (speakingDoneBtn) speakingDoneBtn.textContent = "已打卡口语 ✓";
        if (typeof recordEnMetricsPatch === "function") {
          const redWords = Array.isArray(data.words)
            ? data.words
                .filter((w) => w && (w.errorType === "Mispronunciation" || w.errorType === "Omission" || Number(w.accuracy) < 60))
                .map((w) => String(w.word || "").trim().toLowerCase())
                .filter(Boolean)
            : [];
          recordEnMetricsPatch({
            speaking: {
              band: Number(data.toefl_band || 0),
              pron_score: Number(data.scores?.pronunciation || 0),
              red_words: redWords,
            },
          });
        }
      } catch (err) {
        renderPronunciationNote(panel, `${err?.message || "网络异常"}（本地录音回放不受影响）`, true);
      } finally {
        setPronunciationButtonsBusy(false, null);
      }
    }

    document.querySelectorAll(".pron-eval-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = String(btn.dataset.pronMode || "scripted");
        const idx = String(btn.dataset.pronIdx || "");
        runPronunciationEval(mode, idx, btn, false);
      });
    });
    document.querySelectorAll(".pron-tx-eval-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = String(btn.dataset.pronMode || "scripted");
        const idx = String(btn.dataset.pronIdx || "");
        runPronunciationEval(mode, idx, btn, true);
      });
    });

    function stopRepeatCountdown(idx) {
      const tid = repeatTimerIds.get(String(idx));
      if (tid) {
        clearInterval(tid);
        repeatTimerIds.delete(String(idx));
      }
      const activeRec = repeatRecorders.get(String(idx));
      if (activeRec) {
        if (activeRec.pending) {
          activeRec.cancelled = true;
        } else {
          try { activeRec.recorder.stop(); } catch (_) {}
        }
      }
    }

    async function startControlledRecording(idx, recMap, playbackSelector, onStopExtra, pronMode = "") {
      if (!canRecordRepeat) return false;
      const key = String(idx);
      if (recMap.has(key)) return true;
      const pendingEntry = { pending: true, cancelled: false };
      recMap.set(key, pendingEntry);
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (pendingEntry.cancelled || recMap.get(key) !== pendingEntry) {
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          if (recMap.get(key) === pendingEntry) recMap.delete(key);
          return false;
        }
        const chunks = [];
        const recorder = new MediaRecorder(stream);
        recMap.set(key, { recorder, stream });
        recorder.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) chunks.push(ev.data);
        };
        const storeKey = pronMode ? `${pronMode}-${key}` : "";
        if (storeKey && SpeechRecCtor) {
          try {
            const rec = new SpeechRecCtor();
            rec.lang = "en-US";
            rec.continuous = true;
            rec.interimResults = false;
            let buf = "";
            rec.onresult = (ev) => {
              for (let ri = ev.resultIndex; ri < ev.results.length; ri += 1) {
                if (ev.results[ri].isFinal) {
                  buf += (buf ? " " : "") + String(ev.results[ri][0]?.transcript || "").trim();
                }
              }
              if (buf) {
                recordedTranscripts.set(storeKey, buf);
                const txInput = document.querySelector(`[data-pron-tx-input="${storeKey}"]`);
                if (txInput) txInput.value = buf;
              }
            };
            rec.onerror = (ev) => {
              const code = String(ev?.error || "").trim();
              if (code && code !== "aborted" && code !== "no-speech") {
                lastSpeechRecErrors.set(storeKey, code);
              }
            };
            lastSpeechRecErrors.delete(storeKey);
            rec.start();
            activeRecognizers.set(storeKey, rec);
          } catch (_) {}
        }
        recorder.onstop = () => {
          if (storeKey && activeRecognizers.has(storeKey)) {
            try { activeRecognizers.get(storeKey).stop(); } catch (_) {}
            activeRecognizers.delete(storeKey);
          }
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          recMap.delete(key);
          if (onStopExtra) onStopExtra();
          if (!chunks.length) return;
          const recordedBlob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
          const audioEl = document.querySelector(playbackSelector);
          if (audioEl) {
            const prevUrl = audioEl.dataset.blobUrl;
            if (prevUrl) { try { URL.revokeObjectURL(prevUrl); } catch (_) {} }
            const url = URL.createObjectURL(recordedBlob);
            audioEl.dataset.blobUrl = url;
            audioEl.src = url;
            audioEl.hidden = false;
            audioEl.play().catch(() => {});
          }
          if (pronMode) {
            const storeKey = `${pronMode}-${key}`;
            recordedBlobs.set(storeKey, recordedBlob);
            const evalBtn = document.querySelector(`.pron-eval-btn[data-pron-mode="${pronMode}"][data-pron-idx="${key}"]`);
            if (evalBtn) {
              evalBtn.hidden = false;
              const autoToggle = document.getElementById("pron-auto-eval-toggle");
              if (pronMode === "scripted" && autoToggle?.checked && !pronunciationBusy) {
                runPronunciationEval(pronMode, key, evalBtn);
              }
            }
            renderTaskSubProgress();
          }
        };
        recorder.start();
        return true;
      } catch (_) {
        if (recMap.get(key) === pendingEntry) recMap.delete(key);
        return false;
      }
    }

    function startRepeatCountdown(idx) {
      const key = String(idx);
      stopRepeatCountdown(key);
      const timerWrap = document.querySelector(`[data-repeat-timer="${key}"]`);
      const secEl = document.querySelector(`[data-repeat-sec="${key}"]`);
      const fillEl = document.querySelector(`[data-repeat-fill="${key}"]`);
      const recBtn = document.querySelector(`.en-repeat-rec-btn[data-repeat-rec="${key}"]`);
      if (!timerWrap || !secEl || !fillEl) return;
      timerWrap.hidden = false;
      secEl.textContent = "10.0s";
      fillEl.style.width = "100%";

      if (canRecordRepeat) {
        startControlledRecording(
          key,
          repeatRecorders,
          `[data-repeat-playback="${key}"]`,
          () => {
            if (recBtn) {
              recBtn.textContent = "录音回听";
              recBtn.classList.remove("is-repeating");
            }
          },
          "scripted"
        ).then((started) => {
          if (started && recBtn) {
            recBtn.textContent = "录音中...";
            recBtn.classList.add("is-repeating");
          }
        });
      }

      const durationMs = 10000;
      const startedAt = Date.now();
      const tid = setInterval(() => {
        const elapsed = Date.now() - startedAt;
        const leftMs = Math.max(0, durationMs - elapsed);
        secEl.textContent = leftMs > 0 ? `${(leftMs / 1000).toFixed(1)}s` : "0.0s · 已完成";
        fillEl.style.width = `${((leftMs / durationMs) * 100).toFixed(1)}%`;
        if (leftMs <= 0) {
          stopRepeatCountdown(key);
        }
      }, 100);
      repeatTimerIds.set(key, tid);
    }

    document.querySelectorAll(".en-repeat-standalone-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.repeatIdx || "");
        const audioSrc = String(btn.dataset.repeatAudioSrc || "").trim();
        const text = String(btn.dataset.repeatTts || "").trim();
        if (activeRepeatStandaloneBtn === btn && repeatStandaloneAudio && !repeatStandaloneAudio.paused) {
          stopRepeatStandaloneAudio();
          return;
        }
        stopRepeatStandaloneAudio();
        pauseAllAudioElements();
        clearJpPlaybackUI();
        stopInterviewPromptAudio();
        if ("speechSynthesis" in window) {
          try { window.speechSynthesis.cancel(); } catch (_) {}
        }
        const runTtsFallback = () => {
          if ("speechSynthesis" in window && text) {
            const utter = new SpeechSynthesisUtterance(text);
            utter.lang = "en-US";
            utter.rate = 0.98;
            activeRepeatStandaloneBtn = btn;
            btn.classList.add("is-repeating");
            btn.textContent = "播放中...";
            const done = () => {
              if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
              btn.classList.remove("is-repeating");
              btn.textContent = "播这一句";
              startRepeatCountdown(idx);
            };
            utter.onend = done;
            utter.onerror = done;
            window.speechSynthesis.speak(utter);
          } else {
            startRepeatCountdown(idx);
          }
        };
        if (audioSrc) {
          const srcUrl = audioSrc.includes("?") ? audioSrc : `${audioSrc}?v=${encodeURIComponent(RUN_DATE)}`;
          const audio = new Audio(srcUrl);
          repeatStandaloneAudio = audio;
          activeRepeatStandaloneBtn = btn;
          btn.classList.add("is-repeating");
          btn.textContent = "播放中...";
          audio.onended = () => {
            if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
            repeatStandaloneAudio = null;
            btn.classList.remove("is-repeating");
            btn.textContent = "播这一句";
            startRepeatCountdown(idx);
          };
          audio.onerror = () => {
            if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
            repeatStandaloneAudio = null;
            btn.classList.remove("is-repeating");
            btn.textContent = "播这一句";
            runTtsFallback();
          };
          const p = audio.play();
          if (p && typeof p.catch === "function") {
            p.catch(() => {
              if (activeRepeatStandaloneBtn === btn) activeRepeatStandaloneBtn = null;
              repeatStandaloneAudio = null;
              btn.classList.remove("is-repeating");
              btn.textContent = "播这一句";
              runTtsFallback();
            });
          }
          return;
        }
        runTtsFallback();
      });
    });

    if (canRecordRepeat) {
      document.querySelectorAll(".en-repeat-rec-wrap").forEach((el) => { el.hidden = false; });
      document.querySelectorAll(".en-repeat-rec-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const idx = String(btn.dataset.repeatRec || "");
          const active = repeatRecorders.get(idx);
          if (active) {
            const hadTimer = repeatTimerIds.has(idx);
            const timerWrap = document.querySelector(`[data-repeat-timer="${idx}"]`);
            const wasTimerVisible = Boolean(timerWrap && !timerWrap.hidden);
            stopRepeatCountdown(idx);
            if (hadTimer || wasTimerVisible) {
              const secEl = document.querySelector(`[data-repeat-sec="${idx}"]`);
              if (secEl) secEl.textContent = "已提前结束录音";
            }
            if (active.pending) {
              btn.textContent = "录音回听";
              btn.classList.remove("is-repeating");
            }
            return;
          }
          const started = await startControlledRecording(
            idx,
            repeatRecorders,
            `[data-repeat-playback="${idx}"]`,
            () => {
              btn.textContent = "录音回听";
              btn.classList.remove("is-repeating");
            },
            "scripted"
          );
          if (started) {
            btn.textContent = "停止录音";
            btn.classList.add("is-repeating");
          } else {
            document.querySelectorAll(".en-repeat-rec-wrap").forEach((el) => { el.hidden = true; });
          }
        });
      });
    }

    // Take an Interview (4 questions x 45s unprepped speaking countdown)
    const interviewRecorders = new Map();
    const interviewTimerIds = new Map();
    let interviewPromptAudio = null;
    let activeInterviewBtn = null;

    function stopInterviewPromptAudio() {
      if (interviewPromptAudio) {
        interviewPromptAudio.onended = null;
        interviewPromptAudio.onerror = null;
        try { interviewPromptAudio.pause(); } catch (_) {}
        interviewPromptAudio = null;
      }
      if (activeInterviewBtn) {
        activeInterviewBtn.textContent = "听面试官提问";
        activeInterviewBtn.disabled = false;
        activeInterviewBtn = null;
      }
    }

    function stopInterviewQuestion(idx) {
      const key = String(idx);
      const tid = interviewTimerIds.get(key);
      if (tid) {
        clearInterval(tid);
        interviewTimerIds.delete(key);
      }
      const stopBtn = document.querySelector(`[data-interview-stop="${key}"]`);
      if (stopBtn) stopBtn.hidden = true;
      const activeRec = interviewRecorders.get(key);
      if (activeRec) {
        if (activeRec.pending) {
          activeRec.cancelled = true;
        } else {
          try { activeRec.recorder.stop(); } catch (_) {}
        }
      }
    }

    function startInterviewCountdown(idx) {
      const key = String(idx);
      stopInterviewQuestion(key);
      const timerWrap = document.querySelector(`[data-interview-timer="${key}"]`);
      const secEl = document.querySelector(`[data-interview-sec="${key}"]`);
      const fillEl = document.querySelector(`[data-interview-fill="${key}"]`);
      const stopBtn = document.querySelector(`[data-interview-stop="${key}"]`);
      if (!timerWrap || !secEl || !fillEl) return;
      timerWrap.hidden = false;
      if (stopBtn) stopBtn.hidden = false;
      secEl.textContent = "45.0s";
      fillEl.style.width = "100%";

      if (canRecordRepeat) {
        playReadyBeep();
        startControlledRecording(key, interviewRecorders, `[data-interview-playback="${key}"]`, null, "interview");
      }

      const durationMs = 45000;
      const startedAt = Date.now();
      const tid = setInterval(() => {
        const elapsed = Date.now() - startedAt;
        const leftMs = Math.max(0, durationMs - elapsed);
        secEl.textContent = leftMs > 0 ? `${(leftMs / 1000).toFixed(1)}s` : "0.0s · 本题作答结束";
        fillEl.style.width = `${((leftMs / durationMs) * 100).toFixed(1)}%`;
        if (leftMs <= 0) {
          stopInterviewQuestion(key);
        }
      }, 100);
      interviewTimerIds.set(key, tid);
    }

    document.querySelectorAll(".en-interview-q-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.interviewQToggle || "");
        const qEl = document.querySelector(`[data-interview-q="${idx}"]`);
        if (!qEl) return;
        const willShow = qEl.hidden;
        qEl.hidden = !willShow;
        btn.textContent = willShow ? "隐藏题干" : "显示题干";
      });
    });

    document.querySelectorAll(".en-interview-stop-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.interviewStop || "");
        const secEl = document.querySelector(`[data-interview-sec="${idx}"]`);
        if (secEl) secEl.textContent = "已结束作答";
        stopInterviewQuestion(idx);
      });
    });

    document.querySelectorAll(".en-interview-play-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = String(btn.dataset.interviewPlay || "");
        const audioSrc = String(btn.dataset.audioSrc || "").trim();
        const questionEn = String(btn.dataset.questionEn || "").trim();
        stopInterviewQuestion(idx);
        stopInterviewPromptAudio();
        pauseAllAudioElements();
        clearJpPlaybackUI();
        if ("speechSynthesis" in window) {
          try { window.speechSynthesis.cancel(); } catch (_) {}
        }

        const runSpeechFallback = () => {
          if ("speechSynthesis" in window && questionEn) {
            const utter = new SpeechSynthesisUtterance(questionEn);
            utter.lang = "en-US";
            utter.rate = 1.0;
            activeInterviewBtn = btn;
            btn.textContent = "提问播放中...";
            btn.disabled = true;
            const done = () => {
              if (activeInterviewBtn === btn) activeInterviewBtn = null;
              btn.textContent = "听面试官提问";
              btn.disabled = false;
              startInterviewCountdown(idx);
            };
            utter.onend = done;
            utter.onerror = done;
            window.speechSynthesis.speak(utter);
          } else {
            startInterviewCountdown(idx);
          }
        };

        if (audioSrc) {
          const srcUrl = audioSrc.includes("?") ? audioSrc : `${audioSrc}?v=${encodeURIComponent(RUN_DATE)}`;
          const audio = new Audio(srcUrl);
          interviewPromptAudio = audio;
          activeInterviewBtn = btn;
          btn.textContent = "提问播放中...";
          btn.disabled = true;
          audio.onended = () => {
            if (activeInterviewBtn === btn) activeInterviewBtn = null;
            interviewPromptAudio = null;
            btn.textContent = "听面试官提问";
            btn.disabled = false;
            startInterviewCountdown(idx);
          };
          audio.onerror = () => {
            if (activeInterviewBtn === btn) activeInterviewBtn = null;
            interviewPromptAudio = null;
            btn.textContent = "听面试官提问";
            btn.disabled = false;
            runSpeechFallback();
          };
          const p = audio.play();
          if (p && typeof p.catch === "function") {
            p.catch(() => {
              if (activeInterviewBtn === btn) activeInterviewBtn = null;
              interviewPromptAudio = null;
              btn.textContent = "听面试官提问";
              btn.disabled = false;
              runSpeechFallback();
            });
          }
          return;
        }
        runSpeechFallback();
      });
    });

    // 2026 TOEFL iBT Metrics Loop, 1.0–6.0 Profile Dashboard, Exam Mode & Dual-Mode Essay Writing
    function formatTimerMMSS(sec) {
      const s = Math.max(0, Math.floor(sec));
      return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    }

    function createCountdownController(displayId, barId, startBtnId, resetBtnId, durationSec) {
      const displayEl = document.getElementById(displayId);
      const barEl = document.getElementById(barId);
      const startBtn = document.getElementById(startBtnId);
      const resetBtn = document.getElementById(resetBtnId);
      let leftSec = durationSec;
      let tid = null;
      const paint = () => {
        if (displayEl) displayEl.textContent = leftSec <= 0 ? "00:00 · 时间到" : formatTimerMMSS(leftSec);
        if (barEl) barEl.classList.toggle("is-warn", leftSec <= Math.min(30, Math.floor(durationSec * 0.2)));
      };
      const stop = () => {
        if (tid) {
          clearInterval(tid);
          tid = null;
        }
        if (startBtn) startBtn.textContent = leftSec > 0 && leftSec < durationSec ? "继续计时" : "开始计时";
      };
      const reset = () => {
        stop();
        leftSec = durationSec;
        paint();
        if (startBtn) startBtn.textContent = "开始计时";
      };
      if (startBtn) {
        startBtn.addEventListener("click", () => {
          if (tid) {
            stop();
            return;
          }
          if (leftSec <= 0) leftSec = durationSec;
          startBtn.textContent = "暂停计时";
          tid = setInterval(() => {
            leftSec -= 1;
            paint();
            if (leftSec <= 0) stop();
          }, 1000);
        });
      }
      if (resetBtn) resetBtn.addEventListener("click", reset);
      paint();
      return { stop, reset };
    }

    const studyMeta = loadTodayStudyData() || {};
    const readTimerCtrl = createCountdownController(
      "en-read-timer-display",
      "en-read-timer-bar",
      "en-read-timer-start",
      "en-read-timer-reset",
      studyMeta.reading_task_type === "daily_life" ? 180 : 240
    );
    const cwTimerCtrl = createCountdownController(
      "cw-timer-display",
      "cw-timer-bar",
      "cw-timer-start",
      "cw-timer-reset",
      120
    );
    const essayPromptBox = document.getElementById("en-essay-prompt-box");
    const essayTaskType = essayPromptBox?.dataset?.essayTask || "academic_discussion";
    createCountdownController(
      "en-essay-timer-display",
      "en-essay-timer-bar",
      "en-essay-timer-start",
      "en-essay-timer-reset",
      essayTaskType === "write_email" ? 420 : 600
    );

    // Writing dual-mode switcher (translation warm-up vs 2026 TOEFL full essay)
    const writingTransPane = document.getElementById("en-writing-translation-pane");
    const writingEssayPane = document.getElementById("en-writing-essay-pane");
    const writingModeBtns = Array.from(document.querySelectorAll("[data-writing-mode]"));
    function setWritingMode(mode) {
      const isEssay = mode === "essay";
      if (writingTransPane) writingTransPane.hidden = isEssay;
      if (writingEssayPane) writingEssayPane.hidden = !isEssay;
      writingModeBtns.forEach((b) => {
        const on = b.dataset.writingMode === mode;
        b.classList.toggle("active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
      });
    }
    writingModeBtns.forEach((btn) => {
      btn.addEventListener("click", () => setWritingMode(btn.dataset.writingMode));
    });

    const essayBoxEl = document.getElementById("en-essay-box");
    const essayWordCountEl = document.getElementById("en-essay-word-count");
    let latestEssayCorrectedEn = "";
    function updateEssayWordCount() {
      if (!essayBoxEl || !essayWordCountEl) return;
      const wc = String(essayBoxEl.value || "").trim().split(/\s+/).filter(Boolean).length;
      essayWordCountEl.textContent = `${wc} 词`;
    }
    if (essayBoxEl) {
      essayBoxEl.addEventListener("input", updateEssayWordCount);
      updateEssayWordCount();
    }

    const gradeEssayBtn = document.getElementById("grade-en-essay-btn");
    if (gradeEssayBtn && essayBoxEl) {
      gradeEssayBtn.addEventListener("click", async () => {
        const statusEl = document.getElementById("en-essay-status");
        const outEl = document.getElementById("en-essay-grade-result");
        const draft = String(essayBoxEl.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写出英文邮件或讨论回复，再提交评分。";
          essayBoxEl.focus();
          return;
        }
        gradeEssayBtn.disabled = true;
        if (statusEl) statusEl.textContent = "AI 正在评分...";
        try {
          const resp = await callGeminiGrade({
            mode: "en",
            writing_mode: "essay",
            task_type: essayTaskType,
            scenario_text: essayPromptBox?.dataset?.essayScenario || "",
            user_draft: draft,
            is_retest: true,
          });
          if (statusEl) {
            const doneCb = dailyCheckByKey.get("en_output");
            statusEl.textContent = doneCb && doneCb.checked
              ? ""
              : "评分完成；可点击「加入明日复习并打卡」收录本次作文";
          }
          renderGradeResult(outEl, resp.result, "en", { model: resp.model, userDraft: draft });
          if (resp.result?.corrected_en) {
            latestEssayCorrectedEn = String(resp.result.corrected_en).trim();
          }
          const bandNum = Number(resp.result?.band_6_num);
          if (Number.isFinite(bandNum) && bandNum > 0) {
            recordEnMetricsPatch({ writing: { band: bandNum, mode: "essay" } });
          }
        } catch (err) {
          if (statusEl) statusEl.textContent = "";
          renderGradeError(outEl, err?.message || "整篇评分请求失败");
        } finally {
          gradeEssayBtn.disabled = false;
        }
      });
    }

    const completeEssayBtn = document.getElementById("complete-en-essay-btn");
    if (completeEssayBtn && essayBoxEl) {
      completeEssayBtn.addEventListener("click", () => {
        const statusEl = document.getElementById("en-essay-status");
        const draft = String(essayBoxEl.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写完作文再加入复习队列。";
          essayBoxEl.focus();
          return;
        }
        const essayScenario = essayPromptBox?.dataset?.essayScenario || "";
        const essayRef =
          latestEssayCorrectedEn ||
          String(studyMeta.en_writing_task?.sample_response || "").trim() ||
          "";
        upsertStudyHistory({
          id: `en_essay_${RUN_DATE}`,
          kind: "en",
          card_type: "writing",
          sub_kind: "en_essay",
          writing_mode: "essay",
          task_type: essayTaskType,
          scenario_text: essayScenario.slice(0, 2000),
          source_date: RUN_DATE,
          prompt: `[2026 ${essayTaskType === "write_email" ? "Write an Email" : "Academic Discussion"}] ${essayScenario}`.slice(0, 600),
          reference: essayRef,
          hint_note: "整篇真题写作（可回看升格范文）",
          user_draft: draft.slice(0, 1800),
          completed_date: RUN_DATE,
          next_review_date: addDays(RUN_DATE, 1),
          interval_days: 1,
          passed_count: 0,
        });
        enWritingSubmittedToday = true;
        const eno = getEnOutputProgress();
        maybeCompleteEnOutput(true);
        renderReviewQueue();
        if (statusEl) {
          statusEl.textContent = eno.allDone
            ? "已加入明日复习队列并打卡 ✓"
            : `已加入明日复习队列 ✓；完成本页剩余 ${eno.bTotal - eno.bDone} 道连词成句后自动打卡`;
        }
      });
    }

    // Progressive exam mode toggle
    const examModeBtn = document.getElementById("en-exam-mode-toggle");
    const examModeBar = document.getElementById("en-exam-mode-bar");
    const examModeDesc = document.getElementById("en-exam-mode-desc");
    const listenExamBadge = document.getElementById("en-listen-exam-badge");
    const readTimerBar = document.getElementById("en-read-timer-bar");
    const cwTimerBar = document.getElementById("cw-timer-bar");
    const unlockListenBtn = document.getElementById("en-listen-unlock-review");

    function applyExamMode(on, persist = false) {
      const listenCompleted =
        enListenCards.length > 0 && enListenCards.every((c) => c.dataset.locked === "1");
      const shouldLockAudio = Boolean(on) && !listenCompleted;
      examAudioLocked = shouldLockAudio;
      if (examModeBtn) {
        examModeBtn.classList.toggle("active", on);
        examModeBtn.setAttribute("aria-pressed", on ? "true" : "false");
        examModeBtn.textContent = on ? "托福实战模式：开" : "托福实战模式：关";
      }
      if (examModeBar) examModeBar.classList.toggle("is-exam", on);
      if (examModeDesc) {
        examModeDesc.textContent = on
          ? "托福实战已开启：听力锁进度条只播 1 遍，阅读/补全限时已就绪，写作已切换为整篇模式。"
          : "轻量日练（不限时、可复听）；开启后锁听力进度条并启用限时与整篇写作。";
      }
      if (listenExamBadge) listenExamBadge.hidden = !shouldLockAudio;
      if (readTimerBar) readTimerBar.hidden = !on;
      if (cwTimerBar) cwTimerBar.hidden = !on;
      if (!on) {
        readTimerCtrl.stop();
        cwTimerCtrl.stop();
      } else {
        setWritingMode("essay");
      }
      if (persist) saveJSON(enExamModeKey, { on: Boolean(on) });
    }
    if (examModeBtn) {
      examModeBtn.addEventListener("click", () => {
        const nextOn = examModeBtn.getAttribute("aria-pressed") !== "true";
        applyExamMode(nextOn, true);
      });
    }
    setExamAudioLockedState = (locked, autoUnlocked = false) => {
      examAudioLocked = Boolean(locked);
      if (listenExamBadge) {
        listenExamBadge.hidden = !examAudioLocked;
        const span = listenExamBadge.querySelector("span");
        if (span && span.dataset.baseText && examAudioLocked) {
          span.textContent = span.dataset.baseText;
        }
      }
      if (!examAudioLocked && autoUnlocked && toeflAudioDoneHint) {
        toeflAudioDoneHint.textContent = "✓ 4 题作答完成，已自动解锁音频拖动与精听复盘。";
        toeflAudioDoneHint.hidden = false;
      }
    };
    if (unlockListenBtn) {
      unlockListenBtn.addEventListener("click", () => {
        setExamAudioLockedState(false, false);
      });
    }
    if (loadJSON(enExamModeKey, { on: false })?.on) {
      applyExamMode(true, false);
    }

    // 14-day en_metrics storage & 1.0–6.0 TOEFL profile dashboard
    function renderToeflProfileCard(recentRowsOpt) {
      const card = document.getElementById("toefl-profile-card");
      if (!card) return;
      const rows = Array.isArray(recentRowsOpt) ? recentRowsOpt : loadJSON(enProfileKey, []);
      const profile = window.__SYNC_MERGE__?.computeToeflBandProfile
        ? window.__SYNC_MERGE__.computeToeflBandProfile(rows)
        : null;
      if (!profile) return;
      const fmtB = (v) => (v !== null && Number.isFinite(v) ? Number(v).toFixed(1) : "--");
      const overallEl = document.getElementById("toefl-overall-band");
      const cefrEl = document.getElementById("toefl-overall-cefr");
      const metaEl = document.getElementById("toefl-profile-meta");
      if (overallEl) overallEl.textContent = fmtB(profile.overall);
      if (cefrEl) {
        cefrEl.textContent = profile.overall !== null
          ? `${profile.cefr} · 约 ${profile.legacyRange}`
          : "待积累";
      }
      if (metaEl) {
        metaEl.textContent = profile.days > 0
          ? `近 ${profile.days} 天做题汇总 · TOEFL 1.0–6.0`
          : "近 14 天做题数据汇总";
      }
      const secPairs = [
        ["reading", profile.sections.reading, profile.accuracy.reading !== null ? `正确率 ${profile.accuracy.reading}%` : "尚无记录"],
        ["listening", profile.sections.listening, profile.accuracy.listening !== null ? `正确率 ${profile.accuracy.listening}%` : "尚无记录"],
        ["writing", profile.sections.writing, profile.sections.writing !== null ? "AI 评分均值" : (profile.accuracy.builder !== null ? `连词 ${profile.accuracy.builder}%` : "尚无记录")],
        ["speaking", profile.sections.speaking, profile.sections.speaking !== null ? "AI 评测均值" : "尚无记录"],
      ];
      secPairs.forEach(([sec, val, sub]) => {
        const bEl = document.getElementById(`toefl-band-${sec}`);
        const aEl = document.getElementById(`toefl-acc-${sec}`);
        if (bEl) bEl.textContent = fmtB(val);
        if (aEl) aEl.textContent = sub;
      });
      const weakEl = document.getElementById("toefl-weak-summary");
      if (weakEl) {
        weakEl.innerHTML = "";
        const hasWeak = (profile.weakTags?.length || 0) > 0 || (profile.wrongWords?.length || 0) > 0 || (profile.redWords?.length || 0) > 0;
        if (!hasWeak) {
          const p = document.createElement("p");
          p.className = "muted-note";
          p.textContent = "完成今日听读、补全单词、写作或口语评测后，这里会自动沉淀错题型与易错词。";
          weakEl.appendChild(p);
        } else {
          if (profile.weakTags?.length) {
            const row = document.createElement("div");
            row.className = "toefl-weak-chips";
            profile.weakTags.forEach((wt) => {
              const s = document.createElement("span");
              s.className = "toefl-weak-chip";
              s.textContent = `${wt.tag} ×${wt.count}`;
              row.appendChild(s);
            });
            weakEl.appendChild(row);
          }
          const words = [...(profile.wrongWords || []), ...(profile.redWords || [])];
          if (words.length) {
            const row = document.createElement("div");
            row.className = "toefl-weak-chips";
            Array.from(new Set(words)).slice(0, 14).forEach((w) => {
              const s = document.createElement("span");
              s.className = "toefl-weak-chip is-word";
              s.textContent = w;
              row.appendChild(s);
            });
            weakEl.appendChild(row);
          }
        }
      }
    }

    function mergeRecentEnMetrics(cloudRecent, localTodayObj) {
      const byDate = new Map();
      const stored = loadJSON(enProfileKey, []);
      (Array.isArray(stored) ? stored : []).forEach((it) => {
        if (it && it.date && it.metrics) byDate.set(it.date, it.metrics);
      });
      (Array.isArray(cloudRecent) ? cloudRecent : []).forEach((it) => {
        if (!it || !it.date || !it.metrics) return;
        const prev = byDate.get(it.date) || {};
        byDate.set(
          it.date,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", prev, it.metrics)
            : { ...prev, ...it.metrics }
        );
      });
      if (localTodayObj && typeof localTodayObj === "object" && Object.keys(localTodayObj).length) {
        const prev = byDate.get(RUN_DATE) || {};
        byDate.set(
          RUN_DATE,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", prev, localTodayObj)
            : { ...prev, ...localTodayObj }
        );
      }
      const nextRows = Array.from(byDate.entries())
        .sort((a, b) => a[0].localeCompare(b[0]))
        .slice(-14)
        .map(([date, metrics]) => ({ date, metrics }));
      saveJSON(enProfileKey, nextRows);
      renderToeflProfileCard(nextRows);
      return nextRows;
    }

    function clearLocalEnMetrics(resetAtIso = "") {
      try {
        localStorage.removeItem(enProfileKey);
        const toRemove = [];
        for (let i = 0; i < localStorage.length; i += 1) {
          const k = localStorage.key(i);
          if (k && /^db_en_metrics_\d{4}-\d{2}-\d{2}$/.test(k)) toRemove.push(k);
        }
        toRemove.forEach((k) => localStorage.removeItem(k));
        if (resetAtIso) localStorage.setItem(enMetricsResetKey, String(resetAtIso));
      } catch (_) {}
      renderToeflProfileCard([]);
    }

    function recordEnMetricsPatch(patch) {
      if (NO_SYNC_SANDBOX) return;
      if (!patch || typeof patch !== "object") return;
      const prev = loadJSON(enMetricsKey, {});
      const merged = window.__SYNC_MERGE__?.mergeDailyProgress
        ? window.__SYNC_MERGE__.mergeDailyProgress("en_metrics", prev, patch)
        : { ...prev, ...patch };
      saveJSON(enMetricsKey, merged);
      mergeRecentEnMetrics([], merged);
      syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "en_metrics", patch });
    }

    const resetToeflBtn = document.getElementById("reset-toefl-profile-btn");
    const resetToeflStatus = document.getElementById("reset-toefl-profile-status");
    if (resetToeflBtn) {
      let resetConfirmTimer = null;
      resetToeflBtn.addEventListener("click", async () => {
        if (!resetToeflBtn.classList.contains("is-confirming")) {
          resetToeflBtn.classList.add("is-confirming");
          resetToeflBtn.textContent = "再次点击确认清空";
          if (resetToeflStatus) resetToeflStatus.textContent = "";
          if (resetConfirmTimer) clearTimeout(resetConfirmTimer);
          resetConfirmTimer = setTimeout(() => {
            resetToeflBtn.classList.remove("is-confirming");
            resetToeflBtn.textContent = "重置能力画像";
            resetConfirmTimer = null;
          }, 5000);
          return;
        }
        if (resetConfirmTimer) {
          clearTimeout(resetConfirmTimer);
          resetConfirmTimer = null;
        }
        resetToeflBtn.disabled = true;
        resetToeflBtn.classList.remove("is-confirming");
        resetToeflBtn.textContent = "正在重置...";
        const localIso = new Date().toISOString();
        clearLocalEnMetrics(localIso);
        try {
          if (cloudEnabled) {
            const resp = await syncToCloud({ action: "reset_en_metrics" });
            if (resp && resp.en_metrics_reset_at) {
              try { localStorage.setItem(enMetricsResetKey, String(resp.en_metrics_reset_at)); } catch (_) {}
            }
          }
          if (resetToeflStatus) {
            resetToeflStatus.textContent = cloudEnabled
              ? "已重置，云端与多端将重新记录近 14 天画像"
              : "已重置，将重新记录近 14 天画像";
          }
        } finally {
          resetToeflBtn.disabled = false;
          resetToeflBtn.textContent = "重置能力画像";
        }
      });
    }
    const speakingDoneBtn = document.getElementById("speaking-mark-done-btn");
    if (speakingDoneBtn) {
      speakingDoneBtn.addEventListener("click", () => {
        markTaskCompleted("en_speaking");
        speakingDoneBtn.textContent = "已打卡口语 ✓";
      });
    }

