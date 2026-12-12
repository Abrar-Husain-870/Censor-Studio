const state = {
  episodes: [],
  matches: [],
  sounds: [],
  subtitles: {},
  showSubtitles: true,
  activeEpisodeId: null,
  currentFlagIdx: -1,
  streamOffsetSec: 0,
  scanVersion: 0,
  activeProjectId: null,
  isDirty: false,
  projects: [],
};

const els = {
  folderInput: document.getElementById("folderInput"),
  scanBtn: document.getElementById("scanBtn"),
  scanBtnText: document.getElementById("scanBtnText"),
  settingsBtn: document.getElementById("settingsBtn"),
  settingsDrawer: document.getElementById("settingsDrawer"),
  exportBtn: document.getElementById("exportBtn"),
  exportCsvBtn: document.getElementById("exportCsvBtn"),
  videoPlayer: document.getElementById("videoPlayer"),
  playPauseBtn: document.getElementById("playPauseBtn"),
  clipTimeLabel: document.getElementById("clipTimeLabel"),
  muteToggleBtn: document.getElementById("muteToggleBtn"),
  volumeSlider: document.getElementById("volumeSlider"),
  fullscreenBtn: document.getElementById("fullscreenBtn"),
  subtitleOverlay: document.getElementById("subtitleOverlay"),
  toggleSubsBtn: document.getElementById("toggleSubsBtn"),
  playerPlaceholder: document.getElementById("playerPlaceholder"),
  timelineEpLabel: document.getElementById("timelineEpLabel"),
  timelineTrack: document.getElementById("timelineTrack"),
  timelinePlayhead: document.getElementById("timelinePlayhead"),
  timelineMarkers: document.getElementById("timelineMarkers"),
  prevFlagBtn: document.getElementById("prevFlagBtn"),
  replayFlagBtn: document.getElementById("replayFlagBtn"),
  nextFlagBtn: document.getElementById("nextFlagBtn"),
  episodeList: document.getElementById("episodeList"),
  totalStats: document.getElementById("totalStats"),
  globalModeSelect: document.getElementById("globalModeSelect"),
  previewSoundBtn: document.getElementById("previewSoundBtn"),
  soundPreviewAudio: document.getElementById("soundPreviewAudio"),
  soundUploadInput: document.getElementById("soundUploadInput"),
  aiAlignBtn: document.getElementById("aiAlignBtn"),
  searchInput: document.getElementById("searchInput"),
  masterCheck: document.getElementById("masterCheck"),
  auditTableBody: document.getElementById("auditTableBody"),
  selectedCountLabel: document.getElementById("selectedCountLabel"),
  exportModal: document.getElementById("exportModal"),
  exportStatusText: document.getElementById("exportStatusText"),
  exportProgressBar: document.getElementById("exportProgressBar"),
  exportOutputPath: document.getElementById("exportOutputPath"),
  cancelExportBtn: document.getElementById("cancelExportBtn"),
  closeModalBtn: document.getElementById("closeModalBtn"),
  infoModal: document.getElementById("infoModal"),
  infoModalTitle: document.getElementById("infoModalTitle"),
  infoModalBody: document.getElementById("infoModalBody"),
  infoOpenSettingsBtn: document.getElementById("infoOpenSettingsBtn"),
  infoCloseBtn: document.getElementById("infoCloseBtn"),
};

function showNotice(title, message, offerSettings = false) {
  els.infoModalTitle.textContent = title;
  els.infoModalBody.textContent = message;
  els.infoOpenSettingsBtn.classList.toggle("hidden", !offerSettings);
  els.infoModal.classList.remove("hidden");
}

els.infoCloseBtn.addEventListener("click", () => els.infoModal.classList.add("hidden"));
els.infoOpenSettingsBtn.addEventListener("click", () => {
  els.infoModal.classList.add("hidden");
  openSettingsModal();
});

async function loadSounds() {
  const res = await fetch("/api/sounds");
  const data = await res.json();
  state.sounds = data.sounds || [];
  renderSoundSelect();
}

function renderSoundSelect() {
  const opts = state.sounds
    .map((s) => `<option value="${s.id}">${s.label}</option>`)
    .join("");
  els.globalModeSelect.innerHTML = opts + `<option value="cut">Cut / Skip Segment</option>`;
  els.globalModeSelect.value = "mute";
}

let settingsSnapshot = null;
const settingsErrorEl = document.getElementById("settingsError");
const cancelSettingsBtn = document.getElementById("cancelSettingsBtn");
const saveSettingsBtn = document.getElementById("saveSettingsBtn");

function captureSettingsSnapshot() {
  return {
    severities: Array.from(document.querySelectorAll(".sev-check")).map((c) => c.checked),
    ignoreSubs: document.getElementById("ignoreSubsCheck").checked,
    aiEngine: document.getElementById("aiEngineSelect").value,
    groqKey: document.getElementById("groqKeyInput").value,
    rememberGroq: document.getElementById("rememberGroqKeyCheck").checked,
    groqFallback: document.getElementById("groqFallbackCheck").checked,
    customWords: document.getElementById("customWordsInput").value,
    ignoreWords: document.getElementById("ignoreWordsInput").value,
    rememberWords: document.getElementById("rememberWordsCheck").checked,
    exportSrt: document.getElementById("exportSrtCheck").checked,
    srtMode: document.getElementById("srtModeSelect").value,
  };
}

function restoreSettingsSnapshot(snap) {
  if (!snap) return;
  document.querySelectorAll(".sev-check").forEach((c, idx) => {
    if (snap.severities[idx] !== undefined) c.checked = snap.severities[idx];
  });
  document.getElementById("ignoreSubsCheck").checked = snap.ignoreSubs;
  document.getElementById("aiEngineSelect").value = snap.aiEngine;
  document.getElementById("groqKeyInput").value = snap.groqKey;
  document.getElementById("rememberGroqKeyCheck").checked = snap.rememberGroq;
  document.getElementById("groqFallbackCheck").checked = snap.groqFallback;
  document.getElementById("customWordsInput").value = snap.customWords;
  document.getElementById("ignoreWordsInput").value = snap.ignoreWords;
  document.getElementById("rememberWordsCheck").checked = snap.rememberWords;
  document.getElementById("exportSrtCheck").checked = snap.exportSrt;
  document.getElementById("srtModeSelect").value = snap.srtMode;
}

function openSettingsModal() {
  settingsSnapshot = captureSettingsSnapshot();
  if (settingsErrorEl) settingsErrorEl.classList.add("hidden");
  els.settingsDrawer.classList.remove("hidden");
  els.settingsBtn.setAttribute("aria-expanded", "true");
}

function cancelSettingsModal() {
  restoreSettingsSnapshot(settingsSnapshot);
  if (settingsErrorEl) settingsErrorEl.classList.add("hidden");
  els.settingsDrawer.classList.add("hidden");
  els.settingsBtn.setAttribute("aria-expanded", "false");
}

els.settingsBtn.addEventListener("click", () => {
  if (els.settingsDrawer.classList.contains("hidden")) {
    openSettingsModal();
  } else {
    cancelSettingsModal();
  }
});

if (cancelSettingsBtn) {
  cancelSettingsBtn.addEventListener("click", cancelSettingsModal);
}

if (saveSettingsBtn) {
  saveSettingsBtn.addEventListener("click", () => {
    const engine = document.getElementById("aiEngineSelect").value;
    const key = document.getElementById("groqKeyInput").value.trim();
    if (engine === "groq" && !key) {
      if (settingsErrorEl) {
        settingsErrorEl.textContent =
          "Please enter your Groq API key to use 'Groq Free API (BYOK · Instant)', or switch back to Local CPU.";
        settingsErrorEl.classList.remove("hidden");
      }
      document.getElementById("groqKeyInput").focus();
      return;
    }

    if (settingsErrorEl) settingsErrorEl.classList.add("hidden");
    persistAllSettings();
    syncSettingsBackup();
    els.settingsDrawer.classList.add("hidden");
    els.settingsBtn.setAttribute("aria-expanded", "false");
  });
}

els.settingsDrawer.addEventListener("click", (e) => {
  if (e.target === els.settingsDrawer) {
    cancelSettingsModal();
  }
});

let isTestingSound = false;

function resetTestSoundBtn() {
  isTestingSound = false;
  els.previewSoundBtn.classList.remove("testing");
  els.previewSoundBtn.textContent = "▶ Test";
}

els.previewSoundBtn.addEventListener("click", () => {
  if (isTestingSound) {
    els.soundPreviewAudio.pause();
    els.soundPreviewAudio.currentTime = 0;
    resetTestSoundBtn();
    return;
  }
  const val = els.globalModeSelect.value;
  if (val === "mute" || val === "cut") return;
  const fname = val === "bleep" ? "beep.wav" : val.replace("ambient:", "");
  els.soundPreviewAudio.loop = false;
  els.soundPreviewAudio.src = `/api/sounds/preview/${encodeURIComponent(fname)}`;
  els.soundPreviewAudio.play().then(() => {
    isTestingSound = true;
    els.previewSoundBtn.classList.add("testing");
    els.previewSoundBtn.textContent = "■ Stop";
  }).catch(() => {});
});

els.soundPreviewAudio.addEventListener("ended", () => {
  if (isTestingSound) resetTestSoundBtn();
});

let prevGlobalMode = els.globalModeSelect.value;
els.globalModeSelect.addEventListener("change", () => {
  if (state.episodes.length) {
    const curMode = els.globalModeSelect.value;
    els.globalModeSelect.value = prevGlobalMode;
    pushUndoSnapshot();
    els.globalModeSelect.value = curMode;
  }
  prevGlobalMode = els.globalModeSelect.value;
  if (isTestingSound) {
    els.soundPreviewAudio.pause();
    els.soundPreviewAudio.currentTime = 0;
    resetTestSoundBtn();
  }
});

els.soundUploadInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/sounds/upload", { method: "POST", body: fd });
  if (res.ok) {
    const data = await res.json();
    state.sounds = data.sounds;
    renderSoundSelect();
    els.globalModeSelect.value = data.uploaded;
  }
});

