"""Propose curated YouTube data for a vocabulary archive.

The files are staged in the private export folder and compared with the
archive. Nothing here can write to the archive: copying the proposal there is
the owner's decision.
"""

import difflib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import ConfigError, DataError
from ..report import escape_markdown, format_duration, markdown_link, markdown_table
from ..storage import dump_json, write_text_atomically
from .markdown import SUMMARY

FOLDER = "sources/youtube"
VIDEO_FIELDS = ("video_id", "url", "title", "channel_id", "channel_title", "published_at", "duration_seconds",
                "classification", "subtitle_status", "subtitle_origin", "vocabulary_entries", "processing")
CHANNEL_FIELDS = ("channel_id", "url", "channel_title", "learning_videos", "learning_duration_seconds", "vocabulary_entries")


@dataclass(frozen=True)
class ProposedFile:
    path: str  # relative to the archive
    status: str  # "new", "changed" or "unchanged"
    text: str
    diff: str


def curated_files(report: Mapping[str, Any]) -> dict[str, str]:
    """{relative path: text}: the learning videos only, without account data or dates that change by themselves."""
    videos = sorted((row for row in report["videos"] if row["learning"]), key=lambda row: row["video_id"])
    channels = sorted((row for row in report["channels"] if row["learning_videos"]),
                      key=lambda row: (row["channel_id"] or "", row["channel_title"] or ""))
    language = report["language"]

    def document(kind, name, rows, fields):
        return dump_json({"kind": kind, "schema_version": 1, "language": language,
                          name: [{field: row[field] for field in fields} for row in rows]})

    table = markdown_table(("Video", "Channel", "Duration", "Language", "Entries", "Processing"), (
        (markdown_link(row["title"], row["url"], row["video_id"]), escape_markdown(row["channel_title"] or "unknown"),
         format_duration(row["duration_seconds"]), row["classification"], row["vocabulary_entries"], row["processing"])
        for row in videos))
    return {
        f"{FOLDER}/videos.json": document("archive_youtube_videos", "videos", videos, VIDEO_FIELDS),
        f"{FOLDER}/channels.json": document("archive_youtube_channels", "channels", channels, CHANNEL_FIELDS),
        f"{FOLDER}/inventory.md": f"# YouTube sources: {language}\n\n{table}",
    }


def propose(report: Mapping[str, Any], repository: str | Path) -> list[ProposedFile]:
    """Compare the curated files with the archive's and return a ProposedFile for each."""
    repository, proposals = Path(repository), []
    if not (repository / SUMMARY).is_file():
        raise DataError(f"vocabulary archive: {repository / SUMMARY} does not exist")
    for name, text in curated_files(report).items():
        path = repository / name
        try:
            current = path.read_text(encoding="utf-8") if path.exists() else None
        except (OSError, UnicodeError):
            raise DataError(f"vocabulary archive: {path} cannot be read") from None
        status = "new" if current is None else "unchanged" if current == text else "changed"
        diff = "".join(difflib.unified_diff((current or "").splitlines(True), text.splitlines(True),
                                            f"archive/{name}", f"proposed/{name}"))
        proposals.append(ProposedFile(name, status, text, diff))
    return proposals


def stage(proposals: Iterable[ProposedFile], folder: str | Path, repository: str | Path) -> list[Path]:
    """Write the proposal to folder, which must be outside the archive, and return the paths."""
    folder, proposals = Path(folder), list(proposals)
    if folder.resolve().is_relative_to(Path(repository).resolve()):
        raise ConfigError("the export folder must be outside the vocabulary archive")
    for proposal in proposals:
        write_text_atomically(folder / proposal.path, proposal.text)
    return [folder / proposal.path for proposal in proposals]
