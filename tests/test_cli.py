import json
import subprocess
import sys

import pytest
from conftest import RU, UK

from vocabulary_collector.cli.main import main

SECRET = "synthetic-secret-value"


@pytest.fixture
def run(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("VOCABULARY_DATA_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("VOCABULARY_LANGUAGE", "uk")

    def call(*arguments):
        main([str(argument) for argument in arguments])
        return capsys.readouterr().out
    return call


def test_offline_work_from_import_to_proposal(run, export, archive, tmp_path):
    assert "4 unique videos" in run("youtube", "inventory", "--from", export())
    assert "1 target" in run("youtube", "classify")
    assert "Recorded for 1" in run("youtube", "override", RU, "--classification", "mixed", "--processing", "fully_processed")
    assert "matches 1" in run("youtube", "exclude", "--field", "title", "--contains", "walk")
    output = run("youtube", "report", "--repository", archive)
    assert "inventory-uk.csv" in output
    output = run("archive", "export", "--repository", archive, "--dry-run")
    assert "new: sources/youtube/videos.json" in output and not (tmp_path / "private" / "exports").exists()
    assert "archive was not changed" in run("archive", "export", "--repository", archive)
    assert [path.name for path in archive.iterdir()] == ["SUMMARY.md"]


def test_offline_commands_need_no_optional_package(export, archive, tmp_path):
    """Run the commands in an interpreter where youtube3 and yt-dlp cannot be imported, nor a socket opened."""
    script = f"""
import sys
sys.modules.update(dict.fromkeys(("youtube3", "yt_dlp", "googleapiclient", "google")))
import socket
socket.socket.connect = None
from vocabulary_collector.cli.main import main
common = ["--data-dir", {str(tmp_path / "private")!r}, "--language", "uk"]
main(["youtube", "inventory", "--from", {str(export())!r}, *common])
main(["youtube", "report", "--repository", {str(archive)!r}, *common])
main(["youtube", "subtitles", "--dry-run", *common])
"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr


def test_the_subtitle_default_is_a_preview(run, export, fake_ytdlp, tmp_path):
    run("youtube", "inventory", "--from", export())
    output = run("youtube", "subtitles")
    assert UK in output and RU not in output and "nothing was requested" in output
    assert fake_ytdlp.options == [] and not (tmp_path / "private/youtube/state/subtitles.json").exists()


def test_a_blocked_run_exits_3(run, export, fake_ytdlp):
    run("youtube", "inventory", "--from", export())
    fake_ytdlp.answers[UK] = fake_ytdlp.utils.DownloadError("HTTP Error 429")
    with pytest.raises(SystemExit) as stop:
        run("youtube", "subtitles", "--discover")
    assert stop.value.code == 3


def test_errors_are_one_line(run, tmp_path):
    with pytest.raises(SystemExit) as stop:
        run("youtube", "inventory", "--from", tmp_path / "none.json")
    assert str(stop.value).startswith("Error: likes export")


def test_doctor_shows_no_credential(run, monkeypatch):
    pytest.importorskip("youtube3")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRETS", json.dumps({"installed": {
        "client_id": SECRET, "client_secret": SECRET, "auth_uri": "https://a", "token_uri": "https://t"}}))
    monkeypatch.setenv("YOUTUBE3_PROFILE_JSON", json.dumps({
        "channel": {"id": "UCx", "title": "Learner"},
        "credentials": {"refresh_token": SECRET, "client_id": SECRET, "client_secret": SECRET}}))
    run("youtube", "import-profile", "--profile", "learning")
    output = run("doctor", "--profile", "learning")
    assert SECRET not in output
    assert "value hidden" in output and "learning: Learner (UCx), ready" in output
    assert "live likes collection: ready" in output


def test_doctor_names_what_is_missing(run, monkeypatch):
    monkeypatch.delenv("VOCABULARY_LANGUAGE")
    output = run("doctor")
    assert "offline inventory: not ready: set the target language" in output
    assert "archive cross-referencing: not ready" in output
