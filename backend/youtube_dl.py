"""YouTube URL probing, downloading, and rolling VTT normalization for Censor Studio."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from .scanner import ms_to_srt_timestamp, parse_subtitle_file

_YT_URL_RE = re.compile(
    r"^https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/", re.IGNORECASE
)
_INLINE_TAG_RE = re.compile(r"<\d{2}:\d{2}:\d{2}\.\d{3}>|</?c[^>]*>")
_PCT_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")


def is_valid_youtube_url(url: str) -> bool:
    return bool(_YT_URL_RE.match((url or "").strip()))


def _safe_folder_name(title: str, video_id: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", title or "YouTube_Video").strip()
    cleaned = re.sub(r"\s+", "_", cleaned)[:48].strip("_") or "YouTube_Video"
    return f"{cleaned}_{video_id}" if video_id else cleaned


def recommend_tier(has_manual_subs: bool, has_auto_subs: bool) -> tuple[str, str]:
    """Return (recommended_tier, human_readable_reason) based on subtitle availability."""
    if has_manual_subs:
        return (
            "tier1_manual",
            "Creator-uploaded subtitles were found. Tier 1 scans them directly at $0 cost with zero AI credits.",
        )
    if has_auto_subs:
        return (
            "tier2_auto",
            "No manual subtitles found, but YouTube auto-captions are available. Tier 2 cleans rolling captions and flags YouTube's [ __ ] profanity markers at $0 instead of transcribing the whole audio.",
        )
    return (
        "tier3_ai",
        "This video has no subtitles or auto-captions. Tier 3 (Full-Audio AI transcription) is required — Local CPU is $0/offline, while Groq is instant but uses API quota.",
    )


def _check_ytdlp_installed() -> None:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "yt-dlp failed to start.")
    except FileNotFoundError as exc:
        raise RuntimeError("Python executable not found for yt-dlp.") from exc
    except subprocess.SubprocessError as exc:
        raise RuntimeError(
            "yt-dlp is not installed. Run: pip install yt-dlp"
        ) from exc


def probe_youtube_url(url: str) -> dict[str, Any]:
    """Probe YouTube metadata, available qualities, and subtitle tiers without downloading."""
    clean_url = (url or "").strip()
    if not is_valid_youtube_url(clean_url):
        raise ValueError("Please enter a valid YouTube video URL (youtube.com or youtu.be).")

    _check_ytdlp_installed()
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--dump-single-json",
        "--no-playlist",
        "--skip-download",
        "--no-warnings",
        clean_url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        msg = err[-1] if err else "Failed to inspect YouTube URL."
        raise RuntimeError(msg)

    info = json.loads(proc.stdout)
    if info.get("is_live"):
        raise ValueError("Live streams are not supported. Please choose a finished video.")

    raw_heights = {
        int(f["height"])
        for f in (info.get("formats") or [])
        if isinstance(f.get("height"), int) and f.get("vcodec") not in (None, "none")
    }
    presets = [1080, 720, 480, 360]
    available_qualities = [h for h in presets if any(rh >= h for rh in raw_heights)]
    if not available_qualities:
        available_qualities = [720, 480, 360]

    subtitles = info.get("subtitles") or {}
    auto_captions = info.get("automatic_captions") or {}
    has_manual_subs = bool(subtitles)
    has_auto_subs = bool(auto_captions)
    tier, reason = recommend_tier(has_manual_subs, has_auto_subs)

    return {
        "id": info.get("id") or "",
        "title": info.get("title") or "YouTube Video",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "duration_sec": int(info.get("duration") or 0),
        "qualities": available_qualities,
        "default_quality": 1080 if 1080 in available_qualities else available_qualities[0],
        "has_manual_subs": has_manual_subs,
        "has_auto_subs": has_auto_subs,
        "recommended_tier": tier,
        "tier_reason": reason,
    }


def clean_youtube_vtt(vtt_path: Path, out_srt: Path | None = None) -> Path:
    """Strip YouTube karaoke <c> tags and deduplicate rolling caption lines into a clean .srt."""
    cues = parse_subtitle_file(vtt_path)
    cleaned_cues: list[dict[str, Any]] = []
    prev_text = ""

    for cue in cues:
        text = _INLINE_TAG_RE.sub("", cue.text)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        # YouTube rolling VTT often repeats the previous cue's line as line 1
        prev_last = prev_text.splitlines()[-1] if prev_text else ""
        if len(lines) > 1 and prev_last and lines[0] == prev_last:
            lines = lines[1:]
        joined = "\n".join(lines).strip()
        if prev_last and joined.startswith(prev_last) and len(joined) > len(prev_last):
            joined = joined[len(prev_last) :].lstrip()
        if not joined or joined == prev_text:
            continue
        prev_text = joined

        if cleaned_cues and cleaned_cues[-1]["end_ms"] > cue.start_ms:
            cleaned_cues[-1]["end_ms"] = max(cleaned_cues[-1]["start_ms"] + 100, cue.start_ms)

        cleaned_cues.append(
            {
                "start_ms": cue.start_ms,
                "end_ms": max(cue.start_ms + 200, cue.end_ms),
                "text": joined,
            }
        )

    target = out_srt or vtt_path.with_suffix(".srt")
    srt_blocks = []
    for idx, c in enumerate(cleaned_cues, 1):
        s_ts = ms_to_srt_timestamp(c["start_ms"])
        e_ts = ms_to_srt_timestamp(c["end_ms"])
        srt_blocks.append(f"{idx}\n{s_ts} --> {e_ts}\n{c['text']}\n")
    target.write_text("\n".join(srt_blocks), encoding="utf-8")
    return target


def download_youtube_video(
    url: str,
    out_dir: Path,
    max_height: int = 1080,
    tier: str = "tier1_manual",
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Download a single YouTube video (.mkv) + optional subtitles into out_dir."""
    _check_ytdlp_installed()
    out_dir.mkdir(parents=True, exist_ok=True)
    height = max(240, min(int(max_height or 1080), 2160))

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--newline",
        "-f",
        f"bv*[height<={height}]+ba/b[height<={height}]/b",
        "--merge-output-format",
        "mkv",
        "-o",
        str(out_dir / "%(title).80s [%(id)s].%(ext)s"),
    ]

    if tier == "tier1_manual":
        cmd.extend(["--write-subs", "--sub-langs", "en.*,en,hi.*", "--sub-format", "srt/vtt/best"])
    elif tier == "tier2_auto":
        cmd.extend(
            ["--write-auto-subs", "--write-subs", "--sub-langs", "en.*,en,hi.*", "--sub-format", "vtt/srt/best"]
        )

    cmd.append(url.strip())

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    last_lines: list[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                for part in out_dir.glob("*.part*"):
                    try:
                        part.unlink()
                    except OSError:
                        pass
                raise InterruptedError("YouTube download cancelled by user")

            stripped = line.strip()
            if stripped:
                last_lines.append(stripped)
                if len(last_lines) > 15:
                    last_lines.pop(0)
            m = _PCT_RE.search(stripped)
            if m and progress_cb:
                pct = min(98, int(float(m.group(1))))
                progress_cb(pct, "Downloading video & captions...")
            elif "[Merger]" in stripped and progress_cb:
                progress_cb(99, "Merging video & audio...")

        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(last_lines[-1] if last_lines else f"yt-dlp exited with code {rc}")
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise

    videos = [p for p in out_dir.iterdir() if p.suffix.lower() in {".mkv", ".mp4", ".webm"}]
    if not videos:
        raise RuntimeError("Download finished, but no video file was found in output folder.")
    video_path = videos[0]

    # Normalize any downloaded .vtt or language-suffixed .srt (e.g. .en-GB.srt) to match video stem
    target_srt = video_path.with_suffix(".srt")
    vtts = sorted(out_dir.glob("*.vtt"))
    srts = sorted(out_dir.glob("*.srt"))
    if tier != "tier3_ai":
        if srts and not target_srt.exists():
            srts[0].replace(target_srt)
        elif vtts:
            clean_youtube_vtt(vtts[0], out_srt=target_srt)
        for vtt in vtts:
            try:
                vtt.unlink()
            except OSError:
                pass

    if progress_cb:
        progress_cb(100, "Download complete")
    return {"folder": str(out_dir), "video_path": str(video_path)}
