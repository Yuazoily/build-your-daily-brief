from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from .config import BriefConfig, load_config
from .fallback_banks import build_jp_banks_payload
from .presets import (
    list_english_presets,
    list_japanese_presets,
    list_starter_presets,
    load_english_preset,
    load_japanese_preset,
)
from .schema import build_empty_brief_envelope, validate_brief_payload
from .study_service import (
    build_study_pack_for_config,
    pack_to_v2_english,
    pack_to_v2_japanese,
    stage_audio_for_pack,
)

LOGGER = logging.getLogger(__name__)

DEMO_LISTENING_SCRIPT: dict[str, Any] = {
    "part": "Conversation",
    "part_label": "Campus Office · Academic Study Habits",
    "title": "Building Listening Fluency Through Verb-Noun Chunks",
    "scenario_cn": "一位学生向学习中心顾问咨询如何在每天 20 分钟内提升英语精听与专注力。",
    "speakers": [
        {"id": "S1", "name": "Maya (Advisor)", "gender": "female"},
        {"id": "S2", "name": "Liam (Student)", "gender": "male"},
    ],
    "accent_summary": "US / UK mixed (edge-tts neural voices)",
    "keywords": [
        "everyday study and focus habits",
        "concrete examples",
        "verb-noun chunks",
        "word-for-word mental translation",
    ],
    "lines": [
        {"speaker": "S2", "text": "Hi Maya, I keep trying to improve my everyday study and focus habits, but I lose track halfway through long lectures.", "pause_after": "normal"},
        {"speaker": "S1", "text": "That is very common, Liam. First, remember that concrete examples help clarify abstract ideas and make them much easier for listeners to follow.", "pause_after": "normal"},
        {"speaker": "S2", "text": "That makes sense. Whenever a speaker explains a theory with one short real-world example, I remember it twice as fast.", "pause_after": "normal"},
        {"speaker": "S1", "text": "Exactly. Second, try doing a quick second listen specifically to notice verb-noun chunks instead of isolated words.", "pause_after": "normal"},
        {"speaker": "S2", "text": "So rather than writing down single vocabulary words, I should capture phrases like play a key role or stick to a routine?", "pause_after": "normal"},
        {"speaker": "S1", "text": "Right! Processing meaning in phrases keeps your working memory free for the speaker's main point and attitude.", "pause_after": "normal"},
        {"speaker": "S2", "text": "What about translating sentences into Chinese in my head while listening? I still do that automatically.", "pause_after": "normal"},
        {"speaker": "S1", "text": "Honestly, I recommend dropping word-for-word mental translation. It slows comprehension in real-time speech and causes you to miss the next clause.", "pause_after": "normal"},
        {"speaker": "S2", "text": "Good point. I'll try one short clip each morning, mark two useful chunks, and summarize the main idea in English without translating word by word.", "pause_after": "normal"},
        {"speaker": "S1", "text": "That is a practical routine you can actually stick to every single day.", "pause_after": "end"},
    ],
}

DEMO_TAKEAWAYS: list[str] = [
    "开源本地推理工具与轻量级语音流水线正让个人构建“纯点击即用”备考工作台趋近零成本。",
    "全球主要央行关注服务业通胀韧性与供应链区域化布局，汇率和利率波动仍牵动留学预算。",
    "日本高校加速把 AI 错因分析与跨语言阅读练习引入工科日常教学。",
]


def _demo_market(run_date: str) -> dict[str, Any]:
    return {
        "as_of": f"{run_date} 07:00 CST (Demo)",
        "macro": {
            "usd_cny": {"label": "美元/人民币", "price": 7.2185, "change_percent": -0.14},
            "jpy100_cny": {"label": "100日元/人民币", "price": 4.7120, "change_percent": 0.36},
            "sp500": {"label": "标普 500", "price": 6042.50, "change_percent": 0.62},
            "nasdaq": {"label": "纳斯达克", "price": 19845.10, "change_percent": 0.88},
        },
    }


