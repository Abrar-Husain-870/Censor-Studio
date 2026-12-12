"""FastAPI backend for Censor Studio."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .ai_engine import align_word_in_clip, diagnose_skipped_words_groq, transcribe_full_audio
from .exporter import (
    SOUNDS_DIR,
    USER_DATA_DIR,
    USER_SOUNDS_DIR,
    ensure_builtin_sounds,
    export_censored_audio,
    export_censored_video,
    extract_best_subtitle,
    get_ffmpeg,
    list_sounds,
    probe_media,
    resolve_sound_file,
)
from .scanner import SubtitleCue, build_clean_srt, ms_to_srt_timestamp, parse_subtitle_file, scan_cues
from .youtube_dl import _safe_folder_name, download_youtube_video, probe_youtube_url

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
CACHE_DIR = BASE_DIR / ".cache"
LEGACY_PROJECTS_DIR = CACHE_DIR / "projects"
PROJECTS_DIR = USER_DATA_DIR / "projects"
SETTINGS_BACKUP_PATH = USER_DATA_DIR / "settings.json"
VERSION_FILE = BASE_DIR / "version.json"
REMOTE_VERSION_URL = "https://raw.githubusercontent.com/Abrar-Husain-870/Censor-Studio/main/version.json"

app = FastAPI(title="Censor Studio", version="1.0.0")

# In-memory session state for local single-user workflow
SESSION: dict[str, Any] = {
    "folder": "",
    "episodes": {},  # episode_id -> {id, label, video_path, srt_path, duration_ms, cues}
    "matches": [],   # list of match dicts
}
EXPORT_JOBS: dict[str, dict[str, Any]] = {}
YOUTUBE_JOBS: dict[str, dict[str, Any]] = {}


class ScanRequest(BaseModel):
    folder_path: str
    ignore_subtitles: bool = False
    ai_engine: str = "local"
    groq_api_key: str | None = None
    severities: list[str] = ["severe", "moderate", "mild"]
    custom_words: list[str] = []
    ignore_words: list[str] = []


class WordAlignRequest(BaseModel):
    match_ids: list[str]
    ai_engine: str = "local"
    groq_api_key: str | None = None
    allow_groq_fallback: bool = True


class ExportMatchOverride(BaseModel):
    id: str
    selected: bool
    censor_mode: str = "default"
    start_ms: int | None = None
    end_ms: int | None = None


class ExportRequest(BaseModel):
    episode_ids: list[str]
    default_mode: str = "mute"
    export_clean_srt: bool = True
    export_scope: str = "default"  # "all", "video_only", "srt_only", "audio_only", or "default"
    srt_mode: str = "replace"  # "replace" or "mask"
    output_dir: str | None = None
    matches: list[ExportMatchOverride] = []


_STORAGE_LOCK = threading.Lock()


def _atomic_write_text(target: Path, content: str) -> None:
    """Atomically write UTF-8 text via temp file + fsync + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.stem}_", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def migrate_legacy_user_data() -> None:
    """One-time move of projects and custom sounds from app folder into ~/.censor-studio/."""
    with _STORAGE_LOCK:
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        USER_SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
        if LEGACY_PROJECTS_DIR.exists():
            for src in LEGACY_PROJECTS_DIR.glob("*.json"):
                dst = PROJECTS_DIR / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)
                src.unlink(missing_ok=True)
        sounds_marker = USER_DATA_DIR / ".migrated_sounds"
        if not sounds_marker.exists() and SOUNDS_DIR.exists():
            builtin_names = {"beep.wav", "wind.wav", "nature.wav", "village.wav", "cafe.wav", "rain.wav"}
            for src in SOUNDS_DIR.glob("*"):
                if src.suffix.lower() in {".wav", ".mp3", ".ogg", ".m4a"} and src.name not in builtin_names:
                    dst = USER_SOUNDS_DIR / src.name
                    if not dst.exists():
                        shutil.copy2(src, dst)
            _atomic_write_text(sounds_marker, "1")


@app.on_event("startup")
def _startup() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    migrate_legacy_user_data()
    try:
        ensure_builtin_sounds()
    except Exception:
        pass


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    idx = FRONTEND_DIR / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1>Frontend not found</h1>", status_code=404)
    return HTMLResponse(idx.read_text(encoding="utf-8"))


@app.get("/api/sounds")
def api_list_sounds() -> dict[str, Any]:
    return {"sounds": list_sounds()}


@app.post("/api/sounds/upload")
async def api_upload_sound(file: UploadFile = File(...)) -> dict[str, Any]:
    USER_SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".wav", ".mp3", ".ogg", ".m4a"}:
        raise HTTPException(400, "Only .wav, .mp3, .ogg, .m4a files are supported.")
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(file.filename).name)
    dest = USER_SOUNDS_DIR / safe_name
    dest.write_bytes(await file.read())
    return {"sounds": list_sounds(), "uploaded": f"ambient:{safe_name}"}


