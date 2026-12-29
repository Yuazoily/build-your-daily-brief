import {
  checkSiteAccessToken,
  isAllowedOrigin,
  jsonResponse,
  readJsonWithLimit,
  utf8ToBase64,
} from "../_lib/security.js";
import {
  DEEPSEEK_ENDPOINT,
  DEEPSEEK_MODEL,
  extractGeminiJson,
  GEMINI_ENDPOINT,
  GEMINI_RESTRICTED_COLOS,
  stripJsonFences,
} from "../_lib/ai_common.js";

const MAX_AUDIO_BYTES = 2 * 1024 * 1024; // 2 MB (~60s of 16kHz 16-bit mono PCM WAV)
const MAX_JSON_AUDIO_BODY_BYTES = Math.ceil(MAX_AUDIO_BYTES * 1.45) + 8192;
const MAX_REFERENCE_CHARS = 600;
const MAX_QUESTION_CHARS = 600;
const MAX_TRANSCRIPT_CHARS = 2500;
const AZURE_TIMEOUT_MS = 15000;
const AI_TIMEOUT_MS = 25000;
const REGION_RE = /^[a-z0-9-]+$/i;
const WHITESPACE_RE = /\s/;
const ALL_WHITESPACE_RE = /\s+/g;
const DATA_AUDIO_PREFIX_RE = /^data:audio\/[^;]+;base64,/i;
const GEMINI_AUDIO_MODELS = ["gemini-4-hydrogen", "gemini-3.8-flash"];

function audioTooLargeResponse() {
  return jsonResponse(
    {
      ok: false,
      error: "audio_too_large",
      message: "音频体积超出 2MB 上限（请控制在 60 秒以内）。",
    },
    413
  );
}

function isWavBytes(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length < 44) return false;
  const riff =
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46;
  const wave =
    bytes[8] === 0x57 &&
    bytes[9] === 0x41 &&
    bytes[10] === 0x56 &&
    bytes[11] === 0x45;
  return riff && wave;
}

function base64ToUint8Array(b64) {
  let cleaned = String(b64 || "");
  if (cleaned.startsWith("data:")) {
    cleaned = cleaned.replace(DATA_AUDIO_PREFIX_RE, "");
  }
  if (WHITESPACE_RE.test(cleaned)) {
    cleaned = cleaned.replace(ALL_WHITESPACE_RE, "");
  }
  if (!cleaned) return new Uint8Array(0);
  if (Math.floor((cleaned.length * 3) / 4) > MAX_AUDIO_BYTES + 4) {
    const err = new Error("audio_too_large");
    err.code = "audio_too_large";
    throw err;
  }
  const binary = atob(cleaned);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export function bytesToBase64(bytes) {
  const parts = [];
  const chunkSize = 0x2000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize);
    parts.push(String.fromCharCode(...slice));
  }
  return btoa(parts.join(""));
}

function roundScore(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return 0;
  return Math.max(0, Math.min(100, Math.round(n)));
}

export function scoreToToeflBand6(score100) {
  const s = Number(score100);
  if (!Number.isFinite(s) || s <= 0) return 1.0;
  const clamped = Math.max(0, Math.min(100, s));
  const raw = 1.0 + (clamped / 100) * 5.0;
  return Math.round(raw * 2) / 2;
}

function normalizeToken(word) {
  return String(word || "")
    .toLowerCase()
    .replace(/^[^a-z0-9']+|[^a-z0-9']+$/g, "");
}

function levenshtein(a, b) {
  if (a === b) return 0;
  if (!a.length) return b.length;
  if (!b.length) return a.length;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i += 1) {
    const cur = [i];
    for (let j = 1; j <= b.length; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
    }
    prev = cur;
  }
  return prev[b.length];
}

/**
 * Deterministic weighted Needleman-Wunsch / Wagner-Fischer word alignment for scripted
 * Listen & Repeat when no acoustic phoneme API is active.
 */
