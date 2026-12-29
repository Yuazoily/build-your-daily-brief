from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import re
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from typing import Any, Callable, Sequence

from ..fallback_banks import (
    JAPANESE_WEEK_CURRICULUM,
    _JAPANESE_FALLBACK_BANK,
    _JP_BUILDER_FALLBACK_BY_WEEK,
    _JP_CLOZE_FALLBACK_BY_WEEK,
    _JP_N3_BUILDER_FALLBACK,
    _JP_N3_CLOZE_FALLBACK,
    _JP_N4_BUILDER_FALLBACK,
    _JP_N4_CLOZE_FALLBACK,
    _JP_N4_TRANSLATION_FALLBACK,
    _JP_PHONETICS_EXTRA_FALLBACK,
    _JP_QUICK_RESPONSE_FALLBACK_BY_TIER,
    _JP_READING_FALLBACK_BY_TIER,
    _JP_TRANSLATION_EXTRA_FALLBACK,
    _JP_VOCAB_FALLBACK_BY_TIER,
    resolve_jp_stage,
)
from .common import (
    LOGGER, _ASCII_WORD2_RE, _WS_RE, _pick_index, _run_date_weekday, shuffle_mcq_batch_balanced,
)
from .english import _normalize_quiz_list


_TWO_KANA_RE = re.compile(r"[ぁ-んァ-ヶ].*[ぁ-んァ-ヶ]", re.S)


_HIRA_ONLY_RE = re.compile(r"[ぁ-んー]+")


_HONORIFIC_TAIL_RE = re.compile(r"(?:さん|くん|君|ちゃん)$")


_KATA_TO_HIRA_TRANS = str.maketrans(
    {chr(code): chr(code - 0x60) for code in range(0x30A1, 0x30F7)}
)


_P_TO_H_TRANS = str.maketrans("ぱぴぷぺぽ", "はひふへほ")


_JP_PROMPT_TAIL_RE = re.compile(r"(?:[。！？.!?，,、；;：:\s]|吗|呢)+$")


_JP_RUBY_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")


_JP_NOISE_RE = re.compile(r"[\s、。！？「」『』（）()・，,.;:!?〜～\-—_]+")


_JP_POLITE_TAIL_RE = re.compile(
    r"(?:ませんでした|でしょうか|ませんか|ましょう|ください|でしょう|でした|ました|ません|ですか|ます|です)+$"
)


_JP_CHAR2_JACCARD_THRESHOLD = 0.45


_JP_CHAR3_JACCARD_THRESHOLD = 0.35


_JP_SEQ_THRESHOLD = 0.60


_JP_SHORT_SEQ_THRESHOLD = 0.66


_CN_CHAR2_JACCARD_THRESHOLD = 0.50


_CN_SEQ_THRESHOLD = 0.64


_JP_DAILY_THEMES: tuple[dict[str, str], ...] = (
    {"label": "交通出行与换乘", "focus": "train transfer, bus route, delay notice, platform directions"},
    {"label": "餐饮点单与下厨", "focus": "cooking ingredients, seasoning, kitchen tools, takeaway ordering"},
    {"label": "天气季节与穿搭", "focus": "forecast, rain gear, temperature swing, seasonal clothing"},
    {"label": "诊所药店与健康", "focus": "clinic visit, fever/medicine timing, sleep habit, stretching"},
    {"label": "邮局快递与网购", "focus": "shipping parcel, pickup box, return/exchange, size inquiry"},
    {"label": "社团体育与训练", "focus": "gym pool, team practice, match schedule, sports equipment"},
    {"label": "音乐电影与展览", "focus": "concert tickets, museum rules, film review, exhibition booking"},
    {"label": "打工排班与日程", "focus": "part-time shift swap, manager request, appointment reschedule"},
    {"label": "宿舍生活与整理", "focus": "laundry, balcony drying, trash sorting, appliance repair"},
    {"label": "旅行酒店与观光", "focus": "hotel check-out, luggage storage, souvenir, sightseeing route"},
    {"label": "银行手机与窗口", "focus": "ATM withdrawal, phone screen repair, SIM plan, counter form"},
    {"label": "科研协作与工具", "focus": "lab sensor check, code review, presentation rehearsal, borrowing gear"},
)