@app.get("/api/sounds/preview/{filename}")
def api_preview_sound(filename: str) -> FileResponse:
    target = resolve_sound_file(filename)
    if not target.exists():
        raise HTTPException(404, "Sound not found")
    return FileResponse(target)


_EP_PATTERNS = (
    re.compile(r"S\d+E(\d+)", re.I),
    re.compile(r"(?:^|[\s._-])(?:Ep|Episode)[\s._-]*(\d+)(?![A-Za-z0-9])", re.I),
    re.compile(r"(?<![A-Za-z0-9])\d{1,2}x(\d{1,3})(?![A-Za-z0-9])", re.I),
    re.compile(r"(?<![A-Za-z0-9])E(\d{1,3})(?![A-Za-z0-9])", re.I),
)
_RELEASE_TAG_RE = re.compile(
    r"\b(?:2160p|1080p|720p|480p|360p|web[- ]?dl|webrip|bluray|hdrip|dvdrip|amzn|x264|x265|hevc|h264|h265|aac\d*|ddp\d*|esub|esubs)\b",
    re.I,
)


def derive_media_label(filename: str, idx: int) -> tuple[str, bool]:
    """Return (short_label, is_episode) from filename without forcing non-episodes to Ep N."""
    for pat in _EP_PATTERNS:
        m = pat.search(filename)
        if m:
            return f"Ep {int(m.group(1))}", True

    stem = Path(filename).stem
    cleaned = re.sub(r"\[[^\]]*\]", " ", stem)
    cleaned = re.sub(r"\((?:19|20)\d{2}\)", " ", cleaned)
    cleaned = re.sub(r"[._]+", " ", cleaned)
    cleaned = _RELEASE_TAG_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—")
    if not cleaned:
        return f"Video {idx}", False
    if len(cleaned) > 20:
        cleaned = cleaned[:19].rstrip() + "…"
    return cleaned, False


@app.post("/api/scan-folder")
def api_scan_folder(req: ScanRequest) -> dict[str, Any]:
    if req.ignore_subtitles and req.ai_engine == "groq" and not (req.groq_api_key and req.groq_api_key.strip()):
        raise HTTPException(400, "Please enter your Groq API key in Settings to use Groq AI scanning.")
    folder = Path(req.folder_path.strip().strip('"'))
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(400, f"Folder not found: {folder}")

    video_exts = {".mkv", ".mp4", ".mov", ".avi", ".webm"}
    sub_exts = {".srt", ".vtt"}
    files = sorted(
        (
            f
            for f in folder.rglob("*")
            if f.is_file()
            and "Censored_Output" not in f.parts
            and not any(part.startswith(".") for part in f.parts)
        ),
        key=lambda p: p.name.lower(),
    )

    videos = [f for f in files if f.is_file() and f.suffix.lower() in video_exts]
    standalone_subs = {
        f.stem.lower(): f for f in files if f.is_file() and f.suffix.lower() in sub_exts
    }

    SESSION["folder"] = str(folder)
    SESSION["episodes"] = {}
    SESSION["matches"] = []

    ep_summaries = []
    all_matches: list[dict[str, Any]] = []
    enabled_sev = set(req.severities)

    # Handle either video files or subtitle-only folders
    targets = videos if videos else sorted(standalone_subs.values(), key=lambda p: p.name.lower())
    if not targets:
        raise HTTPException(400, "No .mkv/.mp4 video files or .srt/.vtt subtitle files found.")

    for idx, fpath in enumerate(targets, 1):
        ep_label, is_episode = derive_media_label(fpath.name, idx)
        ep_id = f"ep_{idx}"

        is_video = fpath.suffix.lower() in video_exts
        duration_ms = 0
        needs_audio_transcode = False
        is_cross_language = False
        cues = []
        source_mode = "subtitles"

        if is_video:
            info = probe_media(fpath)
            duration_ms = info["duration_ms"]
            audio_codec = info.get("audio_codec", "")
            audio_lang = info.get("audio_lang", "")
            needs_audio_transcode = audio_codec not in {"aac", "mp3", "opus", "vorbis", "flac", ""}
            if audio_lang and audio_lang not in {"eng", "en", "und"} and not req.ignore_subtitles:
                is_cross_language = True
            # Check for matching external .srt/.vtt first (exact stem or .lang.srt), else extract embedded
            stem_lower = fpath.stem.lower()
            ext_sub = standalone_subs.get(stem_lower)
            if not ext_sub:
                for sub_stem, sub_path in standalone_subs.items():
                    if sub_stem.startswith(stem_lower + "."):
                        ext_sub = sub_path
                        break
            cached_srt = CACHE_DIR / f"{ep_id}_{fpath.stem}.srt"

            if not req.ignore_subtitles:
                if ext_sub and ext_sub.exists():
                    cues = parse_subtitle_file(ext_sub)
                elif extract_best_subtitle(fpath, cached_srt):
                    cues = parse_subtitle_file(cached_srt)

            if not cues:
                source_mode = f"ai:{req.ai_engine}"
                cues = transcribe_full_audio(
                    fpath, engine=req.ai_engine, groq_api_key=req.groq_api_key
                )
        else:
            cues = parse_subtitle_file(fpath)
            duration_ms = cues[-1].end_ms if cues else 0

        matches = scan_cues(
            cues,
            episode_id=ep_id,
            episode_label=ep_label,
            enabled_severities=enabled_sev,
            custom_words=req.custom_words,
            ignore_words=set(req.ignore_words),
        )
        SESSION["episodes"][ep_id] = {
            "id": ep_id,
            "label": ep_label,
            "filename": fpath.name,
            "video_path": str(fpath) if is_video else None,
            "duration_ms": duration_ms,
            "cues": cues,
            "source_mode": source_mode,
        }
        all_matches.extend(matches)
        ep_summaries.append(
            {
                "id": ep_id,
                "label": ep_label,
                "is_episode": is_episode,
                "filename": fpath.name,
                "has_video": is_video,
                "needs_audio_transcode": needs_audio_transcode,
                "is_cross_language": is_cross_language,
                "duration_ms": duration_ms,
                "source_mode": source_mode,
                "match_count": len(matches),
            }
        )
        SESSION["episodes"][ep_id]["is_episode"] = is_episode
        SESSION["episodes"][ep_id]["needs_audio_transcode"] = needs_audio_transcode
        SESSION["episodes"][ep_id]["is_cross_language"] = is_cross_language

    SESSION["matches"] = all_matches
    return {
        "folder": str(folder),
        "episodes": ep_summaries,
        "matches": all_matches,
    }