export function alignScriptedWords(referenceText, recognizedText) {
  const refRaw = String(referenceText || "").trim().split(/\s+/).filter(Boolean);
  const hypRaw = String(recognizedText || "").trim().split(/\s+/).filter(Boolean);
  const ref = refRaw.map((w) => ({ raw: w, norm: normalizeToken(w) })).filter((w) => w.norm);
  const hyp = hypRaw.map((w) => ({ raw: w, norm: normalizeToken(w) })).filter((w) => w.norm);
  const m = ref.length;
  const n = hyp.length;
  if (!m) {
    return {
      words: [],
      scores: { accuracy: 0, fluency: 0, completeness: 0, pronunciation: 0 },
    };
  }

  // Substitution cost: 0 exact, <1.0 similar (preferred over omit+insert=2.0), Infinity unrelated
  const subInfo = Array.from({ length: m }, (_, i) =>
    Array.from({ length: n }, (_, j) => {
      const a = ref[i].norm;
      const b = hyp[j].norm;
      if (a === b) return { cost: 0, dist: 0, maxLen: a.length, kind: "exact" };
      const maxLen = Math.max(a.length, b.length);
      if (maxLen >= 3) {
        const dist = levenshtein(a, b);
        if (dist <= Math.ceil(maxLen * 0.4)) {
          return { cost: 0.4 + 0.6 * (dist / maxLen), dist, maxLen, kind: "similar" };
        }
      }
      return { cost: Infinity, dist: Infinity, maxLen, kind: "none" };
    })
  );

  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i -= 1) dp[i][n] = m - i;
  for (let j = n - 1; j >= 0; j -= 1) dp[m][j] = n - j;

  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      const info = subInfo[i][j];
      const subTotal = info.cost < Infinity ? info.cost + dp[i + 1][j + 1] : Infinity;
      const omitTotal = 1.0 + dp[i + 1][j];
      const insTotal = 1.0 + dp[i][j + 1];
      dp[i][j] = Math.min(subTotal, omitTotal, insTotal);
    }
  }

  const EPS = 1e-9;
  const words = [];
  let i = 0;
  let j = 0;
  let matched = 0;
  while (i < m && j < n) {
    const info = subInfo[i][j];
    const subTotal = info.cost < Infinity ? info.cost + dp[i + 1][j + 1] : Infinity;
    const omitTotal = 1.0 + dp[i + 1][j];
    const insTotal = 1.0 + dp[i][j + 1];
    if (info.kind !== "none" && subTotal <= dp[i][j] + EPS) {
      if (info.kind === "exact") {
        words.push({ word: ref[i].raw, accuracy: 96, errorType: "None" });
        matched += 1;
      } else {
        words.push({
          word: ref[i].raw,
          accuracy: Math.max(35, Math.round((1 - info.dist / info.maxLen) * 85)),
          errorType: "Mispronunciation",
        });
      }
      i += 1;
      j += 1;
    } else if (omitTotal <= insTotal + EPS) {
      words.push({ word: ref[i].raw, accuracy: 0, errorType: "Omission" });
      i += 1;
    } else {
      words.push({ word: hyp[j].raw, accuracy: 0, errorType: "Insertion" });
      j += 1;
    }
  }
  while (i < m) {
    words.push({ word: ref[i].raw, accuracy: 0, errorType: "Omission" });
    i += 1;
  }
  while (j < n) {
    words.push({ word: hyp[j].raw, accuracy: 0, errorType: "Insertion" });
    j += 1;
  }

  const completeness = roundScore((matched / m) * 100);
  const inserts = words.filter((w) => w.errorType === "Insertion").length;
  const misprons = words.filter((w) => w.errorType === "Mispronunciation").length;
  const accuracy = roundScore(((matched + misprons * 0.4) / Math.max(m, m + inserts * 0.5)) * 100);
  const fluency = roundScore(Math.max(0, Math.min(100, completeness * 0.65 + accuracy * 0.35)));
  const pronunciation = roundScore(accuracy * 0.5 + completeness * 0.3 + fluency * 0.2);
  return {
    words,
    scores: { accuracy, fluency, completeness, pronunciation },
  };
}

export function normalizeAzurePronunciationResponse(payload, mode = "scripted") {
  const nbest = Array.isArray(payload?.NBest) && payload.NBest.length > 0 ? payload.NBest[0] : null;
  const pa = nbest?.PronunciationAssessment || nbest || {};
  const recognizedText = String(nbest?.Display || payload?.DisplayText || "").trim();
  const rawWords = Array.isArray(nbest?.Words) ? nbest.Words : [];
  const words = [];
  for (const w of rawWords) {
    if (!w || typeof w !== "object") continue;
    const word = String(w.Word || "").trim();
    if (!word) continue;
    const wpa = w.PronunciationAssessment || w;
    words.push({
      word,
      accuracy: roundScore(wpa.AccuracyScore),
      errorType: String(wpa.ErrorType || "None").trim() || "None",
    });
  }

  return {
    ok: true,
    mode: mode === "interview" ? "interview" : "scripted",
    recognizedText,
    scores: {
      accuracy: roundScore(pa.AccuracyScore),
      fluency: roundScore(pa.FluencyScore),
      completeness: roundScore(pa.CompletenessScore),
      pronunciation: roundScore(pa.PronScore),
    },
    words,
  };
}

function normalizeInterviewFeedback(raw) {
  const obj = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const bugs = Array.isArray(obj.bugs)
    ? obj.bugs
        .filter((b) => b && typeof b === "object")
        .map((b) => ({
          tag: String(b.tag || "语法/表达"),
          original: String(b.original || ""),
          fix: String(b.fix || ""),
          reason_cn: String(b.reason_cn || ""),
        }))
        .slice(0, 6)
    : [];
  const upgradedPhrases = Array.isArray(obj.upgraded_phrases)
    ? obj.upgraded_phrases.map((x) => String(x || "").trim()).filter(Boolean).slice(0, 5)
    : [];
  return {
    delivery_cn: String(obj.delivery_cn || "").trim(),
    language_cn: String(obj.language_cn || "").trim(),
    topic_cn: String(obj.topic_cn || "").trim(),
    bugs,
    model_answer_en: String(obj.model_answer_en || "").trim(),
    upgraded_phrases: upgradedPhrases,
  };
}

