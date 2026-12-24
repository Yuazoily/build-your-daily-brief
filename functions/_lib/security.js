// Shared security & validation helpers for Cloudflare Pages Functions (zero node:* imports).

const LOCALHOST_ORIGIN_RE = /^http:\/\/(?:localhost|127\.0\.0\.1)(?::\d{1,5})?$/i;
const TEXT_ENCODER = new TextEncoder();
const TEXT_DECODER = new TextDecoder();

export function isPlainObject(value) {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

export function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

export function isAllowedOrigin(request, env = {}) {
  const origin = String(request?.headers?.get?.("Origin") || "").trim();
  if (!origin) {
    return { ok: true, origin: "" };
  }
  let requestOrigin = "";
  try {
    requestOrigin = new URL(request.url).origin;
  } catch (_) {}

  const normalizedOrigin = origin.replace(/\/+$/, "");
  const envAllowlist = String(env?.ALLOWED_ORIGINS || "")
    .split(",")
    .map((item) => item.trim().replace(/\/+$/, ""))
    .filter(Boolean);

  if (
    (requestOrigin && origin === requestOrigin) ||
    LOCALHOST_ORIGIN_RE.test(origin) ||
    (envAllowlist.length > 0 && envAllowlist.includes(normalizedOrigin))
  ) {
    return { ok: true, origin };
  }
  return { ok: false, origin };
}

export function constantTimeEqual(a, b) {
  const bufA = TEXT_ENCODER.encode(String(a ?? ""));
  const bufB = TEXT_ENCODER.encode(String(b ?? ""));
  const maxLen = Math.max(bufA.length, bufB.length);
  let diff = bufA.length ^ bufB.length;
  for (let i = 0; i < maxLen; i += 1) {
    const ba = i < bufA.length ? bufA[i] : 0;
    const bb = i < bufB.length ? bufB[i] : 0;
    diff |= ba ^ bb;
  }
  return diff === 0;
}

export function checkSiteAccessToken(request, env) {
  const expected = String(env?.SITE_ACCESS_TOKEN || "").trim();
  if (!expected) {
    return { ok: true, enforced: false };
  }
  const authHeader = String(request?.headers?.get?.("Authorization") || "").trim();
  const bearerToken = authHeader.toLowerCase().startsWith("bearer ")
    ? authHeader.slice(7).trim()
    : "";
  const customHeader = String(request?.headers?.get?.("X-Site-Access-Token") || "").trim();
  const candidate = bearerToken || customHeader;
  if (!candidate) {
    return { ok: false, enforced: true };
  }
  return { ok: constantTimeEqual(candidate, expected), enforced: true };
}

export function utf8ToBase64(text) {
  const bytes = TEXT_ENCODER.encode(String(text ?? ""));
  const parts = [];
  const chunkSize = 0x2000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize);
    parts.push(String.fromCharCode(...slice));
  }
  return btoa(parts.join(""));
}

export async function readJsonWithLimit(request, maxBytes = 256 * 1024) {
  const contentLenHeader = request?.headers?.get?.("Content-Length");
  if (contentLenHeader !== null && contentLenHeader !== undefined && contentLenHeader !== "") {
    const declaredLen = Number(contentLenHeader);
    if (Number.isFinite(declaredLen) && declaredLen > maxBytes) {
      return { ok: false, status: 413, error: "请求体体积超出限制。" };
    }
  }
  let rawText = "";
  try {
    if (request?.body && typeof request.body.getReader === "function") {
      const reader = request.body.getReader();
      const chunks = [];
      let total = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const buf = value instanceof Uint8Array ? value : new Uint8Array(value);
        total += buf.byteLength;
        if (total > maxBytes) {
          try { await reader.cancel(); } catch (_) {}
          return { ok: false, status: 413, error: "请求体体积超出限制。" };
        }
        chunks.push(TEXT_DECODER.decode(buf, { stream: true }));
      }
      chunks.push(TEXT_DECODER.decode());
      rawText = chunks.join("");
    } else {
      rawText = await request.text();
      if (TEXT_ENCODER.encode(rawText).length > maxBytes) {
        return { ok: false, status: 413, error: "请求体体积超出限制。" };
      }
    }
  } catch (_) {
    return { ok: false, status: 400, error: "读取请求体失败。" };
  }
  try {
    return { ok: true, data: JSON.parse(rawText) };
  } catch (_) {
    return { ok: false, status: 400, error: "请求体必须是有效 JSON。" };
  }
}
