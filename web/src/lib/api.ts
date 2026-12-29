export interface GradeRequest {
  mode: "en" | "en_essay" | "jp";
  prompt: string;
  answer: string;
  reference?: string;
  preset_id?: string;
  rubric_label?: string;
  writing_mode?: string;
  level?: string;
  week?: number;
}

export interface GradeBug {
  tag: string;
  original: string;
  fix: string;
  reason_cn: string;
}

export interface GradeResult {
  available: boolean;
  message?: string;
  praise_cn?: string;
  is_zero_bug?: boolean;
  toefl_score_band?: string;
  rubric_cn?: string;
  bugs?: GradeBug[];
  corrected_en?: string;
  corrected_jp?: string;
  corrected_kana?: string;
  casual_jp?: string;
  lego_blocks?: string[];
}

export async function gradeWriting(req: GradeRequest, isDemo: boolean): Promise<GradeResult> {
  if (isDemo) {
    return {
      available: false,
      message: "当前为纯静态演示模式（未连接批改接口）。你可以直接对照下方高分范文与句型积木自查；接入可选 Cloudflare 完整版即可开启网页内 AI 实时精批。",
    };
  }
  try {
    const resp = await fetch("./api/grade", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode: req.mode === "jp" ? "jp" : "en",
        writing_mode: req.mode === "en_essay" ? "essay" : "sentence",
        user_draft: req.answer,
        prompt_cn: req.prompt,
        scenario_text: req.prompt,
        reference: req.reference ?? "",
        task_type: req.writing_mode || "academic_discussion",
        preset_id: req.preset_id,
        rubric_label: req.rubric_label,
        japanese_level: req.level,
        japanese_week: req.week,
      }),
    });
    const ct = resp.headers.get("content-type") || "";
    if (!resp.ok || !ct.includes("application/json")) {
      return {
        available: false,
        message: "当前部署为纯 GitHub Pages 静态模式（未启用在线 AI 批改）。对照下方参考范文自查即可；如需在线精批请参考 DEPLOY_GUIDE.md 方案二。",
      };
    }
    const data = (await resp.json()) as Record<string, unknown>;
    return { available: true, ...data };
  } catch {
    return {
      available: false,
      message: "暂时无法连接在线批改接口，已保留你的作答，可先对照参考范文自查。",
    };
  }
}

export interface PronunciationResult {
  available: boolean;
  message?: string;
  score?: number;
  feedback_cn?: string;
  transcript?: string;
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const res = String(reader.result || "");
      const idx = res.indexOf(",");
      resolve(idx >= 0 ? res.slice(idx + 1) : res);
    };
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export async function evaluatePronunciation(
  audioBlob: Blob,
  referenceText: string,
  mode: "en_repeat" | "en_interview" | "jp_shadowing",
  isDemo: boolean
): Promise<PronunciationResult> {
  if (isDemo) {
    return {
      available: false,
      message: "演示模式下已支持本地回听与原声对比；接入 Cloudflare 完整版可开启 AI 语音评测。",
    };
  }
  try {
    const audio_base64 = await blobToBase64(audioBlob);
    const resp = await fetch("./api/pronunciation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode,
        reference_text: referenceText,
        audio_base64,
        mime_type: audioBlob.type || "audio/webm",
      }),
    });
    const ct = resp.headers.get("content-type") || "";
    if (!resp.ok || !ct.includes("application/json")) {
      return {
        available: false,
        message: "当前为纯静态模式，请使用“回听 / 对比原声”自检；启用 Cloudflare 完整版后可自动评测发音。",
      };
    }
    const data = (await resp.json()) as Record<string, unknown>;
    return {
      available: true,
      score: typeof data.score === "number" ? data.score : undefined,
      feedback_cn: typeof data.feedback_cn === "string" ? data.feedback_cn : typeof data.coach_cn === "string" ? data.coach_cn : undefined,
      transcript: typeof data.transcript === "string" ? data.transcript : undefined,
    };
  } catch {
    return {
      available: false,
      message: "语音评测服务暂不可用，可先使用本地回听与原声对比。",
    };
  }
}