let skipScanDirtyGuard = false;
els.scanBtn.addEventListener("click", async () => {
  const folder = els.folderInput.value.trim();
  if (!folder) return;

  if (!skipScanDirtyGuard && state.isDirty) {
    confirmLeaveIfDirty("scanning a new folder", () => {
      skipScanDirtyGuard = true;
      els.scanBtn.click();
    });
    return;
  }
  skipScanDirtyGuard = false;

  els.scanBtn.disabled = true;
  els.scanBtnText.textContent = "Scanning...";
  document.getElementById("scanBtnSpinner")?.classList.remove("hidden");
  await resetToHomeWorkspace(false);

  const ignoreSubs = document.getElementById("ignoreSubsCheck").checked;
  const aiEngine = document.getElementById("aiEngineSelect").value;
  document.getElementById("scanOverlaySpinner")?.classList.remove("hidden");
  document.getElementById("placeholderMark")?.classList.add("hidden");
  const pTitle = document.getElementById("placeholderTitle");
  const pSub = document.getElementById("placeholderSub");
  if (pTitle) pTitle.textContent = ignoreSubs ? "Transcribing Audio with AI..." : "Scanning Media & Subtitles...";
  if (pSub) {
    pSub.textContent = ignoreSubs
      ? aiEngine === "local"
        ? "Using Local CPU (faster-whisper). First run downloads the ~500MB model and may take a few minutes."
        : "Uploading compressed audio to Groq Whisper for fast transcription..."
      : "Extracting subtitles and scanning for flagged words...";
  }

  const severities = Array.from(document.querySelectorAll(".sev-check:checked")).map((c) => c.value);
  const customWords = document.getElementById("customWordsInput").value.split(",").map((s) => s.trim()).filter(Boolean);
  const ignoreWords = document.getElementById("ignoreWordsInput").value.split(",").map((s) => s.trim()).filter(Boolean);

  try {
    const res = await fetch("/api/scan-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        folder_path: folder,
        ignore_subtitles: document.getElementById("ignoreSubsCheck").checked,
        ai_engine: document.getElementById("aiEngineSelect").value,
        groq_api_key: document.getElementById("groqKeyInput").value.trim() || null,
        severities,
        custom_words: customWords,
        ignore_words: ignoreWords,
      }),
    });
    const rawText = await res.text();
    let data = {};
    try { data = JSON.parse(rawText); } catch (_) { data = { detail: rawText }; }
    if (!res.ok) throw new Error(data.detail || "Scan failed");

    state.episodes = data.episodes;
    state.matches = data.matches;
    state.subtitles = {};
    state.currentFlagIdx = -1;
    state.scanVersion += 1;
    state.activeEpisodeId = state.episodes[0]?.id || null;
    els.videoPlayer.pause();
    els.videoPlayer.removeAttribute("src");
    els.videoPlayer.load();
    saveRecentFolder(folder);

    renderEpisodes();
    renderTable();
    if (state.activeEpisodeId) selectEpisode(state.activeEpisodeId);

    els.exportBtn.disabled = state.episodes.length === 0;
    els.exportCsvBtn.disabled = state.matches.length === 0;
    els.aiAlignBtn.disabled = state.matches.length === 0;

    state.activeProjectId = null;
    state.isDirty = false;
    await saveCurrentProject(true);
    updateHistoryButtons();
  } catch (err) {
    showNotice("Scan Notice", err.message, true);
  } finally {
    els.scanBtn.disabled = false;
    els.scanBtnText.textContent = "Scan Folder";
    document.getElementById("scanBtnSpinner")?.classList.add("hidden");
    document.getElementById("scanOverlaySpinner")?.classList.add("hidden");
    document.getElementById("placeholderMark")?.classList.remove("hidden");
    const pTitle = document.getElementById("placeholderTitle");
    const pSub = document.getElementById("placeholderSub");
    if (pTitle) pTitle.textContent = "No Media Loaded";
    if (pSub) pSub.textContent = "Scan a folder above, then click any flagged cue or timeline marker to audition.";
  }
});

function renderQuickCueList() {
  const listEl = document.getElementById("cueQuickList");
  if (!listEl) return;
  const epMatches = state.matches.filter((m) => m.episode_id === state.activeEpisodeId);
  if (!epMatches.length) {
    listEl.innerHTML = `<div class="empty-hint cue-empty">No flagged cues in this episode.</div>`;
    return;
  }
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const activeId = state.matches[state.currentFlagIdx]?.id;
  listEl.innerHTML = epMatches
    .map((m) => {
      const dur = ((m.end_ms - m.start_ms) / 1000).toFixed(2);
      const aiBadge = m.ai_refined ? `<span class="cue-ai-tag">AI</span>` : "";
      return `
      <button type="button" class="cue-item ${m.id === activeId ? "active" : ""} ${m.selected ? "" : "dimmed"}" data-mid="${m.id}" title="Click to jump to ${esc(m.timestamp)}">
        <div class="cue-row-top">
          <span class="cue-row-left">
            <span class="cue-dot ${esc(m.severity)}"></span>
            <span class="cue-ts">${esc(m.timestamp)}</span>
          </span>
          <span class="cue-dur">${dur}s</span>
        </div>
        <div class="cue-word-line">
          <span class="cue-word">${esc(m.word)}</span>
          ${aiBadge}
        </div>
        <div class="cue-sentence">${esc(m.sentence)}</div>
      </button>`;
    })
    .join("");
  listEl.querySelectorAll(".cue-item").forEach((btn) => {
    btn.addEventListener("click", () => seekToMatch(btn.dataset.mid));
  });
}

function updateSeverityChips() {
  const mild = state.matches.filter((m) => m.severity === "mild").length;
  const mod = state.matches.filter((m) => m.severity === "moderate").length;
  const sev = state.matches.filter((m) => m.severity === "severe").length;
  const mEl = document.getElementById("mildChipCount");
  const modEl = document.getElementById("modChipCount");
  const sEl = document.getElementById("sevChipCount");
  if (mEl) mEl.textContent = String(mild);
  if (modEl) modEl.textContent = String(mod);
  if (sEl) sEl.textContent = String(sev);
}

function renderEpisodes() {
  els.totalStats.textContent = `${state.matches.length} flags across ${state.episodes.length} files`;
  updateSeverityChips();
  const headingEl = document.getElementById("mediaSectionHeading");
  if (headingEl && state.episodes.length > 0) {
    const hasEpisodes = state.episodes.some((e) => e.is_episode);
    headingEl.textContent = hasEpisodes ? "EPISODES" : "MEDIA";
  }
  const activeEp = state.episodes.find((e) => e.id === state.activeEpisodeId);
  const badgeEl = document.getElementById("activeEpBadge");
  if (badgeEl) badgeEl.textContent = activeEp ? activeEp.label : "—";
  els.episodeList.innerHTML = state.episodes
    .map(
      (ep) => `
      <div class="ep-chip ${ep.id === state.activeEpisodeId ? "active" : ""}" data-ep="${ep.id}">
        <span>${ep.label}</span>
        <span class="ep-count">${ep.match_count}</span>
      </div>`
    )
    .join("");

  els.episodeList.querySelectorAll(".ep-chip").forEach((chip) => {
    chip.addEventListener("click", () => selectEpisode(chip.dataset.ep));
  });
}

async function ensureSubtitles(epId) {
  if (state.subtitles[epId]) return;
  try {
    const res = await fetch(`/api/subtitles/${epId}`);
    if (res.ok) {
      const data = await res.json();
      state.subtitles[epId] = data.cues || [];
    }
  } catch (_) {}
}

function updateSubtitleOverlay(actualMs) {
  if (!state.showSubtitles || !state.activeEpisodeId) {
    els.subtitleOverlay.classList.add("hidden");
    return;
  }
  const cues = state.subtitles[state.activeEpisodeId] || [];
  const cue = cues.find((c) => actualMs >= c.start_ms && actualMs <= c.end_ms);
  if (cue) {
    let html = cue.text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
    const epMatches = state.matches.filter(
      (m) =>
        m.episode_id === state.activeEpisodeId &&
        m.selected &&
        ((typeof m.cue_index === "number" && typeof cue.index === "number" && m.cue_index === cue.index) ||
          (m.start_ms <= cue.end_ms && m.end_ms >= cue.start_ms))
    );
    for (const m of epMatches) {
      const safeWord = m.word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const sevClass = m.severity === "mild" || m.severity === "moderate" || m.severity === "severe" ? m.severity : "severe";
      html = html.replace(new RegExp(`(${safeWord})`, "gi"), `<span class="hl-word ${sevClass}">$1</span>`);
    }
    els.subtitleOverlay.innerHTML = html;
    els.subtitleOverlay.classList.remove("hidden");
  } else {
    els.subtitleOverlay.classList.add("hidden");
  }
}

els.toggleSubsBtn.addEventListener("click", () => {
  state.showSubtitles = !state.showSubtitles;
  els.toggleSubsBtn.classList.toggle("active", state.showSubtitles);
  const actualMs = (state.streamOffsetSec + els.videoPlayer.currentTime) * 1000;
  updateSubtitleOverlay(actualMs);
});

function loadVideoAt(ep, sec = 0, autoplay = false, durSec = 10) {
  if (!ep || !ep.has_video) return;
  ensureSubtitles(ep.id);
  if (ep.needs_audio_transcode) {
    state.streamOffsetSec = sec;
    els.videoPlayer.src = `/api/media-stream/${ep.id}?t=${sec.toFixed(2)}&dur=${durSec.toFixed(2)}&v=${state.scanVersion}`;
    if (autoplay) els.videoPlayer.play().catch(() => {});
  } else {
    state.streamOffsetSec = 0;
    const expectedSrc = `${location.origin}/api/media/${ep.id}?v=${state.scanVersion}`;
    if (els.videoPlayer.src !== expectedSrc) {
      els.videoPlayer.src = `/api/media/${ep.id}?v=${state.scanVersion}`;
    }
    els.videoPlayer.currentTime = sec;
    if (autoplay) els.videoPlayer.play().catch(() => {});
  }
}

function selectEpisode(epId) {
  state.activeEpisodeId = epId;
  state.streamOffsetSec = 0;
  renderEpisodes();
  const ep = state.episodes.find((e) => e.id === epId);
  if (!ep) return;

  els.timelineEpLabel.textContent = `${ep.label} — ${ep.filename}`;
  if (ep.has_video) {
    els.playerPlaceholder.classList.add("hidden");
    loadVideoAt(ep, 0, false);
  } else {
    els.playerPlaceholder.classList.remove("hidden");
    els.videoPlayer.removeAttribute("src");
  }
  renderTimeline();
}

function renderTimeline() {
  const ep = state.episodes.find((e) => e.id === state.activeEpisodeId);
  if (!ep || !ep.duration_ms) {
    els.timelineMarkers.innerHTML = "";
    return;
  }
  const epMatches = state.matches.filter((m) => m.episode_id === ep.id);
  els.timelineMarkers.innerHTML = epMatches
    .map((m) => {
      const pct = Math.min(99.5, Math.max(0, (m.start_ms / ep.duration_ms) * 100));
      return `<div class="tl-marker ${m.severity} ${m.selected ? "" : "deselected"}" style="left:${pct}%" title="${m.timestamp} · ${m.word}" data-mid="${m.id}"></div>`;
    })
    .join("");

  els.timelineMarkers.querySelectorAll(".tl-marker").forEach((mk) => {
    mk.addEventListener("click", (e) => {
      e.stopPropagation();
      seekToMatch(mk.dataset.mid);
    });
  });

  const hasFlags = epMatches.length > 0;
  els.prevFlagBtn.disabled = !hasFlags;
  els.replayFlagBtn.disabled = !hasFlags;
  els.nextFlagBtn.disabled = !hasFlags;
  renderQuickCueList();
}

// Live Censor Preview Engine (auditions Mute / Bleep / Ambient in real time)
let audioCtx = null;
let activeBleepOsc = null;
let activeAmbientMode = null;

