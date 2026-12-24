// Shared AI endpoint constants & JSON parsing helpers for Cloudflare Pages Functions (zero node:* imports).

export const GEMINI_ENDPOINT =
  "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={apiKey}";

export const DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions";
export const DEEPSEEK_MODEL = "deepseek-flash";

// Cloudflare POPs in HK / MO / Mainland China where Gemini API is geo-restricted or throttled.
export const GEMINI_RESTRICTED_COLOS = new Set([
  "HKG", "MFM", "PEK", "PKX", "PVG", "SHA", "CAN", "SZX", "CTU", "CKG",
  "WUH", "XIY", "HGH", "NKG", "TSN", "TAO", "XMN", "FOC", "CSX", "CGO",
  "DLC", "SHE", "KMG", "NNG", "TNA", "HFE", "KHN", "SJW", "TYN", "URC", "ZUH",
]);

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
