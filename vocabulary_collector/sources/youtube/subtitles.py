"""Subtitle discovery, retrieval through youtube3, and what is known per video and language."""

import re
import shutil
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ...config import primary_language
from ...errors import DataError, MissingDependencyError
from ...models import from_dict, timestamp
from ...storage import read_document, write_json_atomically

KIND, SCHEMA = "youtube_subtitles", 1
NOT_CHECKED, AVAILABLE, DOWNLOADED = "not_checked", "available", "downloaded"
UNAVAILABLE, AUTHENTICATION_REQUIRED, FAILED = "unavailable", "authentication_required", "failed"
VIDEO_UNAVAILABLE = "video_unavailable"
STATUSES = (NOT_CHECKED, AVAILABLE, DOWNLOADED, UNAVAILABLE, AUTHENTICATION_REQUIRED, FAILED, VIDEO_UNAVAILABLE)
MANUAL, AUTOMATIC, TRANSLATED = "manual", "automatic", "translated"
# A failure is tried again by later runs this many times in all.
MAX_ATTEMPTS = 3
PAUSE = 5
BLOCKED = "rate limit or bot challenge"


@dataclass
class SubtitleRecord:
    """The subtitles of one video in one target language."""

    status: str = NOT_CHECKED
    # Every track found: {"language", "origin", "formats"}. None until discovery has run.
    tracks: list[dict[str, Any]] | None = None
    track_language: str | None = None
    origin: str | None = None
    format: str | None = None
    file: str | None = None  # relative to the subtitles folder
    checked_at: str | None = None
    retrieved_at: str | None = None
    reason: str | None = None
    attempts: int = 0  # failures in a row

    @property
    def can_retry(self) -> bool:
        return self.status == FAILED and self.attempts < MAX_ATTEMPTS

    def path(self, folder: str | Path) -> Path | None:
        """The downloaded file, or None when there is none or it was removed since."""
        if self.status != DOWNLOADED or not self.file:
            return None
        path = Path(folder) / self.file
        return path if path.is_file() else None


class SubtitleState:
    def __init__(self, records: dict[str, dict[str, SubtitleRecord]] | None = None) -> None:
        self.records = records or {}  # {video_id: {language: SubtitleRecord}}

    @classmethod
    def load(cls, path: str | Path) -> "SubtitleState":
        data = read_document(path, KIND, SCHEMA)
        if data is None:
            return cls()
        if not isinstance(data.get("videos"), dict):
            raise DataError(f"{path}: unexpected structure")
        return cls({video_id: {language: from_dict(SubtitleRecord, record, f"subtitles of {video_id}")
                               for language, record in languages.items()}
                    for video_id, languages in data["videos"].items()})

    def save(self, path: str | Path) -> None:
        write_json_atomically(path, {
            "kind": KIND, "schema_version": SCHEMA,
            "videos": {video_id: {language: asdict(record) for language, record in languages.items()}
                       for video_id, languages in sorted(self.records.items())},
        })

    def get(self, video_id: str, language: str) -> SubtitleRecord:
        """The record, or a new unchecked one that is not stored yet."""
        return self.records.get(video_id, {}).get(language) or SubtitleRecord()

    def set(self, video_id: str, language: str, record: SubtitleRecord) -> None:
        self.records.setdefault(video_id, {})[language] = record


class BlockedError(Exception):
    """YouTube is refusing requests: the whole run must stop."""


class UnreadableError(Exception):
    """yt-dlp returned a video without its player data, so nothing is known about its tracks."""


class _Messages:
    """Keep yt-dlp's warnings to look at, and print nothing: they can hold signed URLs."""

    def __init__(self):
        self.found = []

    def debug(self, message):
        pass

    def warning(self, message):
        self.found.append(message)

    info, error = debug, warning


def javascript_runtimes() -> dict[str, dict[str, str]]:
    """The runtimes on PATH that yt-dlp can use, as its js_runtimes option; it enables only Deno by itself."""
    found = {name: shutil.which(executable) for name, executable in (("deno", "deno"), ("node", "node"), ("quickjs", "qjs"))}
    return {name: {"path": path} for name, path in found.items() if path}


