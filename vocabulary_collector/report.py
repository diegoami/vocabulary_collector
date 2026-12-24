"""Inventory reports: one data structure, rendered as JSON, CSV and Markdown."""

import csv
import io
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from .archive.inventory import FULLY_PROCESSED, VideoVocabulary, processing_status
from .models import timestamp
from .sources.youtube.classification import CLASSIFICATIONS, LEARNABLE, Classification
from .sources.youtube.inventory import Inventory
from .sources.youtube.overrides import Overrides
from .sources.youtube.subtitles import AUTOMATIC, AVAILABLE, DOWNLOADED, MANUAL, STATUSES, SubtitleState, best_track
from .storage import dump_json, write_text_atomically

VIDEO_COLUMNS = (
    "video_id", "url", "title", "channel_title", "channel_id", "liked_at", "published_at", "duration_seconds",
    "classification", "confidence", "languages", "needs_review", "excluded", "available", "currently_liked",
    "subtitle_status", "subtitle_origin", "vocabulary_entries", "processing", "worth_processing", "learning",
)
CHANNEL_COLUMNS = ("channel_title", "channel_id", "url", "videos", "learning_videos", "duration_seconds",
                   "learning_duration_seconds", "with_subtitles", "vocabulary_entries")
# Text written by strangers. A spreadsheet runs a cell that starts like a formula.
_UNTRUSTED = {"title", "channel_title", "excluded"}


def _video_row(video, classification, overrides, record, references, language, subtitles_dir):
    found = references.get(video.video_id) if references is not None else None
    excluded = overrides.exclusion(video)
    learning = classification.classification in LEARNABLE and excluded is None
    status = record.status
    if status == DOWNLOADED and record.path(subtitles_dir) is None:
        status = AVAILABLE  # the file was removed since
    track = best_track(record.tracks or [], language)
    processing = processing_status(found, overrides.processing(video.video_id))
    return {
        "video_id": video.video_id, "url": video.url, "title": video.title,
        "channel_title": video.channel_title, "channel_id": video.channel_id,
        "liked_at": video.liked_at, "published_at": video.published_at, "duration_seconds": video.duration_seconds,
        "classification": classification.classification, "confidence": classification.confidence,
        "languages": classification.languages, "evidence": classification.evidence, "manual": classification.manual,
        "needs_review": classification.needs_review and excluded is None and video.available is not False,
        "excluded": excluded, "available": video.available, "currently_liked": video.currently_liked,
        "metadata_status": video.metadata_status,
        "subtitle_status": status, "subtitle_origin": record.origin or (track["origin"] if track else None),
        "subtitle_reason": record.reason,
        "vocabulary_entries": None if references is None else len(found.entries) if found else 0,
        "headwords": found.headwords if found else [], "processing": processing,
        "worth_processing": learning and processing != FULLY_PROCESSED, "learning": learning,
    }


def _total(rows, name):
    """The sum of the known values; None when none is known, so unknown never reads as zero."""
    values = [row[name] for row in rows if row[name] is not None]
    return sum(values) if values else None