_JP_GRAMMAR_TARGETS: tuple[dict[str, Any], ...] = (
    # Week 1: N5 starter (polite です/ます/じゃありません/でした, あります/います, core particles; no て/ない/compound clauses)
    {"pattern": "〜です/じゃありません/でした", "hint": "名词句的肯定/否定/过去", "min_week": 1},
    {"pattern": "〜ます/ません/ました", "hint": "动词礼貌体肯定/否定/过去", "min_week": 1},
    {"pattern": "〜に〜があります/います", "hint": "物体/人或动物的存在句", "min_week": 1},
    {"pattern": "〜で〜を〜ます", "hint": "动作地点与宾语（で + を）", "min_week": 1},
    {"pattern": "〜へ/に行きます・来ます", "hint": "移动方向与目的地（へ/に）", "min_week": 1},
    {"pattern": "〜と（一緒に）", "hint": "和某人一起/并列名词", "min_week": 1},
    {"pattern": "〜の（所属/修饰）", "hint": "名词所有格与修饰关系", "min_week": 1},
    {"pattern": "〜ましょう/〜ませんか", "hint": "提议一起做/礼貌邀约", "min_week": 1},
    {"pattern": "時間・頻度（毎日/毎週/〜時に）", "hint": "基本时间点与频率副词", "min_week": 1},
    {"pattern": "場所の位置（上/下/中/前/横）", "hint": "方位名词存在句（〜の上に）", "min_week": 1},
    # Week 2: i/na-adjectives 4 forms, chaining, preference/ability, comparison, polite reason/contrast
    {"pattern": "い形容詞4変化（〜い/くない/かった/くなかった）", "hint": "い形容词现在/过去肯定与否定", "min_week": 2},
    {"pattern": "な形容詞4変化（〜です/じゃありません/でした）", "hint": "な形容词现在/过去肯定与否定", "min_week": 2},
    {"pattern": "〜が好き/嫌い/上手/下手/欲しい", "hint": "喜好、擅长与愿望表达（用が）", "min_week": 2},
    {"pattern": "〜より〜ほうが〜 / 一番〜", "hint": "比较句与最高级", "min_week": 2},
    {"pattern": "形容詞の接続（〜くて / 〜で）", "hint": "形容词并列连接两个评价", "min_week": 2},
    {"pattern": "〜ですが / 〜けど（逆接）", "hint": "礼貌体简单转折", "min_week": 2},
    {"pattern": "〜から（理由・礼貌体接続）", "hint": "简单原因说明（接礼貌体）", "min_week": 2},
    {"pattern": "程度副詞（とても/少し/あまり〜ない/ぜんぜん〜ない）", "hint": "形容词程度修饰与否定呼应", "min_week": 2},
    {"pattern": "形容詞の名詞修飾（〜い名詞 / 〜な名詞 / どんな〜）", "hint": "形容词直接修饰名词与提问", "min_week": 2},
    # Week 3: pure N5 verb te-form patterns
    {"pattern": "〜てください", "hint": "礼貌请求对方做某事", "min_week": 3},
    {"pattern": "〜ています", "hint": "正在进行或持续状态", "min_week": 3},
    {"pattern": "〜て、〜（動作の順序）", "hint": "用て形顺接两个动作", "min_week": 3},
    {"pattern": "〜てから", "hint": "做完A之后再做B", "min_week": 3},
    {"pattern": "〜てもいい/てはいけない", "hint": "许可/禁止", "min_week": 3},
    # Week 4: pure N5 nai/ta-form & core compound clauses
    {"pattern": "〜たいです", "hint": "想做某事（第一人称愿望）", "min_week": 4},
    {"pattern": "〜ことができる", "hint": "能够/会做……", "min_week": 4},
    {"pattern": "〜ので/から", "hint": "因为……所以……", "min_week": 4},
    {"pattern": "〜と思います", "hint": "表达个人观点或推测", "min_week": 4},
    {"pattern": "〜たり〜たりする", "hint": "有时……有时……（列举）", "min_week": 4},
    {"pattern": "〜たことがある", "hint": "曾经有过……经历", "min_week": 4},
    {"pattern": "〜ないでください", "hint": "请不要做某事", "min_week": 4},
    {"pattern": "〜まえに/あとで", "hint": "在……之前/之后", "min_week": 4},
    {"pattern": "〜とき", "hint": "……的时候", "min_week": 4},
    {"pattern": "〜ながら", "hint": "一边做A一边做B", "min_week": 4},
    # N4 targets (including former N5-leaked N4 patterns)
    {"pattern": "〜てみる", "hint": "试着做某事", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ておく", "hint": "提前做好准备", "min_week": 4, "tier": "N4"},
    {"pattern": "〜てしまう", "hint": "不小心/完全……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ほうがいい", "hint": "最好……（建议）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜つもり", "hint": "打算……（计划）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜のに", "hint": "明明……却……（转折）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜なければならない", "hint": "必须……（义务）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ようになる", "hint": "变得能够/开始……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ことにする", "hint": "决定……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜やすい/にくい", "hint": "容易/难以……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜すぎる", "hint": "太……/过度……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜かもしれない", "hint": "也许/可能……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜そうだ", "hint": "看上去……/听说……", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ために", "hint": "为了……（目的）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜はずだ", "hint": "应该/按理说……", "min_week": 4, "tier": "N4"},
    {"pattern": "可能形（〜られる/〜える）", "hint": "可能态变形（能做/会做……）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜てあげる/もらう/くれる", "hint": "授受动词（帮别人/请人帮/别人帮我）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ば（条件）", "hint": "假定条件（只要……就……）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜たら（条件）", "hint": "假定或时间条件（如果……的话）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜なら（条件）", "hint": "承接对方话题提建议", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ようだ/らしい", "hint": "基于迹象或传闻的推测", "min_week": 4, "tier": "N4"},
    {"pattern": "受身形（〜られる）", "hint": "被动表达（被……）", "min_week": 4, "tier": "N4"},
    {"pattern": "使役形（〜させる）", "hint": "使役表达（让/允许某人做）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜てある", "hint": "动作结果状态持续", "min_week": 4, "tier": "N4"},
    # N3 light preview targets
    {"pattern": "〜おかげで/せいで", "hint": "归因评价（多亏/都怪）", "min_week": 4, "tier": "N3"},
    {"pattern": "〜うちに", "hint": "趁……还没变化时", "min_week": 4, "tier": "N3"},
    {"pattern": "〜わけではない", "hint": "部分否定（并非……）", "min_week": 4, "tier": "N3"},
    {"pattern": "〜ことになっている", "hint": "客观规定/约定", "min_week": 4, "tier": "N3"},
    {"pattern": "〜に対して", "hint": "对比或针对对象", "min_week": 4, "tier": "N3"},
    {"pattern": "〜ばかりでなく", "hint": "不仅……而且……", "min_week": 4, "tier": "N3"},
)


_JP_CONTENT_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[\u30a0-\u30ffー]{2,}")


_JP_COOLDOWN_STOP_WORDS: frozenset[str] = frozenset({
    "私", "自分", "あなた", "彼", "彼女", "私たち", "今日", "昨日", "明日", "毎日",
    "今朝", "今夜", "今年", "去年", "来年", "今週", "先週", "来週", "毎週", "毎月",
    "時間", "午前", "午後", "感じ", "意味", "方法", "場所", "場合", "一緒", "一番",
    "全部", "普通", "必要", "予定", "大変", "結構", "本当", "友達", "先生", "学生",
    "日本", "日本語",
})


def _select_jp_scene_matrix(run_date: str) -> dict[str, dict[str, str]]:
    """Deterministically assign 4 distinct scenes so same-day JP items don't share nouns/settings."""
    n = len(_JP_DAILY_THEMES)
    try:
        ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
    except (TypeError, ValueError):
        ordinal = _pick_index(f"{run_date}-jp-theme", n)
    # Stride 5 is coprime with 12, guaranteeing 4 strictly distinct scenes every day.
    start = ordinal % n
    stride = 5
    picked = [_JP_DAILY_THEMES[(start + i * stride) % n] for i in range(4)]
    return {
        "jp_translation_0": picked[0],
        "jp_translation_1": picked[1],
        "jp_builder": picked[2],
        "jp_particle_cloze": picked[3],
    }


def _select_jp_daily_theme(run_date: str) -> dict[str, str]:
    return _select_jp_scene_matrix(run_date)["jp_translation_0"]


_CN_SHARED_NOUN_STOP_WORDS: frozenset[str] = frozenset({
    "今天", "明天", "昨天", "每天", "每周", "每月", "今年", "去年", "来年",
    "早上", "上午", "中午", "下午", "晚上", "昨晚", "周末", "有时", "时候",
    "可以", "能够", "打算", "决定", "喜欢", "讨厌", "希望", "应该", "必须",
    "不要", "不能", "没有", "已经", "正在", "经常", "总是", "非常", "特别",
    "有点", "一点", "一下", "一起", "因为", "所以", "但是", "虽然", "如果",
    "觉得", "认为", "知道", "告诉", "朋友", "老师", "学生", "同学", "自己",
    "我们", "你们", "他们", "她们", "这个", "那个", "这些", "那些", "什么",
    "怎么", "哪里", "多少", "几个", "方便", "容易", "安静", "热闹", "以前",
    "以后", "之前", "之后", "开始", "结束", "完成", "准备", "注意", "记得",
    "忘记", "或者", "还是", "一边", "稍微", "提前", "最好", "打算", "计划",
})


_CN_WORD_SPLIT_RE = re.compile(r"[\u4e00-\u9fff]+")


_CN_FUNC_CHAR_SPLIT_RE = re.compile(r"[在去从到给把被用和跟比为向往的了着过地得很太最也都就才不没]+")


def _extract_jp_noun_compounds(text: str) -> set[str]:
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    return {
        tok for tok in _JP_CONTENT_TOKEN_RE.findall(cleaned)
        if tok not in _JP_COOLDOWN_STOP_WORDS
    }


def _extract_cn_content_bigrams(text: str) -> set[str]:
    """Extract non-stopword 2-char Chinese content spans (for same-day shared-noun collision checks)."""
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    out: set[str] = set()
    for seg in _CN_WORD_SPLIT_RE.findall(cleaned):
        for chunk in _CN_FUNC_CHAR_SPLIT_RE.split(seg):
            for i in range(len(chunk) - 1):
                bg = chunk[i : i + 2]
                if bg not in _CN_SHARED_NOUN_STOP_WORDS:
                    out.add(bg)
    return out


def _has_same_day_noun_overlap(
    cand_cn: str,
    cand_jp: str,
    other_cn: str,
    other_jp: str,
    *,
    min_shared: int = 2,
) -> bool:
    """Return True if two same-day JP items share >= min_shared distinct content nouns (JP compounds or CN)."""
    jp_a = _extract_jp_noun_compounds(cand_jp)
    jp_b = _extract_jp_noun_compounds(other_jp)
    if len(jp_a & jp_b) >= min_shared:
        return True
    # Merge adjacent overlapping Chinese bigrams carefully by checking disjoint 2-char hits.
    cn_a = _extract_cn_content_bigrams(cand_cn)
    cn_b = _extract_cn_content_bigrams(other_cn)
    shared = sorted(cn_a & cn_b)
    if len(shared) >= min_shared:
        # Avoid counting overlapping bigrams from a single 3-char word (e.g. "图书馆" -> "图书" + "书馆") as 2 nouns.
        disjoint = 0
        used_chars: set[str] = set()
        for bg in shared:
            if not (set(bg) & used_chars):
                disjoint += 1
                used_chars.update(bg)
                if disjoint >= min_shared:
                    return True
    return False


def _phonetic_pair_key(kana_a: str, kana_b: str) -> tuple[str, str]:
    a = _WS_RE.sub("", str(kana_a or "").strip())
    b = _WS_RE.sub("", str(kana_b or "").strip())
    return (a, b) if a <= b else (b, a)


def extract_recent_jp_phonetics_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 42,
) -> list[tuple[str, str]]:
    """Extract normalized (kana_a, kana_b) pairs from the last 14 days of jp_phonetics."""
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for p in pack.get("jp_phonetics") or ():
            if not isinstance(p, dict):
                continue
            tk = str(p.get("target_kana", "")).strip()
            dk = str(p.get("distractor_kana", "")).strip()
            if not tk or not dk:
                continue
            key = _phonetic_pair_key(tk, dk)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
            if len(out) >= limit:
                return out
    return out


def _maybe_swap_phonetic_pair(item: dict[str, Any], seed: str) -> dict[str, Any]:
    """Deterministically orient ~50% of phonetics pairs so short/non-geminate words are equally tested."""
    out = copy.deepcopy(item)
    bit = hashlib.sha256(seed.encode("utf-8")).digest()[0] % 2
    if bit == 0:
        return out
    old_tw = str(out.get("target_word", ""))
    old_tk = str(out.get("target_kana", ""))
    old_tm = str(out.get("target_meaning", ""))
    out["target_word"] = str(out.get("distractor_word", ""))
    out["target_kana"] = str(out.get("distractor_kana", ""))
    out["target_meaning"] = str(out.get("distractor_meaning", ""))
    out["distractor_word"] = old_tw
    out["distractor_kana"] = old_tk
    out["distractor_meaning"] = old_tm
    sent = str(out.get("sample_sentence", ""))
    if sent and old_tw:
        out["sample_word"] = old_tw
    return out


def _select_deduped_jp_phonetics(
    run_date: str,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    count: int = 3,
    *,
    existing_items: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Select distinct jp_phonetics minimal pairs rotating by date, avoiding recent 14-day history and balancing long/geminate."""
    if count <= 0 or not _JP_PHONETICS_POOL:
        return []
    blocked: set[tuple[str, str]] = set(recent_phonetics_history or ())
    selected: list[dict[str, Any]] = []
    used_keys: set[tuple[str, str]] = set()
    for ex in existing_items or ():
        if isinstance(ex, dict):
            k = _phonetic_pair_key(ex.get("target_kana", ""), ex.get("distractor_kana", ""))
            if k[0] and k[1]:
                used_keys.add(k)
    pool_len = len(_JP_PHONETICS_POOL)
    try:
        ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
        start = (ordinal * 3) % pool_len
    except (TypeError, ValueError):
        start = _pick_index(f"{run_date}-jp-phon", pool_len)

    # First ensure type balance (try to pick at least 1 长音 and 1 促音 if starting empty).
    want_types: list[str] = []
    if not existing_items and count >= 2:
        want_types = ["长音", "促音"]
    for pt in want_types:
        if len(selected) >= count:
            break
        for offset in range(pool_len):
            item = _JP_PHONETICS_POOL[(start + offset) % pool_len]
            key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
            if key in blocked or key in used_keys or item["pair_type"] != pt:
                continue
            selected.append(copy.deepcopy(item))
            used_keys.add(key)
            break
    # Fill remaining slots strictly avoiding blocked history, preferring the more abundant type
    # so consecutive days stay balanced between 长音 and 促音 without starving either type.
    while len(selected) < count:
        rem_counts = {"长音": 0, "促音": 0}
        for item in _JP_PHONETICS_POOL:
            key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
            if key not in blocked and key not in used_keys:
                rem_counts[item["pair_type"]] = rem_counts.get(item["pair_type"], 0) + 1
        if rem_counts["长音"] == 0 and rem_counts["促音"] == 0:
            break
        pref_type = "长音" if rem_counts["长音"] >= rem_counts["促音"] else "促音"
        picked_one = False
        for want_pt in (pref_type, "促音" if pref_type == "长音" else "长音"):
            if rem_counts.get(want_pt, 0) <= 0:
                continue
            for offset in range(pool_len):
                item = _JP_PHONETICS_POOL[(start + offset) % pool_len]
                key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
                if key in blocked or key in used_keys or item["pair_type"] != want_pt:
                    continue
                selected.append(copy.deepcopy(item))
                used_keys.add(key)
                picked_one = True
                break
            if picked_one:
                break
        if not picked_one:
            break
    # Only if the entire 42-pair pool is exhausted, reuse oldest/unused pairs.
    for offset in range(pool_len):
        if len(selected) >= count:
            break
        item = _JP_PHONETICS_POOL[(start + offset) % pool_len]
        key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
        if key in used_keys:
            continue
        selected.append(copy.deepcopy(item))
        used_keys.add(key)
    start_idx = len(existing_items or ())
    return [
        _maybe_swap_phonetic_pair(
            item,
            f"{run_date}-phon-swap-{start_idx + i}-{_phonetic_pair_key(item.get('target_kana', ''), item.get('distractor_kana', ''))}",
        )
        for i, item in enumerate(selected)
    ]


_KANJI_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


_PURE_KANA_OPT_RE = re.compile(r"^[ぁ-ゖァ-ヶー]+$")


def select_jp_listening_mode(run_date: str) -> str:
    """Rotate JP listening: Tue/Thu/Sat -> quick_response, Mon/Wed/Fri/Sun -> dialogue."""
    return "quick_response" if _run_date_weekday(run_date) in {1, 3, 5} else "dialogue"


def select_jp_reading_mode(run_date: str) -> str:
    """Rotate JP reading: Tue/Thu/Sat -> info_retrieval, Mon/Wed/Fri/Sun -> short_passage."""
    return "info_retrieval" if _run_date_weekday(run_date) in {1, 3, 5} else "short_passage"


def _sanitize_jp_ruby_segments(raw_segments: Any, plain_text: str) -> list[dict[str, str]]:
    """Keep ruby strictly on kanji-bearing segments; fall back to plain text if malformed."""
    plain = _normalize_jp_shinjitai(str(plain_text or ""))
    if not plain:
        return []
    if not isinstance(raw_segments, list):
        return [{"text": plain, "ruby": ""}]
    segments: list[dict[str, str]] = []
    for seg in raw_segments:
        if not isinstance(seg, dict):
            return [{"text": plain, "ruby": ""}]
        txt = _normalize_jp_shinjitai(str(seg.get("text", "")))
        if not txt:
            continue
        ruby = str(seg.get("ruby", "")).strip()
        if not _KANJI_CHAR_RE.search(txt) or _ASCII_WORD2_RE.search(ruby):
            ruby = ""
        segments.append({"text": txt, "ruby": ruby})
    if not segments:
        return [{"text": plain, "ruby": ""}]
    if "".join(s["text"] for s in segments).replace(" ", "") != plain.replace(" ", ""):
        return [{"text": plain, "ruby": ""}]
    return segments


def extract_recent_jp_vocab_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 120,
) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []

    def _add_key(raw: Any) -> bool:
        key = _normalize_jp_shinjitai(str(raw or "").strip())
        if not key or key in seen:
            return False
        seen.add(key)
        out.append(key)
        return len(out) >= limit

    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for item in pack.get("jp_vocab") or ():
            if not isinstance(item, dict):
                continue
            if _add_key(item.get("target_word") or item.get("sentence_jp")):
                return out
        for item in pack.get("jp_phonetics") or ():
            if not isinstance(item, dict):
                continue
            for field in ("target_word", "distractor_word", "word", "kanji", "target"):
                if item.get(field) and _add_key(item.get(field)):
                    return out
    return out


def extract_recent_jp_reading_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 14,
) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        rd = pack.get("jp_reading")
        if not isinstance(rd, dict):
            continue
        title = str(rd.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        out.append(title)
        if len(out) >= limit:
            return out
    return out


def extract_recent_jp_qr_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 30,
) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for item in pack.get("jp_quick_response") or ():
            if not isinstance(item, dict):
                continue
            prompt = str(item.get("prompt_jp") or "").strip()
            if not prompt or prompt in seen:
                continue
            seen.add(prompt)
            out.append(prompt)
            if len(out) >= limit:
                return out
    return out


def _select_jp_grammar_matrix(
    run_date: str,
    japanese_week: int = 1,
    japanese_level: str = "N5-starter",
) -> dict[str, list[dict[str, Any]]]:
    """Deterministically assign 8 strictly non-overlapping grammar targets allowed for the active JLPT stage."""
    stage = resolve_jp_stage(japanese_level, japanese_week)
    tier = stage["tier"]
    week = int(stage["week"])
    if tier == "N3":
        eligible = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier") == "N3"] + [
            t for t in _JP_GRAMMAR_TARGETS if t.get("tier") == "N4"
        ]
    elif tier == "N4":
        eligible = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier") == "N4"] + [
            t for t in _JP_GRAMMAR_TARGETS if t.get("tier", "N5") == "N5" and int(t.get("min_week", 1)) >= 3
        ]
    elif week >= 2:
        n5_all = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier", "N5") == "N5"]
        cur_pool = [t for t in n5_all if int(t.get("min_week", 1)) == week]
        prev_pool = [t for t in n5_all if int(t.get("min_week", 1)) == week - 1]
        try:
            ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
        except (TypeError, ValueError):
            ordinal = _pick_index(f"{run_date}-jp-grammar-{stage['stage_key']}", max(1, len(cur_pool)))
        cur_take = min(7 if week == 2 else 6, len(cur_pool))
        c_n = len(cur_pool)
        c_start = (ordinal * 7) % c_n
        c_stride = next((s for s in (5, 3, 7, 11, 13) if math.gcd(s, c_n) == 1), 1)
        picked = [cur_pool[(c_start + i * c_stride) % c_n] for i in range(cur_take)]
        seen_pats = {t["pattern"] for t in picked}
        need_prev = 8 - len(picked)
        if need_prev > 0 and prev_pool:
            p_n = len(prev_pool)
            p_start = (ordinal * 5) % p_n
            p_stride = next((s for s in (3, 7, 5, 11, 13) if math.gcd(s, p_n) == 1), 1)
            for i in range(p_n):
                if len(picked) >= 8:
                    break
                cand = prev_pool[(p_start + i * p_stride) % p_n]
                if cand["pattern"] not in seen_pats:
                    picked.append(cand)
                    seen_pats.add(cand["pattern"])
        return {
            "jp_translation": picked[0:2],
            "jp_builder": picked[2:5],
            "jp_particle_cloze": picked[5:8],
        }
    else:
        eligible = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier", "N5") == "N5" and int(t.get("min_week", 1)) <= week]
    n = len(eligible)
    try:
        ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
    except (TypeError, ValueError):
        ordinal = _pick_index(f"{run_date}-jp-grammar-{stage['stage_key']}", max(1, n))
    start = (ordinal * 7) % n
    stride = next((s for s in (5, 3, 7, 11, 13) if math.gcd(s, n) == 1), 1)
    picked = [eligible[(start + i * stride) % n] for i in range(min(8, n))]
    return {
        "jp_translation": picked[0:2],
        "jp_builder": picked[2:5],
        "jp_particle_cloze": picked[5:8],
    }


def extract_jp_cooldown_words(
    recent_packs: Sequence[dict[str, Any]] | None,
    top_k: int = 18,
) -> list[str]:
    """Extract top overused kanji/katakana content words from up to 30 days of JP drills."""
    counts: Counter[str] = Counter()
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for section in ("jp_translation", "jp_builder", "jp_particle_cloze"):
            for item in pack.get(section) or ():
                if not isinstance(item, dict):
                    continue
                _, jp_txt, _ = _jp_section_text_triple(section, item)
                if not jp_txt:
                    continue
                # Deduplicate tokens within a single sentence so one compound doesn't skew frequency.
                for tok in set(_JP_CONTENT_TOKEN_RE.findall(jp_txt)):
                    if tok in _JP_COOLDOWN_STOP_WORDS:
                        continue
                    counts[tok] += 1
    if not counts:
        return []
    repeated = [(w, c) for w, c in counts.items() if c >= 2]
    ranked = sorted(repeated, key=lambda kv: (-kv[1], kv[0]))
    if len(ranked) < 5:
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [w for w, _ in ranked[: max(1, int(top_k))]]


_JP_SHINJITAI_COMPOUNDS: tuple[tuple[str, str], ...] = (
    ("展览", "展覧"),
    ("美术馆", "美術館"),
    ("图书馆", "図書館"),
    ("电车", "電車"),
    ("每周", "毎週"),
    ("上周", "先週"),
    ("下周", "来週"),
    ("本周", "今週"),
    ("今周", "今週"),
    ("时间", "時間"),
    ("决定", "決定"),
    ("换乘", "乗換"),
)


_JP_SHINJITAI_TRANS = str.maketrans({
    "览": "覧", "馆": "館", "术": "術", "电": "電", "车": "車", "图": "図", "书": "書",
    "习": "習", "语": "語", "时": "時", "间": "間", "钟": "鐘", "买": "買", "卖": "売",
    "听": "聴", "说": "説", "话": "話", "读": "読", "请": "請", "谢": "謝", "对": "対",
    "关": "関", "进": "進", "开": "開", "问": "問", "门": "門", "飞": "飛", "饭": "飯",
    "鱼": "魚", "鸟": "鳥", "马": "馬", "长": "長", "红": "紅", "蓝": "藍", "绿": "緑",
    "气": "気", "风": "風", "阳": "陽", "脑": "脳", "网": "網", "软": "軟", "经": "経",
    "济": "済", "资": "資", "历": "歴", "练": "練", "试": "試", "错": "錯", "题": "題",
    "选": "選", "补": "補", "译": "訳", "词": "詞", "义": "義", "让": "譲", "给": "給",
    "个": "個", "东": "東", "业": "業", "两": "両", "严": "厳", "临": "臨", "举": "挙",
    "乐": "楽", "产": "産", "亲": "親", "亿": "億", "仅": "僅", "价": "価", "伟": "偉",
    "华": "華", "单": "単", "卫": "衛", "厅": "庁", "压": "圧", "县": "県", "发": "発",
    "变": "変", "员": "員", "响": "響", "园": "園", "围": "囲", "团": "団", "圆": "円",
    "场": "場", "坏": "壊", "块": "塊", "坚": "堅", "报": "報", "扩": "拡", "扫": "掃",
    "护": "護", "拥": "擁", "择": "択", "挂": "掛", "换": "換", "损": "損", "摇": "揺",
    "摄": "撮", "无": "無", "显": "顕", "晓": "暁", "暂": "暫", "杀": "殺", "杂": "雑",
    "权": "権", "极": "極", "构": "構", "标": "標", "树": "樹", "样": "様", "档": "檔",
    "桥": "橋", "梦": "夢", "检": "検", "欢": "歓", "岁": "歳", "归": "帰", "毕": "畢",
    "汉": "漢", "汤": "湯", "泽": "沢", "洁": "潔", "测": "測", "浓": "濃", "涂": "塗",
    "涌": "湧", "润": "潤", "涨": "漲", "渐": "漸", "游": "遊", "满": "満", "灭": "滅",
    "灵": "霊", "灾": "災", "烟": "煙", "烦": "煩", "烧": "焼", "热": "熱", "爱": "愛",
    "现": "現", "环": "環", "疗": "療", "监": "監", "矿": "鉱", "码": "碼", "确": "確",
    "离": "離", "种": "種", "积": "積", "稳": "穏", "穷": "窮", "竞": "競", "笔": "筆",
    "筑": "築", "签": "簽", "简": "簡", "篮": "籃", "类": "類", "粮": "糧", "紧": "緊",
    "约": "約", "级": "級", "纪": "紀", "纯": "純", "纲": "綱", "纳": "納", "纵": "縦",
    "纷": "紛", "纸": "紙", "线": "線", "组": "組", "细": "細", "织": "織", "终": "終",
    "结": "結", "绕": "繞", "绘": "絵", "绝": "絶", "统": "統", "继": "継", "绩": "績",
    "绪": "緒", "续": "続", "维": "維", "综": "総", "缓": "緩", "编": "編", "缘": "縁",
    "缩": "縮", "罗": "羅", "罚": "罰", "罢": "罷", "职": "職", "联": "連", "聪": "聡",
    "肃": "粛", "肠": "腸", "肤": "膚", "胜": "勝", "脉": "脈", "脏": "臓", "脸": "顔",
    "舰": "艦", "艰": "艱", "艺": "芸", "节": "節", "范": "範", "荣": "栄", "药": "薬",
    "获": "獲", "营": "営", "藏": "蔵", "虑": "慮", "见": "見", "观": "観", "规": "規",
    "视": "視", "觉": "覚", "计": "計", "订": "訂", "认": "認", "讨": "討", "训": "訓",
    "议": "議", "讯": "訊", "记": "記", "讲": "講", "许": "許", "论": "論", "设": "設",
    "访": "訪", "证": "証", "评": "評", "识": "識", "诉": "訴", "诊": "診", "诗": "詩",
    "诚": "誠", "诞": "誕", "该": "該", "详": "詳", "误": "誤", "诱": "誘", "课": "課",
    "谁": "誰", "调": "調", "谅": "諒", "谈": "談", "谋": "謀", "谜": "謎", "谨": "謹",
    "谱": "譜", "贝": "貝", "负": "負", "贡": "貢", "财": "財", "责": "責", "贤": "賢",
    "败": "敗", "账": "帳", "货": "貨", "质": "質", "贫": "貧", "购": "購", "贵": "貴",
    "贷": "貸", "贸": "貿", "费": "費", "贺": "賀", "赏": "賞", "赐": "賜", "赔": "賠",
    "赖": "頼", "赛": "賽", "赞": "賛", "赠": "贈", "趋": "趨", "跃": "躍", "轨": "軌",
    "转": "転", "轮": "輪", "轻": "軽", "载": "載", "较": "較", "辅": "輔", "辆": "両",
    "辈": "輩", "辉": "輝", "输": "輸", "边": "辺", "达": "達", "迁": "遷", "过": "過",
    "迈": "邁", "运": "運", "还": "還", "远": "遠", "违": "違", "连": "連", "迟": "遅",
    "迹": "跡", "适": "適", "逊": "遜", "递": "逓", "遗": "遺", "邮": "郵", "邻": "隣",
    "释": "釈", "鉴": "鑑", "针": "針", "钢": "鋼", "铁": "鉄", "铜": "銅", "银": "銀",
    "锁": "鎖", "锅": "鍋", "锋": "鋒", "锐": "鋭", "键": "鍵", "镜": "鏡", "闪": "閃",
    "闭": "閉", "闲": "閑", "闻": "聞", "阁": "閣", "阅": "閲", "队": "隊", "阴": "陰",
    "阵": "陣", "阶": "階", "际": "際", "陆": "陸", "陈": "陳", "险": "険", "隐": "隠",
    "难": "難", "雾": "霧", "页": "頁", "顶": "頂", "项": "項", "顺": "順", "须": "須",
    "顾": "顧", "顿": "頓", "颁": "頒", "预": "予", "领": "領", "颇": "頗", "频": "頻",
    "颗": "顆", "颜": "顔", "额": "額", "饥": "飢", "饮": "飲", "饰": "飾", "饱": "飽",
    "饼": "餅", "饿": "餓", "驱": "駆", "驻": "駐", "驾": "駕", "验": "験", "骑": "騎",
    "骗": "騙", "鲜": "鮮", "鸡": "鶏", "鸣": "鳴", "盐": "塩", "齐": "斉", "齿": "歯",
    "龄": "齢", "龙": "竜", "龟": "亀",
})


def _normalize_jp_shinjitai(text: str) -> str:
    """Convert unambiguous Simplified-Chinese-only characters/compounds into Japanese Shinjitai."""
    out = str(text or "")
    if not out:
        return out
    for sc, jp in _JP_SHINJITAI_COMPOUNDS:
        if sc in out:
            out = out.replace(sc, jp)
    return out.translate(_JP_SHINJITAI_TRANS)


def _normalize_jp_prompt_key(text: str) -> str:
    """Normalize a Chinese jp_translation prompt for lightweight exact-key matching."""
    cleaned = _WS_RE.sub("", str(text or "").strip())
    return _JP_PROMPT_TAIL_RE.sub("", cleaned)


def _normalize_jp_skeleton(text: str) -> str:
    """Strip ruby/parenthetical notes, punctuation, spaces, and polite endings for Japanese similarity."""
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    cleaned = _JP_NOISE_RE.sub("", cleaned)
    stripped = _JP_POLITE_TAIL_RE.sub("", cleaned)
    return stripped if len(stripped) >= 4 else cleaned


def _normalize_cn_skeleton(text: str) -> str:
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    cleaned = _JP_NOISE_RE.sub("", cleaned)
    return _JP_PROMPT_TAIL_RE.sub("", cleaned)


def _char_ngrams(text: str, n: int) -> set[str]:
    if not text:
        return set()
    if len(text) < n:
        return {text}
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def _char_jaccard(a: str, b: str, n: int = 2) -> float:
    sa = _char_ngrams(a, n)
    sb = _char_ngrams(b, n)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _jp_pair_similarity(cand_cn: str, cand_jp: str, other_cn: str, other_jp: str) -> float:
    """Return the highest normalized similarity score across Japanese and Chinese text."""
    score = 0.0
    na, nb = _normalize_jp_skeleton(cand_jp), _normalize_jp_skeleton(other_jp)
    if na and nb:
        score = max(
            score,
            _char_jaccard(na, nb, 2),
            _char_jaccard(na, nb, 3),
            SequenceMatcher(None, na, nb).ratio(),
        )
    ca, cb = _normalize_cn_skeleton(cand_cn), _normalize_cn_skeleton(other_cn)
    if ca and cb:
        score = max(
            score,
            _char_jaccard(ca, cb, 2),
            SequenceMatcher(None, ca, cb).ratio(),
        )
    return score


def _is_jp_near_duplicate(
    cand_cn: str,
    cand_jp: str,
    other_cn: str,
    other_jp: str,
    *,
    cand_casual: str = "",
    other_casual: str = "",
) -> bool:
    """Detect exact or near-duplicate Japanese/Chinese sentence pairs (spaceless char n-grams + SequenceMatcher)."""
    ck, ok = _normalize_jp_prompt_key(cand_cn), _normalize_jp_prompt_key(other_cn)
    if ck and ok and ck == ok:
        return True
    jp_pairs = [(cand_jp, other_jp)]
    if cand_casual and other_casual:
        jp_pairs.append((cand_casual, other_casual))
    if cand_casual and other_jp:
        jp_pairs.append((cand_casual, other_jp))
    if cand_jp and other_casual:
        jp_pairs.append((cand_jp, other_casual))
    for ja, jb in jp_pairs:
        na, nb = _normalize_jp_skeleton(ja), _normalize_jp_skeleton(jb)
        min_len = min(len(na), len(nb))
        if not na or not nb or min_len < 6:
            continue
        j2 = _char_jaccard(na, nb, 2)
        j3 = _char_jaccard(na, nb, 3)
        seq = SequenceMatcher(None, na, nb).ratio()
        seq_thresh = _JP_SHORT_SEQ_THRESHOLD if min_len <= 9 else _JP_SEQ_THRESHOLD
        seq_hit = seq >= seq_thresh and (min_len > 9 or seq >= 0.78 or j2 >= 0.25)
        if j2 >= _JP_CHAR2_JACCARD_THRESHOLD or j3 >= _JP_CHAR3_JACCARD_THRESHOLD or seq_hit:
            return True
    ca, cb = _normalize_cn_skeleton(cand_cn), _normalize_cn_skeleton(other_cn)
    if ca and cb and min(len(ca), len(cb)) >= 6:
        if (
            _char_jaccard(ca, cb, 2) >= _CN_CHAR2_JACCARD_THRESHOLD
            or SequenceMatcher(None, ca, cb).ratio() >= _CN_SEQ_THRESHOLD
        ):
            return True
    return False


def _jp_cloze_filled_text(entry: dict[str, Any]) -> str:
    tpl = str(entry.get("template_jp", "")).strip()
    for blank in entry.get("blanks") or ():
        if isinstance(blank, dict):
            tpl = tpl.replace("___", str(blank.get("answer", "")).strip(), 1)
    return tpl.replace("___", "").strip()


def _jp_builder_joined_text(entry: dict[str, Any]) -> str:
    prefix = str(entry.get("prefix_jp", "")).strip()
    chunks = "".join(str(c).strip() for c in (entry.get("chunks") or []) if str(c).strip())
    suffix = str(entry.get("suffix_jp", "")).strip()
    return f"{prefix}{chunks}{suffix}"


def _jp_section_text_triple(section: str, entry: dict[str, Any]) -> tuple[str, str, str]:
    cn = str(entry.get("cn_prompt", "")).strip()
    if section == "jp_builder":
        return cn, _jp_builder_joined_text(entry), ""
    if section == "jp_particle_cloze":
        return cn, _jp_cloze_filled_text(entry), ""
    polite = str(entry.get("polite_jp", "")).strip()
    casual = str(entry.get("casual_jp", "")).strip()
    return cn, polite, casual


def _coerce_jp_history(
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_jp_prompts: Sequence[str] | None = None,
    *extra_histories: Sequence[dict[str, str]] | None,
) -> list[dict[str, str]]:
    """Normalize structured JP history records (across sections) and legacy cn_prompt strings."""
    entries: list[dict[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for seq in (recent_jp_history, *extra_histories):
        for raw in seq or ():
            if not isinstance(raw, dict):
                continue
            cn = str(raw.get("cn_prompt", "")).strip()
            jp = str(raw.get("polite_jp", "")).strip()
            cas = str(raw.get("casual_jp", "")).strip()
            if not cn and not jp and not cas:
                continue
            pair_key = (_normalize_jp_prompt_key(cn), _normalize_jp_skeleton(jp))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            entries.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
    seen_cn = {_normalize_jp_prompt_key(e["cn_prompt"]) for e in entries if e["cn_prompt"]}
    for p in recent_jp_prompts or ():
        text = str(p or "").strip()
        key = _normalize_jp_prompt_key(text)
        if key and key not in seen_cn:
            seen_cn.add(key)
            entries.append({"cn_prompt": text, "polite_jp": "", "casual_jp": ""})
    return entries


def _build_jp_translation_pool() -> tuple[tuple[str, dict[str, Any]], ...]:
    pool: list[tuple[str, dict[str, Any]]] = []
    seen_pool: set[str] = set()
    sources = [
        item
        for bank in _JAPANESE_FALLBACK_BANK
        for item in (bank.get("jp_translation") or ())
    ] + list(_JP_TRANSLATION_EXTRA_FALLBACK)
    for item in sources:
        if not isinstance(item, dict):
            continue
        k = _normalize_jp_prompt_key(str(item.get("cn_prompt", "")))
        if not k or k in seen_pool:
            continue
        seen_pool.add(k)
        pool.append((k, item))
    return tuple(pool)


_JP_TRANSLATION_POOL: tuple[tuple[str, dict[str, Any]], ...] = _build_jp_translation_pool()


def extract_recent_jp_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 84,
) -> list[dict[str, str]]:
    """Extract unified, deduplicated recent records across jp_translation, jp_builder, and jp_particle_cloze."""
    records: list[dict[str, str]] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for section in ("jp_translation", "jp_builder", "jp_particle_cloze"):
            for item in pack.get(section) or ():
                if not isinstance(item, dict):
                    continue
                cn, jp, cas = _jp_section_text_triple(section, item)
                if not cn and not jp:
                    continue
                if any(
                    _is_jp_near_duplicate(
                        cn, jp, r["cn_prompt"], r["polite_jp"], cand_casual=cas, other_casual=r["casual_jp"]
                    )
                    for r in records
                ):
                    continue
                records.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
                if len(records) >= limit:
                    return records
    return records


def _select_deduped_jp_pool_items(
    pool: Sequence[dict[str, Any]],
    count: int,
    seed: str,
    ref_items: Sequence[dict[str, str]],
    text_extractor: Callable[[dict[str, Any]], tuple[str, str, str]],
) -> list[dict[str, Any]]:
    """Greedily pick non-duplicate items with lowest max similarity (ties broken by date-seeded rotation)."""
    if count <= 0 or not pool:
        return []
    pool_len = len(pool)
    start = _pick_index(seed, pool_len)
    refs: list[dict[str, str]] = list(ref_items)
    used_keys: set[str] = {
        k for r in refs if (k := _normalize_jp_prompt_key(r.get("cn_prompt", "")))
    }
    used_indices: set[int] = set()
    selected: list[dict[str, Any]] = []

    def _max_sim(cn: str, jp: str) -> float:
        if not refs:
            return 0.0
        return max(_jp_pair_similarity(cn, jp, r["cn_prompt"], r["polite_jp"]) for r in refs)

    def _is_dup(cn: str, jp: str, cas: str) -> bool:
        return any(
            _is_jp_near_duplicate(
                cn, jp, r["cn_prompt"], r["polite_jp"], cand_casual=cas, other_casual=r["casual_jp"]
            )
            for r in refs
        )

    # Pass 1: strictly non-duplicate items, minimizing similarity against history + today's selected pool.
    while len(selected) < count:
        best_idx: int | None = None
        best_score = float("inf")
        for offset in range(pool_len):
            idx = (start + offset) % pool_len
            if idx in used_indices:
                continue
            item = pool[idx]
            cn, jp, cas = text_extractor(item)
            k = _normalize_jp_prompt_key(cn)
            if (k and k in used_keys) or _is_dup(cn, jp, cas):
                continue
            sim = _max_sim(cn, jp)
            if sim < best_score:
                best_score = sim
                best_idx = idx
                if sim == 0.0:
                    break
        if best_idx is None:
            break
        used_indices.add(best_idx)
        item = pool[best_idx]
        cn, jp, cas = text_extractor(item)
        if k := _normalize_jp_prompt_key(cn):
            used_keys.add(k)
        selected.append(item)
        refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})

    # Pass 2: if saturated, pick least-similar remaining unused candidates.
    while len(selected) < count:
        best_idx = None
        best_score = float("inf")
        for offset in range(pool_len):
            idx = (start + offset) % pool_len
            if idx in used_indices:
                continue
            item = pool[idx]
            cn, jp, _ = text_extractor(item)
            k = _normalize_jp_prompt_key(cn)
            if k and k in used_keys:
                continue
            sim = _max_sim(cn, jp)
            if sim < best_score:
                best_score = sim
                best_idx = idx
        if best_idx is None:
            break
        used_indices.add(best_idx)
        item = pool[best_idx]
        cn, jp, cas = text_extractor(item)
        if k := _normalize_jp_prompt_key(cn):
            used_keys.add(k)
        selected.append(item)
        refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})

    return copy.deepcopy(selected)


def _pick_deduped_jp_translations(
    run_date: str,
    recent_jp_prompts: Sequence[str] | None,
    default_items: list[dict[str, Any]],
    count: int = 2,
    *,
    japanese_week: int = 1,
    japanese_level: str = "N5-starter",
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    existing_items: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Select jp_translation fallback items matching stage while avoiding exact/near-duplicates."""
    if count <= 0:
        return []
    stage = resolve_jp_stage(japanese_level, japanese_week)
    week = int(stage["week"])
    history = _coerce_jp_history(recent_jp_history, recent_jp_prompts)
    week_defaults = [
        item
        for item in (default_items or ())
        if isinstance(item, dict) and int(item.get("min_week", 1) or 1) <= week
    ]
    if not _JP_TRANSLATION_POOL:
        return copy.deepcopy((week_defaults or default_items)[:count])
    n5_week_pool = [
        item
        for _, item in _JP_TRANSLATION_POOL
        if int(item.get("min_week", 1) or 1) <= week
    ] or [item for _, item in _JP_TRANSLATION_POOL]
    if stage["tier"] == "N5" and week >= 2:
        cur_week_pool = [
            item
            for _, item in _JP_TRANSLATION_POOL
            if int(item.get("min_week", 1) or 1) == week
        ]
        if len(cur_week_pool) >= count:
            refs = list(history)
            for ex in existing_items or ():
                if isinstance(ex, dict):
                    cn, jp, cas = _jp_section_text_triple("jp_translation", ex)
                    refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
            cur_picked = _select_deduped_jp_pool_items(
                cur_week_pool,
                count,
                f"{run_date}-jp-trans-w{week}",
                refs,
                lambda item: _jp_section_text_triple("jp_translation", item),
            )
            # If history exhausted cur_week_pool and yielded near-dups, fall back to full min_week <= week pool.
            cur_ok = all(
                not any(
                    _is_jp_near_duplicate(
                        str(it.get("cn_prompt", "")),
                        str(it.get("polite_jp", "")),
                        r["cn_prompt"],
                        r["polite_jp"],
                        cand_casual=str(it.get("casual_jp", "")),
                        other_casual=r["casual_jp"],
                    )
                    for r in refs
                )
                for it in cur_picked
            )
            if len(cur_picked) >= count and cur_ok:
                return cur_picked
    week_pool = (
        list(_JP_N4_TRANSLATION_FALLBACK) + n5_week_pool
        if stage["tier"] in ("N4", "N3")
        else n5_week_pool
    )
    if not history and not existing_items and len(week_defaults) >= count:
        return copy.deepcopy(week_defaults[:count])
    refs = list(history)
    for ex in existing_items or ():
        if isinstance(ex, dict):
            cn, jp, cas = _jp_section_text_triple("jp_translation", ex)
            refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
    return _select_deduped_jp_pool_items(
        week_pool,
        count,
        f"{run_date}-jp-trans",
        refs,
        lambda item: _jp_section_text_triple("jp_translation", item),
    )


def _normalize_jp_quick_response(
    raw_qr: Any,
    fallback_pool: Sequence[dict[str, Any]],
    seed: str,
    recent_qr_history: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    blocked = {str(x).strip() for x in (recent_qr_history or ()) if str(x).strip()}
    accepted: list[dict[str, Any]] = []
    seen_prompts: set[str] = set()

    def _clean(entry: Any, *, check_blocked: bool) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        prompt_jp = _normalize_jp_shinjitai(str(entry.get("prompt_jp", "")).strip())
        if not prompt_jp or _ASCII_WORD2_RE.search(prompt_jp) or not _TWO_KANA_RE.search(prompt_jp):
            return None
        if prompt_jp in seen_prompts or (check_blocked and prompt_jp in blocked):
            return None
        if check_blocked and any(_is_jp_near_duplicate("", prompt_jp, "", prev) for prev in seen_prompts):
            return None
        opts_raw = entry.get("options")
        if not isinstance(opts_raw, list) or len(opts_raw) != 3:
            return None
        opts = [_normalize_jp_shinjitai(str(o).strip()) for o in opts_raw if str(o).strip()]
        if len(opts) != 3 or len(set(opts)) != 3:
            return None
        if any(_ASCII_WORD2_RE.search(o) for o in opts):
            return None
        kana_raw = entry.get("options_kana")
        opts_kana = (
            [str(k).strip() or opts[i] for i, k in enumerate(kana_raw[:3])]
            if isinstance(kana_raw, list) and len(kana_raw) == 3
            else list(opts)
        )
        try:
            ans_idx = int(entry.get("answer_index", 0))
        except (TypeError, ValueError):
            return None
        if ans_idx not in (0, 1, 2):
            return None
        gender = "male" if str(entry.get("speaker_gender", "")).strip().lower() == "male" else "female"
        return {
            "speaker_gender": gender,
            "prompt_jp": prompt_jp,
            "prompt_kana": str(entry.get("prompt_kana") or prompt_jp).strip(),
            "prompt_cn": str(entry.get("prompt_cn") or "").strip(),
            "options": opts,
            "options_kana": opts_kana,
            "answer_index": ans_idx,
            "explanation_cn": str(entry.get("explanation_cn") or "").strip(),
        }

    if isinstance(raw_qr, list):
        for entry in raw_qr:
            item = _clean(entry, check_blocked=True)
            if item is not None:
                seen_prompts.add(item["prompt_jp"])
                accepted.append(item)
                if len(accepted) >= 3:
                    break
    if len(accepted) < 3:
        pool = list(fallback_pool or _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N5"])
        if pool:
            offset = _pick_index(f"{seed}-qr-fb", len(pool))
            rotated = pool[offset:] + pool[:offset]
            for check_blk in (True, False):
                if len(accepted) >= 3:
                    break
                for fb_entry in rotated:
                    item = _clean(fb_entry, check_blocked=check_blk)
                    if item is not None:
                        seen_prompts.add(item["prompt_jp"])
                        accepted.append(item)
                        if len(accepted) >= 3:
                            break
    return shuffle_mcq_batch_balanced(accepted[:3], seed=f"{seed}-jp-qr")


def _build_jp_vocab_repair_prompt(
    missing_kr: int,
    missing_cv: int,
    stage: dict[str, Any],
    avoid_targets: Sequence[str],
) -> str:
    requested: list[str] = []
    if missing_kr > 0:
        requested.append(
            f"- {missing_kr} item(s) with kind='kanji_reading': "
            "{kind, sentence_jp (NO <ruby> tags!), target_word (verbatim kanji word inside sentence_jp), "
            "options (4 unique pure hiragana strings testing authentic JLPT traps), answer_index (0-3), explanation_cn}."
        )
    if missing_cv > 0:
        requested.append(
            f"- {missing_cv} item(s) with kind='context_vocab': "
            "{kind, sentence_jp (containing exact '（　）' blank), options (4 distinct Japanese words), "
            "answer_index (0-3), explanation_cn}."
        )
    avoid_txt = "、".join(str(x).strip() for x in avoid_targets[:120] if str(x).strip())
    return (
        f"You are repairing ONLY missing/blocked JLPT jp_vocab slots for {stage['label']} ({stage['stage_key']}).\n"
        f"Grammar/Vocab Scope: {stage['prompt_rule']}\n"
        "Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週, 決定) — NEVER Simplified Chinese characters.\n"
        + (f"AVOID repeating any of these blocked/already-selected vocab targets: {avoid_txt}\n" if avoid_txt else "")
        + 'Return a SINGLE JSON object {"jp_vocab": [...]} containing EXACTLY these replacement item(s):\n'
        + "\n".join(requested)
    )


def _normalize_jp_vocab(
    raw_vocab: Any,
    fallback_pool: Sequence[dict[str, Any]],
    seed: str,
    *,
    stage: dict[str, Any],
    recent_vocab_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
    repair_fn: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    blocked = {
        _normalize_jp_shinjitai(str(x).strip())
        for x in (*(recent_vocab_history or ()), *(jp_cooldown_words or ()))
        if str(x).strip()
    }
    kr_items: list[dict[str, Any]] = []
    cv_items: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _clean(entry: Any, *, check_blocked: bool) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        kind = str(entry.get("kind", "")).strip()
        if kind not in ("kanji_reading", "context_vocab"):
            return None
        sent = _normalize_jp_shinjitai(str(entry.get("sentence_jp", "")).strip())
        if not sent or _ASCII_WORD2_RE.search(sent):
            return None
        opts_raw = entry.get("options")
        if not isinstance(opts_raw, list) or len(opts_raw) != 4:
            return None
        opts = [_normalize_jp_shinjitai(str(o).strip()) for o in opts_raw if str(o).strip()]
        if len(opts) != 4 or len(set(opts)) != 4:
            return None
        try:
            ans_idx = int(entry.get("answer_index", 0))
        except (TypeError, ValueError):
            return None
        if ans_idx not in (0, 1, 2, 3):
            return None
        if kind == "kanji_reading":
            target = _normalize_jp_shinjitai(str(entry.get("target_word", "")).strip())
            if not target or not _KANJI_CHAR_RE.search(target) or target not in sent:
                return None
            if "<ruby" in sent.lower() or not all(_PURE_KANA_OPT_RE.match(o) for o in opts):
                return None
            dedupe_key = target
        else:
            norm_sent = re.sub(r"[\(（][\s　_＿]*[\)）]", "（　）", sent)
            if "（　）" not in norm_sent:
                return None
            sent = norm_sent
            target = ""
            dedupe_key = sent
        if dedupe_key in seen_keys:
            return None
        if check_blocked and (dedupe_key in blocked or (kind == "context_vocab" and opts[ans_idx] in blocked)):
            return None
        return {
            "kind": kind,
            "sentence_jp": sent,
            "target_word": target,
            "options": opts,
            "answer_index": ans_idx,
            "explanation_cn": str(entry.get("explanation_cn", "")).strip(),
        }

    def _consume(entries: Any) -> None:
        if not isinstance(entries, list):
            return
        for entry in entries:
            item = _clean(entry, check_blocked=True)
            if item is None:
                continue
            key = item["target_word"] or item["sentence_jp"]
            if item["kind"] == "kanji_reading" and len(kr_items) < 2:
                seen_keys.add(key)
                kr_items.append(item)
            elif item["kind"] == "context_vocab" and len(cv_items) < 2:
                seen_keys.add(key)
                cv_items.append(item)

    _consume(raw_vocab)

    if (len(kr_items) < 2 or len(cv_items) < 2) and repair_fn is not None:
        missing_kr = max(0, 2 - len(kr_items))
        missing_cv = max(0, 2 - len(cv_items))
        avoid_targets = sorted(blocked | seen_keys)
        repair_prompt = _build_jp_vocab_repair_prompt(missing_kr, missing_cv, stage, avoid_targets)
        try:
            rep_resp = repair_fn(repair_prompt)
            repaired_raw = rep_resp[0] if isinstance(rep_resp, tuple) and rep_resp else rep_resp
        except Exception as exc:
            LOGGER.warning("Targeted jp_vocab repair failed for %s: %s", seed, exc)
            repaired_raw = None
        if isinstance(repaired_raw, dict):
            _consume(repaired_raw.get("jp_vocab"))
        elif isinstance(repaired_raw, list):
            _consume(repaired_raw)

    tier_pool = list(fallback_pool or _JP_VOCAB_FALLBACK_BY_TIER["N5"])
    if stage["tier"] == "N5":
        week = int(stage["week"])
        eligible_pool = [x for x in tier_pool if int(x.get("min_week", 1) or 1) <= week] or tier_pool
    else:
        eligible_pool = tier_pool
    offset = _pick_index(f"{seed}-vocab-fb", max(1, len(eligible_pool)))
    rotated = eligible_pool[offset:] + eligible_pool[:offset]
    for check_blk in (True, False):
        if len(kr_items) >= 2 and len(cv_items) >= 2:
            break
        for fb_entry in rotated:
            kind = str(fb_entry.get("kind", "")).strip()
            if kind == "kanji_reading" and len(kr_items) >= 2:
                continue
            if kind == "context_vocab" and len(cv_items) >= 2:
                continue
            item = _clean(fb_entry, check_blocked=check_blk)
            if item is None:
                continue
            seen_keys.add(item["target_word"] or item["sentence_jp"])
            if kind == "kanji_reading":
                kr_items.append(item)
            else:
                cv_items.append(item)

    return shuffle_mcq_batch_balanced(kr_items[:2] + cv_items[:2], seed=f"{seed}-jp-vocab")


def _normalize_jp_reading(
    raw_reading: Any,
    fallback_pool: Sequence[dict[str, Any]],
    seed: str,
    *,
    expected_mode: str,
    stage: dict[str, Any],
    recent_reading_history: Sequence[str] | None = None,
) -> dict[str, Any]:
    blocked = {str(x).strip() for x in (recent_reading_history or ()) if str(x).strip()}

    def _clean(entry: Any) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        title = _normalize_jp_shinjitai(str(entry.get("title", "")).strip())
        body_jp = _normalize_jp_shinjitai(str(entry.get("body_jp", "")).strip())
        if not title or not body_jp or len(body_jp) < 35 or len(body_jp) > 360:
            return None
        if len(re.findall(r"[A-Za-z]{4,}", body_jp)) > 4:
            return None
        task_type = str(entry.get("task_type") or expected_mode).strip()
        if task_type not in ("short_passage", "info_retrieval"):
            task_type = expected_mode
        segments = _sanitize_jp_ruby_segments(entry.get("segments"), body_jp)
        info_rows: list[dict[str, Any]] = []
        if task_type == "info_retrieval" and isinstance(entry.get("info_rows"), list):
            for row in entry["info_rows"][:6]:
                if not isinstance(row, dict):
                    continue
                lbl = _normalize_jp_shinjitai(str(row.get("label", "")).strip())
                val = _normalize_jp_shinjitai(str(row.get("value", "")).strip())
                if not lbl or not val:
                    continue
                info_rows.append(
                    {
                        "label": lbl,
                        "value": val,
                        "segments": _sanitize_jp_ruby_segments(row.get("segments"), val),
                    }
                )
        qs_raw = entry.get("questions")
        qs_clean: list[dict[str, Any]] = []
        if isinstance(qs_raw, list):
            for q in qs_raw[:2]:
                if not isinstance(q, dict):
                    continue
                qt = _normalize_jp_shinjitai(str(q.get("question", "")).strip())
                opts_raw = q.get("options")
                if not qt or not isinstance(opts_raw, list) or len(opts_raw) != 4:
                    continue
                opts = [_normalize_jp_shinjitai(str(o).strip()) for o in opts_raw if str(o).strip()]
                if len(opts) != 4 or len(set(opts)) != 4:
                    continue
                try:
                    ai = int(q.get("answer_index", 0))
                except (TypeError, ValueError):
                    continue
                if ai not in (0, 1, 2, 3):
                    continue
                qs_clean.append(
                    {
                        "question": qt,
                        "options": opts,
                        "answer_index": ai,
                        "evidence_quote": _normalize_jp_shinjitai(str(q.get("evidence_quote", "")).strip()),
                        "explanation_cn": str(q.get("explanation_cn", "")).strip(),
                    }
                )
        if len(qs_clean) != 2:
            return None
        return {
            "task_type": task_type,
            "title": title,
            "scene_cn": str(entry.get("scene_cn", "")).strip(),
            "body_jp": body_jp,
            "segments": segments,
            "info_rows": info_rows,
            "translation_cn": str(entry.get("translation_cn", "")).strip(),
            "questions": shuffle_mcq_batch_balanced(qs_clean, seed=f"{seed}-jp-read"),
        }

    cleaned = _clean(raw_reading)
    if cleaned is not None and cleaned["title"] not in blocked:
        return cleaned

    pool = list(fallback_pool or _JP_READING_FALLBACK_BY_TIER["N5"])
    mode_pool = [r for r in pool if r.get("task_type") == expected_mode] or pool
    offset = _pick_index(f"{seed}-read-fb", len(mode_pool))
    rotated = mode_pool[offset:] + mode_pool[:offset]
    for fb_entry in rotated:
        if str(fb_entry.get("title", "")).strip() not in blocked:
            cand = _clean(fb_entry)
            if cand is not None:
                return cand
    return _clean(rotated[0]) or copy.deepcopy(rotated[0])


_JP_BARE_PARTICLES: frozenset[str] = frozenset(
    {"は", "が", "を", "に", "へ", "で", "と", "から", "まで", "より", "の", "も", "や", "ね", "よ", "か"}
)


_JP_PREDICATE_END_RE = re.compile(
    r"(?:ました|ません|でした|ませんでし|ています|ていました|ていない|でしょう|ます|です|だった|ません)[。！？]?$"
)


def _normalize_swappable_groups(
    raw_groups: Any,
    chunks: list[str],
) -> list[list[str]]:
    if not isinstance(raw_groups, list) or len(chunks) < 3:
        return []
    cleaned: list[list[str]] = []
    used_indices: set[int] = set()
    max_non_final = len(chunks) - 1  # Exclude sentence-final predicate chunk
    for group in raw_groups[:4]:
        if not isinstance(group, list):
            continue
        members = [str(c).strip() for c in group if str(c).strip()]
        if len(members) < 2 or len(members) != len(group):
            continue
        if len(set(members)) != len(members):
            continue
        if any(m in _JP_BARE_PARTICLES or m == chunks[-1] or _JP_PREDICATE_END_RE.search(m) for m in members):
            continue
        member_set = set(members)
        matched_start: int | None = None
        span = len(members)
        for start in range(0, max_non_final - span + 1):
            window_indices = range(start, start + span)
            if any(idx in used_indices for idx in window_indices):
                continue
            window = chunks[start : start + span]
            if set(window) != member_set:
                continue
            # Reject splitting noun + trailing standalone particle across group boundary
            if any(
                idx + 1 < len(chunks) and chunks[idx + 1] in _JP_BARE_PARTICLES
                for idx in window_indices
            ):
                continue
            matched_start = start
            break
        if matched_start is None:
            continue
        for idx in range(matched_start, matched_start + span):
            used_indices.add(idx)
        cleaned.append(chunks[matched_start : matched_start + span])
    return cleaned


_KATAKANA_ONLY_RE = re.compile(r"^[ァ-ヶー]+$")


_MULTI_BUNSETSU_RE = re.compile(
    r"[\u4e00-\u9fffァ-ヶー]+[でをにがはへと][\u4e00-\u9fffァ-ヶー]+[でをにがはへと]"
)


def _is_valid_jlpt_chunk(chunk: str) -> bool:
    """Enforce fine-grained JLPT 文の組み立て block size (1-6 chars; <=7 for single katakana loanword)."""
    s = str(chunk or "").strip()
    if not s or _WS_RE.search(s):
        return False
    if _ASCII_WORD2_RE.search(s):
        return False
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
        return False
    max_len = 7 if _KATAKANA_ONLY_RE.match(s) else 6
    if len(s) > max_len:
        return False
    if _MULTI_BUNSETSU_RE.search(s):
        return False
    return True


def _assign_jlpt_builder_options(items: Sequence[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    """Shuffle each JLPT jp_builder item's 4 chunks into A/B/C/D with balanced, streak-free ★ answers."""
    proxies: list[dict[str, Any]] = []
    valid_items: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        if len(chunks) != 4:
            valid_items.append(copy.deepcopy(item))
            proxies.append({"options": chunks, "answer_index": 0})
            continue
        star_idx = 2
        valid_items.append(copy.deepcopy(item))
        proxies.append({"options": list(chunks), "answer_index": star_idx})
    shuffled = shuffle_mcq_batch_balanced(proxies, seed=seed)
    out: list[dict[str, Any]] = []
    for item, shuf in zip(valid_items, shuffled):
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        if len(chunks) == 4 and len(shuf.get("options") or []) == 4:
            ans_idx = int(shuf.get("answer_index", 0))
            ans_letter = chr(65 + ans_idx)
            item["prefix_jp"] = str(item.get("prefix_jp", "")).strip()
            item["suffix_jp"] = str(item.get("suffix_jp", "")).strip()
            item["star_index"] = 2
            item["chunks"] = chunks
            item["options"] = list(shuf["options"])
            item["answer_index"] = ans_idx
            item["answer"] = ans_letter
            item["answer_letter"] = ans_letter
        out.append(item)
    return out


def _balance_jp_cloze_blanks(items: Sequence[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    """Route all blanks across the day's jp_particle_cloze items through shuffle_mcq_batch_balanced."""
    cloned = [copy.deepcopy(item) for item in items if isinstance(item, dict)]
    flat_proxies: list[dict[str, Any]] = []
    refs: list[tuple[int, int]] = []
    for item_i, item in enumerate(cloned):
        for slot_i, b in enumerate(item.get("blanks") or []):
            if not isinstance(b, dict):
                continue
            opts = [str(o).strip() for o in (b.get("options") or []) if str(o).strip()]
            ans = str(b.get("answer", "")).strip()
            if len(opts) >= 2 and ans in opts:
                flat_proxies.append({"options": opts, "answer_index": opts.index(ans)})
                refs.append((item_i, slot_i))
    if flat_proxies:
        shuffled = shuffle_mcq_batch_balanced(flat_proxies, seed=seed)
        for (item_i, slot_i), shuf in zip(refs, shuffled):
            b = cloned[item_i]["blanks"][slot_i]
            b["options"] = list(shuf["options"])
            b["answer_index"] = int(shuf["answer_index"])
            b["answer_letter"] = str(shuf.get("answer_letter", chr(65 + int(shuf["answer_index"]))))
    return cloned


_LONG_VOWEL_GROUPS: tuple[tuple[str, set[str]], ...] = (
    ("あかさたなはまやらわがざだばぱぁゃ", {"あ"}),
    ("いきしちにひみりぎじぢびぴぃ", {"い"}),
    ("うくすつぬふむゆるぐずづぶぷぅゅ", {"う"}),
    ("えけせてねへめれげぜでべぺぇ", {"え", "い"}),
    ("おこそとのほもよろをごぞどぼぽぉょ", {"お", "う"}),
)


_LONG_VOWEL_TAILS: dict[str, frozenset[str]] = {
    ch: frozenset(tails)
    for row_chars, tails in _LONG_VOWEL_GROUPS
    for ch in row_chars
}


def _to_hiragana(text: str) -> str:
    return str(text or "").strip().translate(_KATA_TO_HIRA_TRANS)


def _collapse_long_vowels(kana: str) -> str:
    stripped = kana.replace("ー", "")
    out: list[str] = []
    for ch in stripped:
        if out:
            tails = _LONG_VOWEL_TAILS.get(out[-1])
            if tails and ch in tails:
                continue
        out.append(ch)
    return "".join(out)


def _is_valid_phonetic_pair(pair_type: str, kana_a: str, kana_b: str) -> bool:
    norm_a = _to_hiragana(kana_a)
    norm_b = _to_hiragana(kana_b)
    if not norm_a or not norm_b or norm_a == norm_b:
        return False
    if not _HIRA_ONLY_RE.fullmatch(norm_a) or not _HIRA_ONLY_RE.fullmatch(norm_b):
        return False
    if "促" in pair_type:
        if abs(len(norm_a) - len(norm_b)) != 1 or ("っ" in norm_a) == ("っ" in norm_b):
            return False
        with_sokuon = norm_a if "っ" in norm_a else norm_b
        without_sokuon = norm_b if with_sokuon is norm_a else norm_a
        # Japanese phonology: p-row (ぱぴぷぺぽ) after っ corresponds to h-row (はひふへほ) in the plain form (e.g. きっぷ vs きふ).
        stripped = with_sokuon.replace("っ", "")
        if stripped == without_sokuon:
            return True
        idx = with_sokuon.find("っ")
        if idx >= 0 and idx + 1 < len(with_sokuon) and with_sokuon[idx + 1] in "ぱぴぷぺぽ":
            relaxed = with_sokuon[:idx] + with_sokuon[idx + 1].translate(_P_TO_H_TRANS) + with_sokuon[idx + 2 :]
            return relaxed == without_sokuon
        return False
    return (
        abs(len(norm_a) - len(norm_b)) >= 1
        and _collapse_long_vowels(norm_a) == _collapse_long_vowels(norm_b)
    )


_JP_PERSON_HONORIFIC_RE = re.compile(
    r"([A-Za-z]|[\u4e00-\u9fffァ-ヶー]{1,6})(?:さん|くん|君|ちゃん)"
)


_JP_NON_PERSON_STEMS: frozenset[str] = frozenset(
    {
        "店員",
        "お客",
        "客",
        "みな",
        "皆",
        "お母",
        "お父",
        "お兄",
        "お姉",
        "おじ",
        "おば",
        "おじい",
        "おばあ",
        "お医者",
        "運転手",
        "駅員",
        "警察",
        "奥",
        "お嬢",
        "お宅",
    }
)


_JP_GENERIC_SPEAKERS: frozenset[str] = frozenset(
    {
        "A",
        "B",
        "C",
        "D",
        "男",
        "女",
        "男性",
        "女性",
        "男の人",
        "女の人",
        "店員",
        "お客さん",
        "店員さん",
        "学生",
        "先生",
        "友達",
    }
)


def _build_jp_phonetics_pool() -> tuple[dict[str, Any], ...]:
    pool: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    sources = [
        p
        for bank in _JAPANESE_FALLBACK_BANK
        for p in (bank.get("jp_phonetics") or ())
    ] + list(_JP_PHONETICS_EXTRA_FALLBACK)
    for p in sources:
        if not isinstance(p, dict):
            continue
        pair_type = "长音" if "长" in str(p.get("pair_type", "")) else "促音"
        tk = str(p.get("target_kana", "")).strip()
        dk = str(p.get("distractor_kana", "")).strip()
        if not tk or not dk or not _is_valid_phonetic_pair(pair_type, tk, dk):
            continue
        key = _phonetic_pair_key(tk, dk)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        pool.append({**p, "pair_type": pair_type})
    return tuple(pool)


_JP_PHONETICS_POOL: tuple[dict[str, Any], ...] = _build_jp_phonetics_pool()


def _jp_dialogue_uses_unspoken_name(
    lines: list[dict[str, Any]],
    questions: list[dict[str, Any]],
) -> bool:
    """Return True if blind-listening questions/options name a character never spoken in jp_plain."""
    spoken_text = "\n".join(str(line.get("jp_plain", "")) for line in lines if isinstance(line, dict))
    speaker_names: set[str] = set()
    for line in lines:
        if not isinstance(line, dict):
            continue
        spk = str(line.get("speaker", "")).strip()
        base = _HONORIFIC_TAIL_RE.sub("", spk).strip()
        if (
            spk
            and spk not in _JP_GENERIC_SPEAKERS
            and base
            and base not in _JP_GENERIC_SPEAKERS
            and base not in _JP_NON_PERSON_STEMS
        ):
            speaker_names.add(base)

    unspoken_speakers = [s for s in speaker_names if s not in spoken_text]
    for q in questions:
        if not isinstance(q, dict):
            continue
        texts = [str(q.get("question", ""))] + [str(opt) for opt in (q.get("options") or [])]
        for txt in texts:
            for match in _JP_PERSON_HONORIFIC_RE.finditer(txt):
                stem = match.group(1).strip()
                if not stem or stem in _JP_NON_PERSON_STEMS or stem in _JP_GENERIC_SPEAKERS:
                    continue
                if stem not in spoken_text:
                    return True
            for s_name in unspoken_speakers:
                if s_name in txt:
                    return True
    return False


def _build_jp_repair_prompt(
    run_date: str,
    japanese_level: str,
    japanese_week: int,
    missing_counts: dict[str, int],
    avoid_refs: Sequence[dict[str, str]],
    blocked_notes: Sequence[str],
    grammar_matrix: dict[str, list[dict[str, str]]],
    cooldown_words: Sequence[str] = (),
) -> str:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    week = int(stage["week"])
    daily_theme = _select_jp_daily_theme(run_date)
    requested_parts: list[str] = []
    if missing_counts.get("jp_translation", 0) > 0:
        n = missing_counts["jp_translation"]
        g_txt = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_translation"])
        requested_parts.append(
            f'- "jp_translation": array of EXACTLY {n} new item(s) using [{g_txt}] with schema '
            "{{cn_prompt, hints (3 vocab hints with kana), polite_jp, polite_kana, casual_jp, particle_breakdown_cn}}. "
            "In polite_jp and casual_jp, naturally use standard Japanese Shinjitai kanji for everyday words "
            "(e.g. 私, 毎日, 使う, 行く, 食べる, 見る, 時間) rather than writing common kanji words in hiragana; "
            "keep particles, auxiliary verbs, and kana-preferred expressions (e.g. ありがとう, ください, とても) in natural kana, "
            "and keep polite_kana as the full hiragana reading field."
        )
    if missing_counts.get("jp_builder", 0) > 0:
        n = missing_counts["jp_builder"]
        g_txt = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_builder"])
        requested_parts.append(
            f'- "jp_builder": array of EXACTLY {n} new authentic JLPT 文の組み立て item(s) using [{g_txt}] with schema '
            "{{cn_prompt, prefix_jp (fixed opening before blank 1, may be ''), "
            "chunks (EXACTLY 4 fine-grained short Japanese blocks in correct order; EACH block 1-6 chars, <=7 ONLY for a single katakana loanword; NEVER pack two nouns+particles like 図書館で本を into one chunk), "
            "suffix_jp (fixed closing after blank 4, e.g. '。' or 'ます。'), "
            "star_index (ALWAYS 2), accepted_orders, valid_orders_note_cn, grammar_tip_cn}}."
        )
    if missing_counts.get("jp_particle_cloze", 0) > 0:
        n = missing_counts["jp_particle_cloze"]
        g_txt = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_particle_cloze"])
        requested_parts.append(
            f'- "jp_particle_cloze": array of EXACTLY {n} new item(s) using [{g_txt}] with schema '
            "{{cn_prompt, template_jp (1-2 exact '___' blanks), blanks: [{{options (4 distinct single-particle strings; STRICT UNIQUE-ANSWER: cn_prompt is hidden pre-answer, so ONLY answer may be grammatically natural—NEVER pair で/に with 預ける or 書く, と/や, から/まで, は/に after 〜前, or が/は before ありません/あります), answer, image_tip_cn}}]}}."
        )
    avoid_list = "；".join(
        (f"{r['cn_prompt'][:28]}/{r['polite_jp'][:30]}" if r.get("cn_prompt") and r.get("polite_jp") else (r.get("cn_prompt") or r.get("polite_jp", ""))[:36])
        for r in avoid_refs[:84]
        if r.get("cn_prompt") or r.get("polite_jp")
    )
    cooldown_line = (
        f"COOLDOWN WORDS (avoid reusing): {'、'.join(cooldown_words[:18])}\n"
        if cooldown_words
        else ""
    )
    blocked_line = (
        f"Rejected draft items to replace (too similar): {'；'.join(blocked_notes[:8])}\n"
        if blocked_notes
        else ""
    )
    return (
        f"You are repairing ONLY missing/duplicate Japanese drill slots for {run_date} ({japanese_level}, {stage['label']}).\n"
        f"Active Scene: {daily_theme['label']} ({daily_theme['focus']})\n"
        f"Grammar Scope: {stage['prompt_rule']} STRICTLY obey this active-stage grammar ceiling (never use higher-week or N4+ grammar when in N5 Week 1-4). Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週) — NEVER Simplified Chinese characters in Japanese fields.\n"
        f"{cooldown_line}"
        f"{blocked_line}"
        "ALL returned sentences MUST be completely different from each other AND from these avoided sentences:\n"
        f"{avoid_list}\n\n"
        "Return a SINGLE JSON object containing ONLY these keys:\n"
        + "\n".join(requested_parts)
    )


def _extract_valid_jp_translations(
    raw_items: Any,
    seen_refs: list[dict[str, str]],
    target_count: int,
    *,
    today_refs: list[dict[str, str]] | None = None,
    blocked_notes: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    accepted: list[dict[str, Any]] = []
    blocked = 0
    if not isinstance(raw_items, list):
        return accepted, blocked
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        cn_prompt = str(item.get("cn_prompt", "")).strip()
        polite_jp = _normalize_jp_shinjitai(str(item.get("polite_jp", "")).strip())
        casual_jp = _normalize_jp_shinjitai(str(item.get("casual_jp", polite_jp)).strip())
        if not cn_prompt or not polite_jp:
            blocked += 1
            continue
        if any(
            _is_jp_near_duplicate(
                cn_prompt,
                polite_jp,
                r["cn_prompt"],
                r["polite_jp"],
                cand_casual=casual_jp,
                other_casual=r["casual_jp"],
            )
            for r in seen_refs
        ) or (
            today_refs is not None
            and any(
                _has_same_day_noun_overlap(cn_prompt, polite_jp, r["cn_prompt"], r["polite_jp"])
                for r in today_refs
            )
        ):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"trans:{cn_prompt[:24]}")
            LOGGER.info("Skipped duplicate/noun-colliding AI jp_translation: %s", cn_prompt)
            continue
        entry = {
            "cn_prompt": cn_prompt,
            "hints": [str(h).strip() for h in (item.get("hints") or []) if str(h).strip()][:4],
            "polite_jp": polite_jp,
            "polite_kana": str(item.get("polite_kana", "")).strip(),
            "casual_jp": casual_jp,
            "particle_breakdown_cn": str(item.get("particle_breakdown_cn", "")).strip(),
        }
        accepted.append(entry)
        ref = {"cn_prompt": cn_prompt, "polite_jp": polite_jp, "casual_jp": casual_jp}
        seen_refs.append(ref)
        if today_refs is not None:
            today_refs.append(ref)
        if len(accepted) >= target_count:
            break
    return accepted, blocked


def _extract_valid_jp_builders(
    raw_items: Any,
    seen_refs: list[dict[str, str]],
    target_count: int,
    *,
    today_refs: list[dict[str, str]] | None = None,
    blocked_notes: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    accepted: list[dict[str, Any]] = []
    blocked = 0
    if not isinstance(raw_items, list):
        return accepted, blocked
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        cn_prompt = str(entry.get("cn_prompt") or entry.get("prompt_cn") or "").strip()
        prefix_jp = _normalize_jp_shinjitai(str(entry.get("prefix_jp", "")).strip())
        suffix_jp = _normalize_jp_shinjitai(str(entry.get("suffix_jp", "")).strip())
        chunks_raw = entry.get("chunks")
        if not cn_prompt or not isinstance(chunks_raw, list):
            blocked += 1
            continue
        chunks = [_normalize_jp_shinjitai(str(c).strip()) for c in chunks_raw if str(c).strip()]
        # Authentic JLPT 文の組み立て: EXACTLY 4 fine-grained short blocks (1-6 chars; <=7 single katakana).
        if len(chunks) != 4 or not all(_is_valid_jlpt_chunk(c) for c in chunks):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"builder-granularity:{cn_prompt[:24]}")
            LOGGER.info("Rejected jp_builder failing JLPT 4-chunk granularity guard: %s (%s)", cn_prompt, chunks)
            continue
        joined = f"{prefix_jp}{''.join(chunks)}{suffix_jp}"
        if _ASCII_WORD2_RE.search(joined) or not _TWO_KANA_RE.search(joined):
            blocked += 1
            continue
        if any(
            _is_jp_near_duplicate(cn_prompt, joined, r.get("cn_prompt", ""), r.get("polite_jp", ""))
            for r in seen_refs
        ) or (
            today_refs is not None
            and any(
                _has_same_day_noun_overlap(cn_prompt, joined, r.get("cn_prompt", ""), r.get("polite_jp", ""))
                for r in today_refs
            )
        ):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"builder:{cn_prompt[:24]}")
            LOGGER.info("Skipped duplicate/noun-colliding AI jp_builder: %s", cn_prompt)
            continue
        accepted_orders: list[list[str]] = []
        raw_accepted = entry.get("accepted_orders")
        if isinstance(raw_accepted, list):
            expected_sorted = sorted(chunks)
            for cand in raw_accepted[:6]:
                if not isinstance(cand, list):
                    continue
                cand_chunks = [str(c).strip() for c in cand if str(c).strip()]
                if (
                    len(cand_chunks) == 4
                    and cand_chunks != chunks
                    and sorted(cand_chunks) == expected_sorted
                    and cand_chunks not in accepted_orders
                ):
                    accepted_orders.append(cand_chunks)
        swappable_groups = _normalize_swappable_groups(entry.get("swappable_groups"), chunks)
        tip = (
            str(entry.get("grammar_tip_cn") or entry.get("explanation_cn") or "").strip()
            or "结合前后接续（前缀与句尾）先锁定第 1 和第 4 空，再确定 ★ 位置。"
        )
        accepted.append(
            {
                "cn_prompt": cn_prompt,
                "prefix_jp": prefix_jp,
                "chunks": chunks,
                "suffix_jp": suffix_jp,
                "star_index": 2,
                "accepted_orders": accepted_orders,
                "swappable_groups": swappable_groups,
                "valid_orders_note_cn": str(entry.get("valid_orders_note_cn", "")).strip()
                or "先根据句首与句尾的接续词锁定两端，再按助词搭配排好中间两空。",
                "grammar_tip_cn": tip,
                "explanation_cn": tip,
            }
        )
        ref = {"cn_prompt": cn_prompt, "polite_jp": joined, "casual_jp": ""}
        seen_refs.append(ref)
        if today_refs is not None:
            today_refs.append(ref)
        if len(accepted) >= target_count:
            break
    return accepted, blocked


def _extract_valid_jp_clozes(
    raw_items: Any,
    seen_refs: list[dict[str, str]],
    target_count: int,
    *,
    today_refs: list[dict[str, str]] | None = None,
    blocked_notes: list[str] | None = None,
    seed: str = "",
) -> tuple[list[dict[str, Any]], int]:
    accepted: list[dict[str, Any]] = []
    blocked = 0
    if not isinstance(raw_items, list):
        return accepted, blocked
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        cn_prompt = str(entry.get("cn_prompt", "")).strip()
        template_jp = _normalize_jp_shinjitai(str(entry.get("template_jp", "")).strip())
        blanks_raw = entry.get("blanks")
        slot_count = template_jp.count("___")
        if (
            not cn_prompt
            or not template_jp
            or slot_count < 1
            or slot_count > 3
            or not isinstance(blanks_raw, list)
            or len(blanks_raw) != slot_count
        ):
            blocked += 1
            continue
        if _ASCII_WORD2_RE.search(template_jp):
            blocked += 1
            continue
        blanks_out: list[dict[str, Any]] = []
        valid_entry = True
        for slot_i, b in enumerate(blanks_raw):
            if not isinstance(b, dict):
                valid_entry = False
                break
            answer = str(b.get("answer", "")).strip()
            opts_raw = b.get("options") if isinstance(b.get("options"), list) else []
            opts = list(dict.fromkeys(str(o).strip() for o in opts_raw if str(o).strip()))[:4]
            if not answer or answer not in opts:
                if answer:
                    opts = [answer, *[o for o in opts if o != answer]][:4]
            if not answer or len(opts) != 4:
                valid_entry = False
                break
            blanks_out.append(
                {
                    "options": opts,
                    "answer": answer,
                    "image_tip_cn": str(b.get("image_tip_cn", "")).strip()
                    or "对照核心助词意象（で舞台/工具、に落点、を抓手、が主语）。",
                }
            )
        if not valid_entry:
            blocked += 1
            continue
        filled_jp = _jp_cloze_filled_text({"template_jp": template_jp, "blanks": blanks_out})
        if any(
            _is_jp_near_duplicate(cn_prompt, filled_jp, r.get("cn_prompt", ""), r.get("polite_jp", ""))
            for r in seen_refs
        ) or (
            today_refs is not None
            and any(
                _has_same_day_noun_overlap(cn_prompt, filled_jp, r.get("cn_prompt", ""), r.get("polite_jp", ""))
                for r in today_refs
            )
        ):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"cloze:{cn_prompt[:24]}")
            LOGGER.info("Skipped duplicate/noun-colliding AI jp_particle_cloze: %s", cn_prompt)
            continue
        accepted.append(
            {
                "cn_prompt": cn_prompt,
                "template_jp": template_jp,
                "blanks": blanks_out,
            }
        )
        ref = {"cn_prompt": cn_prompt, "polite_jp": filled_jp, "casual_jp": ""}
        seen_refs.append(ref)
        if today_refs is not None:
            today_refs.append(ref)
        if len(accepted) >= target_count:
            break
    return accepted, blocked


def _normalize_japanese_pack(
    raw: dict[str, Any] | None,
    fallback: dict[str, Any],
    japanese_level: str,
    japanese_week: int = 1,
    *,
    run_date: str = "",
    recent_jp_prompts: Sequence[str] | None = None,
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_builder_history: Sequence[dict[str, str]] | None = None,
    recent_cloze_history: Sequence[dict[str, str]] | None = None,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    recent_qr_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
    repair_fn: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    tier_key = stage["tier"] if stage["tier"] in ("N5", "N4", "N3") else "N5"
    listening_mode = str(fallback.get("jp_listening_mode") or select_jp_listening_mode(run_date or str(fallback.get("date", ""))))
    fb_builder = fallback.get("jp_builder") or (
        _JP_N3_BUILDER_FALLBACK
        if tier_key == "N3"
        else (_JP_N4_BUILDER_FALLBACK if tier_key == "N4" else _JP_BUILDER_FALLBACK_BY_WEEK.get(japanese_week, _JP_BUILDER_FALLBACK_BY_WEEK[1]))
    )
    fb_cloze = fallback.get("jp_particle_cloze") or (
        _JP_N3_CLOZE_FALLBACK
        if tier_key == "N3"
        else (_JP_N4_CLOZE_FALLBACK if tier_key == "N4" else _JP_CLOZE_FALLBACK_BY_WEEK.get(japanese_week, _JP_CLOZE_FALLBACK_BY_WEEK[1]))
    )
    fb_qr = fallback.get("jp_quick_response") or _JP_QUICK_RESPONSE_FALLBACK_BY_TIER[tier_key]
    if not isinstance(raw, dict):
        LOGGER.info(
            "JP pack fallback (%s): raw response invalid; using static fallback",
            run_date or str(fallback.get("date", "")) or "unseeded",
        )
        return {
            "jp_dialogue": fallback["jp_dialogue"],
            "jp_listening_mode": listening_mode,
            "jp_quick_response": fb_qr,
            "jp_phonetics": fallback["jp_phonetics"],
            "jp_translation": fallback["jp_translation"],
            "jp_builder": fb_builder,
            "jp_particle_cloze": fb_cloze,
        }

    fb_dlg = fallback["jp_dialogue"]
    dlg_raw = raw.get("jp_dialogue")
    jp_dialogue = fb_dlg
    if isinstance(dlg_raw, dict) and isinstance(dlg_raw.get("lines"), list):
        lines_out: list[dict[str, Any]] = []
        for idx, line in enumerate(dlg_raw["lines"][:5]):
            if not isinstance(line, dict):
                continue
            jp_plain = _normalize_jp_shinjitai(str(line.get("jp_plain", "")).strip())
            cn = str(line.get("cn", "")).strip()
            if not jp_plain or not cn:
                continue
            if _ASCII_WORD2_RE.search(jp_plain) or not _TWO_KANA_RE.search(jp_plain):
                lines_out = []
                break
            segments = _sanitize_jp_ruby_segments(line.get("segments"), jp_plain)
            lines_out.append(
                {
                    "speaker": str(line.get("speaker", "A" if idx % 2 == 0 else "B")).strip(),
                    "jp_plain": jp_plain,
                    "segments": segments,
                    "cn": cn,
                    "note_cn": str(line.get("note_cn", "")).strip(),
                }
            )
        if len(lines_out) >= 2:
            raw_dlg_questions = dlg_raw.get("questions")
            has_raw_dlg_questions = isinstance(raw_dlg_questions, list) and len(raw_dlg_questions) > 0
            normalized_dlg_questions = [
                {
                    **q,
                    "question": _normalize_jp_shinjitai(str(q.get("question", ""))),
                    "options": [_normalize_jp_shinjitai(str(o)) for o in (q.get("options") or [])],
                }
                for q in _normalize_quiz_list(
                    raw_dlg_questions,
                    fb_dlg["questions"],
                    2,
                    shuffle=True,
                    seed=f"{run_date or fallback.get('date', '')}-jp-dlg",
                )
            ]
            if has_raw_dlg_questions and _jp_dialogue_uses_unspoken_name(
                lines_out, normalized_dlg_questions
            ):
                LOGGER.warning(
                    "Rejected jp_dialogue because questions/options reference a speaker name never spoken aloud in jp_plain."
                )
            else:
                particles_out: list[dict[str, str]] = []
                for p in (dlg_raw.get("particles") or [])[:4]:
                    if isinstance(p, dict) and str(p.get("particle", "")).strip():
                        particles_out.append(
                            {
                                "particle": _normalize_jp_shinjitai(str(p["particle"]).strip()),
                                "role_cn": str(p.get("role_cn", "")).strip(),
                                "example": _normalize_jp_shinjitai(str(p.get("example", "")).strip()),
                            }
                        )
                jp_dialogue = {
                    "title": _normalize_jp_shinjitai(str(dlg_raw.get("title", fb_dlg["title"])).strip()) or fb_dlg["title"],
                    "scene_cn": str(dlg_raw.get("scene_cn", fb_dlg["scene_cn"])).strip()
                    or fb_dlg["scene_cn"],
                    "level": str(dlg_raw.get("level", japanese_level)).strip() or japanese_level,
                    "lines": lines_out,
                    "questions": normalized_dlg_questions,
                    "particles": particles_out or fb_dlg["particles"],
                }

    phon_raw = raw.get("jp_phonetics")
    fb_phonetics = fallback["jp_phonetics"]
    phon_blocked: set[tuple[str, str]] = set(recent_phonetics_history or ())
    phon_seen_today: set[tuple[str, str]] = set()
    phonetics_out: list[dict[str, Any]] = []
    if isinstance(phon_raw, list):
        for slot_idx, p in enumerate(phon_raw):
            if not isinstance(p, dict):
                continue
            pair_type = "长音" if "长" in str(p.get("pair_type", "")) else "促音"
            t_word = _normalize_jp_shinjitai(str(p.get("target_word", "")).strip())
            t_kana = str(p.get("target_kana", "")).strip()
            d_word = _normalize_jp_shinjitai(str(p.get("distractor_word", "")).strip())
            d_kana = str(p.get("distractor_kana", "")).strip()
            key = _phonetic_pair_key(t_kana, d_kana)
            if (
                t_word
                and t_kana
                and d_word
                and d_kana
                and key not in phon_blocked
                and key not in phon_seen_today
                and _is_valid_phonetic_pair(pair_type, t_kana, d_kana)
            ):
                phon_seen_today.add(key)
                cand_phon = {
                    "pair_type": pair_type,
                    "target_word": t_word,
                    "target_kana": t_kana,
                    "target_meaning": str(p.get("target_meaning", "")).strip(),
                    "distractor_word": d_word,
                    "distractor_kana": d_kana,
                    "distractor_meaning": str(p.get("distractor_meaning", "")).strip(),
                    "sample_sentence": _normalize_jp_shinjitai(str(p.get("sample_sentence", t_word)).strip()),
                    "sample_cn": str(p.get("sample_cn", "")).strip(),
                    "tip_cn": str(p.get("tip_cn", "")).strip(),
                }
                phon_seed = f"{run_date or fallback.get('date', '')}-phon-swap-{len(phonetics_out)}-{key}"
                phonetics_out.append(_maybe_swap_phonetic_pair(cand_phon, phon_seed))
                if len(phonetics_out) >= 3:
                    break
    phon_ai_count = len(phonetics_out)
    if len(phonetics_out) < 3:
        if not phonetics_out and not phon_blocked:
            phonetics_out = fb_phonetics
        else:
            top_up_p = _select_deduped_jp_phonetics(
                run_date or str(fallback.get("date", "")),
                recent_phonetics_history,
                count=3 - len(phonetics_out),
                existing_items=phonetics_out,
            )
            phonetics_out.extend(top_up_p)
    if len(phonetics_out) < 3:
        phonetics_out = fb_phonetics
    phon_fallback_count = max(0, len(phonetics_out) - phon_ai_count)
    if phon_fallback_count > 0:
        LOGGER.info(
            "JP phonetics stats (%s): ai=%d fallback=%d",
            run_date or str(fallback.get("date", "")) or "unseeded",
            phon_ai_count,
            phon_fallback_count,
        )

    unified_history = _coerce_jp_history(
        recent_jp_history,
        recent_jp_prompts,
        recent_builder_history,
        recent_cloze_history,
    )
    selected_today: list[dict[str, str]] = []
    blocked_notes: list[str] = []
    effective_seed = run_date or str(fallback.get("date", ""))
    stats = {
        "jp_translation": {"blocked": 0, "repaired": 0, "fallback": 0},
        "jp_builder": {"blocked": 0, "repaired": 0, "fallback": 0},
        "jp_particle_cloze": {"blocked": 0, "repaired": 0, "fallback": 0},
    }

    # Pass 1: Validate & dedupe all 3 AI sections in deterministic order (translation -> builder -> cloze).
    # Same-day items enforce BOTH near-duplicate blocking AND >=2 shared content-noun blocking.
    trans_out, b_tr = _extract_valid_jp_translations(
        raw.get("jp_translation"),
        list(unified_history),
        2,
        today_refs=selected_today,
        blocked_notes=blocked_notes,
    )
    stats["jp_translation"]["blocked"] = b_tr

    builder_raw = raw.get("jp_builder")
    builder_out, b_bu = _extract_valid_jp_builders(
        builder_raw,
        unified_history + selected_today,
        3,
        today_refs=selected_today,
        blocked_notes=blocked_notes,
    )
    stats["jp_builder"]["blocked"] = b_bu

    cloze_raw = raw.get("jp_particle_cloze")
    cloze_out, b_cl = _extract_valid_jp_clozes(
        cloze_raw,
        unified_history + selected_today,
        3,
        today_refs=selected_today,
        blocked_notes=blocked_notes,
        seed=effective_seed,
    )
    stats["jp_particle_cloze"]["blocked"] = b_cl

    # Pass 2: At most 1 targeted lightweight AI repair call for missing/blocked slots.
    missing_counts: dict[str, int] = {}
    if len(trans_out) < 2 and isinstance(raw.get("jp_translation"), list):
        missing_counts["jp_translation"] = 2 - len(trans_out)
    if len(builder_out) < 3 and isinstance(builder_raw, list):
        missing_counts["jp_builder"] = 3 - len(builder_out)
    if len(cloze_out) < 3 and isinstance(cloze_raw, list):
        missing_counts["jp_particle_cloze"] = 3 - len(cloze_out)

    if missing_counts and repair_fn is not None:
        grammar_matrix = _select_jp_grammar_matrix(
            effective_seed,
            japanese_week=japanese_week,
            japanese_level=japanese_level,
        )
        repair_prompt = _build_jp_repair_prompt(
            effective_seed,
            japanese_level,
            japanese_week,
            missing_counts,
            unified_history + selected_today,
            blocked_notes,
            grammar_matrix,
            cooldown_words=jp_cooldown_words or (),
        )
        try:
            rep_resp = repair_fn(repair_prompt)
            repaired_raw = rep_resp[0] if isinstance(rep_resp, tuple) and rep_resp else rep_resp
        except Exception as exc:  # pragma: no cover - defensive guard
            LOGGER.warning("Targeted JP repair failed for %s: %s", effective_seed, exc)
            repaired_raw = None
        if isinstance(repaired_raw, dict):
            if missing_counts.get("jp_translation", 0) > 0:
                add_tr, _ = _extract_valid_jp_translations(
                    repaired_raw.get("jp_translation"),
                    unified_history + selected_today,
                    missing_counts["jp_translation"],
                    today_refs=selected_today,
                )
                trans_out.extend(add_tr)
                stats["jp_translation"]["repaired"] = len(add_tr)
            if missing_counts.get("jp_builder", 0) > 0:
                add_bu, _ = _extract_valid_jp_builders(
                    repaired_raw.get("jp_builder"),
                    unified_history + selected_today,
                    missing_counts["jp_builder"],
                    today_refs=selected_today,
                )
                builder_out.extend(add_bu)
                stats["jp_builder"]["repaired"] = len(add_bu)
            if missing_counts.get("jp_particle_cloze", 0) > 0:
                add_cl, _ = _extract_valid_jp_clozes(
                    repaired_raw.get("jp_particle_cloze"),
                    unified_history + selected_today,
                    missing_counts["jp_particle_cloze"],
                    today_refs=selected_today,
                    seed=effective_seed,
                )
                cloze_out.extend(add_cl)
                stats["jp_particle_cloze"]["repaired"] = len(add_cl)

    # Pass 3: Fall back to the 108-item non-colliding static pools for any slots still unfilled.
    if len(trans_out) < 2:
        if unified_history or trans_out:
            top_up = _pick_deduped_jp_translations(
                effective_seed,
                None,
                fallback["jp_translation"],
                count=2 - len(trans_out),
                japanese_week=japanese_week,
                japanese_level=japanese_level,
                recent_jp_history=unified_history + selected_today,
                existing_items=trans_out,
            )
            stats["jp_translation"]["fallback"] = len(top_up)
            trans_out.extend(top_up)
            for item in top_up:
                cn, jp_txt, cas = _jp_section_text_triple("jp_translation", item)
                selected_today.append({"cn_prompt": cn, "polite_jp": jp_txt, "casual_jp": cas})
        else:
            stats["jp_translation"]["fallback"] = len(fallback["jp_translation"]) - len(trans_out)
            trans_out = fallback["jp_translation"]

    full_builder_pool = (
        list(_JP_N3_BUILDER_FALLBACK) + list(_JP_N4_BUILDER_FALLBACK)
        if tier_key == "N3"
        else (
            list(_JP_N4_BUILDER_FALLBACK) + list(_JP_BUILDER_FALLBACK_BY_WEEK[4])
            if tier_key == "N4"
            else list(_JP_BUILDER_FALLBACK_BY_WEEK.get(japanese_week, _JP_BUILDER_FALLBACK_BY_WEEK[1]))
        )
    )
    if fb_builder:
        for item in fb_builder:
            if item not in full_builder_pool:
                full_builder_pool.append(item)
    if len(builder_out) < 3:
        if not builder_out and not unified_history and not stats["jp_builder"]["repaired"]:
            stats["jp_builder"]["fallback"] = len(fb_builder)
            builder_out = fb_builder
        else:
            need = 3 - len(builder_out)
            top_up_b = _select_deduped_jp_pool_items(
                full_builder_pool,
                need,
                f"{effective_seed}-jp-builder-topup",
                unified_history + selected_today,
                lambda item: _jp_section_text_triple("jp_builder", item),
            )
            stats["jp_builder"]["fallback"] = len(top_up_b)
            builder_out.extend(top_up_b)
            for item in top_up_b:
                cn, jp_txt, cas = _jp_section_text_triple("jp_builder", item)
                selected_today.append({"cn_prompt": cn, "polite_jp": jp_txt, "casual_jp": cas})
            builder_out = _assign_jlpt_builder_options(builder_out, f"{effective_seed}-jp-builder")
    else:
        builder_out = _assign_jlpt_builder_options(builder_out, f"{effective_seed}-jp-builder")

    full_cloze_pool = (
        list(_JP_N3_CLOZE_FALLBACK) + list(_JP_N4_CLOZE_FALLBACK)
        if tier_key == "N3"
        else (
            list(_JP_N4_CLOZE_FALLBACK) + list(_JP_CLOZE_FALLBACK_BY_WEEK[4])
            if tier_key == "N4"
            else list(_JP_CLOZE_FALLBACK_BY_WEEK.get(japanese_week, _JP_CLOZE_FALLBACK_BY_WEEK[1]))
        )
    )
    for item in fb_cloze:
        if item not in full_cloze_pool:
            full_cloze_pool.append(item)
    if len(cloze_out) < 3:
        if not cloze_out and not unified_history and not stats["jp_particle_cloze"]["repaired"]:
            stats["jp_particle_cloze"]["fallback"] = len(fb_cloze)
            cloze_out = fb_cloze
        else:
            need = 3 - len(cloze_out)
            top_up_c = _select_deduped_jp_pool_items(
                full_cloze_pool,
                need,
                f"{effective_seed}-jp-cloze-topup",
                unified_history + selected_today,
                lambda item: _jp_section_text_triple("jp_particle_cloze", item),
            )
            stats["jp_particle_cloze"]["fallback"] = len(top_up_c)
            cloze_out.extend(top_up_c)
            cloze_out = _balance_jp_cloze_blanks(cloze_out, f"{effective_seed}-jp-cloze")
    else:
        cloze_out = _balance_jp_cloze_blanks(cloze_out, f"{effective_seed}-jp-cloze")

    LOGGER.info(
        "JP dedupe stats (%s): translation(blocked=%d,repaired=%d,fb=%d) "
        "builder(blocked=%d,repaired=%d,fb=%d) cloze(blocked=%d,repaired=%d,fb=%d)",
        effective_seed or "unseeded",
        stats["jp_translation"]["blocked"],
        stats["jp_translation"]["repaired"],
        stats["jp_translation"]["fallback"],
        stats["jp_builder"]["blocked"],
        stats["jp_builder"]["repaired"],
        stats["jp_builder"]["fallback"],
        stats["jp_particle_cloze"]["blocked"],
        stats["jp_particle_cloze"]["repaired"],
        stats["jp_particle_cloze"]["fallback"],
    )

    jp_quick_response = _normalize_jp_quick_response(
        raw.get("jp_quick_response"),
        _JP_QUICK_RESPONSE_FALLBACK_BY_TIER[tier_key],
        f"{effective_seed or 'unseeded'}-qr",
        recent_qr_history=recent_qr_history,
    ) if listening_mode == "quick_response" else fb_qr

    return {
        "jp_dialogue": jp_dialogue,
        "jp_listening_mode": listening_mode,
        "jp_quick_response": jp_quick_response,
        "jp_phonetics": phonetics_out,
        "jp_translation": trans_out,
        "jp_builder": builder_out,
        "jp_particle_cloze": cloze_out,
    }


def _build_japanese_prompt(
    run_date: str,
    japanese_level: str,
    japanese_week: int = 1,
    recent_jp_prompts: Sequence[str] | None = None,
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    recent_qr_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
) -> str:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    week = int(stage["week"])
    listening_mode = select_jp_listening_mode(run_date)
    scenes = _select_jp_scene_matrix(run_date)
    daily_theme = scenes["jp_translation_0"]
    grammar_matrix = _select_jp_grammar_matrix(run_date, japanese_week=week, japanese_level=japanese_level)
    tr_g = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_translation"])
    bu_g = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_builder"])
    cl_g = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_particle_cloze"])
    history = _coerce_jp_history(recent_jp_history, recent_jp_prompts)[:84]
    avoid_block = ""
    if history:
        entries_txt = []
        for rec in history:
            cn = rec["cn_prompt"][:26]
            jp = rec["polite_jp"][:30]
            if cn and jp:
                entries_txt.append(f"{cn}/{jp}")
            elif cn:
                entries_txt.append(cn)
            elif jp:
                entries_txt.append(jp)
        avoid_list = "；".join(entries_txt)
        avoid_block = (
            f"   - DEDUPLICATION RULE (LAST 14 DAYS) — ALL JP SECTIONS: Across jp_translation, jp_builder, and jp_particle_cloze, "
            f"DO NOT repeat or emit near-duplicates (including merely swapping 1–2 nouns, times, or places while keeping the same verb phrase or sentence template, "
            f"or only adding/removing 「吗」/punctuation) of these recent items: {avoid_list}\n"
        )
    phon_avoid_block = ""
    if recent_phonetics_history:
        phon_list = "、".join(f"{a}/{b}" for a, b in list(recent_phonetics_history)[:36])
        phon_avoid_block = f"   - PHONETICS AVOID LIST (LAST 14 DAYS): DO NOT repeat these minimal pairs: {phon_list}\n"
    cooldown_list = [str(w).strip() for w in (jp_cooldown_words or ()) if str(w).strip()][:18]
    cooldown_block = (
        f"COOLDOWN WORDS (LAST 30 DAYS): {'、'.join(cooldown_list)} — avoid reusing these over-represented nouns/verbs today.\n"
        if cooldown_list
        else ""
    )
    qr_avoid_block = ""
    if recent_qr_history:
        qr_list = "；".join(str(x).strip()[:28] for x in list(recent_qr_history)[:24] if str(x).strip())
        if qr_list:
            qr_avoid_block = f"   - QUICK-RESPONSE AVOID LIST (LAST 14 DAYS): DO NOT repeat: {qr_list}\n"
    listening_item_spec = (
        (
            "1. jp_quick_response: array of 3 authentic JLPT 即時応答 (blind-audio quick-response) items "
            "[{speaker_gender ('female'|'male'), prompt_jp (1 short everyday spoken line, natural Japanese, strictly within Grammar Scope Constraint — never use higher-week or N4+ grammar/keigo), "
            "prompt_kana, prompt_cn, options (EXACTLY 3 short natural spoken Japanese replies; ONLY answer_index is pragmatically appropriate), "
            "options_kana (3 matching hiragana readings), answer_index (0-2), explanation_cn (quote the actual Japanese phrases directly — NEVER use positional labels like '第一项/第二项/第三项' or '选项1/2/3' because options are shuffled)}].\n"
            "   - DIVERSITY RULE FOR jp_quick_response: The 3 items MUST cover 3 distinct everyday situations and distinct prompt openings (DO NOT repeat 'すみません、この〜' or repeat template distractors like 'いいえ、Xではありません' across multiple items).\n"
            f"{qr_avoid_block}"
        )
        if listening_mode == "quick_response"
        else (
            "1. jp_dialogue: object {title, scene_cn, level, lines: array of 4 lines [{speaker (use '女の人' / '男の人' or 'A' (female, Nanami) / 'B' (male, Keita) alternating two distinct-gender speakers for TTS), jp_plain (strictly within Grammar Scope Constraint — never use higher-week or N4+ grammar/keigo), segments: [{text, ruby}] (put hiragana ruby ONLY on kanji segments and empty string for kana/punctuation; concatenating all segments[i].text MUST equal jp_plain character-for-character — write all loanwords in katakana like ペン/パソコン, NEVER ASCII romaji or Simplified Chinese typos), cn, note_cn}], questions: array of 2 MCQs [{question, options (4 Japanese choices), answer_index (0-3), explanation_cn}], particles: array of 3 [{particle, role_cn, example}]}.\n"
            "   - BLIND-LISTENING SPEAKER RULE: Do NOT use character names (such as 李さん, 佐藤さん, 田中さん, Aさん, Bさん) in questions or options unless a speaker explicitly states that name aloud in jp_plain; otherwise ALWAYS use 男の人 / 女の人 (or spoken situational roles such as 店員 / お客さん).\n"
            "   - NATURAL JAPANESE PHRASING RULE: Write natural everyday conversational Japanese rather than stiff textbook translations — for ongoing shop sales or store availability, use 「パンを売っています」「パンが買えます」 instead of unnatural 「パンを売ります」.\n"
        )
    )
    return (
        f"You are a practical Japanese coach for a motivated Japanese learner.\n"
        f"Date: {run_date}\n"
        f"Target Level: {japanese_level} ({stage['stage_key']})\n"
        f"Active Curriculum Stage: {stage['label']} — {stage['focus_cn']}\n"
        f"Active Daily Scene Rotation: {daily_theme['label']} ({daily_theme['focus']})\n"
        f"PER-ITEM SCENE MATRIX (STRICTLY DISTINCT SETTINGS & NOUNS — NEVER share >=2 content nouns between ANY two items today):\n"
        f"   - jp_translation[0] scene: {scenes['jp_translation_0']['label']} ({scenes['jp_translation_0']['focus']})\n"
        f"   - jp_translation[1] scene: {scenes['jp_translation_1']['label']} ({scenes['jp_translation_1']['focus']})\n"
        f"   - jp_builder scene: {scenes['jp_builder']['label']} ({scenes['jp_builder']['focus']})\n"
        f"   - jp_particle_cloze scene: {scenes['jp_particle_cloze']['label']} ({scenes['jp_particle_cloze']['focus']})\n"
        f"2D GRAMMAR TARGET MATRIX (orthogonal to scene; each section uses its own non-overlapping targets):\n"
        f"   - jp_translation targets (2): {tr_g}\n"
        f"   - jp_builder targets (3): {bu_g}\n"
        f"   - jp_particle_cloze targets (3): {cl_g}\n"
        f"{cooldown_block}"
        f"Grammar Scope Constraint: {stage['prompt_rule']}\n"
        "Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週, 決定) in ALL Japanese text fields — NEVER Simplified Chinese characters.\n"
        "Center each section on its own assigned scene above with varied everyday verbs/nouns. "
        "DO NOT default to overused clichés (going to the library, drinking coffee, studying Japanese, eating ramen) "
        "unless that item's assigned scene explicitly calls for them.\n"
        "CROSS-SECTION ZERO-REUSE RULE: jp_translation (2 items), jp_builder (3 items), and jp_particle_cloze (3 items) "
        "MUST ALL use completely different sentences, main verbs, settings, and key nouns — NEVER repackage or reuse a sentence "
        "or topic pair (e.g. putting 邮局/包裹 into two items on the same day) across items.\n"
        "Return a single JSON object with these exact top-level keys:\n"
        f"{listening_item_spec}"
        "2. jp_phonetics: array of 3 TRUE minimal-pair listening quizzes focusing strictly on 长音 (long vowel) or 促音 (small tsu) [{pair_type ('长音' or '促音'), target_word, target_kana, target_meaning, distractor_word, distractor_kana, distractor_meaning, sample_sentence, sample_cn, tip_cn}]. target_kana and distractor_kana MUST be a genuine minimal pair differing ONLY by vowel length or っ (e.g., おばあさん vs おばさん, きって vs きて).\n"
        f"{phon_avoid_block}"
        "3. jp_translation: array of 2 practical Chinese-to-Japanese drills strictly matching the Active Weekly Curriculum [{cn_prompt, hints (3 vocab hints with kana), polite_jp, polite_kana, casual_jp, particle_breakdown_cn}]. "
        "The 2 items MUST use DIFFERENT main verbs, scenarios, and grammar patterns from each other. "
        "In polite_jp and casual_jp, naturally use standard Japanese Shinjitai kanji for everyday words "
        "(e.g. 私, 毎日, 使う, 行く, 食べる, 見る, 時間) rather than writing common kanji words in hiragana; "
        "keep particles, auxiliary verbs, and kana-preferred expressions (e.g. ありがとう, ください, とても) in natural kana, "
        "and keep polite_kana as the full hiragana reading field.\n"
        f"{avoid_block}"
        "4. jp_builder: array of 3 authentic JLPT 文の組み立て (___ ___ ★ ___) drills strictly matching the Active Weekly Curriculum and distinct from each other "
        "[{cn_prompt (hidden pre-answer; revealed post-answer only), prefix_jp (fixed opening before blank 1, may be ''), "
        "chunks (EXACTLY 4 fine-grained short Japanese blocks in correct grammatical order, e.g. [\"きのう\",\"図書館で\",\"本を\",\"借りました\"]; "
        "STRICT GRANULARITY: EVERY chunk MUST be 1-6 chars (<=7 chars ONLY for a single katakana loanword) — a single word, particle, or minimal single bunsetsu; "
        "NEVER pack two nouns+particles like \"図書館で本を\" into one chunk, NO ASCII romaji), "
        "suffix_jp (fixed closing after blank 4, e.g. '。' or 'ます。' or 'と思います。'), star_index (ALWAYS 2), "
        "accepted_orders (optional extra valid 4-chunk arrays if unambiguous), valid_orders_note_cn, grammar_tip_cn}].\n"
        "5. jp_particle_cloze: array of 3 inline particle-cloze drills strictly matching the Active Weekly Curriculum and distinct from each other [{cn_prompt, template_jp (Japanese sentence using exact '___' for each missing particle slot, 1 to 2 blanks), blanks: [{options (4 distinct single-particle strings; STRICT UNIQUE-ANSWER RULE: because cn_prompt is hidden pre-answer, ONLY the single answer particle may be grammatically natural in the sentence — NEVER put two mutually valid particles in the same blank's options, e.g. forbid で/に with 預ける or 書く, と/や, から/まで, は/に after 〜前, and が/は before ありません/あります), answer (exact string in options), image_tip_cn (concise core-image reason in Chinese, e.g. 'で = 动作发生的舞台')}]}]. The count of '___' in template_jp MUST equal blanks.length.\n"
    )


def _build_japanese_vr_prompt(
    run_date: str,
    japanese_level: str = "N5-starter",
    *,
    japanese_week: int = 1,
    recent_vocab_history: Sequence[str] | None = None,
    recent_reading_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
) -> str:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    reading_mode = select_jp_reading_mode(run_date)
    lo, hi = stage["reading_char_range"]
    merged_vocab_avoid: list[str] = []
    seen_avoid: set[str] = set()
    for raw_term in (*(recent_vocab_history or ()), *(jp_cooldown_words or ())):
        norm_term = _normalize_jp_shinjitai(str(raw_term or "").strip())
        if not norm_term or norm_term in seen_avoid:
            continue
        seen_avoid.add(norm_term)
        merged_vocab_avoid.append(norm_term)
        if len(merged_vocab_avoid) >= 60:
            break
    vocab_avoid = "、".join(merged_vocab_avoid)
    read_avoid = "；".join(str(x).strip() for x in (recent_reading_history or ())[:14] if str(x).strip())
    info_rule = (
        "info_rows: array of 3-5 structured poster/schedule/notice rows [{label, value, segments: [{text, ruby}]}] (ruby ONLY on kanji segments; concatenation MUST equal value)."
        if reading_mode == "info_retrieval"
        else "info_rows: MUST be an empty array []."
    )
    return (
        f"You are an official JLPT item writer for a JLPT candidate.\n"
        f"Date: {run_date}\n"
        f"Active Stage: {stage['label']} ({stage['stage_key']})\n"
        f"Grammar/Vocab Scope: {stage['prompt_rule']}\n"
        "Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週, 決定) in ALL Japanese fields — NEVER Simplified Chinese characters.\n"
        "Return a single JSON object with EXACTLY two top-level keys: jp_vocab and jp_reading.\n"
        "1. jp_vocab: array of 4 items (STRICTLY obey Grammar/Vocab Scope — when in N5 Week 1-2, use ONLY basic everyday N5 kanji/vocab; never N4/N3 kanji such as 展覧会/手続き/準備/経験, and forbid verb て形/ない形/た形 or N4+ grammar in Week 2 sentences):\n"
        "   - Items 0 and 1 MUST have kind='kanji_reading': {kind, sentence_jp (NO <ruby> tags!), target_word (verbatim kanji word inside sentence_jp), options (4 pure hiragana strings testing authentic JLPT traps: long/short vowel, dakuten, or on/kun reading), answer_index (0-3), explanation_cn}.\n"
        "   - Items 2 and 3 MUST have kind='context_vocab': {kind, sentence_jp (containing exact '（　）' blank), options (4 distinct Japanese words), answer_index (0-3), explanation_cn}.\n"
        + (f"   - AVOID repeating these recent vocab targets: {vocab_avoid}\n" if vocab_avoid else "")
        + f"2. jp_reading: object matching task_type='{reading_mode}' (STRICTLY obey Grammar/Vocab Scope — when in N5 Week 1-2, use ONLY basic everyday N5 kanji/vocab; forbid verb て形/ない形/た形 or N4+ grammar in Week 2 passages/questions):\n"
        f"   - STRICT LENGTH CAP: body_jp MUST be {lo}–{hi} Japanese characters (keep daily reading compact!).\n"
        "   - Fields: {task_type, title, scene_cn, body_jp, segments: [{text, ruby}] (put hiragana ruby ONLY on kanji segments and '' on kana/punctuation; concatenating segments[i].text MUST equal body_jp character-for-character), "
        f"{info_rule}, translation_cn, questions: array of EXACTLY 2 MCQs [{{question (Japanese), options (4 distinct Japanese choices), answer_index (0-3), evidence_quote (verbatim Japanese quote from body_jp/info_rows), explanation_cn (concise Chinese)}}]}}.\n"
        + (f"   - AVOID repeating these recent passage titles: {read_avoid}\n" if read_avoid else "")
    )

