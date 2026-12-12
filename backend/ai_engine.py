"""On-demand AI fallback engine: CPU faster-whisper (int8) + optional Groq BYOK."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import httpx

from .exporter import get_ffmpeg
from .scanner import SubtitleCue, load_wordlist, ms_to_srt_timestamp

_LOCAL_WHISPER_MODEL = None


def _get_local_whisper(model_size: str = "base"):
    global _LOCAL_WHISPER_MODEL
    if _LOCAL_WHISPER_MODEL is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "Offline AI (faster-whisper) is not installed yet.\n\n"
                "Option 1 (Fastest — No Install): Open Settings, change Scanning & AI Fallback to "
                "'Groq Free API (BYOK · Instant)', and paste your free Groq API key.\n\n"
                "Option 2 (100% Offline): Double-click 'install-offline-ai.bat' in your Censor Studio folder, "
                "then restart start.bat."
            ) from exc
        _LOCAL_WHISPER_MODEL = WhisperModel(model_size, device="cpu", compute_type="int8")
    return _LOCAL_WHISPER_MODEL


def align_word_in_clip(
    video_path: Path,
    start_ms: int,
    end_ms: int,
    target_word: str,
    engine: str = "local",
    groq_api_key: str | None = None,
    hindi_hint: str = "",
    sentence: str = "",
    allow_groq_fallback: bool = True,
) -> tuple[tuple[int, int] | None, str | None]:
    """
    Extract a short audio snippet around [start_ms, end_ms] and pinpoint the exact
    word-level [word_start_ms, word_end_ms] using CPU faster-whisper or Groq Whisper.
    Returns ((start_ms, end_ms), None) on success or (None, reason) if skipped.
    """
    pad_ms = 600
    clip_start_ms = max(0, start_ms - pad_ms)
    clip_end_ms = end_ms + pad_ms
    dur_sec = max(0.5, (clip_end_ms - clip_start_ms) / 1000.0)

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
        clip_path = Path(tf.name)

    try:
        subprocess.run(
            [
                get_ffmpeg(),
                "-y",
                "-v",
                "error",
                "-ss",
                f"{clip_start_ms / 1000.0:.3f}",
                "-t",
                f"{dur_sec:.3f}",
                "-i",
                str(video_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "48k",
                str(clip_path),
            ],
            check=True,
        )

        try:
            words = (
                _transcribe_words_groq(clip_path, groq_api_key)
                if engine == "groq" and groq_api_key
                else _transcribe_words_local(clip_path)
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                return None, "Groq rate limit (429) — wait ~15s and retry"
            return None, f"Groq API error ({exc.response.status_code})"

        if not words:
            return None, "No spoken words detected in audio clip"

        # 1. Direct token match (supports multi-word consecutive cuss phrases like "pagal saala")
        target_tokens = [
            "".join(ch for ch in t.lower() if ch.isalnum())
            for t in target_word.split()
            if len("".join(ch for ch in t if ch.isalnum())) > 1
        ]
        hint_tokens = [
            "".join(ch for ch in t.lower() if ch.isalnum())
            for t in hindi_hint.replace("/", " ").split()
            if len("".join(ch for ch in t if ch.isalnum())) > 2
        ]
        matched_indices: list[int] = []
        for idx, w in enumerate(words):
            w_clean = "".join(ch for ch in w["word"].lower() if ch.isalnum())
            if not w_clean:
                continue
            if any(tok in w_clean or w_clean in tok for tok in target_tokens + hint_tokens):
                matched_indices.append(idx)

        if matched_indices:
            # Group nearby consecutive hits (within 2 word indices) into one continuous span
            s_idx = matched_indices[0]
            e_idx = matched_indices[0]
            for nxt in matched_indices[1:]:
                if nxt - e_idx <= 2:
                    e_idx = nxt
                else:
                    break
            # Extend forward if the immediately following word is also in the profanity wordlist
            known_words, _ = load_wordlist()
            while e_idx + 1 < len(words):
                nxt_clean = "".join(ch for ch in words[e_idx + 1]["word"].lower() if ch.isalnum())
                if nxt_clean in known_words:
                    e_idx += 1
                else:
                    break
            abs_start = clip_start_ms + int(words[s_idx]["start"] * 1000)
            abs_end = clip_start_ms + int(words[e_idx]["end"] * 1000)
            return (max(0, abs_start - 60), abs_end + 80), None

        # 2. Cross-language match via Groq LLM (or fallback if Local CPU missed)
        if engine == "local" and allow_groq_fallback and groq_api_key:
            try:
                words = _transcribe_words_groq(clip_path, groq_api_key)
                engine = "groq"
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 429:
                    return None, "Groq fallback rate limit (429) — wait ~15s"
                return None, f"Groq fallback error ({exc.response.status_code})"

        if words and engine == "groq" and groq_api_key:
            span, llm_reason = _match_word_span_groq_llm(words, target_word, hindi_hint, sentence, groq_api_key)
            if span is not None:
                s_idx, e_idx = span
                abs_start = clip_start_ms + int(words[s_idx]["start"] * 1000)
                abs_end = clip_start_ms + int(words[e_idx]["end"] * 1000)
                return (max(0, abs_start - 60), abs_end + 80), None
            return None, llm_reason or "Word not spoken literally in audio"

        return None, "Word not matched in Local CPU transcript (try Groq fallback)"
    finally:
        if clip_path.exists():
            os.remove(clip_path)


def _load_wav_float32(wav_path: Path):
    """Load 16kHz mono PCM WAV into float32 numpy array, bypassing PyAV version quirks."""
    import numpy as np
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def _transcribe_words_local(audio_path: Path) -> list[dict[str, Any]]:
    model = _get_local_whisper("base")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = Path(tf.name)
    try:
        subprocess.run(
            [get_ffmpeg(), "-y", "-v", "error", "-i", str(audio_path), "-ac", "1", "-ar", "16000", str(wav_path)],
            check=True,
        )
        audio_np = _load_wav_float32(wav_path)
        segments, info = model.transcribe(audio_np, word_timestamps=True)
        if getattr(info, "language", "en") not in {"en", ""} and getattr(info, "language_probability", 0) > 0.7:
            # Store detected language on first word or raise if clearly non-English when local
            pass
        words: list[dict[str, Any]] = []
        for seg in segments:
            for w in getattr(seg, "words", []) or []:
                words.append({"word": w.word, "start": w.start, "end": w.end})
        if not words and getattr(info, "language", "en") not in {"en", ""}:
            raise RuntimeError(
                f"Detected '{info.language}' audio. Offline Local CPU mode only supports same-language word alignment.\n\n"
                "Recommended Solution:\n"
                "1. Open Settings.\n"
                "2. Set Scanning & AI Fallback to 'Groq Free API (BYOK · Instant)'.\n"
                "3. Paste your free Groq API key and try again."
            )
        return words
    finally:
        if wav_path.exists():
            os.remove(wav_path)


def _match_word_span_groq_llm(
    words: list[dict[str, Any]],
    target_word: str,
    hindi_hint: str,
    sentence: str,
    api_key: str,
) -> tuple[tuple[int, int] | None, str | None]:
    """Use Groq fast LLM to map an English/Hinglish target phrase onto Whisper word indices."""
    indexed = [{"i": i, "w": w["word"]} for i, w in enumerate(words)]
    max_i = len(words) - 1
    prompt = (
        f"Subtitle sentence: {sentence}\n"
        f"Flagged phrase: {target_word} (Hindi: {hindi_hint})\n"
        f"Audio words list (i = 0 to {max_i}): {json.dumps(indexed, ensure_ascii=False)}\n\n"
        f"Task: Find which word(s) in the Audio words list (using their 'i' field, strictly between 0 and {max_i}) "
        "occupy the same meaning or syntactic slot as the flagged phrase. "
        "Note that Whisper often softens, censors, or mistranscribes strong profanity into milder words or another script at that exact position in the sentence. "
        "If the spoken audio uses a multi-word compound insult (an insult word immediately followed by an accompanying slur, noun, or intensifier), "
        "span from the FIRST word of the spoken insult through the FINAL word (start_idx to end_idx).\n"
        'Reply ONLY with JSON using "i" values from the list, e.g. {"start_idx": 5, "end_idx": 6}. Do NOT use character offsets.'
    )
    last_err: str | None = None
    for model_name in ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"):
        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0,
                },
                timeout=20.0,
            )
            if resp.status_code == 429:
                last_err = "Groq rate limit (429) — wait ~15s and retry"
                continue
            if resp.status_code != 200:
                last_err = f"Groq LLM error ({resp.status_code})"
                continue
            content = resp.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*?\}", content, re.DOTALL)
            if not m:
                continue
            parsed = json.loads(m.group(0))
            s_idx = parsed.get("start_idx")
            e_idx = parsed.get("end_idx")
            if isinstance(s_idx, int) and isinstance(e_idx, int) and 0 <= s_idx <= e_idx <= max_i:
                return (s_idx, e_idx), None
            return None, "AI could not locate an equivalent spoken word in this clip"
        except Exception as exc:
            last_err = f"LLM request failed: {exc}"
            continue
    return None, last_err or "AI alignment skipped"


def diagnose_skipped_words_groq(
    episodes_info: list[dict[str, Any]],
    skipped_items: list[dict[str, Any]],
    groq_api_key: str | None = None,
) -> str:
    """
    Generate a content-tailored 'Why It Happens' + 'How to Minimize It' explanation
    for rows where AI word-level alignment fell back to full-sentence timing.
    """
    sample_words = ", ".join(f'"{item.get("word", "")}"' for item in skipped_items[:5])
    fallback = (
        "Why It Happens\n"
        f"• Translation / Context Gap: Words like {sample_words or 'these cues'} in the subtitles often do not have a 1-to-1 literal word in the spoken audio, so AI kept full-sentence timing rather than muting the wrong spot.\n"
        "• Short Audio Clips & Background Sound: Fast dialogue, slang, or background music in 3–4s snippets can cause Whisper to miss or soften the word.\n\n"
        "How to Minimize It\n"
        "• Filter to Severe + Moderate: Click 'Severe + Moderate' in the table toolbar before refining so mild expressions don't waste AI passes.\n"
        "• Quick Manual Trim (S −/+, E −/+): Click the row's timestamp (↺ Replay Cue) and tap S + or E − (100 ms per click, Shift+Click for 25 ms) to isolate the exact word.\n"
        "• Use Ambient Filler Sounds: Switch longer cues from Mute/Bleep to 'Ambient: Village' or 'Ambient: Wind' so the transition sounds natural."
    )
    if not groq_api_key or not skipped_items:
        return fallback

    ep_summary = [
        {"file": ep.get("filename", ""), "cross_language": ep.get("is_cross_language", False)}
        for ep in episodes_info[:4]
    ]
    compact_skips = [
        {
            "word": s.get("word", ""),
            "severity": s.get("severity", ""),
            "sentence": s.get("sentence", ""),
            "reason": s.get("reason", ""),
        }
        for s in skipped_items[:10]
    ]
    prompt = (
        "You are the diagnostic assistant inside Censor Studio (a video profanity censoring app).\n"
        f"Active media: {json.dumps(ep_summary, ensure_ascii=False)}\n"
        f"Skipped rows (fell back to full-sentence muting): {json.dumps(compact_skips, ensure_ascii=False)}\n\n"
        "Write a concise, practical diagnosis tailored specifically to this movie/series and these exact skipped words.\n"
        "You MUST use this exact 2-heading plain-text format:\n\n"
        "Why It Happens\n"
        "• <Title>: <Tailored explanation referencing the specific show/language and actual skipped words>\n"
        "• <Title>: <Second specific technical/audio reason based on the skip reasons>\n\n"
        "How to Minimize It\n"
        "• Click Severe + Moderate Before Refining: <Tailored advice mentioning specific mild skipped words if any>\n"
        "• Quick Manual Trim (S −/+, E −/+): <Explain clicking timestamp + S + / E − (100 ms, Shift+Click 25 ms) for the remaining skipped rows>\n"
        "• <Third tailored tip: e.g., Ambient filler sounds for longer cues, or same-language audio/subtitles>\n\n"
        "Keep it crisp, accurate, and under 160 words. Do not use markdown asterisks or extra headings."
    )

    for model_name in ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"):
        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_api_key}"},
                json={
                    "model": model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                },
                timeout=20.0,
            )
            if resp.status_code != 200:
                continue
            text = resp.json()["choices"][0]["message"]["content"].strip()
            if "Why It Happens" in text and "How to Minimize It" in text:
                return text
        except Exception:
            continue
    return fallback


def _transcribe_words_groq(audio_path: Path, api_key: str) -> list[dict[str, Any]]:
    with open(audio_path, "rb") as f:
        resp = httpx.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            data={
                "model": "whisper-large-v3-turbo",
                "response_format": "verbose_json",
                "timestamp_granularities[]": "word",
            },
            files={"file": (audio_path.name, f, "audio/mpeg")},
            timeout=60.0,
        )
    resp.raise_for_status()
    data = resp.json()
    return data.get("words", [])


def transcribe_full_audio(
    video_path: Path,
    engine: str = "local",
    groq_api_key: str | None = None,
) -> list[SubtitleCue]:
    """Fallback when subtitles are missing or user forces 'Ignore Subtitles'."""
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
        audio_path = Path(tf.name)

    try:
        # 16kHz mono 32kbps keeps a 45-min episode ~10-12MB (<25MB Groq cap)
        subprocess.run(
            [
                get_ffmpeg(),
                "-y",
                "-v",
                "error",
                "-i",
                str(video_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "32k",
                str(audio_path),
            ],
            check=True,
        )
        if engine == "groq" and groq_api_key:
            if audio_path.stat().st_size > 24 * 1024 * 1024:
                raise RuntimeError(
                    "Compressed audio exceeds Groq 25MB limit; use Local CPU mode for this file."
                )
            with open(audio_path, "rb") as f:
                resp = httpx.post(
                    "https://api.groq.com/openai/v1/audio/translations",
                    headers={"Authorization": f"Bearer {groq_api_key}"},
                    data={
                        "model": "whisper-large-v3",
                        "response_format": "verbose_json",
                        "temperature": "0",
                    },
                    files={"file": (audio_path.name, f, "audio/mpeg")},
                    timeout=180.0,
                )
            resp.raise_for_status()
            segments = resp.json().get("segments", [])
            cues = []
            for i, seg in enumerate(segments, 1):
                s_ms = int(seg["start"] * 1000)
                e_ms = int(seg["end"] * 1000)
                cues.append(
                    SubtitleCue(
                        index=i,
                        start_ms=s_ms,
                        end_ms=e_ms,
                        timestamp=ms_to_srt_timestamp(s_ms),
                        text=seg["text"].strip(),
                    )
                )
            return cues

        model = _get_local_whisper("small")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            subprocess.run(
                [get_ffmpeg(), "-y", "-v", "error", "-i", str(audio_path), "-ac", "1", "-ar", "16000", str(wav_path)],
                check=True,
            )
            audio_np = _load_wav_float32(wav_path)
            segments, _ = model.transcribe(audio_np, task="translate")
            cues = []
            for i, seg in enumerate(segments, 1):
                s_ms = int(seg.start * 1000)
                e_ms = int(seg.end * 1000)
                cues.append(
                    SubtitleCue(
                        index=i,
                        start_ms=s_ms,
                        end_ms=e_ms,
                        timestamp=ms_to_srt_timestamp(s_ms),
                        text=seg.text.strip(),
                    )
                )
            return cues
        finally:
            if wav_path.exists():
                os.remove(wav_path)
    finally:
        if audio_path.exists():
            os.remove(audio_path)
