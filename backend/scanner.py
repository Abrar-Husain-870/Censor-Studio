"""Subtitle parser and profanity scanning engine."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

WORDLIST_PATH = Path(__file__).parent / "wordlists" / "profanity.json"


@dataclass
class SubtitleCue:
    index: int
    start_ms: int
    end_ms: int
    timestamp: str
    text: str


def ms_to_srt_timestamp(ms: int) -> str:
    ms = max(0, int(ms))
    hours = ms // 3_600_000
    minutes = (ms % 3_600_000) // 60_000
    seconds = (ms % 60_000) // 1000
    millis = ms % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def timestamp_to_ms(ts: str) -> int:
    ts = ts.strip().replace(".", ",")
    parts = ts.split(":")
    if len(parts) == 2:
        hours = 0
        minutes, sec_ms = parts
    elif len(parts) == 3:
        hours, minutes, sec_ms = parts
    else:
        return 0
    if "," in sec_ms:
        sec, ms = sec_ms.split(",", 1)
    else:
        sec, ms = sec_ms, "0"
    return (
        int(hours) * 3_600_000
        + int(minutes) * 60_000
        + int(sec) * 1000
        + int(ms[:3].ljust(3, "0"))
    )


def parse_subtitle_file(path: Path) -> list[SubtitleCue]:
    content = path.read_text(encoding="utf-8", errors="replace")
    # Remove WebVTT header if present
    content = re.sub(r"^WEBVTT.*?\r?\n\r?\n", "", content, flags=re.DOTALL)
    blocks = re.split(r"\r?\n\r?\n+", content.strip())
    cues: list[SubtitleCue] = []
    idx = 1
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        ts_idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if ts_idx is None:
            continue
        ts_line = lines[ts_idx]
        left, right = ts_line.split("-->", 1)
        start_str = left.strip().split(" ")[0]
        end_str = right.strip().split(" ")[0]
        start_ms = timestamp_to_ms(start_str)
        end_ms = timestamp_to_ms(end_str)
        raw_text = " ".join(lines[ts_idx + 1 :])
        clean_text = re.sub(r"<[^>]+>|\{[^}]+\}", "", raw_text)
        clean_text = re.sub(r"\s+", " ", clean_text).strip()
        if clean_text:
            cues.append(
                SubtitleCue(
                    index=idx,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    timestamp=ms_to_srt_timestamp(start_ms),
                    text=clean_text,
                )
            )
            idx += 1
    return cues


def load_wordlist() -> tuple[dict[str, dict[str, str]], list[str]]:
    data = json.loads(WORDLIST_PATH.read_text(encoding="utf-8"))
    return data.get("words", {}), data.get("false_positive_phrases", [])


def scan_cues(
    cues: list[SubtitleCue],
    episode_id: str,
    episode_label: str,
    enabled_severities: set[str] | None = None,
    custom_words: list[str] | None = None,
    ignore_words: set[str] | None = None,
) -> list[dict[str, Any]]:
    words_map, fp_phrases = load_wordlist()
    if enabled_severities is None:
        enabled_severities = {"severe", "moderate", "mild"}
    ignore_lower = {w.lower().strip() for w in (ignore_words or set()) if w.strip()}

    # Add custom user words as moderate severity
    merged_map = dict(words_map)
    for cw in custom_words or []:
        cw_clean = cw.strip().lower()
        if cw_clean and cw_clean not in merged_map:
            merged_map[cw_clean] = {
                "severity": "moderate",
                "hindi": cw_clean,
                "mild": "****",
            }

    # Sort longest phrases first so "to hell with" matches before "hell"
    sorted_terms = sorted(merged_map.keys(), key=len, reverse=True)
    escaped = [re.escape(term) for term in sorted_terms]
    # Also match asterisk-censored tokens like f*** or s**t, and YouTube's [ __ ] auto-caption mask
    escaped.append(r"[a-zA-Z]+\*+[a-zA-Z]*")
    pattern = re.compile(
        r"(?:\b(?:" + "|".join(escaped) + r")\b|\[(?:\s|_)+\])", re.IGNORECASE
    )

    results: list[dict[str, Any]] = []
    match_counter = 1
    for cue in cues:
        lower_text = cue.text.lower()
        if any(fp in lower_text for fp in fp_phrases):
            continue

        found_matches = list(pattern.finditer(cue.text))
        if not found_matches:
            continue

        # Filter valid matches and merge consecutive cuss words (e.g. "pagal saala", "stupid idiot")
        sev_rank = {"mild": 1, "moderate": 2, "severe": 3}
        cue_items: list[dict[str, Any]] = []
        for m in found_matches:
            matched_raw = m.group(0)
            matched_key = matched_raw.lower()
            if matched_key in ignore_lower:
                continue
            if matched_raw.startswith("["):
                meta = {"severity": "moderate", "hindi": "auto-censored", "mild": "****"}
            else:
                meta = merged_map.get(
                    matched_key,
                    {"severity": "moderate", "hindi": matched_raw, "mild": "****"},
                )
            if meta["severity"] not in enabled_severities:
                continue

            if cue_items:
                prev = cue_items[-1]
                between = cue.text[prev["_end_char"] : m.start()]
                if not any(ch.isalnum() for ch in between):
                    prev["word"] = cue.text[prev["_start_char"] : m.end()]
                    prev["_end_char"] = m.end()
                    if sev_rank.get(meta["severity"], 0) > sev_rank.get(prev["severity"], 0):
                        prev["severity"] = meta["severity"]
                    prev["hindi"] = f"{prev['hindi']} {meta['hindi']}"
                    prev["mild_replacement"] = f"{prev['mild_replacement']} {meta['mild']}"
                    continue

            cue_items.append(
                {
                    "_start_char": m.start(),
                    "_end_char": m.end(),
                    "word": matched_raw,
                    "severity": meta["severity"],
                    "hindi": meta["hindi"],
                    "mild_replacement": meta["mild"],
                }
            )

        seen_in_cue: set[str] = set()
        for item in cue_items:
            key = item["word"].lower()
            if key in seen_in_cue:
                continue
            seen_in_cue.add(key)
            results.append(
                {
                    "id": f"{episode_id}_{match_counter}",
                    "episode_id": episode_id,
                    "episode": episode_label,
                    "cue_index": cue.index,
                    "start_ms": cue.start_ms,
                    "end_ms": cue.end_ms,
                    "timestamp": cue.timestamp,
                    "word": item["word"],
                    "severity": item["severity"],
                    "hindi": item["hindi"],
                    "mild_replacement": item["mild_replacement"],
                    "sentence": cue.text,
                    "selected": True,
                    "censor_mode": "default",
                    "ai_refined": False,
                }
            )
            match_counter += 1

    return results


def build_clean_srt(
    cues: list[SubtitleCue],
    matches: list[dict[str, Any]],
    mode: str = "replace",
) -> str:
    """Generate a cleaned .srt string replacing or masking selected flagged words."""
    by_cue: dict[int, list[dict[str, Any]]] = {}
    for m in matches:
        if m.get("selected", True):
            by_cue.setdefault(m["cue_index"], []).append(m)

    out_blocks: list[str] = []
    for cue in cues:
        text = cue.text
        for m in by_cue.get(cue.index, []):
            word = m["word"]
            replacement = (
                m.get("mild_replacement", "****")
                if mode == "replace"
                else word[0] + "*" * max(2, len(word) - 1)
            )
            text = re.sub(
                rf"(?<!\w){re.escape(word)}(?!\w)",
                replacement,
                text,
                flags=re.IGNORECASE,
            )
        start_ts = ms_to_srt_timestamp(cue.start_ms)
        end_ts = ms_to_srt_timestamp(cue.end_ms)
        out_blocks.append(f"{cue.index}\n{start_ts} --> {end_ts}\n{text}")
    return "\n\n".join(out_blocks) + "\n"

