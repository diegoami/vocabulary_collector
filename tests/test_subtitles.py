from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import EN, RU, UK

from vocabulary_collector.sources.youtube import subtitles
from vocabulary_collector.sources.youtube.subtitles import SubtitleRecord, SubtitleState, best_track, tracks_from_info

VTT = "WEBVTT\n\n00:00.000 --> 00:01.000\nЇжак\n"


def formats(*extensions, query=""):
    return [{"ext": ext, "url": f"https://example.com/t?fmt={ext}{query}"} for ext in extensions]


INFO = {"subtitles": {"uk": formats("vtt", "srv1"), "live_chat": formats("json")},
        "automatic_captions": {"uk-orig": formats("vtt"), "uk": formats("vtt"), "en": formats("vtt", query="&tlang=en")}}


@pytest.fixture
def run(space):
    """run(action, ids, ...) -> (result, the state as a new run reads it)."""
    path = space().subtitles_path

    def call(action, ids, *args, **kwargs):
        result = action(ids, SubtitleState.load(path), path, "uk", *args, sleep=lambda _: None, **kwargs)
        return result, SubtitleState.load(path)
    return call


def downloader(folder, results):
    calls = []

    def download(video_id, output, code, automatic, access):
        calls.append((video_id, code))
        result = results[video_id]
        if isinstance(result, BaseException):
            raise result
        path = None
        if result in ("saved", "saved.auto"):
            path = Path(folder) / f"{video_id}.{code}{'.auto' if result == 'saved.auto' else ''}.vtt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(VTT, encoding="utf-8")
        return SimpleNamespace(status=result.split(".")[0], path=path, blocked=result == "blocked")
    download.calls = calls
    return download


def test_tracks_are_told_apart():
    assert tracks_from_info(INFO) == [
        {"language": "uk", "origin": "manual", "formats": ["srv1", "vtt"]},
        {"language": "uk", "origin": "automatic", "formats": ["vtt"]},
        {"language": "en", "origin": "translated", "formats": ["vtt"]},
    ]


def test_the_best_track_is_human_then_automatic_and_never_translated():
    tracks = tracks_from_info(INFO)
    assert best_track(tracks, "uk")["origin"] == "manual"
    assert best_track(tracks[1:], "uk")["origin"] == "automatic"
    assert best_track(tracks, "en") is None
    assert best_track([{"language": "uk-UA", "origin": "manual", "formats": []}], "uk")["language"] == "uk-UA"


def test_discovery_records_tracks_and_outcomes(run, fake_ytdlp, tmp_path):
    error = fake_ytdlp.utils.DownloadError
    fake_ytdlp.answers.update({UK: INFO, EN: {"duration": 60}, RU: error("Private video. Sign in if you've been granted access")})
    result, state = run(subtitles.discover, [UK, EN, RU])
    assert result.processed == {UK: "available", EN: "unavailable", RU: "authentication_required"}
    assert state.get(UK, "uk").origin == "manual" and state.get(EN, "uk").tracks == []
    assert fake_ytdlp.options[0]["skip_download"] is True
    assert not list((tmp_path / "private").rglob("*.vtt"))


@pytest.mark.parametrize("message, status", [
    ("Video unavailable", "video_unavailable"), ("Join this channel: members-only content", "authentication_required"),
    ("HTTP Error 500: https://example.com/?signature=abc", "failed"), ("odd", "failed")])
def test_failures_are_told_apart_and_hold_no_url(run, fake_ytdlp, message, status):
    fake_ytdlp.answers[UK] = fake_ytdlp.utils.DownloadError(message)
    _, state = run(subtitles.discover, [UK])
    assert state.get(UK, "uk").status == status
    assert "signature" not in state.get(UK, "uk").reason


@pytest.mark.parametrize("message", ["HTTP Error 429: Too Many Requests", "Sign in to confirm you’re not a bot"])
def test_a_block_stops_the_run_and_blames_no_video(run, fake_ytdlp, message):
    fake_ytdlp.answers.update({UK: INFO, RU: fake_ytdlp.utils.DownloadError(message)})
    result, state = run(subtitles.discover, [UK, RU, EN])
    assert result.blocked and result.remaining == [RU, EN]
    assert (state.get(RU, "uk").status, state.get(RU, "uk").attempts) == ("not_checked", 0)


