import test from "node:test";
import assert from "node:assert/strict";

import {
  isAllowedOrigin,
  constantTimeEqual,
  checkSiteAccessToken,
  utf8ToBase64,
  readJsonWithLimit,
} from "../functions/_lib/security.js";
import {
  onRequestPost as pronunciationPost,
  normalizeAzurePronunciationResponse,
  alignScriptedWords,
  scoreToToeflBand6,
  scoreJpShadowingText,
  bytesToBase64,
} from "../functions/api/pronunciation.js";
import {
  onRequestPost as gradePost,
  filterValidBugs,
  normalizeGradeResult,
  normalizeJpShinjitai,
  isUnrelatedClicheRetest,
  isDuplicateRetest,
} from "../functions/api/grade.js";
import { onRequestPost as syncPost } from "../functions/api/sync.js";

function makeMinimalWav(extraDataBytes = 64) {
  const dataLen = extraDataBytes;
  const buf = new ArrayBuffer(44 + dataLen);
  const view = new DataView(buf);
  const writeAscii = (off, s) => {
    for (let i = 0; i < s.length; i += 1) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeAscii(0, "RIFF");
  view.setUint32(4, 36 + dataLen, true);
  writeAscii(8, "WAVE");
  writeAscii(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeAscii(36, "data");
  view.setUint32(40, dataLen, true);
  return new Uint8Array(buf);
}

test("security helpers: origin whitelist, constantTimeEqual, token check, utf8ToBase64, body limit", async () => {
  assert.equal(isAllowedOrigin(new Request("https://demo.example/api/sync", { method: "POST" })).ok, true);
  assert.equal(
    isAllowedOrigin(
      new Request("https://demo.example/api/sync", { method: "POST", headers: { Origin: "https://demo.example" } })
    ).ok,
    true
  );
  assert.equal(
    isAllowedOrigin(
      new Request("https://demo.example/api/sync", {
        method: "POST",
        headers: { Origin: "https://my-daily-brief.pages.dev" },
      }),
      { ALLOWED_ORIGINS: "https://my-daily-brief.pages.dev, https://custom.example" }
    ).ok,
    true
  );
  assert.equal(
    isAllowedOrigin(
      new Request("https://demo.example/api/sync", {
        method: "POST",
        headers: { Origin: "https://my-daily-brief.pages.dev" },
      })
    ).ok,
    false
  );
  assert.equal(
    isAllowedOrigin(
      new Request("https://demo.example/api/sync", {
        method: "POST",
        headers: { Origin: "http://localhost:8788" },
      })
    ).ok,
    true
  );
  assert.equal(
    isAllowedOrigin(
      new Request("https://demo.example/api/sync", {
        method: "POST",
        headers: { Origin: "https://evil.example" },
      })
    ).ok,
    false
  );

  assert.equal(constantTimeEqual("abc123", "abc123"), true);
  assert.equal(constantTimeEqual("abc123", "abc124"), false);
  assert.equal(constantTimeEqual("short", "muchlonger"), false);

  assert.deepEqual(
    checkSiteAccessToken(new Request("https://demo.example/api/sync"), {}),
    { ok: true, enforced: false }
  );
  assert.equal(
    checkSiteAccessToken(new Request("https://demo.example/api/sync"), { SITE_ACCESS_TOKEN: "top-secret-val" }).ok,
    false
  );
  assert.equal(
    checkSiteAccessToken(
      new Request("https://demo.example/api/sync", {
        headers: { Authorization: "Bearer top-secret-val" },
      }),
      { SITE_ACCESS_TOKEN: "top-secret-val" }
    ).ok,
    true
  );
  // Spoofed Cf-Access-Authenticated-User-Email alone MUST NOT bypass SITE_ACCESS_TOKEN
  assert.equal(
    checkSiteAccessToken(
      new Request("https://demo.example/api/sync", {
        headers: { "Cf-Access-Authenticated-User-Email": "owner@example.com" },
      }),
      { SITE_ACCESS_TOKEN: "top-secret-val" }
    ).ok,
    false
  );

  const nonAscii = '{"ReferenceText":"café schedule"}';
  const b64 = utf8ToBase64(nonAscii);
  assert.equal(new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))), nonAscii);

  const bigJson = JSON.stringify({ pad: "x".repeat(260 * 1024) });
  const bigRes = await readJsonWithLimit(
    new Request("https://demo.example/api/sync", { method: "POST", body: bigJson }),
    256 * 1024
  );
  assert.equal(bigRes.ok, false);
  assert.equal(bigRes.status, 413);

  const badRes = await readJsonWithLimit(
    new Request("https://demo.example/api/sync", { method: "POST", body: "{not json" }),
    256 * 1024
  );
  assert.equal(badRes.ok, false);
  assert.equal(badRes.status, 400);
});

test("pronunciation endpoint: 503 when unconfigured, 403 origin, 401 auth, 413 >2MB, 400 non-WAV", async () => {
  // 503 unconfigured
  const form503 = new FormData();
  form503.append("audio", new Blob([makeMinimalWav()], { type: "audio/wav" }), "a.wav");
  form503.append("mode", "scripted");
  form503.append("reference_text", "hello world");
  const r503 = await pronunciationPost({
    env: {},
    request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: form503 }),
  });
  assert.equal(r503.status, 503);
  const b503 = await r503.json();
  assert.equal(b503.error, "pronunciation_not_configured");

  // 403 disallowed origin
  const r403 = await pronunciationPost({
    env: { AZURE_SPEECH_KEY: "test-key", AZURE_SPEECH_REGION: "eastus" },
    request: new Request("https://demo.example/api/pronunciation", {
      method: "POST",
      headers: { Origin: "https://attacker.invalid" },
    }),
  });
  assert.equal(r403.status, 403);

  // 401 SITE_ACCESS_TOKEN mismatch
  const r401 = await pronunciationPost({
    env: { SITE_ACCESS_TOKEN: "s1", AZURE_SPEECH_KEY: "test-key", AZURE_SPEECH_REGION: "eastus" },
    request: new Request("https://demo.example/api/pronunciation", { method: "POST" }),
  });
  assert.equal(r401.status, 401);

  // 413 audio > 2MB
  const hugeForm = new FormData();
  hugeForm.append("audio", new Blob([makeMinimalWav(2 * 1024 * 1024 + 10)], { type: "audio/wav" }), "big.wav");
  hugeForm.append("mode", "interview");
  const r413 = await pronunciationPost({
    env: { AZURE_SPEECH_KEY: "test-key", AZURE_SPEECH_REGION: "eastus" },
    request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: hugeForm }),
  });
  assert.equal(r413.status, 413);

  // 400 invalid non-WAV bytes
  const badWavForm = new FormData();
  badWavForm.append("audio", new Blob([new Uint8Array(64)], { type: "audio/wav" }), "bad.wav");
  badWavForm.append("mode", "interview");
  const r400 = await pronunciationPost({
    env: { AZURE_SPEECH_KEY: "test-key", AZURE_SPEECH_REGION: "eastus" },
    request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: badWavForm }),
  });
  assert.equal(r400.status, 400);
});