@app.post("/api/ai/word-align")
def api_word_align(req: WordAlignRequest) -> dict[str, Any]:
    """Refine selected matches to exact word-level [start_ms, end_ms] timestamps."""
    if req.ai_engine == "groq" and not (req.groq_api_key and req.groq_api_key.strip()):
        raise HTTPException(400, "Please enter your Groq API key in Settings.")
    match_map = {m["id"]: m for m in SESSION["matches"]}
    updated: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for mid in req.match_ids:
        m = match_map.get(mid)
        if not m:
            continue
        ep = SESSION["episodes"].get(m["episode_id"])
        if not ep or not ep.get("video_path"):
            continue
        try:
            refined, reason = align_word_in_clip(
                Path(ep["video_path"]),
                m["start_ms"],
                m["end_ms"],
                m["word"],
                engine=req.ai_engine,
                groq_api_key=req.groq_api_key,
                hindi_hint=m.get("hindi", ""),
                sentence=m.get("sentence", ""),
                allow_groq_fallback=req.allow_groq_fallback,
            )
        except RuntimeError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(500, f"AI alignment error: {exc}") from exc
        if refined:
            m["start_ms"], m["end_ms"] = refined
            m["timestamp"] = ms_to_srt_timestamp(m["start_ms"])
            m["ai_refined"] = True
            m["ai_skip_reason"] = ""
            updated.append(m)
        else:
            m["ai_skip_reason"] = reason or "Could not locate word"
            skipped.append({"id": mid, "word": m["word"], "reason": m["ai_skip_reason"]})
    return {"updated": updated, "skipped": skipped}


class DiagnoseSkipsRequest(BaseModel):
    skipped_ids: list[str]
    groq_api_key: str | None = None


@app.post("/api/ai/diagnose-skips")
def api_diagnose_skips(req: DiagnoseSkipsRequest) -> dict[str, str]:
    """Generate a tailored Why It Happens + How to Minimize It summary for skipped AI rows."""
    match_map = {m["id"]: m for m in SESSION["matches"]}
    skipped_items = []
    for mid in req.skipped_ids:
        m = match_map.get(mid)
        if m:
            skipped_items.append(
                {
                    "word": m["word"],
                    "severity": m["severity"],
                    "sentence": m["sentence"],
                    "reason": m.get("ai_skip_reason", ""),
                }
            )
    ep_info = [
        {
            "filename": ep.get("filename", ""),
            "is_cross_language": False,
        }
        for ep in SESSION["episodes"].values()
    ]
    diagnosis = diagnose_skipped_words_groq(ep_info, skipped_items, req.groq_api_key)
    return {"diagnosis": diagnosis}