def _demo_news(config: BriefConfig, run_date: str) -> list[dict[str, Any]]:
    published = f"{run_date}T06:30:00+08:00"
    cat_ids = [c.id for c in config.news.categories] or ["ai-eng"]
    pick_cat = lambda preferred: preferred if preferred in cat_ids else cat_ids[0]

    raw = [
        (pick_cat("ai-eng"), "Hacker News", "https://news.ycombinator.com/", "Why Click-to-Study Workflows Beat Scattered Prep Apps", "为什么“纯点击即用”备考工作流比东拼西凑更省力", "Consolidating daily reading, audio, and spaced repetition into one automated static web app cuts decision fatigue and keeps streaks alive.", "把每日精读、真人语音与间隔复习收进一个自动刷新的网页，大幅减少找资料内耗，更容易坚持打卡。", "这正是本项目开源的核心理念：把每天备考变成睡醒打开就能点的顺滑闭环。", ["decision fatigue · 决策疲劳", "spaced repetition · 间隔复习"]),
        (pick_cat("ai-eng"), "IEEE Spectrum", "https://spectrum.ieee.org/", "Smaller Open Models Cut Edge Inference Power Budgets", "轻量化开源模型显著降低端侧推理功耗", "Quantized speech and text models make automated daily summaries and audio tools affordable for individual learners.", "量化后的语音与文本模型让个人自动总结与备考配音工具成本大幅下降。", "结合 GitHub 云端定时任务，普通学生几乎零成本就能跑起专属学习机。", ["quantization · 量化", "inference cost · 推理成本"]),
        (pick_cat("ai-eng"), "MIT Technology Review", "https://www.technologyreview.com/", "Deterministic Validators Catch LLM Hallucinations Early", "确定性校验器如何在出题阶段拦截 AI 幻觉", "Teams pair quote-grounding checks with single-shot targeted repair to stop fabricated explanations before users see them.", "工程团队通过原文证据校验与单次定向补写，在发布前就拦截胡编解析。", "本引擎的阅读/听力解析均经过逐字原文核验，避免刷题被 AI 带偏。", ["hallucination · 幻觉", "verbatim quote · 原文逐字引述"]),
        (pick_cat("world-econ"), "BBC World", "https://www.bbc.com/news/world", "Global Supply Chains Shift Toward Regional Redundancy", "全球供应链加速向区域多元化备份演进", "Manufacturers pair core Asian hubs with secondary assembly lines to cushion logistics shocks and tariff swings.", "制造企业采用核心枢纽加区域备线模式，以缓冲物流中断与政策波动冲击。", "区域化布局会影响硬件价格与跨国就业流向，是读懂财经外刊的常见背景。", ["redundancy · 冗余备份", "supply chain · 供应链"]),
        (pick_cat("world-econ"), "CNBC Economy", "https://www.cnbc.com/economy/", "Service Inflation Keeps Central Banks Cautious on Rate Cuts", "服务业通胀韧性令主要央行对降息保持审慎", "Policymakers weigh slower goods inflation against sticky wages in housing, education, and travel sectors.", "政策制定者正在权衡商品价格回落与教育、住房等服务成本粘性之间的张力。", "利率预期直接影响美元与日元汇率，关乎留学与跨境订阅成本。", ["rate cut · 降息", "sticky inflation · 粘性通胀"]),
        (pick_cat("world-econ"), "The Conversation", "https://theconversation.com/global", "Async Written Feedback Reshapes Global Engineering Teams", "异步书面反馈重塑跨国团队协作与培养方式", "Clear concise emails and documentation are replacing ad-hoc desk shadowing across time zones.", "清晰的英文书面沟通与异步反馈正在成为跨时区团队协作的基础功。", "也说明练好实用英文邮件与观点表达，比死背模板更值钱。", ["async feedback · 异步反馈", "onboarding · 入职融入"]),
        (pick_cat("science"), "Quanta Magazine", "https://www.quantamagazine.org/", "Why Spaced Retrieval Outperforms Marathon Cramming", "记忆研究再次验证：间隔检索远胜熬夜突击", "Experiments confirm short delayed recall sessions stabilize long-term memory far better than passive rereading.", "神经科学实验证明，短时带间隔的主动回忆比被动反复重读更能稳固记忆。", "这就是项目内置 FSRS-5 间隔复习算法与错题自动收卡的原因。", ["retrieval practice · 检索练习", "active recall · 主动回忆"]),
        (pick_cat("science"), "ScienceDaily", "https://www.sciencedaily.com/", "Solid-State Electrolytes Target Faster Cold-Weather Charging", "新型固态电解质瞄准低温环境快充瓶颈", "Lab prototypes maintain ionic conductivity below freezing, pointing toward safer compact batteries.", "实验室原型在零下温度仍保持良好电导率，推动更安全的便携设备电池发展。", "高频出现在科技与科普外刊中的材料工程主题。", ["electrolyte · 电解质", "conductivity · 电导率"]),
        (pick_cat("science"), "Nature News", "https://www.nature.com/news", "Open Research Datasets Accelerate Climate Modeling", "开放科研数据集加速气候与海洋预测迭代", "Shared satellite observations help smaller university labs benchmark high-resolution regional forecasts.", "共享观测数据让中小高校实验室也能验证高分辨率预测模型。", "了解学术协作语境中的 benchmark、forecast 等高频词。", ["benchmark · 基准评测", "open dataset · 开放数据集"]),
        (pick_cat("japan"), "ITmedia AI+", "https://www.itmedia.co.jp/aiplus/", "国内大学で生成AIを活用した語学・プログラミング演習が拡大", "日本高校扩大生成式 AI 在外语与编程实验课中的应用", "複数の工学部が、解答をそのまま出すのではなく誤答分析と再挑戦を促す演習設計を導入している。", "多所日本大学工学部引入“错因分析 + 同类题复测”的 AI 辅助教学设计。", "既提供地道日语 IT 阅读语料，也贴合错题闭环学习理念。", ["演習 · 练习课", "誤答分析 · 错因分析"]),
        (pick_cat("japan"), "Nippon.com", "https://www.nippon.com/en/", "Japan Expands Multilingual Guides for International Students", "日本面向国际学生扩展多语言数字化校园指南", "Municipalities and universities bundle residence procedures, transit tips, and career calendars into mobile portals.", "日本多地自治体与高校把在留手续、交通指南与就职日程整合进移动端门户。", "高频日本校园与生活日语词汇，适合留日备考者积累。", ["在留手続き · 在留手续", "自治体 · 地方政府"]),
        (pick_cat("japan"), "Tech in Asia", "https://www.techinasia.com/", "Japan Semiconductor Talent Programs Draw Cross-Border Ties", "日本半导体人才培养项目吸引跨国高校与产业合作", "Joint tracks in Kyushu and Tohoku emphasize embedded systems and bilingual engineering literacy.", "九州与东北地区的联合实验室聚焦嵌入式系统与双语工程素养。", "英日双语工程沟通正在成为亚太科技产业链的稀缺竞争力。", ["semiconductor · 半导体", "embedded systems · 嵌入式系统"]),
    ]

    return [
        {
            "id": i + 1,
            "url_key": f"demo-{i + 1}",
            "title_key": f"demo-title-{i + 1}",
            "category": cat,
            "source": src,
            "url": url,
            "published_at": published,
            "title": en_t,
            "original_title": en_t,
            "display_title": zh_t,
            "translated_title": zh_t,
            "summary": en_s,
            "original_summary": en_s,
            "display_summary": zh_s,
            "translated_summary": zh_s,
            "why_it_matters": why,
            "key_terms": terms,
        }
        for i, (cat, src, url, en_t, zh_t, en_s, zh_s, why, terms) in enumerate(raw)
    ]


