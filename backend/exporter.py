"""FFmpeg media probing, subtitle extraction, filler sound generation, and video export."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

BASE_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = BASE_DIR / "bin"
SOUNDS_DIR = BASE_DIR / "assets" / "sounds"
USER_DATA_DIR = Path.home() / ".censor-studio"
USER_SOUNDS_DIR = USER_DATA_DIR / "custom_sounds"


def resolve_sound_file(filename: str) -> Path:
    """Resolve a sound file from user custom sounds first, then built-in sounds."""
    clean = Path(filename).name
    custom = USER_SOUNDS_DIR / clean
    if custom.exists():
        return custom
    return SOUNDS_DIR / clean


def _find_tool(name: str) -> str:
    """Locate ffmpeg / ffprobe in bundled bin/, PATH, or common Windows install paths."""
    exe = f"{name}.exe" if os.name == "nt" else name
    bundled = BIN_DIR / exe
    if bundled.exists():
        return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    # Check common Windows Downloads location
    home = Path.home()
    for candidate in home.glob(f"Downloads/ffmpeg*/**/bin/{exe}"):
        if candidate.exists():
            return str(candidate)
    raise FileNotFoundError(
        f"{name} not found. Place {exe} in '{BIN_DIR}' or add it to system PATH."
    )


def get_ffmpeg() -> str:
    return _find_tool("ffmpeg")


def get_ffprobe() -> str:
    return _find_tool("ffprobe")


def probe_media(video_path: Path) -> dict:
    """Return duration_ms and subtitle streams for a media file."""
    cmd = [
        get_ffprobe(),
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,codec_name:stream_tags=language,title",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    duration_sec = float(data.get("format", {}).get("duration", 0.0) or 0.0)
    sub_streams = [
        s for s in data.get("streams", []) if s.get("codec_type") == "subtitle"
    ]
    audio_streams = [
        s for s in data.get("streams", []) if s.get("codec_type") == "audio"
    ]
    audio_codec = (audio_streams[0].get("codec_name") or "").lower() if audio_streams else ""
    audio_lang = (audio_streams[0].get("tags", {}).get("language") or "").lower() if audio_streams else ""
    return {
        "duration_ms": int(duration_sec * 1000),
        "subtitle_streams": sub_streams,
        "audio_codec": audio_codec,
        "audio_lang": audio_lang,
    }


def extract_best_subtitle(video_path: Path, out_srt: Path) -> bool:
    """Extract English (or first text-based) subtitle stream to SRT. Returns True if extracted."""
    info = probe_media(video_path)
    streams = info["subtitle_streams"]
    if not streams:
        return False

    # Prefer English subrip/ass/webvtt, otherwise first text subtitle
    text_codecs = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text"}
    chosen = None
    for s in streams:
        lang = (s.get("tags", {}).get("language") or "").lower()
        codec = (s.get("codec_name") or "").lower()
        if lang in {"eng", "en"} and codec in text_codecs:
            chosen = s["index"]
            break
    if chosen is None:
        for s in streams:
            if (s.get("codec_name") or "").lower() in text_codecs:
                chosen = s["index"]
                break
    if chosen is None:
        return False

    out_srt.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        get_ffmpeg(),
        "-y",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-map",
        f"0:{chosen}",
        "-c:s",
        "srt",
        str(out_srt),
    ]
    subprocess.run(cmd, check=True)
    return out_srt.exists() and out_srt.stat().st_size > 0


def ensure_builtin_sounds() -> None:
    """Synthesize clean, royalty-free ambient & bleep WAV loops using FFmpeg if missing."""
    SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg = get_ffmpeg()
    specs = {
        # 1 kHz classic censor bleep
        "beep.wav": "sine=frequency=1000:sample_rate=44100:duration=10,volume=0.25",
        # Soft pink-noise wind breeze
        "wind.wav": "anoisesrc=color=pink:sample_rate=44100:duration=10,lowpass=f=500,volume=0.30",
        # Gentle rain / nature ambience
        "nature.wav": "anoisesrc=color=brown:sample_rate=44100:duration=10,bandpass=f=900:width_type=h:w=1200,volume=0.35",
        # Warm village evening crickets + soft breeze
        "village.wav": "anoisesrc=color=pink:sample_rate=44100:duration=10,lowpass=f=350,volume=0.22",
        # Subtle cafe room murmur
        "cafe.wav": "anoisesrc=color=brown:sample_rate=44100:duration=10,lowpass=f=700,highpass=f=120,volume=0.30",
        # Soft rain
        "rain.wav": "anoisesrc=color=white:sample_rate=44100:duration=10,lowpass=f=1800,volume=0.14",
    }
    for filename, graph in specs.items():
        target = SOUNDS_DIR / filename
        if not target.exists():
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", graph, str(target)],
                check=True,
            )


def list_sounds() -> list[dict[str, str]]:
    ensure_builtin_sounds()
    USER_SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    items = [
        {"id": "mute", "label": "Mute (Silence)", "builtin": "true"},
        {"id": "bleep", "label": "Bleep (1 kHz Tone)", "builtin": "true"},
    ]
    seen: set[str] = set()
    for folder in (SOUNDS_DIR, USER_SOUNDS_DIR):
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*")):
            if p.suffix.lower() in {".wav", ".mp3", ".ogg", ".m4a"} and p.stem != "beep" and p.name not in seen:
                seen.add(p.name)
                items.append(
                    {
                        "id": f"ambient:{p.name}",
                        "label": f"Ambient: {p.stem.replace('_', ' ').title()}",
                        "builtin": "true" if (folder == SOUNDS_DIR and p.name in {"wind.wav", "nature.wav", "village.wav", "cafe.wav", "rain.wav"}) else "false",
                    }
                )
    return items


def _merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    sorted_iv = sorted(intervals)
    merged = [sorted_iv[0]]
    for s, e in sorted_iv[1:]:
        ps, pe = merged[-1]
        if s <= pe + 0.15:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def export_censored_audio(
    video_path: Path,
    matches: list[dict],
    output_path: Path,
    default_mode: str = "mute",
    duration_ms: int = 0,
    progress_cb: Callable[[int], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Export only the censored audio track (.m4a AAC) with selected intervals muted, bleeped, ambient-replaced, or cut."""
    return export_censored_video(
        video_path,
        matches,
        output_path,
        default_mode=default_mode,
        duration_ms=duration_ms,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
        audio_only=True,
    )