@app.get("/api/subtitles/{episode_id}")
def api_get_subtitles(episode_id: str) -> dict[str, Any]:
    ep = SESSION["episodes"].get(episode_id)
    if not ep:
        raise HTTPException(404, "Episode not found")
    return {
        "cues": [
            {"start_ms": c.start_ms, "end_ms": c.end_ms, "text": c.text}
            for c in ep.get("cues", [])
        ]
    }


@app.get("/api/media/{episode_id}")
def api_stream_media(episode_id: str, request: Request):
    """Stream local video with HTTP 206 Range support for instant seeking."""
    ep = SESSION["episodes"].get(episode_id)
    if not ep or not ep.get("video_path"):
        raise HTTPException(404, "Video not found for episode")
    path = Path(ep["video_path"])
    if not path.exists():
        raise HTTPException(404, "Media file missing on disk")

    file_size = path.stat().st_size
    content_type = mimetypes.guess_type(path.name)[0] or "video/mp4"
    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(path, media_type=content_type)

    m = re.match(r"bytes=(\d+)-(\d*)", range_header)
    if not m:
        return FileResponse(path, media_type=content_type)

    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else min(start + 2 * 1024 * 1024 - 1, file_size - 1)
    end = min(end, file_size - 1)
    chunk_size = end - start + 1

    def iter_file():
        with open(path, "rb") as f:
            f.seek(start)
            remaining = chunk_size
            while remaining > 0:
                data = f.read(min(65536, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(chunk_size),
    }
    return StreamingResponse(iter_file(), status_code=206, headers=headers, media_type=content_type)


@app.get("/api/media-stream/{episode_id}")
def api_transcode_stream(episode_id: str, t: float = 0.0, dur: float = 8.0):
    """Generate a fast symmetric standard MP4 preview window (video copy + stereo AAC) for instant loading."""
    ep = SESSION["episodes"].get(episode_id)
    if not ep or not ep.get("video_path"):
        raise HTTPException(404, "Video not found for episode")
    path = Path(ep["video_path"])
    if not path.exists():
        raise HTTPException(404, "Media file missing on disk")

    seek_sec = max(0.0, t)
    clip_dur = min(25.0, max(4.0, dur))
    clip_file = CACHE_DIR / f"{episode_id}_preview_{int(seek_sec * 10)}_{int(clip_dur * 10)}.mp4"
    if not clip_file.exists():
        # Keep only the latest preview clips to avoid filling disk
        for old in CACHE_DIR.glob(f"{episode_id}_preview_*.mp4"):
            try:
                old.unlink()
            except OSError:
                pass
        cmd = [
            get_ffmpeg(),
            "-y",
            "-v",
            "error",
            "-ss",
            f"{seek_sec:.3f}",
            "-t",
            f"{clip_dur:.2f}",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-b:a",
            "192k",
            "-sn",
            "-dn",
            "-movflags",
            "+faststart",
            str(clip_file),
        ]
        subprocess.run(cmd, check=True)

    return FileResponse(clip_file, media_type="video/mp4")


@app.post("/api/export")
def api_export(req: ExportRequest) -> dict[str, Any]:
    if not SESSION["episodes"]:
        raise HTTPException(400, "No scanned episodes in session.")

    # Apply UI overrides (checkboxes, censor_mode, refined timestamps)
    override_map = {o.id: o for o in req.matches}
    for m in SESSION["matches"]:
        if m["id"] in override_map:
            ov = override_map[m["id"]]
            m["selected"] = ov.selected
            m["censor_mode"] = ov.censor_mode
            if ov.start_ms is not None:
                m["start_ms"] = ov.start_ms
            if ov.end_ms is not None:
                m["end_ms"] = ov.end_ms

    out_dir = (
        Path(req.output_dir.strip().strip('"'))
        if req.output_dir and req.output_dir.strip()
        else Path(SESSION["folder"]) / "Censored_Output"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    job_id = str(uuid.uuid4())[:8]
    cancel_event = threading.Event()
    EXPORT_JOBS[job_id] = {
        "status": "running",
        "progress": 0,
        "current_file": "",
        "source_dir": SESSION.get("folder", ""),
        "source_files": [],
        "output_dir": str(out_dir),
        "exported_files": [],
        "error": None,
        "cancel_event": cancel_event,
    }

    scope = req.export_scope if req.export_scope in ("all", "video_only", "srt_only", "audio_only") else "default"
    want_video = scope in ("all", "video_only", "default")
    want_audio_only = scope == "audio_only"
    want_srt = scope in ("all", "srt_only") or (scope == "default" and req.export_clean_srt)

    def _worker():
        current_out: Path | None = None
        try:
            total_eps = max(1, len(req.episode_ids))
            for idx, ep_id in enumerate(req.episode_ids):
                if cancel_event.is_set():
                    raise InterruptedError("Export cancelled by user")
                ep = SESSION["episodes"].get(ep_id)
                if not ep:
                    continue
                ep_matches = [m for m in SESSION["matches"] if m["episode_id"] == ep_id]
                EXPORT_JOBS[job_id]["current_file"] = ep["filename"]

                if (want_video or want_audio_only) and ep.get("video_path"):
                    vpath = Path(ep["video_path"])
                    if str(vpath) not in EXPORT_JOBS[job_id]["source_files"]:
                        EXPORT_JOBS[job_id]["source_files"].append(str(vpath))
                    out_media = (
                        out_dir / f"{vpath.stem}_CLEAN.m4a"
                        if want_audio_only
                        else out_dir / f"{vpath.stem}_CLEAN{vpath.suffix}"
                    )
                    current_out = out_media

                    def _prog(pct: int, base_idx=idx):
                        overall = int(((base_idx + pct / 100.0) / total_eps) * 100)
                        EXPORT_JOBS[job_id]["progress"] = overall

                    if want_audio_only:
                        export_censored_audio(
                            vpath,
                            ep_matches,
                            out_media,
                            default_mode=req.default_mode,
                            duration_ms=ep["duration_ms"],
                            progress_cb=_prog,
                            cancel_event=cancel_event,
                        )
                    else:
                        export_censored_video(
                            vpath,
                            ep_matches,
                            out_media,
                            default_mode=req.default_mode,
                            duration_ms=ep["duration_ms"],
                            progress_cb=_prog,
                            cancel_event=cancel_event,
                        )
                    current_out = None
                    EXPORT_JOBS[job_id]["exported_files"].append(str(out_media))

                if want_srt and ep.get("cues"):
                    stem = Path(ep["filename"]).stem
                    out_srt = out_dir / f"{stem}_CLEAN.srt"
                    clean_srt = build_clean_srt(ep["cues"], ep_matches, mode=req.srt_mode)
                    out_srt.write_text(clean_srt, encoding="utf-8")
                    EXPORT_JOBS[job_id]["exported_files"].append(str(out_srt))
                    if scope == "srt_only":
                        EXPORT_JOBS[job_id]["progress"] = int(((idx + 1) / total_eps) * 100)

            EXPORT_JOBS[job_id]["progress"] = 100
            EXPORT_JOBS[job_id]["status"] = "done"
        except InterruptedError:
            if current_out and current_out.exists():
                try:
                    current_out.unlink()
                except OSError:
                    pass
            EXPORT_JOBS[job_id]["status"] = "cancelled"
        except Exception as exc:
            EXPORT_JOBS[job_id]["status"] = "error"
            EXPORT_JOBS[job_id]["error"] = str(exc)

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "output_dir": str(out_dir)}


@app.post("/api/export/{job_id}/cancel")
def api_export_cancel(job_id: str) -> dict[str, Any]:
    job = EXPORT_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Export job not found")
    job["cancel_event"].set()
    return {"status": "cancelling"}


@app.get("/api/export/{job_id}")
def api_export_status(job_id: str) -> dict[str, Any]:
    job = EXPORT_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Export job not found")
    return {k: v for k, v in job.items() if k != "cancel_event"}


class YoutubeProbeRequest(BaseModel):
    url: str


class YoutubeDownloadRequest(BaseModel):
    url: str
    title: str = "YouTube_Video"
    video_id: str = ""
    max_height: int = 1080
    tier: str = "tier1_manual"


@app.post("/api/youtube/probe")
def api_youtube_probe(req: YoutubeProbeRequest) -> dict[str, Any]:
    try:
        return probe_youtube_url(req.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, str(exc))


@app.post("/api/youtube/download")
def api_youtube_download(req: YoutubeDownloadRequest) -> dict[str, Any]:
    folder_name = _safe_folder_name(req.title, req.video_id)
    out_dir = Path.home() / "Downloads" / "CensorStudio_YouTube" / folder_name
    job_id = str(uuid.uuid4())[:8]
    cancel_event = threading.Event()
    YOUTUBE_JOBS[job_id] = {
        "status": "running",
        "progress": 0,
        "message": "Starting yt-dlp...",
        "folder": str(out_dir),
        "tier": req.tier,
        "error": None,
        "cancel_event": cancel_event,
    }

    def _worker():
        try:
            def _prog(pct: int, msg: str):
                YOUTUBE_JOBS[job_id]["progress"] = pct
                YOUTUBE_JOBS[job_id]["message"] = msg

            result = download_youtube_video(
                req.url,
                out_dir=out_dir,
                max_height=req.max_height,
                tier=req.tier,
                progress_cb=_prog,
                cancel_event=cancel_event,
            )
            YOUTUBE_JOBS[job_id]["folder"] = result["folder"]
            YOUTUBE_JOBS[job_id]["progress"] = 100
            YOUTUBE_JOBS[job_id]["status"] = "done"
        except InterruptedError:
            YOUTUBE_JOBS[job_id]["status"] = "cancelled"
        except Exception as exc:
            YOUTUBE_JOBS[job_id]["status"] = "error"
            YOUTUBE_JOBS[job_id]["error"] = str(exc)

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "folder": str(out_dir)}


