import {
  checkSiteAccessToken,
  isAllowedOrigin,
  jsonResponse,
  readJsonWithLimit,
} from "../_lib/security.js";
import {
  callOpenAICompatibleJson,
  DEEPSEEK_ENDPOINT,
  DEEPSEEK_MODEL,
  extractGeminiJson,
  GEMINI_ENDPOINT,
  GEMINI_RESTRICTED_COLOS,
  stripJsonFences,
} from "../_lib/ai_common.js";

const MODEL_CHAIN = [
  "gemini-2.5-flash",
  "gemini-2.0-flash",
];

const MAX_JSON_BODY_BYTES = 256 * 1024;

const DEEPSEEK_EN_SYSTEM = [
  "你是严格的 JSON 输出助手，只返回一个合法 JSON 对象，禁止输出任何 Markdown、代码块标记或额外文字。",
  "JSON 必须严格包含以下字段：",
  '- "praise_cn": string',
  '- "is_zero_bug": boolean',
  '- "toefl_score_band": string (按句子级语言质量 0-5 分制打分，如 "4.5/5")',
  '- "rubric_cn": string (1 句简评语义忠实度、语法准确度与搭配自然度，严禁以篇幅短扣分)',
  '- "bugs": array of { "tag": string, "original": string, "fix": string, "reason_cn": string }',
  '- "corrected_en": string',
  '- "lego_blocks": array of string',
  '- "retest_skeleton_cn": string (复测沿用的原句语法骨架公式，须绑定本次出错的语法点；无复测时返回 "")',
  '- "retest_cn": string',
].join("\n");

const DEEPSEEK_EN_ESSAY_SYSTEM = [
  "你是严格的 JSON 输出助手，只返回一个合法 JSON 对象，禁止输出任何 Markdown、代码块标记或额外文字。",
  "JSON 必须严格包含以下字段：",
  '- "praise_cn": string',
  '- "is_zero_bug": boolean',
  '- "toefl_score_band": string (2026 新制 1.0-6.0 分制，0.5 档位，如 "4.5/6.0")',
  '- "cefr_level": string ("A2"|"B1"|"B2"|"C1"|"C2")',
  '- "rubric_cn": string (1 句总评)',
  '- "task_fulfillment_cn": string (任务要点覆盖与切题度评价)',
  '- "coherence_cn": string (逻辑展开、过渡与邮件得体性/讨论互动性评价)',
  '- "language_cn": string (句式多样性、词汇精确度与语法准确度评价)',
  '- "bugs": array of { "tag": string, "original": string, "fix": string, "reason_cn": string }',
  '- "corrected_en": string (5.0+ 高分升格示范范文，保持自然 B2-C1 学术/邮件风格)',
  '- "lego_blocks": array of string (3 个可复用高分表达)',
  '- "retest_cn": string (必须为空字符串 "")',
].join("\n");

const DEEPSEEK_JP_SYSTEM = [
  "你是严格的 JSON 输出助手，只返回一个合法 JSON 对象，禁止输出任何 Markdown、代码块标记或额外文字。",
  "JSON 必须严格包含以下字段：",
  '- "praise_cn": string',
  '- "is_zero_bug": boolean',
  '- "bugs": array of { "tag": string, "original": string, "fix": string, "reason_cn": string }',
  '- "corrected_jp": string',
  '- "corrected_kana": string',
  '- "casual_jp": string',
  '- "phonetics_alerts": array of { "word": string, "kind": string, "tip_cn": string }',
  '- "retest_skeleton_cn": string (复测沿用的原句语法骨架公式，须绑定本次出错的助词/句型/时态语法点；无复测时返回 "")',
  '- "retest_cn": string',
].join("\n");

const BUGS_ARRAY_SCHEMA = {
  type: "ARRAY",
  items: {
    type: "OBJECT",
    properties: {
      tag: { type: "STRING" },
      original: { type: "STRING" },
      fix: { type: "STRING" },
      reason_cn: { type: "STRING" },
      severity: { type: "STRING" },
    },
    required: ["tag", "original", "fix", "reason_cn"],
  },
};

const EN_SCHEMA = {
  type: "OBJECT",
  properties: {
    praise_cn: { type: "STRING" },
    is_zero_bug: { type: "BOOLEAN" },
    toefl_score_band: { type: "STRING" },
    rubric_cn: { type: "STRING" },
    bugs: BUGS_ARRAY_SCHEMA,
    corrected_en: { type: "STRING" },
    lego_blocks: {
      type: "ARRAY",
      items: { type: "STRING" },
    },
    retest_skeleton_cn: { type: "STRING" },
    retest_cn: { type: "STRING" },
  },
  required: [
    "praise_cn",
    "is_zero_bug",
    "toefl_score_band",
    "rubric_cn",
    "bugs",
    "corrected_en",
    "lego_blocks",
    "retest_skeleton_cn",
    "retest_cn",
  ],
};

const JP_SCHEMA = {
  type: "OBJECT",
  properties: {
    praise_cn: { type: "STRING" },
    is_zero_bug: { type: "BOOLEAN" },
    bugs: BUGS_ARRAY_SCHEMA,
    corrected_jp: { type: "STRING" },
    corrected_kana: { type: "STRING" },
    casual_jp: { type: "STRING" },
    phonetics_alerts: {
      type: "ARRAY",
      items: {
        type: "OBJECT",
        properties: {
          word: { type: "STRING" },
          kind: { type: "STRING" },
          tip_cn: { type: "STRING" },
        },
        required: ["word", "kind", "tip_cn"],
      },
    },
    retest_skeleton_cn: { type: "STRING" },
    retest_cn: { type: "STRING" },
  },
  required: [
    "praise_cn",
    "is_zero_bug",
    "bugs",
    "corrected_jp",
    "corrected_kana",
    "casual_jp",
    "phonetics_alerts",
    "retest_skeleton_cn",
    "retest_cn",
  ],
};

const EN_ESSAY_SCHEMA = {
  type: "OBJECT",
  properties: {
    praise_cn: { type: "STRING" },
    is_zero_bug: { type: "BOOLEAN" },
    toefl_score_band: { type: "STRING" },
    cefr_level: { type: "STRING" },
    rubric_cn: { type: "STRING" },
    task_fulfillment_cn: { type: "STRING" },
    coherence_cn: { type: "STRING" },
    language_cn: { type: "STRING" },
    bugs: BUGS_ARRAY_SCHEMA,
    corrected_en: { type: "STRING" },
    lego_blocks: {
      type: "ARRAY",
      items: { type: "STRING" },
    },
    retest_cn: { type: "STRING" },
  },
  required: [
    "praise_cn",
    "is_zero_bug",
    "toefl_score_band",
    "cefr_level",
    "rubric_cn",
    "task_fulfillment_cn",
    "coherence_cn",
    "language_cn",
    "bugs",
    "corrected_en",
    "lego_blocks",
    "retest_cn",
  ],
};

