"""Unit tests for Censor Studio scanner and exporter."""

from pathlib import Path
from backend.exporter import list_sounds
from backend.scanner import build_clean_srt, parse_subtitle_file, scan_cues


def test_scan_and_clean_srt(tmp_path: Path):
    srt = tmp_path / "sample.srt"
    srt.write_text(
        "1\n00:00:01,000 --> 00:00:03,500\nWhat the hell are you doing, idiot?\n\n"
        "2\n00:00:04,000 --> 00:00:06,000\nThrow out all of this trash.\n",
        encoding="utf-8",
    )
    cues = parse_subtitle_file(srt)
    assert len(cues) == 2

    matches = scan_cues(cues, episode_id="ep_1", episode_label="Ep 1")
    words = [m["word"].lower() for m in matches]
    assert "what the hell" in words
    assert "idiot" in words
    # False positive guard: literal trash should not be flagged
    assert len(matches) == 2

    clean_replaced = build_clean_srt(cues, matches, mode="replace")
    assert "silly" in clean_replaced
    assert "idiot" not in clean_replaced.lower()


def test_consecutive_cuss_words_merged(tmp_path: Path):
    srt = tmp_path / "consecutive.srt"
    srt.write_text(
        "1\n00:00:10,000 --> 00:00:13,000\nYou pagal saala!\n",
        encoding="utf-8",
    )
    cues = parse_subtitle_file(srt)
    matches = scan_cues(cues, episode_id="ep_1", episode_label="Ep 1", custom_words=["pagal"])
    assert len(matches) == 1
    assert matches[0]["word"] == "pagal saala"
    assert matches[0]["severity"] == "moderate"


def test_builtin_sounds_generated():
    sounds = list_sounds()
    ids = {s["id"] for s in sounds}
    assert "mute" in ids
    assert "bleep" in ids
    assert "ambient:nature.wav" in ids
    assert "ambient:village.wav" in ids
    assert "ambient:cafe.wav" in ids
    assert "ambient:wind.wav" in ids


def test_export_scopes(tmp_path: Path, monkeypatch):
    import time
    from backend import main

    video = tmp_path / "ep1.mkv"
    video.write_bytes(b"fake-video")
    srt = tmp_path / "ep1.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nYou idiot!\n", encoding="utf-8")
    cues = parse_subtitle_file(srt)
    matches = scan_cues(cues, episode_id="ep_1", episode_label="Ep 1")

    monkeypatch.setitem(main.SESSION, "folder", str(tmp_path))
    monkeypatch.setitem(
        main.SESSION,
        "episodes",
        {"ep_1": {"id": "ep_1", "filename": "ep1.mkv", "video_path": str(video), "duration_ms": 5000, "cues": cues}},
    )
    monkeypatch.setitem(main.SESSION, "matches", matches)

    def _fake_video(vpath, ep_matches, out_path, **kwargs):
        out_path.write_bytes(b"clean-video")
        return out_path

    def _fake_audio(vpath, ep_matches, out_path, **kwargs):
        out_path.write_bytes(b"clean-audio")
        return out_path

    monkeypatch.setattr(main, "export_censored_video", _fake_video)
    monkeypatch.setattr(main, "export_censored_audio", _fake_audio)

    def _run_scope(scope: str) -> list[str]:
        out_dir = tmp_path / f"out_{scope}"
        res = main.api_export(main.ExportRequest(episode_ids=["ep_1"], export_scope=scope, output_dir=str(out_dir)))
        job = main.EXPORT_JOBS[res["job_id"]]
        for _ in range(50):
            if job["status"] != "running":
                break
            time.sleep(0.02)
        assert job["status"] == "done"
        return [Path(p).name for p in job["exported_files"]]

    assert _run_scope("srt_only") == ["ep1_CLEAN.srt"]
    assert _run_scope("video_only") == ["ep1_CLEAN.mkv"]
    assert _run_scope("audio_only") == ["ep1_CLEAN.m4a"]
    assert _run_scope("all") == ["ep1_CLEAN.mkv", "ep1_CLEAN.srt"]