def list_tracks(video_id: str, *, access: Any = None) -> list[dict[str, Any]]:
    """Every subtitle track of a video, without downloading any.

    youtube3 has no public function for this yet (docs/youtube.md), so the
    downloader it depends on is asked directly. Requests are not signed in
    unless access, a youtube3.download.AccessOptions, says so.
    """
    try:
        import yt_dlp
    except ModuleNotFoundError as error:
        if error.name != "yt_dlp":
            raise
        raise MissingDependencyError(
            'subtitles need the downloader: pip install "vocabulary-collector[download]"') from None
    messages = _Messages()
    options = {"skip_download": True, "noplaylist": True, "quiet": True, "cachedir": False, "logger": messages,
               "ignore_no_formats_error": True, "extractor_args": {"youtube": {"skip": ["translated_subs"]}},
               "js_runtimes": javascript_runtimes()}
    if access is not None:
        options.update(access.backend_options())
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    tracks = tracks_from_info(info or {})
    if not tracks:
        # A bot challenge or a sign-in wall is only a warning when no format is
        # asked for. "No track" is an answer only if the video was really read.
        for message in messages.found:
            if describe_failure(Exception(message))[0] != FAILED:
                raise UnreadableError(message)
        if not (info or {}).get("duration"):
            raise UnreadableError("no player data")
    return tracks


def tracks_from_info(info: Mapping[str, Any]) -> list[dict[str, Any]]:
    tracks: list[dict[str, Any]] = []
    for key, origin in (("subtitles", MANUAL), ("automatic_captions", AUTOMATIC)):
        for code, formats in (info.get(key) or {}).items():
            if code == "live_chat" or not formats:
                continue
            # yt-dlp lists automatic translations beside the automatic
            # transcript; only their URL's tlang parameter tells them apart.
            translated = any("tlang" in parse_qs(urlsplit(item.get("url") or "").query) for item in formats)
            track = {"language": code.removesuffix("-orig"), "origin": TRANSLATED if translated else origin,
                     "formats": sorted({item["ext"] for item in formats if item.get("ext")})}
            if track not in tracks:
                tracks.append(track)
    return tracks


def best_track(tracks: Iterable[dict[str, Any]], language: str) -> dict[str, Any] | None:
    """The original track to retrieve: made by a person first, then automatic; never a translation."""
    candidates = [track for track in tracks if track["origin"] in (MANUAL, AUTOMATIC)
                  and primary_language(track["language"]) == primary_language(language)]
    return min(candidates, key=lambda track: (track["origin"] != MANUAL, track["language"] != language), default=None)


def describe_failure(error: Exception) -> tuple[str, str]:
    """(status, reason) of a downloader error. The reason is ours: the message can hold signed URLs."""
    message = str(error).lower().replace("’", "'")
    if (re.search(r"\bhttp(?:\s*error|\s+status)?\s*:?\s*429\b", message) or "too many requests" in message
            or "rate-limited" in message or "not a bot" in message or "captcha" in message):
        raise BlockedError(BLOCKED) from None
    if "sign in" in message or "members-only" in message or "members only" in message or "login required" in message:
        return AUTHENTICATION_REQUIRED, "the video needs a signed-in viewer"
    if re.search(r"private video|video (?:is )?(?:unavailable|private|not available|has been removed)|"
                 r"removed by the uploader|account .*terminated", message):
        return VIDEO_UNAVAILABLE, "the video is not available"
    status = re.search(r"\bhttp(?:\s*error|\s+status)?\s*:?\s*([45]\d\d)\b", message)
    return FAILED, f"HTTP {status[1]}" if status else type(error).__name__


def pending(video_ids: Iterable[str], state: SubtitleState, language: str, folder: str | Path, *,
            discover: bool = False, recheck: bool = False) -> list[str]:
    """The videos a run has work for, in order.

    recheck includes the ones with a final answer (no track, no access) and
    the failures that used up their attempts. A downloaded file is never
    fetched again unless it has gone missing.
    """
    selected = []
    for video_id in video_ids:
        record = state.get(video_id, language)
        if record.path(folder):
            wanted = discover and record.tracks is None
        elif record.status == FAILED:
            wanted = recheck or record.can_retry
        elif record.status == AVAILABLE:
            wanted = recheck or not discover
        elif record.status in (NOT_CHECKED, DOWNLOADED):
            wanted = True
        else:
            wanted = recheck
        if wanted:
            selected.append(video_id)
    return selected