@pytest.mark.parametrize("info", [{}, {"duration": 60}])
def test_a_block_that_is_only_a_warning_is_no_answer(run, fake_ytdlp, info):
    # What yt-dlp does with ignore_no_formats_error; it was once recorded as "unavailable".
    fake_ytdlp.answers[UK] = ("Sign in to confirm you’re not a bot", info)
    result, state = run(subtitles.discover, [UK])
    assert result.blocked and state.get(UK, "uk").status == "not_checked"


def test_an_unread_video_is_a_failure_and_a_warning_beside_tracks_is_not(run, fake_ytdlp):
    fake_ytdlp.answers.update({EN: {}, UK: ("HTTP Error 429", INFO), RU: ("Private video", {})})
    result, _ = run(subtitles.discover, [EN, UK, RU])
    assert result.processed == {EN: "failed", UK: "available", RU: "video_unavailable"}


def test_retrieval_records_the_file(run, tmp_path):
    folder = tmp_path / "subs"
    download = downloader(folder, {UK: "saved", RU: "saved.auto", EN: "missing"})
    result, state = run(subtitles.retrieve, [UK, RU, EN], folder, download=download)
    assert result.processed == {UK: "downloaded", RU: "downloaded", EN: "unavailable"}
    record = state.get(RU, "uk")
    assert (record.file, record.format, record.origin) == (f"{RU}.uk.auto.vtt", "vtt", "automatic")
    assert "-->" in record.path(folder).read_text(encoding="utf-8")


def test_retrieval_uses_the_discovered_track(run, fake_ytdlp, tmp_path):
    fake_ytdlp.answers[UK] = {"subtitles": {"uk-UA": formats("vtt")}}
    run(subtitles.discover, [UK])
    download = downloader(tmp_path, {UK: "saved"})
    run(subtitles.retrieve, [UK], tmp_path, download=download)
    assert download.calls == [(UK, "uk-UA")]


def test_an_interrupted_run_resumes(run, tmp_path):
    ids, download = [UK, RU, EN], downloader(tmp_path, {UK: "saved", RU: KeyboardInterrupt()})
    with pytest.raises(KeyboardInterrupt):
        run(subtitles.retrieve, ids, tmp_path, download=download)
    _, state = run(subtitles.retrieve, [], tmp_path)
    assert subtitles.pending(ids, state, "uk", tmp_path) == [RU, EN]


def test_failures_are_retried_a_limited_number_of_times(run, tmp_path):
    download = downloader(tmp_path, {UK: "failed"})
    for expected in (True, True, False):
        _, state = run(subtitles.retrieve, [UK], tmp_path, download=download)
        assert bool(subtitles.pending([UK], state, "uk", tmp_path)) is expected
    assert subtitles.pending([UK], state, "uk", tmp_path, recheck=True) == [UK]
    download = downloader(tmp_path, {UK: "saved"})
    _, state = run(subtitles.retrieve, [UK], tmp_path, download=download)
    assert (state.get(UK, "uk").attempts, state.get(UK, "uk").reason) == (0, None)


def test_a_removed_file_is_fetched_again(tmp_path):
    state = SubtitleState({UK: {"uk": SubtitleRecord(status="downloaded", file="x.vtt", tracks=[])}})
    assert subtitles.pending([UK], state, "uk", tmp_path) == [UK]
    (tmp_path / "x.vtt").write_text(VTT, encoding="utf-8")
    assert subtitles.pending([UK], state, "uk", tmp_path) == []


def test_final_answers_are_left_alone(tmp_path):
    for status in ("unavailable", "video_unavailable", "authentication_required"):
        state = SubtitleState({UK: {"uk": SubtitleRecord(status=status)}})
        assert subtitles.pending([UK], state, "uk", tmp_path) == []
        assert subtitles.pending([UK], state, "uk", tmp_path, recheck=True) == [UK]


def test_through_youtube3_itself(run, monkeypatch, fake_ytdlp, tmp_path):
    """The real youtube3 downloader over the fake yt-dlp: the call and its result fit."""
    pytest.importorskip("youtube3")
    fake_ytdlp.answers[UK] = {"automatic_captions": {"uk-orig": [{"ext": "vtt", "data": VTT}]}}
    _, state = run(subtitles.retrieve, [UK], tmp_path / "subs")
    record = state.get(UK, "uk")
    assert (record.status, record.origin, record.file) == ("downloaded", "automatic", f"{UK}.uk.auto.vtt")
    assert (tmp_path / "subs" / record.file).read_text(encoding="utf-8") == VTT
