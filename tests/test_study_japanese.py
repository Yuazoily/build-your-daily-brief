from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch


PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from digest_app.ai_study import (
    READING_REQUIRED_TAGS,
    TOEFL_LISTENING_SPECS,
    _build_japanese_prompt,
    _build_stage1_listening_prompt,
    _build_stage1_reading_prompt,
    _build_stage2_listening_quiz_prompt,
    _build_stage2_reading_quiz_prompt,
    _build_stage2_writing_prompt,
    _call_gemini_with_fallback,
    _coerce_quiz_candidates,
    _expected_reading_tags,
    _extract_valid_jp_builders,
    _extract_valid_jp_clozes,
    _infer_replay_indices_from_quote,
    _is_valid_phonetic_pair,
    _jp_dialogue_uses_unspoken_name,
    _normalize_en_sentence_builder,
    _normalize_en_translation,
    _normalize_ielts_listening,
    _normalize_japanese_pack,
    _normalize_reading_passage,
    _normalize_speaking_interview,
    _normalize_toefl_listening,
    _reading_passage_to_numbered_text,
    _ReadingOverlapIndex,
    _sanitize_listening_question_stem,
    _validate_and_repair_quiz,
    build_word_completion_drill,
    fallback_study_pack,
    generate_daily_study_pack,
    select_en_reading_task_type,
    select_en_writing_task_type,
    select_ielts_listening_part,
    select_toefl_listening_type,
    shuffle_mcq_batch_balanced,
    shuffle_mcq_options,
    validate_toefl_questions,
)
from digest_app.fallback_banks import _READING_PASSAGE_ACADEMIC_FALLBACK
from digest_app.llm_client import call_deepseek_json, call_gemini_json, call_gemini_with_fallback, call_llm_with_fallback
from digest_app.audio_gen import (
    ENGLISH_ACCENT_POOL,
    _mp3_duration_seconds,
    assign_ielts_voices,
    assign_toefl_voices,
    build_silent_mp3_frame,
    extract_jp_drill_texts,
    extract_mp3_frames,
    ielts_tts_rate,
    jp_drill_audio_filename,
    parse_mp3_frame_header,
    stage_english_ielts_audio,
    stage_english_toefl_audio,
    stage_japanese_audio,
    stage_primary_listening_audio,
    stage_speaking_interview_audio,
    stitch_ielts_mp3_segments,
    stitch_toefl_mp3_segments,
    toefl_tts_rate,
)
from digest_app.collector import classify_category, parse_feed
from digest_app.config import AppConfig
from digest_app.deploy import (
    _wrangler_env,
    cloudflare_auth_token_command,
    cloudflare_pages_command,
)
from digest_app.fallback_banks import (
    JAPANESE_WEEK_CURRICULUM,
    JP_ADJ_BANK,
    JP_VERB_BANK,
    _ENGLISH_FALLBACK_BANK,
    _JAPANESE_FALLBACK_BANK,
)
from digest_app.feed_utils import atom_link, child_text, descendant_text, parse_published
from digest_app.learning import (
    extract_article_body,
    extract_keywords,
    extract_transcript_from_html,
    fetch_learning_snapshot,
    fetch_live_site_meta,
    learning_history_items,
    parse_learning_feed,
    select_primary_listening_item,
)
from digest_app.local_site import _market_html, _news_html, _today_panel_html, load_app_script, write_local_site
from digest_app.market import (
    MACRO_SPECS,
    _parse_sina_lines,
    fetch_market_snapshot,
)
from digest_app.network import probe_target
from digest_app.storage import Storage
from digest_app.translation import (
    Translator,
    _split_translation,
    contains_chinese,
    curate_and_translate_articles_with_gemini,
    dedupe_articles_by_category,
    one_sentence_summary,
)
from digest_app.util import canonicalize_url, normalize_title


class StudyJapaneseTests(unittest.TestCase):
    def test_japanese_week_curriculum_and_ui_markers(self) -> None:
        cfg = AppConfig.load(PROJECT_DIR)
        self.assertIn(cfg.learning_japanese_week, {1, 2, 3, 4})

        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            (proj / "config.json").write_text(
                json.dumps(
                    {
                        "sources": [{"name": "S", "url": "https://example.com/rss"}],
                        "learning": {"japanese_week": 9},
                    }
                ),
                encoding="utf-8",
            )
            clamped = AppConfig.load(proj)
            self.assertEqual(clamped.learning_japanese_week, 4)

        for week in (1, 2, 3, 4):
            pack = fallback_study_pack("2026-12-15", "N5-starter", japanese_week=week)
            self.assertEqual(pack["japanese_week"], week)
            self.assertEqual(len(pack["jp_builder"]), 3)
            self.assertEqual(len(pack["jp_particle_cloze"]), 3)

        fb = fallback_study_pack("2026-12-15", "N5-starter", japanese_week=3)
        bad_raw = {
            "jp_builder": [
                {"cn_prompt": "错罗马音", "chunks": ["watashi wa", "gohan", "tabemasu"]},
            ],
            "jp_particle_cloze": [
                {
                    "cn_prompt": "数量不匹配",
                    "template_jp": "私は家___帰ります。",
                    "blanks": [],
                }
            ],
        }
        norm = _normalize_japanese_pack(bad_raw, fb, "N5-starter", japanese_week=3)
        self.assertEqual(norm["jp_builder"], fb["jp_builder"])
        self.assertEqual(norm["jp_particle_cloze"], fb["jp_particle_cloze"])

        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            index_path = write_local_site(
                proj,
                "site",
                "2026-12-15",
                [],
                None,
                None,
                study_pack=fb,
            )
            html = index_path.read_text(encoding="utf-8")
            self.assertIn('data-task-key="jp_grammar"', html)
            self.assertIn("今日 10 项核心打卡", html)
            self.assertIn('id="jp-cheat-drawer"', html)
            self.assertIn('id="jp-conjugation-drill"', html)
            self.assertIn('data-builder-card="0"', html)
            self.assertIn('data-cloze-card="0"', html)
            app_js = next((index_path.parent / "assets").glob("app.*.js")).read_text(encoding="utf-8")
            style_css = next((index_path.parent / "assets").glob("style.*.css")).read_text(encoding="utf-8")
            self.assertIn('"japanese_week": 3', html)
            self.assertIn("5 项任务", html)
            self.assertIn("--correct: #5ebfa8;", style_css)
            self.assertIn("--wrong: #dc8683;", style_css)
            self.assertIn("function isJpDrillVisible()", app_js)
            self.assertIn("function stopDrillPaceBar(", app_js)
            self.assertNotIn("copy-en-draft", html)
            self.assertNotIn("copy-jp-draft", html)
            self.assertNotIn("function copyText(", app_js)
            latest = json.loads(
                (index_path.parent / "latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(latest["japanese_week"], 3)

    def test_jp_builder_strict_order_and_accepted_orders(self) -> None:
        fb = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)["jp_builder"]
        raw = [
            {
                "cn_prompt": "我昨天在食堂和朋友吃了拉面。",
                "prefix_jp": "私は",
                "chunks": ["きのう", "食堂で", "友達と", "ラーメンを"],
                "suffix_jp": "食べました。",
                "star_index": 2,
                "accepted_orders": [
                    ["きのう", "友達と", "食堂で", "ラーメンを"],
                    ["私は", "きのう", "食堂で", "友達と"],  # invalid: wrong chunk multiset
                    ["きのう", "食堂で", "友達と"],  # invalid: wrong length
                ],
            },
            fb[1],
            fb[2],
        ]
        norm, _ = _extract_valid_jp_builders(raw, [], 3)
        self.assertEqual(len(norm), 3)
        self.assertEqual(
            norm[0]["accepted_orders"],
            [["きのう", "友達と", "食堂で", "ラーメンを"]],
        )
        self.assertEqual(norm[0]["star_index"], 2)

        # Verify strict frontend grading logic rejects broken order even if last verb matches
        with tempfile.TemporaryDirectory() as temp_dir:
            site_root = Path(temp_dir)
            html = write_local_site(
                site_root,
                "site",
                "2026-12-16",
                [],
                None,
                None,
                study_pack=fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1),
            ).read_text(encoding="utf-8")
            app_js_files = list((site_root / "site" / "assets").glob("app.*.js"))
            self.assertEqual(len(app_js_files), 1)
            app_js = app_js_files[0].read_text(encoding="utf-8")
        self.assertIn("data-accepted-orders=", html)
        self.assertNotIn("userChunks.slice(0, -1).every", app_js)

    def test_grade_js_dedupe_and_japanese_week_logic(self) -> None:
        node_script = """
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
const src = readFileSync("functions/api/grade.js", "utf8");
assert.ok(src.includes("JP_WEEK_SPECS"));
assert.ok(src.includes("isDuplicateRetest"));
assert.ok(src.includes("calcBigramOverlap"));
const aiCommonSrc = readFileSync("functions/_lib/ai_common.js", "utf8");
assert.ok(aiCommonSrc.includes("deepseek-flash"));
assert.ok(src.includes("gemini-4-hydrogen"));
assert.ok(src.includes("gemini-3.8-flash"));
assert.ok(src.includes("thinkingLevel"));
assert.ok(!src.includes("deepseek-chat"));
assert.ok(!src.includes("gemini-2.5-flash"));
const mod = await import(pathToFileURL("functions/api/grade.js").href);
const helperCode = src.replace(/^import\\s+\\{[\\s\\S]*?\\}\\s+from\\s+["'][^"']+["'];\\s*/gm, "").split("async function callGemini")[0];
const helperUrl = "data:text/javascript;base64," + Buffer.from(
  helperCode + "\\nexport { DEEPSEEK_EN_SYSTEM, EN_SCHEMA, buildEnglishPrompt, buildJapanesePrompt, normalizeCompareText, calcBigramOverlap };",
  "utf8"
).toString("base64");
const helper = await import(helperUrl);
assert.ok(helper.EN_SCHEMA.properties.toefl_score_band);
assert.ok(helper.EN_SCHEMA.properties.rubric_cn);
assert.ok(helper.EN_SCHEMA.required.includes("toefl_score_band"));
assert.ok(helper.EN_SCHEMA.required.includes("rubric_cn"));
assert.ok(helper.DEEPSEEK_EN_SYSTEM.includes("toefl_score_band"));
assert.ok(helper.DEEPSEEK_EN_SYSTEM.includes("rubric_cn"));
const p3 = helper.buildJapanesePrompt({ promptCn: "测试", userDraft: "テスト", reference: "", isRetest: false, japaneseWeek: 3 });
assert.ok(p3.includes("Week 3"));
assert.ok(p3.includes("同骨架换词"));
assert.ok(p3.includes("10–26 个中文字"));
const p3Retest = helper.buildJapanesePrompt({ promptCn: "测试", userDraft: "テスト", reference: "", isRetest: true, japaneseWeek: 3 });
assert.ok(p3Retest.includes('retest_skeleton_cn 与 retest_cn 均必须返回空字符串 ""'));
assert.ok(p3Retest.includes("不再生成新的复测题"));
const enPrompt = helper.buildEnglishPrompt({ promptCn: "测试", userDraft: "test", reference: "", isRetest: false });
const enRetestPrompt = helper.buildEnglishPrompt({ promptCn: "测试", userDraft: "test", reference: "", isRetest: true });
const emailPrompt = helper.buildEnglishPrompt({ promptCn: "申请延期", userDraft: "Could you grant an extension?", reference: "", isRetest: false, taskType: "write_email" });
assert.ok(emailPrompt.includes("Write an Email"));
assert.ok(emailPrompt.includes("礼貌"));
assert.ok(enPrompt.includes("托福 100+"));
assert.ok(enPrompt.includes("Academic Discussion"));
assert.ok(!enPrompt.includes("雅思 7.0"));
assert.ok(enPrompt.includes("指定中文单句/双句的翻译或复测练习"));
assert.ok(enPrompt.includes("不是 120 词完整作文"));
assert.ok(enPrompt.includes("仅按句子级语言质量打分"));
assert.ok(enPrompt.includes("严禁以「篇幅短"));
assert.ok(enPrompt.includes("4.5–5.0"));
assert.ok(enPrompt.includes("同骨架换词"));
assert.ok(enPrompt.includes("12–30 个中文字"));
assert.ok(enRetestPrompt.includes('retest_skeleton_cn 与 retest_cn 均必须返回空字符串 ""'));
assert.ok(enRetestPrompt.includes("不再生成新的复测题"));
const normEn = helper.normalizeGradeResult({
  praise_cn: "不错",
  is_zero_bug: false,
  toefl_score_band: "4.0/5",
  rubric_cn: "切题清晰。",
  bugs: [],
  corrected_en: "Test response.",
  lego_blocks: ["A while B"],
  retest_cn: "新句子测试",
}, "en");
assert.equal(normEn.toefl_score_band, "4.0/5");
assert.equal(normEn.rubric_cn, "切题清晰。");
assert.ok(helper.isDuplicateRetest("我昨天在图书馆看书。", "我昨天在图书馆看书"));
assert.ok(helper.isDuplicateRetest("我昨天在食堂和朋友一起吃拉面。", "我昨天在食堂和朋友一起吃午饭。"));
assert.ok(!helper.isDuplicateRetest("我昨天在图书馆看书。", "明天早上我在咖啡馆喝咖啡。"));

// Runtime check: onRequestPost with is_retest=true clears retest_cn and skips duplicate retest retry
let fetchCalls = 0;
const origFetch = globalThis.fetch;
globalThis.fetch = async () => {
  fetchCalls += 1;
  return new Response(JSON.stringify({
    choices: [{
      message: {
        content: JSON.stringify({
          praise_cn: "主谓一致正确",
          is_zero_bug: false,
          toefl_score_band: "4.0/5",
          rubric_cn: "语义基本忠实。",
          bugs: [{ tag: "① 主谓一致", original: "have", fix: "has", reason_cn: "单数主语配 has" }],
          corrected_en: "The student has a book.",
          lego_blocks: ["S + has + O"],
          retest_cn: "那个学生有一本书。",
        }),
      },
    }],
  }), { status: 200, headers: { "Content-Type": "application/json" } });
};
try {
  const req = new Request("https://example.com/api/grade", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      mode: "en",
      prompt_cn: "那个学生有一本书。",
      user_draft: "The student have a book.",
      is_retest: true,
    }),
  });
  const res = await mod.onRequestPost({
    request: req,
    env: { DEEPSEEK_API_KEY: "test-key" },
  });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.result.retest_cn, "");
  assert.equal(fetchCalls, 1);
} finally {
  globalThis.fetch = origFetch;
}
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", node_script],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_japanese_phonetics_validator_week1_cleanup_and_kuru_drill(self) -> None:
        self.assertTrue(_is_valid_phonetic_pair("促音", "きって", "きて"))
        self.assertTrue(_is_valid_phonetic_pair("长音", "びーる", "びる"))
        self.assertTrue(_is_valid_phonetic_pair("长音", "とおり", "とり"))
        self.assertFalse(_is_valid_phonetic_pair("促音", "きっさてん", "きさ"))
        self.assertFalse(_is_valid_phonetic_pair("促音", "がっこう", "かこ"))
        self.assertFalse(_is_valid_phonetic_pair("促音", "さっか", "さこ"))

        for entry in _JAPANESE_FALLBACK_BANK:
            for phon in entry["jp_phonetics"]:
                self.assertTrue(
                    _is_valid_phonetic_pair(phon["pair_type"], phon["target_kana"], phon["distractor_kana"]),
                    msg=f"Invalid fallback phonetic pair: {phon}",
                )

        fb = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)
        bad_phon_raw = {
            "jp_phonetics": [
                {
                    "pair_type": "促音",
                    "target_word": "喫茶店",
                    "target_kana": "きっさてん",
                    "distractor_word": "記者",
                    "distractor_kana": "きさ",
                }
            ]
        }
        guarded = _normalize_japanese_pack(bad_phon_raw, fb, "N5-starter", japanese_week=1)
        self.assertEqual(guarded["jp_phonetics"], fb["jp_phonetics"])

        # Verify modules buildDrillChoices avoids 來て / 来て(きて) collision for 来る
        node_script = """