function stopLiveCensorAudio() {
  if (activeBleepOsc) {
    try { activeBleepOsc.stop(); } catch (_) {}
    activeBleepOsc = null;
  }
  if (activeAmbientMode) {
    els.soundPreviewAudio.pause();
    activeAmbientMode = null;
  }
  els.videoPlayer.muted = false;
}

function startBleep() {
  if (activeBleepOsc) return;
  if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === "suspended") audioCtx.resume();
  const osc = audioCtx.createOscillator();
  const gain = audioCtx.createGain();
  osc.type = "sine";
  osc.frequency.value = 1000;
  gain.gain.value = 0.18;
  osc.connect(gain);
  gain.connect(audioCtx.destination);
  osc.start();
  activeBleepOsc = osc;
}

let lastCutSkipId = null;

function formatTimecode(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = String(Math.floor(s / 3600)).padStart(2, "0");
  const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  const sec = String(s % 60).padStart(2, "0");
  return `${h}:${m}:${sec}`;
}

function tickLiveCensor() {
  const ep = state.episodes.find((e) => e.id === state.activeEpisodeId);
  if (!ep || els.videoPlayer.paused || els.videoPlayer.ended) {
    stopLiveCensorAudio();
    lastCutSkipId = null;
    return;
  }
  if (els.videoPlayer.seeking) {
    requestAnimationFrame(tickLiveCensor);
    return;
  }
  const actualMs = (state.streamOffsetSec + els.videoPlayer.currentTime) * 1000;
  const tcEl = document.getElementById("timecodeDisplay");
  if (tcEl) tcEl.textContent = formatTimecode(actualMs);
  updateSubtitleOverlay(actualMs);
  if (ep.duration_ms) {
    els.timelinePlayhead.style.left = `${Math.min(100, (actualMs / ep.duration_ms) * 100)}%`;
  }

  const hit = state.matches.find(
    (m) =>
      m.episode_id === ep.id &&
      m.selected &&
      actualMs >= m.start_ms &&
      actualMs <= m.end_ms
  );

  if (hit) {
    const mode = hit.censor_mode === "default" ? els.globalModeSelect.value : hit.censor_mode;
    if (mode === "cut") {
      stopLiveCensorAudio();
      if (lastCutSkipId !== hit.id) {
        lastCutSkipId = hit.id;
        const skipToLocal = hit.end_ms / 1000 - state.streamOffsetSec + 0.12;
        if (Number.isFinite(els.videoPlayer.duration) && skipToLocal < els.videoPlayer.duration) {
          els.videoPlayer.currentTime = skipToLocal;
          els.videoPlayer.play().catch(() => {});
        }
      }
      requestAnimationFrame(tickLiveCensor);
      return;
    }
    els.videoPlayer.muted = true;
    if (mode === "bleep") {
      if (activeAmbientMode) { els.soundPreviewAudio.pause(); activeAmbientMode = null; }
      startBleep();
    } else if (mode.startsWith("ambient:")) {
      if (activeBleepOsc) { try { activeBleepOsc.stop(); } catch (_) {} activeBleepOsc = null; }
      if (activeAmbientMode !== mode) {
        activeAmbientMode = mode;
        els.soundPreviewAudio.src = `/api/sounds/preview/${encodeURIComponent(mode.replace("ambient:", ""))}`;
        els.soundPreviewAudio.loop = true;
        els.soundPreviewAudio.play().catch(() => {});
      }
    } else {
      if (activeBleepOsc) { try { activeBleepOsc.stop(); } catch (_) {} activeBleepOsc = null; }
      if (activeAmbientMode) { els.soundPreviewAudio.pause(); activeAmbientMode = null; }
    }
  } else {
    lastCutSkipId = null;
    stopLiveCensorAudio();
  }

  requestAnimationFrame(tickLiveCensor);
}

els.videoPlayer.addEventListener("play", () => {
  if (els.playPauseBtn) els.playPauseBtn.textContent = "⏸";
  requestAnimationFrame(tickLiveCensor);
});
els.videoPlayer.addEventListener("pause", () => {
  if (els.playPauseBtn) els.playPauseBtn.textContent = "▶";
  stopLiveCensorAudio();
});
els.videoPlayer.addEventListener("ended", () => {
  if (els.playPauseBtn) els.playPauseBtn.textContent = "▶";
  stopLiveCensorAudio();
});

function formatShortSec(sec) {
  if (!Number.isFinite(sec)) return "0:00";
  const m = Math.floor(sec / 60);
  const s = String(Math.floor(sec % 60)).padStart(2, "0");
  return `${m}:${s}`;
}

if (els.playPauseBtn) {
  els.playPauseBtn.addEventListener("click", () => {
    if (!els.videoPlayer.src) return;
    if (els.videoPlayer.paused) els.videoPlayer.play().catch(() => {});
    else els.videoPlayer.pause();
  });
}
els.videoPlayer.addEventListener("click", () => {
  if (!els.videoPlayer.src) return;
  if (els.videoPlayer.paused) els.videoPlayer.play().catch(() => {});
  else els.videoPlayer.pause();
});
if (els.muteToggleBtn) {
  els.muteToggleBtn.addEventListener("click", () => {
    els.videoPlayer.muted = !els.videoPlayer.muted;
    els.muteToggleBtn.textContent = els.videoPlayer.muted ? "🔇" : "🔊";
  });
}
if (els.volumeSlider) {
  els.volumeSlider.addEventListener("input", (e) => {
    els.videoPlayer.volume = Number(e.target.value);
    if (els.videoPlayer.volume > 0 && els.videoPlayer.muted) els.videoPlayer.muted = false;
    if (els.muteToggleBtn) els.muteToggleBtn.textContent = els.videoPlayer.volume === 0 ? "🔇" : "🔊";
  });
}
if (els.fullscreenBtn) {
  els.fullscreenBtn.addEventListener("click", () => {
    const wrap = els.videoPlayer.parentElement;
    if (!document.fullscreenElement) wrap?.requestFullscreen?.();
    else document.exitFullscreen?.();
  });
}

els.videoPlayer.addEventListener("timeupdate", () => {
  if (els.clipTimeLabel) {
    els.clipTimeLabel.textContent = `${formatShortSec(els.videoPlayer.currentTime)} / ${formatShortSec(els.videoPlayer.duration)}`;
  }
  const ep = state.episodes.find((e) => e.id === state.activeEpisodeId);
  if (!ep || !ep.duration_ms) return;
  const actualSec = state.streamOffsetSec + els.videoPlayer.currentTime;
  updateSubtitleOverlay(actualSec * 1000);
  const pct = Math.min(100, ((actualSec * 1000) / ep.duration_ms) * 100);
  els.timelinePlayhead.style.left = `${pct}%`;
});

els.timelineTrack.addEventListener("click", (e) => {
  const ep = state.episodes.find((e) => e.id === state.activeEpisodeId);
  if (!ep || !ep.duration_ms || !ep.has_video) return;
  const rect = els.timelineTrack.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  const targetSec = (ratio * ep.duration_ms) / 1000;
  loadVideoAt(ep, targetSec, true);
});

function seekToMatch(matchId) {
  const m = state.matches.find((x) => x.id === matchId);
  if (!m) return;
  if (state.activeEpisodeId !== m.episode_id) {
    state.activeEpisodeId = m.episode_id;
    renderEpisodes();
    renderTimeline();
  }
  const ep = state.episodes.find((e) => e.id === m.episode_id);
  if (!ep) return;
  els.timelineEpLabel.textContent = `${ep.label} — ${ep.filename}`;
  els.playerPlaceholder.classList.add("hidden");
  state.currentFlagIdx = state.matches.findIndex((x) => x.id === matchId);
  const cueDurSec = Math.max(0.5, (m.end_ms - m.start_ms) / 1000);
  const padSec = 6.0;
  const targetSec = Math.max(0, m.start_ms / 1000 - padSec);
  const clipDurSec = Math.min(25, Math.max(12, cueDurSec + padSec * 2));
  loadVideoAt(ep, targetSec, true, clipDurSec);
  renderQuickCueList();
}

els.prevFlagBtn.addEventListener("click", () => {
  const epMatches = state.matches.filter((m) => m.episode_id === state.activeEpisodeId);
  if (!epMatches.length) return;
  const curId = state.matches[state.currentFlagIdx]?.id;
  const idx = epMatches.findIndex((m) => m.id === curId);
  const prev = epMatches[Math.max(0, idx - 1)];
  seekToMatch(prev.id);
});

els.nextFlagBtn.addEventListener("click", () => {
  const epMatches = state.matches.filter((m) => m.episode_id === state.activeEpisodeId);
  if (!epMatches.length) return;
  const curId = state.matches[state.currentFlagIdx]?.id;
  const idx = epMatches.findIndex((m) => m.id === curId);
  const next = epMatches[Math.min(epMatches.length - 1, idx + 1)];
  seekToMatch(next.id);
});

els.replayFlagBtn.addEventListener("click", () => {
  const cur = state.matches[state.currentFlagIdx];
  if (cur) seekToMatch(cur.id);
});