function buildEnglishEssayPrompt({ taskType = "academic_discussion", scenarioText = "", userDraft = "", wordCount = 0 }) {
  const isEmail = taskType === "write_email";
  return [
    "你是 2026 新制 TOEFL iBT 写作官方评分官（1.0–6.0 分制，0.5 一档，直接对标 CEFR）。",
    isEmail
      ? "【当前任务】Write an Email（7 分钟校园/学术沟通邮件，目标 80–120 词）。重点看：① 全部 3 个沟通目标是否完成；② 邮件称呼/语气/礼貌得体性；③ 逻辑清晰与语言准确度。"
      : "【当前任务】Write for an Academic Discussion（10 分钟学术讨论板回复，目标 100–130+ 词）。重点看：① 是否清晰立论并回应教授/同学观点；② 是否有具体理由或例子支撑；③ 衔接连贯与句式/词汇准确度。",
    "【严格反虚高校准（硬规则）】",
    "- 默认起评基准为 3.5/6.0，严禁礼貌性/鼓励性虚高打分！",
    "- 切忌把泛泛而谈、B1 简单句堆砌、缺少具体支撑或漏掉任一任务要点的习作评到 5.0 及以上。",
    "- 只有同时满足：全部要点覆盖 + 篇幅达标（邮件 ≥ 80 词 / 讨论 ≥ 100 词）+ 词汇精确与句式多样 + 0 处明显语法/搭配硬伤，才允许评到 5.5–6.0；若论证扎实且至多只有 1 处孤立轻微瑕疵（minor），允许评到 5.0–5.5。",
    "【评分档位（严格按 2026 ETS 1.0–6.0 分制）】",
    "- 5.5–6.0 (C1+/C2)：要点全覆盖、篇幅达标、论证扎实、句式丰富、搭配地道（6.0 须零瑕疵；5.5 允许至多 1 处孤立轻微瑕疵）",
    "- 4.5–5.0 (B2+/C1)：完成任务较好、逻辑清楚、偶有轻微非致命语病或表达略平淡",
    "- 3.5–4.0 (B1+/B2)：基本完成任务但展开单薄、篇幅偏短或存在多处中式表达/语法错误",
    "- ≤ 3.0 (A2–B1)：偏题/漏要点/篇幅严重不足（< 45 词）或严重语病影响理解",
    "【输出要求】风格直白犀利：",
    "- toefl_score_band: 返回 \"X.X/6.0\"（如 \"4.0/6.0\"）；cefr_level: 返回 A2/B1/B2/C1/C2。",
    "- task_fulfillment_cn / coherence_cn / language_cn: 各用 1–2 句直白中文给出扣分原因与提分点。",
    "- bugs: 仅列出真正影响分数的语法/搭配/拼写/语用硬伤（严禁凑数，严禁把“词汇升级/句式润色/风格建议”写进 bugs；确无真实硬伤必须返回空数组 []）。每条必须包含 severity：\"minor\"（不影响理解的孤立冠词/介词/标点/轻微拼写失误）或 \"major\"（从句结构错误、时态/主谓一致崩坏、严重中式表达或影响理解的错误）。",
    "- corrected_en: 保留用户核心观点，给出可直接背诵的 5.5 分升格完整范文。",
    "- lego_blocks: 提炼 3 个最值得复用的高分句型或词块。",
    '- retest_cn: 必须返回空字符串 ""。',
    "",
    scenarioText ? `【英文原题情境】\n${scenarioText}` : "",
    `【用户作答】（约 ${wordCount} 词）：\n${userDraft}`,
  ]
    .filter(Boolean)
    .join("\n");
}

function parseBand6(rawBand) {
  const s = String(rawBand || "").trim();
  const m = s.match(/(\d+(?:\.\d+)?)\s*\/\s*(\d+(?:\.\d+)?)/);
  if (m) {
    const val = Number(m[1]);
    const denom = Number(m[2]);
    if (Number.isFinite(val) && Number.isFinite(denom) && denom > 0) {
      const scaled = denom <= 5.1 ? 1.0 + (Math.max(0, Math.min(5, val)) / 5.0) * 5.0 : val;
      return Math.round(Math.max(1.0, Math.min(6.0, scaled)) * 2) / 2;
    }
  }
  const single = s.match(/(\d+(?:\.\d+)?)/);
  if (single) {
    const v = Number(single[1]);
    if (Number.isFinite(v) && v >= 1 && v <= 6) {
      return Math.round(v * 2) / 2;
    }
  }
  return null;
}

function cefrFromBand6(b) {
  if (b === null) return "";
  if (b >= 5.5) return "C1+/C2";
  if (b >= 5.0) return "C1";
  if (b >= 4.0) return "B2";
  if (b >= 3.0) return "B1";
  return "A2";
}

function buildEnglishPrompt({ promptCn, userDraft, reference, isRetest, taskType = "academic_discussion" }) {
  const isEmail = taskType === "write_email";
  return [
    "你是用户的「英日双语拆骨批改官」，当前执行【英语批改】。",
    isEmail
      ? "【学生背景】英语进阶备考者，目标托福 100+（2026 TOEFL iBT Write an Email 邮件沟通任务）。【作答形态】当前作答是指定中文单句/双句的翻译或复测练习，不是完整长篇邮件，也不是 120 词完整作文。"
      : "【学生背景】英语进阶备考者，目标托福 100+（TOEFL iBT Academic Discussion 写作标准）。【作答形态】当前作答是指定中文单句/双句的翻译或复测练习，不是 120 词完整作文。",
    "【批改要求】风格简洁、直白、犀利、不灌鸡汤，用写代码 debug 的方式逐条指出硬伤：",
    "1. praise_cn: 先用 1～2 句具体肯定写对的骨架、词块或语法点（若完全乱写或空白错误，简短指出哪里可挽救）。",
    "2. bugs: 逐条扫描以下 6 大高频编译 Bug（没有错则为空数组 []，is_zero_bug 设为 true）：",
    "   - ① 主谓一致（复数主语误配 has/is/makes 或三单漏 s）",
    "   - ② 物做主语被动语态（漏 be 或漏 -ed 过去分词）",
    "   - ③ 可数/不可数混用（如 much + 可数复数）",
    "   - ④ 中文式一逗到底、缺主语残句、Although 后误加逗号或连用 but",
    "   - ⑤ its / it's 混用与拼写手滑",
    "   - ⑥ 中文长前置定语硬翻（未改用后置修饰 for doing / with / without / that）",
    "   每条包含 { tag (如 '① 主谓一致' 或 '⑤ 拼写'), original (出错原片段), fix (正确改法), reason_cn (一句直白原因) }。",
    "3. corrected_en: 给出「零报错高分修正版」。严禁堆砌 C2/生僻/古风书面词，全用高频 B1-B2 基础词 + 地道动宾词块与干净句型骨架。",
    "4. lego_blocks: 提炼 2～3 个本次最值得复用的简洁“积木公式”短语。",
    isEmail
      ? "5. toefl_score_band & rubric_cn: 仅按句子级语言质量打分（0-5 分制，如 \"4.5/5\"）：重点看语义是否忠实于「中文原题」、主谓一致/单复数/时态/词性准确度、邮件礼貌得体性与搭配自然度。严禁以「篇幅短、只有一两句、论证单薄、没有举例子或具体场景」为由扣分或给建议；语义完整且无语法硬伤的翻译应给 4.5–5.0（如 \"4.5/5\" 或 \"5.0/5\"）。rubric_cn 用 1 句直白中文点评句子级语言质量与语气得体性。"
      : "5. toefl_score_band & rubric_cn: 仅按句子级语言质量打分（0-5 分制，如 \"4.5/5\"）：重点看语义是否忠实于「中文原题」、主谓一致/单复数/时态/词性准确度、搭配自然度。严禁以「篇幅短、只有一两句、论证单薄、没有举例子或具体场景」为由扣分或给建议；语义完整且无语法硬伤的翻译应给 4.5–5.0（如 \"4.5/5\" 或 \"5.0/5\"）。rubric_cn 用 1 句直白中文点评句子级语言质量。",
    isRetest
      ? '6. retest_skeleton_cn & retest_cn: 本次是复测验收，retest_skeleton_cn 与 retest_cn 均必须返回空字符串 ""，不再生成新的复测题。'
      : '6. retest_skeleton_cn & retest_cn: 若 is_zero_bug 为 true，两者均返回空字符串 ""；若存在错误（is_zero_bug 为 false），必须严格执行【同骨架换词】：\n' +
        '   - 先填 retest_skeleton_cn：抽出中文原题与 corrected_en 的核心句法骨架，并显式绑定本次 bugs 暴露的语法点（如被动语态、主谓一致、定语从句、后置修饰、时态呼应等），格式示例："主语 + 被动语态 + 原因/时间状语" 或 "主语 + 动词 + 名词 + 后置修饰(for doing/that...)"。\n' +
        '   - 再填 retest_cn（12–30 个中文字，与原句结构复杂度匹配）：必须严格沿用上述同一句法骨架，强迫用户重新套用刚才出错的语法规则，只把具体人物、名词、时间地点与动作换成全新的常见日常词（不要引入生僻商业/技术术语）。\n' +
        '   - 严禁敷衍输出与原句结构无关的万能废话句（严禁出现“我每天早上喝咖啡”“我每天在图书馆学日语”“学生在图书馆看书”这类无关短句），也严禁照抄原题。',
    "",
    `中文原题：${promptCn || "（自由造句）"}`,
    reference ? `参考思路（仅作对照，不必死扣逐字一致）：${reference}` : "",
    `用户英文作答：${userDraft}`,
  ]
    .filter(Boolean)
    .join("\n");
}

