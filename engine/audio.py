from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import os
import random
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .fallback_banks import JP_ADJ_BANK, JP_VERB_BANK


LOGGER = logging.getLogger(__name__)

# MPEG Layer III lookup tables (index 0/15 bitrates are free/bad; index 3 sample rate is reserved)
_BITRATES_V1_L3 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_BITRATES_V2_L3 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)
_SAMPLE_RATES = {
    3: (44100, 48000, 32000),  # MPEG-1
    2: (22050, 24000, 16000),  # MPEG-2
    0: (11025, 12000, 8000),   # MPEG-2.5
}

# Balanced TOEFL 2026 neural voice pool covering North America (en-US/en-CA), UK (en-GB), and Australia (en-AU).
# Excludes sibilant-heavy en-GB-SoniaNeural and en-GB-LibbyNeural.
ENGLISH_ACCENT_POOL: tuple[tuple[str, float, tuple[tuple[str, str], ...]], ...] = (
    (
        "美音",
        0.36,
        (
            ("en-US-AndrewMultilingualNeural", "male"),
            ("en-US-AvaMultilingualNeural", "female"),
            ("en-US-BrianMultilingualNeural", "male"),
            ("en-US-EmmaMultilingualNeural", "female"),
            ("en-US-GuyNeural", "male"),
            ("en-US-JennyNeural", "female"),
        ),
    ),
    (
        "英音",
        0.28,
        (
            ("en-GB-OliverNeural", "male"),
            ("en-GB-HollieNeural", "female"),
        ),
    ),
    (
        "澳音",
        0.26,
        (
            ("en-AU-WilliamMultilingualNeural", "male"),
            ("en-AU-NatashaNeural", "female"),
        ),
    ),
    (
        "加音",
        0.10,
        (
            ("en-CA-LiamNeural", "male"),
            ("en-CA-ClaraNeural", "female"),
        ),
    ),
)


_JP_PAREN_HINT_RE = re.compile(r"\([^)]*\)|（[^）]*）")


async def _edge_tts_synth_bytes(
    edge_tts_mod: Any,
    text: str,
    voice: str,
    tmp_path: Path,
    *,
    rate: str | None = None,
    timeout_seconds: int = 20,
    min_bytes: int = 128,
) -> tuple[bytes | None, Exception | None]:
    tmp_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        comm = (
            edge_tts_mod.Communicate(text, voice)
            if rate is None
            else edge_tts_mod.Communicate(text, voice, rate=rate)
        )
        await asyncio.wait_for(comm.save(str(tmp_path)), timeout=timeout_seconds)
        if tmp_path.exists() and tmp_path.stat().st_size > min_bytes:
            return tmp_path.read_bytes(), None
        return None, None
    except Exception as exc:
        return None, exc
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, path)


def parse_mp3_frame_header(payload: bytes, pos: int) -> dict[str, int | float] | None:
    """Parse a 4-byte MPEG-1 / MPEG-2 / MPEG-2.5 Layer III frame header at ``pos``."""
    if pos < 0 or pos + 4 > len(payload):
        return None
    b0, b1, b2, b3 = payload[pos], payload[pos + 1], payload[pos + 2], payload[pos + 3]
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return None
    ver = (b1 >> 3) & 0x03
    layer = (b1 >> 1) & 0x03
    if ver == 1 or layer != 1:
        return None
    br_idx = (b2 >> 4) & 0x0F
    sr_idx = (b2 >> 2) & 0x03
    pad = (b2 >> 1) & 0x01
    if br_idx == 0 or br_idx == 15 or sr_idx == 3:
        return None

    srates = _SAMPLE_RATES.get(ver)
    if not srates:
        return None
    sample_rate = srates[sr_idx]
    bitrates = _BITRATES_V1_L3 if ver == 3 else _BITRATES_V2_L3
    bitrate_kbps = bitrates[br_idx]
    if bitrate_kbps <= 0:
        return None

    if ver == 3:
        samples_per_frame = 1152
        frame_len = (144 * bitrate_kbps * 1000) // sample_rate + pad
    else:
        samples_per_frame = 576
        frame_len = (72 * bitrate_kbps * 1000) // sample_rate + pad

    if frame_len < 4:
        return None
    channel_mode = (b3 >> 6) & 0x03
    return {
        "ver": ver,
        "layer": layer,
        "bitrate_kbps": bitrate_kbps,
        "sample_rate": sample_rate,
        "pad": pad,
        "channel_mode": channel_mode,
        "samples_per_frame": samples_per_frame,
        "frame_len": frame_len,
        "duration_sec": samples_per_frame / sample_rate,
    }


def _is_vbr_metadata_frame(frame_bytes: bytes, header: dict[str, int | float]) -> bool:
    """Detect Xing / Info / VBRI header frames at the start of an MP3 stream."""
    ver = int(header["ver"])
    channel_mode = int(header["channel_mode"])
    if ver == 3:
        side_info_len = 17 if channel_mode == 3 else 32
    else:
        side_info_len = 9 if channel_mode == 3 else 17
    xing_offset = 4 + side_info_len
    if xing_offset + 4 <= len(frame_bytes):
        tag = frame_bytes[xing_offset : xing_offset + 4]
        if tag in (b"Xing", b"Info"):
            return True
    if 36 + 4 <= len(frame_bytes) and frame_bytes[36:40] == b"VBRI":
        return True
    return False


def extract_mp3_frames(
    payload: bytes,
    strip_vbr_header: bool = True,
) -> tuple[list[tuple[bytes, dict[str, int | float]]], float]:
    """Strip ID3 tags (and optional Xing/Info frame) and return ``(frames, total_seconds)``."""
    n = len(payload)
    if n < 16:
        return [], 0.0

    pos = 0
    if payload[:3] == b"ID3" and n >= 10:
        id3_size = (
            ((payload[6] & 0x7F) << 21)
            | ((payload[7] & 0x7F) << 14)
            | ((payload[8] & 0x7F) << 7)
            | (payload[9] & 0x7F)
        )
        pos = min(n, 10 + id3_size)

    end = n - 128 if n >= 128 and payload[-128:-125] == b"TAG" else n

    frames: list[tuple[bytes, dict[str, int | float]]] = []
    total_sec = 0.0
    first_frame_checked = False
    while pos + 4 <= end:
        hdr = parse_mp3_frame_header(payload, pos)
        if hdr is None:
            next_pos = payload.find(b"\xff", pos + 1)
            if next_pos == -1:
                break
            pos = next_pos
            continue
        flen = int(hdr["frame_len"])
        if pos + flen > end:
            break
        # Require sync confirmation on the following frame when not yet locked in
        if not frames and pos + flen + 4 <= end:
            if parse_mp3_frame_header(payload, pos + flen) is None:
                next_pos = payload.find(b"\xff", pos + 1)
                if next_pos == -1:
                    break
                pos = next_pos
                continue
        frame_bytes = payload[pos : pos + flen]
        pos += flen
        if strip_vbr_header and not first_frame_checked:
            first_frame_checked = True
            if _is_vbr_metadata_frame(frame_bytes, hdr):
                continue
        first_frame_checked = True
        frames.append((frame_bytes, hdr))
        total_sec += float(hdr["duration_sec"])

    return frames, total_sec