def export_censored_video(
    video_path: Path,
    matches: list[dict],
    output_path: Path,
    default_mode: str = "mute",
    duration_ms: int = 0,
    progress_cb: Callable[[int], None] | None = None,
    cancel_event: threading.Event | None = None,
    audio_only: bool = False,
) -> Path:
    """Export video (or audio-only when audio_only=True) with selected intervals muted, bleeped, replaced, or cut."""
    ensure_builtin_sounds()
    ffmpeg = get_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    active = [m for m in matches if m.get("selected", True)]
    if not active:
        if audio_only:
            cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(video_path),
                "-vn",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-progress",
                "pipe:1",
                "-nostats",
                str(output_path),
            ]
            _run_ffmpeg_with_progress(cmd, duration_ms, progress_cb, cancel_event)
        else:
            shutil.copy2(video_path, output_path)
            if progress_cb:
                progress_cb(100)
        return output_path

    # Group intervals by effective mode
    mode_intervals: dict[str, list[tuple[float, float]]] = {}
    for m in active:
        eff_mode = m.get("censor_mode", "default")
        if eff_mode == "default":
            eff_mode = default_mode
        s = max(0.0, m["start_ms"] / 1000.0)
        e = max(s + 0.1, m["end_ms"] / 1000.0)
        mode_intervals.setdefault(eff_mode, []).append((s, e))

    # If "cut" mode is requested for all/some, handle segment removal
    if "cut" in mode_intervals and len(mode_intervals) == 1:
        return _export_cut_video(
            ffmpeg,
            video_path,
            _merge_intervals(mode_intervals["cut"]),
            output_path,
            duration_ms,
            progress_cb,
            cancel_event,
            audio_only=audio_only,
        )

    # Build audio filter_complex for mute / bleep / ambient overlays (keeps -c:v copy!)
    all_mute_ivs: list[tuple[float, float]] = []
    overlay_modes: list[tuple[str, list[tuple[float, float]]]] = []
    for mode, ivs in mode_intervals.items():
        merged = _merge_intervals(ivs)
        all_mute_ivs.extend(merged)
        if mode != "mute" and mode != "cut":
            overlay_modes.append((mode, merged))

    all_mute_ivs = _merge_intervals(all_mute_ivs)
    mute_expr = "+".join(f"between(t,{s:.3f},{e:.3f})" for s, e in all_mute_ivs)

    cmd = [ffmpeg, "-y", "-i", str(video_path)]
    filter_parts = [f"[0:a]volume=enable='{mute_expr}':volume=0[main_muted]"]

    mix_labels = ["[main_muted]"]
    input_idx = 1
    for mode, ivs in overlay_modes:
        sound_file = (
            resolve_sound_file("beep.wav")
            if mode == "bleep"
            else resolve_sound_file(mode.split("ambient:", 1)[1])
        )
        if not sound_file.exists():
            continue
        cmd.extend(["-stream_loop", "-1", "-i", str(sound_file)])
        gate_expr = "+".join(f"between(t,{s:.3f},{e:.3f})" for s, e in ivs)
        lbl = f"[ov{input_idx}]"
        filter_parts.append(
            f"[{input_idx}:a]aresample=44100,volume=enable='not({gate_expr})':volume=0{lbl}"
        )
        mix_labels.append(lbl)
        input_idx += 1

    if len(mix_labels) == 1:
        filter_parts = [f"[0:a]volume=enable='{mute_expr}':volume=0[aout]"]
    else:
        joined = "".join(mix_labels)
        filter_parts.append(
            f"{joined}amix=inputs={len(mix_labels)}:duration=first:normalize=0[aout]"
        )

    filter_complex = ";".join(filter_parts)
    # Write filter_complex to temp script to avoid Windows command-line length limits
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(filter_complex)
        filter_script = tf.name

    try:
        map_args = (
            ["-vn", "-map", "[aout]"]
            if audio_only
            else ["-map", "0:v", "-map", "[aout]", "-map", "0:s?", "-c:v", "copy", "-c:s", "copy"]
        )
        cmd.extend(
            [
                "-filter_complex_script",
                filter_script,
                *map_args,
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-progress",
                "pipe:1",
                "-nostats",
                str(output_path),
            ]
        )
        _run_ffmpeg_with_progress(cmd, duration_ms, progress_cb, cancel_event)
    finally:
        if os.path.exists(filter_script):
            os.remove(filter_script)

    return output_path