const JP_WEEK_SPECS = {
  1: {
    label: "Week 1 · 6大核心助词 + 礼貌体",
    background: "日语处于 N5 第 1 周起步期（已学基础词、6 大核心助词 は/が/を/に/で/へ/と/から/まで/の/も 及礼貌体 です/ます/ません/ました，尚未系统学复杂动词变形，长音/促音偏弱）。",
    scope: "严格卡在 N5 Week 1 水平（礼貌体 です/ます + 核心助词），禁止用 て形/ない形 或 N3/N2 高级语法炫技",
  },
  2: {
    label: "Week 2 · 形容词4变与比较/连句",
    background: "日语处于 N5 第 2 周（已掌握核心助词、礼貌体，い/な形容词现在肯定/否定、过去肯定/否定 4 变，形容词并列 〜くて/〜で，好恶擅长愿望 〜が好き/上手/欲しい，比较句 〜より〜ほうが/一番，程度副词 あまり/ぜんぜん〜ない，以及简单礼貌体 〜から/〜ですが；尚未学动词 て形/ない形/た形）。",
    scope: "严格卡在 N5 Week 2 水平（礼貌体 です/ます + 形容词 4 变/并列 + 好恶比较 + 简单 〜から/〜ですが）。严禁在 corrected_jp 或 retest_cn 中使用动词 て形（〜てください/〜ています/〜てから/〜ておく/〜てしまう）、动词 ない形、动词 た形、〜たい、〜ことができる、〜と思います、〜たり 或任何 N4+ 语法",
  },
  3: {
    label: "Week 3 · 动词分类与て形连接",
    background: "日语处于 N5 第 3 周（已掌握礼貌体、形容词 4 变，以及动词一/二/三类分类、て形音变与 〜てください / 〜ています / AてB / 〜てから / 〜てもいい・てはいけない）。",
    scope: "卡在 N5 Week 3 水平（礼貌体 + 形容词 4 变 + 基础 て形句型），允许指出 て形音变错误，严禁使用动词 ない形/た形 及任何 N4+ 语法（如 〜ておく/〜てしまう/〜てみる/〜はずだ/〜やすい/〜すぎる/〜なければならない）",
  },
  4: {
    label: "Week 4 · ない/た形与5大复合句",
    background: "日语处于 N5 第 4 周（已掌握 て形、ない形、た形及 N5 五大复合句型：〜たい / 〜ことができる / 〜から / 〜と思います / 〜たり〜たりします）。",
    scope: "卡在纯 N5 Week 4 水平（N5 动词基础活用与 5 大复合句型），严禁使用 N4+ 语法（如 〜はずだ/〜やすい・にくい/〜すぎる/〜ておく/〜てしまう/〜てみる/〜なければならない/〜ようになる/〜ことにする/〜かもしれない/〜そうだ/〜のに/〜ために/〜なら・ば・たら）或 N3/N2 高级语法炫技",
  },
};

const JP_LEVEL_SPECS = {
  N4: {
    label: "JLPT N4 · 基础进阶档",
    background: "日语处于 JLPT N4 进阶阶段（已掌握 N5 基础与常用变形，正在强化被动/使役/授受、条件形 〜ば/たら/なら、样态传闻与复合句）。",
    scope: "卡在 JLPT N4 水平（可使用 N5 + N4 语法），禁止用 N2/N1 书面古语炫技",
  },
  N3: {
    label: "JLPT N3 · 进阶过渡档",
    background: "日语处于 JLPT N3 过渡阶段（正在巩固 〜おかげで/せいで、〜うちに、〜わけではない、〜ことになっている、〜に対して 等自然表达）。",
    scope: "卡在 JLPT N3 实用日常/校园水平（可使用 N5–N3 语法），避免 N1 生硬书面语",
  },
};

function buildJapanesePrompt({ promptCn, userDraft, reference, isRetest, japaneseWeek = 1, japaneseLevel = "" }) {
  const lvlUpper = String(japaneseLevel || "").trim().toUpperCase();
  const week = JP_WEEK_SPECS[japaneseWeek] ? japaneseWeek : 1;
  const weekSpec = lvlUpper.includes("N3")
    ? JP_LEVEL_SPECS.N3
    : lvlUpper.includes("N4")
      ? JP_LEVEL_SPECS.N4
      : JP_WEEK_SPECS[week];
  const scopeUnit = (lvlUpper.includes("N3") || lvlUpper.includes("N4")) ? "当前级别" : "当前周";
  return [
    "你是用户的「英日双语拆骨批改官」，当前执行【日语批改】。",
    `【学生背景】当前学习进度为 ${weekSpec.label}：${weekSpec.background}`,
    `【批改要求】${weekSpec.scope}；语气简洁直白犀利：`,
    `【超纲容错】若用户主动写出了高于${scopeUnit}进度、但语法 100% 正确且地道自然的表达，必须判定正确，严禁以「超纲」为由判错或扣分；仅在 corrected_jp 示范中保持${scopeUnit}语法范围。`,
    "1. praise_cn: 先用 1～2 句具体肯定写对的助词、语序、变形或词汇。",
    "2. 语义完整性锚定（硬规则）：必须逐项核对中文原题里的【情态/体貌/否定/时态】（例如：可以/能/会、想、必须、正在、曾经、已经、不/没）。只要用户漏译或错译情态/时态，corrected_jp 绝不能跟着漏译！同时承认一切自然等价表达（例如表达“可以寄”时，「荷物を送ることができます」「荷物を送れます」「荷物が送れます」都算完全正确）。",
    "3. bugs: 像编译器报错一样只报真实硬伤（无硬伤则为空数组 []，is_zero_bug 为 true）：",
    "   - ① 助词错用/漏用（宾语 を、场所 で/に、判断句 B 后误插 が 等）",
    "   - ② 语序（核心动词/谓语必须放句尾）",
    "   - ③ 指示词混用（これ/それ/あれ 单飞，この/その/あの 接名词）",
    "   - ④ 动词/形容词变形误拼或漏译情态/否定/时态（如「学ぶします」、漏译「可以/想/必须」）",
    "   - ⑤ 外来语片假名拼写与词义误用（如把 ペン 写成英文 pen）",
    "   - 【严禁误报/幻觉】：严禁把「提示/建议/可选优化/风格偏好」写进 bugs；严禁对用户已经写对的助词或词（如用户已写「荷物を」而解释说“可以保留を”）报错；original 与 fix 实质相同的条目严禁输出；不要把同一个漏译情态拆成两条重复计错。",
    `4. corrected_jp: 零报错 ${weekSpec.label} 礼貌体修正版——必须完整还原中文原题的全部语义（含情态/否定/时态），且自身按上述规则必须 0 报错（绝不能让用户把你的修正版再提交时又报出新硬伤）；所有日文输出字段（corrected_jp、casual_jp、bugs[].fix、phonetics_alerts[].word）必须严格使用标准日语新字体汉字（如 美術館、展示、展覧、図書館、電車、毎週、先週、来週、決定），严禁混入中国简体汉字；corrected_kana: 完整平假名（加必要空格分词）读音；casual_jp: 1 句自然简体口语对照。`,
    "5. phonetics_alerts: 专门列出修正句中所有包含【长音】或【促音】的词（无则空数组 []），每项 { word, kind ('长音' | '促音' | '长音+促音'), tip_cn (提醒出声朗读两拍要点) }。",
    isRetest
      ? '6. retest_skeleton_cn & retest_cn: 本次是复测验收，retest_skeleton_cn 与 retest_cn 均必须返回空字符串 ""，不再生成新的复测题。'
      : '6. retest_skeleton_cn & retest_cn: 若 is_zero_bug 为 true，两者均返回空字符串 ""；若存在错误（is_zero_bug 为 false），必须严格执行【同骨架换词（结构同构）】：\n' +
        '   - 先填 retest_skeleton_cn：抽出中文原题与 corrected_jp 的核心助词链/句法骨架与时态情态，并显式绑定本次 bugs 暴露的语法点（如 "频率时间 + 和[人]一起 + [时间+宾语]を + 决定/动词"、"具体时间(に) + 场所(で) + 交通工具を + 换乘动作"）。\n' +
        '   - 再填 retest_cn（10–26 个中文字，与原句从句/成分数一致）：必须严格保留同一套助词关系、语序骨架和出错的语法点，只把具体人物、时间、地点、名词和核心动词换成全新的常见日常词（不要引入生僻职场/专业术语）。\n' +
        '   - 严禁敷衍输出与原句结构无关的模板短句（严禁出现“我每天早上喝咖啡”“我每天在图书馆学日语”“每天在图书馆看书”这类无关套话），也严禁照抄原题。',
    "",
    `中文原题：${promptCn || "（自由造句）"}`,
    reference ? `参考表达（语义完整性锚点；用户写等价自然表达同样算对，但必须覆盖核心语义与情态）：${reference}` : "",
    `用户日文作答：${userDraft}`,
  ]
    .filter(Boolean)
    .join("\n");
}