@app.post("/api/youtube/download/{job_id}/cancel")
def api_youtube_cancel(job_id: str) -> dict[str, Any]:
    job = YOUTUBE_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "YouTube download job not found")
    job["cancel_event"].set()
    return {"status": "cancelling"}


@app.get("/api/youtube/download/{job_id}")
def api_youtube_status(job_id: str) -> dict[str, Any]:
    job = YOUTUBE_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "YouTube download job not found")
    return {k: v for k, v in job.items() if k != "cancel_event"}


class SaveProjectRequest(BaseModel):
    project_id: str | None = None
    name: str | None = None
    active_episode_id: str | None = None
    default_mode: str = "mute"
    matches: list[ExportMatchOverride] = []


def _project_summary(data: dict[str, Any]) -> dict[str, Any]:
    folder = data.get("folder", "")
    is_yt = "CensorStudio_YouTube" in folder
    episodes = data.get("episodes") or {}
    folder_name = Path(folder).name if folder else ""
    first_ep = next(iter(episodes.values()), None)
    file_stem = Path(first_ep.get("filename", "")).stem if first_ep else ""

    raw_name = (data.get("name") or "").strip()
    if (not raw_name or raw_name == folder_name) and folder_name and file_stem:
        if len(episodes) == 1:
            display_name = f"{folder_name}/{file_stem}"
        else:
            display_name = f"{folder_name}/{file_stem} (+{len(episodes) - 1})"
    else:
        display_name = raw_name or folder_name or "Untitled Project"

    return {
        "id": data["id"],
        "name": display_name,
        "folder": folder,
        "source_type": "youtube" if is_yt else "local",
        "episode_count": len(episodes),
        "match_count": len(data.get("matches") or []),
        "updated_at": data.get("updated_at", 0),
    }