import { readdirSync, readFileSync } from "node:fs";
const _readBundle = () => {
  const dir = "digest_app/web_assets/modules";
  const files = readdirSync(dir).filter((f) => f.endsWith(".js")).sort();
  return files.map((f) => readFileSync(`${dir}/${f}`, "utf8")).join("\\n");
};
import assert from "node:assert/strict";
const js = _readBundle();
const start = js.indexOf("function shuffleCopy(");
const end = js.indexOf("function updateDrillStatsUI(");
const fnCode = js.slice(start, end);
const kuru = { dict: "来る", kana: "くる", cn: "来", grp: "三类", masu: "来ます(きます)", masen: "来ません(きません)", mashita: "来ました(きました)", te: "来て(きて)", nai: "来ない(こない)", ta: "来た(きた)" };
const mod = await import("data:text/javascript;base64," + Buffer.from(
  "const JP_VERB_BANK = [" + JSON.stringify(kuru) + "];\\nconst JP_ADJ_BANK = [];\\nconst pickRand = (a) => a[0];\\n" + fnCode + "\\nexport { buildDrillChoices, stripReadingHint };",
  "utf8"
).toString("base64"));
const cTe = mod.buildDrillChoices(kuru.te, ["来て", "来って", "来んで", "来いて", kuru.ta, kuru.nai], [kuru.masu, kuru.masen, kuru.mashita]);
assert.equal(cTe.length, 4);
assert.equal(new Set(cTe.map(mod.stripReadingHint)).size, 4);
const cNai = mod.buildDrillChoices(kuru.nai, [kuru.masen, kuru.te, kuru.ta, "来ない"], [kuru.masu, kuru.masen, kuru.mashita]);
assert.equal(cNai.length, 4);
assert.equal(new Set(cNai.map(mod.stripReadingHint)).size, 4);
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", node_script],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_round3_jp_builder_swappable_groups(self) -> None:
        raw = [
            {
                "cn_prompt": "我昨天在食堂和朋友一起吃了拉面。",
                "prefix_jp": "私は",
                "chunks": ["きのう", "食堂で", "友達と", "ラーメンを"],
                "suffix_jp": "食べました。",
                "swappable_groups": [
                    ["きのう", "食堂で", "友達と"],
                    ["不存在", "きのう"],  # invalid: not in chunks
                    ["きのう", "きのう"],  # invalid: duplicate
                ],
                "accepted_orders": [],
            },
            {
                "cn_prompt": "助词分离防护",
                "prefix_jp": "私は",
                "chunks": ["食堂", "で", "本を", "読みます"],
                "suffix_jp": "。",
                "swappable_groups": [
                    ["食堂", "で"],  # invalid: contains bare particle + splits noun+particle
                ],
            },
            {
                "cn_prompt": "缺失swappable_groups兼容",
                "prefix_jp": "弟は",
                "chunks": ["駅で", "切符を", "買って", "電車に"],
                "suffix_jp": "乗ります。",
            },
        ]
        norm, _ = _extract_valid_jp_builders(raw, [], 3)
        self.assertEqual(norm[0]["swappable_groups"], [["きのう", "食堂で", "友達と"]])
        self.assertEqual(norm[1]["swappable_groups"], [])
        self.assertEqual(norm[2]["swappable_groups"], [])

        with tempfile.TemporaryDirectory() as td:
            html = write_local_site(
                Path(td),
                "site",
                "2026-12-16",
                [],
                None,
                None,
                study_pack=fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1),
            ).read_text(encoding="utf-8")
        self.assertIn("data-swappable-groups=", html)

    def test_round3_jp_dialogue_blind_speaker_and_naturalness(self) -> None:
        fb_pack = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)
        silent_lines = [
            {"speaker": "李", "jp_plain": "こんにちは、どこへ行きますか。", "cn": "你好，去哪里？"},
            {"speaker": "佐藤", "jp_plain": "一階の店でパンを買います。", "cn": "在一楼店里买面包。"},
        ]
        # 1) Unspoken name in question MUST be rejected
        bad_q = [
            {
                "question": "李さんは何をしますか。",
                "options": ["パンを買います", "家に帰ります", "図書館へ行きます", "電車に乗ります"],
                "answer_index": 0,
            },
            {
                "question": "店はどの階にありますか。",
                "options": ["一階", "二階", "三階", "四階"],
                "answer_index": 0,
            },
        ]
        self.assertTrue(_jp_dialogue_uses_unspoken_name(silent_lines, bad_q))
        with self.assertLogs("digest_app.ai_study", level="WARNING"):
            norm_rejected = _normalize_japanese_pack(
                {"jp_dialogue": {"title": "パン屋", "scene_cn": "买面包", "lines": silent_lines, "questions": bad_q}},
                fb_pack,
                "N5-starter",
            )
        self.assertNotIn("李さんは何をしますか。", [q["question"] for q in norm_rejected["jp_dialogue"]["questions"]])

        # 2) Using generic 男の人 / 女の人 without unspoken names MUST pass
        role_q = [
            {
                "question": "女の人は何を買いますか。",
                "options": ["パン", "お茶", "本", "切符"],
                "answer_index": 0,
            },
            {
                "question": "店はどこにありますか。",
                "options": ["一階", "二階", "駅前", "図書館"],
                "answer_index": 0,
            },
        ]
        self.assertFalse(_jp_dialogue_uses_unspoken_name(silent_lines, role_q))
        norm_role = _normalize_japanese_pack(
            {"jp_dialogue": {"title": "パン屋", "scene_cn": "买面包", "lines": silent_lines, "questions": role_q}},
            fb_pack,
            "N5-starter",
        )
        self.assertEqual(norm_role["jp_dialogue"]["questions"][0]["question"], "女の人は何を買いますか。")

        # 3) Explicitly self-introduced name in line 0 allows naming in question
        named_lines = [
            {"speaker": "李", "jp_plain": "こんにちは、李です。一階の店でパンを売っています。", "cn": "你好，我是小李。一楼店里在卖面包。"},
            {"speaker": "A", "jp_plain": "そうですか、ありがとうございます。", "cn": "这样啊，谢谢。"},
        ]
        self.assertFalse(_jp_dialogue_uses_unspoken_name(named_lines, bad_q))

        # 4) Prompt asserts blind-listening speaker rule & natural shop phrasing
        jp_prompt = _build_japanese_prompt("2026-12-16", "N5-starter", japanese_week=1)
        self.assertIn("男の人 / 女の人", jp_prompt)
        self.assertIn("パンを売っています", jp_prompt)
        self.assertIn("文の組み立て", jp_prompt)
        self.assertIn("star_index", jp_prompt)

        # 5) Audio voice assignment preserves distinct Nanami (female) / Keita (male) voices even when male speaks first
        recorded_voices: list[tuple[str, str]] = []
        v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x33" * (144 - 4)

        class _FakeJpComm:
            def __init__(self, text: str, voice: str) -> None:
                recorded_voices.append((text, voice))

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(v2_frame * 15)

        gender_pack = {
            "jp_dialogue": {
                "title": "性别声线区分",
                "scene_cn": "校园对话",
                "lines": [
                    {"speaker": "男の人", "jp_plain": "すみません、この店はパンを売っていますか。", "segments": [{"text": "すみません、この店はパンを売っていますか。", "ruby": ""}], "cn": "请问这家店卖面包吗？"},
                    {"speaker": "女の人", "jp_plain": "はい、一階で買えますよ。", "segments": [{"text": "はい、一階で買えますよ。", "ruby": ""}], "cn": "是的，一楼就能买到哦。"},
                ],
                "questions": [],
                "particles": [],
            },
            "jp_phonetics": [],
            "jp_translation": [],
            "jp_builder": [],
            "jp_particle_cloze": [],
        }
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeJpComm})
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                stage_japanese_audio(proj / "site", gender_pack)
        self.assertEqual(recorded_voices[0][1], "ja-JP-KeitaNeural")
        self.assertEqual(recorded_voices[1][1], "ja-JP-NanamiNeural")

    def test_jp_translation_14d_dedupe_and_jp_drill_round_dedupe(self) -> None:
        from digest_app.ai_study import (
            _normalize_jp_prompt_key,
            extract_recent_jp_history,
        )

        # 1) Normalization treats trailing punctuation / 吗 / 呢 as equivalent near-duplicates
        self.assertEqual(
            _normalize_jp_prompt_key("我在大学学习日语。"),
            _normalize_jp_prompt_key(" 我在大学学习日语吗？ "),
        )
        recent_hist = extract_recent_jp_history(
            [
                {"jp_translation": [{"cn_prompt": "我在大学学习日语。"}, {"cn_prompt": "我在大学学习日语吗？"}]},
                {"jp_translation": [{"cn_prompt": "我每天早上在宿舍喝咖啡。"}]},
            ]
        )
        recent = [item["cn_prompt"] for item in recent_hist]
        self.assertEqual(len(recent), 2)

        # Prompt includes avoid list
        prompt = _build_japanese_prompt("2026-12-20", "N5-starter", japanese_week=1, recent_jp_prompts=recent)
        self.assertIn("DEDUPLICATION RULE (LAST 14 DAYS)", prompt)
        self.assertIn("我在大学学习日语。", prompt)

        # Fallback skips recent normalized prompts
        base_fb = fallback_study_pack("2026-12-20", "N5-starter", japanese_week=1)
        blocked_prompts = [item["cn_prompt"].rstrip("。") + "吗？" for item in base_fb["jp_translation"]]
        deduped_fb = fallback_study_pack(
            "2026-12-20",
            "N5-starter",
            japanese_week=1,
            recent_jp_prompts=blocked_prompts,
        )
        blocked_keys = {_normalize_jp_prompt_key(p) for p in blocked_prompts}
        for item in deduped_fb["jp_translation"]:
            self.assertNotIn(_normalize_jp_prompt_key(item["cn_prompt"]), blocked_keys)

        # Storage recent_study_packs respects before_date and days limit
        with tempfile.TemporaryDirectory() as td:
            st = Storage(Path(td) / "test.db")
            try:
                st.save_study_pack("2026-12-18", {"jp_translation": [{"cn_prompt": "旧句一。"}]})
                st.save_study_pack("2026-12-19", {"jp_translation": [{"cn_prompt": "旧句二。"}]})
                st.save_study_pack("2026-12-20", {"jp_translation": [{"cn_prompt": "今天。"}]})
                packs = st.recent_study_packs("2026-12-20", days=14)
                self.assertEqual(len(packs), 2)
                self.assertEqual([x["cn_prompt"] for x in extract_recent_jp_history(packs)], ["旧句二。", "旧句一。"])
            finally:
                st.close()

        # 2) Verify jp_drill without-replacement selection + 7-day seen avoidance + wrong-answer retry
        node_check = """
import { readdirSync, readFileSync } from "node:fs";
const _readBundle = () => {
  const dir = "digest_app/web_assets/modules";
  const files = readdirSync(dir).filter((f) => f.endsWith(".js")).sort();
  return files.map((f) => readFileSync(`${dir}/${f}`, "utf8")).join("\\n");
};
import assert from "node:assert/strict";
const src = _readBundle();
assert.ok(src.includes("drillKey: `${v.dict}::${sp.target}`"));
assert.ok(src.includes("function buildDedupedDrillRound("));
assert.ok(src.includes("recordDrillOutcome(q.drillKey, isOk)"));
assert.ok(src.includes("db_jp_drill_history"));
assert.ok(!src.includes("Array.from({ length: 10 }, () => buildDrillQuestion(jpDrillWeek))"));
const m = src.match(/function buildDedupedDrillRound\\(weekMode, count = 10\\) \\{[\\s\\S]*?\\n    \\}/);
assert.ok(m, "buildDedupedDrillRound not found");
const pool = [
  { drillKey: "食べる::ます形", prompt: "食べる", target: "ます形" },
  { drillKey: "飲む::ます形", prompt: "飲む", target: "ます形" },
  { drillKey: "行く::ます形", prompt: "行く", target: "ます形" },
];
let idx = 0;
const fakeBuild = () => pool[idx++ % pool.length];
const hist = { seen: { "食べる::ます形": "2026-12-19", "飲む::ます形": "2026-12-19" }, wrong: { "飲む::ます形": true } };
const fn = new Function("loadDrillHistory", "buildDrillQuestion", m[0] + "; return buildDedupedDrillRound;")(
  () => hist,
  fakeBuild
);
const round = fn(1, 2);
assert.equal(round.length, 2);
assert.equal(new Set(round.map((q) => q.drillKey)).size, 2);
// 飲む was marked wrong so it MUST be preferred alongside unseen 行く before seen-correct 食べる
assert.deepEqual(new Set(round.map((q) => q.drillKey)), new Set(["飲む::ます形", "行く::ます形"]));
console.log("JP_DRILL_DEDUPE_OK");
"""
        proc = subprocess.run(["node", "--input-type=module", "-e", node_check], capture_output=True, text=True, check=True)
        self.assertIn("JP_DRILL_DEDUPE_OK", proc.stdout)

    def test_jp_near_duplicate_detection_theme_rotation_and_14d_pool_diversity(self) -> None:
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_TRANSLATION_POOL,
            _is_jp_near_duplicate,
            _select_jp_daily_theme,
            extract_recent_jp_history,
        )

        # 1) Spaceless Japanese near-duplicates caught; unrelated polite sentences NOT false-positived
        self.assertTrue(
            _is_jp_near_duplicate(
                "我每天坐公交去公司。",
                "私は毎日バスで会社へ行きます。",
                "我每天坐电车去大学。",
                "私は毎日電車で大学へ行きます。",
            )
        )
        self.assertTrue(
            _is_jp_near_duplicate(
                "明天下午在图书馆和朋友一起学英语。",
                "明日の午後、図書館で友達と英語を勉強します。",
                "今天下午在教室和朋友一起学日语。",
                "今日の午後、教室で友達と日本語を勉強します。",
            )
        )
        # Chinese-side near-duplicate caught even with different Japanese phrasing
        self.assertTrue(
            _is_jp_near_duplicate(
                "我明天早上八点去医院看医生。",
                "あした朝八時に病院で診察を受けます。",
                "我明天早上八点去诊所看医生。",
                "翌朝八時ごろクリニックへ行きます。",
            )
        )
        # Unrelated sentences sharing only basic particles / polite endings pass cleanly
        self.assertFalse(
            _is_jp_near_duplicate(
                "我每天坐电车去大学。",
                "私は毎日電車で大学へ行きます。",
                "下午好像要下雨，出门最好带把折叠伞。",
                "午後は雨が降りそうなので、折りたたみ傘を持っていったほうがいいです。",
            )
        )
        self.assertFalse(
            _is_jp_near_duplicate(
                "晚饭用平底锅炒了卷心菜和胡萝卜。",
                "夕飯にフライパンでキャベツとニンジンを炒めました。",
                "美术馆的展厅里禁止开启闪光灯拍照。",
                "美術館の展示室ではフラッシュを使って撮影してはいけません。",
            )
        )

        # 2) Entire expanded fallback pool has >=30 items and ZERO pairwise near-duplicate collisions
        self.assertGreaterEqual(len(_JP_TRANSLATION_POOL), 30)
        for i in range(len(_JP_TRANSLATION_POOL)):
            for j in range(i + 1, len(_JP_TRANSLATION_POOL)):
                _, a = _JP_TRANSLATION_POOL[i]
                _, b = _JP_TRANSLATION_POOL[j]
                self.assertFalse(
                    _is_jp_near_duplicate(
                        a["cn_prompt"],
                        a["polite_jp"],
                        b["cn_prompt"],
                        b["polite_jp"],
                        cand_casual=a.get("casual_jp", ""),
                        other_casual=b.get("casual_jp", ""),
                    ),
                    f"JP fallback pool near-dup collision: {a['cn_prompt']} <> {b['cn_prompt']}",
                )

        # 3) 14-day consecutive fallback simulation yields 28 unique, non-near-duplicate items
        history_packs: list[dict] = []
        seen_items: list[dict] = []
        start_d = date(2026, 12, 1)
        for offset in range(14):
            d_str = (start_d + timedelta(days=offset)).isoformat()
            recent_hist = extract_recent_jp_history(list(reversed(history_packs)))
            pack = fallback_study_pack(
                d_str,
                "N5-starter",
                japanese_week=1,
                recent_jp_history=recent_hist,
            )
            self.assertEqual(len(pack["jp_translation"]), 2)
            for item in pack["jp_translation"]:
                for prev in seen_items:
                    self.assertFalse(
                        _is_jp_near_duplicate(
                            item["cn_prompt"],
                            item["polite_jp"],
                            prev["cn_prompt"],
                            prev["polite_jp"],
                        ),
                        f"14-day collision on {d_str}: {item['cn_prompt']} <> {prev['cn_prompt']}",
                    )
                seen_items.append(item)
            history_packs.append(pack)
        self.assertEqual(len(seen_items), 28)

        # 4) Prompt rotates daily themes across consecutive days and includes JP history avoid list
        t1 = _select_jp_daily_theme("2026-12-20")
        t2 = _select_jp_daily_theme("2026-12-21")
        self.assertNotEqual(t1["label"], t2["label"])
        recent_hist = extract_recent_jp_history(
            [
                {
                    "jp_translation": [
                        {
                            "cn_prompt": "我每天坐电车去大学。",
                            "polite_jp": "私は毎日電車で大学へ行きます。",
                            "casual_jp": "毎日電車で大学へ行く。",
                        }
                    ]
                }
            ]
        )
        jp_prompt = _build_japanese_prompt(
            "2026-12-21",
            "N5-starter",
            japanese_week=1,
            recent_jp_history=recent_hist,
        )
        self.assertIn("Active Daily Scene Rotation:", jp_prompt)
        self.assertIn(t2["label"], jp_prompt)
        self.assertIn("DEDUPLICATION RULE (LAST 14 DAYS)", jp_prompt)
        self.assertIn("私は毎日電車で大学へ行きます。", jp_prompt)
        self.assertIn("DO NOT default to overused clichés", jp_prompt)

        # 5) _normalize_japanese_pack filters AI near-dups (cross-day & intra-day) and tops up cleanly
        fb = fallback_study_pack("2026-12-21", "N5-starter", japanese_week=1)
        ai_raw = {
            "jp_translation": [
                {
                    # Near-duplicate of recent history (swapped 電車/大学 -> バス/会社)
                    "cn_prompt": "我每天坐公交去公司。",
                    "polite_jp": "私は毎日バスで会社へ行きます。",
                    "casual_jp": "毎日バスで会社へ行く。",
                    "hints": [],
                },
                {
                    # Valid fresh item
                    "cn_prompt": "我在邮局给京都的阿姨寄了一本相册。",
                    "polite_jp": "郵便局から京都の叔母にアルバムを一冊送りました。",
                    "casual_jp": "郵便局から京都の叔母にアルバムを送った。",
                    "hints": ["邮局 ゆうびんきょく"],
                },
                {
                    # Intra-day near-duplicate of the valid fresh item
                    "cn_prompt": "我在邮局给大阪的叔叔寄了一本书。",
                    "polite_jp": "郵便局から大阪の叔父に本を一冊送りました。",
                    "casual_jp": "郵便局から大阪の叔父に本を送った。",
                    "hints": [],
                },
            ],
            "jp_builder": [
                {
                    "cn_prompt": "昨天在食堂吃了拉面。",
                    "prefix_jp": "私は",
                    "chunks": ["きのう", "食堂で", "ラーメン", "を"],
                    "suffix_jp": "食べました。",
                },
                {
                    "cn_prompt": "我想在邮局买邮票寄明信片。",
                    "prefix_jp": "郵便局で",
                    "chunks": ["切手を", "買って", "手紙を", "送り"],
                    "suffix_jp": "ます。",
                },
                {
                    "cn_prompt": "明天去泳池游泳锻炼身体。",
                    "prefix_jp": "あした",
                    "chunks": ["プールで", "一時間", "楽しく", "泳ぎ"],
                    "suffix_jp": "ます。",
                },
            ],
        }
        builder_hist = extract_recent_jp_history(
            [
                {
                    "jp_builder": [
                        {
                            "cn_prompt": "我昨天在食堂和朋友一起吃了拉面。",
                            "prefix_jp": "私は",
                            "chunks": ["きのう", "食堂で", "友達と", "ラーメンを"],
                            "suffix_jp": "食べました。",
                        }
                    ]
                }
            ]
        )
        norm = _normalize_japanese_pack(
            ai_raw,
            fb,
            "N5-starter",
            japanese_week=1,
            run_date="2026-12-21",
            recent_jp_history=recent_hist,
            recent_builder_history=builder_hist,
        )
        self.assertEqual(len(norm["jp_translation"]), 2)
        self.assertEqual(norm["jp_translation"][0]["cn_prompt"], "我在邮局给京都的阿姨寄了一本相册。")
        # Second item topped up from pool must NOT be near-dup of either history or item 0
        self.assertFalse(
            _is_jp_near_duplicate(
                norm["jp_translation"][1]["cn_prompt"],
                norm["jp_translation"][1]["polite_jp"],
                recent_hist[0]["cn_prompt"],
                recent_hist[0]["polite_jp"],
            )
        )
        self.assertFalse(
            _is_jp_near_duplicate(
                norm["jp_translation"][1]["cn_prompt"],
                norm["jp_translation"][1]["polite_jp"],
                norm["jp_translation"][0]["cn_prompt"],
                norm["jp_translation"][0]["polite_jp"],
            )
        )
        # Near-duplicate builder item was skipped and replaced with a fallback item
        self.assertEqual(len(norm["jp_builder"]), 3)
        self.assertNotIn("昨天在食堂吃了拉面。", [b["cn_prompt"] for b in norm["jp_builder"]])

    def test_jp_cross_section_unified_dedupe_and_108_item_fallback_audit(self) -> None:
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_TRANSLATION_POOL,
            _is_jp_near_duplicate,
            _jp_section_text_triple,
            extract_recent_jp_history,
        )
        from digest_app.fallback_banks import (
            _JP_BUILDER_FALLBACK_BY_WEEK,
            _JP_CLOZE_FALLBACK_BY_WEEK,
        )

        # 1) Same-day cross-section chained dedupe: builder/cloze colliding with today's translation/builder
        fb = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=1)
        ai_raw = {
            "jp_translation": [
                {
                    "cn_prompt": "我打算周末在阳台上种两盆薄荷。",
                    "polite_jp": "週末にベランダでミントを二鉢育てるつもりです。",
                    "casual_jp": "週末にベランダでミントを二鉢育てるつもり。",
                    "hints": [],
                },
                {
                    "cn_prompt": "昨晚的雷雨把窗台上的花盆吹倒了。",
                    "polite_jp": "昨夜の雷雨で窓辺の植木鉢が倒れてしまいました。",
                    "casual_jp": "昨夜の雷雨で窓辺の植木鉢が倒れちゃった。",
                    "hints": [],
                },
            ],
            "jp_builder": [
                {
                    # Collides with today's jp_translation[0]
                    "cn_prompt": "我打算周末在阳台种两盆薄荷。",
                    "prefix_jp": "週末に",
                    "chunks": ["ベランダで", "ミントを", "二鉢", "育て"],
                    "suffix_jp": "るつもりです。",
                },
                {
                    # Unique builder item
                    "cn_prompt": "哥哥在车库里修好了旧自行车。",
                    "prefix_jp": "兄は",
                    "chunks": ["車庫で", "古い", "自転車を", "直し"],
                    "suffix_jp": "ました。",
                },
                {
                    # Unique builder item
                    "cn_prompt": "阿姨给我寄了一箱新鲜蜜柑。",
                    "prefix_jp": "叔母が",
                    "chunks": ["新鮮な", "みかんを", "一箱", "送って"],
                    "suffix_jp": "くれました。",
                },
            ],
            "jp_particle_cloze": [
                {
                    # Collides with today's jp_translation[1]
                    "cn_prompt": "昨晚的雷雨把窗台上的花盆吹倒了。",
                    "template_jp": "昨夜の雷雨___窓辺の植木鉢___倒れてしまいました。",
                    "blanks": [
                        {"options": ["で", "に", "を"], "answer": "で"},
                        {"options": ["が", "を", "は"], "answer": "が"},
                    ],
                },
                {
                    # Collides with today's surviving jp_builder item
                    "cn_prompt": "哥哥在车库里修好了旧自行车。",
                    "template_jp": "兄はガレージ___古い自転車___直しました。",
                    "blanks": [
                        {"options": ["で", "に", "へ"], "answer": "で"},
                        {"options": ["を", "が", "に"], "answer": "を"},
                    ],
                },
                {
                    # Unique cloze item
                    "cn_prompt": "请在发票背面签上你的名字。",
                    "template_jp": "レシートの裏___名前___サインしてください。",
                    "blanks": [
                        {"options": ["に", "で", "を"], "answer": "に"},
                        {"options": ["を", "が", "に"], "answer": "を"},
                    ],
                },
            ],
        }
        norm = _normalize_japanese_pack(ai_raw, fb, "N5-starter", japanese_week=1, run_date="2026-12-22")
        today_all = (
            [_jp_section_text_triple("jp_translation", x) for x in norm["jp_translation"]]
            + [_jp_section_text_triple("jp_builder", x) for x in norm["jp_builder"]]
            + [_jp_section_text_triple("jp_particle_cloze", x) for x in norm["jp_particle_cloze"]]
        )
        self.assertEqual(len(today_all), 8)
        self.assertNotIn("我打算周末在阳台种两盆薄荷。", [b["cn_prompt"] for b in norm["jp_builder"]])
        self.assertNotIn("昨晚的雷雨把窗台上的花盆吹倒了。", [c["cn_prompt"] for c in norm["jp_particle_cloze"]])
        self.assertNotIn("哥哥在车库里修好了旧自行车。", [c["cn_prompt"] for c in norm["jp_particle_cloze"]])
        for i in range(len(today_all)):
            for j in range(i + 1, len(today_all)):
                self.assertFalse(
                    _is_jp_near_duplicate(
                        today_all[i][0], today_all[i][1], today_all[j][0], today_all[j][1],
                        cand_casual=today_all[i][2], other_casual=today_all[j][2],
                    ),
                    f"Same-day cross-section collision: {today_all[i]} <> {today_all[j]}",
                )

        # 2) Cross-day cross-section dedupe: history from jp_translation blocks jp_builder & jp_particle_cloze (and vice versa)
        hist_packs = [
            {
                "jp_translation": [
                    {
                        "cn_prompt": "我打算在周六把冬季大衣送到干洗店。",
                        "polite_jp": "土曜日に冬のコートをクリーニング店へ出すつもりです。",
                        "casual_jp": "土曜に冬のコートをクリーニングへ出すつもり。",
                    }
                ],
                "jp_builder": [
                    {
                        "cn_prompt": "妹妹在厨房里烤了一盘巧克力曲奇。",
                        "prefix_jp": "妹は",
                        "chunks": ["台所で", "チョコ", "クッキーを", "焼き"],
                        "suffix_jp": "ました。",
                    }
                ],
            }
        ]
        unified_hist = extract_recent_jp_history(hist_packs)
        prompt = _build_japanese_prompt("2026-12-23", "N5-starter", japanese_week=1, recent_jp_history=unified_hist)
        self.assertIn("CROSS-SECTION ZERO-REUSE RULE", prompt)
        self.assertIn("ALL JP SECTIONS", prompt)
        self.assertIn("クリーニング店へ出すつもりです", prompt)
        self.assertIn("チョコクッキーを焼きました", prompt)

        cross_day_raw = {
            "jp_translation": [
                {
                    # Collides with yesterday's jp_builder!
                    "cn_prompt": "妹妹在厨房里烤了一盘巧克力曲奇。",
                    "polite_jp": "妹は台所でチョコクッキーを一皿焼きました。",
                    "casual_jp": "妹は台所でチョコクッキーを焼いた。",
                    "hints": [],
                },
                {
                    "cn_prompt": "护士提醒我饭后按时测量体温。",
                    "polite_jp": "看護師に食後きちんと体温を測るよう言われました。",
                    "casual_jp": "看護師に食後体温を測ってと言われた。",
                    "hints": [],
                },
            ],
            "jp_builder": [
                {
                    # Collides with yesterday's jp_translation!
                    "cn_prompt": "我周六打算把冬天的外套拿去干洗店。",
                    "prefix_jp": "土曜日に",
                    "chunks": ["冬の", "コートを", "店へ", "出す"],
                    "suffix_jp": "つもりです。",
                },
                {
                    "cn_prompt": "爸爸在庭院修剪枯黄的玫瑰枝。",
                    "prefix_jp": "父は",
                    "chunks": ["庭で", "枯れた", "バラの枝を", "切り"],
                    "suffix_jp": "ました。",
                },
                {
                    "cn_prompt": "学生们在礼堂排练毕业合唱。",
                    "prefix_jp": "学生たちは",
                    "chunks": ["講堂で", "卒業の", "歌を", "練習"],
                    "suffix_jp": "しています。",
                },
            ],
            "jp_particle_cloze": [],
        }
        norm2 = _normalize_japanese_pack(
            cross_day_raw, fb, "N5-starter", japanese_week=1, run_date="2026-12-23", recent_jp_history=unified_hist
        )
        self.assertNotIn("妹妹在厨房里烤了一盘巧克力曲奇。", [t["cn_prompt"] for t in norm2["jp_translation"]])
        self.assertNotIn("我周六打算把冬天的外套拿去干洗店。", [b["cn_prompt"] for b in norm2["jp_builder"]])

        # 3) Full 108-item fallback pool audit (trans=36, builder=36, cloze=36) & cloze integrity
        all_pool = [("trans", _jp_section_text_triple("jp_translation", item)) for _, item in _JP_TRANSLATION_POOL]
        for w, items in _JP_BUILDER_FALLBACK_BY_WEEK.items():
            self.assertEqual(len(items), 9, f"builder W{w} should have 9 items")
            for item in items:
                all_pool.append((f"builder_W{w}", _jp_section_text_triple("jp_builder", item)))
        for w, items in _JP_CLOZE_FALLBACK_BY_WEEK.items():
            self.assertEqual(len(items), 9, f"cloze W{w} should have 9 items")
            for item in items:
                self.assertEqual(item["template_jp"].count("___"), len(item["blanks"]), f"cloze mismatch: {item}")
                for b in item["blanks"]:
                    self.assertIn(b["answer"], b["options"], f"cloze answer missing from options: {item}")
                all_pool.append((f"cloze_W{w}", _jp_section_text_triple("jp_particle_cloze", item)))
        self.assertGreaterEqual(len(all_pool), 108)
        for i in range(len(all_pool)):
            for j in range(i + 1, len(all_pool)):
                t1, a = all_pool[i]
                t2, b = all_pool[j]
                self.assertFalse(
                    _is_jp_near_duplicate(a[0], a[1], b[0], b[1], cand_casual=a[2], other_casual=b[2]),
                    f"Fallback cross-section collision [{t1}]<> [{t2}]: {a[0]} <> {b[0]}",
                )

        # 4) 3 consecutive days of fallback generation in the same week -> zero collisions across all 24 items
        consec_packs: list[dict] = []
        consec_all: list[tuple[str, str, str]] = []
        for off in range(3):
            d_str = (date(2026, 12, 10) + timedelta(days=off)).isoformat()
            hist = extract_recent_jp_history(list(reversed(consec_packs)))
            p = fallback_study_pack(d_str, "N5-starter", japanese_week=1, recent_jp_history=hist)
            consec_packs.append(p)
            consec_all.extend(_jp_section_text_triple("jp_translation", x) for x in p["jp_translation"])
            consec_all.extend(_jp_section_text_triple("jp_builder", x) for x in p["jp_builder"])
            consec_all.extend(_jp_section_text_triple("jp_particle_cloze", x) for x in p["jp_particle_cloze"])
        self.assertEqual(len(consec_all), 24)
        for i in range(len(consec_all)):
            for j in range(i + 1, len(consec_all)):
                self.assertFalse(
                    _is_jp_near_duplicate(
                        consec_all[i][0], consec_all[i][1], consec_all[j][0], consec_all[j][1],
                        cand_casual=consec_all[i][2], other_casual=consec_all[j][2],
                    ),
                    f"3-day fallback collision: {consec_all[i]} <> {consec_all[j]}",
                )

    def test_jp_2d_matrix_30d_cooldown_targeted_repair_and_observability(self) -> None:
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_GRAMMAR_TARGETS,
            _is_jp_near_duplicate,
            _select_jp_daily_theme,
            _select_jp_grammar_matrix,
            extract_jp_cooldown_words,
        )

        # 1) 2D Theme x Grammar matrix: 24 distinct targets, 8 strictly non-overlapping per day, orthogonal drift
        self.assertGreaterEqual(len(_JP_GRAMMAR_TARGETS), 24)
        m1 = _select_jp_grammar_matrix("2026-12-21")
        m2 = _select_jp_grammar_matrix("2026-12-22")
        flat1 = [g["pattern"] for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in m1[sec]]
        flat2 = [g["pattern"] for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in m2[sec]]
        self.assertEqual(len(flat1), 8)
        self.assertEqual(len(set(flat1)), 8, "Grammar targets within a day must not overlap")
        self.assertNotEqual(flat1, flat2)
        self.assertNotEqual(_select_jp_daily_theme("2026-12-21")["label"], _select_jp_daily_theme("2026-12-22")["label"])

        # 14-day theme x grammar combo pairs are all unique
        combos = set()
        for off in range(14):
            d_str = (date(2026, 12, 1) + timedelta(days=off)).isoformat()
            t = _select_jp_daily_theme(d_str)["label"]
            g = tuple(x["pattern"] for x in _select_jp_grammar_matrix(d_str)["jp_translation"])
            combos.add((t, g))
        self.assertEqual(len(combos), 14)

        # 2) 30-day cooldown word extraction & Prompt injection
        packs_30d = [
            {"jp_translation": [{"cn_prompt": "去图书馆喝咖啡", "polite_jp": "今日、私は図書館でコーヒーを飲みました。"}]},
            {"jp_builder": [{"cn_prompt": "去图书馆看书", "chunks": ["明日", "図書館で", "日本語の本を", "読みます。"]}]},
            {"jp_particle_cloze": [{"cn_prompt": "喜欢咖啡", "template_jp": "コーヒー___好きです。", "blanks": [{"answer": "が", "options": ["が", "を"]}]}]},
            {"jp_translation": [{"cn_prompt": "再喝咖啡", "polite_jp": "午後も図書館でコーヒーを飲みました。"}]},
        ]
        cooldown = extract_jp_cooldown_words(packs_30d, top_k=5)
        self.assertIn("図書館", cooldown)
        self.assertIn("コーヒー", cooldown)
        self.assertNotIn("今日", cooldown)
        self.assertNotIn("明日", cooldown)
        self.assertNotIn("日本語", cooldown)
        self.assertLessEqual(len(cooldown), 5)

        jp_prompt = _build_japanese_prompt(
            "2026-12-21",
            "N5-starter",
            japanese_week=1,
            jp_cooldown_words=cooldown,
        )
        self.assertIn("2D GRAMMAR TARGET MATRIX", jp_prompt)
        self.assertIn(m1["jp_translation"][0]["pattern"], jp_prompt)
        self.assertIn(m1["jp_builder"][0]["pattern"], jp_prompt)
        self.assertIn(m1["jp_particle_cloze"][0]["pattern"], jp_prompt)
        self.assertIn("COOLDOWN WORDS (LAST 30 DAYS)", jp_prompt)
        self.assertIn("図書館", jp_prompt)

        # 3) 1-shot targeted AI repair (success path -> called exactly once, replaces colliding slot without static fallback)
        fb = fallback_study_pack("2026-12-21", "N5-starter", japanese_week=1)
        hist = [
            {"cn_prompt": "我每天坐电车去大学。", "polite_jp": "私は毎日電車で大学へ行きます。", "casual_jp": ""},
        ]
        ai_raw = {
            "jp_translation": [
                # Collides with history
                {"cn_prompt": "我每天坐公交去公司。", "polite_jp": "私は毎日バスで会社へ行きます。", "casual_jp": "毎日バスで会社へ行く。", "hints": []},
                {"cn_prompt": "护士提醒我饭后记得测体温。", "polite_jp": "看護師に食後体温を測るよう注意されました。", "casual_jp": "食後体温を測るよう言われた。", "hints": []},
            ],
            "jp_builder": [
                {"cn_prompt": "妹妹在阳台浇茉莉花。", "prefix_jp": "妹は", "chunks": ["テラスで", "花に", "水を", "やって"], "suffix_jp": "います。"},
                {"cn_prompt": "哥哥在车库修好了旧自行车。", "prefix_jp": "兄は", "chunks": ["車庫で", "古い", "自転車を", "直し"], "suffix_jp": "ました。"},
                {"cn_prompt": "大家在礼堂排练合唱。", "prefix_jp": "みんなは", "chunks": ["講堂で", "合唱の", "歌を", "練習"], "suffix_jp": "しています。"},
            ],
            "jp_particle_cloze": [
                {"cn_prompt": "请在发票背面签名。", "template_jp": "レシートの裏___名前___書いてください。", "blanks": [{"options": ["に", "で"], "answer": "に"}, {"options": ["を", "が"], "answer": "を"}]},
                {"cn_prompt": "我比昨天早起了一小时。", "template_jp": "昨日___一時間早く起きました。", "blanks": [{"options": ["より", "から"], "answer": "より"}]},
                {"cn_prompt": "爸爸决定每周三去游泳。", "template_jp": "父は水曜日___泳ぐことにしました。", "blanks": [{"options": ["に", "で"], "answer": "に"}]},
            ],
        }
        repair_calls: list[str] = []

        def _fake_repair_ok(prompt: str):
            repair_calls.append(prompt)
            return (
                {
                    "jp_translation": [
                        {
                            "cn_prompt": "我打算提前在网上预订周六的展馆门票。",
                            "polite_jp": "土曜日の展示会チケットをネットで予約しておくつもりです。",
                            "casual_jp": "土曜のチケットを予約しておくつもり。",
                            "hints": ["展示会 てんじかい"],
                        }
                    ]
                },
                "mock-repair",
            )

        with self.assertLogs("digest_app.ai_study", level="INFO") as cm:
            norm_ok = _normalize_japanese_pack(
                ai_raw,
                fb,
                "N5-starter",
                japanese_week=1,
                run_date="2026-12-21",
                recent_jp_history=hist,
                jp_cooldown_words=cooldown,
                repair_fn=_fake_repair_ok,
            )
        self.assertEqual(len(repair_calls), 1, "Targeted repair must be called at most once")
        self.assertIn("jp_translation", repair_calls[0])
        self.assertIn("土曜日の展示会チケットをネットで予約しておくつもりです。", [x["polite_jp"] for x in norm_ok["jp_translation"]])
        joined_logs = "\n".join(cm.output)
        self.assertIn("JP dedupe stats (2026-12-21):", joined_logs)
        self.assertIn("translation(blocked=1,repaired=1,fb=0)", joined_logs)

        # 3b) Repair raising exception still degrades gracefully to static fallback pool (max 1 call)
        err_calls: list[int] = []

        def _fake_repair_fail(_prompt: str):
            err_calls.append(1)
            raise RuntimeError("repair timeout")

        with self.assertLogs("digest_app.ai_study", level="INFO") as cm2:
            norm_fb = _normalize_japanese_pack(
                ai_raw,
                fb,
                "N5-starter",
                japanese_week=1,
                run_date="2026-12-21",
                recent_jp_history=hist,
                repair_fn=_fake_repair_fail,
            )
        self.assertEqual(len(err_calls), 1)
        self.assertEqual(len(norm_fb["jp_translation"]), 2)
        self.assertIn("translation(blocked=1,repaired=0,fb=1)", "\n".join(cm2.output))

        # 4) Short-sentence false-positive protection & EN builder leak observability log
        self.assertFalse(
            _is_jp_near_duplicate(
                "早上七点去车站",
                "朝の七時に駅へ行きます。",
                "晚上八点去商店",
                "夜の八時に店へ行きます。",
            )
        )
        self.assertTrue(
            _is_jp_near_duplicate(
                "请把窗开小一点",
                "窓を少し開けてください。",
                "请把窗开大一点",
                "窓を大きく開けてください。",
            )
        )
        leaky_en = [
            {
                "context_en": "Could you tell me when the new lab will open?",
                "fixed_prefix": "We asked",
                "fixed_suffix": "open.",
                "punctuation": ".",
                "chunks": ["when", "the", "new", "lab", "would", "will"],
                "distractor": "will",
                "answer": "We asked when the new lab would open.",
                "explanation_cn": "test",
            }
        ]
        with self.assertLogs("digest_app.ai_study", level="INFO") as cm3:
            en_out = _normalize_en_sentence_builder(leaky_en, [], seed="obs-test")
        self.assertEqual(len(en_out), 5)
        self.assertIn("EN builder stats (obs-test): leak_blocked=1", "\n".join(cm3.output))

    def test_four_live_bug_fixes_noun_overlap_phonetics_rotation_and_balanced_mcq(self) -> None:
        from collections import Counter
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_PHONETICS_POOL,
            _has_same_day_noun_overlap,
            _phonetic_pair_key,
            _select_jp_scene_matrix,
            extract_recent_jp_phonetics_history,
            shuffle_mcq_batch_balanced,
        )

        # 1) Same-day JP scene matrix assigns 4 distinct scenes + shared-noun collision blocks 邮局/包裹
        scenes = _select_jp_scene_matrix("2026-12-22")
        scene_labels = [scenes[k]["label"] for k in ("jp_translation_0", "jp_translation_1", "jp_builder", "jp_particle_cloze")]
        self.assertEqual(len(set(scene_labels)), 4)

        self.assertTrue(
            _has_same_day_noun_overlap(
                "在邮局可以寄包裹。",
                "郵便局で荷物を送ることができます。",
                "周末有时整理包裹，有时去邮局。",
                "週末は荷物を整理したり、郵便局へ行ったりします。",
            )
        )
        self.assertFalse(
            _has_same_day_noun_overlap(
                "在邮局可以寄包裹。",
                "郵便局で荷物を送ることができます。",
                "晚饭用平底锅炒了卷心菜。",
                "夕飯にフライパンでキャベツを炒めました。",
            )
        )
        # Single 3-char word (e.g. 图书馆) must NOT count as 2 disjoint shared nouns
        self.assertFalse(
            _has_same_day_noun_overlap(
                "在图书馆读历史书。",
                "歴史の本を読みました。",
                "在图书馆听英语新闻。",
                "英語のニュースを聞きました。",
            )
        )
        fb = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=4)
        noun_clash_raw = {
            "jp_translation": [
                {
                    "cn_prompt": "在邮局可以寄包裹。",
                    "polite_jp": "郵便局で荷物を送ることができます。",
                    "casual_jp": "郵便局で荷物を送れる。",
                    "hints": [],
                },
                {
                    "cn_prompt": "周末有时整理包裹，有时去邮局。",
                    "polite_jp": "週末は荷物を整理したり、郵便局へ行ったりします。",
                    "casual_jp": "週末は荷物を整理したり郵便局へ行ったりする。",
                    "hints": [],
                },
            ],
        }
        repaired_calls: list[int] = []

        def _repair_noun(_p: str):
            repaired_calls.append(1)
            return {
                "jp_translation": [
                    {
                        "cn_prompt": "晚饭后沿着河边散步了二十分钟。",
                        "polite_jp": "夕飯のあとで川沿いを二十分散歩しました。",
                        "casual_jp": "夕飯の後で川沿いを二十分散歩した。",
                        "hints": [],
                    }
                ]
            }, "mock"

        norm_noun = _normalize_japanese_pack(
            noun_clash_raw, fb, "N5-starter", japanese_week=4, run_date="2026-12-22", repair_fn=_repair_noun
        )
        self.assertEqual(len(repaired_calls), 1)
        self.assertNotIn("周末有时整理包裹，有时去邮局。", [x["cn_prompt"] for x in norm_noun["jp_translation"]])
        self.assertIn("晚饭后沿着河边散步了二十分钟。", [x["cn_prompt"] for x in norm_noun["jp_translation"]])

        # 2) Long/geminate listening pool >= 36 unique pairs & 14 consecutive days zero repetition
        self.assertGreaterEqual(len(_JP_PHONETICS_POOL), 36)
        pool_keys = [_phonetic_pair_key(p["target_kana"], p["distractor_kana"]) for p in _JP_PHONETICS_POOL]
        self.assertEqual(len(pool_keys), len(set(pool_keys)))
        for p in _JP_PHONETICS_POOL:
            self.assertTrue(_is_valid_phonetic_pair(p["pair_type"], p["target_kana"], p["distractor_kana"]))

        phon_packs: list[dict] = []
        seen_phon: set[tuple[str, str]] = set()
        for off in range(14):
            d_str = (date(2026, 12, 1) + timedelta(days=off)).isoformat()
            hist_p = extract_recent_jp_phonetics_history(list(reversed(phon_packs)))
            pk = fallback_study_pack(d_str, "N5-starter", japanese_week=1, recent_phonetics_history=hist_p)
            self.assertEqual(len(pk["jp_phonetics"]), 3)
            types = {x["pair_type"] for x in pk["jp_phonetics"]}
            self.assertEqual(types, {"长音", "促音"}, f"Expected both long and geminate pairs on {d_str}")
            for x in pk["jp_phonetics"]:
                k = _phonetic_pair_key(x["target_kana"], x["distractor_kana"])
                self.assertNotIn(k, seen_phon, f"Repeated phonetic pair {k} on {d_str}")
                seen_phon.add(k)
            phon_packs.append(pk)
        self.assertEqual(len(seen_phon), 42)

        # Prompt injects per-item scene matrix & phonetics avoid list
        pr = _build_japanese_prompt(
            "2026-12-22",
            "N5-starter",
            japanese_week=1,
            recent_phonetics_history=extract_recent_jp_phonetics_history(phon_packs[:1]),
        )
        self.assertIn("PER-ITEM SCENE MATRIX", pr)
        self.assertIn("PHONETICS AVOID LIST", pr)

        # 3) Capped natural English reading MCQ shuffling fixes all-A LLM bias without forcing 1-each
        all_a_qs = [
            {
                "question": f"Q{i + 1}?",
                "options": [f"A. Correct {i + 1}", f"B. Wrong {i + 1}a", f"C. Wrong {i + 1}b", f"D. Wrong {i + 1}c"],
                "answer_index": 0,
                "explanation_cn": f"选项A正确，排除B/C/D。",
            }
            for i in range(4)
        ]
        balanced = shuffle_mcq_batch_balanced(all_a_qs, seed="2026-12-22-read")
        dist = Counter(q["answer_index"] for q in balanced)
        self.assertLessEqual(max(dist.values()), 2)
        for i, q in enumerate(balanced):
            self.assertEqual(q["options"][q["answer_index"]], f"Correct {i + 1}")
            self.assertEqual(q["answer_letter"], chr(65 + q["answer_index"]))
            self.assertIn(f"选项{q['answer_letter']}正确", q["explanation_cn"])

        # Across 20 dates: never > 2 of any letter, and natural repeated-letter batches appear
        has_repeat_batch = False
        for day in range(1, 21):
            batch4 = shuffle_mcq_batch_balanced(all_a_qs, seed=f"2026-12-{day:02d}-read")
            counts4 = Counter(q["answer_index"] for q in batch4)
            self.assertLessEqual(max(counts4.values()), 2)
            if max(counts4.values()) == 2:
                has_repeat_batch = True
            for i, q in enumerate(batch4):
                self.assertEqual(q["options"][q["answer_index"]], f"Correct {i + 1}")
        self.assertTrue(has_repeat_batch, "Expected natural repeated-letter distributions across 20 seeds")

        # 5-question batch also caps any single letter at <= 2 across multiple seeds
        all_a_5 = all_a_qs + [{
            "question": "Q5?",
            "options": ["Correct 5", "Wrong 5a", "Wrong 5b", "Wrong 5c"],
            "answer_index": 0,
            "explanation_cn": "选项A正确。",
        }]
        for day in range(1, 21):
            bal5 = shuffle_mcq_batch_balanced(all_a_5, seed=f"2026-12-{day:02d}-read5")
            self.assertLessEqual(max(Counter(q["answer_index"] for q in bal5).values()), 2)

        # Positional option ("All of the above") is NOT shuffled
        pos_q = [{
            "question": "Which apply?",
            "options": ["First", "Second", "Third", "All of the above"],
            "answer_index": 3,
            "explanation_cn": "选D。",
        }]
        pos_out = shuffle_mcq_batch_balanced(pos_q, seed="pos-test")
        self.assertEqual(pos_out[0]["options"], ["First", "Second", "Third", "All of the above"])
        self.assertEqual(pos_out[0]["answer_index"], 3)

    def test_qa_remediation_week1_grammar_phonetics_cloze_and_en_builder(self) -> None:
        from digest_app.ai_study import (
            _JP_GRAMMAR_TARGETS,
            _normalize_en_sentence_builder,
            _select_deduped_jp_phonetics,
            _select_jp_grammar_matrix,
        )
        from digest_app.fallback_banks import (
            _JP_CLOZE_FALLBACK_BY_WEEK,
            _JP_PHONETICS_EXTRA_FALLBACK,
        )
        from digest_app.local_site import _en_sentence_builder_html, _japanese_panel_html, _jp_cloze_html

        # 1) Week 1 grammar matrix only selects min_week <= 1 targets (no て/ない/N4 leaks)
        self.assertTrue(all("min_week" in g for g in _JP_GRAMMAR_TARGETS))
        w1 = _select_jp_grammar_matrix("2026-12-22", japanese_week=1)
        flat_w1 = [g for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in w1[sec]]
        self.assertEqual(len(flat_w1), 8)
        self.assertEqual(len({g["pattern"] for g in flat_w1}), 8)
        self.assertTrue(all(g["min_week"] <= 1 for g in flat_w1))
        for p in ("〜て", "〜ながら", "〜ことができる", "〜なければならない"):
            self.assertFalse(any(p in g["pattern"] for g in flat_w1), f"Forbidden Week 1 target leaked: {p}")

        # 2) _JP_PHONETICS_EXTRA_FALLBACK sentence-to-target alignment (including 囚人 and マッチ)
        for item in _JP_PHONETICS_EXTRA_FALLBACK:
            sent = item["sample_sentence"]
            self.assertTrue(
                item["target_word"] in sent or item["target_kana"] in sent,
                f"Sample sentence mismatch for {item['target_word']}: {sent}",
            )
        by_word = {item["target_word"]: item for item in _JP_PHONETICS_EXTRA_FALLBACK}
        self.assertIn("囚人", by_word["囚人"]["sample_sentence"])
        self.assertIn("マッチ", by_word["マッチ"]["sample_sentence"])

        # 14-day phonetics selection mixes long/geminate and short/non-geminate targets
        long_or_gem = 0
        short_or_plain = 0
        history: list[tuple[str, str]] = []
        for day in range(1, 15):
            picked = _select_deduped_jp_phonetics(f"2026-12-{day:02d}", history, count=3)
            self.assertEqual(len(picked), 3)
            for p in picked:
                history.append((p["target_kana"], p["distractor_kana"]))
                is_lg = (
                    ("ー" in p["target_kana"] and "ー" not in p["distractor_kana"])
                    or ("っ" in p["target_kana"] and "っ" not in p["distractor_kana"])
                    or (len(p["target_kana"]) > len(p["distractor_kana"]))
                )
                if is_lg:
                    long_or_gem += 1
                else:
                    short_or_plain += 1
        self.assertGreater(long_or_gem, 10)
        self.assertGreater(short_or_plain, 10)

        # 3) jp_particle_cloze options are deterministically shuffled (not always index 0)
        fb_cloze = _JP_CLOZE_FALLBACK_BY_WEEK[1]
        from digest_app.ai_study import _balance_jp_cloze_blanks
        norm_cloze, _ = _extract_valid_jp_clozes(fb_cloze[:3], [], 3, seed="2026-12-22")
        norm_cloze = _balance_jp_cloze_blanks(norm_cloze, "2026-12-22")
        ans_positions = [
            b["options"].index(b["answer"])
            for item in norm_cloze
            for b in item["blanks"]
        ]
        self.assertTrue(any(pos > 0 for pos in ans_positions), "Expected cloze options to be shuffled off index 0")
        rendered_cloze = _jp_cloze_html(fb_cloze[:3], run_date="2026-12-22")
        self.assertIn("data-cloze-opt=", rendered_cloze)

        # Phonetics HTML renders post-answer A/B contrast buttons
        pack = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=1)
        pack["jp_phonetics"][0]["word_audio_path"] = "audio/jp_phon_word_0.mp3"
        pack["jp_phonetics"][0]["distractor_audio_path"] = "audio/jp_phon_dist_0.mp3"
        jp_html = _japanese_panel_html("2026-12-22", pack)
        self.assertIn("听目标词:", jp_html)
        self.assertIn("听干扰词:", jp_html)
        self.assertIn('data-audio-src="audio/jp_phon_dist_0.mp3"', jp_html)

        # 4) en_builder normalization preserves accepted_orders & local_site emits data-en-accepted
        en_items = _normalize_en_sentence_builder(
            [{
                "context_en": "Did you submit the report?",
                "fixed_prefix": "I",
                "chunks": ["yesterday", "sent", "it", "will"],
                "distractor": "will",
                "answer": "I sent it yesterday.",
                "accepted_orders": ["Yesterday I sent it.", "I sent it yesterday."],
            }],
            [],
            seed="2026-12-22",
        )
        self.assertEqual(en_items[0]["accepted_orders"], ["Yesterday I sent it."])
        en_html = _en_sentence_builder_html(en_items[:1])
        self.assertIn("data-en-accepted=", en_html)
        self.assertIn("Yesterday I sent it.", en_html)

    def test_jlpt_jp_builder_granularity_hidden_prompt_and_csp(self) -> None:
        import re
        from digest_app.ai_study import _is_valid_jlpt_chunk
        from digest_app.fallback_banks import _JP_BUILDER_FALLBACK_BY_WEEK

        # 1) All 36 static JLPT fallback items have exact 4 short chunks & star_index=2
        total = 0
        for w, items in _JP_BUILDER_FALLBACK_BY_WEEK.items():
            for item in items:
                total += 1
                self.assertEqual(len(item["chunks"]), 4, f"W{w} not 4 chunks: {item}")
                self.assertEqual(item.get("star_index"), 2, f"W{w} star_index != 2: {item}")
                for ch in item["chunks"]:
                    self.assertTrue(_is_valid_jlpt_chunk(ch), f"W{w} invalid JLPT chunk '{ch}' in {item}")
        self.assertEqual(total, 36)

        # 2) Multi-bunsetsu blobs & non-4-chunk items are strictly rejected by _extract_valid_jp_builders
        bad_candidates = [
            {"cn_prompt": "过长块", "prefix_jp": "", "chunks": ["図書館で本を", "きのう", "借り", "ました"], "suffix_jp": "。"},
            {"cn_prompt": "五块", "prefix_jp": "", "chunks": ["私は", "きのう", "家で", "本を", "読んだ"], "suffix_jp": "。"},
            {"cn_prompt": "三块", "prefix_jp": "", "chunks": ["私は", "本を", "読む"], "suffix_jp": "。"},
        ]
        accepted, blocked = _extract_valid_jp_builders(bad_candidates, [], 3)
        self.assertEqual(accepted, [])
        self.assertEqual(blocked, 3)
        # Single 7-char katakana loanword IS allowed
        self.assertTrue(_is_valid_jlpt_chunk("プログラミング"))
        self.assertFalse(_is_valid_jlpt_chunk("図書館で本を"))

        # 3) Rendered HTML hides cn_prompt pre-answer, renders A-D options & ★ slot, and keeps zero inline JS
        pack = fallback_study_pack("2026-12-23", "N5-starter", japanese_week=1)
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            html_path = write_local_site(proj, "site", "2026-12-23", [], None, None, study_pack=pack)
            html = html_path.read_text(encoding="utf-8")
            self.assertIn("jlpt-builder-frame", html)
            self.assertIn("is-star", html)
            self.assertIn("★", html)
            # Pre-answer area of every card must NOT expose cn_prompt before data-builder-feedback
            for idx, item in enumerate(pack["jp_builder"]):
                c_start = html.index(f'data-builder-card="{idx}"')
                fb_start = html.index(f'data-builder-feedback="{idx}"', c_start)
                fb_end = html.index("</div>", fb_start)
                self.assertNotIn(item["cn_prompt"], html[c_start:fb_start])
                self.assertIn(item["cn_prompt"], html[fb_start:fb_end])
            # Zero inline event handlers & zero inline executable <script> tags
            self.assertIsNone(re.search(r'\bon(click|change|input|submit|load|error)\s*=', html, re.I))
            self.assertEqual(re.findall(r"<script>(.*?)</script>", html, re.S), [])
            for js_file in (proj / "site" / "assets").glob("*.js"):
                chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, check=False)
                self.assertEqual(chk.returncode, 0, msg=chk.stderr)

    def test_jlpt_upgrade_ladder_vocab_reading_qr_and_isolation(self) -> None:
        import re
        import types
        import sys
        from digest_app.ai_study import (
            _is_jp_near_duplicate,
            _is_valid_jlpt_chunk,
            _jp_section_text_triple,
            _normalize_jp_quick_response,
            _sanitize_jp_ruby_segments,
            fallback_study_pack,
            select_jp_listening_mode,
            select_jp_reading_mode,
        )
        from digest_app.audio_gen import stage_japanese_audio
        from digest_app.fallback_banks import (
            _JP_N4_BUILDER_FALLBACK,
            _JP_N4_CLOZE_FALLBACK,
            _JP_N4_TRANSLATION_FALLBACK,
            _JP_QUICK_RESPONSE_FALLBACK_BY_TIER,
            _JP_READING_FALLBACK_BY_TIER,
            _JP_VOCAB_FALLBACK_BY_TIER,
            resolve_jp_stage,
        )
        from digest_app.local_site import write_local_site

        # 1) Level ladder & weekday rotations
        self.assertEqual(resolve_jp_stage("N5-starter", 1)["stage_key"], "N5-W1")
        self.assertEqual(resolve_jp_stage("N5-starter", 4)["next_stage_label"], "JLPT N4 · 基础进阶档")
        self.assertEqual(resolve_jp_stage("N4", 1)["tier"], "N4")
        self.assertEqual(resolve_jp_stage("N3-bridge", 1)["tier"], "N3")
        self.assertEqual(resolve_jp_stage("N3", 4)["next_stage_label"], "")
        # 2026-12-21 Mon -> dialogue/short_passage; 2026-12-22 Tue -> quick_response/info_retrieval
        self.assertEqual(select_jp_listening_mode("2026-12-21"), "dialogue")
        self.assertEqual(select_jp_reading_mode("2026-12-21"), "short_passage")
        self.assertEqual(select_jp_listening_mode("2026-12-22"), "quick_response")
        self.assertEqual(select_jp_reading_mode("2026-12-22"), "info_retrieval")

        # 2) Ruby sanitizer strips non-kanji ruby & falls back cleanly on malformed input
        sanitized = _sanitize_jp_ruby_segments(
            [{"text": "学校", "ruby": "がっこう"}, {"text": "へ", "ruby": "WRONG"}, {"text": "行く", "ruby": "い"}],
            "学校へ行く",
        )
        self.assertEqual(sanitized[0]["ruby"], "がっこう")
        self.assertEqual(sanitized[1]["ruby"], "")
        self.assertEqual(
            _sanitize_jp_ruby_segments([{"text": "違う", "ruby": "ちが"}], "学校へ行く"),
            [{"text": "学校へ行く", "ruby": ""}],
        )

        # 3) Fallback pools integrity (N5 + N4)
        for tier, lo, hi in (("N5", 80, 120), ("N4", 120, 180)):
            for rd in _JP_READING_FALLBACK_BY_TIER[tier]:
                self.assertEqual("".join(s["text"] for s in rd["segments"]), rd["body_jp"])
                self.assertTrue(lo <= len(rd["body_jp"]) <= hi)
                self.assertEqual(len(rd["questions"]), 2)
                for s in rd["segments"]:
                    if s["ruby"]:
                        self.assertTrue(re.search(r"[\u4e00-\u9fff]", s["text"]))
        for b in _JP_N4_BUILDER_FALLBACK:
            self.assertEqual(len(b["chunks"]), 4)
            self.assertTrue(all(_is_valid_jlpt_chunk(c) for c in b["chunks"]))
        for c in _JP_N4_CLOZE_FALLBACK:
            for bl in c["blanks"]:
                self.assertEqual(len(bl["options"]), 4)
                self.assertEqual(len(set(bl["options"])), 4)
        n4_all = [
            ("n4_tr", t["cn_prompt"], t["polite_jp"]) for t in _JP_N4_TRANSLATION_FALLBACK
        ] + [
            ("n4_bu", *_jp_section_text_triple("jp_builder", b)[:2]) for b in _JP_N4_BUILDER_FALLBACK
        ] + [
            ("n4_cl", *_jp_section_text_triple("jp_particle_cloze", c)[:2]) for c in _JP_N4_CLOZE_FALLBACK
        ]
        for i in range(len(n4_all)):
            for j in range(i + 1, len(n4_all)):
                self.assertFalse(_is_jp_near_duplicate(n4_all[i][2], n4_all[j][2], n4_all[i][1], n4_all[j][1]))

        # 4) Quick-response shuffle keeps options_kana synced & binds audio AFTER shuffle
        from digest_app.ai_study import (
            _JP_TRANSLATION_POOL,
            _rewrite_explanation_letters,
            _select_jp_grammar_matrix,
        )
        from digest_app.fallback_banks import (
            _JP_BUILDER_FALLBACK_BY_WEEK,
            _JP_CLOZE_FALLBACK_BY_WEEK,
        )

        # Verify Chinese ordinal remapping in single pass while protecting quoted spans & dates
        remapped_cn = _rewrite_explanation_letters(
            "第一项答对了；第二项答非所问，第三项无关，选项2也不对；「第二项保持不变」12月10日三階。",
            {"A": "B", "B": "A", "C": "C"},
        )
        self.assertEqual(
            remapped_cn,
            "第二项答对了；第一项答非所问，第三项无关，选项1也不对；「第二项保持不变」12月10日三階。",
        )

        # Verify no near-duplicate QR prompts slip through normalization
        dup_qr = _normalize_jp_quick_response(
            [
                {
                    "speaker_gender": "female",
                    "prompt_jp": "すみません、この近くに駅はありますか。",
                    "options": ["はい、あちらです。", "いいえ、違います。", "ありがとう。"],
                    "answer_index": 0,
                },
                {
                    "speaker_gender": "male",
                    "prompt_jp": "すみません、この席は空いていますか。",
                    "options": ["はい、空いています。", "いいえ、席ではありません。", "ごめんなさい。"],
                    "answer_index": 0,
                },
            ],
            _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N5"],
            "2026-12-24",
        )
        self.assertEqual(len(dup_qr), 3)
        self.assertFalse(
            _is_jp_near_duplicate("", dup_qr[0]["prompt_jp"], "", dup_qr[1]["prompt_jp"])
        )

        # Verify N4 grammar matrix never emits two passive targets on the same day
        from datetime import date, timedelta
        for d_off in range(365):
            dt_str = (date(2026, 1, 1) + timedelta(days=d_off)).isoformat()
            gm = _select_jp_grammar_matrix(dt_str, japanese_week=4, japanese_level="N4")
            pats = [t["pattern"] for sec in gm.values() for t in sec]
            passive_cnt = sum(1 for p in pats if "受身" in p or "受け身" in p)
            self.assertLessEqual(passive_cnt, 1, f"Duplicate passive on {dt_str}: {pats}")

        # Verify info_rows ruby integrity, N4 QR typo fix, and full 141-item JP pool zero collisions
        for tier in ("N5", "N4"):
            for rd in _JP_READING_FALLBACK_BY_TIER[tier]:
                for row in rd.get("info_rows") or []:
                    segs = row.get("segments") or []
                    self.assertEqual("".join(s["text"] for s in segs), row["value"])
                    for s in segs:
                        if s["text"] == "20日":
                            self.assertEqual(s["ruby"], "はつか")
                        if s["text"] == "10日":
                            self.assertEqual(s["ruby"], "とおか")
                        if s["text"] == "1人":
                            self.assertEqual(s["ruby"], "ひとり")
                        if s["text"] == "2人":
                            self.assertEqual(s["ruby"], "ふたり")
        self.assertIn("もらえませんか", _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N4"][5]["prompt_jp"])

        all_141: list[tuple[str, str, str]] = []
        for idx, (_, t) in enumerate(_JP_TRANSLATION_POOL):
            all_141.append((f"n5_tr_{idx}", t["cn_prompt"], t["polite_jp"]))
        for wk in (1, 2, 3, 4):
            for idx, b in enumerate(_JP_BUILDER_FALLBACK_BY_WEEK[wk]):
                all_141.append((f"n5_bu_w{wk}_{idx}", *_jp_section_text_triple("jp_builder", b)[:2]))
            for idx, c in enumerate(_JP_CLOZE_FALLBACK_BY_WEEK[wk]):
                all_141.append((f"n5_cl_w{wk}_{idx}", *_jp_section_text_triple("jp_particle_cloze", c)[:2]))
        for idx, t in enumerate(_JP_N4_TRANSLATION_FALLBACK):
            all_141.append((f"n4_tr_{idx}", t["cn_prompt"], t["polite_jp"]))
        for idx, b in enumerate(_JP_N4_BUILDER_FALLBACK):
            all_141.append((f"n4_bu_{idx}", *_jp_section_text_triple("jp_builder", b)[:2]))
        for idx, c in enumerate(_JP_N4_CLOZE_FALLBACK):
            all_141.append((f"n4_cl_{idx}", *_jp_section_text_triple("jp_particle_cloze", c)[:2]))
        self.assertGreaterEqual(len(all_141), 141)
        for i in range(len(all_141)):
            for j in range(i + 1, len(all_141)):
                self.assertFalse(
                    _is_jp_near_duplicate(all_141[i][1], all_141[i][2], all_141[j][1], all_141[j][2]),
                    f"JP pool collision: {all_141[i]} vs {all_141[j]}",
                )

        # Verify app.js playback guards, jp_qr 1/2/3 reveal, readiness 30-day cutoff & try/catch
        app_js = load_app_script()
        for needle in (
            "let jpPlaybackSeq = 0;",
            "let jpActiveUtter = null;",
            "revealText",
            "correctIdx + 1",
            "addDays(RUN_DATE, -29)",
            "try { dismissed = localStorage.getItem(dismissKey) === \"1\"; } catch (_) {}",
            "hasNewerMetricsSection",
        ):
            self.assertIn(needle, app_js)

        qr_raw = _normalize_jp_quick_response(
            None, _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N5"], "2026-12-22"
        )
        self.assertEqual(len(qr_raw), 3)
        self.assertEqual(len(qr_raw[0]["options_kana"]), 3)
        pack_tue = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=1)
        self.assertEqual(pack_tue["jp_listening_mode"], "quick_response")
        self.assertEqual(len(pack_tue["jp_vocab"]), 4)
        self.assertEqual(pack_tue["jp_reading"]["task_type"], "info_retrieval")

        calls: list[tuple[str, str]] = []

        class _FakeComm:
            def __init__(self, text: str, voice: str) -> None:
                calls.append((text, voice))

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(b"ID3" + b"\x00" * 512)

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            out_dir = proj / "site"
            with patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=_FakeComm)}):
                staged = stage_japanese_audio(out_dir, pack_tue)
            self.assertTrue((out_dir / "audio" / "jp_qr_0_prompt.mp3").exists())
            self.assertTrue((out_dir / "audio" / "jp_qr_0_opt_2.mp3").exists())
            self.assertEqual(len(staged["jp_quick_response"][0]["option_audio_paths"]), 3)
            # Verify prompt & option audio texts match the post-shuffle options exactly
            qr0 = staged["jp_quick_response"][0]
            self.assertIn("jp_qr_0_opt_0.mp3", qr0["option_audio_paths"][0])
            self.assertIn(qr0["options"][0], [t for t, _ in calls])
            # Verify no duplicate id="en-email-scenario" in rendered HTML
            html_out = write_local_site(
                proj, "site", "2026-12-22", [], None, {"items": []}, study_pack=staged
            ).read_text(encoding="utf-8")
            self.assertLessEqual(html_out.count('id="en-email-scenario"'), 1)
            self.assertIn("data-reveal-text=", html_out)

            html = write_local_site(proj, "site", "2026-12-22", [], None, None, study_pack=staged).read_text(encoding="utf-8")
            # kanji_reading cards must NEVER contain <ruby> tags!
            for idx, v in enumerate(staged["jp_vocab"]):
                if v["kind"] == "kanji_reading":
                    cs = html.index(f'data-quiz-card="jp_voca-{idx}"')
                    ce = html.index("</div>\n            \n            ", cs) if "</div>\n            \n            " in html[cs:] else cs + 1200
                    self.assertNotIn("<ruby>", html[cs:ce])
            self.assertIn('id="toggle-jp-read-ruby"', html)
            self.assertIn('class="jp-reading-box hide-ruby"', html)
            self.assertIn('data-qr-play-all="0"', html)
            self.assertIn('选项 1（盲听选择）', html)
            self.assertIn('"jp_listening_mode": "quick_response"', html)
            # Verify 4 canonical JLPT subtabs
            for key in ("jp_read", "jp_grammar", "jp_output", "jp_listen"):
                self.assertIn(f'data-subtab-key="{key}"', html)

        # 5) N4 offline fallback uses N4 pools cleanly
        n4_pack = fallback_study_pack("2026-12-22", "N4", japanese_week=4)
        self.assertEqual(n4_pack["jp_stage"]["tier"], "N4")
        self.assertEqual(len(n4_pack["jp_vocab"]), 4)
        self.assertIn(n4_pack["jp_reading"]["body_jp"], [r["body_jp"] for r in _JP_READING_FALLBACK_BY_TIER["N4"]])

        # 6) N3 dedicated fallback pools & stage upgrade metadata
        from digest_app.fallback_banks import (
            _JP_N3_BUILDER_FALLBACK,
            _JP_N3_CLOZE_FALLBACK,
            resolve_jp_stage,
        )

        self.assertGreaterEqual(len(_JP_N3_BUILDER_FALLBACK), 6)
        self.assertGreaterEqual(len(_JP_N3_CLOZE_FALLBACK), 6)
        self.assertGreaterEqual(len(_JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N3"]), 4)
        for b in _JP_N3_BUILDER_FALLBACK:
            self.assertEqual(len(b["chunks"]), 4)
            self.assertTrue(all(_is_valid_jlpt_chunk(c) for c in b["chunks"]))
        for c in _JP_N3_CLOZE_FALLBACK:
            for bl in c["blanks"]:
                self.assertIn(bl["answer"], bl["options"])
                self.assertEqual(len(set(bl["options"])), 4)
        n3_all = [
            ("n3_bu", *_jp_section_text_triple("jp_builder", b)[:2]) for b in _JP_N3_BUILDER_FALLBACK
        ] + [
            ("n3_cl", *_jp_section_text_triple("jp_particle_cloze", c)[:2]) for c in _JP_N3_CLOZE_FALLBACK
        ]
        for i in range(len(n3_all)):
            for j in range(i + 1, len(n3_all)):
                self.assertFalse(_is_jp_near_duplicate(n3_all[i][1], n3_all[i][2], n3_all[j][1], n3_all[j][2]))

        n3_pack = fallback_study_pack("2026-12-27", "N3", japanese_week=4)
        self.assertEqual(n3_pack["jp_stage"]["tier"], "N3")
        n3_builder_cn = {b["cn_prompt"] for b in _JP_N3_BUILDER_FALLBACK}
        n3_cloze_cn = {c["cn_prompt"] for c in _JP_N3_CLOZE_FALLBACK}
        n3_qr_prompts = {q["prompt_jp"] for q in _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N3"]}
        self.assertTrue(all(b["cn_prompt"] in n3_builder_cn for b in n3_pack["jp_builder"]))
        self.assertTrue(all(c["cn_prompt"] in n3_cloze_cn for c in n3_pack["jp_particle_cloze"]))
        self.assertTrue(all(q["prompt_jp"] in n3_qr_prompts for q in n3_pack["jp_quick_response"]))
        self.assertEqual(len(n3_pack["jp_vocab"]), 4)
        self.assertIn(n3_pack["jp_reading"]["body_jp"], [r["body_jp"] for r in _JP_READING_FALLBACK_BY_TIER["N4"]])

        # resolve_jp_stage exposes next_stage_level / next_stage_week cleanly
        st_w1 = resolve_jp_stage("N5-starter", 1)
        self.assertEqual(st_w1["next_stage_level"], "N5-starter")
        self.assertEqual(st_w1["next_stage_week"], 2)
        st_w4 = resolve_jp_stage("N5-starter", 4)
        self.assertEqual(st_w4["next_stage_level"], "N4")
        self.assertEqual(st_w4["next_stage_week"], 4)
        st_n4 = resolve_jp_stage("N4", 4)
        self.assertEqual(st_n4["next_stage_level"], "N3")
        self.assertEqual(st_n4["next_stage_week"], 4)
        st_n3 = resolve_jp_stage("N3", 4)
        self.assertEqual(st_n3["next_stage_level"], "")
        self.assertEqual(st_n3["next_stage_week"], 0)

    def test_jp_shinjitai_sanitizer_and_lang_ja_markup(self) -> None:
        from digest_app.ai_study import _normalize_jp_shinjitai, _normalize_japanese_pack
        from digest_app.fallback_banks import _JP_READING_FALLBACK_BY_TIER, _JP_VOCAB_FALLBACK_BY_TIER
        from digest_app.local_site import _japanese_panel_html, _jp_reading_html, _jp_vocab_html

        # Compound + single-char SC -> JP Shinjitai while preserving legitimate JP kanji
        self.assertEqual(_normalize_jp_shinjitai("美术馆的展览"), "美術館的展覧")
        self.assertEqual(_normalize_jp_shinjitai("每周决定去图书馆换乘电车"), "毎週決定去図書館乗換電車")
        self.assertEqual(_normalize_jp_shinjitai("机の上に写真と映画の展示があります。"), "机の上に写真と映画の展示があります。")

        # Normalizer sanitizes JP fields while leaving Chinese prompts/explanations intact
        fb = fallback_study_pack("2026-12-25", "N5-starter", japanese_week=1)
        raw = {
            "jp_translation": [
                {
                    "cn_prompt": "我每周在美术馆看展览。",
                    "hints": ["美术馆 美術館", "展览 展覧"],
                    "polite_jp": "私は每周美术馆で展览を見ます。",
                    "polite_kana": "わたしは まいしゅう びじゅつかんで てんらんを みます。",
                    "casual_jp": "每周美术馆で展览を見る。",
                    "particle_breakdown_cn": "在美术馆看展览用で。",
                },
                {
                    "cn_prompt": "他今天下午坐电车去图书馆。",
                    "hints": ["电车 電車", "图书馆 図書館"],
                    "polite_jp": "彼は今日の午後、电车で图书馆へ行きます。",
                    "polite_kana": "かれは きょうの ごご、でんしゃで としょかんへ いきます。",
                    "casual_jp": "今日は电车で图书馆に行く。",
                    "particle_breakdown_cn": "坐电车用で，去图书馆用へ。",
                },
            ]
        }
        norm = _normalize_japanese_pack(raw, fb, "N5-starter", japanese_week=1, run_date="2026-12-25")
        self.assertEqual(norm["jp_translation"][0]["polite_jp"], "私は毎週美術館で展覧を見ます。")
        self.assertEqual(norm["jp_translation"][0]["casual_jp"], "毎週美術館で展覧を見る。")
        self.assertEqual(norm["jp_translation"][0]["cn_prompt"], "我每周在美术馆看展览。")
        self.assertEqual(norm["jp_translation"][1]["polite_jp"], "彼は今日の午後、電車で図書館へ行きます。")

        # Rendered HTML carries lang="ja" on Japanese surfaces
        panel_html = _japanese_panel_html("2026-12-25", fb)
        vocab_html = _jp_vocab_html(_JP_VOCAB_FALLBACK_BY_TIER["N5"][:2])
        read_html = _jp_reading_html(_JP_READING_FALLBACK_BY_TIER["N5"][0])
        self.assertIn('class="jp-text" lang="ja"', panel_html)
        self.assertIn('class="jlpt-builder-frame" lang="ja"', panel_html)
        self.assertIn('class="builder-pool jlpt-opt-pool" data-builder-pool="0" lang="ja"', panel_html)
        self.assertIn('class="cloze-inline" lang="ja"', panel_html)
        self.assertIn('class="phon-choices" lang="ja"', panel_html)
        self.assertIn('class="draft-box" lang="ja" data-draft-key="today_jp_0"', panel_html)
        self.assertIn('class="ref-text" lang="ja"', panel_html)
        self.assertIn('class="quiz-q jp-vocab-stem" lang="ja"', vocab_html)
        self.assertIn('class="quiz-options" lang="ja"', vocab_html)
        self.assertIn('id="jp-reading-box" class="jp-reading-box hide-ruby" lang="ja"', read_html)

    def test_jp_vocab_30d_cross_section_dedupe_repair_n5_pool_and_kanji_prompt(self) -> None:
        from inspect import signature
        from digest_app.study.japanese import (
            _KANJI_CHAR_RE,
            _PURE_KANA_OPT_RE,
            _build_japanese_prompt,
            _build_japanese_vr_prompt,
            _build_jp_repair_prompt,
            _normalize_jp_vocab,
            _select_jp_grammar_matrix,
            extract_recent_jp_vocab_history,
        )
        from digest_app.fallback_banks import _JP_VOCAB_FALLBACK_BY_TIER, resolve_jp_stage

        # 1) extract_recent_jp_vocab_history defaults to limit=120 and captures jp_phonetics targets
        self.assertEqual(signature(extract_recent_jp_vocab_history).parameters["limit"].default, 120)
        packs = [
            {
                "jp_vocab": [{"kind": "kanji_reading", "target_word": f"語彙{i}"}],
                "jp_phonetics": [{"target_word": "牛乳", "distractor_word": "先生"}] if i == 0 else [],
            }
            for i in range(30)
        ]
        hist = extract_recent_jp_vocab_history(packs)
        self.assertIn("語彙0", hist)
        self.assertIn("語彙29", hist)
        self.assertIn("牛乳", hist)
        self.assertIn("先生", hist)

        # 2) _build_japanese_vr_prompt merges jp_cooldown_words into AVOID list
        vr_prompt = _build_japanese_vr_prompt(
            "2026-12-27",
            "N5-starter",
            japanese_week=1,
            recent_vocab_history=["牛乳"],
            jp_cooldown_words=["駅", "牛乳"],
        )
        self.assertIn("AVOID repeating these recent vocab targets:", vr_prompt)
        self.assertIn("牛乳", vr_prompt)
        self.assertIn("駅", vr_prompt)

        # 3) _normalize_jp_vocab runs 1-shot repair for blocked/missing slots BEFORE static fallback
        stage = resolve_jp_stage("N5-starter", 1)
        repair_prompts: list[str] = []

        def fake_repair(rp: str):
            repair_prompts.append(rp)
            return {
                "jp_vocab": [
                    {
                        "kind": "kanji_reading",
                        "sentence_jp": "静かな公園で朝ごはんを食べます。",
                        "target_word": "公園",
                        "options": ["こうえん", "こえん", "ごうえん", "こうえ"],
                        "answer_index": 0,
                        "explanation_cn": "「公園」读作「こうえん」。",
                    },
                    {
                        "kind": "context_vocab",
                        "sentence_jp": "部屋に新しい（　）を買いました。",
                        "options": ["つくえ", "でんしゃ", "てんき", "はる"],
                        "answer_index": 0,
                        "explanation_cn": "买进房间里的家具是「つくえ」。",
                    },
                ]
            }

        raw_with_blocked = [
            {
                "kind": "kanji_reading",
                "sentence_jp": "毎朝牛乳を飲みます。",
                "target_word": "牛乳",
                "options": ["ぎゅうにゅう", "ぎゅにゅう", "ぎゅうにゅ", "きゅうにゅう"],
                "answer_index": 0,
                "explanation_cn": "blocked by phonetics history",
            },
            {
                "kind": "kanji_reading",
                "sentence_jp": "昨日、病院へ行きました。",
                "target_word": "病院",
                "options": ["びょういん", "びょいん", "びよういん", "ぴょういん"],
                "answer_index": 0,
                "explanation_cn": "valid",
            },
            {
                "kind": "context_vocab",
                "sentence_jp": "明日（　）で友達と会います。",
                "options": ["えき", "みず", "ペン", "あさ"],
                "answer_index": 0,
                "explanation_cn": "blocked by cooldown words",
            },
            {
                "kind": "context_vocab",
                "sentence_jp": "外は少し（　）ですね。",
                "options": ["さむい", "つくえ", "ほん", "いす"],
                "answer_index": 0,
                "explanation_cn": "valid",
            },
        ]
        norm_vocab = _normalize_jp_vocab(
            raw_with_blocked,
            _JP_VOCAB_FALLBACK_BY_TIER["N5"],
            "2026-12-27-test",
            stage=stage,
            recent_vocab_history=["牛乳"],
            jp_cooldown_words=["えき"],
            repair_fn=fake_repair,
        )
        self.assertEqual(len(repair_prompts), 1)
        self.assertIn("牛乳", repair_prompts[0])
        self.assertIn("えき", repair_prompts[0])
        self.assertIn("病院", repair_prompts[0])
        kr_targets = {x["target_word"] for x in norm_vocab if x["kind"] == "kanji_reading"}
        cv_sents = {x["sentence_jp"] for x in norm_vocab if x["kind"] == "context_vocab"}
        self.assertEqual(kr_targets, {"病院", "公園"})
        self.assertIn("部屋に新しい（　）を買いました。", cv_sents)
        self.assertIn("外は少し（　）ですね。", cv_sents)

        # 4) N5 Week-1 static vocab fallback pool has >=12 distinct valid kanji_reading and >=12 context_vocab
        n5_w1 = [x for x in _JP_VOCAB_FALLBACK_BY_TIER["N5"] if int(x.get("min_week", 1) or 1) == 1]
        n5_w1_kr = [x for x in n5_w1 if x["kind"] == "kanji_reading"]
        n5_w1_cv = [x for x in n5_w1 if x["kind"] == "context_vocab"]
        self.assertGreaterEqual(len(n5_w1_kr), 12)
        self.assertGreaterEqual(len(n5_w1_cv), 12)
        self.assertEqual(len({x["target_word"] for x in n5_w1_kr}), len(n5_w1_kr))
        self.assertEqual(len({x["sentence_jp"] for x in n5_w1_cv}), len(n5_w1_cv))
        for item in n5_w1_kr:
            self.assertNotIn("<ruby", item["sentence_jp"].lower())
            self.assertNotIn("牛乳", item["sentence_jp"])
            self.assertNotIn("先生", item["sentence_jp"])
            self.assertTrue(_KANJI_CHAR_RE.search(item["target_word"]))
            self.assertIn(item["target_word"], item["sentence_jp"])
            self.assertEqual(len(item["options"]), 4)
            self.assertEqual(len(set(item["options"])), 4)
            self.assertTrue(all(_PURE_KANA_OPT_RE.match(o) for o in item["options"]))
        for item in n5_w1_cv:
            self.assertIn("（　）", item["sentence_jp"])
            self.assertNotIn("牛乳", item["sentence_jp"])
            self.assertNotIn("先生", item["sentence_jp"])
            self.assertNotIn("ぎゅうにゅう", item["options"])
            self.assertEqual(len(item["options"]), 4)
            self.assertEqual(len(set(item["options"])), 4)

        # 5) Main JP prompt and repair prompt instruct natural Shinjitai kanji in polite_jp/casual_jp
        main_prompt = _build_japanese_prompt("2026-12-27", "N5-starter", japanese_week=1)
        g_matrix = _select_jp_grammar_matrix("2026-12-27", japanese_week=1, japanese_level="N5-starter")
        rep_prompt = _build_jp_repair_prompt(
            "2026-12-27",
            "N5-starter",
            1,
            {"jp_translation": 1},
            [],
            [],
            g_matrix,
        )
        for p in (main_prompt, rep_prompt):
            self.assertIn("In polite_jp and casual_jp, naturally use standard Japanese Shinjitai kanji", p)
            self.assertIn("keep polite_kana as the full hiragana reading field", p)

    def test_jp_verb_bank_n4_forms_complete(self) -> None:
        from digest_app.banks.jp_banks import JP_VERB_BANK

        n4_fields = ("potential", "volitional", "ba", "passive", "causative")
        self.assertEqual(len(JP_VERB_BANK), 36)
        by_dict = {v["dict"]: v for v in JP_VERB_BANK}
        for v in JP_VERB_BANK:
            for field in n4_fields:
                self.assertTrue(str(v.get(field, "")).strip(), f"{v['dict']} missing {field}")
        self.assertEqual(by_dict["食べる"]["potential"], "食べられる")
        self.assertEqual(by_dict["食べる"]["volitional"], "食べよう")
        self.assertEqual(by_dict["食べる"]["ba"], "食べれば")
        self.assertEqual(by_dict["食べる"]["causative"], "食べさせる")
        self.assertEqual(by_dict["買う"]["passive"], "買われる")
        self.assertEqual(by_dict["買う"]["causative"], "買わせる")
        self.assertEqual(by_dict["行く"]["potential"], "行ける")
        self.assertEqual(by_dict["行く"]["volitional"], "行こう")
        self.assertEqual(by_dict["する"]["potential"], "できる")
        self.assertEqual(by_dict["する"]["passive"], "される")
        self.assertEqual(by_dict["来る"]["ba"], "来れば(くれば)")

    def test_week2_switch_and_n4_leak_cleanup(self) -> None:
        from digest_app.study.japanese import _build_japanese_vr_prompt, _select_jp_grammar_matrix

        cfg = AppConfig.load(PROJECT_DIR)
        self.assertEqual(cfg.learning_japanese_week, 1)

        # Week 2 grammar matrix: 8 distinct targets, jp_translation 2/2 and >=6 total at min_week == 2, zero W3+/N4 leaks
        forbidden_w2 = ("て形", "ない形", "た形", "はず", "やすい", "すぎる", "ておく", "てみる", "てしまう", "なければならない", "と思う", "〜たい", "ことができる", "〜たり")
        m2 = _select_jp_grammar_matrix("2026-12-28", japanese_week=2)
        flat2 = [g for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in m2[sec]]
        self.assertEqual(len(flat2), 8)
        self.assertEqual(len({g["pattern"] for g in flat2}), 8)
        self.assertTrue(all(g.get("tier", "N5") == "N5" and int(g["min_week"]) <= 2 for g in flat2))
        self.assertTrue(all(int(g["min_week"]) == 2 for g in m2["jp_translation"]))
        self.assertGreaterEqual(sum(1 for g in flat2 if int(g["min_week"]) == 2), 6)
        for g in flat2:
            for tok in forbidden_w2:
                self.assertNotIn(tok, g["pattern"], f"Week 2 grammar leak '{tok}' in {g}")

        # Week 3 & Week 4 grammar matrices: zero leaked N4 patterns
        n4_leaks = (
            "ておく", "てしまう", "てみる", "はずだ", "やすい", "すぎる",
            "なければならない", "ようになる", "ことにする", "かもしれない",
            "そうだ", "のに", "ために", "可能形", "ほうがいい", "つもり",
        )
        for wk in (3, 4):
            mw = _select_jp_grammar_matrix("2026-12-28", japanese_week=wk)
            flat_w = [g for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in mw[sec]]
            self.assertEqual(len(flat_w), 8)
            self.assertTrue(all(g.get("tier", "N5") == "N5" and int(g["min_week"]) <= wk for g in flat_w))
            for g in flat_w:
                for tok in n4_leaks:
                    self.assertNotIn(tok, g["pattern"], f"Week {wk} N4 leak '{tok}' in {g}")

        # Week 2 fallback picks genuine min_week == 2 jp_translation items
        pack_w2 = fallback_study_pack("2026-12-28", "N5-starter", japanese_week=2)
        self.assertEqual(pack_w2["japanese_week"], 2)
        self.assertEqual(len(pack_w2["jp_translation"]), 2)
        for it in pack_w2["jp_translation"]:
            self.assertEqual(int(it.get("min_week", 1)), 2, f"Expected Week 2 translation item, got: {it}")

        # Prompts & grade.js enforce Week 2 scope and forbid verb て形/ない形/た形 + N4+
        jp_p = _build_japanese_prompt("2026-12-28", "N5-starter", japanese_week=2)
        vr_p = _build_japanese_vr_prompt("2026-12-28", "N5-starter", japanese_week=2)
        for p in (jp_p, vr_p):
            self.assertIn("て形", p)
            self.assertIn("ない形", p)
            self.assertIn("た形", p)
            self.assertIn("N4", p)
        self.assertIn("展覧会", vr_p)
        self.assertIn("strictly within Grammar Scope Constraint", jp_p)

        grade_js = (PROJECT_DIR / "functions" / "api" / "grade.js").read_text(encoding="utf-8")
        self.assertIn("〜くて/〜で", grade_js)
        self.assertIn("〜より〜ほうが/一番", grade_js)
        self.assertIn("严禁在 corrected_jp 或 retest_cn 中使用动词 て形", grade_js)


if __name__ == "__main__":
    unittest.main()
