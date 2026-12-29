    // Gemini Bone-Crushing Grader (/api/grade)
    async function buildDemoGradeResponse(payload) {
      await new Promise((r) => setTimeout(r, 320));
      const mode = payload?.mode === "jp" ? "jp" : "en";
      const isEssay = mode === "en" && payload?.writing_mode === "essay";
      const isRetest = Boolean(payload?.is_retest);
      const draft = String(payload?.user_draft || "").trim();
      const ref = String(payload?.reference || "").trim();
      const modelLabel = "Demo 模拟批改（部署后接入 DeepSeek/Gemini）";
      if (mode === "jp") {
        const same = normalizeGradeComparable(draft) !== "" && normalizeGradeComparable(draft) === normalizeGradeComparable(ref);
        const hasPunct = /[。！？]$/.test(draft);
        const bugs = [];
        if (!same && draft.length < 6) {
          bugs.push({
            type: "结构不完整",
            original: draft || "（空白）",
            fixed: ref || "毎日少しずつ日本語を勉強します。",
            reason: "演示模式检测到句子偏短，建议补全主语/地点/动作与句末です・ます体。",
          });
        } else if (!same && !hasPunct) {
          bugs.push({
            type: "标点规范",
            original: draft,
            fixed: `${draft}。`,
            reason: "正式日语句末建议补上句号「。」，养成书面输出规范。",
          });
        }
        return {
          ok: true,
          model: modelLabel,
          result: {
            praise_cn: bugs.length === 0 ? "语序与助词骨架准确，这是静态演示模式的模拟通关反馈。" : "主干表达已成型，修正以下小细节会更地道。",
            is_zero_bug: bugs.length === 0,
            bugs,
            corrected_jp: ref || (hasPunct ? draft : `${draft}。`),
            corrected_kana: "",
            natural_upgrade_jp: "",
            retest_skeleton_cn: isRetest ? "" : "时间 + 場所 で 宾语 を 动词ます",
            retest_cn: isRetest ? "" : "我每天晚上在书房读日文小说。",
          },
        };
      }
      const words = draft.split(/\s+/).filter(Boolean);
      const endsPunct = /[.!?]$/.test(draft);
      const startsCap = /^[A-Z]/.test(draft);
      const bugs = [];
      if (draft && !startsCap) {
        bugs.push({
          type: "大小写",
          original: words[0] || draft.slice(0, 8),
          fixed: (words[0] || draft.slice(0, 8)).replace(/^./, (c) => c.toUpperCase()),
          reason: "英文句首字母需大写。",
        });
      }
      if (draft && !endsPunct) {
        bugs.push({
          type: "标点",
          original: draft.slice(-16),
          fixed: `${draft.slice(-16)}.`,
          reason: "句末缺少结束标点，正式写作中会被扣分。",
        });
      }
      if (isEssay && words.length < 40) {
        bugs.push({
          type: "篇幅不足",
          original: `${words.length} 词`,
          fixed: "建议至少 80–120 词",
          reason: "演示模式检测到篇幅较短，建议至少写满 80–120 词。",
        });
      }
      const simBand = isEssay ? (words.length >= 80 ? 4.5 : words.length >= 40 ? 3.5 : 2.5) : 0;
      const fixedEn = ref || (draft ? `${startsCap ? draft : draft[0].toUpperCase() + draft.slice(1)}${endsPunct ? "" : "."}` : "Although digital tools simplify note-taking, writing by hand still helps learners organize their thoughts.");
      return {
        ok: true,
        model: modelLabel,
        result: {
          praise_cn: bugs.length === 0 ? "句子结构清晰，大小写与标点规范（演示模式模拟反馈）。" : "核心意思已经传达，修掉下面这些硬伤即可更自然。",
          is_zero_bug: bugs.length === 0,
          bugs,
          corrected_en: fixedEn,
          rubric_cn: isEssay ? "演示模式估算分，部署后接入真实 TOEFL 1.0–6.0 评分。" : "句子级快检（演示模式）。",
          toefl_band_6: isEssay && simBand ? `${simBand.toFixed(1)} / 6.0` : "",
          toefl_score_band: isEssay ? "" : (bugs.length === 0 ? "5.0 / 5.0" : "3.5 / 5.0"),
          retest_skeleton_cn: isRetest || isEssay ? "" : "Although [A], [B] still holds practical value for [C].",
          retest_cn: isRetest || isEssay ? "" : "虽然在线课程非常灵活，但线下讨论对培养团队协作能力仍有实际价值。",
        },
      };
    }

    async function callGeminiGrade(payload) {
      if (DEMO_MODE) return buildDemoGradeResponse(payload);
      const resp = await fetch("/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data || !data.ok) {
        throw new Error(data?.error || `批改服务异常（HTTP ${resp.status}）`);
      }
      return data;
    }

    function renderGradeError(container, message) {
      if (!container) return;
      container.hidden = false;
      container.innerHTML = "";
      const box = document.createElement("div");
      box.className = "grade-err";
      box.textContent = message;
      container.appendChild(box);
    }

    function normalizeGradeComparable(text) {
      return String(text || "")
        .trim()
        .toLowerCase()
        .replace(/[\s\u3000.,!?;:'"()\[\]{}。、，？！；：「」『』（）]/g, "");
    }

    function renderGradeResult(container, res, mode, meta) {
      if (!container || !res) return;
      container.hidden = false;
      container.innerHTML = "";

      const bugs = Array.isArray(res.bugs) ? res.bugs : [];
      const isZero = Boolean(res.is_zero_bug) && bugs.length === 0;
      const fixedText = mode === "jp" ? (res.corrected_jp || "") : (res.corrected_en || "");
      const sameAsDraft = isZero && Boolean(fixedText) &&
        normalizeGradeComparable(meta?.userDraft) !== "" &&
        normalizeGradeComparable(meta?.userDraft) === normalizeGradeComparable(fixedText);

      const head = document.createElement("div");
      head.className = "grade-head";
      const badge = document.createElement("span");
      badge.className = isZero ? "grade-badge-ok" : "grade-badge-bug";
      badge.textContent = sameAsDraft
        ? "原句已达标，无需改写 ✓"
        : (isZero ? "无明显硬伤 ✓" : (bugs.length === 0 ? "建议优化表达" : `发现 ${bugs.length} 处问题`));
      head.appendChild(badge);
      if (meta?.model) {
        const mTag = document.createElement("span");
        mTag.className = "grade-model-tag";
        mTag.textContent = meta.model;
        head.appendChild(mTag);
      }
      container.appendChild(head);

      if (mode === "en" && (res.toefl_band_6 || res.toefl_score_band || res.rubric_cn)) {
        const rubricBar = document.createElement("div");
        rubricBar.className = "grade-rubric-bar";
        if (res.toefl_band_6 || res.toefl_score_band) {
          const scorePill = document.createElement("span");
          scorePill.className = "grade-score-pill";
          scorePill.textContent = res.toefl_band_6
            ? `TOEFL 估分：${res.toefl_band_6}`
            : `单句语言质量：${res.toefl_score_band}`;
          rubricBar.appendChild(scorePill);
        }
        if (res.rubric_cn) {
          const rubricText = document.createElement("span");
          rubricText.className = "grade-rubric-text";
          rubricText.textContent = res.rubric_cn;
          rubricBar.appendChild(rubricText);
        }
        container.appendChild(rubricBar);
      }

      if (mode === "en" && (res.task_fulfillment_cn || res.coherence_cn || res.language_cn)) {
        const rGrid = document.createElement("div");
        rGrid.className = "essay-rubric-grid";
        [
          ["任务完成度", res.task_fulfillment_cn],
          ["逻辑与得体性", res.coherence_cn],
          ["语言与词汇", res.language_cn],
        ].forEach(([lbl, txt]) => {
          if (!txt) return;
          const item = document.createElement("div");
          item.className = "essay-rubric-item";
          const s = document.createElement("strong");
          s.textContent = lbl;
          const p = document.createElement("span");
          p.textContent = txt;
          item.appendChild(s);
          item.appendChild(p);
          rGrid.appendChild(item);
        });
        if (rGrid.childNodes.length) container.appendChild(rGrid);
      }

      if (res.praise_cn) {
        const praise = document.createElement("p");
        praise.className = "grade-praise";
        praise.textContent = res.praise_cn;
        container.appendChild(praise);
      }

      if (bugs.length) {
        const list = document.createElement("div");
        list.className = "grade-bug-list";
        bugs.forEach((b) => {
          const item = document.createElement("div");
          item.className = "grade-bug-item";
          const tag = document.createElement("span");
          tag.className = "grade-bug-tag";
          tag.textContent = b.tag || "语法修正";
          item.appendChild(tag);

          if (mode === "en" && res.toefl_band_6 && (b.severity === "minor" || b.severity === "major")) {
            const sev = document.createElement("span");
            sev.className = b.severity === "minor" ? "grade-bug-severity is-minor" : "grade-bug-severity is-major";
            sev.textContent = b.severity === "minor" ? "轻微" : "主要";
            item.appendChild(sev);
          }

          const diff = document.createElement("div");
          diff.className = "grade-bug-diff";
          if (b.original) {
            const del = document.createElement("span");
            del.className = "grade-del";
            if (mode === "jp") del.lang = "ja";
            del.textContent = b.original;
            diff.appendChild(del);
            const arrow = document.createTextNode(" → ");
            diff.appendChild(arrow);
          }
          const fix = document.createElement("span");
          fix.className = "grade-fix";
          if (mode === "jp") fix.lang = "ja";
          fix.textContent = b.fix || "";
          diff.appendChild(fix);
          item.appendChild(diff);

          if (b.reason_cn) {
            const reason = document.createElement("p");
            reason.className = "muted-note";
            reason.textContent = b.reason_cn;
            item.appendChild(reason);
          }
          list.appendChild(item);
        });
        container.appendChild(list);
      }

      const fixedBox = document.createElement("div");
      fixedBox.className = "grade-fixed-box";
      const fixedTitle = document.createElement("strong");
      const jpStageLbl = /N3/i.test(String(meta?.japaneseLevel || JAPANESE_LEVEL))
        ? "N3"
        : /N4/i.test(String(meta?.japaneseLevel || JAPANESE_LEVEL))
          ? "N4"
          : "N5";
      fixedTitle.textContent = sameAsDraft
        ? "原句已达标，无需改写（保留原表达对照）"
        : (mode === "jp" ? `参考修正版（${jpStageLbl} 礼貌体）` : "高分修正版");
      fixedBox.appendChild(fixedTitle);
      const fixedLine = document.createElement("p");
      if (mode === "jp") fixedLine.lang = "ja";
      fixedLine.textContent = fixedText;
      fixedBox.appendChild(fixedLine);

      if (mode === "jp") {
        if (res.corrected_kana) {
          const kanaP = document.createElement("p");
          kanaP.className = "muted-note";
          kanaP.lang = "ja";
          kanaP.textContent = `平假名：${res.corrected_kana}`;
          fixedBox.appendChild(kanaP);
        }
        if (res.casual_jp) {
          const casP = document.createElement("p");
          casP.className = "muted-note";
          casP.lang = "ja";
          casP.textContent = `简体口语：${res.casual_jp}`;
          fixedBox.appendChild(casP);
        }
      }
      container.appendChild(fixedBox);

      if (mode === "en" && Array.isArray(res.lego_blocks) && res.lego_blocks.length) {
        const chips = document.createElement("div");
        chips.className = "chips";
        chips.style.marginTop = "10px";
        res.lego_blocks.forEach((blk) => {
          const chip = document.createElement("span");
          chip.className = "chip";
          chip.textContent = blk;
          chips.appendChild(chip);
        });
        container.appendChild(chips);
      }

      if (mode === "jp" && Array.isArray(res.phonetics_alerts) && res.phonetics_alerts.length) {
        const phonWrap = document.createElement("div");
        phonWrap.className = "grade-phon-list";
        res.phonetics_alerts.forEach((pa) => {
          const pill = document.createElement("span");
          pill.className = "grade-phon-pill";
          pill.lang = "ja";
          pill.textContent = `【${pa.kind || "长/促音"}】${pa.word || ""}：${pa.tip_cn || "朗读两拍"}`;
          phonWrap.appendChild(pill);
        });
        container.appendChild(phonWrap);
      }

      if (res.retest_cn && (!meta?.isRetest || !isZero)) {
        const retestBox = document.createElement("div");
        retestBox.className = "grade-retest-box";
        const rTitle = document.createElement("strong");
        rTitle.textContent = "同句型复测";
        retestBox.appendChild(rTitle);

        if (res.retest_skeleton_cn) {
          const rSkel = document.createElement("p");
          rSkel.className = "muted-note";
          rSkel.textContent = `目标句型：${res.retest_skeleton_cn}`;
          retestBox.appendChild(rSkel);
        }

        const rCn = document.createElement("p");
        rCn.className = "grade-retest-cn";
        rCn.textContent = res.retest_cn;
        retestBox.appendChild(rCn);

        const rRow = document.createElement("div");
        rRow.className = "blank-row";
        const rInput = document.createElement("input");
        rInput.type = "text";
        rInput.className = "blank-input";
        if (mode === "jp") rInput.lang = "ja";
        rInput.placeholder = mode === "jp" ? "直接写出你的日文复测句..." : "Write your English retest sentence...";
        const rBtn = document.createElement("button");
        rBtn.type = "button";
        rBtn.className = "copy-btn";
        rBtn.textContent = "提交复测";
        rRow.appendChild(rInput);
        rRow.appendChild(rBtn);
        retestBox.appendChild(rRow);

        const rOut = document.createElement("div");
        rOut.className = "grade-retest-result";
        rOut.hidden = true;
        retestBox.appendChild(rOut);

        const submitRetest = async () => {
          const val = (rInput.value || "").trim();
          if (!val) {
            rInput.focus();
            return;
          }
          rBtn.disabled = true;
          rBtn.textContent = "验收中...";
          try {
            const payload = {
              mode,
              prompt_cn: res.retest_cn,
              user_draft: val,
              reference: "",
              is_retest: true,
            };
            if (mode === "jp") {
              payload.japanese_week = Number(meta?.japaneseWeek || JAPANESE_WEEK);
              payload.japanese_level = String(meta?.japaneseLevel || JAPANESE_LEVEL);
            }
            const resp = await callGeminiGrade(payload);
            renderGradeResult(rOut, resp.result, mode, {
              model: resp.model,
              isRetest: true,
              userDraft: val,
              japaneseWeek: payload.japanese_week,
              japaneseLevel: payload.japanese_level,
            });
          } catch (err) {
            renderGradeError(rOut, err?.message || "复测请求失败");
          } finally {
            rBtn.disabled = false;
            rBtn.textContent = "提交复测";
          }
        };
        rBtn.addEventListener("click", submitRetest);
        rInput.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            submitRetest();
          }
        });
        container.appendChild(retestBox);
      }

      if (meta?.showDecisionBar && !meta?.isRetest) {
        const dKey = mode === "jp" ? `jp_${Number(meta.jpIdx || 0)}` : "en";
        const dBar = document.createElement("div");
        dBar.className = "grade-decision-bar";
        dBar.dataset.gradeDecisionKey = dKey;
        const specs = isZero
          ? [
              { action: "checkin", label: "已掌握 · 仅打卡", primary: true },
              { action: "review_4d", label: "4天后巩固", primary: false },
              { action: "review_1d", label: "加入明日复习", primary: false },
            ]
          : [
              { action: "review_1d", label: "加入明日复习（1天后）并打卡", primary: true },
              { action: "review_4d", label: "4天后巩固", primary: false },
              { action: "checkin", label: "仅打卡不入队", primary: false },
            ];
        const statusSpan = document.createElement("span");
        statusSpan.className = "copy-status grade-decision-status";
        specs.forEach(({ action, label, primary }) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = primary
            ? "copy-btn grade-decision-btn is-primary-decision"
            : "tool-toggle grade-decision-btn";
          btn.dataset.gradeDecisionAction = action;
          btn.textContent = label;
          btn.addEventListener("click", () => {
            if (typeof commitTranslationDecision === "function") {
              commitTranslationDecision(mode, meta.jpIdx ?? 0, action, statusSpan);
            }
          });
          dBar.appendChild(btn);
        });
        dBar.appendChild(statusSpan);
        container.appendChild(dBar);
        if (typeof refreshTranslationDecisionUI === "function") {
          refreshTranslationDecisionUI();
        }
      }
    }

    const gradeEnBtn = document.getElementById("grade-en-btn");
    if (gradeEnBtn) {
      gradeEnBtn.addEventListener("click", async () => {
        const draftBox = document.getElementById("en-draft-box");
        const statusEl = document.getElementById("en-output-status");
        const outEl = document.getElementById("en-grade-result");
        const draft = (draftBox?.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写出英文草稿，再点批改。";
          if (draftBox) draftBox.focus();
          return;
        }
        const data = loadTodayStudyData();
        const en = data?.en_translation || {};
        const promptCn = en.cn_prompt || (document.getElementById("en-cn-prompt")?.textContent || "").trim();
        gradeEnBtn.disabled = true;
        if (statusEl) statusEl.textContent = "AI 正在批改...";
        try {
          const resp = await callGeminiGrade({
            mode: "en",
            task_type: en.task_type || "academic_discussion",
            prompt_cn: promptCn,
            user_draft: draft,
            reference: en.reference_en || "",
            is_retest: false,
          });
          if (statusEl) statusEl.textContent = "";
          renderGradeResult(outEl, resp.result, "en", {
            model: resp.model,
            userDraft: draft,
            showDecisionBar: true,
          });
          const bandNum = Number(resp.result?.band_6_num);
          if (Number.isFinite(bandNum) && bandNum > 0 && typeof recordEnMetricsPatch === "function") {
            recordEnMetricsPatch({ writing: { band: bandNum, mode: "translation" } });
          }
        } catch (err) {
          if (statusEl) statusEl.textContent = "";
          renderGradeError(outEl, err?.message || "批改请求失败");
        } finally {
          gradeEnBtn.disabled = false;
        }
      });
    }

    document.querySelectorAll(".jp-grade-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = btn.dataset.jpGradeIdx;
        const draftBox = document.querySelector(`[data-draft-key="today_jp_${idx}"]`);
        const statusEl = document.querySelector(`[data-jp-grade-status="${idx}"]`);
        const outEl = document.querySelector(`[data-jp-grade-result="${idx}"]`);
        const draft = (draftBox?.value || "").trim();
        if (!draft) {
          if (statusEl) statusEl.textContent = "请先写出日文句子，再点批改。";
          if (draftBox) draftBox.focus();
          return;
        }
        btn.disabled = true;
        if (statusEl) statusEl.textContent = "AI 正在批改...";
        try {
          const resp = await callGeminiGrade({
            mode: "jp",
            prompt_cn: btn.dataset.cnPrompt || "",
            user_draft: draft,
            reference: btn.dataset.refJp || "",
            is_retest: false,
            japanese_week: JAPANESE_WEEK,
            japanese_level: JAPANESE_LEVEL,
          });
          if (statusEl) statusEl.textContent = "";
          renderGradeResult(outEl, resp.result, "jp", {
            model: resp.model,
            userDraft: draft,
            japaneseWeek: JAPANESE_WEEK,
            japaneseLevel: JAPANESE_LEVEL,
            showDecisionBar: true,
            jpIdx: Number(idx),
          });
        } catch (err) {
          if (statusEl) statusEl.textContent = "";
          renderGradeError(outEl, err?.message || "批改请求失败");
        } finally {
          btn.disabled = false;
        }
      });
    });

    // Multiple-choice grading with lock-after-submit & persistence
    const savedQuiz = loadJSON(quizKey, {});
    function maybeCompleteEnReading(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getEnReadingProgress().allDone) {
        markTaskCompleted("en_reading");
      }
    }
    function maybeCompleteEnListen(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getEnListenProgress().allDone) {
        markTaskCompleted("en_listen");
      }
    }
    function maybeCompleteJpRead(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getJpReadProgress().allDone) {
        markTaskCompleted("jp_read");
      }
    }
    function maybeCompleteJpListen(allowAutoComplete = true) {
      renderTaskSubProgress();
      if (!allowAutoComplete) return;
      if (getJpListenProgress().allDone) {
        markTaskCompleted("jp_listen");
      }
    }
    function updateQuizScore(quizId, allowAutoComplete = true) {
      const cards = document.querySelectorAll(`[data-quiz-card^="${quizId}-"]`);
      let correct = 0;
      cards.forEach((card) => {
        if (card.dataset.answeredCorrect === "1") correct += 1;
      });
      const scoreEl = document.querySelector(`[data-quiz-score="${quizId}"]`);
      if (scoreEl) scoreEl.textContent = `${correct} / ${cards.length}`;
      if (quizId === "en_listen") {
        const cardArr = Array.from(cards);
        const gate = document.querySelector("details.toefl-quiz-gate");
        if (gate && cardArr.some((card) => card.dataset.locked === "1")) {
          gate.open = true;
        }
        if (cardArr.length > 0 && cardArr.every((card) => card.dataset.locked === "1")) {
          if (examAudioLocked && typeof setExamAudioLockedState === "function") {
            setExamAudioLockedState(false, true);
          }
        }
        maybeCompleteEnListen(allowAutoComplete);
      } else if (quizId === "en_read") {
        maybeCompleteEnReading(allowAutoComplete);
      } else if (quizId === "jp_read") {
        const cardArr = Array.from(cards);
        const transBox = document.getElementById("jp-reading-trans");
        if (transBox && cardArr.length > 0 && cardArr.every((c) => c.dataset.locked === "1")) {
          transBox.hidden = false;
        }
        maybeCompleteJpRead(allowAutoComplete);
      } else if (quizId === "jp_voca") {
        if (typeof questionSteppers !== "undefined") questionSteppers.get("jp_voca")?.sync(false);
        maybeCompleteJpRead(allowAutoComplete);
      } else if (quizId === "jp_dlg" || quizId === "jp_qr") {
        maybeCompleteJpListen(allowAutoComplete);
      }
    }
    function gradeQuizButton(btn, persist) {
      const quizId = btn.dataset.quizId;
      const qIdx = btn.dataset.qIndex;
      const chosen = Number(btn.dataset.optIndex);
      const correctIdx = Number(btn.dataset.correctIndex);
      const card = document.querySelector(`[data-quiz-card="${quizId}-${qIdx}"]`);
      if (!card) return;
      if (card.dataset.locked === "1") return;
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = chosen === correctIdx ? "1" : "0";
      card.querySelectorAll(".quiz-option").forEach((el) => {
        el.classList.remove("is-correct", "is-wrong");
        el.disabled = true;
        const idx = Number(el.dataset.optIndex);
        if (idx === correctIdx) el.classList.add("is-correct");
        else if (idx === chosen) el.classList.add("is-wrong");
        if (quizId === "jp_qr" && el.dataset.revealText) {
          const lbl = el.querySelector(".qr-opt-label");
          if (lbl) lbl.textContent = el.dataset.revealText;
        }
      });
      const fb = card.querySelector(".quiz-feedback");
      const verdict = card.querySelector(".quiz-verdict");
      if (fb && verdict) {
        fb.hidden = false;
        const correctLabel = quizId === "jp_qr"
          ? String(correctIdx + 1)
          : String.fromCharCode(65 + correctIdx);
        verdict.textContent = chosen === correctIdx ? "回答正确 ✓" : `选错了，正确答案是 ${correctLabel}`;
      }
      if (persist) {
        const keyId = `${quizId}-${qIdx}`;
        const next = loadJSON(quizKey, {});
        next[keyId] = chosen;
        saveJSON(quizKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "quiz",
          patch: { [keyId]: chosen },
        });
        if ((quizId === "en_listen" || quizId === "en_read") && typeof recordEnMetricsPatch === "function") {
          const secKey = quizId === "en_listen" ? "listening" : "reading";
          const allCards = quizId === "en_listen" ? enListenCards : enReadCards;
          const wrongTags = [];
          let doneN = 0;
          let okN = 0;
          allCards.forEach((c) => {
            if (c.dataset.locked === "1") {
              doneN += 1;
              if (c.dataset.answeredCorrect === "1") okN += 1;
              else if (c.dataset.qTag) wrongTags.push(c.dataset.qTag);
            }
          });
          recordEnMetricsPatch({
            [secKey]: { done: doneN, correct: okN, total: allCards.length, wrong_tags: wrongTags },
          });
        }
        if ((quizId === "jp_voca" || quizId === "jp_read" || quizId === "jp_dlg" || quizId === "jp_qr") && typeof recordJpMetricsPatch === "function") {
          const secKey = quizId === "jp_voca" ? "vocab" : quizId === "jp_read" ? "reading" : "listening";
          const allCards = Array.from(document.querySelectorAll(`[data-quiz-card^="${quizId}-"]`));
          let doneN = 0;
          let okN = 0;
          allCards.forEach((c) => {
            if (c.dataset.locked === "1") {
              doneN += 1;
              if (c.dataset.answeredCorrect === "1") okN += 1;
            }
          });
          recordJpMetricsPatch({ [secKey]: { done: doneN, correct: okN, total: allCards.length } });
        }
        if (quizId === "jp_voca" && chosen !== correctIdx && typeof upsertStudyHistory === "function") {
          const extractOptText = (btn) => {
            if (!btn) return "";
            const spanEl = btn.querySelector?.("span:not(.opt-letter)") || btn.querySelectorAll?.("span")?.[1];
            const txt = spanEl ? spanEl.textContent : btn.textContent;
            return String(txt || "").trim().replace(/^[A-D]\s+/, "").trim();
          };
          const stemEl = card.querySelector(".quiz-q");
          const correctBtn = card.querySelector(`.quiz-option[data-opt-index="${correctIdx}"]`);
          const allOptBtns = Array.from(card.querySelectorAll(".quiz-option"));
          const options = allOptBtns.map(extractOptText).filter(Boolean);
          const expEl = card.querySelector(".quiz-feedback .muted-note");
          const stemText = (stemEl?.textContent || "").trim();
          const refText = extractOptText(correctBtn);
          const vocabKind = String(card.dataset.vocabKind || "context_vocab").trim();
          const targetWord = String(card.querySelector(".jp-target-kanji")?.textContent || "").trim();
          upsertStudyHistory({
            id: `jp_vocab_${RUN_DATE}_${qIdx}`,
            kind: "jp",
            card_type: "atomic",
            sub_kind: "jp_vocab",
            source_date: RUN_DATE,
            prompt: stemText,
            reference: refText,
            hint_note: (expEl?.textContent || "").trim(),
            card_payload: {
              type: "mcq",
              options,
              answer_index: correctIdx,
              vocab_kind: vocabKind,
              target_word: targetWord,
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
      updateQuizScore(quizId, persist);
    }
    function extractQuoteEvidence(btn) {
      const explicit = String(btn.dataset.quoteRef || "").trim();
      if (explicit) return explicit;
      const card = btn.closest(".quiz-card");
      const paraNum = String(btn.dataset.quotePara || "").trim();
      if (paraNum) {
        const paraEl = document.getElementById(`reading-para-${paraNum}`);
        if (paraEl) {
          const rawPara = String(paraEl.textContent || "").replace(/^P\d+\s*/, "").trim();
          const sentences = rawPara.match(/[^.!?。！？]+[.!?。！？]?/g) || [rawPara];
          const firstSent = sentences.map((s) => s.trim()).filter(Boolean)[0] || rawPara;
          return firstSent.slice(0, 260);
        }
      }
      if (card) {
        const tLine = card.querySelector(".quiz-item-transcript .transcript-text p");
        if (tLine && tLine.textContent) return tLine.textContent.trim().slice(0, 260);
      }
      return String(btn.dataset.quoteNote || "").trim().slice(0, 260);
    }
    document.querySelectorAll(".quote-bookmark-btn[data-quote-id]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (typeof upsertStudyHistory !== "function") return;
        const kind = btn.dataset.quoteKind === "jp" ? "jp" : "en";
        const subKind = btn.dataset.quoteSubKind || (kind === "jp" ? "jp_quote" : "en_quote");
        const qId = `${subKind}_${RUN_DATE}_${btn.dataset.quoteId}`;
        const refText = extractQuoteEvidence(btn);
        const noteText = String(btn.dataset.quoteNote || "").trim();
        const promptLabel = String(btn.dataset.quotePrompt || (kind === "jp" ? "定位句" : "Evidence Quote")).trim();
        const entry = {
          id: qId,
          kind,
          card_type: "atomic",
          sub_kind: subKind,
          source_date: RUN_DATE,
          prompt: promptLabel,
          reference: refText || noteText,
          hint_note: refText && noteText && refText !== noteText ? noteText : "",
          completed_date: RUN_DATE,
          next_review_date: addDays(RUN_DATE, 1),
          interval_days: 1,
          passed_count: 0,
        };
        if (kind === "jp") {
          entry.japanese_week = JAPANESE_WEEK;
          entry.japanese_level = JAPANESE_LEVEL;
        }
        upsertStudyHistory(entry);
        btn.classList.add("is-saved");
        btn.textContent = "已加入复习 ✓";
        if (typeof renderReviewQueue === "function") renderReviewQueue();
      });
    });
    document.querySelectorAll(".quiz-option").forEach((btn) => {
      const id = `${btn.dataset.quizId}-${btn.dataset.qIndex}`;
      if (savedQuiz[id] !== undefined && Number(btn.dataset.optIndex) === Number(savedQuiz[id])) {
        gradeQuizButton(btn, false);
      }
      btn.addEventListener("click", () => gradeQuizButton(btn, true));
    });

    // Keyword dictation blanks with lock-after-submit & persistence
    const savedBlanks = loadJSON(blanksKey, {});
    function normalizeBlank(val) {
      return String(val || "")
        .trim()
        .toLowerCase()
        .replace(/[.,!?;:"'()]+$/g, "")
        .replace(/\s+/g, " ");
    }
    function updateBlanksScore(allowAutoComplete = true) {
      const cards = document.querySelectorAll("[data-blank-card]");
      let correct = 0;
      cards.forEach((card) => {
        if (card.dataset.answeredCorrect === "1") correct += 1;
      });
      const el = document.getElementById("blanks-score");
      if (el) el.textContent = `${correct} / ${cards.length}`;
      maybeCompleteEnListen(allowAutoComplete);
    }
    function gradeBlank(idx, userRaw, persist) {
      const card = document.querySelector(`[data-blank-card="${idx}"]`);
      const input = document.querySelector(`[data-blank-input="${idx}"]`);
      const btn = document.querySelector(`[data-blank-check="${idx}"]`);
      if (!card || !input || !btn) return;
      if (card.dataset.locked === "1") return;
      const val = normalizeBlank(userRaw);
      if (!val) {
        if (persist) input.focus();
        return;
      }
      let accepted = [];
      try { accepted = JSON.parse(card.dataset.accepted || "[]"); } catch (_) {}
      const normAccepted = accepted.map(normalizeBlank);
      const ok = normAccepted.includes(val);
      card.dataset.locked = "1";
      card.dataset.answeredCorrect = ok ? "1" : "0";
      input.value = String(userRaw).trim();
      input.disabled = true;
      btn.disabled = true;
      input.classList.remove("is-correct", "is-wrong");
      input.classList.add(ok ? "is-correct" : "is-wrong");
      const slot = card.querySelector(`[data-blank-slot="${idx}"]`);
      if (slot) slot.textContent = ok ? input.value : (card.dataset.answer || input.value);
      const fb = card.querySelector(".quiz-feedback");
      const verdict = card.querySelector(".quiz-verdict");
      if (fb && verdict) {
        fb.hidden = false;
        verdict.textContent = ok ? "拼写正确 ✓" : "再对照原文听一次：";
      }
      if (persist) {
        const trimmed = String(userRaw).trim();
        const next = loadJSON(blanksKey, {});
        next[idx] = trimmed;
        saveJSON(blanksKey, next);
        syncToCloud({
          action: "daily_patch",
          date: RUN_DATE,
          kind: "blanks",
          patch: { [idx]: trimmed },
        });
      }
      updateBlanksScore(persist);
    }
    document.querySelectorAll("[data-blank-check]").forEach((btn) => {
      const idx = btn.dataset.blankCheck;
      const input = document.querySelector(`[data-blank-input="${idx}"]`);
      if (savedBlanks[idx] !== undefined && savedBlanks[idx] !== "") {
        gradeBlank(idx, savedBlanks[idx], false);
      }
      btn.addEventListener("click", () => gradeBlank(idx, input ? input.value : "", true));
      if (input) {
        input.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            gradeBlank(idx, input.value, true);
          }
        });
      }
    });