def _mp3_duration_seconds(payload: bytes) -> int | None:
    """Measure MP3 duration in whole seconds across MPEG-1 / MPEG-2 / MPEG-2.5."""
    frames, total_sec = extract_mp3_frames(payload, strip_vbr_header=True)
    if len(frames) < 10 or total_sec < 5.0:
        return None
    return int(round(total_sec))


def build_silent_mp3_frame(ref_frame: bytes) -> tuple[bytes, float] | None:
    """Construct a valid zero-payload silent MP3 frame matching ``ref_frame``'s header."""
    hdr = parse_mp3_frame_header(ref_frame, 0)
    if hdr is None:
        return None
    ver = int(hdr["ver"])
    sample_rate = int(hdr["sample_rate"])
    bitrate_kbps = int(hdr["bitrate_kbps"])
    frame_len = (
        (144 * bitrate_kbps * 1000) // sample_rate
        if ver == 3
        else (72 * bitrate_kbps * 1000) // sample_rate
    )
    if frame_len < 4:
        return None
    b0 = ref_frame[0]
    b1 = ref_frame[1] | 0x01  # No CRC
    b2 = ref_frame[2] & ~0x02  # Padding bit = 0
    b3 = ref_frame[3]
    silent_frame = bytes((b0, b1, b2, b3)) + (b"\x00" * (frame_len - 4))
    return silent_frame, float(hdr["duration_sec"])