@app.get("/api/projects")
def api_list_projects() -> dict[str, Any]:
    with _STORAGE_LOCK:
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for p in PROJECTS_DIR.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                items.append(_project_summary(data))
            except Exception:
                continue
        items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
        return {"projects": items}


@app.post("/api/projects/save")
def api_save_project(req: SaveProjectRequest) -> dict[str, Any]:
    if not SESSION["episodes"]:
        raise HTTPException(400, "No active project in session to save.")

    override_map = {o.id: o for o in req.matches}
    for m in SESSION["matches"]:
        if m["id"] in override_map:
            ov = override_map[m["id"]]
            m["selected"] = ov.selected
            m["censor_mode"] = ov.censor_mode
            if ov.start_ms is not None:
                m["start_ms"] = ov.start_ms
            if ov.end_ms is not None:
                m["end_ms"] = ov.end_ms

    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    pid = re.sub(r"[^a-zA-Z0-9_-]", "", req.project_id or "") or str(uuid.uuid4())[:8]
    folder = SESSION.get("folder", "")
    default_name = Path(folder).name if folder else "Untitled Project"
    name = (req.name or "").strip() or default_name

    serialized_eps: dict[str, Any] = {}
    for ep_id, ep in SESSION["episodes"].items():
        ep_copy = dict(ep)
        ep_copy["cues"] = [
            asdict(c) if hasattr(c, "start_ms") else dict(c) for c in (ep.get("cues") or [])
        ]
        serialized_eps[ep_id] = ep_copy

    payload = {
        "id": pid,
        "name": name,
        "folder": folder,
        "active_episode_id": req.active_episode_id,
        "default_mode": req.default_mode,
        "episodes": serialized_eps,
        "matches": SESSION["matches"],
        "updated_at": int(time.time()),
    }
    with _STORAGE_LOCK:
        _atomic_write_text(
            PROJECTS_DIR / f"{pid}.json",
            json.dumps(payload, ensure_ascii=False),
        )
    return {"project": _project_summary(payload)}