def _channels(rows):
    groups: dict[str | None, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(row["channel_id"] or row["channel_title"], []).append(row)
    channels = []
    for videos in groups.values():
        first, learning = videos[0], [row for row in videos if row["learning"]]
        channels.append({
            "channel_title": first["channel_title"], "channel_id": first["channel_id"],
            "url": f"https://www.youtube.com/channel/{first['channel_id']}" if first["channel_id"] else None,
            "videos": len(videos), "learning_videos": len(learning),
            "duration_seconds": _total(videos, "duration_seconds"),
            "learning_duration_seconds": _total(learning, "duration_seconds"),
            "with_subtitles": sum(row["subtitle_status"] in (AVAILABLE, DOWNLOADED) for row in learning),
            "vocabulary_entries": _total(videos, "vocabulary_entries"),
        })
    return sorted(channels, key=lambda row: (-row["learning_videos"], -row["videos"], row["channel_title"] or ""))


def build_report(inventory: Inventory, classifications: Mapping[str, Classification], overrides: Overrides,
                 subtitles: SubtitleState, references: Mapping[str, VideoVocabulary] | None, language: str,
                 subtitles_dir: str | Path, *, now: datetime | None = None) -> dict[str, Any]:
    """All the figures and rows, for a target language. references is None without an archive."""
    rows = [_video_row(video, classifications[video.video_id], overrides, subtitles.get(video.video_id, language),
                       references, language, Path(subtitles_dir)) for video in inventory.videos.values()]
    rows.sort(key=lambda row: (row["liked_at"] or "", row["video_id"]), reverse=True)
    learning = [row for row in rows if row["learning"]]
    classes = Counter(row["classification"] for row in rows if row["excluded"] is None)
    states = Counter(row["subtitle_status"] for row in learning)
    origins = Counter(row["subtitle_origin"] for row in learning if row["subtitle_status"] in (AVAILABLE, DOWNLOADED))
    channels = _channels(rows)
    return {
        "kind": "youtube_report", "schema_version": 1, "generated_at": timestamp(now), "language": language,
        "collection": {
            **(inventory.last_collection or {}),
            "videos_in_inventory": len(rows),
            "no_longer_liked": sum(not row["currently_liked"] for row in rows),
            "unavailable": sum(row["available"] is False for row in rows),
            "excluded": sum(row["excluded"] is not None for row in rows),
            "classifications": {name: classes[name] for name in CLASSIFICATIONS},
            "channels": len({row["channel_id"] or row["channel_title"] for row in rows} - {None}),
            "learning_videos": len(learning),
            "learning_duration_seconds": _total(learning, "duration_seconds"),
            "learning_videos_without_duration": sum(row["duration_seconds"] is None for row in learning),
        },
        "subtitles": {"statuses": {name: states[name] for name in STATUSES},
                      "human_made": origins[MANUAL], "automatic": origins[AUTOMATIC]},
        "vocabulary": None if references is None else {
            "videos_referenced": len(references),
            "referenced_videos_not_in_inventory": sorted(set(references) - set(inventory.videos)),
            "entries_from_videos": sum(len(found.entries) for found in references.values()),
            "awaiting_extraction": sum(row["worth_processing"] and not row["vocabulary_entries"] for row in rows),
        },
        "needs_review": sum(row["needs_review"] for row in rows),
        "channels": channels,
        "videos": rows,
    }


# Rendering


def _cell(name, value):
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(map(str, value))
    if isinstance(value, bool):
        return "true" if value else "false"
    if name in _UNTRUSTED and str(value).lstrip()[:1] in tuple("=+-@"):
        return f"'{value}"
    return value


def render_csv(rows: Iterable[Mapping[str, Any]], columns: Sequence[str]) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows([_cell(name, row[name]) for name in columns] for row in rows)
    return output.getvalue()


def escape_markdown(text: object) -> str:
    """Text from a stranger as plain text in a Markdown table: no link, no markup, no new row."""
    return re.sub(r"([\\`*_\[\]<>|~#])", r"\\\1", " ".join(str(text).split()))


def markdown_table(headings: Sequence[str], rows: Iterable[Iterable[Any]]) -> str:
    def cell(value):
        return "–" if value is None else str(value)
    lines = [f"| {' | '.join(headings)} |", f"|{' --- |' * len(headings)}"]
    return "\n".join(lines + [f"| {' | '.join(map(cell, row))} |" for row in rows]) + "\n"


def markdown_link(title: str | None, url: str | None, fallback: str) -> str:
    text = escape_markdown(title or fallback)
    return f"[{text}]({url})" if url else text


def format_duration(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    return f"{seconds // 3600}:{seconds % 3600 // 60:02}:{seconds % 60:02}"


def _video_table(rows):
    return markdown_table(
        ("Video", "Channel", "Duration", "Language", "Subtitles", "Entries", "Processing"),
        ((markdown_link(row["title"], row["url"], row["video_id"]), escape_markdown(row["channel_title"] or "unknown"),
          format_duration(row["duration_seconds"]), f"{row['classification']} ({row['confidence']:.2f})",
          row["subtitle_status"] + (f" ({row['subtitle_origin']})" if row["subtitle_origin"] else ""),
          row["vocabulary_entries"], row["processing"]) for row in rows))


def render_markdown(report: Mapping[str, Any]) -> str:
    collection, subtitles, vocabulary = report["collection"], report["subtitles"], report["vocabulary"]
    classes, states = collection["classifications"], subtitles["statuses"]
    learning = [row for row in report["videos"] if row["learning"]]
    review = [row for row in report["videos"] if row["needs_review"] and not row["learning"]]
    parts = [f"# YouTube inventory: {report['language']}\n\nGenerated {report['generated_at']}.\n", "## Collection\n"]
    if collection.get("completeness") != "complete":
        parts.append(f"**The last collection is not known to be complete ({collection.get('completeness', 'unknown')}).**\n")
    parts.append(markdown_table(("Figure", "Value"), (
        ("Last collected", collection.get("collected_at")), ("Source", collection.get("origin")),
        ("Completeness", collection.get("completeness")), ("Retrieved likes", collection.get("retrieved")),
        ("Unique videos retrieved", collection.get("unique")), ("Videos in the inventory", collection["videos_in_inventory"]),
        ("No longer liked, kept", collection["no_longer_liked"]), ("Target language", classes["target"]),
        ("Predominantly target language", classes["predominantly_target"]), ("Mixed language", classes["mixed"]),
        ("Other language", classes["other"]), ("Unclassified", classes["unknown"]), ("Excluded", collection["excluded"]),
        ("Unavailable", collection["unavailable"]), ("Channels", collection["channels"]),
        ("Learning videos (target, predominant or mixed, not excluded)", collection["learning_videos"]),
        ("Their total duration", format_duration(collection["learning_duration_seconds"])),
        ("Of them, without a known duration", collection["learning_videos_without_duration"]),
    )))
    parts.extend(f"- {escape_markdown(note)}\n" for note in collection.get("notes", []))
    parts += ["## Subtitles of the learning videos\n", markdown_table(("Figure", "Videos"), (
        ("Human-made track", subtitles["human_made"]), ("Automatic track only", subtitles["automatic"]),
        *((name.replace("_", " ").capitalize(), count) for name, count in states.items()),
    )), "## Vocabulary\n"]
    if vocabulary is None:
        parts.append("No vocabulary archive is configured, so nothing was cross-referenced.\n")
    else:
        parts.append(markdown_table(("Figure", "Value"), (
            ("Videos the vocabulary refers to", vocabulary["videos_referenced"]),
            ("Of them, not in this inventory", len(vocabulary["referenced_videos_not_in_inventory"])),
            ("Entries from videos", vocabulary["entries_from_videos"]),
            ("Videos awaiting vocabulary extraction", vocabulary["awaiting_extraction"]))))
    parts.append(f"Videos requiring manual review: {report['needs_review']}\n")
    parts += ["## Channels\n", markdown_table(
        ("Channel", "Liked", "Learning", "Duration", "With subtitles", "Entries"),
        ((markdown_link(row["channel_title"], row["url"], "unknown"), row["videos"], row["learning_videos"],
          format_duration(row["duration_seconds"]), row["with_subtitles"], row["vocabulary_entries"])
         for row in report["channels"]))]
    parts += ["## Learning videos\n", _video_table(learning), "## Videos to review\n", _video_table(review),
              "The CSV and JSON files hold every video, including the ones in other languages.\n"]
    return "\n".join(parts)


def write_reports(report: Mapping[str, Any], folder: str | Path) -> list[Path]:
    """Write the four report files and return their paths."""
    folder, stem = Path(folder), f"inventory-{report['language']}"
    files = {
        f"{stem}.md": render_markdown(report), f"{stem}.json": dump_json(report),
        f"{stem}.csv": render_csv(report["videos"], VIDEO_COLUMNS),
        f"channels-{report['language']}.csv": render_csv(report["channels"], CHANNEL_COLUMNS),
    }
    for name, text in files.items():
        write_text_atomically(folder / name, text)
    return [folder / name for name in files]