function normalizeToeflBand(val, fallbackScore100) {
  const n = Number(val);
  if (Number.isFinite(n) && n >= 1.0 && n <= 6.0) {
    return Math.round(n * 2) / 2;
  }
  return scoreToToeflBand6(fallbackScore100);
}

async function callGeminiMultimodal({ apiKey, promptText, audioBytes, timeoutMs }) {
  const b64Audio = bytesToBase64(audioBytes);
  let lastErr = "Gemini 听音评测失败";
  for (const model of GEMINI_AUDIO_MODELS) {
    const url = GEMINI_ENDPOINT.replace("{model}", model).replace("{apiKey}", encodeURIComponent(apiKey));
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contents: [
            {
              parts: [
                { text: promptText },
                { inlineData: { mimeType: "audio/wav", data: b64Audio } },
              ],
            },
          ],
          generationConfig: {
            temperature: 0.2,
            responseMimeType: "application/json",
            thinkingConfig: { thinkingLevel: "low" },
          },
        }),
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (!resp.ok) {
        const errText = await resp.text().catch(() => "");
        lastErr = `${model} HTTP ${resp.status}${errText ? ": " + errText.slice(0, 100) : ""}`;
        if (/location is not supported/i.test(errText)) {
          const geoErr = new Error(lastErr);
          geoErr.code = "geo_blocked";
          throw geoErr;
        }
        continue;
      }
      const rawJson = await resp.json();
      return { model, data: extractGeminiJson(rawJson) };
    } catch (err) {
      if (err?.code === "geo_blocked") throw err;
      lastErr = `${model}: ${err?.message || "网络超时"}`;
    }
  }
  throw new Error(lastErr);
}

