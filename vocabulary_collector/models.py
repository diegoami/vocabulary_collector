"""The stored records. They know nothing about a learning platform or a target language."""

import re
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from typing import Any, TypeVar

from .errors import DataError

T = TypeVar("T")

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_DURATION = re.compile(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")

# Whether videos.list was asked about a video. It tells "the API did not return
# this field" (fetched) from "nobody asked" (not_requested).
NOT_REQUESTED, FETCHED, NOT_RETURNED = "not_requested", "fetched", "not_returned"


def is_video_id(value: object) -> bool:
    return isinstance(value, str) and VIDEO_ID.fullmatch(value) is not None


def timestamp(moment: datetime | None = None) -> str:
    """A UTC ISO 8601 timestamp to the second."""
    return (moment or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def normalize_timestamp(value: Any, what: str) -> str:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise DataError(f"{what}: expected an ISO 8601 timestamp") from None
    return timestamp(moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc))


def duration_seconds(value: str | None) -> int | None:
    """Seconds of an ISO 8601 duration such as PT1H2M3S, or None."""
    match = _DURATION.fullmatch(value or "")
    if match is None or not any(match.groups()):
        return None
    return sum(int(part or 0) * unit for part, unit in zip(match.groups(), (604800, 86400, 3600, 60, 1), strict=True))


def from_dict(cls: type[T], data: Any, what: str) -> T:
    """Build a dataclass from stored JSON, refusing fields it does not know."""
    if not isinstance(data, dict) or set(data) - {item.name for item in fields(cls)}:  # type: ignore[arg-type]
        raise DataError(f"{what}: unexpected structure")
    try:
        return cls(**data)
    except TypeError:
        raise DataError(f"{what}: a field is missing") from None


@dataclass
class Video:
    """One video. None means the source did not provide the field; "" and [] are real empty values."""

    video_id: str
    title: str | None = None
    description: str | None = None
    channel_id: str | None = None
    channel_title: str | None = None
    published_at: str | None = None
    liked_at: str | None = None
    duration: str | None = None
    category_id: str | None = None
    tags: list[str] | None = None
    language: str | None = None
    audio_language: str | None = None
    available: bool | None = None
    unavailable_reason: str | None = None
    privacy: str | None = None
    has_captions: bool | None = None
    thumbnail: str | None = None
    metadata_status: str = NOT_REQUESTED
    metadata_at: str | None = None
    currently_liked: bool = True
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    # Every replaced value: {"at", "field", "old", "new"}, oldest first.
    history: list[dict[str, Any]] = field(default_factory=list)

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def duration_seconds(self) -> int | None:
        return duration_seconds(self.duration)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Collection:
    """What one import or live run retrieved, and how much of the source that is."""

    collected_at: str
    origin: str  # "export" or "live"
    completeness: str  # "complete", "partial" or "unknown"
    videos: list[Video] = field(default_factory=list)  # Video records, unique, newest like first
    retrieved: int = 0
    duplicates: int = 0
    invalid: int = 0
    reported_total: int | None = None
    notes: list[str] = field(default_factory=list)
    account: dict[str, str] | None = None  # {"id", "title"} of the channel, when known

    def summary(self) -> dict[str, Any]:
        data = asdict(self)
        data["unique"] = len(data.pop("videos"))
        return data


@dataclass(frozen=True)
class VocabularyEntry:
    """One archive entry, as written: nothing is normalized away."""

    headword: str
    translation: str | None
    example: str | None
    example_translation: str | None
    source: str | None
    line: int