function renderTable() {
  const q = els.searchInput.value.trim().toLowerCase();
  const filtered = state.matches.filter((m) => {
    if (!q) return true;
    return (
      m.word.toLowerCase().includes(q) ||
      m.hindi.toLowerCase().includes(q) ||
      m.sentence.toLowerCase().includes(q) ||
      m.episode.toLowerCase().includes(q)
    );
  });

  const selectedCount = state.matches.filter((m) => m.selected).length;
  els.selectedCountLabel.textContent = `${selectedCount} of ${state.matches.length} selected for removal`;

  if (!filtered.length) {
    els.auditTableBody.innerHTML = `<tr><td colspan="8" class="empty-table">No matching profanity rows found.</td></tr>`;
    return;
  }

  const modeOpts = [
    `<option value="default">Default</option>`,
    ...state.sounds.map((s) => `<option value="${s.id}">${s.label}</option>`),
    `<option value="cut">Cut Segment</option>`,
  ].join("");

function msToSrtTimestamp(ms) {
  const safe = Math.max(0, Math.round(ms));
  const h = String(Math.floor(safe / 3600000)).padStart(2, "0");
  const m = String(Math.floor((safe % 3600000) / 60000)).padStart(2, "0");
  const s = String(Math.floor((safe % 60000) / 1000)).padStart(2, "0");
  const rem = String(safe % 1000).padStart(3, "0");
  return `${h}:${m}:${s},${rem}`;
}

function nudgeMatchTime(matchId, edge, deltaMs) {
  const m = state.matches.find((x) => x.id === matchId);
  if (!m) return;
  pushUndoSnapshot();
  if (edge === "start") {
    m.start_ms = Math.max(0, Math.min(m.end_ms - 100, m.start_ms + deltaMs));
    m.timestamp = msToSrtTimestamp(m.start_ms);
  } else {
    m.end_ms = Math.max(m.start_ms + 100, m.end_ms + deltaMs);
  }
  const tr = els.auditTableBody.querySelector(`tr[data-mid="${matchId}"]`);
  if (tr) {
    tr.querySelector(".ts-link").textContent = m.timestamp;
    tr.querySelector(".dur-badge").textContent = `${((m.end_ms - m.start_ms) / 1000).toFixed(2)}s`;
  }
  renderTimeline();
}

  els.auditTableBody.innerHTML = filtered
    .map((m) => {
      const safeWord = m.word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const highlighted = m.sentence.replace(
        new RegExp(`\\b(${safeWord})\\b`, "gi"),
        `<span class="hl-word">$1</span>`
      );
      const durSec = ((m.end_ms - m.start_ms) / 1000).toFixed(2);
      return `
      <tr class="${m.selected ? "" : "row-muted"}" data-mid="${m.id}">
        <td class="col-check"><input type="checkbox" class="row-check" ${m.selected ? "checked" : ""} /></td>
        <td><span class="ep-badge">${m.episode}</span></td>
        <td>
          <div class="ts-top">
            <span class="ts-link" title="Click to jump video to 1.2s before this word and play">${m.timestamp}</span>
            <span class="dur-badge" title="Duration of the segment that will be censored">${durSec}s</span>
          </div>
          <div class="nudge-bar" title="Trim/extend Start (S) or End (E) by 100ms per click (Shift+Click = 25ms)">
            <span class="nudge-group">S
              <button class="nudge-btn" data-edge="start" data-dir="-1" title="Start 100ms earlier (Shift: 25ms)">−</button>
              <button class="nudge-btn" data-edge="start" data-dir="1" title="Start 100ms later (Shift: 25ms)">+</button>
            </span>
            <span class="nudge-group">E
              <button class="nudge-btn" data-edge="end" data-dir="-1" title="End 100ms earlier (Shift: 25ms)">−</button>
              <button class="nudge-btn" data-edge="end" data-dir="1" title="End 100ms later (Shift: 25ms)">+</button>
            </span>
          </div>
        </td>
        <td>
          <span class="word-pill"><span class="sev-dot ${m.severity}"></span>${m.word}</span>
          ${m.ai_refined ? `<span class="ai-tag">AI</span>` : ""}
          ${!m.ai_refined && m.ai_skip_reason ? `<span class="ai-skip-tag" title="${m.ai_skip_reason}">Skipped</span>` : ""}
        </td>
        <td class="hindi-cell">${m.hindi}</td>
        <td class="mild-cell">${m.mild_replacement}</td>
        <td class="sentence-cell">${highlighted}</td>
        <td>
          <select class="row-select">${modeOpts}</select>
        </td>
      </tr>`;
    })
    .join("");

  els.auditTableBody.querySelectorAll("tr[data-mid]").forEach((tr) => {
    const mid = tr.dataset.mid;
    const match = state.matches.find((x) => x.id === mid);
    const sel = tr.querySelector(".row-select");
    sel.value = match.censor_mode;

    tr.querySelector(".row-check").addEventListener("change", (e) => {
      const checked = e.target.checked;
      e.target.checked = !checked;
      pushUndoSnapshot();
      e.target.checked = checked;
      match.selected = checked;
      tr.classList.toggle("row-muted", !match.selected);
      const cnt = state.matches.filter((m) => m.selected).length;
      els.selectedCountLabel.textContent = `${cnt} of ${state.matches.length} selected for removal`;
      renderTimeline();
    });

    sel.addEventListener("change", (e) => {
      const nextVal = e.target.value;
      e.target.value = match.censor_mode;
      pushUndoSnapshot();
      e.target.value = nextVal;
      match.censor_mode = nextVal;
    });

    tr.querySelector(".ts-link").addEventListener("click", () => seekToMatch(mid));

    tr.querySelectorAll(".nudge-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const step = e.shiftKey ? 25 : 100;
        const delta = Number(btn.dataset.dir) * step;
        nudgeMatchTime(mid, btn.dataset.edge, delta);
      });
    });
  });
}

els.searchInput.addEventListener("input", renderTable);

els.masterCheck.addEventListener("change", (e) => {
  const checked = e.target.checked;
  e.target.checked = !checked;
  pushUndoSnapshot();
  e.target.checked = checked;
  state.matches.forEach((m) => (m.selected = checked));
  renderTable();
  renderTimeline();
});

document.getElementById("selectAllBtn").addEventListener("click", () => {
  pushUndoSnapshot();
  state.matches.forEach((m) => (m.selected = true));
  els.masterCheck.checked = true;
  renderTable();
  renderTimeline();
});

document.getElementById("deselectAllBtn").addEventListener("click", () => {
  pushUndoSnapshot();
  state.matches.forEach((m) => (m.selected = false));
  els.masterCheck.checked = false;
  renderTable();
  renderTimeline();
});

document.getElementById("severeOnlyBtn").addEventListener("click", () => {
  pushUndoSnapshot();
  state.matches.forEach((m) => (m.selected = m.severity === "severe" || m.severity === "moderate"));
  renderTable();
  renderTimeline();
});

let aiRefineCancelled = false;
const aiProgressWrap = document.getElementById("aiProgressWrap");
const aiProgressBar = document.getElementById("aiProgressBar");
const aiProgressText = document.getElementById("aiProgressText");
const aiCancelBtn = document.getElementById("aiCancelBtn");

if (aiCancelBtn) {
  aiCancelBtn.addEventListener("click", () => {
    aiRefineCancelled = true;
    aiCancelBtn.disabled = true;
    aiCancelBtn.textContent = "Stopping...";
  });
}

els.aiAlignBtn.addEventListener("click", async () => {
  const selectedIds = state.matches
    .filter((m) => m.selected && !m.ai_refined)
    .map((m) => m.id);
  if (!selectedIds.length) {
    showNotice("Already Refined", "All checked rows already have AI word-level timestamps.", false);
    return;
  }

  const engine = document.getElementById("aiEngineSelect").value;
  const groqKey = document.getElementById("groqKeyInput").value.trim() || null;
  const allowFallback = document.getElementById("groqFallbackCheck").checked;

  const hasCrossLang = state.episodes.some((ep) => ep.is_cross_language);
  let effectiveEngine = engine;
  if (engine === "local" && hasCrossLang) {
    if (allowFallback && groqKey) {
      effectiveEngine = "groq";
    } else {
      showNotice(
        "Cross-Language Video Detected",
        "This video pairs non-English audio with English subtitles. Offline Local CPU mode only supports same-language word alignment (e.g., English audio with English subtitles).\n\n" +
          "Recommended Solution:\n" +
          "1. Click Open Settings below.\n" +
          "2. Set Scanning & AI Fallback to 'Groq Free API (BYOK · Instant)' (or enable Groq fallback).\n" +
          "3. Paste your free Groq API key and click Refine Selected with AI again.",
        true
      );
      return;
    }
  }

  aiRefineCancelled = false;
  els.aiAlignBtn.disabled = true;
  els.aiAlignBtn.textContent = "Refining timestamps...";
  if (aiProgressWrap) aiProgressWrap.classList.remove("hidden");
  if (aiCancelBtn) {
    aiCancelBtn.classList.remove("hidden");
    aiCancelBtn.disabled = false;
    aiCancelBtn.textContent = "Stop";
  }

  const aiSkipSummary = document.getElementById("aiSkipSummary");
  if (aiSkipSummary) {
    aiSkipSummary.classList.add("hidden");
    aiSkipSummary.textContent = "";
  }
  if (aiDiagnoseBtn) aiDiagnoseBtn.classList.add("hidden");
  lastSkippedIds = [];

  try {
    pushUndoSnapshot();
    let refinedCount = 0;
    const skipNotes = [];
    for (let i = 0; i < selectedIds.length; i++) {
      if (aiRefineCancelled) break;
      const mid = selectedIds[i];
      const matchObj = state.matches.find((x) => x.id === mid);
      const pct = Math.round((i / selectedIds.length) * 100);
      if (aiProgressBar) aiProgressBar.style.width = `${pct}%`;
      if (aiProgressText) {
        aiProgressText.textContent = `${i + 1}/${selectedIds.length} · "${matchObj?.word || ""}" (${pct}%)`;
      }

      const res = await fetch("/api/ai/word-align", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          match_ids: [mid],
          ai_engine: effectiveEngine,
          groq_api_key: groqKey,
          allow_groq_fallback: allowFallback,
        }),
      });
      const rawText = await res.text();
      let data = {};
      try { data = JSON.parse(rawText); } catch (_) { data = { detail: rawText }; }
      if (!res.ok) throw new Error(data.detail || "AI alignment failed");

      for (const upd of data.updated || []) {
        const m = state.matches.find((x) => x.id === upd.id);
        if (m) {
          m.start_ms = upd.start_ms;
          m.end_ms = upd.end_ms;
          m.timestamp = upd.timestamp;
          m.ai_refined = true;
          m.ai_skip_reason = "";
          refinedCount++;
        }
      }
      for (const sk of data.skipped || []) {
        const m = state.matches.find((x) => x.id === sk.id);
        if (m) m.ai_skip_reason = sk.reason;
        lastSkippedIds.push(sk.id);
        skipNotes.push(`"${sk.word}": ${sk.reason}`);
      }
      renderTable();
      renderTimeline();
    }

    if (aiProgressBar) aiProgressBar.style.width = "100%";
    if (aiCancelBtn) aiCancelBtn.classList.add("hidden");
    if (aiProgressText) {
      aiProgressText.textContent = aiRefineCancelled
        ? `Stopped (${refinedCount} refined)`
        : `Done · ${refinedCount}/${selectedIds.length} refined`;
    }
    if (aiSkipSummary && skipNotes.length) {
      const noun = skipNotes.length === 1 ? "word" : "words";
      aiSkipSummary.textContent = `AI couldn't isolate ${skipNotes.length} ${noun} — those rows are censored at the sentence level instead.`;
      aiSkipSummary.classList.remove("hidden");
      if (aiDiagnoseBtn) aiDiagnoseBtn.classList.remove("hidden");
    }
  } catch (err) {
    showNotice("AI Word-Level Setup Needed", err.message, true);
  } finally {
    els.aiAlignBtn.disabled = false;
    els.aiAlignBtn.textContent = "Refine Selected with AI (Word-Level)";
  }
});

const manualTrimGuideBtn = document.getElementById("manualTrimGuideBtn");
if (manualTrimGuideBtn) {
  manualTrimGuideBtn.addEventListener("click", () => {
    showNotice(
      "Manual Precision Guide (S −/+ & E −/+)",
      "You don't need AI to get exact word-level censoring. Every row in the audit table can be trimmed manually in seconds:\n\n" +
        "1. Audition the Line: Click any row's orange timestamp to jump 1.2s before the line and hear the exact timing.\n\n" +
        "2. Adjust Start Time (S − / S +):\n" +
        "• S + moves the censor start LATER by 100 ms (trims clean dialogue before the cuss word).\n" +
        "• S − moves the censor start EARLIER by 100 ms (adds buffer if the word is clipped).\n\n" +
        "3. Adjust End Time (E − / E +):\n" +
        "• E − moves the censor end EARLIER by 100 ms (trims clean dialogue after the cuss word).\n" +
        "• E + moves the censor end LATER by 100 ms (extends coverage for trailing syllables).\n\n" +
        "4. Frame-Level Micro-Nudge: Hold Shift + Click on any − or + button for 25 ms precision.\n\n" +
        "5. Verify Live: Watch the duration badge (e.g., 0.40s) update and hit ↺ Replay Cue to confirm before exporting.",
      false
    );
  });
}