function normalizeEnglishBugSpan(text) {
  return String(text || "")
    .replace(/[\uFF01-\uFF5E]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) - 0xfee0))
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/\s+/g, " ")
    .trim();
}

function normalizeCompareText(text) {
  const half = String(text || "").replace(/[\uFF01-\uFF5E]/g, (ch) =>
    String.fromCharCode(ch.charCodeAt(0) - 0xfee0)
  );
  return half
    .toLowerCase()
    .replace(/[\s\u3000-\u303F!"#$%&'()*+,\-./:;<=>?@[\\\]^_`{|}~，。、；：？！“”‘’（）【】《》—…·]/g, "");
}

function calcBigramOverlap(a, b) {
  if (!a || !b) return 0;
  if (a === b) return 1;
  if (a.length < 2 || b.length < 2) {
    return a.includes(b) || b.includes(a)
      ? Math.min(a.length, b.length) / Math.max(a.length, b.length)
      : 0;
  }
  const countsA = new Map();
  for (let i = 0; i < a.length - 1; i++) {
    const bg = a.slice(i, i + 2);
    countsA.set(bg, (countsA.get(bg) || 0) + 1);
  }
  let shared = 0;
  const totalB = b.length - 1;
  for (let i = 0; i < totalB; i++) {
    const bg = b.slice(i, i + 2);
    const cur = countsA.get(bg) || 0;
    if (cur > 0) {
      shared += 1;
      countsA.set(bg, cur - 1);
    }
  }
  return (2 * shared) / (a.length - 1 + totalB);
}

const JP_SHINJITAI_COMPOUNDS = [
  ["展览", "展覧"],
  ["美术馆", "美術館"],
  ["图书馆", "図書館"],
  ["电车", "電車"],
  ["每周", "毎週"],
  ["上周", "先週"],
  ["下周", "来週"],
  ["本周", "今週"],
  ["今周", "今週"],
  ["时间", "時間"],
  ["决定", "決定"],
  ["换乘", "乗換"],
];

const JP_SHINJITAI_CHAR_MAP = {
  览: "覧", 馆: "館", 术: "術", 电: "電", 车: "車", 图: "図", 书: "書",
  习: "習", 语: "語", 时: "時", 间: "間", 钟: "鐘", 买: "買", 卖: "売",
  听: "聴", 说: "説", 话: "話", 读: "読", 请: "請", 谢: "謝", 对: "対",
  关: "関", 进: "進", 开: "開", 问: "問", 门: "門", 飞: "飛", 饭: "飯",
  鱼: "魚", 鸟: "鳥", 马: "馬", 长: "長", 红: "紅", 蓝: "藍", 绿: "緑",
  气: "気", 风: "風", 阳: "陽", 脑: "脳", 网: "網", 软: "軟", 经: "経",
  济: "済", 资: "資", 历: "歴", 练: "練", 试: "試", 错: "錯", 题: "題",
  选: "選", 补: "補", 译: "訳", 词: "詞", 义: "義", 让: "譲", 给: "給",
  个: "個", 东: "東", 业: "業", 两: "両", 严: "厳", 临: "臨", 举: "挙",
  乐: "楽", 产: "産", 亲: "親", 亿: "億", 仅: "僅", 价: "価", 伟: "偉",
  华: "華", 单: "単", 卫: "衛", 厅: "庁", 压: "圧", 县: "県", 发: "発",
  变: "変", 员: "員", 响: "響", 园: "園", 围: "囲", 团: "団", 圆: "円",
  场: "場", 坏: "壊", 块: "塊", 坚: "堅", 报: "報", 扩: "拡", 扫: "掃",
  护: "護", 拥: "擁", 择: "択", 挂: "掛", 换: "換", 损: "損", 摇: "揺",
  摄: "撮", 无: "無", 显: "顕", 晓: "暁", 暂: "暫", 杀: "殺", 杂: "雑",
  权: "権", 极: "極", 构: "構", 标: "標", 树: "樹", 样: "様", 档: "檔",
  桥: "橋", 梦: "夢", 检: "検", 欢: "歓", 岁: "歳", 归: "帰", 毕: "畢",
  汉: "漢", 汤: "湯", 泽: "沢", 洁: "潔", 测: "測", 浓: "濃", 涂: "塗",
  涌: "湧", 润: "潤", 涨: "漲", 渐: "漸", 游: "遊", 满: "満", 灭: "滅",
  灵: "霊", 灾: "災", 烟: "煙", 烦: "煩", 烧: "焼", 热: "熱", 爱: "愛",
  现: "現", 环: "環", 疗: "療", 监: "監", 矿: "鉱", 码: "碼", 确: "確",
  离: "離", 种: "種", 积: "積", 稳: "穏", 穷: "窮", 竞: "競", 笔: "筆",
  筑: "築", 签: "簽", 简: "簡", 篮: "籃", 类: "類", 粮: "糧", 紧: "緊",
  约: "約", 级: "級", 纪: "紀", 纯: "純", 纲: "綱", 纳: "納", 纵: "縦",
  纷: "紛", 纸: "紙", 线: "線", 组: "組", 细: "細", 织: "織", 终: "終",
  结: "結", 绕: "繞", 绘: "絵", 绝: "絶", 统: "統", 继: "継", 绩: "績",
  绪: "緒", 续: "続", 维: "維", 综: "総", 缓: "緩", 编: "編", 缘: "縁",
  缩: "縮", 罗: "羅", 罚: "罰", 罢: "罷", 职: "職", 联: "連", 聪: "聡",
  肃: "粛", 肠: "腸", 肤: "膚", 胜: "勝", 脉: "脈", 脏: "臓", 脸: "顔",
  舰: "艦", 艰: "艱", 艺: "芸", 节: "節", 范: "範", 荣: "栄", 药: "薬",
  获: "獲", 营: "営", 藏: "蔵", 虑: "慮", 见: "見", 观: "観", 规: "規",
  视: "視", 觉: "覚", 计: "計", 订: "訂", 认: "認", 讨: "討", 训: "訓",
  议: "議", 讯: "訊", 记: "記", 讲: "講", 许: "許", 论: "論", 设: "設",
  访: "訪", 证: "証", 评: "評", 识: "識", 诉: "訴", 诊: "診", 诗: "詩",
  诚: "誠", 诞: "誕", 该: "該", 详: "詳", 误: "誤", 诱: "誘", 课: "課",
  谁: "誰", 调: "調", 谅: "諒", 谈: "談", 谋: "謀", 谜: "謎", 谨: "謹",
  谱: "譜", 贝: "貝", 负: "負", 贡: "貢", 财: "財", 责: "責", 贤: "賢",
  败: "敗", 账: "帳", 货: "貨", 质: "質", 贫: "貧", 购: "購", 贵: "貴",
  贷: "貸", 贸: "貿", 费: "費", 贺: "賀", 赏: "賞", 赐: "賜", 赔: "賠",
  赖: "頼", 赛: "賽", 赞: "賛", 赠: "贈", 趋: "趨", 跃: "躍", 轨: "軌",
  转: "転", 轮: "輪", 轻: "軽", 载: "載", 较: "較", 辅: "輔", 辆: "両",
  辈: "輩", 辉: "輝", 输: "輸", 边: "辺", 达: "達", 迁: "遷", 过: "過",
  迈: "邁", 运: "運", 还: "還", 远: "遠", 违: "違", 连: "連", 迟: "遅",
  迹: "跡", 适: "適", 逊: "遜", 递: "逓", 遗: "遺", 邮: "郵", 邻: "隣",
  释: "釈", 鉴: "鑑", 针: "針", 钢: "鋼", 铁: "鉄", 铜: "銅", 银: "銀",
  锁: "鎖", 锅: "鍋", 锋: "鋒", 锐: "鋭", 键: "鍵", 镜: "鏡", 闪: "閃",
  闭: "閉", 闲: "閑", 闻: "聞", 阁: "閣", 阅: "閲", 队: "隊", 阴: "陰",
  阵: "陣", 阶: "階", 际: "際", 陆: "陸", 陈: "陳", 险: "険", 隐: "隠",
  难: "難", 雾: "霧", 页: "頁", 顶: "頂", 项: "項", 顺: "順", 须: "須",
  顾: "顧", 顿: "頓", 颁: "頒", 预: "予", 领: "領", 颇: "頗", 频: "頻",
  颗: "顆", 颜: "顔", 额: "額", 饥: "飢", 饮: "飲", 饰: "飾", 饱: "飽",
  饼: "餅", 饿: "餓", 驱: "駆", 驻: "駐", 驾: "駕", 验: "験", 骑: "騎",
  骗: "騙", 鲜: "鮮", 鸡: "鶏", 鸣: "鳴", 盐: "塩", 齐: "斉", 齿: "歯",
  龄: "齢", 龙: "竜", 龟: "亀",
};

export function normalizeJpShinjitai(text) {
  let out = String(text || "");
  if (!out) return out;
  for (const [sc, jp] of JP_SHINJITAI_COMPOUNDS) {
    if (out.includes(sc)) out = out.replaceAll(sc, jp);
  }
  let mapped = "";
  let changed = false;
  for (const ch of out) {
    const repl = JP_SHINJITAI_CHAR_MAP[ch];
    if (repl) {
      mapped += repl;
      changed = true;
    } else {
      mapped += ch;
    }
  }
  return changed ? mapped : out;
}

const CLICHE_RETEST_RE = /(?:每天(?:早上|晚上|上午|下午)?(?:都)?(?:喝咖啡|在图书馆学日语|在图书馆看书|在教室学日语)|学生在图书馆看书|我每天在图书馆学习|我每天早上喝咖啡)/;
const PROMPT_STRUCTURAL_MARKER_RE = /(?:和.{1,6}一起|跟.{1,6}一起|换乘|转车|决定|因为|所以|虽然|但是|可以|必须|打算|一边|之前|之后|以后|已经|正在|的时候)/;

export function isDuplicateRetest(promptCn, retestCn) {
  const normPrompt = normalizeCompareText(promptCn);
  const normRetest = normalizeCompareText(retestCn);
  if (!normPrompt || !normRetest) return false;
  if (normPrompt === normRetest) return true;
  if (
    normPrompt.length >= 4 &&
    normRetest.length >= 4 &&
    (normPrompt.includes(normRetest) || normRetest.includes(normPrompt))
  ) {
    return true;
  }
  return calcBigramOverlap(normPrompt, normRetest) >= 0.78;
}

export function isUnrelatedClicheRetest(promptCn, retestCn) {
  const normPrompt = normalizeCompareText(promptCn);
  const normRetest = normalizeCompareText(retestCn);
  if (!normPrompt || !normRetest) return false;
  if (!CLICHE_RETEST_RE.test(normRetest)) return false;
  if (/咖啡|图书馆|看书|学日语/.test(normPrompt)) return false;
  if (PROMPT_STRUCTURAL_MARKER_RE.test(normPrompt) || normPrompt.length >= 11) {
    return true;
  }
  return false;
}

const NON_ERROR_TAG_RE = /(?:提示|建议|优化|可选|备注|补充|说明|鼓励|表扬|润色|升级|进阶|风格|微调|选词建议|用词升级|表达优化|词汇提升|\b(?:tips?|suggestions?|style|stylistic|polish|upgrade|optional|enhancement|word\s*choice|phrasing|diction|vocabulary\s*upgrade|lexical\s*upgrade)\b)/i;
const NON_ERROR_TAG_STRIP_RE = /(?:提示|建议|优化|可选|备注|补充|说明|鼓励|表扬|润色|升级|进阶|风格|微调|选词建议|用词升级|表达优化|词汇提升|\b(?:tips?|suggestions?|style|stylistic|polish|upgrade|optional|enhancement|word\s*choice|phrasing|diction|vocabulary\s*upgrade|lexical\s*upgrade)\b)/gi;
const OPTIONAL_POLISH_REASON_RE = /(?:语法正确|本身没错|并没有错|没有语法错误|并无语法错误|可(?:以)?升级为|更地道|锦上添花|润色建议)/;
const NEGATED_ERROR_REASON_RE = /(?:本身|其实|语法上?|并)?(?:没(?:有)?|无)(?:语法)?(?:错|误|问题)|没错|不错|无误/g;
const HARD_ERROR_TAG_RE = /(?:错|漏|误|少|缺|多余|混用|硬伤|病|不合|情态|时态|否定|语序|变形|拼写|主谓一致|被动|语态|单复数|可数|不可数|冠词|介词|助词|指示词|连词|从句|标点|大小写|残句|逗号拼接|词性|搭配|词义|漏译|\b(?:subject[- ]?verb|agreement|tense|article|preposition|plural|singular|passive|spelling|punctuation|run[- ]?on|comma\s*splice|fragment)\b)/i;
const KEEPABLE_REASON_RE = /(?:可以保留|无需修改|没问题|已经写对|原本正确|本来就对|完全正确|不用改)/;
const MISSING_HINT_RE = /(?:漏|缺|省略|未写|没写|空)/;

const JP_ORIGINAL_NOTE_RE = /(?:（[^）]*）|\([^)]*\)|「|」|『|』)/g;

function stripJpOriginalNotes(rawOriginal) {
  return String(rawOriginal || "").replace(JP_ORIGINAL_NOTE_RE, "").trim();
}

const MINOR_BUG_TAG_RE = /标点|大小写|冠词|拼写|typo|punctuation|article/i;

function normalizeBugSeverity(rawSeverity, tag = "") {
  const s = String(rawSeverity || "").trim().toLowerCase();
  if (s === "minor" || s === "major") return s;
  return MINOR_BUG_TAG_RE.test(String(tag || "")) ? "minor" : "major";
}

export function filterValidBugs(rawBugs, mode, userDraft = "") {
  if (!Array.isArray(rawBugs)) return [];
  const normDraft = normalizeCompareText(userDraft);
  const draftHasKanji = /[\u4e00-\u9fff]/.test(normDraft);
  const nonNoopBugs = rawBugs
    .filter((b) => b && typeof b === "object")
    .map((b) => {
      const tag = String(b.tag || "语法问题");
      const out = {
        tag,
        original: mode === "jp" ? stripJpOriginalNotes(b.original) : String(b.original || ""),
        fix: String(b.fix || ""),
        reason_cn: String(b.reason_cn || ""),
      };
      if (mode === "en") {
        out.severity = normalizeBugSeverity(b.severity, tag);
      } else if (b.severity === "minor" || b.severity === "major") {
        out.severity = b.severity;
      }
      return out;
    })
    .filter((b) => {
      if (mode === "en") {
        const origSpan = normalizeEnglishBugSpan(b.original);
        const fixSpan = normalizeEnglishBugSpan(b.fix);
        if (origSpan && fixSpan && origSpan === fixSpan) {
          return false;
        }
      } else {
        const normOrig = normalizeCompareText(b.original);
        const normFix = normalizeCompareText(b.fix);
        if (normOrig && normFix && normOrig === normFix) {
          return false;
        }
      }
      const reasonForHardCheck = b.reason_cn.replace(NEGATED_ERROR_REASON_RE, "");
      if (
        NON_ERROR_TAG_RE.test(b.tag) &&
        !HARD_ERROR_TAG_RE.test(b.tag.replace(NON_ERROR_TAG_STRIP_RE, "")) &&
        !HARD_ERROR_TAG_RE.test(reasonForHardCheck)
      ) {
        return false;
      }
      if (
        mode === "en" &&
        OPTIONAL_POLISH_REASON_RE.test(b.reason_cn) &&
        !HARD_ERROR_TAG_RE.test(b.tag) &&
        !HARD_ERROR_TAG_RE.test(reasonForHardCheck)
      ) {
        return false;
      }
      const normOrig = normalizeCompareText(b.original);
      const normFix = normalizeCompareText(b.fix);
      if (KEEPABLE_REASON_RE.test(b.reason_cn) && (!normFix || normOrig === normFix || (normOrig && normFix.includes(normOrig)))) {
        return false;
      }
      return true;
    });

  if (mode !== "jp" || !normDraft) {
    return nonNoopBugs;
  }

  return nonNoopBugs.filter((b) => {
    const normOrig = normalizeCompareText(b.original);
    const origHasKanji = /[\u4e00-\u9fff]/.test(normOrig);
    if (!draftHasKanji && origHasKanji) {
      return true;
    }
    if (
      normOrig.length >= 2 &&
      !MISSING_HINT_RE.test(b.tag) &&
      !MISSING_HINT_RE.test(b.reason_cn) &&
      !normDraft.includes(normOrig)
    ) {
      if (draftHasKanji && origHasKanji) {
        const kanaPart = normOrig.replace(/[\u4e00-\u9fff]/g, "");
        if (kanaPart.length >= 2 && normDraft.includes(kanaPart)) {
          return true;
        }
      }
      return false;
    }
    return true;
  });
}

const ESSAY_BASIC_STOPWORDS = new Set([
  "that", "this", "with", "from", "have", "will", "would", "could", "should",
  "been", "were", "they", "them", "their", "there", "about", "into", "more",
  "very", "some", "also", "only", "when", "what", "which", "your", "just",
  "like", "than", "then", "make", "many", "much", "good", "time", "need",
  "want", "know", "think", "because", "while", "where", "here", "does",
  "doing", "done", "each", "both", "such", "other", "well", "even", "over",
]);

export function computeEssayBandCap(userDraft, wordCount, bugsOrCount, taskType) {
  const effectiveWords = Number(wordCount) > 0
    ? Number(wordCount)
    : String(userDraft || "").trim().split(/\s+/).filter(Boolean).length;
  const isEmail = taskType === "write_email";
  let majorCount = 0;
  let minorCount = 0;
  if (Array.isArray(bugsOrCount)) {
    for (const b of bugsOrCount) {
      if (!b || typeof b !== "object") continue;
      if (normalizeBugSeverity(b.severity, b.tag) === "minor") minorCount += 1;
      else majorCount += 1;
    }
  } else {
    const n = Math.max(0, Number(bugsOrCount) || 0);
    majorCount = n;
  }
  const bugsLen = majorCount + minorCount;
  const weightedBugs = majorCount * 1.0 + minorCount * 0.5;
  let cap = 6.0;
  const reasons = [];

  if (effectiveWords < 45) {
    cap = Math.min(cap, 3.0);
    reasons.push("篇幅严重不足");
  } else if (effectiveWords < (isEmail ? 65 : 80)) {
    cap = Math.min(cap, 4.0);
    reasons.push("篇幅偏短");
  }

  if (weightedBugs >= 4.0) {
    cap = Math.min(cap, 3.5);
    reasons.push("硬伤较多");
  } else if (weightedBugs >= 2.5) {
    cap = Math.min(cap, 4.0);
    reasons.push("存在多处语病");
  } else if (weightedBugs >= 1.5) {
    cap = Math.min(cap, 4.5);
    reasons.push("存在明显语法/搭配问题");
  } else if (majorCount >= 1) {
    cap = Math.min(cap, 5.0);
    reasons.push("存在主要语法硬伤");
  } else if (weightedBugs >= 0.5) {
    cap = Math.min(cap, 5.5);
    reasons.push("存在轻微瑕疵");
  }

  if (cap >= 5.5) {
    const minTargetWords = isEmail ? 80 : 100;
    const minUniqueContent = isEmail ? 20 : 24;
    const sentenceCount = String(userDraft || "")
      .split(/[.!?]+/)
      .filter((s) => s.trim().length > 0).length;
    const contentWords = (String(userDraft || "").toLowerCase().match(/[a-z]{4,}/g) || [])
      .filter((w) => !ESSAY_BASIC_STOPWORDS.has(w));
    const uniqueCount = new Set(contentWords).size;
    const diversity = contentWords.length > 0 ? uniqueCount / contentWords.length : 0;
    const meetsRichness =
      effectiveWords >= minTargetWords &&
      majorCount === 0 &&
      sentenceCount >= 3 &&
      uniqueCount >= minUniqueContent &&
      diversity >= 0.42;
    if (!meetsRichness) {
      cap = Math.min(cap, 5.0);
      reasons.push("词汇/句式丰富度或篇幅未达 5.5 门槛");
    }
  }

  return { cap, reasons };
}

export function normalizeGradeResult(raw, mode, userDraft = "", opts = {}) {
  const obj = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const isEssayMode = mode === "en" && Boolean(opts?.isEssayMode);
  const taskType = opts?.taskType === "write_email" ? "write_email" : "academic_discussion";
  const rawBugsCount = Array.isArray(obj.bugs) ? obj.bugs.length : 0;
  const bugs = filterValidBugs(obj.bugs, mode, userDraft);
  const droppedAnyBug = rawBugsCount > bugs.length;
  const isZeroBug = droppedAnyBug
    ? bugs.length === 0
    : (typeof obj.is_zero_bug === "boolean" ? (obj.is_zero_bug && bugs.length === 0) : bugs.length === 0);
  const base = {
    praise_cn: String(obj.praise_cn || (isZeroBug ? "句型准确，无明显语法错误。" : "")),
    is_zero_bug: isZeroBug,
    bugs,
    retest_skeleton_cn: isZeroBug ? "" : String(obj.retest_skeleton_cn || "").trim(),
    retest_cn: isZeroBug ? "" : String(obj.retest_cn || ""),
  };
  if (mode === "jp") {
    const jpBugs = bugs.map((b) => ({
      ...b,
      fix: normalizeJpShinjitai(b.fix),
    }));
    const alerts = Array.isArray(obj.phonetics_alerts)
      ? obj.phonetics_alerts
          .filter((a) => a && typeof a === "object" && (a.word || a.tip_cn))
          .map((a) => ({
            word: normalizeJpShinjitai(String(a.word || "")),
            kind: String(a.kind || "长/促音"),
            tip_cn: String(a.tip_cn || ""),
          }))
      : [];
    return {
      ...base,
      bugs: jpBugs,
      corrected_jp: normalizeJpShinjitai(String(obj.corrected_jp || "")),
      corrected_kana: String(obj.corrected_kana || ""),
      casual_jp: normalizeJpShinjitai(String(obj.casual_jp || "")),
      phonetics_alerts: alerts,
    };
  }
  const legoBlocks = Array.isArray(obj.lego_blocks)
    ? obj.lego_blocks.map((x) => String(x || "").trim()).filter(Boolean)
    : [];
  let rawBand = String(obj.toefl_score_band || "");
  let rubricCn = String(obj.rubric_cn || "");
  let band6Val = null;
  let cefrLevel = "";
  let toeflBand6 = "";

  if (isEssayMode) {
    band6Val = parseBand6(rawBand);
    cefrLevel = String(obj.cefr_level || "").trim() || cefrFromBand6(band6Val);
    if (band6Val !== null) {
      const { cap, reasons } = computeEssayBandCap(userDraft, opts?.wordCount, bugs, taskType);
      if (band6Val > cap) {
        band6Val = cap;
        rawBand = `${band6Val.toFixed(1)}/6.0`;
        cefrLevel = cefrFromBand6(band6Val);
        const reasonSuffix = reasons.length ? `（${reasons[0]}）` : "";
        rubricCn = `${rubricCn}${rubricCn ? " " : ""}（已按 2026 ETS 硬标准封顶至 ${band6Val.toFixed(1)}/6.0${reasonSuffix}）`;
      }
      toeflBand6 = `${band6Val.toFixed(1)}/6.0${cefrLevel ? " · " + cefrLevel : ""}`;
    }
  }

  const out = {
    ...base,
    toefl_score_band: rawBand,
    toefl_band_6: toeflBand6,
    band_6_num: band6Val,
    cefr_level: cefrLevel,
    rubric_cn: rubricCn,
    corrected_en: String(obj.corrected_en || ""),
    lego_blocks: legoBlocks,
  };
  if (obj.task_fulfillment_cn || obj.coherence_cn || obj.language_cn) {
    out.task_fulfillment_cn = String(obj.task_fulfillment_cn || "");
    out.coherence_cn = String(obj.coherence_cn || "");
    out.language_cn = String(obj.language_cn || "");
  }
  return out;
}

async function callGemini({
  apiKey,
  promptText,
  schema,
  mode,
  timeoutMs,
  models = MODEL_CHAIN,
  userDraft = "",
  gradeOpts = {},
}) {
  let lastError = "Gemini 请求失败";
  for (const model of models) {
    const url = GEMINI_ENDPOINT.replace("{model}", model).replace(
      "{apiKey}",
      encodeURIComponent(apiKey)
    );
    const generationConfig = {
      temperature: 0.2,
      responseMimeType: "application/json",
      responseSchema: schema,
    };
    if (model.startsWith("gemini-4") || model.startsWith("gemini-3")) {
      generationConfig.thinkingConfig = { thinkingLevel: "low" };
    }
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contents: [{ parts: [{ text: promptText }] }],
          generationConfig,
        }),
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (!resp.ok) {
        const errText = await resp.text().catch(() => "");
        lastError = `模型 ${model} 返回状态 ${resp.status}${errText ? ": " + errText.slice(0, 120) : ""}`;
        if (/location is not supported/i.test(errText)) {
          break;
        }
        continue;
      }
      const rawJson = await resp.json();
      const parsed = extractGeminiJson(rawJson);
      return { model, result: normalizeGradeResult(parsed, mode, userDraft, gradeOpts) };
    } catch (err) {
      lastError = `${model}: ${err?.message || "网络超时"}`;
    }
  }
  throw new Error(lastError);
}