@app.post("/api/projects/{project_id}/open")
def api_open_project(project_id: str) -> dict[str, Any]:
    pid = re.sub(r"[^a-zA-Z0-9_-]", "", project_id)
    pfile = PROJECTS_DIR / f"{pid}.json"
    if not pfile.exists():
        raise HTTPException(404, "Saved project not found.")
    data = json.loads(pfile.read_text(encoding="utf-8"))

    restored_eps: dict[str, Any] = {}
    ep_summaries: list[dict[str, Any]] = []
    matches = data.get("matches") or []

    for ep_id, ep in (data.get("episodes") or {}).items():
        ep_copy = dict(ep)
        ep_copy["cues"] = [SubtitleCue(**c) for c in (ep.get("cues") or [])]
        restored_eps[ep_id] = ep_copy
        vpath = ep.get("video_path")
        has_video = bool(vpath and Path(vpath).exists())
        ep_matches = [m for m in matches if m.get("episode_id") == ep_id]
        ep_summaries.append(
            {
                "id": ep_id,
                "label": ep.get("label", ep_id),
                "is_episode": bool(ep.get("is_episode", False)),
                "filename": ep.get("filename", ""),
                "has_video": has_video,
                "needs_audio_transcode": bool(ep.get("needs_audio_transcode", False)),
                "is_cross_language": bool(ep.get("is_cross_language", False)),
                "duration_ms": int(ep.get("duration_ms", 0)),
                "source_mode": ep.get("source_mode", "subtitles"),
                "match_count": len(ep_matches),
            }
        )

    SESSION["folder"] = data.get("folder", "")
    SESSION["episodes"] = restored_eps
    SESSION["matches"] = matches

    return {
        "project": _project_summary(data),
        "folder": SESSION["folder"],
        "active_episode_id": data.get("active_episode_id"),
        "default_mode": data.get("default_mode", "mute"),
        "episodes": ep_summaries,
        "matches": matches,
    }


@app.delete("/api/projects/{project_id}")
def api_delete_project(project_id: str, delete_media: bool = False) -> dict[str, Any]:
    pid = re.sub(r"[^a-zA-Z0-9_-]", "", project_id)
    with _STORAGE_LOCK:
        pfile = PROJECTS_DIR / f"{pid}.json"
        if not pfile.exists():
            raise HTTPException(404, "Saved project not found.")
        data = json.loads(pfile.read_text(encoding="utf-8"))
        folder = data.get("folder", "")
        pfile.unlink(missing_ok=True)
        (LEGACY_PROJECTS_DIR / f"{pid}.json").unlink(missing_ok=True)

    deleted_media = False
    if delete_media and folder:
        yt_root = (Path.home() / "Downloads" / "CensorStudio_YouTube").resolve()
        target = Path(folder).resolve()
        if target != yt_root and yt_root in target.parents and target.exists():
            shutil.rmtree(target, ignore_errors=True)
            deleted_media = True

    return {"deleted": pid, "deleted_media": deleted_media}


@app.post("/api/session/reset")
def api_reset_session() -> dict[str, Any]:
    SESSION["folder"] = ""
    SESSION["episodes"] = {}
    SESSION["matches"] = []
    return {"status": "reset"}


class OpenLocationRequest(BaseModel):
    path: str


