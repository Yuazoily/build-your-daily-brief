#!/usr/bin/env python3
"""Build a pure-static, sanitized interactive demo bundle for GitHub Pages.

Usage:
  python scripts/build_demo.py --output dist_pages [--skip-audio] [--date 2026-12-25]
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from digest_app.ai_study import fallback_study_pack
from digest_app.audio_gen import (
    stage_english_toefl_audio,
    stage_japanese_audio,
    stage_speaking_interview_audio,
)
from digest_app.local_site import write_local_site

LOGGER = logging.getLogger("build_demo")

DEMO_TOEFL_LISTENING: dict[str, Any] = {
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
        {
            "speaker": "S2",
            "text": "Hi Maya, I keep trying to improve my everyday study and focus habits, but I lose track halfway through long lectures.",
            "pause_after": "normal",
        },
        {
            "speaker": "S1",
            "text": "That is very common, Liam. First, remember that concrete examples help clarify abstract ideas and make them much easier for listeners to follow.",
            "pause_after": "normal",
        },
        {
            "speaker": "S2",
            "text": "That makes sense. Whenever a speaker explains a theory with one short real-world example, I remember it twice as fast.",
            "pause_after": "normal",
        },
        {
            "speaker": "S1",
            "text": "Exactly. Second, try doing a quick second listen specifically to notice verb-noun chunks instead of isolated words.",
            "pause_after": "normal",
        },
        {
            "speaker": "S2",
            "text": "So rather than writing down single vocabulary words, I should capture phrases like play a key role or stick to a routine?",
            "pause_after": "normal",
        },
        {
            "speaker": "S1",
            "text": "Right! Processing meaning in phrases keeps your working memory free for the speaker's main point and attitude.",
            "pause_after": "normal",
        },
        {
            "speaker": "S2",
            "text": "What about translating sentences into Chinese in my head while listening? I still do that automatically.",
            "pause_after": "normal",
        },
        {
            "speaker": "S1",
            "text": "Honestly, I recommend dropping word-for-word mental translation. It slows comprehension in real-time speech and causes you to miss the next clause.",
            "pause_after": "normal",
        },
        {
            "speaker": "S2",
            "text": "Good point. I'll try one short clip each morning, mark two useful chunks, and summarize the main idea in English without translating word by word.",
            "pause_after": "normal",
        },
        {
            "speaker": "S1",
            "text": "That is a practical routine you can actually stick to every single day.",
            "pause_after": "end",
        },
    ],
}

DEMO_NEWS_TAKEAWAYS: list[str] = [
    "开源本地推理工具与轻量级多模态模型继续降低个人开发者构建日常 AI 助手的成本。",
    "全球主要央行关注服务业通胀韧性与供应链再平衡，汇率和长端利率波动仍牵动留学与跨境成本。",
    "日本高校与研究机构加速推进半导体材料、机器人与 AI 基础设施合作项目。",
]


def build_demo_market(run_date: str) -> dict[str, Any]:
    return {
        "as_of": f"{run_date} 07:00 CST (Demo Snapshot)",
        "macro": {
            "usd_cny": {"label": "美元/人民币", "price": 7.2185, "change_percent": -0.14},
            "jpy100_cny": {"label": "100日元/人民币", "price": 4.7120, "change_percent": 0.36},
            "sp500": {"label": "标普 500", "price": 6042.50, "change_percent": 0.62},
            "nasdaq": {"label": "纳斯达克", "price": 19845.10, "change_percent": 0.88},
        },
    }


def build_demo_news(run_date: str) -> list[dict[str, Any]]:
    published = f"{run_date}T06:30:00+08:00"
    raw = [
        # AI与工程 (3)
        (
            "AI与工程",
            "Hacker News Frontpage",
            "https://news.ycombinator.com/",
            "Why Zero-Build Web Apps Still Shine for Personal Tools",
            "零构建原生 Web 应用为何在个人工具场景依然高效",
            "Developers revisiting plain ES6 modules and static edge hosting report faster cold starts, simpler debugging, and near-zero maintenance overhead.",
            "越来越多开发者回归原生 ES6 与边缘静态托管，在个人效率工具上获得更快冷启动与极低维护成本。",
            "说明无需重型打包框架也能做出响应快、可离线安装的个人 PWA 工具。",
            ["zero-build · 零构建", "edge hosting · 边缘托管"],
        ),
        (
            "AI与工程",
            "IEEE Spectrum",
            "https://spectrum.ieee.org/",
            "Smaller Open Models Cut Edge Inference Power Budgets",
            "轻量化开源模型显著降低边缘端推理功耗",
            "Quantized speech and vision pipelines let consumer laptops run daily transcription and summarization without constant cloud calls.",
            "量化后的语音与视觉流水线使普通笔记本也能离线完成日常转写与摘要任务，减少云端调用成本。",
            "对个人自动化脚本和注重隐私的本地学习工具来说，推理成本门槛正在快速下降。",
            ["quantization · 量化", "inference cost · 推理成本"],
        ),
        (
            "AI与工程",
            "MIT Technology Review",
            "https://www.technologyreview.com/",
            "Designing Evaluation Loops That Catch LLM Hallucinations Early",
            "如何设计早发现幻觉的大模型评测闭环",
            "Production teams pair deterministic validators with targeted single-retry repair to cut silent formatting and citation errors.",
            "工程团队正通过确定性校验器与单次定向补写，显著降低模型在格式和引用上的静默错误。",
            "与本项目内置的原文证据校验和防虚高批改思路一致，是 AI 应用落地的关键。",
            ["hallucination · 幻觉", "deterministic validator · 确定性校验"],
        ),
        # 全球与经济 (3)
        (
            "全球与经济",
            "BBC World",
            "https://www.bbc.com/news/world",
            "Global Supply Chains Shift Toward Regional Redundancy",
            "全球供应链加速向区域多元化备份演进",
            "Manufacturers are pairing core Asian hubs with secondary assembly lines to cushion logistics shocks and tariff swings.",
            "制造企业正采用“核心枢纽 + 区域备线”模式，以缓冲物流中断与贸易政策波动带来的冲击。",
            "区域化布局影响硬件价格与跨国就业流向，是理解宏观新闻的重要背景。",
            ["redundancy · 冗余备份", "supply chain · 供应链"],
        ),
        (
            "全球与经济",
            "CNBC Economy",
            "https://www.cnbc.com/economy/",
            "Service Inflation Keeps Central Banks Cautious on Rate Cuts",
            "服务业通胀韧性令主要央行对降息节奏保持审慎",
            "Policymakers weigh slower goods inflation against sticky wages in housing, education, and travel sectors.",
            "政策制定者正在权衡商品价格回落与住房、教育及出行领域工资成本粘性之间的张力。",
            "利率预期会直接反映在美元与日元汇率上，影响跨境订阅与留学预算。",
            ["rate cut · 降息", "sticky inflation · 粘性通胀"],
        ),
        (
            "全球与经济",
            "The Conversation Global",
            "https://theconversation.com/global",
            "Remote Collaboration Changes How International Teams Onboard Graduates",
            "远程协作重塑跨国团队的新人培养方式",
            "Written documentation and async feedback loops are replacing ad-hoc desk shadowing for junior engineers across time zones.",
            "清晰的书面文档与异步反馈流程正在取代口头带教，成为跨时区新人融入的核心方式。",
            "这让精准的英文书面表达与结构化汇报能力比以往更关键。",
            ["async feedback · 异步反馈", "onboarding · 入职融入"],
        ),
        # 科学前沿 (3)
        (
            "科学前沿",
            "Quanta Magazine",
            "https://www.quantamagazine.org/",
            "Why Spaced Practice Outperforms Marathon Cramming in Memory Studies",
            "记忆研究再次验证：间隔复习远胜突击式熬夜刷题",
            "Neuroscience experiments show short delayed retrievals stabilize long-term synaptic pathways far better than repeated passive rereading.",
            "神经科学实验显示，短时、带间隔的主动回忆比连续被动重读更能稳固长期记忆路径。",
            "这也是本项目采用主动输出 + [1, 3, 7, 14, 30] 天复习队列的直接原因。",
            ["retrieval practice · 检索练习", "synaptic plasticity · 突触可塑性"],
        ),
        (
            "科学前沿",
            "ScienceDaily Top Science",
            "https://www.sciencedaily.com/",
            "New Solid-State Electrolytes Target Faster Cold-Weather Charging",
            "新型固态电解质瞄准低温环境快充瓶颈",
            "Lab prototypes maintain ionic conductivity below freezing, pointing toward safer compact batteries for portable devices.",
            "实验室原型在零下温度仍保持良好离子电导率，为更安全的便携设备电池奠定基础。",
            "低温稳定性一直是消费电子与电动出行领域的关键工程难题。",
            ["electrolyte · 电解质", "conductivity · 电导率"],
        ),
        (
            "科学前沿",
            "Nature News",
            "https://www.nature.com/news",
            "Open Research Datasets Accelerate Climate and Ocean Modeling",
            "开放科研数据集加速气候与海洋预测模型迭代",
            "Shared satellite observations help smaller university labs benchmark high-resolution regional forecasts.",
            "共享卫星观测数据让规模较小的高校实验室也能验证高分辨率区域预测模型。",
            "开源与开放数据正在缩短基础研究到实际应用的验证周期。",
            ["benchmark · 基准评测", "open dataset · 开放数据集"],
        ),
        # 日本动态 (3)
        (
            "日本动态",
            "ITmedia AI+",
            "https://www.itmedia.co.jp/aiplus/",
            "国内大学で生成AIを活用した語学・プログラミング演習が拡大",
            "日本高校扩大生成式 AI 在外语与编程实验课中的应用",
            "複数の工学部が、解答をそのまま出すのではなく誤答分析と再挑戦を促す演習設計を導入している。",
            "多所日本大学工学部引入鼓励“错因分析 + 同类题复测”的 AI 辅助教学设计，而非直接给答案。",
            "既提供地道日语 IT 语境表达，也展示了日本高校数字化教学的最新动向。",
            ["演習 · 练习课", "誤答分析 · 错因分析"],
        ),
        (
            "日本动态",
            "Nippon.com",
            "https://www.nippon.com/en/",
            "Japan Expands Multilingual Digital Guides for International Students",
            "日本面向国际学生扩展多语言数字化校园与生活指南",
            "Municipalities and universities are bundling residence procedures, transit tips, and career calendars into unified mobile portals.",
            "日本多地自治体与高校正把在留手续、交通指南和就职日程整合进统一移动端门户。",
            "了解真实日本校园服务词汇有助于日常日语阅读与未来交流准备。",
            ["在留手続き · 在留手续", "自治体 · 地方政府"],
        ),
        (
            "日本动态",
            "Tech in Asia",
            "https://www.techinasia.com/",
            "Japan Semiconductor Talent Programs Draw Cross-Border Partnerships",
            "日本半导体人才培养项目吸引跨国高校与产业合作",
            "Joint lab tracks in Kyushu and Tohoku emphasize clean-room basics, embedded systems, and bilingual engineering literacy.",
            "九州与东北地区的联合实验室课程聚焦洁净室基础、嵌入式系统与双语工程素养。",
            "工程能力与英日双语沟通结合正在成为亚太科技产业链的稀缺竞争力。",
            ["semiconductor · 半导体", "embedded systems · 嵌入式系统"],
        ),
    ]
    articles: list[dict[str, Any]] = []
    for i, (cat, src, url, en_t, zh_t, en_s, zh_s, why, terms) in enumerate(raw):
        articles.append(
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
        )
    return articles


def build_demo_learning_snapshot(run_date: str) -> dict[str, Any]:
    return {
        "date": run_date,
        "listening_minutes": 3,
        "reading_minutes": 12,
        "listening": {
            "title": DEMO_TOEFL_LISTENING["title"],
            "source": "Daily Brief Demo Audio",
            "level": "B2",
            "minutes": 3,
            "url": "https://github.com/Yuazoily/build-your-daily-brief",
            "media_type": "audio",
            "has_transcript": True,
        },
        "listening_options": [
            {
                "title": DEMO_TOEFL_LISTENING["title"],
                "source": "Daily Brief Demo Audio",
                "level": "B2",
                "minutes": 3,
                "url": "https://github.com/Yuazoily/build-your-daily-brief",
                "media_type": "audio",
                "has_transcript": True,
            },
            {
                "title": "How spaced repetition strengthens memory (Demo Link)",
                "source": "TED-Ed (YouTube)",
                "level": "B2",
                "minutes": 5,
                "url": "https://www.youtube.com/@TEDEd",
                "media_type": "video",
                "summary": "Explore authentic academic animations with English captions to build listening stamina.",
            },
            {
                "title": "Clear explanations of science and engineering (Demo Link)",
                "source": "SciShow (YouTube)",
                "level": "B2",
                "minutes": 6,
                "url": "https://www.youtube.com/@SciShow",
                "media_type": "video",
                "summary": "Short science explainers ideal for shadowing natural intonation and verb-noun chunks.",
            },
        ],
        "reading_options": [
            {
                "title": "How active recall turns passive reading into durable fluency",
                "source": "The Conversation",
                "level": "B2-C1",
                "url": "https://theconversation.com/global",
                "summary": "A concise academic explainer on why testing yourself beats highlighting text repeatedly.",
            },
            {
                "title": "Designing distraction-free digital study environments",
                "source": "Smithsonian Magazine",
                "level": "B2",
                "url": "https://www.smithsonianmag.com/",
                "summary": "Evidence-backed habits for maintaining deep focus across mobile and desktop devices.",
            },
        ],
    }


def build_demo(
    output_dir: Path,
    *,
    demo_date: str = "2026-12-25",
    skip_audio: bool = False,
) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    study_pack = fallback_study_pack(demo_date, japanese_level="N5-starter", japanese_week=1)
    study_pack["toefl_listening"] = dict(DEMO_TOEFL_LISTENING)
    study_pack["source"] = "demo"

    learning_snapshot = build_demo_learning_snapshot(demo_date)
    extensive_options = list(learning_snapshot["listening_options"][1:])

    if not skip_audio:
        try:
            study_pack, synthetic_primary = stage_english_toefl_audio(output_dir, study_pack, demo_date)
            if synthetic_primary is not None:
                learning_snapshot["listening"] = synthetic_primary
                learning_snapshot["listening_options"] = [synthetic_primary, *extensive_options]
        except Exception as exc:
            LOGGER.warning("Skipping demo TOEFL audio due to error: %s", exc)
        try:
            study_pack = stage_speaking_interview_audio(output_dir, study_pack, demo_date)
        except Exception as exc:
            LOGGER.warning("Skipping demo speaking audio due to error: %s", exc)
        try:
            study_pack = stage_japanese_audio(output_dir, study_pack)
        except Exception as exc:
            LOGGER.warning("Skipping demo Japanese audio due to error: %s", exc)

    articles = build_demo_news(demo_date)
    market_snapshot = build_demo_market(demo_date)

    # write_local_site expects project_dir / directory
    index_path = write_local_site(
        output_dir.parent,
        output_dir.name,
        demo_date,
        articles,
        market_snapshot,
        learning_snapshot,
        study_pack=study_pack,
        news_takeaways=DEMO_NEWS_TAKEAWAYS,
        asset_base="./",
        demo_mode=True,
        demo_wizard_url="./wizard/",
    )

    wizard_src = PROJECT_DIR / "docs" / "wizard"
    wizard_dst = output_dir / "wizard"
    if wizard_src.is_dir():
        shutil.copytree(wizard_src, wizard_dst)
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")

    LOGGER.info("Interactive demo bundle ready: %s", index_path)
    return index_path


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Build interactive GitHub Pages demo bundle.")
    parser.add_argument("--output", type=Path, default=PROJECT_DIR / "dist_pages")
    parser.add_argument("--date", default="2026-12-25")
    parser.add_argument("--skip-audio", action="store_true", help="Skip edge-tts audio synthesis.")
    args = parser.parse_args(argv)
    build_demo(args.output, demo_date=args.date, skip_audio=args.skip_audio)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