def build_presets_manifest(project_dir: Path, config: BriefConfig) -> dict[str, Any]:
    return {
        "english": [p.to_public_dict() for p in list_english_presets(project_dir)],
        "japanese": [p.to_public_dict() for p in list_japanese_presets(project_dir)],
        "starters": [
            {
                **s.to_public_dict(),
                "patch": s.patch,
            }
            for s in list_starter_presets(project_dir)
        ],
        "default_categories": [c.to_dict() for c in config.news.categories],
        "default_sources": [s.to_dict() for s in config.news.sources],
    }


def build_demo_data(
    project_dir: Path,
    output_dir: Path,
    *,
    config_path: Path | None = None,
    demo_date: str = "2026-12-29",
    skip_audio: bool = False,
) -> Path:
    """Build complete, sanitized, offline-ready demo brief.json (+ jp_banks.json, presets.json, audio)."""
    cfg = load_config(project_dir, config_path=config_path)
    out_dir = output_dir.resolve()
    data_dir = out_dir / "data"
    audio_dir = out_dir / "audio"
    if data_dir.exists():
        shutil.rmtree(data_dir)
    if audio_dir.exists():
        shutil.rmtree(audio_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    en_preset = load_english_preset(project_dir, cfg.english.preset) if cfg.english.enabled else None
    jp_preset = load_japanese_preset(project_dir, cfg.japanese.preset) if cfg.japanese.enabled else None

    raw_pack, _ = build_study_pack_for_config(
        demo_date,
        cfg,
        en_preset,
        jp_preset,
        force_fallback=True,
    )
    if raw_pack and cfg.english.enabled and cfg.english.modules.listening:
        raw_pack["toefl_listening"] = dict(DEMO_LISTENING_SCRIPT)
    if raw_pack:
        raw_pack["source"] = "demo"

    if raw_pack and not skip_audio:
        raw_pack = stage_audio_for_pack(out_dir, raw_pack, demo_date, cfg)

    brief = build_empty_brief_envelope(cfg, en_preset, jp_preset, run_date=demo_date, mode="demo")
    brief["meta"]["study_source"] = "demo"
    brief["today"]["takeaways"] = DEMO_TAKEAWAYS

    if cfg.english.enabled:
        ext_listen = [
            {"title": "How spaced repetition strengthens memory (Demo)", "source": "TED-Ed (YouTube)", "level": "B2", "minutes": 5, "url": "https://www.youtube.com/@TEDEd", "media_type": "video", "summary": "Authentic academic animations with English captions to build listening stamina."},
            {"title": "Clear explanations of science & engineering (Demo)", "source": "SciShow (YouTube)", "level": "B2", "minutes": 6, "url": "https://www.youtube.com/@SciShow", "media_type": "video", "summary": "Short science explainers ideal for shadowing natural intonation and chunks."},
        ]
        ext_read = [
            {"title": "How active recall turns passive reading into durable fluency", "source": "The Conversation", "level": "B2-C1", "url": "https://theconversation.com/global", "summary": "Concise explainer on why testing yourself beats rereading highlighted text."},
            {"title": "Designing distraction-free digital study environments", "source": "Smithsonian Magazine", "level": "B2", "url": "https://www.smithsonianmag.com/", "summary": "Evidence-backed habits for deep focus across mobile and desktop devices."},
        ]
        brief["english"] = pack_to_v2_english(raw_pack, cfg, extensive_listening=ext_listen, extensive_reading=ext_read)
    if cfg.japanese.enabled:
        brief["japanese"] = pack_to_v2_japanese(raw_pack, cfg)
    if cfg.news.enabled:
        brief["news"] = {
            "categories": [c.to_dict() for c in cfg.news.categories],
            "articles": _demo_news(cfg, demo_date),
            "market": _demo_market(demo_date) if cfg.news.market_ticker else None,
        }

    errors = validate_brief_payload(brief)
    if errors:
        raise ValueError(f"Demo brief.json failed schema validation: {errors}")

    brief_path = data_dir / "brief.json"
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    if cfg.japanese.enabled:
        (data_dir / "jp_banks.json").write_text(
            json.dumps(build_jp_banks_payload(), ensure_ascii=False),
            encoding="utf-8",
        )
    (data_dir / "presets.json").write_text(
        json.dumps(build_presets_manifest(project_dir, cfg), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    LOGGER.info("Demo bundle written to %s", brief_path)
    return brief_path