let lastSkippedIds = [];
const aiDiagnoseBtn = document.getElementById("aiDiagnoseBtn");

if (aiDiagnoseBtn) {
  aiDiagnoseBtn.addEventListener("click", async () => {
    if (!lastSkippedIds.length) return;
    aiDiagnoseBtn.disabled = true;
    aiDiagnoseBtn.textContent = "Generating diagnosis...";
    const groqKey = document.getElementById("groqKeyInput").value.trim() || null;
    try {
      const res = await fetch("/api/ai/diagnose-skips", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ skipped_ids: lastSkippedIds, groq_api_key: groqKey }),
      });
      const data = await res.json();
      showNotice("AI Skip Diagnosis", data.diagnosis || "No diagnosis available.", false);
    } catch (err) {
      showNotice("AI Skip Diagnosis", err.message, false);
    } finally {
      aiDiagnoseBtn.disabled = false;
      aiDiagnoseBtn.textContent = "View AI Diagnosis";
    }
  });
}

els.exportCsvBtn.addEventListener("click", () => {
  const rows = [
    ["Episode", "Timestamp", "Original Word", "Severity", "Hindi Context", "Mild Replacement", "Sentence", "Selected"],
    ...state.matches.map((m) => [
      m.episode,
      m.timestamp,
      m.word,
      m.severity,
      m.hindi,
      m.mild_replacement,
      `"${m.sentence.replace(/"/g, '""')}"`,
      m.selected ? "YES" : "NO",
    ]),
  ];
  const blob = new Blob([rows.map((r) => r.join(",")).join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "profanity_audit.csv";
  a.click();
});

let activeExportJobId = null;
let activeExportPoll = null;

els.cancelExportBtn.addEventListener("click", async () => {
  if (!activeExportJobId) return;
  els.cancelExportBtn.disabled = true;
  els.cancelExportBtn.textContent = "Cancelling...";
  try {
    await fetch(`/api/export/${activeExportJobId}/cancel`, { method: "POST" });
  } catch (_) {}
});

const exportPromptModal = document.getElementById("exportPromptModal");
const promptSrtRow = document.getElementById("promptSrtRow");
const promptSrtMode = document.getElementById("promptSrtMode");
const promptEpisodeRow = document.getElementById("promptEpisodeRow");
let selectedExportScope = "all";
let selectedEpisodeScope = "all";

function updateExportPromptUI() {
  document.querySelectorAll(".export-option-card").forEach((card) => {
    const isSel = card.dataset.exportScope === selectedExportScope;
    card.classList.toggle("active", isSel);
    card.setAttribute("aria-pressed", isSel ? "true" : "false");
  });
  const needsSrt = selectedExportScope === "all" || selectedExportScope === "srt_only";
  promptSrtRow?.classList.toggle("hidden", !needsSrt);
  promptEpisodeRow?.classList.toggle("hidden", state.episodes.length <= 1);
  document.querySelectorAll("[data-ep-scope]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.epScope === selectedEpisodeScope);
  });
}

document.querySelectorAll(".export-option-card").forEach((card) => {
  card.addEventListener("click", () => {
    selectedExportScope = card.dataset.exportScope || "all";
    updateExportPromptUI();
  });
});

document.querySelectorAll("[data-ep-scope]").forEach((btn) => {
  btn.addEventListener("click", () => {
    selectedEpisodeScope = btn.dataset.epScope || "all";
    updateExportPromptUI();
  });
});

document.getElementById("cancelPromptExportBtn")?.addEventListener("click", () => {
  exportPromptModal?.classList.add("hidden");
});

exportPromptModal?.addEventListener("click", (e) => {
  if (e.target === exportPromptModal) exportPromptModal.classList.add("hidden");
});

els.exportBtn.addEventListener("click", () => {
  if (!state.episodes.length) return;
  if (promptSrtMode) {
    promptSrtMode.value = document.getElementById("srtModeSelect")?.value || "replace";
  }
  selectedEpisodeScope = "all";
  updateExportPromptUI();
  exportPromptModal?.classList.remove("hidden");
});

async function startExportJob(exportScope, srtMode, episodeIds) {
  const descMap = {
    all: "Preparing your censored videos and cleaned subtitles.",
    video_only: "Preparing your censored video and audio files.",
    srt_only: "Generating clean .srt subtitle files.",
    audio_only: "Extracting and censoring audio tracks (.m4a).",
  };
  const modalDescEl = document.getElementById("exportModalDesc");
  if (modalDescEl) modalDescEl.textContent = descMap[exportScope] || descMap.all;

  els.exportModal.classList.remove("hidden");
  els.closeModalBtn.classList.add("hidden");
  els.cancelExportBtn.classList.remove("hidden");
  els.cancelExportBtn.disabled = false;
  els.cancelExportBtn.textContent = "Cancel Export";
  els.exportProgressBar.style.width = "0%";
  document.getElementById("exportPercentText").textContent = "0%";
  document.getElementById("exportCountText").textContent = "0 files completed";
  els.exportStatusText.textContent = "Starting export...";
  els.exportOutputPath.textContent = "";
  document.getElementById("exportLocationsBox")?.classList.add("hidden");

  const res = await fetch("/api/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      episode_ids: episodeIds,
      default_mode: els.globalModeSelect.value,
      export_clean_srt: exportScope === "all" || exportScope === "srt_only",
      export_scope: exportScope,
      srt_mode: srtMode,
      matches: state.matches.map((m) => ({
        id: m.id,
        selected: m.selected,
        censor_mode: m.censor_mode,
        start_ms: m.start_ms,
        end_ms: m.end_ms,
      })),
    }),
  });
  const { job_id, output_dir } = await res.json();
  activeExportJobId = job_id;
  els.exportOutputPath.textContent = `Output: ${output_dir}`;

  if (activeExportPoll) clearInterval(activeExportPoll);
  activeExportPoll = setInterval(async () => {
    const sRes = await fetch(`/api/export/${job_id}`);
    const job = await sRes.json();
    els.exportProgressBar.style.width = `${job.progress}%`;
    document.getElementById("exportPercentText").textContent = `${job.progress}%`;
    document.getElementById("exportCountText").textContent = `${job.exported_files.length} files completed`;
    if (job.status === "running") {
      els.exportStatusText.textContent = `Processing ${job.current_file || "..."}`;
    } else if (job.status === "done") {
      clearInterval(activeExportPoll);
      els.exportStatusText.textContent = "Export completed";
      els.cancelExportBtn.classList.add("hidden");
      els.closeModalBtn.classList.remove("hidden");
      const origTarget = (job.source_files && job.source_files[0]) || job.source_dir || els.folderInput.value.trim();
      const outTarget = (job.exported_files && job.exported_files[0]) || job.output_dir;
      const origEl = document.getElementById("exportOrigPath");
      const savedEl = document.getElementById("exportSavedPath");
      const locBox = document.getElementById("exportLocationsBox");
      if (origEl) {
        origEl.textContent = origTarget || "—";
        origEl.title = origTarget || "";
      }
      if (savedEl) {
        savedEl.textContent = outTarget || "—";
        savedEl.title = outTarget || "";
      }
      if (locBox) locBox.classList.remove("hidden");
      document.getElementById("openOriginalLocBtn").onclick = () => openFileLocation(origTarget);
      document.getElementById("openOutputLocBtn").onclick = () => openFileLocation(outTarget);
    } else if (job.status === "cancelled") {
      clearInterval(activeExportPoll);
      els.exportStatusText.textContent = "Export cancelled";
      els.cancelExportBtn.classList.add("hidden");
      els.closeModalBtn.classList.remove("hidden");
    } else if (job.status === "error") {
      clearInterval(activeExportPoll);
      els.exportStatusText.textContent = `Error: ${job.error}`;
      els.cancelExportBtn.classList.add("hidden");
      els.closeModalBtn.classList.remove("hidden");
    }
  }, 800);
}

document.getElementById("confirmExportBtn")?.addEventListener("click", () => {
  exportPromptModal?.classList.add("hidden");
  const srtMode = promptSrtMode?.value || document.getElementById("srtModeSelect")?.value || "replace";
  const settingsSrtSel = document.getElementById("srtModeSelect");
  if (settingsSrtSel) settingsSrtSel.value = srtMode;
  const epIds =
    selectedEpisodeScope === "current" && state.activeEpisodeId
      ? [state.activeEpisodeId]
      : state.episodes.map((e) => e.id);
  startExportJob(selectedExportScope, srtMode, epIds);
});

async function openFileLocation(targetPath) {
  if (!targetPath) return;
  try {
    const res = await fetch("/api/open-location", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: targetPath }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || "Could not open folder.");
    }
  } catch (err) {
    showNotice("Open Location Error", err.message, false);
  }
}

els.closeModalBtn.addEventListener("click", () => {
  els.exportModal.classList.add("hidden");
});

// Persist Groq API Key, AI Engine & Custom/Whitelist Words locally in browser
const groqKeyInputEl = document.getElementById("groqKeyInput");
const rememberGroqKeyEl = document.getElementById("rememberGroqKeyCheck");
const groqFallbackEl = document.getElementById("groqFallbackCheck");
const aiEngineSelectEl = document.getElementById("aiEngineSelect");
const customWordsInputEl = document.getElementById("customWordsInput");
const ignoreWordsInputEl = document.getElementById("ignoreWordsInput");
const rememberWordsEl = document.getElementById("rememberWordsCheck");

function restoreSavedSettings() {
  const remember = localStorage.getItem("cs_remember_groq") !== "false";
  if (rememberGroqKeyEl) rememberGroqKeyEl.checked = remember;
  if (remember && groqKeyInputEl) {
    groqKeyInputEl.value = localStorage.getItem("cs_groq_key") || "";
  }
  if (groqFallbackEl) {
    groqFallbackEl.checked = localStorage.getItem("cs_groq_fallback") === "true";
  }
  const savedEngine = localStorage.getItem("cs_ai_engine");
  if (savedEngine && aiEngineSelectEl) {
    aiEngineSelectEl.value = savedEngine;
  }

  const rememberWords = localStorage.getItem("cs_remember_words") !== "false";
  if (rememberWordsEl) rememberWordsEl.checked = rememberWords;
  if (rememberWords) {
    if (customWordsInputEl) customWordsInputEl.value = localStorage.getItem("cs_custom_words") || "";
    if (ignoreWordsInputEl) ignoreWordsInputEl.value = localStorage.getItem("cs_ignore_words") || "";
  }
}