def assign_toefl_voices(
    speakers: list[dict[str, Any]],
    run_date: str,
    *,
    exclude_voices: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically assign diverse neural voices/accents based on ``run_date``."""
    seed = int.from_bytes(
        hashlib.sha256(f"{run_date}-toefl-voices".encode("utf-8")).digest()[:8],
        "big",
    )
    rng = random.Random(seed)
    accents = [item[0] for item in ENGLISH_ACCENT_POOL]
    weights = [item[1] for item in ENGLISH_ACCENT_POOL]
    accent_map = {item[0]: item[2] for item in ENGLISH_ACCENT_POOL}
    excluded = set(exclude_voices or ())

    def _pick_accent(exclude: str | None = None) -> str:
        filtered = [
            (a, w) for a, w in zip(accents, weights) if a != exclude
        ]
        if not filtered:
            return accents[0]
        names, wts = zip(*filtered)
        return rng.choices(names, weights=wts, k=1)[0]

    def _pick_voice(
        accent: str,
        desired_gender: str,
        blocked: set[str] | None = None,
    ) -> tuple[str, str]:
        candidates = accent_map.get(accent, ENGLISH_ACCENT_POOL[0][2])
        gender = "male" if str(desired_gender).lower().startswith("m") else "female"
        blocked_set = blocked or set()
        matched_free = [v for v, g in candidates if g == gender and v not in blocked_set]
        if matched_free:
            return rng.choice(matched_free), gender
        all_free = [(v, g) for v, g in candidates if v not in blocked_set]
        if all_free:
            return rng.choice(all_free)
        matched = [v for v, g in candidates if g == gender]
        if matched:
            return rng.choice(matched), gender
        # Some accents only have one voice of each gender; fall back cleanly
        v, g = rng.choice(candidates)
        return v, g

    assigned: list[dict[str, Any]] = []
    used_voices: set[str] = set()

    for idx, spk in enumerate(speakers or [{"id": "A", "role": "Speaker", "gender": "female"}]):
        desired_gender = "male" if str(spk.get("gender", "female" if idx % 2 == 0 else "male")).lower().startswith("m") else "female"
        blocked = used_voices | excluded
        accent = _pick_accent()
        voice, actual_gender = _pick_voice(accent, desired_gender, blocked=blocked)
        if voice in blocked:
            # Prefer a gender-matching voice across all other accents not yet used or excluded
            pool_free = [
                (acc, v, g)
                for acc, _, vs in ENGLISH_ACCENT_POOL
                for v, g in vs
                if v not in blocked and g == desired_gender
            ] or [
                (acc, v, g)
                for acc, _, vs in ENGLISH_ACCENT_POOL
                for v, g in vs
                if v not in blocked
            ] or [
                (acc, v, g)
                for acc, _, vs in ENGLISH_ACCENT_POOL
                for v, g in vs
                if v not in used_voices and g == desired_gender
            ]
            if pool_free:
                accent, voice, actual_gender = rng.choice(pool_free)
            else:
                alt_accent = _pick_accent(exclude=accent)
                voice, actual_gender = _pick_voice(alt_accent, desired_gender, blocked=used_voices)
                accent = alt_accent

        used_voices.add(voice)
        assigned.append(
            {
                "id": str(spk.get("id", chr(65 + idx))).strip() or chr(65 + idx),
                "role": str(spk.get("role", f"Speaker {chr(65 + idx)}")).strip(),
                "gender": actual_gender,
                "accent_cn": accent,
                "voice": voice,
            }
        )
    return assigned


def _segment_cue_label(part_name: str, segment_idx: int) -> str:
    """Return spoken transition cue text for segment >= 1 in multi-segment TOEFL formats."""
    low = str(part_name or "").lower()
    if segment_idx < 1:
        return ""
    if "conversation" in low or "对话" in str(part_name):
        return f"Conversation {segment_idx + 1}."
    if "announcement" in low or "公告" in str(part_name):
        return f"Announcement {segment_idx + 1}."
    if "choose a response" in low or "听句选答" in str(part_name):
        return f"Question {segment_idx + 1}."
    return ""


def assign_segment_voices(
    speakers: list[dict[str, Any]],
    run_date: str,
    num_segments: int,
) -> list[list[dict[str, Any]]]:
    """Assign distinct voice/accent combinations across consecutive segments of a multi-segment track."""
    count = max(1, int(num_segments))
    segments: list[list[dict[str, Any]]] = []
    prev_voices: set[str] = set()
    for seg_idx in range(count):
        seed_key = run_date if seg_idx == 0 else f"{run_date}-seg-{seg_idx}"
        assigned = assign_toefl_voices(
            speakers,
            seed_key,
            exclude_voices=prev_voices if seg_idx > 0 else None,
        )
        segments.append(assigned)
        prev_voices = {s["voice"] for s in assigned if s.get("voice")}
    return segments


assign_ielts_voices = assign_toefl_voices  # legacy alias, internal callers use TOEFL naming


def toefl_tts_rate(part: str) -> str:
    """Return natural TOEFL edge-tts rate (+0% for campus conversations/announcements, +4% for academic talks)."""
    text = str(part or "").strip()
    lower = text.lower()
    if (
        "1" in text
        or "2" in text
        or "conversation" in lower
        or "announcement" in lower
        or "choose a response" in lower
        or "对话" in text
        or "公告" in text
        or "听句选答" in text
    ):
        return "+0%"
    return "+4%"


ielts_tts_rate = toefl_tts_rate  # legacy alias, internal callers use TOEFL naming


def stitch_toefl_mp3_segments(
    line_records: list[dict[str, Any]],
    short_pause_sec: float = 0.08,
    normal_pause_sec: float = 0.08,
    switch_speaker_pause_sec: float = 0.22,
    topic_pause_sec: float = 2.4,
) -> tuple[bytes, list[dict[str, float]]] | None:
    """Stitch per-line MP3 payloads with layered frame-level silence and return ``(mp3_bytes, timestamps)``."""
    if not line_records:
        return None

    chunks: list[bytes] = []
    timestamps: list[dict[str, float]] = []
    cursor_sec = 0.0
    prev_speaker: str | None = None
    prev_pause_after = "normal"
    prev_last_frame: bytes | None = None

    for idx, rec in enumerate(line_records):
        speaker = str(rec.get("speaker", "A"))
        pause_after = str(rec.get("pause_after", "normal")).strip().lower()
        if pause_after not in {"short", "normal", "topic"}:
            pause_after = "normal"

        pre_frames = rec.get("frames")
        if pre_frames is not None:
            frames = pre_frames
            line_dur = float(rec.get("duration") or 0.0)
        else:
            payload = rec.get("payload") or b""
            frames, line_dur = extract_mp3_frames(payload, strip_vbr_header=True)
        if not frames or line_dur <= 0:
            LOGGER.warning("Line %s produced no valid MP3 frames.", idx)
            return None

        if prev_last_frame is not None:
            if prev_pause_after == "topic":
                pause_target = topic_pause_sec
            elif speaker != prev_speaker:
                pause_target = switch_speaker_pause_sec
            elif prev_pause_after == "short":
                pause_target = short_pause_sec
            else:
                pause_target = normal_pause_sec

            silent_built = build_silent_mp3_frame(prev_last_frame)
            if silent_built is not None:
                s_frame, s_dur = silent_built
                n_frames = max(1, int(round(pause_target / s_dur)))
                chunks.append(s_frame * n_frames)
                cursor_sec += n_frames * s_dur

            if prev_pause_after == "topic":
                pre_cue_frames = rec.get("cue_frames")
                if pre_cue_frames is not None:
                    cue_frames = pre_cue_frames
                    cue_dur = float(rec.get("cue_duration") or 0.0)
                else:
                    cue_payload = rec.get("cue_payload") or b""
                    cue_frames, cue_dur = (
                        extract_mp3_frames(cue_payload, strip_vbr_header=True)
                        if cue_payload
                        else ([], 0.0)
                    )
                if cue_frames and cue_dur > 0:
                    for cf_bytes, _ in cue_frames:
                        chunks.append(cf_bytes)
                    cursor_sec += cue_dur
                    cue_tail_pause = float(rec.get("cue_pause_sec", 0.55))
                    cue_silent = build_silent_mp3_frame(cue_frames[-1][0])
                    if cue_silent is not None and cue_tail_pause > 0:
                        cs_frame, cs_dur = cue_silent
                        c_n = max(1, int(round(cue_tail_pause / cs_dur)))
                        chunks.append(cs_frame * c_n)
                        cursor_sec += c_n * cs_dur

        start_sec = cursor_sec
        for f_bytes, _ in frames:
            chunks.append(f_bytes)
        cursor_sec += line_dur
        end_sec = cursor_sec

        timestamps.append(
            {
                "start_sec": round(start_sec, 2),
                "end_sec": round(end_sec, 2),
            }
        )
        prev_speaker = speaker
        prev_pause_after = pause_after
        prev_last_frame = frames[-1][0]

    return b"".join(chunks), timestamps


stitch_ielts_mp3_segments = stitch_toefl_mp3_segments  # legacy alias, internal callers use TOEFL naming


def stage_english_toefl_audio(
    output_dir: Path,
    study_pack: dict[str, Any] | None,
    run_date: str,
    timeout_seconds: int = 25,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Synthesize TOEFL listening lines via edge-tts, stitch to ``audio/today.mp3``, and stamp timings."""
    if not isinstance(study_pack, dict):
        return {}, None
    pack = copy.deepcopy(study_pack)
    toefl = pack.get("toefl_listening") or pack.get("ielts_listening")
    if not isinstance(toefl, dict) or not isinstance(toefl.get("lines"), list) or not toefl["lines"]:
        LOGGER.warning("TOEFL listening script missing or empty; skipping synthetic English audio.")
        return pack, None

    try:
        import edge_tts  # type: ignore[import-not-found]
    except ImportError:
        LOGGER.warning("edge-tts is not installed; falling back to external English audio.")
        return pack, None

    lines = toefl["lines"]
    part_label_str = str(toefl.get("part") or toefl.get("part_label") or "")
    # Partition lines into segments split at pause_after == "topic"
    line_segments: list[int] = []
    cur_seg = 0
    for i, line in enumerate(lines):
        line_segments.append(cur_seg)
        if str(line.get("pause_after", "normal")).strip().lower() == "topic" and i < len(lines) - 1:
            cur_seg += 1
    num_segments = cur_seg + 1

    raw_speakers = list(toefl.get("speakers") or [])
    seg_speaker_lists = assign_segment_voices(raw_speakers, run_date, num_segments)
    speakers = seg_speaker_lists[0]
    seg_voice_maps = [
        {s["id"]: s["voice"] for s in seg_spks}
        for seg_spks in seg_speaker_lists
    ]
    seg_gender_maps = [
        {s["id"]: s["gender"] for s in seg_spks}
        for seg_spks in seg_speaker_lists
    ]
    default_voice = speakers[0]["voice"] if speakers else "en-GB-HollieNeural"
    tts_rate = toefl_tts_rate(part_label_str)
    narrator_cue_voice = "en-US-JennyNeural"
    if speakers and speakers[0]["voice"] == narrator_cue_voice:
        narrator_cue_voice = "en-GB-OliverNeural"

    def _fallback_voice_for_gender(desired_gender: str, failed_voice: str) -> str:
        target_g = "male" if str(desired_gender).lower().startswith("m") else "female"
        for _, _, vs in ENGLISH_ACCENT_POOL:
            for v, g in vs:
                if g == target_g and v != failed_voice:
                    return v
        return default_voice

    async def _synth_text(
        text: str,
        voice: str,
        tmp: Path,
        sem: asyncio.Semaphore,
        fallback_gender: str = "female",
        tag: str = "line",
    ) -> bytes | None:
        for attempt in range(2):
            use_voice = voice if attempt == 0 else _fallback_voice_for_gender(fallback_gender, voice)
            async with sem:
                data, exc = await _edge_tts_synth_bytes(
                    edge_tts,
                    text,
                    use_voice,
                    tmp,
                    rate=tts_rate,
                    timeout_seconds=timeout_seconds,
                    min_bytes=128,
                )
            if data is not None:
                return data
            if exc is not None:
                LOGGER.warning(
                    "English TOEFL TTS failed on %s (voice=%s, attempt %s): %s",
                    tag,
                    use_voice,
                    attempt + 1,
                    exc,
                )
            if attempt == 0:
                await asyncio.sleep(0.5)
        return None

    async def _run_all() -> tuple[list[bytes | None], dict[int, bytes]]:
        sem = asyncio.Semaphore(3)
        results: list[bytes | None] = [None] * len(lines)
        cue_map: dict[int, bytes] = {}

        async def _synth_line(idx: int, line: dict[str, Any]) -> None:
            text = str(line.get("text", "")).strip()
            if not text:
                return
            seg_i = line_segments[idx]
            spk_id = str(line.get("speaker", "A")).strip()
            voice = seg_voice_maps[seg_i].get(spk_id, default_voice)
            gender = seg_gender_maps[seg_i].get(spk_id, "female")
            tmp = output_dir / "audio" / f".toefl_tmp_{idx}.mp3"
            results[idx] = await _synth_text(text, voice, tmp, sem, fallback_gender=gender, tag=f"line {idx}")

        async def _synth_cue(seg_i: int, cue_text: str) -> None:
            tmp = output_dir / "audio" / f".toefl_cue_{seg_i}.mp3"
            data = await _synth_text(cue_text, narrator_cue_voice, tmp, sem, fallback_gender="female", tag=f"cue {seg_i}")
            if data:
                cue_map[seg_i] = data

        tasks = [_synth_line(i, line) for i, line in enumerate(lines)]
        for seg_i in range(1, num_segments):
            cue_label = _segment_cue_label(part_label_str, seg_i)
            if cue_label:
                tasks.append(_synth_cue(seg_i, cue_label))
        await asyncio.gather(*tasks)
        return results, cue_map

    try:
        payloads, cue_payloads = asyncio.run(_run_all())
    except Exception as exc:
        LOGGER.warning("English TOEFL audio synthesis runner failed: %s", exc)
        return pack, None

    if any(p is None for p in payloads):
        LOGGER.warning(
            "English TOEFL audio synthesis incomplete (%s/%s lines); falling back.",
            sum(1 for p in payloads if p is not None),
            len(lines),
        )
        return pack, None

    # Parse each line and cue MP3 payload once and reuse frames across full + per-question stitches.
    parsed_lines: list[tuple[list[tuple[bytes, dict[str, int | float]]], float]] = [
        extract_mp3_frames(p or b"", strip_vbr_header=True) for p in payloads
    ]
    parsed_cues: dict[int, tuple[list[tuple[bytes, dict[str, int | float]]], float]] = {
        seg_i: extract_mp3_frames(c_bytes, strip_vbr_header=True)
        for seg_i, c_bytes in cue_payloads.items()
    }

    records = []
    for i, line in enumerate(lines):
        seg_i = line_segments[i]
        is_seg_start = i > 0 and seg_i > line_segments[i - 1]
        l_frames, l_dur = parsed_lines[i]
        rec_item: dict[str, Any] = {
            "speaker": str(line.get("speaker", "A")).strip(),
            "pause_after": str(line.get("pause_after", "normal")).strip().lower(),
            "frames": l_frames,
            "duration": l_dur,
        }
        if is_seg_start and seg_i in parsed_cues:
            c_frames, c_dur = parsed_cues[seg_i]
            rec_item["cue_frames"] = c_frames
            rec_item["cue_duration"] = c_dur
            rec_item["cue_pause_sec"] = 0.55
        records.append(rec_item)
    stitched = stitch_toefl_mp3_segments(records)
    if stitched is None:
        LOGGER.warning("Failed to stitch TOEFL MP3 segments; falling back.")
        return pack, None

    merged_bytes, timestamps = stitched
    target_rel = "audio/today.mp3"
    _atomic_write_bytes(output_dir / "audio" / "today.mp3", merged_bytes)

    measured_sec = float(timestamps[-1]["end_sec"]) if timestamps else 0.0
    total_int = max(1, int(round(measured_sec)))
    duration_fmt = f"{total_int // 60}:{total_int % 60:02d}"

    for idx, line in enumerate(lines):
        line["index"] = idx
        line["start_sec"] = timestamps[idx]["start_sec"]
        line["end_sec"] = timestamps[idx]["end_sec"]

    for q in pack.get("listening_quiz") or []:
        if not isinstance(q, dict):
            continue
        raw_indices = q.get("replay_line_indices")
        if not isinstance(raw_indices, list):
            continue
        valid_indices = [
            int(i)
            for i in raw_indices
            if isinstance(i, int) and not isinstance(i, bool) and 0 <= int(i) < len(lines)
        ]
        if valid_indices:
            q["replay_line_indices"] = valid_indices
            q["replay_start_sec"] = round(
                min(float(lines[i]["start_sec"]) for i in valid_indices), 2
            )
            q["replay_end_sec"] = round(
                max(float(lines[i]["end_sec"]) for i in valid_indices), 2
            )

    role_by_id = {s["id"]: s["role"] for s in speakers}
    is_dialogue = len(speakers) > 1
    seg_to_line_indices: dict[int, list[int]] = {}
    for li, seg_i in enumerate(line_segments):
        seg_to_line_indices.setdefault(seg_i, []).append(li)

    quiz_list = [q for q in (pack.get("listening_quiz") or []) if isinstance(q, dict)]
    for q_idx, q in enumerate(quiz_list):
        target_indices: list[int] = []
        raw_replay = q.get("replay_line_indices")
        if isinstance(raw_replay, list):
            target_indices = sorted(
                {
                    int(i)
                    for i in raw_replay
                    if isinstance(i, int) and not isinstance(i, bool) and 0 <= int(i) < len(lines)
                }
            )
        if not target_indices:
            if num_segments == len(quiz_list) and q_idx in seg_to_line_indices:
                target_indices = list(seg_to_line_indices[q_idx])
            elif num_segments == 2 and len(quiz_list) == 4:
                seg_key = 0 if q_idx < 2 else 1
                target_indices = list(seg_to_line_indices.get(seg_key, []))
            else:
                target_indices = list(range(len(lines)))

        if not target_indices:
            continue
        q_records = [
            {
                "speaker": str(lines[i].get("speaker", "A")).strip(),
                "pause_after": (
                    "normal"
                    if str(lines[i].get("pause_after", "normal")).strip().lower() == "topic"
                    else str(lines[i].get("pause_after", "normal")).strip().lower()
                ),
                "frames": parsed_lines[i][0],
                "duration": parsed_lines[i][1],
            }
            for i in target_indices
            if parsed_lines[i][0]
        ]
        q_stitched = stitch_toefl_mp3_segments(q_records)
        if q_stitched is not None:
            q_bytes, _ = q_stitched
            q_rel = f"audio/listening_q{q_idx + 1}.mp3"
            _atomic_write_bytes(output_dir / q_rel, q_bytes)
            q["audio_url"] = q_rel
            q["transcript_lines"] = [
                {
                    "speaker": role_by_id.get(str(lines[i].get("speaker", "A")).strip(), str(lines[i].get("speaker", "A")).strip())
                    if is_dialogue
                    else "",
                    "text": str(lines[i].get("text", "")).strip(),
                }
                for i in target_indices
                if str(lines[i].get("text", "")).strip()
            ]

    accents_unique = list(dict.fromkeys(s["accent_cn"] for s in speakers if s.get("accent_cn")))
    accent_summary = " × ".join(accents_unique) if accents_unique else "美音"

    toefl["speakers"] = speakers
    toefl["duration_seconds"] = total_int
    toefl["duration"] = duration_fmt
    toefl["accent_summary"] = accent_summary
    pack["toefl_listening"] = toefl

    transcript_paras = []
    for line in lines:
        spk_id = str(line.get("speaker", "A")).strip()
        txt = str(line.get("text", "")).strip()
        if is_dialogue:
            label = role_by_id.get(spk_id, spk_id)
            transcript_paras.append(f"{label}: {txt}")
        else:
            transcript_paras.append(txt)

    primary_item = {
        "title": str(toefl.get("title", "TOEFL Listening Practice")).strip(),
        "url": "",
        "summary": str(toefl.get("summary_en", "")).strip(),
        "summary_en": str(toefl.get("summary_en", "")).strip(),
        "summary_cn": str(toefl.get("summary_cn", "")).strip(),
        "keywords": list(toefl.get("keywords") or [])[:5],
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "TOEFL Studio (Pure Voice)",
        "level": "TOEFL 100+",
        "minutes": max(1, int(round(total_int / 60))),
        "toefl_part": str(toefl.get("part_label") or toefl.get("part") or "").strip(),
        "scenario_cn": str(toefl.get("scenario_cn", "")).strip(),
        "accent_summary": accent_summary,
        "speakers": speakers,
        "audio_url": "",
        "local_audio_path": target_rel,
        "duration": duration_fmt,
        "duration_seconds": total_int,
        "media_type": "audio",
        "captions": False,
        "has_transcript": True,
        "proxy_required": False,
        "audio_playable": True,
        "transcript": "\n\n".join(transcript_paras),
        "kind": "listening",
        "is_synthetic_toefl": True,
    }
    return pack, primary_item


stage_english_ielts_audio = stage_english_toefl_audio  # legacy alias, internal callers use TOEFL naming


def stage_primary_listening_audio(
    output_dir: Path,
    learning_snapshot: dict[str, Any] | None,
    user_agent: str,
    timeout_seconds: int = 25,
    max_bytes: int = 20 * 1024 * 1024,
) -> str | None:
    if not learning_snapshot:
        return None
    options = list(learning_snapshot.get("listening_options") or [])
    primary = options[0] if options else learning_snapshot.get("listening")
    if not isinstance(primary, dict):
        return None

    candidates: list[str] = []
    for raw in (primary.get("audio_url", ""), primary.get("podcast_audio_url", "")):
        url = str(raw).strip()
        if url and url not in candidates:
            candidates.append(url)
    if not candidates:
        return None

    target_rel = "audio/today.mp3"
    target_path = output_dir / "audio" / "today.mp3"
    for audio_url in candidates:
        req = urllib.request.Request(
            audio_url,
            headers={"User-Agent": user_agent or "Mozilla/5.0 DailyBrief/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                content_type = (resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    LOGGER.warning("Skipping primary audio staging: received HTML from %s", audio_url)
                    continue
                chunks: list[bytes] = []
                total = 0
                too_big = False
                while True:
                    buf = resp.read(65536)
                    if not buf:
                        break
                    total += len(buf)
                    if total > max_bytes:
                        LOGGER.warning(
                            "Skipping primary audio staging: exceeds %s bytes (%s)",
                            max_bytes,
                            audio_url,
                        )
                        too_big = True
                        break
                    chunks.append(buf)
            if too_big or total == 0:
                continue
            data = b"".join(chunks)
            _atomic_write_bytes(target_path, data)
            actual_sec = _mp3_duration_seconds(data)
            if actual_sec is not None:
                primary["duration_seconds"] = actual_sec
                primary["duration"] = f"{actual_sec // 60}:{actual_sec % 60:02d}"
            return target_rel
        except (OSError, urllib.error.URLError, ValueError) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            LOGGER.warning("Primary audio staging failed (%s): %s", audio_url, exc)
    return None


def clean_jp_drill_tts_text(text: str) -> str:
    """Strip inline reading hints like ``来ます(きます)`` for clean TTS."""
    return _JP_PAREN_HINT_RE.sub("", str(text or "")).strip()


def jp_drill_audio_filename(text: str) -> str:
    clean = clean_jp_drill_tts_text(text)
    digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:10]
    return f"jp_drill_{digest}.mp3"


def extract_jp_drill_texts() -> list[str]:
    """Return unique spoken Japanese forms used by the offline conjugation reflex drill."""
    seen: set[str] = set()
    ordered: list[str] = []

    def _add(raw: str) -> None:
        cleaned = clean_jp_drill_tts_text(raw)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)

    for v in JP_VERB_BANK:
        for field in ("dict", "masu", "masen", "mashita", "te", "nai", "ta"):
            _add(v.get(field, ""))
    for a in JP_ADJ_BANK:
        for field in ("pres", "neg", "past", "pastNeg"):
            _add(a.get(field, ""))
    return ordered


def stage_japanese_audio(
    output_dir: Path,
    study_pack: dict[str, Any] | None,
    timeout_seconds: int = 20,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    if not isinstance(study_pack, dict):
        return {}
    pack = copy.deepcopy(study_pack)

    audio_dir = output_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    resolved_cache_dir = (
        cache_dir
        if cache_dir is not None
        else output_dir.parent / "data" / "jp_drill_audio_cache"
    )
    generated_names: set[str] = set()
    drill_audio_map: dict[str, str] = {}
    # (text, voice, rel_path, setter, cache_target_or_None)
    jobs: list[tuple[str, str, str, Any, Path | None]] = []

    listening_mode = str(pack.get("jp_listening_mode") or "dialogue").strip()
    qr_items = pack.get("jp_quick_response")
    if listening_mode == "quick_response" and isinstance(qr_items, list) and qr_items:
        for idx, qr in enumerate(qr_items):
            if not isinstance(qr, dict):
                continue
            gender = str(qr.get("speaker_gender", "")).strip().lower()
            prompt_voice = "ja-JP-KeitaNeural" if gender == "male" else "ja-JP-NanamiNeural"
            reply_voice = "ja-JP-NanamiNeural" if prompt_voice == "ja-JP-KeitaNeural" else "ja-JP-KeitaNeural"
            p_text = str(qr.get("prompt_jp") or "").strip()
            if p_text:
                rel_p = f"audio/jp_qr_{idx}_prompt.mp3"

                def _set_qr_p(p: str, target: dict[str, Any] = qr) -> None:
                    target["prompt_audio_path"] = p

                jobs.append((p_text, prompt_voice, rel_p, _set_qr_p, None))
            opts = [str(o).strip() for o in (qr.get("options") or [])]
            qr["option_audio_paths"] = [""] * len(opts)
            for opt_idx, opt_text in enumerate(opts):
                if not opt_text:
                    continue
                rel_opt = f"audio/jp_qr_{idx}_opt_{opt_idx}.mp3"

                def _set_qr_opt(p: str, target: dict[str, Any] = qr, pos: int = opt_idx) -> None:
                    paths = target.get("option_audio_paths")
                    if isinstance(paths, list) and 0 <= pos < len(paths):
                        paths[pos] = p

                jobs.append((opt_text, reply_voice, rel_opt, _set_qr_opt, None))
    else:
        dlg = pack.get("jp_dialogue")
        if isinstance(dlg, dict):
            lines = dlg.get("lines") or []
            first_speaker = str(lines[0].get("speaker", "A")) if lines else "A"
            male_markers = ("男", "彼氏", "おとこ", "male", "m")
            female_markers = ("女", "彼女", "おんな", "female", "f")

            def _detect_speaker_gender(line_obj: dict[str, Any]) -> str | None:
                explicit = str(line_obj.get("gender", "")).strip().lower()
                if explicit in {"male", "m"}:
                    return "male"
                if explicit in {"female", "f"}:
                    return "female"
                spk_raw = str(line_obj.get("speaker", "")).strip().lower()
                if spk_raw in {"male", "m"} or any(m in spk_raw for m in male_markers[:3]):
                    return "male"
                if spk_raw in {"female", "f"} or any(f in spk_raw for f in female_markers[:3]):
                    return "female"
                return None

            speaker_gender: dict[str, str] = {}
            for line_obj in lines:
                if not isinstance(line_obj, dict):
                    continue
                spk = str(line_obj.get("speaker", "A"))
                detected = _detect_speaker_gender(line_obj)
                if detected and spk not in speaker_gender:
                    speaker_gender[spk] = detected

            if first_speaker not in speaker_gender:
                other_genders = {g for spk, g in speaker_gender.items() if spk != first_speaker}
                speaker_gender[first_speaker] = "male" if other_genders == {"female"} else "female"
            default_other_gender = "male" if speaker_gender[first_speaker] == "female" else "female"

            for idx, line in enumerate(lines):
                if not isinstance(line, dict):
                    continue
                text = str(line.get("jp_plain", "")).strip()
                if not text:
                    continue
                speaker = str(line.get("speaker", "A"))
                resolved_gender = speaker_gender.get(
                    speaker,
                    speaker_gender[first_speaker] if speaker == first_speaker else default_other_gender,
                )
                voice = (
                    "ja-JP-KeitaNeural"
                    if resolved_gender == "male"
                    else "ja-JP-NanamiNeural"
                )
                rel_path = f"audio/jp_dlg_{idx}.mp3"

                def _set_dlg(p: str, target: dict[str, Any] = line) -> None:
                    target["audio_path"] = p

                jobs.append((text, voice, rel_path, _set_dlg, None))

    for idx, phon in enumerate(pack.get("jp_phonetics") or []):
        if not isinstance(phon, dict):
            continue
        word_text = str(
            phon.get("target_kana") or phon.get("target_word") or ""
        ).strip()
        if word_text:
            rel_word = f"audio/jp_phon_word_{idx}.mp3"

            def _set_pw(p: str, target: dict[str, Any] = phon) -> None:
                target["word_audio_path"] = p

            jobs.append((word_text, "ja-JP-NanamiNeural", rel_word, _set_pw, None))

        dist_text = str(
            phon.get("distractor_kana") or phon.get("distractor_word") or ""
        ).strip()
        if dist_text:
            rel_dist = f"audio/jp_phon_dist_{idx}.mp3"

            def _set_pd(p: str, target: dict[str, Any] = phon) -> None:
                target["distractor_audio_path"] = p

            jobs.append((dist_text, "ja-JP-NanamiNeural", rel_dist, _set_pd, None))

        sent_text = str(phon.get("sample_sentence", "")).strip()
        if sent_text:
            rel_sent = f"audio/jp_phon_sent_{idx}.mp3"

            def _set_ps(p: str, target: dict[str, Any] = phon) -> None:
                target["sentence_audio_path"] = p

            jobs.append((sent_text, "ja-JP-NanamiNeural", rel_sent, _set_ps, None))

    for idx, item in enumerate(pack.get("jp_translation") or []):
        if not isinstance(item, dict):
            continue
        text = str(item.get("polite_jp", "")).strip()
        if not text:
            continue
        rel_trans = f"audio/jp_trans_{idx}.mp3"

        def _set_tr(p: str, target: dict[str, Any] = item) -> None:
            target["audio_path"] = p

        jobs.append((text, "ja-JP-NanamiNeural", rel_trans, _set_tr, None))

    for idx, item in enumerate(pack.get("jp_builder") or []):
        if not isinstance(item, dict):
            continue
        prefix = str(item.get("prefix_jp", "")).strip()
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        suffix = str(item.get("suffix_jp", "")).strip()
        text = f"{prefix}{''.join(chunks)}{suffix}"
        if not text:
            continue
        rel_builder = f"audio/jp_builder_{idx}.mp3"

        def _set_builder(p: str, target: dict[str, Any] = item) -> None:
            target["audio_path"] = p

        jobs.append((text, "ja-JP-NanamiNeural", rel_builder, _set_builder, None))

    for idx, item in enumerate(pack.get("jp_particle_cloze") or []):
        if not isinstance(item, dict):
            continue
        filled = str(item.get("template_jp", ""))
        for blank in item.get("blanks") or []:
            if isinstance(blank, dict):
                filled = filled.replace("___", str(blank.get("answer", "")).strip(), 1)
        filled = filled.strip()
        if not filled:
            continue
        rel_cloze = f"audio/jp_cloze_{idx}.mp3"

        def _set_cloze(p: str, target: dict[str, Any] = item) -> None:
            target["audio_path"] = p

        jobs.append((filled, "ja-JP-NanamiNeural", rel_cloze, _set_cloze, None))

    drill_cache_hits = 0
    for drill_text in extract_jp_drill_texts():
        fname = jp_drill_audio_filename(drill_text)
        rel_drill = f"audio/{fname}"
        cached_file = resolved_cache_dir / fname
        target_file = audio_dir / fname
        try:
            cached_size = cached_file.stat().st_size
        except OSError:
            cached_size = 0
        if cached_size > 256:
            try:
                needs_copy = True
                try:
                    needs_copy = target_file.stat().st_size != cached_size
                except OSError:
                    needs_copy = True
                if needs_copy:
                    _atomic_write_bytes(target_file, cached_file.read_bytes())
                generated_names.add(fname)
                drill_audio_map[drill_text] = rel_drill
                drill_cache_hits += 1
                continue
            except OSError as exc:
                LOGGER.warning("Failed copying cached drill audio %s: %s", fname, exc)

        def _set_drill(p: str, key: str = drill_text) -> None:
            drill_audio_map[key] = p

        jobs.append((drill_text, "ja-JP-NanamiNeural", rel_drill, _set_drill, cached_file))

    if jobs:
        try:
            import edge_tts  # type: ignore[import-not-found]
        except ImportError:
            LOGGER.info("edge-tts is not installed; skipping remaining Japanese MP3 synthesis.")
            edge_tts = None

        if edge_tts is not None:
            eff_timeout = max(timeout_seconds, 20)
            ok_count = 0

            async def _run_all() -> int:
                sem = asyncio.Semaphore(3)
                local_ok = 0

                async def _synth(
                    text: str,
                    voice: str,
                    rel_path: str,
                    setter: Any,
                    cache_target: Path | None,
                ) -> bool:
                    target = output_dir / rel_path
                    tmp = target.with_suffix(".mp3.tmp")
                    alt_voice = "ja-JP-KeitaNeural" if voice == "ja-JP-NanamiNeural" else "ja-JP-NanamiNeural"
                    last_exc: Exception | None = None
                    for attempt in range(3):
                        use_voice = alt_voice if attempt == 2 else voice
                        async with sem:
                            payload, exc = await _edge_tts_synth_bytes(
                                edge_tts,
                                text,
                                use_voice,
                                tmp,
                                rate=None,
                                timeout_seconds=eff_timeout,
                                min_bytes=256,
                            )
                        if payload is not None:
                            _atomic_write_bytes(target, payload)
                            if cache_target is not None:
                                _atomic_write_bytes(cache_target, payload)
                            setter(rel_path)
                            generated_names.add(target.name)
                            return True
                        last_exc = exc
                        if attempt < 2:
                            await asyncio.sleep(0.5 * (attempt + 1))
                    if last_exc is not None:
                        LOGGER.warning(
                            "Japanese TTS failed for %s after 3 attempts: %s",
                            rel_path,
                            last_exc,
                        )
                    return False

                results = await asyncio.gather(
                    *(
                        _synth(text, voice, rel, fn, cache_tgt)
                        for text, voice, rel, fn, cache_tgt in jobs
                    )
                )
                local_ok = sum(1 for r in results if r)
                return local_ok

            try:
                ok_count = asyncio.run(_run_all())
                LOGGER.info("Japanese audio staged: %d/%d ok (mode=%s)", ok_count, len(jobs), listening_mode)
            except Exception as exc:
                LOGGER.warning("Japanese audio staging runner failed: %s", exc)

    if drill_audio_map:
        pack["jp_drill_audio_map"] = drill_audio_map
        LOGGER.info(
            "Japanese drill audio staged: %s total (%s from cache, %s synthesized).",
            len(drill_audio_map),
            drill_cache_hits,
            len(drill_audio_map) - drill_cache_hits,
        )

    if generated_names:
        for old_file in audio_dir.glob("jp_*.mp3"):
            if old_file.name not in generated_names:
                try:
                    old_file.unlink()
                except OSError:
                    pass

    return pack


def stage_speaking_interview_audio(
    output_dir: Path,
    study_pack: dict[str, Any] | None,
    run_date: str,
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    """Synthesize interview prompt MP3s (audio/interview_1..4.mp3) and standalone Listen & Repeat MP3s (audio/repeat_1..7.mp3)."""
    if not isinstance(study_pack, dict):
        return {}
    pack = copy.deepcopy(study_pack)
    interview = pack.get("speaking_interview")
    questions = (
        [q for q in interview["questions"] if isinstance(q, dict) and str(q.get("question_en", "")).strip()]
        if isinstance(interview, dict) and isinstance(interview.get("questions"), list)
        else []
    )
    raw_repeats = pack.get("speaking_repeat")
    repeat_items = (
        [
            r if isinstance(r, dict) else {"id": i + 1, "text": str(r or "").strip()}
            for i, r in enumerate(raw_repeats)
            if (str(r.get("text", "")).strip() if isinstance(r, dict) else str(r or "").strip())
        ][:7]
        if isinstance(raw_repeats, list)
        else []
    )
    if not questions and not repeat_items:
        return pack

    try:
        import edge_tts  # type: ignore[import-not-found]
    except ImportError:
        LOGGER.info("edge-tts is not installed; speaking audio will use browser TTS fallback.")
        return pack

    voice = assign_toefl_voices(
        [{"id": "I", "role": "Interviewer", "gender": "female"}],
        f"{run_date}-interview",
    )[0]["voice"]
    repeat_voice = assign_toefl_voices(
        [{"id": "R", "role": "Speaker", "gender": "male"}],
        f"{run_date}-repeat",
    )[0]["voice"]
    audio_dir = output_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    async def _run_all() -> tuple[list[str | None], list[str | None]]:
        sem = asyncio.Semaphore(3)
        interview_rels: list[str | None] = [None] * len(questions)
        repeat_rels: list[str | None] = [None] * len(repeat_items)
        eff_timeout = max(timeout_seconds, 20)
        interview_alt_voice = "en-US-JennyNeural" if voice != "en-US-JennyNeural" else "en-US-AriaNeural"
        repeat_alt_voice = "en-US-GuyNeural" if repeat_voice != "en-US-GuyNeural" else "en-US-DavisNeural"

        async def _synth_with_retry(
            label: str,
            text: str,
            primary_voice: str,
            fallback_voice: str,
            rel_path: str,
            target: Path,
            tmp: Path,
        ) -> str | None:
            last_exc: Exception | None = None
            for attempt in range(3):
                use_voice = fallback_voice if attempt == 2 else primary_voice
                async with sem:
                    data, exc = await _edge_tts_synth_bytes(
                        edge_tts,
                        text,
                        use_voice,
                        tmp,
                        rate="+0%",
                        timeout_seconds=eff_timeout,
                        min_bytes=128,
                    )
                if data is not None:
                    _atomic_write_bytes(target, data)
                    return rel_path
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
            LOGGER.warning("Speaking TTS failed on %s after 3 attempts: %s", label, last_exc)
            return None

        async def _synth_q(idx: int, q: dict[str, Any]) -> None:
            text = str(q.get("question_en", "")).strip()
            qid = int(q.get("id", idx + 1) or (idx + 1))
            rel_path = f"audio/interview_{qid}.mp3"
            target = output_dir / "audio" / f"interview_{qid}.mp3"
            tmp = output_dir / "audio" / f".interview_tmp_{qid}.mp3"
            interview_rels[idx] = await _synth_with_retry(
                f"interview Q{qid}", text, voice, interview_alt_voice, rel_path, target, tmp
            )

        async def _synth_repeat(idx: int, item: dict[str, Any]) -> None:
            text = str(item.get("text", "")).strip()
            rid = int(item.get("id", idx + 1) or (idx + 1))
            rel_path = f"audio/repeat_{rid}.mp3"
            target = output_dir / "audio" / f"repeat_{rid}.mp3"
            tmp = output_dir / "audio" / f".repeat_tmp_{rid}.mp3"
            repeat_rels[idx] = await _synth_with_retry(
                f"repeat R{rid}", text, repeat_voice, repeat_alt_voice, rel_path, target, tmp
            )

        tasks = [_synth_q(i, q) for i, q in enumerate(questions)]
        tasks.extend(_synth_repeat(i, r) for i, r in enumerate(repeat_items))
        await asyncio.gather(*tasks)
        return interview_rels, repeat_rels

    try:
        q_rels, r_rels = asyncio.run(_run_all())
        interview_ok = sum(1 for r in q_rels if r)
        repeat_ok = sum(1 for r in r_rels if r)
        interview_failed = len(questions) - interview_ok
        repeat_failed = len(repeat_items) - repeat_ok
        LOGGER.info(
            "Speaking audio staged (%s): interview=%d/%d repeat=%d/%d",
            run_date,
            interview_ok,
            len(questions),
            repeat_ok,
            len(repeat_items),
        )
        if questions and isinstance(interview, dict):
            for q, rel in zip(questions, q_rels):
                if rel:
                    q["audio_path"] = rel
            interview["questions"] = questions
            pack["speaking_interview"] = interview
        if repeat_items:
            for item, rel in zip(repeat_items, r_rels):
                if rel:
                    item["audio_path"] = rel
            pack["speaking_repeat"] = repeat_items
        if interview_failed > 0 or repeat_failed > 0:
            pack["validation_status"] = "degraded"
            LOGGER.warning(
                "Speaking audio degraded (%s): interview_failed=%d repeat_failed=%d",
                run_date,
                interview_failed,
                repeat_failed,
            )
    except Exception as exc:
        pack["validation_status"] = "degraded"
        LOGGER.warning("Speaking audio staging runner failed: %s", exc)
    return pack
