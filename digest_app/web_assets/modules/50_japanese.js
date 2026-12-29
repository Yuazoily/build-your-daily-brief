    // Japanese reading Furigana toggle (strictly scoped to #jp-reading-box; never touches kanji_reading vocab!)
    const jpReadBox = document.getElementById("jp-reading-box");
    const toggleJpReadRuby = document.getElementById("toggle-jp-read-ruby");
    if (toggleJpReadRuby && jpReadBox) {
      toggleJpReadRuby.addEventListener("click", () => {
        const nowHidden = jpReadBox.classList.toggle("hide-ruby");
        toggleJpReadRuby.classList.toggle("active", !nowHidden);
        toggleJpReadRuby.setAttribute("aria-pressed", nowHidden ? "false" : "true");
        toggleJpReadRuby.textContent = nowHidden ? "假名注音：关" : "假名注音：开";
      });
    }

    // Japanese dialogue toggles & Web Speech TTS
    const dlgBox = document.getElementById("jp-dialogue-box");
    const toggleRuby = document.getElementById("toggle-ruby");
    const toggleJpCn = document.getElementById("toggle-jp-cn");
    if (toggleRuby && dlgBox) {
      toggleRuby.addEventListener("click", () => {
        const hide = dlgBox.classList.toggle("hide-ruby");
        toggleRuby.classList.toggle("active", !hide);
        toggleRuby.textContent = hide ? "假名注音：关" : "假名注音：开";
      });
    }
    if (toggleJpCn && dlgBox) {
      let showCn = false;
      toggleJpCn.addEventListener("click", () => {
        showCn = !showCn;
        toggleJpCn.classList.toggle("active", showCn);
        toggleJpCn.textContent = showCn ? "中文与语法提示：开" : "中文与语法提示：关";
        dlgBox.querySelectorAll(".jp-cn, .jp-note").forEach((el) => {
          el.hidden = !showCn;
        });
      });
    }
    let jpAudio = null;
    let jpPlaylistTimer = null;
    let jpPlaybackSeq = 0;
    let jpActiveUtter = null;
    function clearJpPlaybackUI() {
      jpPlaybackSeq += 1;
      if (jpPlaylistTimer) {
        clearTimeout(jpPlaylistTimer);
        jpPlaylistTimer = null;
      }
      if (jpAudio) {
        jpAudio.onended = null;
        jpAudio.onerror = null;
        try { jpAudio.pause(); } catch (_) {}
        jpAudio = null;
      }
      if (jpActiveUtter) {
        jpActiveUtter.onend = null;
        jpActiveUtter.onerror = null;
        jpActiveUtter = null;
      }
      if ("speechSynthesis" in window) {
        try { window.speechSynthesis.cancel(); } catch (_) {}
      }
      document.querySelectorAll(".jp-line.is-speaking").forEach((el) => el.classList.remove("is-speaking"));
      document.querySelectorAll(".tts-btn.is-playing, .tts-mini.is-playing, .qr-option-row.is-playing").forEach((el) => el.classList.remove("is-playing"));
    }
    function speakJP(text, rate, seq, onDone) {
      const activeSeq = seq ?? jpPlaybackSeq;
      if (!("speechSynthesis" in window) || !text) {
        if (activeSeq === jpPlaybackSeq && onDone) onDone();
        return;
      }
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = "ja-JP";
      utter.rate = rate || 1.0;
      const voices = window.speechSynthesis.getVoices();
      const jpVoice = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("ja"));
      if (jpVoice) utter.voice = jpVoice;
      let settled = false;
      const finish = () => {
        if (settled || activeSeq !== jpPlaybackSeq) return;
        settled = true;
        if (jpActiveUtter === utter) jpActiveUtter = null;
        if (onDone) onDone();
      };
      jpActiveUtter = utter;
      utter.onend = finish;
      utter.onerror = finish;
      try {
        window.speechSynthesis.speak(utter);
      } catch (_) {
        finish();
      }
    }
    function playClip(src, rate, lineIdx, onDone, onFail, seq) {
      const activeSeq = seq ?? jpPlaybackSeq;
      const cacheBusted = src.includes("?") ? src : `${src}?v=${encodeURIComponent(RUN_DATE)}`;
      const audio = new Audio(cacheBusted);
      jpAudio = audio;
      audio.playbackRate = rate || 1.0;
      if ("preservesPitch" in audio) audio.preservesPitch = true;
      const lineEl = lineIdx !== undefined && lineIdx !== null
        ? document.querySelector(`.jp-line[data-dlg-line="${lineIdx}"]`)
        : null;
      if (lineEl) lineEl.classList.add("is-speaking");
      let settled = false;
      const doneOnce = () => {
        if (settled || activeSeq !== jpPlaybackSeq) return;
        settled = true;
        if (lineEl) lineEl.classList.remove("is-speaking");
        if (onDone) onDone();
      };
      const failOnce = () => {
        if (settled || activeSeq !== jpPlaybackSeq) return;
        settled = true;
        if (lineEl) lineEl.classList.remove("is-speaking");
        if (onFail) onFail();
      };
      audio.onended = doneOnce;
      audio.onerror = failOnce;
      const p = audio.play();
      if (p && typeof p.catch === "function") {
        p.catch(failOnce);
      }
    }
    document.querySelectorAll("[data-tts-text]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rate = Number(btn.dataset.ttsRate || "1.0");
        const text = btn.dataset.ttsText || "";
        const playlistRaw = btn.dataset.audioPlaylist || "";
        const audioSrc = btn.dataset.audioSrc || "";
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        const seq = jpPlaybackSeq;
        if (playlistRaw) {
          let queue = [];
          try { queue = JSON.parse(playlistRaw); } catch (_) {}
          if (Array.isArray(queue) && queue.length) {
            btn.classList.add("is-playing");
            let pos = 0;
            const step = () => {
              if (seq !== jpPlaybackSeq) return;
              if (pos >= queue.length) {
                btn.classList.remove("is-playing");
                return;
              }
              const entry = queue[pos];
              pos += 1;
              playClip(
                entry.src,
                rate,
                entry.line,
                () => {
                  if (seq !== jpPlaybackSeq) return;
                  jpPlaylistTimer = setTimeout(() => { if (seq === jpPlaybackSeq) step(); }, 360);
                },
                () => {
                  if (seq !== jpPlaybackSeq) return;
                  clearJpPlaybackUI();
                  speakJP(text, rate, jpPlaybackSeq);
                },
                seq
              );
            };
            step();
            return;
          }
        }
        if (audioSrc) {
          btn.classList.add("is-playing");
          playClip(
            audioSrc,
            rate,
            btn.dataset.dlgLine,
            () => { if (seq === jpPlaybackSeq) btn.classList.remove("is-playing"); },
            () => {
              if (seq !== jpPlaybackSeq) return;
              clearJpPlaybackUI();
              speakJP(text, rate, jpPlaybackSeq);
            },
            seq
          );
          return;
        }
        speakJP(text, rate, seq);
      });
    });

    // Sequential blind-audio player for JLPT 即時応答 (prompt -> opt 0 -> opt 1 -> opt 2)
    document.querySelectorAll("[data-qr-play-all]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wasPlaying = btn.classList.contains("is-playing");
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        if (wasPlaying) return;
        let items = [];
        try { items = JSON.parse(btn.dataset.qrPlaylist || "[]"); } catch (_) {}
        if (!Array.isArray(items) || !items.length) return;
        const seq = jpPlaybackSeq;
        btn.classList.add("is-playing");
        const qIdx = btn.dataset.qrPlayAll;
        let pos = 0;
        const step = () => {
          if (seq !== jpPlaybackSeq) return;
          if (pos >= items.length) {
            clearJpPlaybackUI();
            return;
          }
          const entry = items[pos];
          const optIdx = pos - 1;
          pos += 1;
          document.querySelectorAll(".qr-option-row.is-playing").forEach((el) => el.classList.remove("is-playing"));
          if (entry.kind === "opt") {
            const optBtn = document.querySelector(`[data-qr-opt-audio="${qIdx}-${optIdx}"]`);
            if (optBtn && optBtn.closest(".qr-option-row")) {
              optBtn.closest(".qr-option-row").classList.add("is-playing");
            }
          }
          const onDone = () => {
            if (seq !== jpPlaybackSeq) return;
            jpPlaylistTimer = setTimeout(() => { if (seq === jpPlaybackSeq) step(); }, 450);
          };
          if (entry.src) {
            playClip(entry.src, 1.0, null, onDone, () => {
              if (seq !== jpPlaybackSeq) return;
              speakJP(entry.text, 1.0, seq, onDone);
            }, seq);
          } else {
            speakJP(entry.text, 1.0, seq, onDone);
          }
        };
        step();
      });
    });

    // Japanese phonetics minimal-pair grading with lock-after-submit
    const savedPhon = loadJSON(phonKey, {});
    function updatePhonScore(allowAutoComplete = true) {
      const cards = document.querySelectorAll("[data-phon-card]");
      let correct = 0;
      cards.forEach((card) => {
        if (card.dataset.answeredCorrect === "1") correct += 1;
      });
      const el = document.getElementById("phon-score");
      if (el) el.textContent = `${correct} / ${cards.length}`;
      maybeCompleteJpListen(allowAutoComplete);
    }
    function gradePhonButton(btn, persist) {
      const idx = btn.dataset.phonIdx;
      const isTarget = btn.dataset.isTarget === "1";
      const card = document.querySelector(`[data-phon-card="${idx}"]`);
      if (!card) return;
      if (card.dataset.locked === "1") return;
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = isTarget ? "1" : "0";
      card.querySelectorAll(".phon-choice").forEach((el) => {
        el.classList.remove("is-correct", "is-wrong");
        el.disabled = true;
        if (el.dataset.isTarget === "1") el.classList.add("is-correct");
        else if (el === btn) el.classList.add("is-wrong");
      });
      const fb = card.querySelector(".quiz-feedback");
      const verdict = card.querySelector(".quiz-verdict");
      if (fb && verdict) {
        fb.hidden = false;
        verdict.textContent = isTarget ? "辨音准确 ✓" : "听混啦，对比下方长/促音差异：";
      }
      if (persist) {
        const val = isTarget ? "1" : "0";
        const next = loadJSON(phonKey, {});
        next[idx] = val;
        saveJSON(phonKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "phon",
          patch: { [idx]: val },
        });
        if (typeof recordJpMetricsPatch === "function") {
          const allPhon = Array.from(document.querySelectorAll("[data-phon-card]"));
          const doneN = allPhon.filter((c) => c.dataset.locked === "1").length;
          const okN = allPhon.filter((c) => c.dataset.answeredCorrect === "1").length;
          recordJpMetricsPatch({ phon: { done: doneN, correct: okN, total: allPhon.length } });
        }
      }
      updatePhonScore(persist);
    }
    document.querySelectorAll(".phon-choice").forEach((btn) => {
      const idx = btn.dataset.phonIdx;
      if (savedPhon[idx] !== undefined && btn.dataset.isTarget === savedPhon[idx]) {
        gradePhonButton(btn, false);
      }
      btn.addEventListener("click", () => gradePhonButton(btn, true));
    });

    renderReviewQueue();

    // Japanese Cheat-Sheet Drawer tab switcher
    document.querySelectorAll("[data-cheat-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.cheatTab;
        document.querySelectorAll("[data-cheat-tab]").forEach((b) => {
          const on = b.dataset.cheatTab === key;
          b.classList.toggle("active", on);
          b.setAttribute("aria-selected", on ? "true" : "false");
        });
        document.querySelectorAll("[data-cheat-panel]").forEach((p) => {
          p.hidden = p.dataset.cheatPanel !== key;
        });
      });
    });

    // Japanese Word-Order Builder (JLPT 文の組み立て: ___ ___ ★ ___)
    const savedBuilder = loadJSON(builderKey, {});
    const builderSelected = {};
    const jpBuilderPoolBtnMap = new Map();
    function maybeCompleteJpGrammar(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getJpGrammarProgress().allDone) {
        markTaskCompleted("jp_grammar");
      }
    }
    function updateBuilderScore() {
      let ok = 0;
      jpBuilderCards.forEach((c) => {
        if (c.dataset.answeredCorrect === "1") ok += 1;
      });
      const el = document.getElementById("jp-builder-score");
      if (el) el.textContent = `${ok} / ${jpBuilderCards.length}`;
      if (typeof questionSteppers !== "undefined") questionSteppers.get("jp_builder")?.sync(false);
    }
    function getBuilderTargetLen(card) {
      try {
        const arr = JSON.parse(card.dataset.targetChunks || "[]");
        return Array.isArray(arr) ? arr.length : 4;
      } catch (_) {
        return 4;
      }
    }
    function renderBuilderSlots(idx) {
      const card = document.querySelector(`[data-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-builder-slots="${idx}"]`);
      const poolMap = jpBuilderPoolBtnMap.get(String(idx));
      if (!card || !slotsEl || !poolMap) return;
      const total = getBuilderTargetLen(card);
      const starIdx = Number(card.dataset.starIndex ?? 2);
      const order = Array.isArray(builderSelected[idx]) ? builderSelected[idx] : [];
      const selectedSet = new Set(order.filter((v) => v !== null && v !== undefined));
      slotsEl.innerHTML = "";
      for (let pos = 0; pos < total; pos += 1) {
        const origIdx = order[pos];
        const isFilled = origIdx !== null && origIdx !== undefined;
        const slotBtn = document.createElement("button");
        slotBtn.type = "button";
        slotBtn.className = "jlpt-slot" + (pos === starIdx ? " is-star" : "") + (isFilled ? " is-filled" : "");
        slotBtn.dataset.slotPos = String(pos);
        const badge = document.createElement("span");
        badge.className = "jlpt-slot-num";
        badge.textContent = pos === starIdx ? "★" : String(pos + 1);
        slotBtn.appendChild(badge);
        if (isFilled) {
          const srcBtn = poolMap.get(Number(origIdx));
          const labelSpan = document.createElement("span");
          labelSpan.textContent = srcBtn ? (srcBtn.querySelector("span:last-child")?.textContent || srcBtn.textContent) : "";
          slotBtn.appendChild(labelSpan);
          slotBtn.addEventListener("click", () => {
            if (card.dataset.locked === "1") return;
            builderSelected[idx][pos] = null;
            renderBuilderSlots(idx);
          });
        }
        slotsEl.appendChild(slotBtn);
      }
      poolMap.forEach((btn, chipIdx) => {
        btn.disabled = selectedSet.has(chipIdx);
        btn.classList.toggle("is-used", selectedSet.has(chipIdx));
      });
      const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
      if (tipEl && order.every((v) => v !== null && v !== undefined) && order.length === total) {
        tipEl.hidden = true;
      }
    }
    function gradeBuilderCard(idx, selectedIndices, persist) {
      const card = document.querySelector(`[data-builder-card="${idx}"]`);
      const slotsEl = document.querySelector(`[data-builder-slots="${idx}"]`);
      const checkBtn = document.querySelector(`[data-builder-check="${idx}"]`);
      const fb = document.querySelector(`[data-builder-feedback="${idx}"]`);
      if (!card || !slotsEl || !checkBtn || !fb) return;
      if (card.dataset.locked === "1") return;
      let targetChunks = [];
      try { targetChunks = JSON.parse(card.dataset.targetChunks || "[]"); } catch (_) {}
      const order = Array.isArray(selectedIndices) ? selectedIndices.map(Number) : [];
      if (order.length !== targetChunks.length || !targetChunks.length || order.some((n) => !Number.isInteger(n) || n < 0 || n >= targetChunks.length)) return;
      builderSelected[idx] = order;
      renderBuilderSlots(idx);

      const userChunks = order.map((origIdx) => targetChunks[origIdx] || "");
      let acceptedOrders = [];
      try { acceptedOrders = JSON.parse(card.dataset.acceptedOrders || "[]"); } catch (_) {}
      let swappableGroups = [];
      try { swappableGroups = JSON.parse(card.dataset.swappableGroups || "[]"); } catch (_) {}
      const gradeRes = window.__SYNC_MERGE__?.gradeJpBuilderOrder
        ? window.__SYNC_MERGE__.gradeJpBuilderOrder(userChunks, targetChunks, acceptedOrders, swappableGroups)
        : (() => {
            const exact = userChunks.length === targetChunks.length && userChunks.every((c, i) => c === targetChunks[i]);
            const alt = !exact && Array.isArray(acceptedOrders) && acceptedOrders.some(
              (a) => Array.isArray(a) && a.length === userChunks.length && (a.every((c, i) => String(c) === userChunks[i]) || a.join("") === userChunks.join(""))
            );
            const std = targetChunks.join("");
            return {
              isOk: exact || alt,
              message: exact ? "语序完全正确 ✓" : (alt ? `语法正确！推荐语序：${std}` : "语序有误：请核对句首/句尾接续与助词搭配"),
            };
          })();
      const isOk = Boolean(gradeRes.isOk);
      const starLetter = String(card.dataset.starLetter || "").trim();

      card.dataset.locked = "1";
      card.dataset.answeredCorrect = isOk ? "1" : "0";
      slotsEl.classList.remove("is-correct", "is-wrong");
      slotsEl.classList.add(isOk ? "is-correct" : "is-wrong");
      checkBtn.disabled = true;
      const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
      if (tipEl) tipEl.hidden = true;
      const verdict = fb.querySelector(".quiz-verdict");
      if (verdict) {
        verdict.textContent = starLetter ? `${gradeRes.message} ｜ ★ = ${starLetter}` : gradeRes.message;
      }
      fb.hidden = false;
      if (persist) {
        const next = loadJSON(builderKey, {});
        next[idx] = order;
        saveJSON(builderKey, next);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_builder", patch: { [idx]: order } });
        if (typeof recordJpMetricsPatch === "function") {
          const doneN = jpBuilderCards.filter((c) => c.dataset.locked === "1").length;
          const okN = jpBuilderCards.filter((c) => c.dataset.answeredCorrect === "1").length;
          recordJpMetricsPatch({ builder: { done: doneN, correct: okN, total: jpBuilderCards.length } });
        }
        if (!isOk && typeof upsertStudyHistory === "function") {
          const prefixJp = String(card.dataset.prefixJp || "").trim();
          const suffixJp = String(card.dataset.suffixJp || "").trim();
          const cnEl = fb.querySelector(".jlpt-reveal-cn");
          const cnText = String(cnEl?.textContent || "").replace(/^中文句意：/, "").trim();
          const validNote = String(card.dataset.validNote || "").trim();
          const promptParts = [];
          if (cnText) promptParts.push(cnText);
          promptParts.push(`词块：${targetChunks.join(" / ")}`);
          upsertStudyHistory({
            id: `jp_builder_${RUN_DATE}_${idx}`,
            kind: "jp",
            card_type: "atomic",
            sub_kind: "jp_builder",
            source_date: RUN_DATE,
            prompt: promptParts.join("\n"),
            reference: `${prefixJp}${gradeRes.standardSentence}${suffixJp}`,
            hint_note: validNote || gradeRes.message || "",
            card_payload: {
              type: "jp_builder",
              prefix_jp: prefixJp,
              suffix_jp: suffixJp,
              chunks: targetChunks.slice(),
              accepted_orders: acceptedOrders,
              swappable_groups: swappableGroups,
              star_index: Number(card.dataset.starIndex ?? 2),
              cn_prompt: cnText,
            },
            japanese_week: JAPANESE_WEEK,
            japanese_level: JAPANESE_LEVEL,
            completed_date: RUN_DATE,
            next_review_date: addDays(RUN_DATE, 1),
            interval_days: 1,
            passed_count: 0,
          });
          if (typeof renderReviewQueue === "function") renderReviewQueue();
        }
        maybeCompleteJpGrammar(true);
      } else {
        maybeCompleteJpGrammar(false);
      }
      updateBuilderScore();
    }
    jpBuilderCards.forEach((card) => {
      const idx = card.dataset.builderCard;
      const total = getBuilderTargetLen(card);
      builderSelected[idx] = new Array(total).fill(null);
      const poolMap = new Map();
      jpBuilderPoolBtnMap.set(String(idx), poolMap);
      const poolEl = document.querySelector(`[data-builder-pool="${idx}"]`);
      if (poolEl) {
        poolEl.querySelectorAll("[data-builder-chip]").forEach((btn) => {
          poolMap.set(Number(btn.dataset.chunkOrigIdx), btn);
          btn.addEventListener("click", () => {
            if (card.dataset.locked === "1") return;
            const origIdx = Number(btn.dataset.chunkOrigIdx);
            if (builderSelected[idx].includes(origIdx)) return;
            const emptyPos = builderSelected[idx].findIndex((v) => v === null || v === undefined);
            if (emptyPos === -1) return;
            builderSelected[idx][emptyPos] = origIdx;
            renderBuilderSlots(idx);
          });
        });
      }
      renderBuilderSlots(idx);
      const resetBtn = document.querySelector(`[data-builder-reset="${idx}"]`);
      if (resetBtn) {
        resetBtn.addEventListener("click", () => {
          card.dataset.locked = "";
          card.dataset.answeredCorrect = "";
          builderSelected[idx] = new Array(total).fill(null);
          const slotsEl = document.querySelector(`[data-builder-slots="${idx}"]`);
          if (slotsEl) slotsEl.classList.remove("is-correct", "is-wrong");
          const checkBtn = document.querySelector(`[data-builder-check="${idx}"]`);
          if (checkBtn) checkBtn.disabled = false;
          const fb = document.querySelector(`[data-builder-feedback="${idx}"]`);
          if (fb) fb.hidden = true;
          const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
          if (tipEl) tipEl.hidden = true;
          renderBuilderSlots(idx);
          const next = loadJSON(builderKey, {});
          delete next[idx];
          saveJSON(builderKey, next);
          syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_builder", patch: { [idx]: null } });
          updateBuilderScore();
          renderTaskSubProgress();
        });
      }
      const checkBtn = document.querySelector(`[data-builder-check="${idx}"]`);
      if (checkBtn) {
        checkBtn.addEventListener("click", () => {
          const filled = (builderSelected[idx] || []).filter((v) => v !== null && v !== undefined);
          if (filled.length < total) {
            const tipEl = document.querySelector(`[data-builder-tip="${idx}"]`);
            if (tipEl) tipEl.hidden = false;
            return;
          }
          gradeBuilderCard(idx, builderSelected[idx], true);
        });
      }
      if (Array.isArray(savedBuilder[idx]) && savedBuilder[idx].length === total) {
        gradeBuilderCard(idx, savedBuilder[idx], false);
      }
    });
    if (typeof initQuestionStepper === "function" && jpBuilderCards.length > 1) {
      initQuestionStepper({
        groupId: "jp_builder",
        cards: jpBuilderCards,
        isLocked: (c) => c.dataset.locked === "1",
        isCorrect: (c) => c.dataset.answeredCorrect === "1",
      });
    }

    // Japanese Particle Cloze (jp_particle_cloze)
    const savedCloze = loadJSON(clozeKey, {});
    function updateClozeScore() {
      const cards = document.querySelectorAll("[data-cloze-card]");
      let ok = 0;
      cards.forEach((c) => {
        if (c.dataset.answeredCorrect === "1") ok += 1;
      });
      const el = document.getElementById("jp-cloze-score");
      if (el) el.textContent = `${ok} / ${cards.length}`;
      if (typeof questionSteppers !== "undefined") questionSteppers.get("jp_cloze")?.sync(false);
    }
    function gradeClozePill(btn, persist) {
      const cIdx = btn.dataset.clozeCardIdx;
      const slot = btn.dataset.clozeSlot;
      const opt = btn.dataset.clozeOpt;
      const ans = btn.dataset.clozeAns;
      const group = document.querySelector(`[data-cloze-group="${cIdx}-${slot}"]`);
      const card = document.querySelector(`[data-cloze-card="${cIdx}"]`);
      if (!group || !card || group.dataset.locked === "1") return;
      group.dataset.locked = "1";
      group.dataset.slotOk = opt === ans ? "1" : "0";
      group.querySelectorAll(".cloze-pill").forEach((p) => {
        p.disabled = true;
        if (p.dataset.clozeOpt === ans) p.classList.add("is-correct");
        else if (p === btn) p.classList.add("is-wrong");
      });
      const totalSlots = Number(card.dataset.slotTotal || "1");
      const allGroups = Array.from(card.querySelectorAll("[data-cloze-group]"));
      const lockedGroups = allGroups.filter((g) => g.dataset.locked === "1");
      if (lockedGroups.length === totalSlots) {
        const allOk = allGroups.every((g) => g.dataset.slotOk === "1");
        card.dataset.answeredCorrect = allOk ? "1" : "0";
        const fb = document.querySelector(`[data-cloze-feedback="${cIdx}"]`);
        if (fb) {
          const verdict = fb.querySelector(".quiz-verdict");
          if (verdict) verdict.textContent = allOk ? "助词全部精准 ✓" : "有空位选混啦，对照下方核心意象：";
          fb.hidden = false;
        }
        updateClozeScore();
      }
      if (persist) {
        const keyId = `${cIdx}-${slot}`;
        const next = loadJSON(clozeKey, {});
        next[keyId] = opt;
        saveJSON(clozeKey, next);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_cloze", patch: { [keyId]: opt } });
        if (lockedGroups.length === totalSlots) {
          if (typeof recordJpMetricsPatch === "function") {
            const doneN = jpClozeCards.filter((c) => c.dataset.answeredCorrect === "0" || c.dataset.answeredCorrect === "1").length;
            const okN = jpClozeCards.filter((c) => c.dataset.answeredCorrect === "1").length;
            recordJpMetricsPatch({ cloze: { done: doneN, correct: okN, total: jpClozeCards.length } });
          }
          const allOkCloze = allGroups.every((g) => g.dataset.slotOk === "1");
          if (!allOkCloze && typeof upsertStudyHistory === "function") {
            const inlineEl = card.querySelector(".cloze-inline");
            let blankedSent = "";
            let filledSent = "";
            const clozeSegments = [];
            const clozeSlots = [];
            let curSeg = "";
            if (inlineEl) {
              Array.from(inlineEl.childNodes || []).forEach((node) => {
                if (node.classList?.contains("cloze-seg")) {
                  const segTxt = node.textContent || "";
                  blankedSent += segTxt;
                  filledSent += segTxt;
                  curSeg += segTxt;
                } else if (node.classList?.contains("cloze-slot-group")) {
                  clozeSegments.push(curSeg);
                  curSeg = "";
                  blankedSent += "（___）";
                  const pills = Array.from(node.querySelectorAll(".cloze-pill"));
                  const ansPill = pills[0];
                  const ansText = String(ansPill?.dataset?.clozeAns || "___");
                  filledSent += ansText;
                  clozeSlots.push({
                    options: pills.map((p) => String(p.dataset.clozeOpt || p.textContent || "").trim()).filter(Boolean),
                    answer: ansText,
                  });
                }
              });
            }
            clozeSegments.push(curSeg);
            const fbEl = document.querySelector(`[data-cloze-feedback="${cIdx}"]`);
            const tips = fbEl
              ? Array.from(fbEl.querySelectorAll("ul.detail-list li")).map((li) => (li.textContent || "").trim()).filter(Boolean)
              : [];
            upsertStudyHistory({
              id: `jp_cloze_${RUN_DATE}_${cIdx}`,
              kind: "jp",
              card_type: "atomic",
              sub_kind: "jp_cloze",
              source_date: RUN_DATE,
              prompt: blankedSent.trim(),
              reference: filledSent.trim(),
              hint_note: tips.join("；"),
              card_payload: {
                type: "cloze",
                segments: clozeSegments,
                slots: clozeSlots,
              },
              japanese_week: JAPANESE_WEEK,
              japanese_level: JAPANESE_LEVEL,
              completed_date: RUN_DATE,
              next_review_date: addDays(RUN_DATE, 1),
              interval_days: 1,
              passed_count: 0,
            });
            if (typeof renderReviewQueue === "function") renderReviewQueue();
          }
          maybeCompleteJpGrammar(true);
        }
      } else if (lockedGroups.length === totalSlots) {
        maybeCompleteJpGrammar(false);
      }
    }
    document.querySelectorAll(".cloze-pill").forEach((btn) => {
      const keyId = `${btn.dataset.clozeCardIdx}-${btn.dataset.clozeSlot}`;
      if (savedCloze[keyId] !== undefined && btn.dataset.clozeOpt === savedCloze[keyId]) {
        gradeClozePill(btn, false);
      }
      btn.addEventListener("click", () => gradeClozePill(btn, true));
    });
    if (typeof initQuestionStepper === "function" && jpClozeCards.length > 1) {
      initQuestionStepper({
        groupId: "jp_cloze",
        cards: jpClozeCards,
        isLocked: (c) => c.dataset.answeredCorrect === "0" || c.dataset.answeredCorrect === "1",
        isCorrect: (c) => c.dataset.answeredCorrect === "1",
      });
    }

    // Offline N5/N4 Conjugation & Grammar 3-Second Reflex Drill (#jp-conjugation-drill)
    const activeDrillBtnEl = document.querySelector("[data-drill-week].active");
    let jpDrillWeek = String(
      activeDrillBtnEl?.dataset?.drillWeek ||
        (/^(N4|N3)/i.test(String(JP_STAGE?.tier || JAPANESE_LEVEL)) ? "n4_mix" : String(JAPANESE_WEEK || 1))
    );
    let jpDrillMode = "mcq";
    let jpDrillTimerOn = true;
    let jpDrillRoundRecorded = false;
    let jpDrillPaceId = null;
    let jpDrillQueue = [];
    let jpDrillIndex = 0;
    let jpDrillFirstCorrect = 0;
    let jpDrillFirstAttempted = 0;
    let jpDrillAnsweredCurrent = false;
    let jpDrillLastOutcome = null;

    function pickRand(arr) {
      return arr[Math.floor(Math.random() * arr.length)];
    }
    function shuffleCopy(arr) {
      const copy = arr.slice();
      for (let i = copy.length - 1; i > 0; i -= 1) {
        const j = Math.floor(Math.random() * (i + 1));
        const tmp = copy[i];
        copy[i] = copy[j];
        copy[j] = tmp;
      }
      return copy;
    }
    function stripReadingHint(text) {
      return String(text || "").replace(/\(.*?\)|（.*?）/g, "").trim();
    }
    function buildDrillChoices(ans, rawWrong, backupPool) {
      const ansKey = stripReadingHint(ans);
      const seenKeys = new Set([ansKey]);
      const distractors = [];
      for (const cand of [...rawWrong, ...(backupPool || [])]) {
        const s = String(cand || "").trim();
        const k = stripReadingHint(s);
        if (!s || !k || seenKeys.has(k)) continue;
        seenKeys.add(k);
        distractors.push(s);
        if (distractors.length >= 3) break;
      }
      return shuffleCopy([ans, ...distractors]);
    }
    const jpDrillHistoryKey = "db_jp_drill_history";
    function loadDrillHistory() {
      const raw = loadJSON(jpDrillHistoryKey, { seen: {}, wrong: {} });
      const cutoff = addDays(RUN_DATE, -7);
      const seen = {};
      if (raw && raw.seen && typeof raw.seen === "object") {
        Object.entries(raw.seen).forEach(([k, dt]) => {
          if (typeof dt === "string" && dt >= cutoff && dt <= RUN_DATE) {
            seen[k] = dt;
          }
        });
      }
      const wrong = raw && raw.wrong && typeof raw.wrong === "object" ? { ...raw.wrong } : {};
      return { seen, wrong };
    }
    function recordDrillOutcome(drillKey, isOk) {
      if (!drillKey) return;
      const hist = loadDrillHistory();
      if (isOk) {
        hist.seen[drillKey] = RUN_DATE;
        delete hist.wrong[drillKey];
      } else {
        hist.wrong[drillKey] = true;
      }
      saveJSON(jpDrillHistoryKey, hist);
    }
    function buildDrillQuestion(weekMode) {
      const modeStr = String(weekMode || "1");
      if (modeStr.startsWith("n4_")) {
        const effMode = modeStr === "n4_mix"
          ? pickRand(["n4_pot_vol", "n4_ba", "n4_pass_caus"])
          : modeStr;
        const v = pickRand(JP_VERB_BANK);
        if (effMode === "n4_pot_vol") {
          const specs = [
            { target: "可能形（能/会）", ans: v.potential, wrong: [v.volitional, v.ba, v.causative, v.te, v.nai] },
            { target: "意志形（吧/打算）", ans: v.volitional, wrong: [v.potential, v.ba, v.passive, v.ta, v.masu] },
          ];
          const sp = pickRand(specs);
          return {
            drillKey: `${v.dict}::${sp.target}`,
            badge: "N4 可能/意志",
            prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
            target: `请变出：${sp.target}`,
            answer: sp.ans,
            choices: buildDrillChoices(sp.ans, sp.wrong, [v.masu, v.nai, v.te, v.ta, v.ba]),
            tts: stripReadingHint(sp.ans),
            tip: `${v.grp}动词：${v.dict} → ${sp.ans}`,
          };
        }
        if (effMode === "n4_ba") {
          return {
            drillKey: `${v.dict}::ば条件形`,
            badge: "N4 ば条件",
            prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
            target: "请变出：ば形（假定条件「如果……」）",
            answer: v.ba,
            choices: buildDrillChoices(v.ba, [v.potential, v.volitional, v.passive, v.causative, v.te, v.ta], [v.masu, v.nai]),
            tts: stripReadingHint(v.ba),
            tip: `${v.grp}动词：${v.dict} → ${v.ba}`,
          };
        }
        const specs = [
          { target: "被动形（被……）", ans: v.passive, wrong: [v.causative, v.ba, v.volitional, v.nai, v.ta] },
          { target: "使役形（让/使……）", ans: v.causative, wrong: [v.passive, v.potential, v.ba, v.volitional, v.te] },
        ];
        const sp = pickRand(specs);
        return {
          drillKey: `${v.dict}::${sp.target}`,
          badge: "N4 被动/使役",
          prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
          target: `请变出：${sp.target}`,
          answer: sp.ans,
          choices: buildDrillChoices(sp.ans, sp.wrong, [v.masu, v.nai, v.te, v.ta, v.ba]),
          tts: stripReadingHint(sp.ans),
          tip: `${v.grp}动词：${v.dict} → ${sp.ans}`,
        };
      }
      const wNum = Number(modeStr) || 1;
      const w = wNum === 4 ? (1 + Math.floor(Math.random() * 4)) : wNum;
      if (w === 1) {
        const v = pickRand(JP_VERB_BANK);
        const specs = [
          { target: "礼貌肯定（ます形）", ans: v.masu, wrong: [v.masen, v.mashita, v.te] },
          { target: "礼貌否定（ません）", ans: v.masen, wrong: [v.masu, v.mashita, v.nai] },
          { target: "礼貌过去（ました）", ans: v.mashita, wrong: [v.masu, v.masen, v.ta] },
        ];
        const sp = pickRand(specs);
        return {
          drillKey: `${v.dict}::${sp.target}`,
          badge: "W1 动词礼貌体",
          prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
          target: `请变出：${sp.target}`,
          answer: sp.ans,
          choices: buildDrillChoices(sp.ans, sp.wrong, [v.masu, v.masen, v.mashita, v.te, v.nai, v.ta]),
          tts: stripReadingHint(sp.ans),
          tip: `${v.grp}动词：${v.dict} → ${sp.ans}`,
        };
      }
      if (w === 2) {
        const a = pickRand(JP_ADJ_BANK);
        const specs = [
          { target: "现在否定", ans: a.neg, wrong: [a.pres, a.past, a.pastNeg] },
          { target: "过去肯定", ans: a.past, wrong: [a.pres, a.neg, a.pastNeg] },
          { target: "过去否定", ans: a.pastNeg, wrong: [a.pres, a.neg, a.past] },
        ];
        const sp = pickRand(specs);
        return {
          drillKey: `${a.word}::${sp.target}`,
          badge: `W2 ${a.kind}`,
          prompt: `${a.word}（${a.cn}）`,
          target: `请变出：${sp.target}`,
          answer: sp.ans,
          choices: buildDrillChoices(sp.ans, sp.wrong, [a.pres, a.neg, a.past, a.pastNeg]),
          tts: sp.ans,
          tip: a.kind === "い形" ? "い形：否定くない / 过去かった / 过否くなかった" : "な形：否定じゃありません / 过去でした / 过否じゃありませんでした",
        };
      }
      if (w === 3) {
        const v = pickRand(JP_VERB_BANK);
        if (Math.random() < 0.35) {
          const allGrps = ["一类动词", "二类动词", "三类动词"];
          const ansGrp = `${v.grp}动词`;
          return {
            drillKey: `${v.dict}::动词分类`,
            badge: "W3 动词分类反射",
            prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
            target: "1 秒判断它属于哪一类动词：",
            answer: ansGrp,
            choices: allGrps,
            tts: v.dict,
            tip: `${v.dict} 是 ${ansGrp}，ます形为 ${v.masu}，て形为 ${v.te}。`,
          };
        }
        const rawWrong = [
          v.dict.slice(0, -1) + "て",
          v.dict.slice(0, -1) + "って",
          v.dict.slice(0, -1) + "んで",
          v.dict.slice(0, -1) + "いて",
          v.ta,
          v.nai,
        ];
        return {
          drillKey: `${v.dict}::て形`,
          badge: "W3 动词て形",
          prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
          target: "请变出：て形（连接 / てください）",
          answer: v.te,
          choices: buildDrillChoices(v.te, rawWrong, [v.masu, v.masen, v.mashita]),
          tts: stripReadingHint(v.te),
          tip: `${v.grp}动词：${v.dict} → ${v.te}`,
        };
      }
      const v = pickRand(JP_VERB_BANK);
      const useNai = Math.random() < 0.5;
      const ans = useNai ? v.nai : v.ta;
      const wrongPool = useNai
        ? [v.masen, v.te, v.ta, v.dict.slice(0, -1) + "ない"]
        : [v.te, v.mashita, v.nai, v.dict.slice(0, -1) + "た"];
      return {
        drillKey: `${v.dict}::${useNai ? "ない形" : "た形"}`,
        badge: useNai ? "W4 ない形" : "W4 た形",
        prompt: `${v.dict}（${v.kana} · ${v.cn}）`,
        target: useNai ? "请变出：ない形（简体否定 / ないでください）" : "请变出：た形（经验・たり）",
        answer: ans,
        choices: buildDrillChoices(ans, wrongPool, [v.masu, v.masen, v.mashita]),
        tts: stripReadingHint(ans),
        tip: `${v.grp}动词：${v.dict} → ${ans}`,
      };
    }
    function buildDedupedDrillRound(weekMode, count = 10) {
      const hist = loadDrillHistory();
      const roundKeys = new Set();
      const fallbackKeys = new Set();
      const fresh = [];
      const fallbackSeen = [];
      const maxAttempts = count * 20;
      for (let attempt = 0; attempt < maxAttempts && fresh.length < count; attempt += 1) {
        const q = buildDrillQuestion(weekMode);
        const key = q.drillKey || `${q.prompt}::${q.target}`;
        if (roundKeys.has(key)) continue;
        const recentlySeen = Boolean(hist.seen[key]) && !hist.wrong[key];
        if (!recentlySeen) {
          roundKeys.add(key);
          fresh.push(q);
        } else if (fallbackSeen.length < count && !fallbackKeys.has(key)) {
          fallbackKeys.add(key);
          fallbackSeen.push(q);
        }
      }
      const picked = [...fresh];
      for (const q of fallbackSeen) {
        if (picked.length >= count) break;
        const key = q.drillKey || `${q.prompt}::${q.target}`;
        if (roundKeys.has(key)) continue;
        roundKeys.add(key);
        picked.push(q);
      }
      return picked;
    }
    function updateDrillStatsUI(deltaSolved = 0, deltaCorrect = 0, deltaRounds = 0) {
      const saved = getJpDrillStats();
      const next = {
        solved: Number(saved.solved || 0) + deltaSolved,
        correct: Number(saved.correct || 0) + deltaCorrect,
        rounds_completed: Number(saved.rounds_completed || 0) + deltaRounds,
      };
      if (deltaSolved || deltaCorrect || deltaRounds) {
        jpDrillStatsCache = next;
        saveJSON(jpDrillKey, next);
        syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_drill", patch: next });
      }
      const statEl = document.getElementById("jp-drill-daily-stat");
      if (statEl) statEl.textContent = `今日已刷 ${next.solved} 题（对 ${next.correct}）`;
      const progEl = document.getElementById("drill-round-progress");
      if (progEl) progEl.textContent = jpDrillQueue.length ? `第 ${Math.min(jpDrillIndex + 1, jpDrillQueue.length)} / ${jpDrillQueue.length} 题` : "本轮已通关";
      const accEl = document.getElementById("drill-round-accuracy");
      if (accEl) accEl.textContent = `本轮首次正确：${jpDrillFirstCorrect} / ${jpDrillFirstAttempted}`;
    }
    function stopDrillPaceBar(resetToFull = false) {
      if (jpDrillPaceId) {
        clearInterval(jpDrillPaceId);
        jpDrillPaceId = null;
      }
      if (resetToFull) {
        const fill = document.getElementById("drill-pace-fill");
        if (fill) fill.style.width = jpDrillTimerOn ? "100%" : "0%";
      }
    }
    function startDrillPaceBar() {
      stopDrillPaceBar(false);
      const fill = document.getElementById("drill-pace-fill");
      if (!fill) return;
      if (!jpDrillTimerOn) {
        fill.style.width = "0%";
        return;
      }
      if (!isJpDrillVisible() || jpDrillAnsweredCurrent || jpDrillIndex >= jpDrillQueue.length) {
        fill.style.width = "100%";
        return;
      }
      const started = Date.now();
      fill.style.width = "100%";
      jpDrillPaceId = setInterval(() => {
        if (!isJpDrillVisible()) {
          stopDrillPaceBar(false);
          return;
        }
        const pct = Math.max(0, 100 - ((Date.now() - started) / 3000) * 100);
        fill.style.width = `${pct.toFixed(1)}%`;
        if (pct <= 0) {
          stopDrillPaceBar(false);
        }
      }, 60);
    }
    function renderCurrentDrillCard(keepOutcome = false) {
      const stage = document.getElementById("drill-stage");
      if (!stage) return;
      stopDrillPaceBar(false);
      stage.innerHTML = "";
      if (jpDrillIndex >= jpDrillQueue.length) {
        const done = document.createElement("div");
        done.className = "drill-card";
        const h = document.createElement("strong");
        h.textContent = `本轮全部攻克 ✓（首次正确 ${jpDrillFirstCorrect} / ${jpDrillFirstAttempted}）`;
        const p = document.createElement("p");
        p.className = "muted-note";
        p.textContent = "所有错题已重刷通过！可以点「新开一轮 (10题)」继续强化条件反射。";
        done.appendChild(h);
        done.appendChild(p);
        stage.appendChild(done);
        if (jpDrillQueue.length > 0 && jpDrillFirstAttempted > 0 && !jpDrillRoundRecorded) {
          jpDrillRoundRecorded = true;
          updateDrillStatsUI(0, 0, 1);
          maybeCompleteJpOutput(true);
        } else {
          updateDrillStatsUI(0, 0, 0);
        }
        return;
      }
      const q = jpDrillQueue[jpDrillIndex];
      const preserved = Boolean(keepOutcome && jpDrillAnsweredCurrent && jpDrillLastOutcome);
      if (!preserved) {
        jpDrillAnsweredCurrent = false;
        jpDrillLastOutcome = null;
      }
      const card = document.createElement("div");
      card.className = "drill-card";

      const head = document.createElement("div");
      head.className = "sub-card-head";
      const badge = document.createElement("span");
      badge.className = "badge-tag";
      badge.textContent = q.isRetry ? `${q.badge} · 错题重刷` : q.badge;
      const ttsBtn = document.createElement("button");
      ttsBtn.type = "button";
      ttsBtn.className = "tts-btn";
      ttsBtn.textContent = "朗读答案";
      ttsBtn.addEventListener("click", () => {
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        const audioSrc = JP_DRILL_AUDIO_MAP[q.tts] || "";
        if (audioSrc) {
          ttsBtn.classList.add("is-playing");
          playClip(
            audioSrc,
            1.0,
            null,
            () => { ttsBtn.classList.remove("is-playing"); },
            () => { clearJpPlaybackUI(); speakJP(q.tts, 1.0); }
          );
          return;
        }
        speakJP(q.tts, 1.0);
      });
      head.appendChild(badge);
      head.appendChild(ttsBtn);
      card.appendChild(head);

      const wordEl = document.createElement("div");
      wordEl.className = "drill-prompt-word";
      wordEl.lang = "ja";
      wordEl.textContent = q.prompt;
      const targetEl = document.createElement("p");
      targetEl.className = "scene-sub";
      targetEl.textContent = q.target;
      card.appendChild(wordEl);
      card.appendChild(targetEl);

      const fb = document.createElement("div");
      fb.className = "quiz-feedback";
      fb.hidden = true;
      const verdict = document.createElement("strong");
      verdict.className = "quiz-verdict";
      const tipP = document.createElement("p");
      tipP.className = "muted-note";
      tipP.textContent = q.tip;
      const nextBtn = document.createElement("button");
      nextBtn.type = "button";
      nextBtn.className = "copy-btn";
      nextBtn.style.marginTop = "8px";
      nextBtn.textContent = "下一题 →";
      nextBtn.addEventListener("click", () => {
        jpDrillIndex += 1;
        renderCurrentDrillCard();
      });
      fb.appendChild(verdict);
      fb.appendChild(tipP);
      fb.appendChild(nextBtn);

      const finishAttempt = (isOk, msg) => {
        if (jpDrillAnsweredCurrent) return;
        jpDrillAnsweredCurrent = true;
        jpDrillLastOutcome = { isOk, msg };
        stopDrillPaceBar(false);
        if (!q.isRetry) {
          jpDrillFirstAttempted += 1;
          if (isOk) jpDrillFirstCorrect += 1;
          recordDrillOutcome(q.drillKey, isOk);
        }
        if (!isOk) {
          jpDrillQueue.push({ ...q, isRetry: true });
          if (!q.isRetry && typeof upsertStudyHistory === "function") {
            const itemKey = String(q.drillKey || q.prompt || "item")
              .replace(/[^a-zA-Z0-9\u3040-\u30ff\u4e00-\u9faf]+/g, "_")
              .replace(/^_|_$/g, "")
              .slice(0, 48) || "item";
            upsertStudyHistory({
              id: `jp_drill_${RUN_DATE}_${itemKey}`,
              kind: "jp",
              card_type: "atomic",
              sub_kind: "jp_drill",
              source_date: RUN_DATE,
              prompt: `${q.prompt}\n${q.target}`,
              reference: String(q.answer || ""),
              hint_note: String(q.tip || ""),
              card_payload: {
                type: "drill",
                choices: Array.isArray(q.choices) ? q.choices.slice() : [],
                answer: String(q.answer || ""),
                tts: String(q.tts || ""),
                drill_key: String(q.drillKey || ""),
              },
              japanese_week: JAPANESE_WEEK,
              japanese_level: JAPANESE_LEVEL,
              completed_date: RUN_DATE,
              next_review_date: addDays(RUN_DATE, 1),
              interval_days: 1,
              passed_count: 0,
            });
            if (typeof renderReviewQueue === "function") renderReviewQueue();
          }
        }
        updateDrillStatsUI(1, isOk ? 1 : 0);
        verdict.textContent = msg;
        fb.hidden = false;
      };

      if (jpDrillMode === "mcq") {
        const grid = document.createElement("div");
        grid.className = "drill-choices";
        q.choices.forEach((choice) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "drill-choice";
          b.lang = "ja";
          b.textContent = choice;
          b.addEventListener("click", () => {
            if (jpDrillAnsweredCurrent) return;
            const ok = choice === q.answer;
            grid.querySelectorAll(".drill-choice").forEach((el) => {
              el.disabled = true;
              if (el.textContent === q.answer) el.classList.add("is-correct");
              else if (el === b) el.classList.add("is-wrong");
            });
            finishAttempt(ok, ok ? "反射准确 ✓" : `选错了，正解是：${q.answer}（已加入本轮末尾重刷）`);
          });
          grid.appendChild(b);
        });
        card.appendChild(grid);
      } else {
        const ansBox = document.createElement("div");
        ansBox.className = "grade-fixed-box";
        ansBox.hidden = true;
        const ansStrong = document.createElement("strong");
        ansStrong.textContent = "正确答案：";
        const ansPara = document.createElement("p");
        ansPara.lang = "ja";
        ansPara.textContent = String(q.answer || "");
        ansBox.appendChild(ansStrong);
        ansBox.appendChild(ansPara);
        const revealBtn = document.createElement("button");
        revealBtn.type = "button";
        revealBtn.className = "copy-btn";
        revealBtn.textContent = "心中默念完 → 核对答案";
        const judgeRow = document.createElement("div");
        judgeRow.className = "action-row";
        judgeRow.hidden = true;
        const okBtn = document.createElement("button");
        okBtn.type = "button";
        okBtn.className = "tool-toggle";
        okBtn.textContent = "脱口而出对了 ✓";
        okBtn.addEventListener("click", () => {
          okBtn.disabled = true;
          ngBtn.disabled = true;
          finishAttempt(true, "已掌握 ✓");
        });
        const ngBtn = document.createElement("button");
        ngBtn.type = "button";
        ngBtn.className = "tool-toggle";
        ngBtn.textContent = "卡壳了，再刷一次";
        ngBtn.addEventListener("click", () => {
          okBtn.disabled = true;
          ngBtn.disabled = true;
          finishAttempt(false, "已加入本轮末尾重刷");
        });
        judgeRow.appendChild(okBtn);
        judgeRow.appendChild(ngBtn);
        revealBtn.addEventListener("click", () => {
          revealBtn.hidden = true;
          ansBox.hidden = false;
          judgeRow.hidden = false;
        });
        const wrap = document.createElement("div");
        wrap.className = "action-row";
        wrap.appendChild(revealBtn);
        card.appendChild(wrap);
        card.appendChild(ansBox);
        card.appendChild(judgeRow);
      }

      if (preserved && jpDrillLastOutcome) {
        card.querySelectorAll(".drill-choice").forEach((el) => {
          el.disabled = true;
          if (el.textContent === q.answer) el.classList.add("is-correct");
        });
        card.querySelectorAll(".copy-btn, .tool-toggle").forEach((el) => {
          if (el !== nextBtn && el !== ttsBtn) el.disabled = true;
        });
        verdict.textContent = jpDrillLastOutcome.msg;
        fb.hidden = false;
      }
      card.appendChild(fb);
      stage.appendChild(card);
      updateDrillStatsUI(0, 0);
      if (!preserved) startDrillPaceBar();
    }
    function startNewDrillRound() {
      jpDrillQueue = buildDedupedDrillRound(jpDrillWeek, 10);
      jpDrillIndex = 0;
      jpDrillFirstCorrect = 0;
      jpDrillFirstAttempted = 0;
      jpDrillRoundRecorded = false;
      renderCurrentDrillCard();
    }
    document.querySelectorAll("[data-drill-week]").forEach((btn) => {
      btn.addEventListener("click", () => {
        jpDrillWeek = String(btn.dataset.drillWeek || "1");
        document.querySelectorAll("[data-drill-week]").forEach((b) => {
          b.classList.toggle("active", b === btn);
        });
        startNewDrillRound();
      });
    });
    const drillModeBtn = document.getElementById("drill-mode-toggle");
    if (drillModeBtn) {
      drillModeBtn.addEventListener("click", () => {
        jpDrillMode = jpDrillMode === "mcq" ? "self" : "mcq";
        drillModeBtn.textContent = jpDrillMode === "mcq" ? "模式：四选一" : "模式：快速自测";
        renderCurrentDrillCard(true);
      });
    }
    const drillTimerBtn = document.getElementById("drill-timer-toggle");
    if (drillTimerBtn) {
      drillTimerBtn.addEventListener("click", () => {
        jpDrillTimerOn = !jpDrillTimerOn;
        drillTimerBtn.classList.toggle("active", jpDrillTimerOn);
        drillTimerBtn.textContent = jpDrillTimerOn ? "3 秒节奏条：开" : "3 秒节奏条：关";
        startDrillPaceBar();
      });
    }
    const drillRestartBtn = document.getElementById("drill-restart-btn");
    if (drillRestartBtn) {
      drillRestartBtn.addEventListener("click", () => startNewDrillRound());
    }
    if (document.getElementById("jp-conjugation-drill")) {
      startNewDrillRound();
    }


    // 30-day JLPT jp_metrics storage & calm stage-readiness banner (filtered strictly by stage_key)
    function renderJpReadinessBanner(recentRowsOpt) {
      const el = document.getElementById("jp-readiness-banner");
      if (!el) return;
      const curKey = String(JP_STAGE.stage_key || `N5-W${JAPANESE_WEEK}`);
      const cutoffDate = addDays(RUN_DATE, -29);
      const rows = Array.isArray(recentRowsOpt) ? recentRowsOpt : loadJSON(jpMetricsHistoryKey, []);
      let activeDays = 0;
      let totalDone = 0;
      let totalOk = 0;
      (Array.isArray(rows) ? rows : []).forEach((row) => {
        if (!row || !row.date || String(row.date) < cutoffDate) return;
        const m = row.metrics && typeof row.metrics === "object" ? row.metrics : null;
        if (!m || String(m.stage_key || "") !== curKey) return;
        let dayDone = 0;
        let dayOk = 0;
        ["vocab", "reading", "listening", "phon", "builder", "cloze"].forEach((k) => {
          const s = m[k];
          if (s && typeof s === "object") {
            dayDone += Math.max(0, Number(s.done || 0) || 0);
            dayOk += Math.max(0, Number(s.correct || 0) || 0);
          }
        });
        if (dayDone > 0) {
          activeDays += 1;
          totalDone += dayDone;
          totalOk += dayOk;
        }
      });
      const minDays = Number(JP_STAGE.readiness_min_days || 7);
      const minItems = Number(JP_STAGE.readiness_min_items || 25);
      const minAcc = Number(JP_STAGE.readiness_min_acc || 0.8);
      const acc = totalDone > 0 ? totalOk / totalDone : 0;
      const isReady = activeDays >= minDays && totalDone >= minItems && acc >= minAcc;
      const dismissKey = `db_jp_ready_dismissed_${curKey}`;
      let dismissed = false;
      try { dismissed = localStorage.getItem(dismissKey) === "1"; } catch (_) {}
      if (isReady && !dismissed) {
        el.innerHTML = "";
        const txt = document.createElement("span");
        const nextLbl = String(JP_STAGE.next_stage_label || "").trim();
        txt.textContent = nextLbl
          ? `当前阶段（${JP_STAGE.label || curKey}）已累计 ${activeDays} 天 / 正确率 ${Math.round(acc * 100)}%（${totalOk}/${totalDone}），基础很稳，准备好后可升档至「${nextLbl}」。`
          : `当前阶段（${JP_STAGE.label || curKey}）已累计 ${activeDays} 天 / 正确率 ${Math.round(acc * 100)}%（${totalOk}/${totalDone}），本阶段已非常稳固，可继续保持日常巩固。`;
        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.className = "tool-toggle";
        closeBtn.textContent = "知道了";
        closeBtn.addEventListener("click", () => {
          try { localStorage.setItem(dismissKey, "1"); } catch (_) {}
          el.hidden = true;
        });
        el.appendChild(txt);
        const actionsWrap = document.createElement("div");
        actionsWrap.className = "action-row";
        actionsWrap.style.marginTop = "0";
        const nextLevel = String(JP_STAGE.next_stage_level || "").trim();
        const nextWeek = Number(JP_STAGE.next_stage_week || 0);
        if (nextLbl && nextLevel) {
          const copyBtn = document.createElement("button");
          copyBtn.type = "button";
          copyBtn.className = "tool-toggle";
          copyBtn.id = "jp-copy-upgrade-config";
          copyBtn.textContent = "复制升档配置";
          copyBtn.addEventListener("click", async () => {
            const snippet = `"japanese_level": "${nextLevel}",\n"japanese_week": ${nextWeek || 4}`;
            let copied = false;
            try {
              if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
                await navigator.clipboard.writeText(snippet);
                copied = true;
              }
            } catch (_) {}
            if (!copied) {
              try {
                const ta = document.createElement("textarea");
                ta.value = snippet;
                ta.setAttribute("readonly", "");
                ta.style.position = "fixed";
                ta.style.opacity = "0";
                document.body.appendChild(ta);
                ta.select();
                copied = Boolean(document.execCommand && document.execCommand("copy"));
                ta.remove();
              } catch (_) {}
            }
            copyBtn.textContent = copied ? "已复制 config.json 片段 ✓" : snippet;
          });
          actionsWrap.appendChild(copyBtn);
        }
        actionsWrap.appendChild(closeBtn);
        el.appendChild(actionsWrap);
        el.classList.add("is-ready");
        el.hidden = false;
      } else if (totalDone > 0) {
        el.innerHTML = "";
        const txt = document.createElement("span");
        txt.textContent = `当前阶段：${JP_STAGE.label || curKey} · 近 30 天已练 ${activeDays} 天 / ${totalOk}/${totalDone}（${Math.round(acc * 100)}%）`;
        el.appendChild(txt);
        el.classList.remove("is-ready");
        el.hidden = false;
      } else {
        el.hidden = true;
      }
    }

    function mergeRecentJpMetrics(cloudRows, localTodayObj) {
      const byDate = new Map();
      const stored = loadJSON(jpMetricsHistoryKey, []);
      (Array.isArray(stored) ? stored : []).forEach((it) => {
        if (it && it.date && it.metrics) byDate.set(it.date, it.metrics);
      });
      (Array.isArray(cloudRows) ? cloudRows : []).forEach((it) => {
        if (!it || !it.date || !it.metrics) return;
        const prev = byDate.get(it.date) || {};
        byDate.set(
          it.date,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", prev, it.metrics)
            : { ...prev, ...it.metrics }
        );
      });
      if (localTodayObj && typeof localTodayObj === "object" && Object.keys(localTodayObj).length) {
        const prev = byDate.get(RUN_DATE) || {};
        byDate.set(
          RUN_DATE,
          window.__SYNC_MERGE__?.mergeDailyProgress
            ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", prev, localTodayObj)
            : { ...prev, ...localTodayObj }
        );
      }
      const nextRows = Array.from(byDate.entries())
        .sort((a, b) => a[0].localeCompare(b[0]))
        .slice(-30)
        .map(([date, metrics]) => ({ date, metrics }));
      saveJSON(jpMetricsHistoryKey, nextRows);
      renderJpReadinessBanner(nextRows);
      return nextRows;
    }

    function recordJpMetricsPatch(patch) {
      if (!patch || typeof patch !== "object") return;
      const stamped = { ...patch, stage_key: String(JP_STAGE.stage_key || `N5-W${JAPANESE_WEEK}`), updated_at: Date.now() };
      const prev = loadJSON(jpMetricsKey, {});
      const merged = window.__SYNC_MERGE__?.mergeDailyProgress
        ? window.__SYNC_MERGE__.mergeDailyProgress("jp_metrics", prev, stamped)
        : { ...prev, ...stamped };
      saveJSON(jpMetricsKey, merged);
      mergeRecentJpMetrics([], merged);
      syncToCloud({ action: "daily_patch", date: RUN_DATE, kind: "jp_metrics", patch: stamped });
    }
    renderJpReadinessBanner();

    // Japanese shadowing recorder (15-30s MediaRecorder + edge-tts contrast + /api/pronunciation jp_shadowing)
    const JP_SHADOW_MAX_MS = 30000;
    const canRecordJpShadow = Boolean(
      typeof navigator !== "undefined" &&
      navigator.mediaDevices?.getUserMedia &&
      typeof window.MediaRecorder === "function"
    );
    const jpShadowBlobs = new Map();
    const jpShadowTimers = new Map();
    let activeJpShadow = null; // { id, recorder?, stream?, pending?, cancelled?, btn? }
    let jpShadowEvalBusy = false;

    function resetJpShadowRecBtn(btn, isRecording) {
      if (!btn) return;
      if (!btn.dataset.idleLabel) btn.dataset.idleLabel = btn.textContent || "跟读";
      btn.textContent = isRecording ? "停止录音" : btn.dataset.idleLabel;
      btn.classList.toggle("is-repeating", Boolean(isRecording));
      btn.setAttribute("aria-pressed", isRecording ? "true" : "false");
    }

    function renderJpShadowNote(panel, message, isWarn = false) {
      if (!panel) return;
      panel.hidden = false;
      panel.textContent = "";
      const p = document.createElement("p");
      p.className = isWarn ? "pron-note is-warn" : "pron-note";
      p.textContent = String(message || "");
      panel.appendChild(p);
    }

    function renderJpShadowResult(panel, data) {
      if (!panel) return;
      panel.hidden = false;
      panel.textContent = "";

      const scores = data?.scores || {};
      const badgeWrap = document.createElement("div");
      badgeWrap.className = "pron-scores";
      if (data?.provider) {
        const pTag = document.createElement("span");
        pTag.className = "pron-provider-tag";
        pTag.textContent = data.provider === "gemini_audio"
          ? "Gemini 日语听音诊错"
          : (typeof providerDisplayLabel === "function" ? providerDisplayLabel(data.provider) : "日语跟读核对");
        badgeWrap.appendChild(pTag);
      }
      [["综合", scores.pronunciation], ["准确", scores.accuracy], ["流利", scores.fluency], ["完整", scores.completeness]].forEach(([lbl, val]) => {
        const b = document.createElement("span");
        const n = Number(val) || 0;
        b.className = `pron-score-badge ${n >= 80 ? "is-good" : n >= 60 ? "is-warn" : "is-bad"}`;
        b.textContent = `${lbl} ${n}`;
        badgeWrap.appendChild(b);
      });
      panel.appendChild(badgeWrap);

      if (data?.delivery_tip_cn) {
        const tipP = document.createElement("p");
        tipP.className = "pron-note";
        tipP.style.marginBottom = "6px";
        tipP.textContent = `发音建议：${data.delivery_tip_cn}`;
        panel.appendChild(tipP);
      }

      if (data?.recognizedText || data?.recognizedKana) {
        const txP = document.createElement("p");
        txP.className = "pron-transcript";
        txP.lang = "ja";
        const heard = [data.recognizedText, data.recognizedKana && data.recognizedKana !== data.recognizedText ? `（${data.recognizedKana}）` : ""].join("");
        txP.textContent = `识别内容：${heard}`;
        panel.appendChild(txP);
      }

      const fb = data?.jp_phonetics_feedback;
      if (fb && typeof fb === "object") {
        const grid = document.createElement("div");
        grid.className = "jp-shadow-diag-grid";
        [
          ["长音", fb.long_vowel_cn],
          ["促音", fb.sokuon_cn],
          ["浊音/半浊音", fb.dakuten_cn],
          ["语调/音调", fb.pitch_cn],
          ["清晰度/节奏", fb.clarity_cn],
        ].forEach(([label, text]) => {
          if (!text) return;
          const cell = document.createElement("div");
          cell.className = "jp-shadow-diag-item";
          const st = document.createElement("strong");
          st.textContent = label;
          const sp = document.createElement("span");
          sp.textContent = String(text);
          cell.appendChild(st);
          cell.appendChild(sp);
          grid.appendChild(cell);
        });
        if (grid.childNodes.length) panel.appendChild(grid);

        if (Array.isArray(fb.issues) && fb.issues.length) {
          const list = document.createElement("div");
          list.className = "grade-bug-list";
          list.style.marginTop = "8px";
          fb.issues.forEach((iss) => {
            const row = document.createElement("div");
            row.className = "grade-bug-item";
            const tg = document.createElement("span");
            tg.className = "grade-bug-tag";
            tg.textContent = iss.category || "发音";
            row.appendChild(tg);
            if (iss.target || iss.heard) {
              const diff = document.createElement("div");
              diff.className = "grade-bug-diff";
              if (iss.heard) {
                const del = document.createElement("span");
                del.className = "grade-del";
                del.lang = "ja";
                del.textContent = iss.heard;
                diff.appendChild(del);
                diff.appendChild(document.createTextNode(" → "));
              }
              if (iss.target) {
                const fix = document.createElement("span");
                fix.className = "grade-fix";
                fix.lang = "ja";
                fix.textContent = iss.target;
                diff.appendChild(fix);
              }
              row.appendChild(diff);
            }
            if (iss.tip_cn) {
              const r = document.createElement("p");
              r.className = "muted-note";
              r.textContent = iss.tip_cn;
              row.appendChild(r);
            }
            list.appendChild(row);
          });
          panel.appendChild(list);
        }
      }
    }

    function stopActiveJpShadowRecording() {
      if (!activeJpShadow) return;
      const cur = activeJpShadow;
      const tid = jpShadowTimers.get(cur.id);
      if (tid) {
        clearInterval(tid);
        jpShadowTimers.delete(cur.id);
      }
      resetJpShadowRecBtn(cur.btn, false);
      if (cur.pending) {
        cur.cancelled = true;
        activeJpShadow = null;
      } else if (cur.recorder) {
        try { cur.recorder.stop(); } catch (_) {}
      }
    }

    async function startJpShadowRecording(id, btn) {
      const tray = document.querySelector(`[data-jp-shadow-tray="${id}"]`);
      const timerWrap = document.querySelector(`[data-jp-shadow-timer="${id}"]`);
      const secEl = document.querySelector(`[data-jp-shadow-sec="${id}"]`);
      const fillEl = document.querySelector(`[data-jp-shadow-fill="${id}"]`);
      const panel = document.querySelector(`[data-jp-shadow-result="${id}"]`);
      const playback = document.querySelector(`[data-jp-shadow-playback="${id}"]`);
      const compareBtn = document.querySelector(`[data-jp-shadow-compare="${id}"]`);
      const evalBtn = document.querySelector(`[data-jp-shadow-eval="${id}"]`);
      if (tray) tray.hidden = false;

      if (activeJpShadow && activeJpShadow.id === id) {
        stopActiveJpShadowRecording();
        if (secEl) secEl.textContent = "已结束录音";
        return;
      }
      stopActiveJpShadowRecording();
      clearJpPlaybackUI();
      pauseAllAudioElements();
      if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();

      if (!canRecordJpShadow) {
        renderJpShadowNote(panel, "当前浏览器不支持录音（MediaRecorder 不可用），已降级为原声跟读模式。", true);
        return;
      }

      const pendingEntry = { id, btn, pending: true, cancelled: false };
      activeJpShadow = pendingEntry;
      resetJpShadowRecBtn(btn, true);
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (pendingEntry.cancelled || activeJpShadow !== pendingEntry) {
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          if (activeJpShadow === pendingEntry) activeJpShadow = null;
          resetJpShadowRecBtn(btn, false);
          return;
        }
        const chunks = [];
        const recorder = new MediaRecorder(stream);
        activeJpShadow = { id, btn, recorder, stream };
        recorder.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) chunks.push(ev.data);
        };
        recorder.onstop = () => {
          const tid = jpShadowTimers.get(id);
          if (tid) {
            clearInterval(tid);
            jpShadowTimers.delete(id);
          }
          stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          if (activeJpShadow && activeJpShadow.id === id) activeJpShadow = null;
          resetJpShadowRecBtn(btn, false);
          if (!chunks.length) {
            renderJpShadowNote(panel, "未采集到有效音频，请重新点击跟读。", true);
            return;
          }
          const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
          jpShadowBlobs.set(id, blob);
          if (playback) {
            const prevUrl = playback.dataset.blobUrl;
            if (prevUrl) { try { URL.revokeObjectURL(prevUrl); } catch (_) {} }
            const url = URL.createObjectURL(blob);
            playback.dataset.blobUrl = url;
            playback.src = url;
            playback.hidden = false;
          }
          if (compareBtn) compareBtn.hidden = false;
          if (evalBtn) evalBtn.hidden = false;
          if (panel) {
            renderJpShadowNote(panel, "已保存本地录音：可直接回听并点击「对比原声」，或点击「AI 诊错」。", false);
          }
        };
        if (timerWrap) timerWrap.hidden = false;
        if (secEl) secEl.textContent = "0.0s / 30.0s";
        if (fillEl) fillEl.style.width = "0%";
        if (panel) panel.hidden = true;
        recorder.start();
        const startedAt = Date.now();
        const tid = setInterval(() => {
          const elapsed = Math.min(JP_SHADOW_MAX_MS, Date.now() - startedAt);
          if (secEl) secEl.textContent = `${(elapsed / 1000).toFixed(1)}s / 30.0s`;
          if (fillEl) fillEl.style.width = `${((elapsed / JP_SHADOW_MAX_MS) * 100).toFixed(1)}%`;
          if (elapsed >= JP_SHADOW_MAX_MS) {
            if (secEl) secEl.textContent = "30.0s · 已自动停止";
            stopActiveJpShadowRecording();
          }
        }, 100);
        jpShadowTimers.set(id, tid);
      } catch (_) {
        if (activeJpShadow === pendingEntry) activeJpShadow = null;
        resetJpShadowRecBtn(btn, false);
        renderJpShadowNote(panel, "无法访问麦克风，已保留纯原声播放跟读；请检查浏览器麦克风权限。", true);
      }
    }

    async function runJpShadowEval(id, btn) {
      if (jpShadowEvalBusy) return;
      const panel = document.querySelector(`[data-jp-shadow-result="${id}"]`);
      const blob = jpShadowBlobs.get(id);
      if (!blob) {
        renderJpShadowNote(panel, "请先完成跟读录音后再发起 AI 诊错。", true);
        return;
      }
      const refText = String(btn?.dataset?.jpShadowRef || "").trim();
      const refKana = String(btn?.dataset?.jpShadowKana || "").trim();
      if (!btn.dataset.idleLabel) btn.dataset.idleLabel = btn.textContent || "AI 诊错";
      jpShadowEvalBusy = true;
      btn.disabled = true;
      btn.textContent = "诊错中...";

      if (DEMO_MODE) {
        await new Promise((r) => setTimeout(r, 220));
        renderJpShadowNote(
          panel,
          "演示模式：已保留纯本地录音回听与「对比原声」功能；部署到 Cloudflare Pages 并配置 GEMINI_API_KEY 后将启用长音/促音/浊音/语调听音诊错。",
          false
        );
        btn.disabled = false;
        btn.textContent = btn.dataset.idleLabel;
        jpShadowEvalBusy = false;
        return;
      }

      renderJpShadowNote(panel, "正在上传日语录音并分析长音/促音/浊音/语调...", false);
      try {
        if (typeof encodeBlobToWav16k !== "function") {
          throw new Error("当前浏览器不支持本地音频编码，请直接使用本地回听对比原声。");
        }
        const encoded = await encodeBlobToWav16k(blob, 30);
        if (encoded.wavBlob.size > 2 * 1024 * 1024) {
          renderJpShadowNote(panel, "音频超过 2MB 上限，请缩短录音后重试。", true);
          return;
        }
        const form = new FormData();
        form.append("audio", encoded.wavBlob, "jp_shadowing.wav");
        form.append("mode", "jp_shadowing");
        form.append("reference_text", refText);
        if (refKana) form.append("reference_kana", refKana);
        const resp = await fetch("/api/pronunciation", { method: "POST", body: form });
        const data = await resp.json().catch(() => ({}));
        if (resp.status === 503 || (resp.status === 422 && data?.error === "transcript_required")) {
          renderJpShadowNote(
            panel,
            data?.message || "当前环境暂无法调用 Gemini 日语听音评测，已优雅降级为纯本地录音回听与原声对比。",
            false
          );
          return;
        }
        if (resp.status === 429) {
          renderJpShadowNote(panel, data?.message || "评测请求繁忙或免费额度已用完，请稍后重试（本地回听不受影响）。", true);
          return;
        }
        if (!resp.ok || !data?.ok) {
          renderJpShadowNote(panel, data?.message || `诊错失败（HTTP ${resp.status}），已保留本地回听与原声对比。`, true);
          return;
        }
        renderJpShadowResult(panel, data);
      } catch (err) {
        renderJpShadowNote(panel, `${err?.message || "网络异常"}（已保留本地录音回听与原声对比）`, true);
      } finally {
        btn.disabled = false;
        btn.textContent = btn.dataset.idleLabel;
        jpShadowEvalBusy = false;
      }
    }

    if (!canRecordJpShadow) {
      document.querySelectorAll("[data-jp-shadow-support-note]").forEach((el) => {
        el.hidden = false;
      });
      document.querySelectorAll(".jp-shadow-rec-btn").forEach((btn) => {
        btn.disabled = true;
        btn.title = "当前浏览器不支持录音";
      });
    } else {
      document.querySelectorAll("[data-jp-shadow-rec]").forEach((btn) => {
        btn.addEventListener("click", () => {
          startJpShadowRecording(String(btn.dataset.jpShadowRec || ""), btn);
        });
      });
    }

    document.querySelectorAll("[data-jp-shadow-compare]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const audioSrc = String(btn.dataset.jpShadowAudioSrc || "").trim();
        const text = String(btn.dataset.jpShadowRef || "").trim();
        stopActiveJpShadowRecording();
        clearJpPlaybackUI();
        pauseAllAudioElements();
        if (typeof stopInterviewPromptAudio === "function") stopInterviewPromptAudio();
        const seq = jpPlaybackSeq;
        if (audioSrc) {
          btn.classList.add("is-playing");
          playClip(
            audioSrc,
            1.0,
            null,
            () => { if (seq === jpPlaybackSeq) btn.classList.remove("is-playing"); },
            () => {
              if (seq !== jpPlaybackSeq) return;
              clearJpPlaybackUI();
              speakJP(text, 1.0, jpPlaybackSeq);
            },
            seq
          );
          return;
        }
        speakJP(text, 1.0, seq);
      });
    });

    document.querySelectorAll("[data-jp-shadow-eval]").forEach((btn) => {
      btn.addEventListener("click", () => {
        runJpShadowEval(String(btn.dataset.jpShadowEval || ""), btn);
      });
    });