function persistAllSettings() {
  if (rememberGroqKeyEl) {
    localStorage.setItem("cs_remember_groq", String(rememberGroqKeyEl.checked));
    if (rememberGroqKeyEl.checked && groqKeyInputEl) {
      localStorage.setItem("cs_groq_key", groqKeyInputEl.value.trim());
    } else {
      localStorage.removeItem("cs_groq_key");
    }
  }
  if (groqFallbackEl) {
    localStorage.setItem("cs_groq_fallback", String(groqFallbackEl.checked));
  }
  if (aiEngineSelectEl) {
    localStorage.setItem("cs_ai_engine", aiEngineSelectEl.value);
  }
  if (rememberWordsEl) {
    localStorage.setItem("cs_remember_words", String(rememberWordsEl.checked));
    if (rememberWordsEl.checked) {
      if (customWordsInputEl) localStorage.setItem("cs_custom_words", customWordsInputEl.value);
      if (ignoreWordsInputEl) localStorage.setItem("cs_ignore_words", ignoreWordsInputEl.value);
    } else {
      localStorage.removeItem("cs_custom_words");
      localStorage.removeItem("cs_ignore_words");
    }
  }
}

// Recent Folders History (up to 5)
const recentFoldersBtn = document.getElementById("recentFoldersBtn");
const recentFoldersMenu = document.getElementById("recentFoldersMenu");

function getRecentFolders() {
  try {
    return JSON.parse(localStorage.getItem("cs_recent_folders") || "[]");
  } catch (_) {
    return [];
  }
}

function saveRecentFolder(path) {
  const clean = path.trim();
  if (!clean) return;
  const list = [clean, ...getRecentFolders().filter((p) => p !== clean)].slice(0, 5);
  localStorage.setItem("cs_recent_folders", JSON.stringify(list));
  renderRecentFoldersMenu();
}

function renderRecentFoldersMenu() {
  if (!recentFoldersMenu) return;
  const list = getRecentFolders();
  if (!list.length) {
    recentFoldersMenu.innerHTML = `<div class="recent-folder-empty">No recent folders yet.</div>`;
    return;
  }
  recentFoldersMenu.innerHTML = list
    .map((p) => `<button type="button" class="recent-folder-item" title="${p}">${p}</button>`)
    .join("");
  recentFoldersMenu.querySelectorAll(".recent-folder-item").forEach((btn, idx) => {
    btn.addEventListener("click", () => {
      els.folderInput.value = list[idx];
      recentFoldersMenu.classList.add("hidden");
    });
  });
}

if (recentFoldersBtn && recentFoldersMenu) {
  recentFoldersBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    renderRecentFoldersMenu();
    recentFoldersMenu.classList.toggle("hidden");
  });
  document.addEventListener("click", (e) => {
    if (!recentFoldersMenu.contains(e.target) && e.target !== recentFoldersBtn) {
      recentFoldersMenu.classList.add("hidden");
    }
  });
}

const initialRecent = getRecentFolders();
if (initialRecent.length && !els.folderInput.value) {
  els.folderInput.value = initialRecent[0];
}
renderRecentFoldersMenu();

// Right Panel Tab Switcher ("Episodes & Cues" | "Censor & AI")
document.querySelectorAll(".right-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".right-tab").forEach((t) => {
      t.classList.remove("active");
      t.setAttribute("aria-selected", "false");
    });
    tab.classList.add("active");
    tab.setAttribute("aria-selected", "true");
    const target = tab.dataset.rtab;
    document.getElementById("rtab-cues")?.classList.toggle("hidden", target !== "cues");
    document.getElementById("rtab-controls")?.classList.toggle("hidden", target !== "controls");
  });
});

// Left Icon Rail Shortcuts + Active State + Running Orange Border Highlight
let focusTimer = null;
function activateRailButton(btn, targetEl) {
  document.querySelectorAll(".rail-btn").forEach((b) => b.classList.remove("active"));
  btn?.classList.add("active");
  document.querySelectorAll(".section-focused").forEach((el) => el.classList.remove("section-focused"));
  if (targetEl) {
    targetEl.classList.add("section-focused");
    if (focusTimer) clearTimeout(focusTimer);
    focusTimer = setTimeout(() => targetEl.classList.remove("section-focused"), 3200);
  }
}

document.getElementById("railStudioBtn")?.addEventListener("click", (e) => {
  const playerWrap = document.querySelector(".player-wrap");
  activateRailButton(e.currentTarget, playerWrap);
  document.querySelector(".studio-scroll")?.scrollTo({ top: 0, behavior: "smooth" });
});
document.getElementById("railTableBtn")?.addEventListener("click", (e) => {
  const auditSec = document.getElementById("auditSection");
  activateRailButton(e.currentTarget, auditSec);
  auditSec?.scrollIntoView({ behavior: "smooth" });
});
document.getElementById("railGuideBtn")?.addEventListener("click", (e) => {
  activateRailButton(e.currentTarget, null);
  document.getElementById("manualTrimGuideBtn")?.click();
});
document.getElementById("railSettingsBtn")?.addEventListener("click", (e) => {
  activateRailButton(e.currentTarget, null);
  openSettingsModal();
});

// Expand / Collapse Profanity Audit Table (shifts scroll from table to page)
document.getElementById("expandTableBtn")?.addEventListener("click", (e) => {
  const btn = e.currentTarget;
  const studioScroll = document.querySelector(".studio-scroll");
  if (!studioScroll) return;
  const expanded = studioScroll.classList.toggle("table-expanded");
  btn.classList.toggle("active", expanded);
  btn.setAttribute("aria-expanded", expanded ? "true" : "false");
  btn.textContent = expanded ? "⤡ Collapse" : "⤢ Expand";
  btn.setAttribute(
    "data-tip",
    expanded
      ? "Collapse table back to compact view with inner scrollbar"
      : "Expand table to full length and scroll the page"
  );
  if (!expanded) {
    studioScroll.scrollTo({ top: 0, behavior: "smooth" });
  }
});

// YouTube URL Import & 3-Tier Smart Detection Flow
const youtubeModal = document.getElementById("youtubeModal");
const ytUrlInput = document.getElementById("ytUrlInput");
const ytProbeBtn = document.getElementById("ytProbeBtn");
const ytErrorBox = document.getElementById("ytErrorBox");
const ytConfigSection = document.getElementById("ytConfigSection");
const ytProgressSection = document.getElementById("ytProgressSection");
const ytQualitySelect = document.getElementById("ytQualitySelect");
const ytDownloadBtn = document.getElementById("ytDownloadBtn");
const ytCancelBtn = document.getElementById("ytCancelBtn");
const ytCloseBtn = document.getElementById("ytCloseBtn");

let ytProbeData = null;
let selectedYtTier = "tier1_manual";
let activeYtJobId = null;
let activeYtPoll = null;

