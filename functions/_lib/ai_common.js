// Shared AI endpoint constants & JSON parsing helpers for Cloudflare Pages Functions (zero node:* imports).

export const GEMINI_ENDPOINT =
  "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={apiKey}";

export const DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions";
export const DEEPSEEK_MODEL = "deepseek-chat";
export const DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1";
export const DEFAULT_OPENAI_MODEL = "gpt-4o-mini";

// Cloudflare POPs in HK / MO / Mainland China where Gemini API is geo-restricted or throttled.
export const GEMINI_RESTRICTED_COLOS = new Set([
  "HKG", "MFM", "PEK", "PKX", "PVG", "SHA", "CAN", "SZX", "CTU", "CKG",
  "WUH", "XIY", "HGH", "NKG", "TSN", "TAO", "XMN", "FOC", "CSX", "CGO",
  "DLC", "SHE", "KMG", "NNG", "TNA", "HFE", "KHN", "SJW", "TYN", "URC", "ZUH",
]);

export function resolveOpenAICompatEndpoint(env) {
  const rawBase = String(env?.LLM_BASE_URL || "").trim();
  const base = (rawBase || DEFAULT_OPENAI_BASE_URL).replace(/\/+$/, "");
  return base.endsWith("/chat/completions") ? base : `${base}/chat/completions`;
}

export async function callOpenAICompatibleJson(env, systemPrompt, userPrompt, { temperature = 0.2 } = {}) {
  const apiKey = String(env?.OPENAI_API_KEY || "").trim();
  if (!apiKey) {
    throw new Error("OPENAI_API_KEY is not configured.");
  }
  const url = resolveOpenAICompatEndpoint(env);
  const model = String(env?.LLM_MODEL || DEFAULT_OPENAI_MODEL).trim() || DEFAULT_OPENAI_MODEL;
  const body = {
    model,
    temperature,
    response_format: { type: "json_object" },
    messages: [
      { role: "system", content: systemPrompt },
      { role: "user", content: userPrompt },
    ],
  };
  let resp = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify(body),
  });
  if (resp.status === 400) {
    const retryBody = { ...body };
    delete retryBody.response_format;
    resp = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiKey}`,
      },
      body: JSON.stringify(retryBody),
    });
  }
  if (!resp.ok) {
    throw new Error(`OpenAI-compatible endpoint returned HTTP ${resp.status}.`);
  }
  const envelope = await resp.json();
  const content = String(envelope?.choices?.[0]?.message?.content || "").trim();
  if (!content) {
    throw new Error("OpenAI-compatible response contained empty content.");
  }
  return JSON.parse(stripJsonFences(content));
}

export function stripJsonFences(text) {
  let cleaned = String(text || "").trim();
  if (cleaned.startsWith("```")) {
    cleaned = cleaned
      .replace(/^```[a-zA-Z]*\r?\n?/, "")
      .replace(/\r?\n?```$/, "")
      .trim();
  }
  return cleaned;
}

export function extractGeminiJson(payload) {
  const candidates = Array.isArray(payload?.candidates) ? payload.candidates : [];
  for (const cand of candidates) {
    const parts = Array.isArray(cand?.content?.parts) ? cand.content.parts : [];
    const joined = parts
      .map((p) => (!p?.thought && typeof p?.text === "string" ? p.text : ""))
      .join("")
      .trim();
    if (!joined) continue;
    return JSON.parse(stripJsonFences(joined));
  }
  throw new Error("Gemini returned empty response.");
}