async function callDeepSeek({ apiKey, promptText, mode, timeoutMs, systemPromptOverride = "", userDraft = "", gradeOpts = {} }) {
  const systemPrompt = systemPromptOverride || (mode === "jp" ? DEEPSEEK_JP_SYSTEM : DEEPSEEK_EN_SYSTEM);
  const resp = await fetch(DEEPSEEK_ENDPOINT, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model: DEEPSEEK_MODEL,
      temperature: 0.2,
      response_format: { type: "json_object" },
      messages: [
        { role: "system", content: systemPrompt },
        { role: "user", content: promptText },
      ],
    }),
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!resp.ok) {
    const errText = await resp.text().catch(() => "");
    throw new Error(
      `DeepSeek 返回状态 ${resp.status}${errText ? ": " + errText.slice(0, 120) : ""}`
    );
  }
  const rawJson = await resp.json();
  const content = String(rawJson?.choices?.[0]?.message?.content || "").trim();
  if (!content) {
    throw new Error("DeepSeek 返回空响应");
  }
  const parsed = JSON.parse(stripJsonFences(content));
  return { model: DEEPSEEK_MODEL, result: normalizeGradeResult(parsed, mode, userDraft, gradeOpts) };
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      "Allow": "POST, OPTIONS",
    },
  });
}