function formatDurationSec(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`
    : `${m}:${String(r).padStart(2, "0")}`;
}

function updateYtTierUI() {
  document.querySelectorAll(".yt-tier-card").forEach((card) => {
    const isSel = card.dataset.ytTier === selectedYtTier;
    card.classList.toggle("active", isSel);
  });
  document.querySelectorAll(".yt-tier-badge").forEach((b) => {
    b.classList.toggle("visible", ytProbeData && b.dataset.recFor === ytProbeData.recommended_tier);
  });
}

document.querySelectorAll(".yt-tier-card").forEach((card) => {
  card.addEventListener("click", () => {
    selectedYtTier = card.dataset.ytTier || "tier1_manual";
    updateYtTierUI();
  });
});

document.getElementById("youtubeBtn")?.addEventListener("click", () => {
  const openYt = () => {
    ytErrorBox?.classList.add("hidden");
    ytConfigSection?.classList.add("hidden");
    ytProgressSection?.classList.add("hidden");
    ytDownloadBtn?.classList.add("hidden");
    ytCancelBtn?.classList.add("hidden");
    ytCloseBtn?.classList.remove("hidden");
    ytProbeData = null;
    youtubeModal?.classList.remove("hidden");
    ytUrlInput?.focus();
  };
  if (state.isDirty) {
    confirmLeaveIfDirty("importing a new YouTube video", openYt);
  } else {
    openYt();
  }
});

ytCloseBtn?.addEventListener("click", () => {
  if (activeYtPoll) clearInterval(activeYtPoll);
  youtubeModal?.classList.add("hidden");
});

youtubeModal?.addEventListener("click", (e) => {
  if (e.target === youtubeModal && !activeYtJobId) {
    youtubeModal.classList.add("hidden");
  }
});

ytProbeBtn?.addEventListener("click", async () => {
  const url = ytUrlInput?.value.trim() || "";
  ytErrorBox?.classList.add("hidden");
  ytConfigSection?.classList.add("hidden");
  ytDownloadBtn?.classList.add("hidden");
  if (!url) {
    if (ytErrorBox) {
      ytErrorBox.textContent = "Please paste a YouTube video URL first.";
      ytErrorBox.classList.remove("hidden");
    }
    return;
  }

  ytProbeBtn.disabled = true;
  ytProbeBtn.textContent = "Checking...";
  try {
    const res = await fetch("/api/youtube/probe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to inspect YouTube URL.");

    ytProbeData = data;
    document.getElementById("ytTitleText").textContent = data.title;
    document.getElementById("ytMetaSub").textContent = `${data.uploader || "YouTube"} · ${formatDurationSec(data.duration_sec)}`;

    if (ytQualitySelect) {
      ytQualitySelect.innerHTML = (data.qualities || [720, 480, 360])
        .map((q) => `<option value="${q}" ${q === data.default_quality ? "selected" : ""}>${q}p (.mkv)</option>`)
        .join("");
    }

    selectedYtTier = data.recommended_tier || "tier1_manual";
    const reasonEl = document.getElementById("ytTierReasonBox");
    if (reasonEl) {
      reasonEl.textContent = `Suggested: ${data.tier_reason}`;
    }
    updateYtTierUI();
    ytConfigSection?.classList.remove("hidden");
    ytDownloadBtn?.classList.remove("hidden");
  } catch (err) {
    if (ytErrorBox) {
      ytErrorBox.textContent = err.message || "Could not check YouTube URL.";
      ytErrorBox.classList.remove("hidden");
    }
  } finally {
    ytProbeBtn.disabled = false;
    ytProbeBtn.textContent = "Check Video";
  }
});

ytCancelBtn?.addEventListener("click", async () => {
  if (!activeYtJobId) return;
  ytCancelBtn.disabled = true;
  ytCancelBtn.textContent = "Cancelling...";
  try {
    await fetch(`/api/youtube/download/${activeYtJobId}/cancel`, { method: "POST" });
  } catch (_) {}
});

ytDownloadBtn?.addEventListener("click", async () => {
  if (!ytProbeData) return;
  ytErrorBox?.classList.add("hidden");
  ytDownloadBtn.classList.add("hidden");
  ytCloseBtn?.classList.add("hidden");
  ytCancelBtn?.classList.remove("hidden");
  ytCancelBtn.disabled = false;
  ytCancelBtn.textContent = "Cancel Download";
  ytProgressSection?.classList.remove("hidden");
  document.getElementById("ytProgressBar").style.width = "0%";
  document.getElementById("ytProgressPct").textContent = "0%";
  document.getElementById("ytProgressText").textContent = "Starting yt-dlp...";

  try {
    const res = await fetch("/api/youtube/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: ytUrlInput.value.trim(),
        title: ytProbeData.title,
        video_id: ytProbeData.id,
        max_height: Number(ytQualitySelect?.value || 1080),
        tier: selectedYtTier,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to start download.");

    activeYtJobId = data.job_id;
    if (activeYtPoll) clearInterval(activeYtPoll);
    activeYtPoll = setInterval(async () => {
      const sRes = await fetch(`/api/youtube/download/${activeYtJobId}`);
      const job = await sRes.json();
      document.getElementById("ytProgressBar").style.width = `${job.progress}%`;
      document.getElementById("ytProgressPct").textContent = `${job.progress}%`;
      document.getElementById("ytProgressText").textContent = job.message || "Downloading...";

      if (job.status === "done") {
        clearInterval(activeYtPoll);
        activeYtJobId = null;
        youtubeModal?.classList.add("hidden");
        els.folderInput.value = job.folder;
        const ignoreSubsEl = document.getElementById("ignoreSubsCheck");
        if (ignoreSubsEl) ignoreSubsEl.checked = selectedYtTier === "tier3_ai";
        skipScanDirtyGuard = true;
        els.scanBtn.click();
      } else if (job.status === "cancelled" || job.status === "error") {
        clearInterval(activeYtPoll);
        activeYtJobId = null;
        ytCancelBtn?.classList.add("hidden");
        ytCloseBtn?.classList.remove("hidden");
        ytDownloadBtn?.classList.remove("hidden");
        if (ytErrorBox) {
          ytErrorBox.textContent =
            job.status === "cancelled" ? "Download cancelled." : `Error: ${job.error}`;
          ytErrorBox.classList.remove("hidden");
        }
      }
    }, 800);
  } catch (err) {
    activeYtJobId = null;
    ytCancelBtn?.classList.add("hidden");
    ytCloseBtn?.classList.remove("hidden");
    ytDownloadBtn?.classList.remove("hidden");
    if (ytErrorBox) {
      ytErrorBox.textContent = err.message;
      ytErrorBox.classList.remove("hidden");
    }
  }
});

// =========================================================================
// Expandable Left Sidebar, Home, Previous Projects, Per-Project Undo/Redo & Unsaved Guard
// =========================================================================
const leftSidebar = document.getElementById("leftSidebar");
const railToggleBtn = document.getElementById("railToggleBtn");
const railHomeBtn = document.getElementById("railHomeBtn");
const projectHistoryList = document.getElementById("projectHistoryList");
const projectCountBadge = document.getElementById("projectCountBadge");
const undoBtn = document.getElementById("undoBtn");
const redoBtn = document.getElementById("redoBtn");
const saveProjectBtn = document.getElementById("saveProjectBtn");
const unsavedModal = document.getElementById("unsavedModal");
const unsavedModalDesc = document.getElementById("unsavedModalDesc");

const SIDEBAR_EXPANDED_KEY = "cs_sidebar_expanded";
const MAX_UNDO_STEPS = 50;
const projectHistories = {}; // projectId -> { undoStack: [], redoStack: [] }
let pendingLeaveAction = null;

function getActiveHistory() {
  const key = state.activeProjectId || "__scratch__";
  if (!projectHistories[key]) {
    projectHistories[key] = { undoStack: [], redoStack: [] };
  }
  return projectHistories[key];
}

function captureSnapshot() {
  return {
    default_mode: els.globalModeSelect.value,
    matches: state.matches.map((m) => ({
      id: m.id,
      selected: m.selected,
      start_ms: m.start_ms,
      end_ms: m.end_ms,
      timestamp: m.timestamp,
      censor_mode: m.censor_mode,
      ai_refined: m.ai_refined,
      ai_skipped_reason: m.ai_skipped_reason,
    })),
  };
}

function applySnapshot(snap) {
  if (!snap) return;
  if (snap.default_mode) {
    els.globalModeSelect.value = snap.default_mode;
    prevGlobalMode = snap.default_mode;
  }
  const byId = new Map(snap.matches.map((x) => [x.id, x]));
  state.matches.forEach((m) => {
    const s = byId.get(m.id);
    if (s) {
      m.selected = s.selected;
      m.start_ms = s.start_ms;
      m.end_ms = s.end_ms;
      m.timestamp = s.timestamp;
      m.censor_mode = s.censor_mode;
      m.ai_refined = s.ai_refined;
      m.ai_skipped_reason = s.ai_skipped_reason;
    }
  });
  renderTable();
  renderTimeline();
  renderQuickCueList();
  updateHistoryButtons();
}

function updateHistoryButtons() {
  const hist = getActiveHistory();
  if (undoBtn) undoBtn.disabled = hist.undoStack.length === 0;
  if (redoBtn) redoBtn.disabled = hist.redoStack.length === 0;
  if (saveProjectBtn) {
    saveProjectBtn.disabled = state.episodes.length === 0;
    saveProjectBtn.classList.toggle("dirty", state.isDirty);
    saveProjectBtn.textContent = state.isDirty ? "Save*" : "Save";
  }
}

function pushUndoSnapshot() {
  if (!state.episodes.length) return;
  const hist = getActiveHistory();
  hist.undoStack.push(captureSnapshot());
  if (hist.undoStack.length > MAX_UNDO_STEPS) hist.undoStack.shift();
  hist.redoStack = [];
  state.isDirty = true;
  updateHistoryButtons();
}

function performUndo() {
  const hist = getActiveHistory();
  if (!hist.undoStack.length) return;
  hist.redoStack.push(captureSnapshot());
  const prev = hist.undoStack.pop();
  state.isDirty = true;
  applySnapshot(prev);
}

function performRedo() {
  const hist = getActiveHistory();
  if (!hist.redoStack.length) return;
  hist.undoStack.push(captureSnapshot());
  const next = hist.redoStack.pop();
  state.isDirty = true;
  applySnapshot(next);
}

undoBtn?.addEventListener("click", performUndo);
redoBtn?.addEventListener("click", performRedo);

document.addEventListener("keydown", (e) => {
  const tag = (e.target?.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return;
  if ((e.ctrlKey || e.metaKey) && !e.altKey) {
    if (e.key.toLowerCase() === "z" && !e.shiftKey) {
      e.preventDefault();
      performUndo();
    } else if (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey)) {
      e.preventDefault();
      performRedo();
    } else if (e.key.toLowerCase() === "s") {
      e.preventDefault();
      if (!saveProjectBtn?.disabled) saveCurrentProject(false);
    }
  }
});

async function saveCurrentProject(silent = false) {
  if (!state.episodes.length) return null;
  try {
    const res = await fetch("/api/projects/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.activeProjectId,
        active_episode_id: state.activeEpisodeId,
        default_mode: els.globalModeSelect.value,
        matches: state.matches.map((m) => ({
          id: m.id,
          selected: m.selected,
          censor_mode: m.censor_mode,
          start_ms: m.start_ms,
          end_ms: m.end_ms,
        })),
      }),
    });
    if (!res.ok) {
      if (res.status === 404) {
        throw new Error("Backend server is running an older version. Close the old CMD window and restart start.bat.");
      }
      let errMsg = `Failed to save project (HTTP ${res.status}).`;
      try {
        const errData = await res.json();
        if (errData?.detail) errMsg = errData.detail;
      } catch (_) {}
      throw new Error(errMsg);
    }
    const data = await res.json();
    const prevKey = state.activeProjectId || "__scratch__";
    state.activeProjectId = data.project.id;
    if (prevKey !== state.activeProjectId && projectHistories[prevKey]) {
      projectHistories[state.activeProjectId] = projectHistories[prevKey];
      delete projectHistories[prevKey];
    }
    state.isDirty = false;
    updateHistoryButtons();
    await loadProjectHistory();
    return data.project;
  } catch (err) {
    if (!silent) showNotice("Save Error", err.message, true);
    return null;
  }
}

saveProjectBtn?.addEventListener("click", () => saveCurrentProject(false));

function renderProjectHistory() {
  if (!projectHistoryList) return;
  if (projectCountBadge) projectCountBadge.textContent = String(state.projects.length);
  if (!state.projects.length) {
    projectHistoryList.innerHTML = `<div class="rail-projects-empty">No saved projects yet.</div>`;
    return;
  }
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  projectHistoryList.innerHTML = state.projects
    .map((p) => {
      const tag = p.source_type === "youtube" ? "YT" : "Local";
      const activeCls = p.id === state.activeProjectId ? "active" : "";
      return `
      <div class="project-item ${activeCls}" data-pid="${esc(p.id)}" title="${esc(p.folder)}">
        <div class="project-item-main">
          <div class="project-item-name">${esc(p.name)}</div>
          <div class="project-item-meta">${tag} · ${p.episode_count} files · ${p.match_count} flags</div>
        </div>
        <button type="button" class="project-del-btn" data-del-pid="${esc(p.id)}" title="Delete project">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>
        </button>
      </div>`;
    })
    .join("");

  projectHistoryList.querySelectorAll(".project-item").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.closest(".project-del-btn")) return;
      const pid = row.dataset.pid;
      if (!pid || pid === state.activeProjectId) return;
      const openFn = () => openProjectById(pid);
      if (state.isDirty) confirmLeaveIfDirty("switching projects", openFn);
      else openFn();
    });
  });

  projectHistoryList.querySelectorAll(".project-del-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const pid = btn.dataset.delPid;
      if (pid) deleteProjectById(pid);
    });
  });
}

async function loadProjectHistory() {
  try {
    const res = await fetch("/api/projects");
    if (!res.ok) return;
    const data = await res.json();
    state.projects = data.projects || [];
    renderProjectHistory();
  } catch (_) {}
}

async function openProjectById(projectId) {
  try {
    const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/open`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not open project.");

    state.episodes = data.episodes || [];
    state.matches = data.matches || [];
    state.subtitles = {};
    state.currentFlagIdx = -1;
    state.scanVersion += 1;
    state.activeProjectId = data.project.id;
    state.activeEpisodeId = data.active_episode_id || state.episodes[0]?.id || null;
    state.isDirty = false;

    if (data.folder) els.folderInput.value = data.folder;
    if (data.default_mode) {
      els.globalModeSelect.value = data.default_mode;
      prevGlobalMode = data.default_mode;
    }

    els.videoPlayer.pause();
    els.videoPlayer.removeAttribute("src");
    els.videoPlayer.load();

    renderEpisodes();
    renderTable();
    if (state.activeEpisodeId) selectEpisode(state.activeEpisodeId);

    els.exportBtn.disabled = state.episodes.length === 0;
    els.exportCsvBtn.disabled = state.matches.length === 0;
    els.aiAlignBtn.disabled = state.matches.length === 0;
    renderProjectHistory();
    updateHistoryButtons();
    activateRailButton(document.getElementById("railStudioBtn"), null);
  } catch (err) {
    showNotice("Open Project Error", err.message, true);
  }
}