test("pronunciation endpoint: normalizes Azure response and handles 429 cleanly", async () => {
  const sampleAzure = {
    RecognitionStatus: "Success",
    DisplayText: "We checked the schedule.",
    NBest: [
      {
        Display: "We checked the schedule.",
        PronunciationAssessment: {
          AccuracyScore: 86.4,
          FluencyScore: 82.1,
          CompletenessScore: 95.2,
          PronScore: 85.0,
        },
        Words: [
          { Word: "example", PronunciationAssessment: { AccuracyScore: 92.3, ErrorType: "None" } },
          { Word: "schedule", PronunciationAssessment: { AccuracyScore: 48.2, ErrorType: "Mispronunciation" } },
        ],
      },
    ],
  };

  const norm = normalizeAzurePronunciationResponse(sampleAzure, "scripted");
  assert.deepEqual(norm, {
    ok: true,
    mode: "scripted",
    recognizedText: "We checked the schedule.",
    scores: { accuracy: 86, fluency: 82, completeness: 95, pronunciation: 85 },
    words: [
      { word: "example", accuracy: 92, errorType: "None" },
      { word: "schedule", accuracy: 48, errorType: "Mispronunciation" },
    ],
  });

  const origFetch = globalThis.fetch;
  let capturedUrl = "";
  let capturedHeaders = null;
  try {
    globalThis.fetch = async (url, init) => {
      capturedUrl = String(url);
      capturedHeaders = init?.headers || {};
      return new Response(JSON.stringify(sampleAzure), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };
    const okForm = new FormData();
    okForm.append("audio", new Blob([makeMinimalWav(128)], { type: "audio/wav" }), "ok.wav");
    okForm.append("mode", "scripted");
    okForm.append("reference_text", "We checked the schedule.");
    const okResp = await pronunciationPost({
      env: { AZURE_SPEECH_KEY: "dummy-k", AZURE_SPEECH_REGION: "eastasia" },
      request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: okForm }),
    });
    assert.equal(okResp.status, 200);
    assert.ok(capturedUrl.startsWith("https://eastasia.stt.speech.microsoft.com/"));
    assert.equal(capturedHeaders["Ocp-Apim-Subscription-Key"], "dummy-k");
    const decodedPa = JSON.parse(atob(capturedHeaders["Pronunciation-Assessment"]));
    assert.equal(decodedPa.ReferenceText, "We checked the schedule.");
    assert.equal(decodedPa.GradingSystem, "HundredMark");
    assert.equal(decodedPa.Granularity, "Word");
    assert.equal(decodedPa.EnableMiscue, true);

    const okBody = await okResp.json();
    assert.equal(okBody.ok, true);
    assert.equal(okBody.scores.accuracy, 86);
    assert.equal(okResp.headers.get("Access-Control-Allow-Origin"), null);

    // 429 rate_limited mapping
    globalThis.fetch = async () => new Response("Too many requests", { status: 429 });
    const rlForm = new FormData();
    rlForm.append("audio", new Blob([makeMinimalWav(128)], { type: "audio/wav" }), "ok.wav");
    rlForm.append("mode", "interview");
    const rlResp = await pronunciationPost({
      env: { AZURE_SPEECH_KEY: "dummy-k", AZURE_SPEECH_REGION: "eastasia" },
      request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: rlForm }),
    });
    assert.equal(rlResp.status, 429);
    const rlBody = await rlResp.json();
    assert.equal(rlBody.error, "rate_limited");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("grade.js and sync.js enforce Origin whitelist, optional token, and 256KB payload cap", async () => {
  const badOriginGrade = await gradePost({
    env: { DEEPSEEK_API_KEY: "k" },
    request: new Request("https://demo.example/api/grade", {
      method: "POST",
      headers: { Origin: "https://evil.example", "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "en", user_draft: "hi" }),
    }),
  });
  assert.equal(badOriginGrade.status, 403);

  const authGrade = await gradePost({
    env: { SITE_ACCESS_TOKEN: "tok", DEEPSEEK_API_KEY: "k" },
    request: new Request("https://demo.example/api/grade", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "en", user_draft: "hi" }),
    }),
  });
  assert.equal(authGrade.status, 401);

  const bigGrade = await gradePost({
    env: { DEEPSEEK_API_KEY: "k" },
    request: new Request("https://demo.example/api/grade", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "en", user_draft: "a".repeat(260 * 1024) }),
    }),
  });
  assert.equal(bigGrade.status, 413);

  const badOriginSync = await syncPost({
    env: { DB: {} },
    request: new Request("https://demo.example/api/sync", {
      method: "POST",
      headers: { Origin: "https://evil.example", "Content-Type": "application/json" },
      body: JSON.stringify({ action: "set_streak_date", date: "2026-12-19", completed: true }),
    }),
  });
  assert.equal(badOriginSync.status, 403);

  const authSync = await syncPost({
    env: { SITE_ACCESS_TOKEN: "tok", DB: {} },
    request: new Request("https://demo.example/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "set_streak_date", date: "2026-12-19", completed: true }),
    }),
  });
  assert.equal(authSync.status, 401);
});

