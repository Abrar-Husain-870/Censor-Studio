# Censor Studio

**Local-first desktop media profanity auditor and censor editor.**  
Scan local folders or YouTube URLs, audition censored playback in real time, refine timestamps manually or with AI, and export clean videos, audio tracks, or `.srt` subtitles — with zero cloud uploads of your media.

---

## Key Features

- **Local Folder & YouTube URL Import**
  - Recursively scans `.mkv`, `.mp4`, `.mov`, `.avi`, `.webm`, `.srt`, and `.vtt` files.
  - Downloads single YouTube videos (`--no-playlist`) with pre-download **quality selection** (`1080p`, `720p`, `480p`, `360p` merged to `.mkv`) and **3-Tier Smart Detection**:
    - **Tier 1 · Manual Subtitles (`$0` · Instant):** Uses creator-uploaded subtitles.
    - **Tier 2 · Auto-Captions Hybrid (`$0`):** Cleans rolling `.vtt` cues and flags YouTube's `[ __ ]` markers directly.
    - **Tier 3 · Full-Audio AI (Fallback):** Only transcribes full audio when no captions exist.
- **Real-Time Browser Censor Preview**
  - Symmetric centered preview clips (`6s` before + cue + `6s` after) with toggleable **CC** subtitle overlay.
  - Auditions **Mute**, **1 kHz Bleep**, **Ambient Sounds** (*Cafe, Nature, Rain, Village, Wind*, or custom `.wav`/`.mp3`/`.ogg`/`.m4a`), and **Cut / Skip Segment** live during playback.
- **Manual & AI Word-Level Precision**
  - **Manual Trimming:** `S −/+` and `E −/+` nudgers (`100 ms` per click, `25 ms` with `Shift+Click`) with dynamic duration readout.
  - **AI Word-Level Refinement:** Optional **Local CPU (`faster-whisper int8`, offline)** for same-language audio or **Groq Free API (BYOK)** with cross-language support and AI skip diagnosis.
- **Project History, Undo/Redo & Unsaved Guard**
  - Expandable left sidebar with **Home** reset and **Previous Projects** history (reopen saved sessions or delete projects and free disk space).
  - Per-project **Undo / Redo / Save** (`Ctrl+Z`, `Ctrl+Y`, `Ctrl+S`) and unsaved-changes confirmation before leaving.
- **Flexible Export & File Locator**
  - Choose **Export All** (`_CLEAN.mkv`/`.mp4` + `_CLEAN.srt`), **Video & Audio Only**, **Subtitles Only (.srt)**, or **Audio Only (.m4a)**, plus **All Episodes** vs. **Current Episode Only**.
  - Lossless video stream copy (`-c:v copy`) for Mute/Bleep/Ambient exports, **Cancel Export**, and **Open Location** buttons for both original and censored files.

---

## Prerequisites (1-Minute Setup)

No coding editor or VS Code is required. You only need **Python 3.10+** and **FFmpeg**.

### Option A — Fastest (Windows 10 / 11 via Command Prompt)
1. Press the **Windows Key**, type `cmd`, and open **Command Prompt**.
2. Run:
   ```bat
   winget install Python.Python.3.12
   winget install Gyan.FFmpeg
   ```
3. Close Command Prompt.

### Option B — Browser Download (Chrome / Edge)
1. **Python 3.10+:** Download from [python.org/downloads](https://www.python.org/downloads/) and check **`Add python.exe to PATH`** during installation.
2. **FFmpeg:** Download `ffmpeg-release-essentials.zip` from [gyan.dev/ffmpeg/builds](https://www.gyan.dev/ffmpeg/builds/), unzip it, and place `ffmpeg.exe` and `ffprobe.exe` into `censor-studio\bin\` (or on your system `PATH`).

### macOS / Linux
```bash
# macOS (Homebrew)
brew install python ffmpeg

# Ubuntu / Debian
sudo apt update && sudo apt install -y python3 python3-venv ffmpeg
```

---

## Quick Start

### Windows
1. Double-click **`start.bat`**.
   - First launch automatically creates `.venv`, installs dependencies from `requirements.txt`, and opens Censor Studio in a standalone desktop window (`http://127.0.0.1:8765`).
2. *(Optional)* To enable offline CPU AI word-level alignment, run **`install-offline-ai.bat`** (installs `faster-whisper`).

### macOS / Linux
```bash
chmod +x start.sh
./start.sh
```

---

## Project Structure

```text
censor-studio/
├── backend/
│   ├── main.py              # FastAPI server, project persistence, YouTube & export APIs
│   ├── scanner.py           # Subtitle parser, profanity matcher, clean .srt builder
│   ├── exporter.py          # FFmpeg audio/video censoring & built-in ambient sound synthesis
│   ├── ai_engine.py         # faster-whisper (local CPU) & Groq Whisper + LLM alignment
│   ├── youtube_dl.py        # yt-dlp probe, rolling VTT normalization & download manager
│   └── wordlists/
│       └── profanity.json   # Severity-tagged wordlists & false-positive phrase guards
├── frontend/
│   ├── index.html           # Studio UI & modals
│   ├── styles.css           # Dark/orange workstation theme
│   └── app.js               # Live preview engine, timeline, audit table, undo/redo & history
├── assets/sounds/           # Generated built-in bleep & ambient filler WAVs
├── tests/
│   └── test_core.py         # Unit test suite
├── start.bat                # Windows 1-click launcher (Edge/Chrome --app mode)
├── start.sh                 # macOS/Linux launcher
├── install-offline-ai.bat   # Optional offline faster-whisper installer
├── requirements.txt         # Core Python dependencies
└── requirements-ai.txt      # Optional offline AI dependency
```

---

## Running Tests

```powershell
.venv\Scripts\python.exe -m pytest -v
```

---

## Storage & Disk Usage

Apart from Python and FFmpeg, Censor Studio stores files in the following locations:

| Data | Location | Typical Size | When Created |
|---|---|---|---|
| **Python packages (`.venv`)** | `censor-studio/.venv/` | ~45 MB *(~350 MB with offline AI)* | First `start.bat` / `start.sh` launch (`fastapi`, `uvicorn`, `httpx`, `yt-dlp`, `python-multipart`) |
| **Offline Whisper AI model** | `~/.cache/huggingface/` | ~500–600 MB | Only on first use of **Local CPU AI** (`faster-whisper`) |
| **YouTube downloads** | `~/Downloads/CensorStudio_YouTube/` | Varies by video | Only when using **YouTube URL Import** (deletable from the sidebar) |
| **Preview & subtitle cache** | `censor-studio/.cache/` | ~5–50 MB | Temporary extracted `.srt`s & preview clips (safe to delete) |
| **Saved projects & settings** | `~/.censor-studio/` | < 1 MB | Saved projects, custom uploaded sounds, and Settings / Groq key backup |

---

## Privacy & Local Execution

- Media files are processed **locally on your machine** using FFmpeg and Python.
- Project snapshots, custom sounds, and settings backups are stored locally in `~/.censor-studio/` so they persist across `.zip` updates.
- YouTube downloads are saved to `~/Downloads/CensorStudio_YouTube/`.
- External network requests only occur if you explicitly use **YouTube URL Import**, **Local AI model download** (first run), **Check for Updates**, or **Groq Free API (BYOK)**.