const deleteProjectModal = document.getElementById("deleteProjectModal");
const deleteProjectDesc = document.getElementById("deleteProjectDesc");
const deleteMediaWrap = document.getElementById("deleteMediaWrap");
const deleteMediaCheck = document.getElementById("deleteMediaCheck");
let pendingDeleteProjectId = null;

function deleteProjectById(projectId) {
  const proj = state.projects.find((p) => p.id === projectId);
  if (!proj) return;
  pendingDeleteProjectId = projectId;
  if (deleteProjectDesc) {
    deleteProjectDesc.textContent = `Are you sure you want to remove "${proj.name}" from Previous Projects?`;
  }
  if (deleteMediaCheck) deleteMediaCheck.checked = false;
  deleteMediaWrap?.classList.toggle("hidden", proj.source_type !== "youtube");
  deleteProjectModal?.classList.remove("hidden");
}

document.getElementById("deleteCancelBtn")?.addEventListener("click", () => {
  pendingDeleteProjectId = null;
  deleteProjectModal?.classList.add("hidden");
});

deleteProjectModal?.addEventListener("click", (e) => {
  if (e.target === deleteProjectModal) {
    pendingDeleteProjectId = null;
    deleteProjectModal.classList.add("hidden");
  }
});

document.getElementById("deleteConfirmBtn")?.addEventListener("click", async () => {
  const projectId = pendingDeleteProjectId;
  if (!projectId) return;
  const deleteMedia = Boolean(deleteMediaCheck?.checked);
  pendingDeleteProjectId = null;
  deleteProjectModal?.classList.add("hidden");
  try {
    const res = await fetch(
      `/api/projects/${encodeURIComponent(projectId)}?delete_media=${deleteMedia ? "true" : "false"}`,
      { method: "DELETE" }
    );
    if (!res.ok) throw new Error("Failed to delete project.");
    delete projectHistories[projectId];
    if (state.activeProjectId === projectId) {
      state.activeProjectId = null;
      state.isDirty = false;
      updateHistoryButtons();
    }
    await loadProjectHistory();
  } catch (err) {
    showNotice("Delete Error", err.message, true);
  }
});

async function resetToHomeWorkspace(resetBackend = true) {
  if (resetBackend) {
    try {
      await fetch("/api/session/reset", { method: "POST" });
    } catch (_) {}
  }
  state.episodes = [];
  state.matches = [];
  state.subtitles = {};
  state.activeEpisodeId = null;
  state.activeProjectId = null;
  state.currentFlagIdx = -1;
  state.streamOffsetSec = 0;
  state.isDirty = false;
  state.scanVersion += 1;

  els.videoPlayer.pause();
  els.videoPlayer.removeAttribute("src");
  els.videoPlayer.load();
  els.playerPlaceholder.classList.remove("hidden");
  els.subtitleOverlay.innerHTML = "";
  els.clipTimeLabel.textContent = "0:00 / 0:00";
  els.timelineEpLabel.textContent = "No active episode selected";
  const tcEl = document.getElementById("timecodeDisplay");
  if (tcEl) tcEl.textContent = "00:00:00";
  els.timelineMarkers.innerHTML = "";
  els.timelinePlayhead.style.left = "0%";
  els.prevFlagBtn.disabled = true;
  els.replayFlagBtn.disabled = true;
  els.nextFlagBtn.disabled = true;
  els.exportBtn.disabled = true;
  els.exportCsvBtn.disabled = true;
  els.aiAlignBtn.disabled = true;
  els.searchInput.value = "";
  if (aiProgressWrap) aiProgressWrap.classList.add("hidden");
  const skipEl = document.getElementById("aiSkipSummary");
  if (skipEl) {
    skipEl.classList.add("hidden");
    skipEl.textContent = "";
  }
  if (aiDiagnoseBtn) aiDiagnoseBtn.classList.add("hidden");
  const headingEl = document.getElementById("mediaSectionHeading");
  if (headingEl) headingEl.textContent = "EPISODES";

  renderEpisodes();
  renderQuickCueList();
  renderTable();
  renderProjectHistory();
  updateHistoryButtons();
}

railHomeBtn?.addEventListener("click", (e) => {
  const btn = e.currentTarget;
  const goHome = async () => {
    await resetToHomeWorkspace();
    activateRailButton(btn, null);
    document.querySelector(".studio-scroll")?.scrollTo({ top: 0, behavior: "smooth" });
  };
  if (state.isDirty) confirmLeaveIfDirty("returning Home", goHome);
  else goHome();
});

function setSidebarExpanded(expanded) {
  leftSidebar?.classList.toggle("expanded", expanded);
  railToggleBtn?.setAttribute("aria-expanded", expanded ? "true" : "false");
  try {
    localStorage.setItem(SIDEBAR_EXPANDED_KEY, expanded ? "1" : "0");
  } catch (_) {}
}

railToggleBtn?.addEventListener("click", () => {
  const next = !leftSidebar?.classList.contains("expanded");
  setSidebarExpanded(next);
});

if (localStorage.getItem(SIDEBAR_EXPANDED_KEY) === "1") {
  setSidebarExpanded(true);
}

function confirmLeaveIfDirty(actionLabel, onProceed) {
  pendingLeaveAction = onProceed;
  if (unsavedModalDesc) {
    unsavedModalDesc.textContent = `You have unsaved edits in the current project. Save before ${actionLabel}?`;
  }
  unsavedModal?.classList.remove("hidden");
}

document.getElementById("unsavedCancelBtn")?.addEventListener("click", () => {
  pendingLeaveAction = null;
  unsavedModal?.classList.add("hidden");
});

document.getElementById("unsavedDiscardBtn")?.addEventListener("click", () => {
  const fn = pendingLeaveAction;
  pendingLeaveAction = null;
  state.isDirty = false;
  unsavedModal?.classList.add("hidden");
  updateHistoryButtons();
  if (fn) fn();
});

document.getElementById("unsavedSaveBtn")?.addEventListener("click", async () => {
  const fn = pendingLeaveAction;
  pendingLeaveAction = null;
  await saveCurrentProject(false);
  unsavedModal?.classList.add("hidden");
  if (fn) fn();
});

window.addEventListener("beforeunload", (e) => {
  if (state.isDirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});

async function syncSettingsBackup() {
  try {
    const snap = captureSettingsSnapshot();
    await fetch("/api/user-settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(snap),
    });
  } catch (_) {}
}

async function restoreSettingsFromBackupIfNeeded() {
  if (localStorage.getItem("cs_groq_key") || localStorage.getItem("cs_ai_engine")) return;
  try {
    const res = await fetch("/api/user-settings");
    if (!res.ok) return;
    const data = await res.json();
    const s = data?.settings;
    if (s && typeof s === "object" && Object.keys(s).length) {
      applySettingsSnapshot(s);
      persistAllSettings();
    }
  } catch (_) {}
}

restoreSavedSettings();
restoreSettingsFromBackupIfNeeded();
loadSounds();
loadProjectHistory();
updateHistoryButtons();

// Check for Updates (Rocket Button in Sidebar Footer)
const updateModal = document.getElementById("updateModal");
const updateStatusMsg = document.getElementById("updateStatusMsg");
const updateCurVer = document.getElementById("updateCurVer");
const updateLatestVer = document.getElementById("updateLatestVer");
const updateNotesBox = document.getElementById("updateNotesBox");
const updateErrorBox = document.getElementById("updateErrorBox");
const applyUpdateBtn = document.getElementById("applyUpdateBtn");
const updateDot = document.getElementById("updateDot");

async function checkForUpdates(silent = false) {
  if (!silent) {
    if (updateStatusMsg) updateStatusMsg.textContent = "Checking GitHub for a newer release...";
    if (updateCurVer) updateCurVer.textContent = "—";
    if (updateLatestVer) updateLatestVer.textContent = "—";
    updateNotesBox?.classList.add("hidden");
    updateErrorBox?.classList.add("hidden");
    applyUpdateBtn?.classList.add("hidden");
  }
  try {
    const res = await fetch("/api/check-update");
    const data = await res.json();
    if (updateDot) updateDot.classList.toggle("hidden", !data.update_available);
    if (silent) return data;

    if (updateCurVer) updateCurVer.textContent = `v${data.current_version}`;
    if (updateLatestVer) updateLatestVer.textContent = `v${data.latest_version}`;
    if (data.error && updateErrorBox) {
      updateErrorBox.textContent = data.error;
      updateErrorBox.classList.remove("hidden");
    }
    if (data.notes && updateNotesBox) {
      updateNotesBox.textContent = data.notes;
      updateNotesBox.classList.remove("hidden");
    }
    if (data.update_available) {
      if (updateStatusMsg) updateStatusMsg.textContent = "A new version of Censor Studio is ready to install.";
      applyUpdateBtn?.classList.remove("hidden");
    } else if (!data.error) {
      if (updateStatusMsg) updateStatusMsg.textContent = "You are already on the latest version.";
    }
    return data;
  } catch (err) {
    if (!silent && updateErrorBox) {
      updateErrorBox.textContent = err.message || "Update check failed.";
      updateErrorBox.classList.remove("hidden");
    }
    return null;
  }
}

document.getElementById("railUpdateBtn")?.addEventListener("click", () => {
  updateModal?.classList.remove("hidden");
  checkForUpdates(false);
});

document.getElementById("updateCloseBtn")?.addEventListener("click", () => {
  updateModal?.classList.add("hidden");
});

updateModal?.addEventListener("click", (e) => {
  if (e.target === updateModal) updateModal.classList.add("hidden");
});

applyUpdateBtn?.addEventListener("click", () => {
  const runUpdate = async () => {
    applyUpdateBtn.disabled = true;
    applyUpdateBtn.textContent = "Downloading & Applying...";
    if (updateStatusMsg) updateStatusMsg.textContent = "Backing up settings and downloading update from GitHub...";
    updateErrorBox?.classList.add("hidden");
    await syncSettingsBackup();
    try {
      const res = await fetch("/api/apply-update", { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Update failed.");
      if (data.status === "restarting") {
        if (updateStatusMsg) updateStatusMsg.textContent = "Restarting Censor Studio with the new version...";
        const pollRestart = setInterval(async () => {
          try {
            const ping = await fetch("/api/sounds");
            if (ping.ok) {
              clearInterval(pollRestart);
              location.reload();
            }
          } catch (_) {}
        }, 1200);
      } else {
        if (updateStatusMsg) updateStatusMsg.textContent = "Update installed! Reloading...";
        setTimeout(() => location.reload(), 800);
      }
    } catch (err) {
      applyUpdateBtn.disabled = false;
      applyUpdateBtn.textContent = "Update & Restart";
      if (updateErrorBox) {
        updateErrorBox.textContent = err.message;
        updateErrorBox.classList.remove("hidden");
      }
    }
  };

  if (state.isDirty) {
    updateModal?.classList.add("hidden");
    confirmLeaveIfDirty("updating Censor Studio", () => {
      updateModal?.classList.remove("hidden");
      runUpdate();
    });
  } else {
    runUpdate();
  }
});

checkForUpdates(true);