test("Azure-free pronunciation Tier 2 (Gemini multimodal audio) and Tier 3 (HKG/DeepSeek + alignScriptedWords)", async () => {
  // Deterministic LCS alignment sanity check
  const diff = alignScriptedWords("Please return the lab key.", "Please the lab keys");
  assert.ok(diff.words.some((w) => w.errorType === "Omission" && w.word === "return"));
  assert.ok(diff.words.some((w) => w.word === "key." && w.errorType === "Mispronunciation"));
  assert.ok(scoreToToeflBand6(90) >= 5.0);

  const origFetch = globalThis.fetch;
  try {
    // Tier 2: Gemini audio (no Azure key) for interview mode
    globalThis.fetch = async (url, init) => {
      assert.ok(String(url).includes("generativelanguage.googleapis.com"));
      const parsedBody = JSON.parse(String(init.body));
      assert.equal(parsedBody.contents[0].parts[1].inlineData.mimeType, "audio/wav");
      return new Response(
        JSON.stringify({
          candidates: [{
            content: {
              parts: [{
                text: JSON.stringify({
                  recognizedText: "I prefer typing notes because it is faster.",
                  scores: { accuracy: 84, fluency: 80, completeness: 90, pronunciation: 82 },
                  toefl_band: 4.5,
                  delivery_tip_cn: "注意 faster 的重音清晰度。",
                  interview_feedback: {
                    delivery_cn: "语速自然，少量停顿。",
                    language_cn: "句型准确但可更丰富。",
                    topic_cn: "切题清晰，建议补 1 个具体例子。",
                    bugs: [{ tag: "表达升级", original: "faster", fix: "more efficient for review", reason_cn: "学术场景更具体" }],
                    model_answer_en: "I strongly prefer typing notes on my laptop because it lets me search keywords quickly before exams.",
                    upgraded_phrases: ["streamline review", "keep ideas structured"],
                  },
                }),
              }],
            },
          }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };

    const gForm = new FormData();
    gForm.append("audio", new Blob([makeMinimalWav(128)], { type: "audio/wav" }), "ok.wav");
    gForm.append("mode", "interview");
    gForm.append("question_en", "Do you prefer hand notes or laptop notes?");
    const gResp = await pronunciationPost({
      env: { GEMINI_API_KEY: "gem-test-key" },
      request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: gForm }),
    });
    assert.equal(gResp.status, 200);
    const gBody = await gResp.json();
    assert.equal(gBody.provider, "gemini_audio");
    assert.equal(gBody.toefl_band, 4.5);
    assert.equal(gBody.interview_feedback.upgraded_phrases.length, 2);

    // Tier 3: HKG colo without Azure -> client_transcript + DeepSeek interview coach
    globalThis.fetch = async (url) => {
      assert.ok(String(url).includes("api.deepseek.com"));
      return new Response(
        JSON.stringify({
          choices: [{
            message: {
              content: JSON.stringify({
                scores: { accuracy: 78, fluency: 75, completeness: 85, pronunciation: 76 },
                toefl_band: 4.0,
                delivery_tip_cn: "本次基于文字转写评估。",
                interview_feedback: {
                  delivery_cn: "文字转写评估（未评原声）。",
                  language_cn: "时态一致良好。",
                  topic_cn: "切题。",
                  bugs: [],
                  model_answer_en: "I usually break down complex assignments into daily blocks.",
                  upgraded_phrases: ["break down tasks"],
                },
              }),
            },
          }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };

    const hkgReq = new Request("https://demo.example/api/pronunciation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "interview",
        question_en: "How do you plan your week?",
        client_transcript: "I break down big tasks every day.",
        transcript_only: true,
      }),
    });
    Object.defineProperty(hkgReq, "cf", { value: { colo: "HKG" } });
    const hkgResp = await pronunciationPost({
      env: { DEEPSEEK_API_KEY: "ds-test-key", GEMINI_API_KEY: "gem-test-key" },
      request: hkgReq,
    });
    assert.equal(hkgResp.status, 200);
    const hkgBody = await hkgResp.json();
    assert.equal(hkgBody.provider, "browser_asr_deepseek");
    assert.equal(hkgBody.toefl_band, 4.0);
    assert.ok(hkgBody.interview_feedback.model_answer_en.includes("assignments"));

    // Tier 3 scripted mode without any transcript in HKG returns 422 transcript_required
    const missReq = new Request("https://demo.example/api/pronunciation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "scripted",
        reference_text: "Please return the lab key.",
        audio: btoa(String.fromCharCode(...makeMinimalWav(64))),
      }),
    });
    Object.defineProperty(missReq, "cf", { value: { colo: "HKG" } });
    const missResp = await pronunciationPost({
      env: { DEEPSEEK_API_KEY: "ds-test-key", GEMINI_API_KEY: "gem-test-key" },
      request: missReq,
    });
    assert.equal(missResp.status, 422);
    const missBody = await missResp.json();
    assert.equal(missBody.error, "transcript_required");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("grade.js supports writing_mode='essay' with 2026 TOEFL 1.0–6.0 rubric", async () => {
  const origFetch = globalThis.fetch;
  try {
    let seenPrompt = "";
    globalThis.fetch = async (_url, init) => {
      const payload = JSON.parse(String(init.body));
      seenPrompt = payload.messages[1].content;
      return new Response(
        JSON.stringify({
          choices: [{
            message: {
              content: JSON.stringify({
                praise_cn: "结构清晰，覆盖了全部 3 个沟通目标。",
                is_zero_bug: false,
                toefl_score_band: "5.0/6.0",
                cefr_level: "C1",
                rubric_cn: "达到 C1 邮件沟通水准。",
                task_fulfillment_cn: "3 项要求均清晰表达。",
                coherence_cn: "称呼与结尾得体，过渡自然。",
                language_cn: "句式多样，仅 1 处冠词微瑕。",
                bugs: [{ tag: "冠词", original: "extension", fix: "an extension", reason_cn: "可数单数加冠词" }],
                corrected_en: "Dear Professor Lee, I am writing to request an extension on Lab 3...",
                lego_blocks: ["request an extension", "appreciate your understanding"],
                retest_cn: "",
              }),
            },
          }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };
    const resp = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-k" },
      request: new Request("https://demo.example/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "en",
          writing_mode: "essay",
          task_type: "write_email",
          scenario_text: "Ask Professor Lee for a short extension on Lab 3.",
          user_draft:
            "Dear Professor Lee, I hope your semester is progressing smoothly. I am writing to respectfully request extension on Lab 3 because our robotics team must attend a regional conference on Friday afternoon. Throughout the past week, our group completed the core firmware tests, assembled the hardware prototype, and documented our initial sensor measurements in a shared repository. If permitted, we plan to submit the finalized report by Monday morning before lecture. I would genuinely appreciate your flexibility and remain happy to review our current progress during office hours tomorrow.",
        }),
      }),
    });
    assert.equal(resp.status, 200);
    assert.ok(seenPrompt.includes("Write an Email"));
    assert.ok(seenPrompt.includes("1.0–6.0"));
    assert.ok(seenPrompt.includes("严格反虚高校准"));
    const body = await resp.json();
    // 1 isolated minor bug (冠词) allows up to 5.5/6.0; model's 5.0/6.0 is preserved (not blunted to 4.5)
    assert.equal(body.result.toefl_score_band, "5.0/6.0");
    assert.equal(body.result.band_6_num, 5.0);
    assert.equal(body.result.cefr_level, "C1");
    assert.equal(body.result.bugs[0].severity, "minor");
    assert.equal(body.result.task_fulfillment_cn, "3 项要求均清晰表达。");
    assert.equal(body.result.retest_cn, "");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("grade.js separates non-essay sentence scores from 6.0 band, enforces essay hard caps, and preserves JP kanji bugs on kana drafts", async () => {
  const { normalizeGradeResult, filterValidBugs } = await import("../functions/api/grade.js");

  // 1) Non-essay en_translation 4.5/5 MUST NOT scale to 5.5/6.0
  const transOut = normalizeGradeResult(
    {
      praise_cn: "语义完整",
      is_zero_bug: true,
      toefl_score_band: "4.5/5",
      rubric_cn: "语言自然",
      bugs: [],
      corrected_en: "Clear sentence.",
      lego_blocks: [],
      retest_cn: "",
    },
    "en",
    "Clear sentence.",
    { isEssayMode: false }
  );
  assert.equal(transOut.toefl_score_band, "4.5/5");
  assert.equal(transOut.toefl_band_6, "");
  assert.equal(transOut.band_6_num, null);

  // 2) Short essay (<45 words) capped at <= 3.0/6.0 even if model returns 5.5/6.0
  const shortEssay = normalizeGradeResult(
    { toefl_score_band: "5.5/6.0", cefr_level: "C1", bugs: [], is_zero_bug: true, rubric_cn: "不错" },
    "en",
    "I agree with the professor. Online study is good and saves time for students.",
    { isEssayMode: true, taskType: "academic_discussion" }
  );
  assert.equal(shortEssay.band_6_num, 3.0);
  assert.equal(shortEssay.toefl_score_band, "3.0/6.0");
  assert.equal(shortEssay.cefr_level, "B1");

  // 3) Graduated severity-aware essay caps:
  //    1 minor -> <= 5.5; 1 major -> <= 5.0; 1 major + 1 minor (1.5) -> <= 4.5; 2 major + 1 minor (2.5) -> <= 4.0; 4 major -> <= 3.5
  const richDraftForCaps =
    "Dear Professor Sato, I appreciate your guidance regarding our upcoming capstone presentation scheduled for Thursday afternoon. " +
    "While finalizing our comparative benchmark graphs yesterday, my teammate discovered an unexpected latency spike in the wireless sensor module. " +
    "To ensure accurate experimental results during the demonstration, could we briefly postpone our live walkthrough until Monday morning? " +
    "Meanwhile, we will gladly submit the written methodology report alongside raw calibration logs before the original deadline tomorrow evening. " +
    "Please let me know whether this arrangement fits your grading timeline and department laboratory reservations.";

  const oneMinor = normalizeGradeResult(
    {
      toefl_score_band: "6.0/6.0",
      bugs: [{ tag: "冠词", original: "for report", fix: "for the report", reason_cn: "特指" }],
      is_zero_bug: false,
    },
    "en",
    richDraftForCaps,
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(oneMinor.band_6_num, 5.5);
  assert.equal(oneMinor.bugs[0].severity, "minor");

  const oneMajor = normalizeGradeResult(
    {
      toefl_score_band: "5.5/6.0",
      bugs: [{ tag: "主谓一致", original: "students has", fix: "students have", reason_cn: "复数主语" }],
      is_zero_bug: false,
    },
    "en",
    richDraftForCaps,
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(oneMajor.band_6_num, 5.0);
  assert.equal(oneMajor.bugs[0].severity, "major");

  const mixed15 = normalizeGradeResult(
    {
      toefl_score_band: "5.5/6.0",
      bugs: [
        { tag: "主谓一致", original: "students has", fix: "students have", reason_cn: "复数主语" },
        { tag: "冠词", original: "for lab", fix: "for the lab", reason_cn: "特指" },
      ],
      is_zero_bug: false,
    },
    "en",
    Array(90).fill("word").join(" "),
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(mixed15.band_6_num, 4.5);

  const mixed25 = normalizeGradeResult(
    {
      toefl_score_band: "5.5/6.0",
      bugs: [
        { tag: "主谓一致", original: "students has", fix: "students have", reason_cn: "复数", severity: "major" },
        { tag: "时态错误", original: "yesterday go", fix: "yesterday went", reason_cn: "过去时", severity: "major" },
        { tag: "拼写", original: "recieve", fix: "receive", reason_cn: "拼写", severity: "minor" },
      ],
      is_zero_bug: false,
    },
    "en",
    Array(90).fill("word").join(" "),
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(mixed25.band_6_num, 4.0);

  const fourMajor = normalizeGradeResult(
    {
      toefl_score_band: "5.5/6.0",
      bugs: [
        { tag: "时态", original: "go1", fix: "went1", reason_cn: "错", severity: "major" },
        { tag: "时态", original: "go2", fix: "went2", reason_cn: "错", severity: "major" },
        { tag: "时态", original: "go3", fix: "went3", reason_cn: "错", severity: "major" },
        { tag: "时态", original: "go4", fix: "went4", reason_cn: "错", severity: "major" },
      ],
      is_zero_bug: false,
    },
    "en",
    Array(90).fill("word").join(" "),
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(fourMajor.band_6_num, 3.5);

  // Relaxed lexical diversity (>= 0.42) allows concise domain-focused essay (80+ words, diversity in [0.42, 0.50)) to reach 5.5
  const conciseStrongBase =
    "Online learning improves schedule flexibility, campus accessibility, recorded lectures, collaborative assignments, and mentor feedback. " +
    "Although virtual seminars sometimes reduce spontaneous interaction, structured discussion boards maintain intellectual engagement. " +
    "Students therefore benefit from balanced courses combining digital tools with practical studio workshops. " +
    "Furthermore, online learning improves schedule flexibility and campus accessibility for working learners attending global programs. " +
    "Recorded lectures, collaborative assignments, and mentor feedback reinforce structured discussion boards during balanced courses with digital tools. " +
    "Practical studio workshops and structured discussion boards consistently maintain intellectual engagement across every term.";
  const conciseEssay = normalizeGradeResult(
    { toefl_score_band: "5.5/6.0", cefr_level: "C1", bugs: [], is_zero_bug: true },
    "en",
    conciseStrongBase,
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(conciseEssay.band_6_num, 5.5);

  // 4) Flat/repetitive 0-bug essay (>= 80 words) capped at <= 5.0/6.0
  const flatEssay = normalizeGradeResult(
    { toefl_score_band: "5.5/6.0", bugs: [], is_zero_bug: true },
    "en",
    Array(10)
      .fill("Good study helps students learn better every single day.")
      .join(" "),
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(flatEssay.band_6_num, 5.0);

  // 5) Full-length rich 0-bug email allowed 5.5/6.0
  const richDraft =
    "Dear Professor Sato, I appreciate your guidance regarding our upcoming capstone presentation scheduled for Thursday afternoon. " +
    "While finalizing our comparative benchmark graphs yesterday, my teammate discovered an unexpected latency spike in the wireless sensor module. " +
    "To ensure accurate experimental results during the demonstration, could we briefly postpone our live walkthrough until Monday morning? " +
    "Meanwhile, we will gladly submit the written methodology report alongside raw calibration logs before the original deadline tomorrow evening. " +
    "Please let me know whether this arrangement fits your grading timeline and department laboratory reservations.";
  const richEssay = normalizeGradeResult(
    { toefl_score_band: "5.5/6.0", cefr_level: "C1", bugs: [], is_zero_bug: true },
    "en",
    richDraft,
    { isEssayMode: true, taskType: "write_email" }
  );
  assert.equal(richEssay.band_6_num, 5.5);
  assert.equal(richEssay.toefl_band_6, "5.5/6.0 · C1");

  // 6) JP all-hiragana draft with 1 kana bug + 1 model-quoted kanji bug keeps BOTH
  const jpBugs = filterValidBugs(
    [
      { tag: "助词误用", original: "りんごに", fix: "りんごを", reason_cn: "宾语用を" },
      { tag: "动词错误", original: "食べます", fix: "飲みます", reason_cn: "动词搭配不对" },
    ],
    "jp",
    "まいにちりんごにたべます。"
  );
  assert.equal(jpBugs.length, 2);
});

test("grade.js JP grader anchors semantic reference and filters hallucinated/tip-only bugs", async () => {
  const origFetch = globalThis.fetch;
  try {
    let seenPrompt = "";
    globalThis.fetch = async (_url, init) => {
      const payload = JSON.parse(init.body);
      seenPrompt = payload.messages[1].content;
      return new Response(
        JSON.stringify({
          choices: [{
            message: {
              content: JSON.stringify({
                praise_cn: "地点助词用对了。",
                is_zero_bug: false,
                bugs: [
                  { tag: "① 助词（提示）", original: "荷物を", fix: "荷物を", reason_cn: "原句的「を」可以保留。" },
                  { tag: "语法建议", original: "送ります", fix: "送れます", reason_cn: "可选更自然的可能态。" },
                  { tag: "① 助词错用", original: "郵便局に", fix: "郵便局で", reason_cn: "动作发生场所用 で。" },
                  { tag: "① 助词错用", original: "駅まで", fix: "駅へ", reason_cn: "不存在于用户原句中的幻觉报错。" },
                ],
                corrected_jp: "郵便局で荷物を送ることができます。",
                corrected_kana: "ゆうびんきょくで にもつを おくる ことが できます。",
                casual_jp: "郵便局で荷物を送れるよ。",
                phonetics_alerts: [],
                retest_cn: "在图书馆可以看书。",
              }),
            },
          }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };

    const resp = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-k" },
      request: new Request("https://demo.example/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "jp",
          prompt_cn: "在邮局可以寄包裹。",
          reference: "郵便局で荷物を送ることができます。",
          user_draft: "郵便局に荷物を送ります。",
          japanese_week: 4,
        }),
      }),
    });
    assert.equal(resp.status, 200);
    assert.ok(seenPrompt.includes("语义完整性锚定"));
    assert.ok(seenPrompt.includes("郵便局で荷物を送ることができます。"));
    assert.ok(seenPrompt.includes("严禁误报/幻觉"));
    const body = await resp.json();
    assert.equal(body.result.bugs.length, 1);
    assert.equal(body.result.bugs[0].original, "郵便局に");
    assert.equal(body.result.bugs[0].fix, "郵便局で");
    assert.equal(body.result.is_zero_bug, false);

    // When all bugs are bogus/tips, result flips cleanly to is_zero_bug=true with empty retest_cn
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          choices: [{
            message: {
              content: JSON.stringify({
                praise_cn: "完全正确。",
                is_zero_bug: false,
                bugs: [
                  { tag: "① 助词（提示）", original: "荷物を", fix: "荷物を", reason_cn: "原句的「を」可以保留。" },
                ],
                corrected_jp: "郵便局で荷物を送ることができます。",
                corrected_kana: "ゆうびんきょくで にもつを おくる ことが できます。",
                casual_jp: "郵便局で荷物を送れるよ。",
                phonetics_alerts: [],
                retest_cn: "不应该出现的复测题。",
              }),
            },
          }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    const resp2 = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-k" },
      request: new Request("https://demo.example/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "jp",
          prompt_cn: "在邮局可以寄包裹。",
          reference: "郵便局で荷物を送ることができます。",
          user_draft: "郵便局で荷物を送ることができます。",
          japanese_week: 4,
        }),
      }),
    });
    const body2 = await resp2.json();
    assert.equal(body2.result.bugs.length, 0);
    assert.equal(body2.result.is_zero_bug, true);
    assert.equal(body2.result.retest_cn, "");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("bytesToBase64 handles large buffers and pronunciation.js passes Base64 + surfaces Whisper errors", async () => {
  // Large buffer (>120KB) encodes without stack overflow and round-trips
  const big = new Uint8Array(130000);
  for (let i = 0; i < big.length; i += 1) big[i] = i % 251;
  const b64 = bytesToBase64(big);
  const decoded = Buffer.from(b64, "base64");
  assert.equal(decoded.length, big.length);
  assert.equal(decoded[0], big[0]);
  assert.equal(decoded[129999], big[129999]);

  // Tier 3 Workers AI Whisper receives Base64 string + language:"en" and works on nested text
  let capturedPayload = null;
  const wavBytes = new Uint8Array(makeMinimalWav(128));
  const form = new FormData();
  form.append("audio", new Blob([wavBytes], { type: "audio/wav" }), "rec.wav");
  form.append("mode", "scripted");
  form.append("reference_text", "hello world");

  const resp = await pronunciationPost({
    env: {
      AI: {
        async run(model, input) {
          capturedPayload = { model, input };
          return { result: { text: "hello world" } };
        },
      },
    },
    request: Object.assign(
      new Request("https://demo.example/api/pronunciation", { method: "POST", body: form }),
      { cf: { colo: "HKG" } }
    ),
  });
  const body = await resp.json();
  assert.equal(resp.status, 200);
  assert.equal(capturedPayload.model, "@cf/openai/whisper-large-v3-turbo");
  assert.equal(typeof capturedPayload.input.audio, "string");
  assert.equal(capturedPayload.input.language, "en");
  assert.equal(body.provider, "cf_whisper");
  assert.equal(body.recognizedText, "hello world");

  // Whisper failure surfaces non-sensitive asr_error in 422 response
  const form2 = new FormData();
  form2.append("audio", new Blob([wavBytes], { type: "audio/wav" }), "rec.wav");
  form2.append("mode", "scripted");
  form2.append("reference_text", "hello world");
  const origConsoleError = console.error;
  console.error = () => {};
  try {
    const failResp = await pronunciationPost({
      env: {
        AI: {
          async run() {
            throw new Error("whisper boom");
          },
        },
      },
      request: Object.assign(
        new Request("https://demo.example/api/pronunciation", { method: "POST", body: form2 }),
        { cf: { colo: "HKG" } }
      ),
    });
    const failBody = await failResp.json();
    assert.equal(failResp.status, 422);
    assert.equal(failBody.error, "transcript_required");
    assert.match(failBody.asr_error, /whisper_failed.*whisper boom/);
  } finally {
    console.error = origConsoleError;
  }
});

test("grade.js strips JP notes in original and never flips kana/kanji mismatch into fake zero-bug pass", async () => {
  const origFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          choices: [
            {
              message: {
                content: JSON.stringify({
                  praise_cn: "不错",
                  is_zero_bug: false,
                  corrected_jp: "毎日りんごを食べます。",
                  corrected_kana: "まいにちりんごをたべます。",
                  bugs: [
                    {
                      tag: "助词误用",
                      original: "毎日（副词）食べます",
                      fix: "毎日りんごを食べます",
                      reason_cn: "宾语助词错误",
                    },
                  ],
                  retest_cn: "每天喝牛奶。",
                }),
              },
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    const resp = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-k" },
      request: new Request("https://demo.example/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "jp",
          prompt_cn: "每天吃苹果。",
          reference: "毎日りんごを食べます。",
          user_draft: "まいにちりんごにたべます。",
          japanese_week: 1,
        }),
      }),
    });
    const body = await resp.json();
    assert.equal(body.result.bugs.length, 1);
    assert.equal(body.result.bugs[0].original, "毎日食べます");
    assert.equal(body.result.is_zero_bug, false);
    assert.equal(body.result.retest_cn, "每天喝牛奶。");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("alignScriptedWords weighted DP handles mispronunciation adjacent to omission/insertion and keeps unrelated words split", () => {
  // 1) Mispronunciation right next to an omission: "quik" aligns to "quick", "brown" is Omission, zero Insertion
  const omitRes = alignScriptedWords("the quick brown fox jumps", "the quik fox jumps");
  assert.deepEqual(
    omitRes.words.map((w) => [w.word, w.errorType]),
    [
      ["the", "None"],
      ["quick", "Mispronunciation"],
      ["brown", "Omission"],
      ["fox", "None"],
      ["jumps", "None"],
    ]
  );
  assert.equal(omitRes.words[1].accuracy, 68);
  assert.equal(omitRes.words.filter((w) => w.errorType === "Insertion").length, 0);

  // 2) Mispronunciation right next to an insertion: "quik" aligns to "quick", "very" is Insertion
  const insRes = alignScriptedWords("the quick fox jumps", "the quik very fox jumps");
  assert.deepEqual(
    insRes.words.map((w) => [w.word, w.errorType]),
    [
      ["the", "None"],
      ["quick", "Mispronunciation"],
      ["very", "Insertion"],
      ["fox", "None"],
      ["jumps", "None"],
    ]
  );

  // 3) Completely unrelated words stay Omission + Insertion (no false Mispronunciation)
  const unrelRes = alignScriptedWords("apple banana", "mountain river");
  assert.equal(unrelRes.words.filter((w) => w.errorType === "Mispronunciation").length, 0);
  assert.equal(unrelRes.words.filter((w) => w.errorType === "Omission").length, 2);
  assert.equal(unrelRes.words.filter((w) => w.errorType === "Insertion").length, 2);
});

test("filterValidBugs preserves real EN punctuation/case/space bugs, avoids essay false-clamps, and drops JP hallucinations", () => {
  // EN real bugs must NEVER be stripped as no-ops
  const realEnBugs = [
    { tag: "④ 逗号拼接", original: "is hard, it needs", fix: "is hard. It needs", reason_cn: "逗号不能连接两个独立句" },
    { tag: "⑤ its/it's 混用", original: "its a good idea", fix: "it's a good idea", reason_cn: "缺撇号" },
    { tag: "标点缺失", original: "however he", fix: "however, he", reason_cn: "副词后需加逗号" },
    { tag: "大小写错误", original: "i agree", fix: "I agree", reason_cn: "代词 I 须大写" },
    { tag: "拼写/空格", original: "alot", fix: "a lot", reason_cn: "应分开写" },
    { tag: "重复无修改", original: "the students is", fix: "the students is", reason_cn: "无改动" },
  ];
  const keptEn = filterValidBugs(realEnBugs, "en", "however he said its a good idea and i agree alot because it is hard, it needs work.");
  assert.equal(keptEn.length, 5);
  assert.deepEqual(keptEn.map((b) => b.tag), ["④ 逗号拼接", "⑤ its/it's 混用", "标点缺失", "大小写错误", "拼写/空格"]);

  // High-band essay with stylistic polish nits must NOT be clamped to 4.5/6.0
  const strongEmail = (
    "Dear Professor Miller, I am writing regarding our upcoming laboratory report due this Friday afternoon. "
    + "Our research team encountered an unexpected calibration issue with the optical sensor yesterday, which delayed our primary data collection process. "
    + "Would it be possible to submit the final analysis on Monday morning instead so that we can verify every experimental measurement carefully? "
    + "Additionally, I would appreciate the opportunity to stop by during your Friday office hours to share our preliminary graphs and confirm our formatting meets your expectations. "
    + "Thank you very much for your patience and continued guidance throughout this semester. Sincerely, Alex Chen."
  );
  const nitNormalized = normalizeGradeResult(
    {
      praise_cn: "Task fully completed with strong academic register.",
      is_zero_bug: false,
      toefl_score_band: "6.0/6.0",
      cefr_level: "C2",
      rubric_cn: "Excellent email.",
      bugs: [
        { tag: "词汇升级", original: "verify every", fix: "rigorously validate every", reason_cn: "表达可升级为更正式的学术词汇" },
        { tag: "Style", original: "stop by", fix: "drop by", reason_cn: "本身没错，可微调语气" },
        { tag: "Word Choice suggestion", original: "very much", fix: "sincerely", reason_cn: "可选润色建议" },
      ],
      corrected_en: strongEmail,
      lego_blocks: [],
      retest_cn: "",
    },
    "en",
    strongEmail,
    { isEssayMode: true, taskType: "write_email", wordCount: 99 }
  );
  assert.equal(nitNormalized.bugs.length, 0);
  assert.equal(nitNormalized.is_zero_bug, true);
  assert.equal(nitNormalized.band_6_num, 6.0);

  // 1 real major grammar bug in essay caps properly to <= 5.0
  const realBugEssay = normalizeGradeResult(
    {
      praise_cn: "Good structure.",
      is_zero_bug: false,
      toefl_score_band: "5.5/6.0",
      bugs: [{ tag: "① 主谓一致", original: "team were", fix: "team was", reason_cn: "主谓一致错误" }],
    },
    "en",
    strongEmail,
    { isEssayMode: true, taskType: "write_email", wordCount: 99 }
  );
  assert.equal(realBugEssay.band_6_num, 5.0);

  // JP filterValidBugs:
  // (i) all-hiragana draft + kanji-quoted real bug -> KEPT
  const jpHira = filterValidBugs(
    [{ tag: "助词误用", original: "図書館に", fix: "図書館で", reason_cn: "动作场所用で" }],
    "jp",
    "としょかんにほんをよみます。"
  );
  assert.equal(jpHira.length, 1);

  // (ii) mixed kanji+kana draft + kanji-quoted bug sharing kana suffix -> KEPT
  const jpMixed = filterValidBugs(
    [{ tag: "动词误用", original: "食べます", fix: "読みます", reason_cn: "看书用読みます" }],
    "jp",
    "図書館で本をたべます。"
  );
  assert.equal(jpMixed.length, 1);

  // (iii) kanji draft + hallucinated bug absent from draft -> DROPPED (passes cleanly)
  const jpHalluc = normalizeGradeResult(
    {
      praise_cn: "表达自然。",
      is_zero_bug: false,
      bugs: [{ tag: "助词误用", original: "駅で", fix: "駅に", reason_cn: "助词错误" }],
      corrected_jp: "郵便局で荷物が送れます。",
      corrected_kana: "ゆうびんきょくで にもつが おくれます。",
      casual_jp: "郵便局で荷物送れるよ。",
      phonetics_alerts: [],
      retest_cn: "在车站等朋友。",
    },
    "jp",
    "郵便局で荷物が送れます。"
  );
  assert.equal(jpHalluc.bugs.length, 0);
  assert.equal(jpHalluc.is_zero_bug, true);
  assert.equal(jpHalluc.retest_cn, "");
});

test("grade.js supports optional japanese_level (N4/N3) while keeping N5 Week 1-4 backward-compatible", async () => {
  const origFetch = globalThis.fetch;
  let capturedPrompt = "";
  try {
    globalThis.fetch = async (_url, init) => {
      const payload = JSON.parse(String(init?.body || "{}"));
      capturedPrompt = payload?.messages?.[1]?.content || "";
      return new Response(
        JSON.stringify({
          choices: [
            {
              message: {
                content: JSON.stringify({
                  praise_cn: "自然。",
                  is_zero_bug: true,
                  bugs: [],
                  corrected_jp: "友達に手伝ってもらいました。",
                  corrected_kana: "ともだちに てつだって もらいました。",
                  casual_jp: "友達に手伝ってもらった。",
                  phonetics_alerts: [],
                  retest_cn: "",
                }),
              },
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };
    const rN4 = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-k" },
      request: new Request("https://demo.example/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "jp",
          prompt_cn: "朋友帮了我的忙。",
          user_draft: "友達に手伝ってもらいました。",
          japanese_level: "N4",
          japanese_week: 4,
        }),
      }),
    });
    assert.equal(rN4.status, 200);
    assert.match(capturedPrompt, /JLPT N4/);

    const rN3 = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-k" },
      request: new Request("https://demo.example/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "jp",
          prompt_cn: "多亏了你的建议。",
          user_draft: "あなたのアドバイスのおかげです。",
          japanese_level: "N3",
        }),
      }),
    });
    assert.equal(rN3.status, 200);
    assert.match(capturedPrompt, /JLPT N3/);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("filterValidBugs handles negated reason, mixed grammar+tip tags, and Word Choice stylistic tag", () => {
  // 1) Negated reason ("本身没错") must NOT trigger HARD_ERROR_TAG_RE and leak a stylistic nit
  const negatedPolish = filterValidBugs(
    [
      {
        tag: "词汇提升",
        original: "help",
        fix: "facilitate",
        reason_cn: "本身没错，可以升级为更地道的表达",
      },
      {
        tag: "词汇提升",
        original: "show",
        fix: "demonstrate",
        reason_cn: "本身没错，可升级为更学术的动词",
      },
    ],
    "en",
    "This helps show our point."
  );
  assert.deepEqual(negatedPolish, []);

  // 2) Mixed tag containing a real grammar category + "(提示)" must KEEP real error
  const mixedEn = filterValidBugs(
    [
      {
        tag: "主谓一致（提示）",
        original: "students has",
        fix: "students have",
        reason_cn: "复数主语配复数谓语",
      },
    ],
    "en",
    "The students has finished."
  );
  assert.equal(mixedEn.length, 1);

  const mixedJp = filterValidBugs(
    [
      {
        tag: "助词（提示）",
        original: "図書館に",
        fix: "図書館で",
        reason_cn: "动作发生的场所用で",
      },
    ],
    "jp",
    "図書館に本を読みます。"
  );
  assert.equal(mixedJp.length, 1);

  // 3) "Word Choice" stylistic nit must NOT falsely clamp a strong 5.5/6.0 or 6.0/6.0 essay to 4.5
  const strongEssay = (
    "I strongly support maintaining campus computer laboratories with extended evening access throughout the examination period. " +
    "While many undergraduates own personal laptops, specialized engineering software, dual-monitor workstations, and reliable high-speed printers remain essential for collaborative research assignments. " +
    "Furthermore, students residing in crowded dormitories benefit tremendously from dedicated quiet environments that minimize distractions and foster academic focus. " +
    "Although operating expenses increase modestly during peak weeks, allocating modest funding to extend laboratory hours directly enhances student performance and equitable access to institutional resources. " +
    "Ultimately, preserving accessible shared workspaces ensures that every learner regardless of household background can complete complex technical deliverables reliably on schedule."
  );
  const wcRes = normalizeGradeResult(
    {
      toefl_score_band: "5.5/6.0",
      cefr_level: "C1",
      is_zero_bug: false,
      bugs: [
        {
          tag: "Word Choice",
          original: "help",
          fix: "facilitate",
          reason_cn: "此处动词偏日常语境，学术讨论中改用 facilitate 更恰当",
        },
        {
          tag: "Word choice",
          original: "modestly",
          fix: "slightly",
          reason_cn: "用词微调",
        },
      ],
      corrected_en: strongEssay,
    },
    "en",
    strongEssay,
    { isEssayMode: true, taskType: "academic_discussion", wordCount: 105 }
  );
  assert.equal(wcRes.bugs.length, 0);
  assert.equal(wcRes.is_zero_bug, true);
  assert.equal(wcRes.band_6_num, 5.5);
});

test("pronunciation.js surfaces gemini_error in 422 when Tier 2 fails and no transcript exists", async () => {
  const origFetch = globalThis.fetch;
  const origErr = console.error;
  const logged = [];
  try {
    console.error = (...args) => logged.push(args.join(" "));
    globalThis.fetch = async () => new Response("upstream boom", { status: 500 });
    const form = new FormData();
    form.append("audio", new Blob([makeMinimalWav(64)], { type: "audio/wav" }), "test.wav");
    form.append("mode", "scripted");
    form.append("reference_text", "Please submit the report tomorrow.");
    const resp = await pronunciationPost({
      env: { GEMINI_API_KEY: "dummy-gemini-key" },
      request: new Request("https://demo.example/api/pronunciation", {
        method: "POST",
        body: form,
      }),
    });
    assert.equal(resp.status, 422);
    const body = await resp.json();
    assert.equal(body.error, "transcript_required");
    assert.ok(String(body.gemini_error || "").includes("gemini_audio_failed:"));
    assert.ok(logged.some((line) => line.includes("gemini_audio_failed")));
  } finally {
    globalThis.fetch = origFetch;
    console.error = origErr;
  }
});

test("grade.js enforces same-skeleton retest, rejects coffee/library clichés, and normalizes JP Shinjitai", async () => {
  // 1. Shinjitai converter fixes SC-only compounds/chars while preserving legitimate JP kanji
  assert.equal(normalizeJpShinjitai("美术馆的展览"), "美術館の展覧".replace("の", "的"));
  assert.equal(normalizeJpShinjitai("每周决定在图书馆看书和换乘电车"), "毎週決定在図書館看書和乗換電車");
  assert.equal(normalizeJpShinjitai("机の上に写真と映画の展示があります。"), "机の上に写真と映画の展示があります。");
  assert.equal(normalizeJpShinjitai("美術館の周辺で展示を見ました。"), "美術館の周辺で展示を見ました。");

  // Chinese fields in normalizeGradeResult must NOT be converted to Japanese Shinjitai
  const jpNorm = normalizeGradeResult({
    praise_cn: "你写对了美术馆和每周。",
    is_zero_bug: false,
    bugs: [{ tag: "助词", original: "电车に", fix: "电车で", reason_cn: "换乘地点用で（注意电车写法）" }],
    corrected_jp: "私は每周美术馆で展览を見ます。",
    corrected_kana: "わたしは まいしゅう びじゅつかんで てんらんを みます。",
    casual_jp: "每周美术馆で展览を見る。",
    phonetics_alerts: [{ word: "图书馆", kind: "长音", tip_cn: "图书馆注意长音" }],
    retest_skeleton_cn: "频率时间 + 和[人]一起 + 决定 + [时间+宾语]",
    retest_cn: "我每周六和姐姐一起决定下月的旅行。",
  }, "jp", "私は电车に乗ります。");
  assert.equal(jpNorm.corrected_jp, "私は毎週美術館で展覧を見ます。");
  assert.equal(jpNorm.casual_jp, "毎週美術館で展覧を見る。");
  assert.equal(jpNorm.bugs[0].original, "电车に");
  assert.equal(jpNorm.bugs[0].fix, "電車で");
  assert.equal(jpNorm.bugs[0].reason_cn, "换乘地点用で（注意电车写法）");
  assert.equal(jpNorm.praise_cn, "你写对了美术馆和每周。");
  assert.equal(jpNorm.phonetics_alerts[0].word, "図書館");
  assert.equal(jpNorm.retest_skeleton_cn, "频率时间 + 和[人]一起 + 决定 + [时间+宾语]");

  // 2. Cliché detector flags lazy boilerplate sentences on unrelated complex prompts
  assert.equal(isUnrelatedClicheRetest("我每周日和店长一起决定下周的排班。", "我每天早上喝咖啡。"), true);
  assert.equal(isUnrelatedClicheRetest("我每天早上八点在中央站换电车。", "我每天在图书馆学日语。"), true);
  assert.equal(isUnrelatedClicheRetest("我每周日和店长一起决定下周的排班。", "我每周五和同学一起商量下周的报告。"), false);
  assert.equal(isUnrelatedClicheRetest("我早上喝咖啡。", "我晚上喝咖啡。"), false);
  assert.equal(isDuplicateRetest("我每周日和店长一起决定下周的排班。", "我每周日和店长一起决定下周的排班"), true);

  // 3. onRequestPost prompt has zero coffee/library cliché suggestions & retries cliché retest output
  const capturedPrompts = [];
  const origFetch = globalThis.fetch;
  let callCount = 0;
  globalThis.fetch = async (_url, init) => {
    const reqJson = JSON.parse(init.body);
    capturedPrompts.push(reqJson.messages.map((m) => m.content).join("\n"));
    callCount += 1;
    const payload = callCount === 1
      ? {
          praise_cn: "词汇不错。",
          is_zero_bug: false,
          bugs: [{ tag: "① 助词", original: "店長に", fix: "店長と", reason_cn: "和某人一起用と" }],
          corrected_jp: "毎週日曜日に店長と一緒に来週のシフトを決めます。",
          corrected_kana: "まいしゅう にちようびに てんちょうと いっしょに らいしゅうの しふとを きめます。",
          casual_jp: "毎週日曜日に店長とシフトを決める。",
          phonetics_alerts: [],
          retest_skeleton_cn: "频率时间 + 和[人]一起 + 决定 + 宾语",
          retest_cn: "我每天早上喝咖啡。",
        }
      : {
          praise_cn: "ok",
          is_zero_bug: false,
          bugs: [{ tag: "① 助词", original: "店長に", fix: "店長と", reason_cn: "和某人一起用と" }],
          corrected_jp: "毎週日曜日に店長と一緒に来週のシフトを決めます。",
          corrected_kana: "まいしゅう にちようびに てんちょうと いっしょに らいしゅうの しふとを きめます。",
          casual_jp: "毎週日曜日に店長とシフトを決める。",
          phonetics_alerts: [],
          retest_skeleton_cn: "频率时间 + 和[人]一起 + 动词 + [时间+宾语]",
          retest_cn: "我每周六和姐姐一起准备下周的便当。",
        };
    return new Response(
      JSON.stringify({ choices: [{ message: { content: JSON.stringify(payload) } }] }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };
  try {
    const resp = await gradePost({
      env: { DEEPSEEK_API_KEY: "ds-test" },
      request: new Request("https://example.test/api/grade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "jp",
          prompt_cn: "我每周日和店长一起决定下周的排班。",
          user_draft: "毎週日曜日に店長に一緒に来週のシフトを決めます。",
          reference: "毎週日曜日に店長と一緒に来週のシフトを決めます。",
          japanese_week: 1,
        }),
      }),
    });
    assert.equal(resp.status, 200);
    const data = await resp.json();
    assert.equal(callCount, 2);
    assert.equal(data.result.retest_cn, "我每周六和姐姐一起准备下周的便当。");
    assert.equal(data.result.retest_skeleton_cn, "频率时间 + 和[人]一起 + 动词 + [时间+宾语]");
    assert.ok(capturedPrompts[0].includes("同骨架换词"));
    assert.ok(capturedPrompts[0].includes("retest_skeleton_cn"));
    assert.ok(capturedPrompts[0].includes("严禁混入中国简体汉字"));
    assert.ok(!capturedPrompts[0].includes("如学校、书、咖啡、老师、图书馆"));
    assert.ok(capturedPrompts[1].includes("与原句结构无关的敷衍模板句"));
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("pronunciation.js jp_shadowing mode: Gemini native audio diagnosis, security checks, and graceful fallback", async () => {
  // Deterministic Japanese text similarity helper
  const exact = scoreJpShadowingText("図書館で勉強します。", "図書館で勉強します");
  assert.equal(exact.accuracy, 100);
  const partial = scoreJpShadowingText("きってをください", "きてください");
  assert.ok(partial.accuracy > 50 && partial.accuracy < 100);

  // 1) Missing keys -> 503
  const f503 = new FormData();
  f503.append("audio", new Blob([makeMinimalWav(64)], { type: "audio/wav" }), "jp.wav");
  f503.append("mode", "jp_shadowing");
  f503.append("reference_text", "切手をください。");
  const r503 = await pronunciationPost({
    env: {},
    request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: f503 }),
  });
  assert.equal(r503.status, 503);

  // 2) Missing reference_text -> 400
  const f400 = new FormData();
  f400.append("audio", new Blob([makeMinimalWav(64)], { type: "audio/wav" }), "jp.wav");
  f400.append("mode", "jp_shadowing");
  const r400 = await pronunciationPost({
    env: { GEMINI_API_KEY: "gem-test-key" },
    request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: f400 }),
  });
  assert.equal(r400.status, 400);
  assert.equal((await r400.json()).error, "missing_reference");

  // 3) Over 2 MB audio -> 413
  const bigWav = makeMinimalWav(2 * 1024 * 1024 + 64);
  const f413 = new FormData();
  f413.append("audio", new Blob([bigWav], { type: "audio/wav" }), "big.wav");
  f413.append("mode", "jp_shadowing");
  f413.append("reference_text", "おはようございます。");
  const r413 = await pronunciationPost({
    env: { GEMINI_API_KEY: "gem-test-key" },
    request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: f413 }),
  });
  assert.equal(r413.status, 413);
  assert.equal((await r413.json()).error, "audio_too_large");

  // 4) Tier 2 Gemini native audio takes priority and skips Azure en-US even when AZURE_SPEECH_KEY is set
  const origFetch = globalThis.fetch;
  try {
    let seenUrl = "";
    let seenPrompt = "";
    globalThis.fetch = async (url, init) => {
      seenUrl = String(url);
      const parsedBody = JSON.parse(String(init.body));
      seenPrompt = parsedBody.contents[0].parts[0].text;
      assert.equal(parsedBody.contents[0].parts[1].inlineData.mimeType, "audio/wav");
      return new Response(
        JSON.stringify({
          candidates: [{
            content: {
              parts: [{
                text: JSON.stringify({
                  recognizedText: "きてをください",
                  recognizedKana: "きてをください",
                  scores: { accuracy: 74, fluency: 78, completeness: 90, pronunciation: 76 },
                  delivery_tip_cn: "「切手（きって）」需要保留一拍促音停顿。",
                  jp_phonetics_feedback: {
                    long_vowel_cn: "表现稳定",
                    sokuon_cn: "促音停顿偏短，听起来像「きて」。",
                    dakuten_cn: "表现稳定",
                    pitch_cn: "句尾略微上扬，陈述句可平稳收束。",
                    clarity_cn: "整体吐字清晰。",
                    issues: [
                      {
                        category: "促音",
                        target: "きって",
                        heard: "きて",
                        tip_cn: "在「き」和「て」之间闭塞停顿约 1 拍。",
                      },
                    ],
                  },
                }),
              }],
            },
          }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };
    const fOk = new FormData();
    fOk.append("audio", new Blob([makeMinimalWav(128)], { type: "audio/wav" }), "jp.wav");
    fOk.append("mode", "jp_shadowing");
    fOk.append("reference_text", "切手をください。");
    fOk.append("reference_kana", "きってをください。");
    const rOk = await pronunciationPost({
      env: {
        GEMINI_API_KEY: "gem-test-key",
        AZURE_SPEECH_KEY: "az-unused-for-jp",
        AZURE_SPEECH_REGION: "eastasia",
      },
      request: new Request("https://demo.example/api/pronunciation", { method: "POST", body: fOk }),
    });
    assert.equal(rOk.status, 200);
    assert.ok(seenUrl.includes("generativelanguage.googleapis.com"));
    assert.ok(!seenUrl.includes("microsoft.com"));
    assert.ok(seenPrompt.includes("きってをください。"));
    const bodyOk = await rOk.json();
    assert.equal(bodyOk.ok, true);
    assert.equal(bodyOk.mode, "jp_shadowing");
    assert.equal(bodyOk.provider, "gemini_audio");
    assert.equal(bodyOk.recognizedKana, "きてをください");
    assert.equal(bodyOk.jp_phonetics_feedback.issues.length, 1);
    assert.equal(bodyOk.jp_phonetics_feedback.issues[0].category, "促音");

    // 5) Restricted colo HKG without transcript -> 422 graceful downgrade message
    const hkgReq = new Request("https://demo.example/api/pronunciation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "jp_shadowing",
        reference_text: "切手をください。",
        audio: btoa(String.fromCharCode(...makeMinimalWav(64))),
      }),
    });
    Object.defineProperty(hkgReq, "cf", { value: { colo: "HKG" } });
    const rHkg = await pronunciationPost({
      env: { GEMINI_API_KEY: "gem-test-key" },
      request: hkgReq,
    });
    assert.equal(rHkg.status, 422);
    const bHkg = await rHkg.json();
    assert.equal(bHkg.error, "transcript_required");
    assert.ok(bHkg.message.includes("纯本地录音回听"));

    // 6) Restricted colo HKG WITH client_transcript -> 200 deterministic text-only fallback
    const hkgTxReq = new Request("https://demo.example/api/pronunciation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: "jp_shadowing",
        reference_text: "図書館で勉強します。",
        client_transcript: "図書館で勉強します",
        transcript_only: true,
      }),
    });
    Object.defineProperty(hkgTxReq, "cf", { value: { colo: "HKG" } });
    const rHkgTx = await pronunciationPost({
      env: { GEMINI_API_KEY: "gem-test-key" },
      request: hkgTxReq,
    });
    assert.equal(rHkgTx.status, 200);
    const bHkgTx = await rHkgTx.json();
    assert.equal(bHkgTx.provider, "browser_asr_diff");
    assert.equal(bHkgTx.scores.accuracy, 100);
    assert.ok(bHkgTx.delivery_tip_cn.includes("未评原声长音/促音/浊音/语调细节"));
  } finally {
    globalThis.fetch = origFetch;
  }
});