@app.post("/api/open-location")
def api_open_location(req: OpenLocationRequest) -> dict[str, Any]:
    target = Path(req.path.strip().strip('"')).expanduser()
    if not target.exists():
        raise HTTPException(404, f"Path not found: {target}")
    if os.name == "nt":
        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            os.startfile(str(target))
    elif os.uname().sysname == "Darwin":
        subprocess.Popen(["open", "-R", str(target)] if target.is_file() else ["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target.parent if target.is_file() else target)])
    return {"opened": str(target)}


@app.get("/api/user-settings")
def api_get_user_settings() -> dict[str, Any]:
    if not SETTINGS_BACKUP_PATH.exists():
        return {"settings": {}}
    try:
        return {"settings": json.loads(SETTINGS_BACKUP_PATH.read_text(encoding="utf-8"))}
    except Exception:
        return {"settings": {}}


@app.post("/api/user-settings")
def api_save_user_settings(payload: dict[str, Any]) -> dict[str, Any]:
    with _STORAGE_LOCK:
        _atomic_write_text(SETTINGS_BACKUP_PATH, json.dumps(payload, ensure_ascii=False))
    return {"saved": True}


def _parse_semver(ver: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", ver or "0")]
    return tuple(nums) if nums else (0,)


def _read_local_version() -> dict[str, Any]:
    if VERSION_FILE.exists():
        try:
            return json.loads(VERSION_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "version": "1.2.0",
        "notes": "",
        "zip_url": "https://github.com/Abrar-Husain-870/Censor-Studio/archive/refs/heads/main.zip",
    }


@app.get("/api/check-update")
def api_check_update() -> dict[str, Any]:
    local_info = _read_local_version()
    cur_ver = str(local_info.get("version", "1.2.0"))
    try:
        resp = httpx.get(REMOTE_VERSION_URL, timeout=6.0, follow_redirects=True)
        resp.raise_for_status()
        remote_info = resp.json()
    except Exception as exc:
        return {
            "current_version": cur_ver,
            "latest_version": cur_ver,
            "update_available": False,
            "notes": "",
            "zip_url": local_info.get("zip_url", ""),
            "error": f"Could not reach GitHub: {exc}",
        }

    latest_ver = str(remote_info.get("version", cur_ver))
    update_available = _parse_semver(latest_ver) > _parse_semver(cur_ver)
    return {
        "current_version": cur_ver,
        "latest_version": latest_ver,
        "update_available": update_available,
        "notes": remote_info.get("notes", ""),
        "zip_url": remote_info.get("zip_url") or local_info.get("zip_url", ""),
        "error": None,
    }


@app.post("/api/apply-update")
def api_apply_update() -> dict[str, Any]:
    info = api_check_update()
    zip_url = info.get("zip_url") or "https://github.com/Abrar-Husain-870/Censor-Studio/archive/refs/heads/main.zip"
    stage_dir = CACHE_DIR / "update_stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    zip_path = stage_dir / "update.zip"

    try:
        with httpx.stream("GET", zip_url, timeout=60.0, follow_redirects=True) as r:
            r.raise_for_status()
            with zip_path.open("wb") as f:
                for chunk in r.iter_bytes(65536):
                    f.write(chunk)
        extract_dir = stage_dir / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)
    except Exception as exc:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise HTTPException(500, f"Failed to download or extract update: {exc}")

    # Locate extracted root (e.g. Censor-Studio-main/)
    candidates = [p for p in extract_dir.iterdir() if p.is_dir()]
    src_root = candidates[0] if len(candidates) == 1 else extract_dir
    if not (src_root / "backend" / "main.py").exists() or not (src_root / "frontend" / "index.html").exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise HTTPException(500, "Downloaded archive is missing expected Censor Studio files.")

    req_changed = True
    cur_req = BASE_DIR / "requirements.txt"
    new_req = src_root / "requirements.txt"
    if cur_req.exists() and new_req.exists():
        req_changed = cur_req.read_bytes() != new_req.read_bytes()

    if os.name == "nt":
        helper = Path(tempfile.gettempdir()) / "cs_apply_update.bat"
        pip_line = (
            f'if exist "{BASE_DIR}\\.venv\\Scripts\\pip.exe" "{BASE_DIR}\\.venv\\Scripts\\pip.exe" install -r "{BASE_DIR}\\requirements.txt"\n'
            if req_changed
            else ""
        )
        script = (
            "@echo off\n"
            "timeout /t 2 /nobreak >nul\n"
            f'robocopy "{src_root}\\backend" "{BASE_DIR}\\backend" /E /NFL /NDL /NJH /NJS /NC /NS >nul\n'
            f'robocopy "{src_root}\\frontend" "{BASE_DIR}\\frontend" /E /NFL /NDL /NJH /NJS /NC /NS >nul\n'
            f'robocopy "{src_root}\\tests" "{BASE_DIR}\\tests" /E /NFL /NDL /NJH /NJS /NC /NS >nul\n'
            f'robocopy "{src_root}\\assets" "{BASE_DIR}\\assets" /E /NFL /NDL /NJH /NJS /NC /NS >nul\n'
            f'for %%F in (requirements.txt requirements-ai.txt start.bat start.sh install-offline-ai.bat version.json README.md) do (\n'
            f'  if exist "{src_root}\\%%F" copy /Y "{src_root}\\%%F" "{BASE_DIR}\\%%F" >nul\n'
            f')\n'
            f"{pip_line}"
            f'rmdir /S /Q "{stage_dir}" 2>nul\n'
            f'start "" "{BASE_DIR}\\start.bat"\n'
            'del "%~f0"\n'
        )
        helper.write_text(script, encoding="utf-8")
        subprocess.Popen(["cmd", "/c", str(helper)], creationflags=subprocess.CREATE_NEW_CONSOLE)

        def _exit_soon():
            time.sleep(0.6)
            os._exit(0)

        threading.Thread(target=_exit_soon, daemon=True).start()
        return {"status": "restarting", "latest_version": info.get("latest_version")}

    # Non-Windows fallback: copy directly (no file locking)
    for sub in ("backend", "frontend", "tests", "assets"):
        if (src_root / sub).exists():
            shutil.copytree(src_root / sub, BASE_DIR / sub, dirs_exist_ok=True)
    for fname in ("requirements.txt", "requirements-ai.txt", "start.bat", "start.sh", "install-offline-ai.bat", "version.json", "README.md"):
        if (src_root / fname).exists():
            shutil.copy2(src_root / fname, BASE_DIR / fname)
    shutil.rmtree(stage_dir, ignore_errors=True)
    return {"status": "updated", "latest_version": info.get("latest_version")}


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