def test_youtube_vtt_clean_and_masked_marker(tmp_path: Path):
    from backend.youtube_dl import clean_youtube_vtt, recommend_tier

    vtt = tmp_path / "yt.vtt"
    vtt.write_text(
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:03.000\n"
        "What<00:00:01.500><c> the</c> [ __ ] is going on\n\n"
        "00:00:02.900 --> 00:00:05.000\n"
        "What the [ __ ] is going on\n"
        "Please calm down\n",
        encoding="utf-8",
    )
    out_srt = clean_youtube_vtt(vtt)
    cues = parse_subtitle_file(out_srt)
    assert len(cues) == 2
    assert cues[0].text == "What the [ __ ] is going on"
    assert cues[1].text == "Please calm down"

    matches = scan_cues(cues, episode_id="ep_1", episode_label="Ep 1")
    assert len(matches) == 1
    assert matches[0]["word"] == "[ __ ]"
    assert matches[0]["hindi"] == "auto-censored"

    assert recommend_tier(True, True)[0] == "tier1_manual"
    assert recommend_tier(False, True)[0] == "tier2_auto"
    assert recommend_tier(False, False)[0] == "tier3_ai"


def test_derive_media_label():
    from backend.main import derive_media_label

    assert derive_media_label("Panchayat S05E05 Hindi 1080p AMZN WEB-DL.mkv", 1) == ("Ep 5", True)
    assert derive_media_label("Show.1x04.mp4", 1) == ("Ep 4", True)
    assert derive_media_label("Episode_12_Final.mkv", 1) == ("Ep 12", True)
    assert derive_media_label("Inception.2010.1080p.BluRay.x264.mkv", 1) == ("Inception 2010", False)
    assert derive_media_label("Funny Podcast Clip [dQw4w9WgXcQ].mkv", 1) == ("Funny Podcast Clip", False)


def test_project_save_list_open_delete(tmp_path: Path, monkeypatch):
    from backend import main

    proj_dir = tmp_path / "projects"
    monkeypatch.setattr(main, "PROJECTS_DIR", proj_dir)

    srt = tmp_path / "sample.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nYou idiot!\n", encoding="utf-8")
    cues = parse_subtitle_file(srt)
    matches = scan_cues(cues, episode_id="ep_1", episode_label="Sample")

    monkeypatch.setitem(main.SESSION, "folder", str(tmp_path))
    monkeypatch.setitem(
        main.SESSION,
        "episodes",
        {"ep_1": {"id": "ep_1", "label": "Sample", "is_episode": False, "filename": "sample.srt", "video_path": None, "duration_ms": 2000, "cues": cues}},
    )
    monkeypatch.setitem(main.SESSION, "matches", matches)

    saved = main.api_save_project(main.SaveProjectRequest(name="My Test Project", active_episode_id="ep_1"))
    pid = saved["project"]["id"]
    assert saved["project"]["name"] == "My Test Project"
    assert len(main.api_list_projects()["projects"]) == 1

    main.api_reset_session()
    assert main.SESSION["episodes"] == {}

    opened = main.api_open_project(pid)
    assert opened["project"]["id"] == pid
    assert len(main.SESSION["episodes"]) == 1
    assert len(main.SESSION["matches"]) == 1

    deleted = main.api_delete_project(pid)
    assert deleted["deleted"] == pid
    assert main.api_list_projects()["projects"] == []


def test_update_semver_and_user_data_persistence(tmp_path: Path, monkeypatch):
    from backend import main

    assert main._parse_semver("1.2.1") > main._parse_semver("1.2.0")
    assert main._parse_semver("1.10.0") > main._parse_semver("1.2.0")
    assert main._parse_semver("1.2.0") == main._parse_semver("1.2.0")

    legacy_proj = tmp_path / "legacy_projects"
    new_proj = tmp_path / "home_projects"
    legacy_proj.mkdir()
    (legacy_proj / "abc.json").write_text('{"id":"abc"}', encoding="utf-8")

    monkeypatch.setattr(main, "LEGACY_PROJECTS_DIR", legacy_proj)
    monkeypatch.setattr(main, "PROJECTS_DIR", new_proj)
    monkeypatch.setattr(main, "USER_SOUNDS_DIR", tmp_path / "home_sounds")
    monkeypatch.setattr(main, "USER_DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "SETTINGS_BACKUP_PATH", tmp_path / "settings.json")

    main.migrate_legacy_user_data()
    assert (new_proj / "abc.json").exists()
    assert not (legacy_proj / "abc.json").exists()

    # Deleting a migrated project must persist across restarts (not resurrect on re-migration)
    main.api_delete_project("abc")
    main.migrate_legacy_user_data()
    assert not (new_proj / "abc.json").exists()

    main.api_save_user_settings({"groqKey": "gsk_test_123", "rememberGroq": True, "aiEngine": "groq"})
    loaded = main.api_get_user_settings()
    assert loaded["settings"]["groqKey"] == "gsk_test_123"
    assert loaded["settings"]["rememberGroq"] is True