async function callTextCoach({ env, colo, promptText, timeoutMs }) {
  const deepseekKey = String(env.DEEPSEEK_API_KEY || "").trim();
  const geminiKey = String(env.GEMINI_API_KEY || "").trim();
  const canUseGemini = Boolean(geminiKey) && !GEMINI_RESTRICTED_COLOS.has(colo);

  if (deepseekKey) {
    try {
      const resp = await fetch(DEEPSEEK_ENDPOINT, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${deepseekKey}`,
        },
        body: JSON.stringify({
          model: DEEPSEEK_MODEL,
          temperature: 0.2,
          response_format: { type: "json_object" },
          messages: [
            {
              role: "system",
              content: "你是 2026 TOEFL iBT 口语评分教练，只返回合法 JSON 对象，禁止 Markdown。",
            },
            { role: "user", content: promptText },
          ],
        }),
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (resp.ok) {
        const rawJson = await resp.json();
        const content = String(rawJson?.choices?.[0]?.message?.content || "").trim();
        if (content) {
          return { provider: "deepseek", model: DEEPSEEK_MODEL, data: JSON.parse(stripJsonFences(content)) };
        }
      }
    } catch (err) {
      console.error("deepseek_text_coach_failed", String(err?.message || err || "unknown").slice(0, 120));
    }
  }

  if (canUseGemini) {
    const url = GEMINI_ENDPOINT.replace("{model}", GEMINI_AUDIO_MODELS[0]).replace(
      "{apiKey}",
      encodeURIComponent(geminiKey)
    );
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        contents: [{ parts: [{ text: promptText }] }],
        generationConfig: {
          temperature: 0.2,
          responseMimeType: "application/json",
          thinkingConfig: { thinkingLevel: "low" },
        },
      }),
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (resp.ok) {
      const rawJson = await resp.json();
      return { provider: "gemini_text", model: GEMINI_AUDIO_MODELS[0], data: extractGeminiJson(rawJson) };
    }
  }
  throw new Error("口语内容批改服务暂时不可用");
}

function normalizeJpPhoneticsFeedback(raw) {
  const obj = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const issues = Array.isArray(obj.issues)
    ? obj.issues
        .filter((item) => item && typeof item === "object")
        .map((item) => ({
          category: String(item.category || "发音").trim().slice(0, 24),
          target: String(item.target || "").trim().slice(0, 80),
          heard: String(item.heard || "").trim().slice(0, 80),
          tip_cn: String(item.tip_cn || "").trim().slice(0, 220),
        }))
        .filter((item) => item.target || item.tip_cn)
        .slice(0, 6)
    : [];
  return {
    long_vowel_cn: String(obj.long_vowel_cn || "").trim(),
    sokuon_cn: String(obj.sokuon_cn || "").trim(),
    dakuten_cn: String(obj.dakuten_cn || "").trim(),
    pitch_cn: String(obj.pitch_cn || "").trim(),
    clarity_cn: String(obj.clarity_cn || "").trim(),
    issues,
  };
}

function normalizeJpMatchText(str) {
  return String(str || "")
    .trim()
    .replace(/[\s\u3000、。！？,.!?;:「」『』（）()・ー〜~]+/g, "");
}

export function scoreJpShadowingText(referenceText, recognizedText) {
  const ref = normalizeJpMatchText(referenceText);
  const hyp = normalizeJpMatchText(recognizedText);
  if (!ref || !hyp) {
    return { accuracy: 0, fluency: 0, completeness: 0, pronunciation: 0 };
  }
  const dist = levenshtein(ref, hyp);
  const maxLen = Math.max(ref.length, hyp.length);
  const sim = Math.max(0, 1 - dist / maxLen);
  const completeness = roundScore(Math.min(1, hyp.length / ref.length) * sim * 100);
  const accuracy = roundScore(sim * 100);
  const fluency = roundScore(completeness * 0.5 + accuracy * 0.5);
  const pronunciation = roundScore(accuracy * 0.6 + completeness * 0.4);
  return { accuracy, fluency, completeness, pronunciation };
}

function buildGeminiJpShadowingPrompt(referenceText, referenceKana) {
  return [
    "You are an encouraging, accurate Japanese phonetics and shadowing coach for a Japanese learner.",
    `Reference Japanese sentence: "${referenceText}"`,
    referenceKana ? `Reference kana reading: "${referenceKana}"` : "",
    "Listen closely to the learner's audio recording and diagnose mora-level Japanese pronunciation issues, paying special attention to:",
    "1. 長音 (long vowels vs short vowels, e.g. おばあさん vs おばさん, こうこう vs ここ)",
    "2. 促音 (geminate / small っ stop-beat timing, e.g. きって vs きて)",
    "3. 濁音・半濁音 (voiced vs unvoiced vs p-sounds, e.g. か/が, た/だ, ば/ぱ)",
    "4. イントネーション・アクセント (pitch accent & sentence-final intonation)",
    "5. 明瞭度 (clarity, speaking rhythm, pauses, and completeness)",
    "Return ONLY valid JSON with:",
    '- "recognizedText": faithful verbatim Japanese transcription of what the speaker actually said',
    '- "recognizedKana": hiragana/katakana reading of what the speaker actually said',
    '- "scores": { "accuracy": 0-100, "fluency": 0-100, "completeness": 0-100, "pronunciation": 0-100 }',
    '- "delivery_tip_cn": 1-2 concise Chinese sentences summarizing the single highest-impact fix',
    '- "jp_phonetics_feedback": {',
    '    "long_vowel_cn": string (brief Chinese note on long vowel length; say "表现稳定" if no issue),',
    '    "sokuon_cn": string (brief Chinese note on small っ timing; say "表现稳定" or "本句无促音重点" if none),',
    '    "dakuten_cn": string (brief Chinese note on voiced/unvoiced/p-sounds),',
    '    "pitch_cn": string (brief Chinese note on pitch accent & intonation),',
    '    "clarity_cn": string (brief Chinese note on clarity, mora rhythm, and pauses),',
    '    "issues": array of up to 6 { "category": "长音"|"促音"|"浊音"|"语调"|"清晰度"|"漏读/错读", "target": string, "heard": string, "tip_cn": string }',
    "  }",
  ]
    .filter(Boolean)
    .join("\n");
}

function buildGeminiScriptedPrompt(referenceText) {
  return [
    "You are an expert 2026 TOEFL iBT Listen & Repeat pronunciation assessor.",
    `Reference sentence: "${referenceText}"`,
    "Listen carefully to the user's audio recording and evaluate pronunciation accuracy, fluency, completeness, word stress, and omitted/mispronounced/inserted words.",
    "Return ONLY valid JSON with:",
    '- "recognizedText": verbatim transcription of what the speaker actually said',
    '- "scores": { "accuracy": 0-100, "fluency": 0-100, "completeness": 0-100, "pronunciation": 0-100 }',
    '- "toefl_band": number 1.0 to 6.0 (0.5 steps)',
    '- "words": array for each word in reference (plus any extra inserted word): { "word": string, "accuracy": 0-100, "errorType": "None" | "Omission" | "Insertion" | "Mispronunciation" }',
    '- "delivery_tip_cn": 1 concise Chinese tip focusing on specific weak phonemes, linking, or pauses.',
  ].join("\n");
}

function buildGeminiInterviewPrompt(questionEn) {
  return [
    "You are an official 2026 TOEFL iBT Speaking ('Take an Interview', 45s unprepped) examiner and coach for an academic English learner aiming for a high TOEFL score.",
    questionEn ? `Interviewer question: "${questionEn}"` : "No question text supplied; evaluate based on the user's response.",
    "Listen carefully to the user's audio recording (delivery, intonation, pauses, pronunciation, grammar, vocabulary, and relevance).",
    "Return ONLY valid JSON with:",
    '- "recognizedText": faithful verbatim transcription of what the speaker said',
    '- "scores": { "accuracy": 0-100, "fluency": 0-100, "completeness": 0-100, "pronunciation": 0-100 }',
    '- "toefl_band": number 1.0 to 6.0 (0.5 steps, strict 2026 ETS standard)',
    '- "delivery_tip_cn": 1 concise Chinese tip on pronunciation/pacing/intonation.',
    '- "interview_feedback": {',
    '    "delivery_cn": string (1-2 sentences on fluency/filler words/rhythm),',
    '    "language_cn": string (1-2 sentences on grammar/vocab),',
    '    "topic_cn": string (1-2 sentences on relevance & concrete detail),',
    '    "bugs": array of up to 4 { "tag": string, "original": string, "fix": string, "reason_cn": string },',
    '    "model_answer_en": string (natural 45-second ~85-105 word Band 5.5 model answer keeping the speaker\'s core idea),',
    '    "upgraded_phrases": array of 3 concise reusable speaking phrases',
    "  }",
  ].join("\n");
}

function buildTextInterviewPrompt(questionEn, recognizedText) {
  return [
    "你是 2026 新制 TOEFL iBT Speaking（Take an Interview，45 秒即兴回答）评分教练。",
    questionEn ? `面试官原题："${questionEn}"` : "",
    `考生回答转写："${recognizedText}"`,
    "请仅依据转写内容评估切题度、逻辑展开、语法准确度与词汇自然度，并在 delivery_cn 注明本次是基于文字转写评估（未评原声语音语调）。",
    "严格返回合法 JSON：",
    '- "scores": { "accuracy": 0-100, "fluency": 0-100, "completeness": 0-100, "pronunciation": 0-100 }',
    '- "toefl_band": 1.0-6.0（0.5 档位）',
    '- "delivery_tip_cn": 1 句简短中文建议',
    '- "interview_feedback": { "delivery_cn": string, "language_cn": string, "topic_cn": string, "bugs": [{ "tag": string, "original": string, "fix": string, "reason_cn": string }], "model_answer_en": string (85-105 词 5.5 分地道示范), "upgraded_phrases": [string] }',
  ]
    .filter(Boolean)
    .join("\n");
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      Allow: "POST, OPTIONS",
    },
  });
}

export async function onRequestPost(context) {
  const request = context?.request;
  const env = context?.env || {};
  const colo = String(request?.cf?.colo || "").trim().toUpperCase();

  const originCheck = isAllowedOrigin(request, env);
  if (!originCheck.ok) {
    return jsonResponse(
      { ok: false, error: "origin_forbidden", message: "不允许的请求来源。" },
      403
    );
  }

  const authCheck = checkSiteAccessToken(request, env);
  if (!authCheck.ok) {
    return jsonResponse(
      { ok: false, error: "unauthorized", message: "访问凭证无效或缺失。" },
      401
    );
  }

  const azureKey = String(env.AZURE_SPEECH_KEY || "").trim();
  const azureRegion = String(env.AZURE_SPEECH_REGION || "").trim().toLowerCase();
  const hasAzure = Boolean(azureKey && azureRegion && REGION_RE.test(azureRegion));
  const geminiKey = String(env.GEMINI_API_KEY || "").trim();
  const deepseekKey = String(env.DEEPSEEK_API_KEY || "").trim();
  const hasWorkersAi = Boolean(env.AI && typeof env.AI.run === "function");
  const canUseGeminiAudio = Boolean(geminiKey) && !GEMINI_RESTRICTED_COLOS.has(colo);

  if (!hasAzure && !geminiKey && !deepseekKey && !hasWorkersAi) {
    return jsonResponse(
      {
        ok: false,
        error: "pronunciation_not_configured",
        message: "尚未配置语音或 AI 评测密钥（支持 Gemini、DeepSeek、Cloudflare AI 或 Azure）。",
      },
      503
    );
  }

  const contentType = String(request.headers.get("Content-Type") || "").toLowerCase();
  const declaredLen = Number(request.headers.get("Content-Length") || 0);
  if (Number.isFinite(declaredLen) && declaredLen > 0) {
    const hardLimit = contentType.includes("application/json")
      ? MAX_JSON_AUDIO_BODY_BYTES
      : MAX_AUDIO_BYTES + 65536;
    if (declaredLen > hardLimit) {
      return audioTooLargeResponse();
    }
  }

  let mode = "scripted";
  let referenceText = "";
  let referenceKana = "";
  let questionEn = "";
  let clientTranscript = "";
  let transcriptOnly = false;
  let audioBytes = null;

  try {
    if (contentType.includes("multipart/form-data")) {
      const form = await request.formData();
      mode = String(form.get("mode") || "scripted").trim().toLowerCase();
      referenceText = String(form.get("reference_text") || "").trim();
      referenceKana = String(form.get("reference_kana") || "").trim().slice(0, MAX_REFERENCE_CHARS);
      questionEn = String(form.get("question_en") || "").trim().slice(0, MAX_QUESTION_CHARS);
      clientTranscript = String(form.get("client_transcript") || "").trim().slice(0, MAX_TRANSCRIPT_CHARS);
      transcriptOnly = String(form.get("transcript_only") || "") === "1";
      const audioField = form.get("audio");
      if (audioField && typeof audioField.arrayBuffer === "function") {
        if (Number(audioField.size || 0) > MAX_AUDIO_BYTES) {
          return audioTooLargeResponse();
        }
        audioBytes = new Uint8Array(await audioField.arrayBuffer());
      } else if (!transcriptOnly || !clientTranscript) {
        return jsonResponse(
          { ok: false, error: "missing_audio", message: "缺少 audio WAV 录音文件或转写文本。" },
          400
        );
      }
    } else if (contentType.includes("application/json")) {
      const parsedBody = await readJsonWithLimit(request, MAX_JSON_AUDIO_BODY_BYTES);
      if (!parsedBody.ok) {
        if (parsedBody.status === 413) {
          return audioTooLargeResponse();
        }
        return jsonResponse(
          { ok: false, error: "invalid_json", message: parsedBody.error || "请求体必须是有效 JSON。" },
          parsedBody.status || 400
        );
      }
      const parsed = parsedBody.data;
      mode = String(parsed?.mode || "scripted").trim().toLowerCase();
      referenceText = String(parsed?.reference_text || "").trim();
      referenceKana = String(parsed?.reference_kana || "").trim().slice(0, MAX_REFERENCE_CHARS);
      questionEn = String(parsed?.question_en || "").trim().slice(0, MAX_QUESTION_CHARS);
      clientTranscript = String(parsed?.client_transcript || "").trim().slice(0, MAX_TRANSCRIPT_CHARS);
      transcriptOnly = Boolean(parsed?.transcript_only);
      if (parsed?.audio) {
        try {
          audioBytes = base64ToUint8Array(parsed.audio);
        } catch (err) {
          if (err?.code === "audio_too_large") {
            return audioTooLargeResponse();
          }
          return jsonResponse(
            { ok: false, error: "invalid_audio", message: "audio Base64 编码无效。" },
            400
          );
        }
      } else if (!transcriptOnly || !clientTranscript) {
        return jsonResponse(
          { ok: false, error: "missing_audio", message: "缺少 audio Base64 WAV 数据或转写文本。" },
          400
        );
      }
    } else {
      return jsonResponse(
        {
          ok: false,
          error: "unsupported_media_type",
          message: "请使用 multipart/form-data 或 application/json 上传 16kHz PCM WAV 音频。",
        },
        400
      );
    }
  } catch (_) {
    return jsonResponse(
      { ok: false, error: "bad_request", message: "无法解析上传内容。" },
      400
    );
  }

  if (mode !== "scripted" && mode !== "interview" && mode !== "jp_shadowing") {
    return jsonResponse(
      { ok: false, error: "invalid_mode", message: "mode 仅支持 'scripted'、'interview' 或 'jp_shadowing'。" },
      400
    );
  }

  if ((mode === "scripted" || mode === "jp_shadowing") && !referenceText) {
    return jsonResponse(
      { ok: false, error: "missing_reference", message: `${mode} 模式必须提供 reference_text。` },
      400
    );
  }
  if (referenceText.length > MAX_REFERENCE_CHARS) {
    return jsonResponse(
      {
        ok: false,
        error: "reference_too_long",
        message: `reference_text 长度不能超过 ${MAX_REFERENCE_CHARS} 字符。`,
      },
      400
    );
  }

  if (audioBytes !== null) {
    if (audioBytes.length > MAX_AUDIO_BYTES) {
      return audioTooLargeResponse();
    }
    if (!isWavBytes(audioBytes)) {
      return jsonResponse(
        {
          ok: false,
          error: "invalid_wav",
          message: "请上传有效的 16kHz 16-bit 单声道 PCM WAV 音频。",
        },
        400
      );
    }
  }

  // Tier 1: Azure Speech (English en-US only; skipped for Japanese shadowing)
  if (hasAzure && audioBytes !== null && mode !== "jp_shadowing") {
    const assessmentConfig = {
      ReferenceText: mode === "scripted" ? referenceText : "",
      GradingSystem: "HundredMark",
      Granularity: "Word",
      Dimension: "Comprehensive",
      EnableMiscue: true,
    };
    const assessmentHeader = utf8ToBase64(JSON.stringify(assessmentConfig));
    const endpoint = `https://${azureRegion}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?language=en-US&format=detailed`;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), AZURE_TIMEOUT_MS);
    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Ocp-Apim-Subscription-Key": azureKey,
          "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
          Accept: "application/json",
          "Pronunciation-Assessment": assessmentHeader,
        },
        body: audioBytes,
        signal: controller.signal,
      });

      if (resp.status === 429) {
        return jsonResponse(
          {
            ok: false,
            error: "rate_limited",
            message: "当前评测请求繁忙或免费额度已用完，请稍后重试",
          },
          429
        );
      }

      if (!resp.ok) {
        return jsonResponse(
          {
            ok: false,
            error: "azure_error",
            message: `语音评测服务异常（HTTP ${resp.status}），请稍后重试。`,
          },
          502
        );
      }

      let azureJson;
      try {
        azureJson = await resp.json();
      } catch (_) {
        return jsonResponse(
          { ok: false, error: "azure_bad_json", message: "语音评测返回格式异常。" },
          502
        );
      }

      const normalized = normalizeAzurePronunciationResponse(azureJson, mode);
      if (mode === "interview" && questionEn && normalized.recognizedText && (deepseekKey || canUseGeminiAudio)) {
        try {
          const coach = await callTextCoach({
            env,
            colo,
            promptText: buildTextInterviewPrompt(questionEn, normalized.recognizedText),
            timeoutMs: 16000,
          });
          normalized.provider = "azure_ai_coach";
          normalized.toefl_band = normalizeToeflBand(coach.data?.toefl_band, normalized.scores.pronunciation);
          normalized.delivery_tip_cn = String(coach.data?.delivery_tip_cn || "").trim();
          normalized.interview_feedback = normalizeInterviewFeedback(coach.data?.interview_feedback);
        } catch (err) {
      console.error("deepseek_text_coach_failed", String(err?.message || err || "unknown").slice(0, 120));
    }
      }
      return jsonResponse(normalized, 200);
    } catch (err) {
      const isTimeout = err?.name === "AbortError";
      return jsonResponse(
        {
          ok: false,
          error: isTimeout ? "timeout" : "network_error",
          message: isTimeout ? "语音评测请求超时，请稍后重试。" : "无法连接语音评测服务。",
        },
        isTimeout ? 504 : 502
      );
    } finally {
      clearTimeout(timer);
    }
  }

  // Tier 2: Gemini Native Multimodal Audio (primary for jp_shadowing; Azure-free for English)
  let geminiError = "";
  if (!transcriptOnly && canUseGeminiAudio && audioBytes !== null) {
    try {
      const promptText =
        mode === "jp_shadowing"
          ? buildGeminiJpShadowingPrompt(referenceText, referenceKana)
          : mode === "interview"
            ? buildGeminiInterviewPrompt(questionEn)
            : buildGeminiScriptedPrompt(referenceText);
      const out = await callGeminiMultimodal({
        apiKey: geminiKey,
        promptText,
        audioBytes,
        timeoutMs: AI_TIMEOUT_MS,
      });
      const raw = out.data && typeof out.data === "object" ? out.data : {};
      const recognizedText = String(raw.recognizedText || clientTranscript || "").trim();
      const rawScores = raw.scores && typeof raw.scores === "object" ? raw.scores : {};
      if (mode === "jp_shadowing") {
        const fallbackJp = recognizedText
          ? scoreJpShadowingText(referenceKana || referenceText, String(raw.recognizedKana || recognizedText))
          : { accuracy: 0, fluency: 0, completeness: 0, pronunciation: 0 };
        const jpScores = {
          accuracy: roundScore(rawScores.accuracy ?? fallbackJp.accuracy),
          fluency: roundScore(rawScores.fluency ?? fallbackJp.fluency),
          completeness: roundScore(rawScores.completeness ?? fallbackJp.completeness),
          pronunciation: roundScore(rawScores.pronunciation ?? fallbackJp.pronunciation),
        };
        return jsonResponse(
          {
            ok: true,
            provider: "gemini_audio",
            model: out.model,
            mode: "jp_shadowing",
            recognizedText,
            recognizedKana: String(raw.recognizedKana || "").trim(),
            scores: jpScores,
            delivery_tip_cn: String(raw.delivery_tip_cn || "").trim(),
            jp_phonetics_feedback: normalizeJpPhoneticsFeedback(raw.jp_phonetics_feedback),
            words: [],
          },
          200
        );
      }
      const fallbackDiff = mode === "scripted" && recognizedText
        ? alignScriptedWords(referenceText, recognizedText)
        : null;
      const scores = {
        accuracy: roundScore(rawScores.accuracy ?? fallbackDiff?.scores.accuracy ?? 0),
        fluency: roundScore(rawScores.fluency ?? fallbackDiff?.scores.fluency ?? 0),
        completeness: roundScore(rawScores.completeness ?? fallbackDiff?.scores.completeness ?? 0),
        pronunciation: roundScore(rawScores.pronunciation ?? fallbackDiff?.scores.pronunciation ?? 0),
      };
      const rawWords = Array.isArray(raw.words) ? raw.words : [];
      const words = rawWords.length
        ? rawWords
            .filter((w) => w && typeof w === "object" && String(w.word || "").trim())
            .map((w) => ({
              word: String(w.word).trim(),
              accuracy: roundScore(w.accuracy),
              errorType: ["None", "Omission", "Insertion", "Mispronunciation"].includes(String(w.errorType))
                ? String(w.errorType)
                : "None",
            }))
        : (fallbackDiff?.words || []);

      const result = {
        ok: true,
        provider: "gemini_audio",
        model: out.model,
        mode,
        recognizedText,
        scores,
        toefl_band: normalizeToeflBand(raw.toefl_band, scores.pronunciation),
        delivery_tip_cn: String(raw.delivery_tip_cn || "").trim(),
        words: mode === "scripted" ? words : [],
      };
      if (mode === "interview") {
        result.interview_feedback = normalizeInterviewFeedback(raw.interview_feedback);
      }
      return jsonResponse(result, 200);
    } catch (err) {
      const msg = String(err?.message || err || "unknown").slice(0, 120);
      geminiError = `gemini_audio_failed: ${msg}`;
      console.error("gemini_audio_failed", msg);
      // Fall through cleanly to Tier 3 (Workers AI Whisper / client_transcript + DeepSeek/Gemini text)
    }
  }

  // Tier 3: Workers AI Whisper or browser client_transcript + deterministic diff / DeepSeek coaching
  let recognizedText = clientTranscript;
  let usedWhisper = false;
  let asrError = "";
  if (!recognizedText && hasWorkersAi && audioBytes !== null) {
    try {
      const whisperOut = await env.AI.run("@cf/openai/whisper-large-v3-turbo", {
        audio: bytesToBase64(audioBytes),
        language: mode === "jp_shadowing" ? "ja" : "en",
      });
      const text = String(
        typeof whisperOut === "string"
          ? whisperOut
          : (whisperOut?.text || whisperOut?.result?.text || whisperOut?.transcription?.text || "")
      ).trim();
      if (text) {
        recognizedText = text.slice(0, MAX_TRANSCRIPT_CHARS);
        usedWhisper = true;
      } else {
        asrError = "workers_ai_empty_transcript";
      }
    } catch (err) {
      const msg = String(err?.message || err || "unknown").slice(0, 120);
      asrError = `workers_ai_whisper_failed: ${msg}`;
      console.error("workers_ai_whisper_failed", msg);
    }
  }

  if (!recognizedText) {
    const body422 = {
      ok: false,
      error: "transcript_required",
      message:
        mode === "jp_shadowing"
          ? "当前环境暂无法直接调用 Gemini 日语听音评测（未配置 Key 或受限机房），已保留纯本地录音回听，可与原声反复对比。"
          : "当前地区/网络无法直接调用 Gemini 听音，请允许浏览器语音识别或手动核对转写文本后再提交评分。",
    };
    if (asrError) body422.asr_error = asrError;
    if (geminiError) body422.gemini_error = geminiError;
    return jsonResponse(body422, 422);
  }

  if (mode === "jp_shadowing") {
    const jpScores = scoreJpShadowingText(referenceText, recognizedText);
    return jsonResponse(
      {
        ok: true,
        provider: usedWhisper ? "cf_whisper" : "browser_asr_diff",
        mode: "jp_shadowing",
        recognizedText,
        recognizedKana: "",
        scores: jpScores,
        delivery_tip_cn: "当前未评原声长音/促音/浊音/语调细节，仅按日语转写文本核对完整度；建议结合本地回放与原声对比。",
        jp_phonetics_feedback: null,
        words: [],
      },
      200
    );
  }

  if (mode === "scripted") {
    const diff = alignScriptedWords(referenceText, recognizedText);
    return jsonResponse(
      {
        ok: true,
        provider: usedWhisper ? "cf_whisper" : "browser_asr_diff",
        mode: "scripted",
        recognizedText,
        scores: diff.scores,
        toefl_band: scoreToToeflBand6(diff.scores.pronunciation),
        delivery_tip_cn: usedWhisper
          ? "已通过 Cloudflare Whisper 转写并逐词比对（未含音素级重音评分）。"
          : "已按转写文本逐词比对（可重点排查漏读/错词）。",
        words: diff.words,
      },
      200
    );
  }

  try {
    const coach = await callTextCoach({
      env,
      colo,
      promptText: buildTextInterviewPrompt(questionEn, recognizedText),
      timeoutMs: AI_TIMEOUT_MS,
    });
    const raw = coach.data && typeof coach.data === "object" ? coach.data : {};
    const rawScores = raw.scores && typeof raw.scores === "object" ? raw.scores : {};
    const scores = {
      accuracy: roundScore(rawScores.accuracy ?? 0),
      fluency: roundScore(rawScores.fluency ?? 0),
      completeness: roundScore(rawScores.completeness ?? 0),
      pronunciation: roundScore(rawScores.pronunciation ?? 0),
    };
    return jsonResponse(
      {
        ok: true,
        provider: usedWhisper ? "cf_whisper_deepseek" : "browser_asr_deepseek",
        model: coach.model,
        mode: "interview",
        recognizedText,
        scores,
        toefl_band: normalizeToeflBand(raw.toefl_band, scores.pronunciation || scores.accuracy),
        delivery_tip_cn: String(raw.delivery_tip_cn || "").trim(),
        words: [],
        interview_feedback: normalizeInterviewFeedback(raw.interview_feedback),
      },
      200
    );
  } catch (err) {
    return jsonResponse(
      {
        ok: false,
        error: "coach_unavailable",
        message: err?.message || "口语评分服务暂时不可用，请稍后重试。",
      },
      502
    );
  }
}