export async function onRequestPost(context) {
  const originCheck = isAllowedOrigin(context?.request, context?.env);
  if (!originCheck.ok) {
    return jsonResponse({ error: "不允许的请求来源。" }, 403);
  }
  const authCheck = checkSiteAccessToken(context?.request, context?.env);
  if (!authCheck.ok) {
    return jsonResponse({ error: "访问凭证无效或缺失。" }, 401);
  }

  const geminiKey = String(context?.env?.GEMINI_API_KEY || "").trim();
  const deepseekKey = String(context?.env?.DEEPSEEK_API_KEY || "").trim();
  const openaiKey = String(context?.env?.OPENAI_API_KEY || "").trim();
  if (!geminiKey && !deepseekKey && !openaiKey) {
    return jsonResponse(
      {
        error:
          "尚未在 Cloudflare Pages 配置 DEEPSEEK_API_KEY、OPENAI_API_KEY 或 GEMINI_API_KEY 环境变量（Settings → Variables and Secrets）。",
      },
      503
    );
  }

  const parsedBody = await readJsonWithLimit(context.request, MAX_JSON_BODY_BYTES);
  if (!parsedBody.ok) {
    return jsonResponse({ error: parsedBody.error }, parsedBody.status);
  }
  const body = parsedBody.data;

  const mode = body?.mode === "jp" ? "jp" : body?.mode === "en" ? "en" : "";
  if (!mode) {
    return jsonResponse({ error: "mode 仅支持 'en' 或 'jp'。" }, 400);
  }

  const isEssayMode = mode === "en" && body?.writing_mode === "essay";
  const userDraft = String(body?.user_draft || "").trim();
  if (!userDraft) {
    return jsonResponse({ error: isEssayMode ? "请先写下你的英文作文，再提交评分。" : "请先写下你的句子，再提交批改。" }, 400);
  }
  const maxDraftLen = isEssayMode ? 3500 : 1200;
  if (userDraft.length > maxDraftLen) {
    return jsonResponse({ error: `作答内容过长（请控制在 ${maxDraftLen} 字以内）。` }, 400);
  }

  const promptCn = String(body?.prompt_cn || "").trim().slice(0, 600);
  const scenarioText = String(body?.scenario_text || "").trim().slice(0, 1800);
  const reference = String(body?.reference || "").trim().slice(0, 800);
  const isRetest = isEssayMode ? true : Boolean(body?.is_retest);
  const rawWeek = Number(body?.japanese_week);
  const japaneseWeek = Number.isFinite(rawWeek)
    ? Math.min(4, Math.max(1, Math.round(rawWeek)))
    : 1;
  const japaneseLevel = String(body?.japanese_level || "").trim().slice(0, 32);

  const taskType = body?.task_type === "write_email" ? "write_email" : "academic_discussion";
  const rubricLabel = String(body?.rubric_label || "").trim().slice(0, 80);
  const wordCount = userDraft.split(/\s+/).filter(Boolean).length;
  const basePromptText =
    mode === "en"
      ? (isEssayMode
          ? buildEnglishEssayPrompt({ taskType, scenarioText, userDraft, wordCount })
          : buildEnglishPrompt({ promptCn, userDraft, reference, isRetest, taskType }))
      : buildJapanesePrompt({ promptCn, userDraft, reference, isRetest, japaneseWeek, japaneseLevel });
  const promptText =
    mode === "en" && rubricLabel
      ? `[目标考试评分口径：${rubricLabel}]\n${basePromptText}`
      : basePromptText;

  const schema = mode === "en" ? (isEssayMode ? EN_ESSAY_SCHEMA : EN_SCHEMA) : JP_SCHEMA;
  const dsSystem = isEssayMode ? DEEPSEEK_EN_ESSAY_SYSTEM : "";
  const oaSystem = dsSystem || (mode === "jp" ? DEEPSEEK_JP_SYSTEM : DEEPSEEK_EN_SYSTEM);
  const gradeOpts = { isEssayMode, wordCount, taskType };
  const colo = String(context?.request?.cf?.colo || "").trim().toUpperCase();
  const canUseGeminiFallback = Boolean(geminiKey) && !GEMINI_RESTRICTED_COLOS.has(colo);

  const attempts = [];
  if (deepseekKey) {
    attempts.push({
      provider: "deepseek",
      run: (text) => callDeepSeek({ apiKey: deepseekKey, promptText: text, mode, timeoutMs: 24000, systemPromptOverride: dsSystem, userDraft, gradeOpts }),
      retry: (text) => callDeepSeek({ apiKey: deepseekKey, promptText: text, mode, timeoutMs: 14000, systemPromptOverride: dsSystem, userDraft, gradeOpts }),
    });
    if (canUseGeminiFallback) {
      attempts.push({
        provider: "gemini",
        run: (text) =>
          callGemini({
            apiKey: geminiKey,
            promptText: text,
            schema,
            mode,
            timeoutMs: 12000,
            models: ["gemini-2.5-flash"],
            userDraft,
            gradeOpts,
          }),
        retry: (text) =>
          callGemini({
            apiKey: geminiKey,
            promptText: text,
            schema,
            mode,
            timeoutMs: 10000,
            models: ["gemini-2.5-flash"],
            userDraft,
            gradeOpts,
          }),
      });
    }
  } else if (geminiKey) {
    attempts.push({
      provider: "gemini",
      run: (text) =>
        callGemini({
          apiKey: geminiKey,
          promptText: text,
          schema,
          mode,
          timeoutMs: 16000,
          userDraft,
          gradeOpts,
        }),
      retry: (text) =>
        callGemini({
          apiKey: geminiKey,
          promptText: text,
          schema,
          mode,
          timeoutMs: 10000,
          userDraft,
          gradeOpts,
        }),
    });
  }
  if (openaiKey) {
    const oaModel = String(context?.env?.LLM_MODEL || "gpt-4o-mini").trim() || "gpt-4o-mini";
    const runOpenAI = async (text) => {
      const parsed = await callOpenAICompatibleJson(context.env, oaSystem, text, { temperature: 0.2 });
      return { model: oaModel, result: normalizeGradeResult(parsed, mode, userDraft, gradeOpts) };
    };
    attempts.push({
      provider: "openai_compatible",
      run: runOpenAI,
      retry: runOpenAI,
    });
  }

  let lastError = "批改请求失败";
  for (const attempt of attempts) {
    try {
      const out = await attempt.run(promptText);
      if (isRetest) {
        if (out?.result) {
          out.result.retest_skeleton_cn = "";
          out.result.retest_cn = "";
        }
      } else if (out?.result?.retest_cn) {
        const dupRetest = isDuplicateRetest(promptCn, out.result.retest_cn);
        const clicheRetest = isUnrelatedClicheRetest(promptCn, out.result.retest_cn);
        if (dupRetest || clicheRetest) {
          const bugTags = Array.isArray(out.result.bugs)
            ? out.result.bugs.map((b) => b.tag).filter(Boolean).join("、")
            : "";
          const reasonLine = dupRetest
            ? `你刚才生成的 retest_cn（"${out.result.retest_cn}"）与中文原题（"${promptCn}"）完全相同或高度雷同！`
            : `你刚才生成的 retest_cn（"${out.result.retest_cn}"）是与原句结构无关的敷衍模板句！`;
          const dedupePrompt = [
            promptText,
            "",
            `【重要纠偏】${reasonLine}`,
            `请严格执行【同骨架换词】：保留原题（"${promptCn}"）的核心句法骨架、助词链/时态情态${bugTags ? `以及本次出错点（${bugTags}）` : ""}，先在 retest_skeleton_cn 写出骨架公式，再在 retest_cn 重新生成 1 句只替换具体人物、时间、地点、名词和动词的中文短句（10–26/30 中文字）。`,
            "严禁照抄原题，严禁再使用“我每天早上喝咖啡”“我每天在图书馆学日语”“学生在图书馆看书”等无关套话。",
          ].join("\n");
          let replaced = false;
          try {
            const retryOut = await attempt.retry(dedupePrompt);
            const candidateRetest = String(retryOut?.result?.retest_cn || "").trim();
            if (
              candidateRetest &&
              !isDuplicateRetest(promptCn, candidateRetest) &&
              !isUnrelatedClicheRetest(promptCn, candidateRetest)
            ) {
              out.result.retest_cn = candidateRetest;
              out.result.retest_skeleton_cn = String(
                retryOut?.result?.retest_skeleton_cn || out.result.retest_skeleton_cn || ""
              ).trim();
              replaced = true;
            }
          } catch (_) {}
          if (!replaced) {
            out.result.retest_skeleton_cn = "";
            out.result.retest_cn = "";
          }
        }
      }
      return jsonResponse({
        ok: true,
        mode,
        model: out.model,
        provider: attempt.provider,
        colo,
        result: out.result,
      });
    } catch (err) {
      lastError = err?.message || "请求超时";
    }
  }

  const coloNote = colo ? ` [${colo}]` : "";
  return jsonResponse(
    {
      error: `批改服务暂时不可用${coloNote}，请稍后重试（${lastError}）。`,
    },
    502
  );
}