@dataclass
class RunResult:
    processed: dict[str, str]  # {video_id: status}
    remaining: list[str]
    blocked: bool = False


def _run(video_ids, state, state_path, language, step, *, pause, sleep, progress):
    """Apply step to each video, saving after each one so an interrupted run resumes."""
    processed = {}
    for index, video_id in enumerate(video_ids):
        if index and pause:
            sleep(pause)
        record = state.get(video_id, language)
        try:
            step(video_id, record)
            blocked = False
        except BlockedError:
            # Says nothing about the video: its status stays and no attempt is used up.
            record.reason, blocked = BLOCKED, True
        state.set(video_id, language, record)
        state.save(state_path)
        if progress:
            progress(video_id, record)
        if blocked:
            return RunResult(processed, list(video_ids[index:]), blocked=True)
        processed[video_id] = record.status
    return RunResult(processed, [])


def _finish(record, status, reason=None):
    record.reason = reason
    record.attempts = record.attempts + 1 if status == FAILED else 0
    record.status = status


def discover(video_ids: Sequence[str], state: SubtitleState, state_path: str | Path, language: str, *,
             list_tracks: Callable[[str], list[dict[str, Any]]] = list_tracks, pause: float = PAUSE,
             sleep: Callable[[float], None] = time.sleep,
             progress: Callable[[str, SubtitleRecord], None] | None = None) -> RunResult:
    """Record which tracks each video has. Downloads no subtitle file."""

    def step(video_id, record):
        try:
            tracks = list_tracks(video_id)
        except (BlockedError, MissingDependencyError):
            raise
        except Exception as error:  # yt-dlp raises many types; describe_failure keeps only a safe summary
            status, reason = describe_failure(error)
            if record.status == DOWNLOADED:
                record.reason = reason
            else:
                _finish(record, status, reason)
            return
        record.tracks, record.checked_at = tracks, timestamp()
        if record.status == DOWNLOADED:
            return
        track = best_track(tracks, language)
        record.track_language = track["language"] if track else None
        record.origin = track["origin"] if track else None
        _finish(record, AVAILABLE if track else UNAVAILABLE, None if track else "no original track in this language")

    return _run(video_ids, state, state_path, language, step, pause=pause, sleep=sleep, progress=progress)


def _youtube3_download(video_id, folder, language, automatic, access):
    try:
        from youtube3 import download as downloader
    except ModuleNotFoundError as error:
        if error.name != "youtube3":
            raise
        raise MissingDependencyError(
            'subtitles need youtube3: pip install "vocabulary-collector[download]"') from None
    try:
        return downloader.download_subtitles(
            downloader.plan_subtitles(video_id, folder, (language,), auto_subtitles=automatic, access=access))[0]
    except downloader.DownloadError as error:
        raise MissingDependencyError(str(error)) from None


def retrieve(video_ids: Sequence[str], state: SubtitleState, state_path: str | Path, language: str,
             folder: str | Path, *, automatic: bool = True, access: Any = None,
             download: Callable[..., Any] = _youtube3_download, pause: float = PAUSE,
             sleep: Callable[[float], None] = time.sleep,
             progress: Callable[[str, SubtitleRecord], None] | None = None) -> RunResult:
    """Download one subtitle file per video through youtube3; timestamps are kept, no media is fetched."""

    def step(video_id, record):
        code = record.track_language or language
        result = download(video_id, Path(folder), code, automatic, access)
        if result.status in ("saved", "already_present"):
            _finish(record, DOWNLOADED)
            record.track_language, record.file = code, result.path.name
            record.format = result.path.suffix.removeprefix(".")
            record.origin = AUTOMATIC if result.path.stem.endswith(".auto") else MANUAL
            record.retrieved_at = timestamp()
            return
        if result.blocked:
            raise BlockedError(BLOCKED)
        record.checked_at = timestamp()
        if result.status == "missing":
            _finish(record, UNAVAILABLE, f"no {'original' if automatic else 'human-made'} track for {code}")
        elif result.status == "unavailable":
            _finish(record, VIDEO_UNAVAILABLE, "the video is not available")
        else:
            _finish(record, FAILED, "the transfer failed")

    return _run(video_ids, state, state_path, language, step, pause=pause, sleep=sleep, progress=progress)