def _export_cut_video(
    ffmpeg: str,
    video_path: Path,
    cut_ivs: list[tuple[float, float]],
    output_path: Path,
    duration_ms: int,
    progress_cb: Callable[[int], None] | None,
    cancel_event: threading.Event | None = None,
    audio_only: bool = False,
) -> Path:
    total_sec = max(1.0, duration_ms / 1000.0)
    keep_ivs: list[tuple[float, float]] = []
    cur = 0.0
    for s, e in cut_ivs:
        if s > cur + 0.05:
            keep_ivs.append((cur, s))
        cur = max(cur, e)
    if cur < total_sec - 0.05:
        keep_ivs.append((cur, total_sec))

    parts = []
    concat_inputs = []
    for i, (s, e) in enumerate(keep_ivs):
        if not audio_only:
            parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}]")
        parts.append(f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}]")
        concat_inputs.append(f"[a{i}]" if audio_only else f"[v{i}][a{i}]")
    if audio_only:
        parts.append(f"{''.join(concat_inputs)}concat=n={len(keep_ivs)}:v=0:a=1[aout]")
    else:
        parts.append(f"{''.join(concat_inputs)}concat=n={len(keep_ivs)}:v=1:a=1[vout][aout]")

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(";".join(parts))
        filter_script = tf.name

    try:
        output_args = (
            ["-vn", "-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]
            if audio_only
            else ["-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-c:a", "aac"]
        )
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-filter_complex_script",
            filter_script,
            *output_args,
            "-progress",
            "pipe:1",
            "-nostats",
            str(output_path),
        ]
        _run_ffmpeg_with_progress(cmd, duration_ms, progress_cb, cancel_event)
    finally:
        if os.path.exists(filter_script):
            os.remove(filter_script)
    return output_path


def _run_ffmpeg_with_progress(
    cmd: list[str],
    duration_ms: int,
    progress_cb: Callable[[int], None] | None,
    cancel_event: threading.Event | None = None,
) -> None:
    err_log = tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False, encoding="utf-8")
    err_path = err_log.name
    err_log.close()

    try:
        with open(err_path, "w", encoding="utf-8", errors="replace") as err_f:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=err_f,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            est_total_frames = max(1.0, (duration_ms / 1000.0) * 24.0)
            for line in proc.stdout:
                if cancel_event and cancel_event.is_set():
                    proc.kill()
                    proc.wait()
                    raise InterruptedError("Export cancelled by user")
                line = line.strip()
                if not progress_cb or duration_ms <= 0:
                    continue
                if line.startswith("out_time_ms="):
                    val = line.split("=", 1)[1]
                    if val.isdigit():
                        pct = min(99, max(0, int((int(val) / 1000.0) / duration_ms * 100)))
                        progress_cb(pct)
                elif line.startswith("frame="):
                    val = line.split("=", 1)[1]
                    if val.isdigit():
                        pct = min(99, max(0, int(int(val) / est_total_frames * 100)))
                        progress_cb(pct)
            ret = proc.wait()
        if ret != 0:
            err = Path(err_path).read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg failed (code {ret}): {err[-500:]}")
        if progress_cb:
            progress_cb(100)
    finally:
        if os.path.exists(err_path):
            os.remove(err_path)

