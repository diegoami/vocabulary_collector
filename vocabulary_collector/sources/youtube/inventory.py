"""The video inventory: likes exports, merging, and storage. No network, no credentials."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...errors import DataError
from ...models import (
    FETCHED, NOT_REQUESTED, Collection, Video, from_dict, is_video_id, normalize_timestamp, timestamp,
)
from ...storage import read_document, read_json, write_json_atomically

INVENTORY, SNAPSHOT, SCHEMA = "youtube_inventory", "youtube_snapshot", 1
# The titles YouTube gives an entry it no longer shows.
PLACEHOLDER_TITLES = {"Private video": "private", "Deleted video": "deleted"}
EXPORT_FIELDS = ("title", "channel_id", "channel_title", "liked_at", "published_at", "thumbnail", "available")
# What a source says about a video. The other Video fields are bookkeeping.
SOURCE_FIELDS = (
    "title", "description", "channel_id", "channel_title", "published_at", "liked_at", "duration", "category_id",
    "tags", "language", "audio_language", "available", "unavailable_reason", "privacy", "has_captions", "thumbnail",
)


def video_from_liked_record(record: Mapping[str, Any]) -> Video:
    """A Video from one youtube3 liked record (youtube3.likes.liked_record)."""
    video = Video(record["video_id"])
    for name in EXPORT_FIELDS:
        setattr(video, name, record.get(name))
    if video.available is False and video.title:
        video.unavailable_reason = PLACEHOLDER_TITLES.get(video.title)
    return video


def collect_records(records: Iterable[Any], **details: Any) -> Collection:
    """A Collection from youtube3 liked records: unique videos, with duplicates and invalid entries counted."""
    collection = Collection(**details)
    seen: dict[str, Video] = {}
    for record in records:
        collection.retrieved += 1
        if not isinstance(record, dict) or not is_video_id(record.get("video_id")):
            collection.invalid += 1
        elif record["video_id"] in seen:
            collection.duplicates += 1  # newest like first, so the first one is kept
        else:
            seen[record["video_id"]] = video_from_liked_record(record)
    collection.videos = list(seen.values())
    if collection.invalid:
        collection.completeness = "partial"
        collection.notes.append(f"{collection.invalid} entries had no valid video ID and were skipped")
    return collection


def read_likes_export(path: str | Path) -> Collection:
    """Read a youtube3 likes export (youtube3 likes export --out FILE).

    An export says how many videos it holds, not how many the account has, so
    its completeness is unknown at best.
    """
    data = read_json(path, "likes export")
    if not isinstance(data.get("videos"), list):
        raise DataError(f"likes export: {path} has no list of videos")
    exported_at = data.get("exported_at")
    notes: list[str] = []
    if exported_at is None:
        notes.append("the export has no date; the time of the import is used")
    collection = collect_records(
        data["videos"],
        collected_at=normalize_timestamp(exported_at, "likes export date") if exported_at else timestamp(),
        origin="export", completeness="unknown", reported_total=data.get("count"), notes=notes,
    )
    if type(collection.reported_total) is int and collection.reported_total != collection.retrieved:
        collection.completeness = "partial"
        notes.append(f"the export says {collection.reported_total} videos but holds {collection.retrieved}")
    if collection.completeness == "unknown":
        notes.append("an export does not record the account's own total, so it cannot be checked")
    return collection


@dataclass
class Changes:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    no_longer_liked: list[str] = field(default_factory=list)


class Inventory:
    """Every video ever collected, by video ID. Nothing is removed from it."""

    def __init__(self, videos: Iterable[Video] = (), *, account: dict[str, str] | None = None,
                 last_collection: dict[str, Any] | None = None) -> None:
        self.videos = {video.video_id: video for video in videos}
        self.account = account
        self.last_collection = last_collection

    @classmethod
    def load(cls, path: str | Path) -> "Inventory":
        data = read_document(path, INVENTORY, SCHEMA)
        if data is None:
            return cls()
        if not isinstance(data.get("videos"), list):
            raise DataError(f"{path} has no list of videos")
        return cls((from_dict(Video, item, "inventory video") for item in data["videos"]),
                   account=data.get("account"), last_collection=data.get("last_collection"))

    def save(self, path: str | Path) -> None:
        write_json_atomically(path, {
            "kind": INVENTORY, "schema_version": SCHEMA, "account": self.account,
            "last_collection": self.last_collection,
            "videos": [self.videos[video_id].to_dict() for video_id in sorted(self.videos)],
        })

    def merge(self, collection: Collection) -> Changes:
        """Merge a collection and return the Changes. Merging the same one twice changes nothing.

        Only a newer collection replaces values; an older one fills gaps. A
        video missing from a newer collection stays, marked as no longer
        liked, unless that collection is known to be partial.
        """
        known, new = (self.account or {}).get("id"), (collection.account or {}).get("id")
        if known and new and known != new:
            raise DataError(f"this inventory belongs to channel {known}, not {new}: use another data directory")
        self.account = self.account or collection.account
        at, changes = collection.collected_at, Changes()
        older = self.last_collection is not None and at < self.last_collection["collected_at"]
        for video in collection.videos:
            existing = self.videos.get(video.video_id)
            if existing is None:
                video.first_seen_at = video.last_seen_at = at
                video.currently_liked = not older
                self.videos[video.video_id] = video
                changes.added.append(video.video_id)
            elif (_fill if older else _replace)(existing, video, at):
                changes.updated.append(video.video_id)
        if not older:
            if collection.completeness != "partial":
                present = {video.video_id for video in collection.videos}
                for video in self.videos.values():
                    if video.currently_liked and video.video_id not in present:
                        _change(video, "currently_liked", False, at)
                        changes.no_longer_liked.append(video.video_id)
            self.last_collection = collection.summary()
        return changes


def _change(video, name, value, at):
    old = getattr(video, name)
    if old == value:
        return False
    if old is not None:
        video.history.append({"at": at, "field": name, "old": old, "new": value})
    setattr(video, name, value)
    return True


def _replace(existing, new, at):
    changed = _change(existing, "currently_liked", True, at)
    # An unavailable video comes with a placeholder title and no channel:
    # what was known about it is worth more.
    names = ("available", "unavailable_reason", "liked_at") if new.available is False else SOURCE_FIELDS
    for name in names:
        if getattr(new, name) is not None:
            changed |= _change(existing, name, getattr(new, name), at)
    if new.available:
        changed |= _change(existing, "unavailable_reason", None, at)
    if new.metadata_status != NOT_REQUESTED:
        existing.metadata_status, existing.metadata_at = new.metadata_status, new.metadata_at
    existing.last_seen_at = at
    existing.first_seen_at = min(existing.first_seen_at or at, at)
    return changed


def _fill(existing, older, at):
    changed = False
    placeholder = existing.title in PLACEHOLDER_TITLES and older.available is not False
    for name in SOURCE_FIELDS:
        if name in ("available", "unavailable_reason"):
            continue
        value = getattr(older, name)
        if value is not None and (getattr(existing, name) is None or (placeholder and name == "title")):
            changed |= _change(existing, name, value, at)
    if existing.metadata_status == NOT_REQUESTED and older.metadata_status == FETCHED:
        existing.metadata_status, existing.metadata_at = older.metadata_status, older.metadata_at
    existing.first_seen_at = min(existing.first_seen_at or at, at)
    return changed


def write_snapshot(folder: str | Path, collection: Collection) -> Path:
    """Keep the collection as retrieved, once: the same collection is not written again."""
    stem = "likes-" + "".join(c for c in collection.collected_at.removesuffix("+00:00") if c not in "-:") + "Z"
    data = {"kind": SNAPSHOT, "schema_version": SCHEMA, "collection": collection.summary(),
            "videos": [{"video_id": video.video_id, "metadata_status": video.metadata_status,
                        **{name: getattr(video, name) for name in SOURCE_FIELDS}} for video in collection.videos]}
    path, counter = Path(folder) / f"{stem}.json", 2
    while path.exists():
        if read_document(path, SNAPSHOT, SCHEMA) == data:
            return path
        path, counter = Path(folder) / f"{stem}-{counter}.json", counter + 1
    write_json_atomically(path, data)
    return path
