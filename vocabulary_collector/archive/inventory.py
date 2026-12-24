"""Which videos the vocabulary already refers to, and what that says about them."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..models import VocabularyEntry
from .markdown import Vocabulary

_YOUTUBE = re.compile(r"\byoutube:([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")

REFERENCED, UNKNOWN = "previously_referenced", "unknown"
FULLY_PROCESSED, PARTIALLY_PROCESSED = "fully_processed", "partially_processed"


@dataclass
class VideoVocabulary:
    entries: list[VocabularyEntry] = field(default_factory=list)
    waiting: int = 0  # sentences in the inbox

    @property
    def headwords(self) -> list[str]:
        return [entry.headword for entry in self.entries]


def video_ids(source: str | None) -> list[str]:
    """The videos a Source value names, such as youtube:VIDEO_ID."""
    return list(dict.fromkeys(_YOUTUBE.findall(source or "")))


def cross_reference(vocabulary: Vocabulary, waiting: Mapping[str, int]) -> dict[str, VideoVocabulary]:
    """{video ID: VideoVocabulary} for every video the archive mentions."""
    videos: dict[str, VideoVocabulary] = {}
    for entry in vocabulary.entries:
        for video_id in video_ids(entry.source):
            videos.setdefault(video_id, VideoVocabulary()).entries.append(entry)
    for source, count in waiting.items():
        for video_id in video_ids(source):
            videos.setdefault(video_id, VideoVocabulary()).waiting += count
    return videos


def processing_status(found: VideoVocabulary | None, decided: str | None = None) -> str:
    """How far a video's vocabulary was processed.

    An entry proves only that the video was used once. Fully processed is
    never inferred: decided, a person's decision, is the only way to it.
    """
    if decided is not None:
        return decided
    if found is None:
        return UNKNOWN
    return PARTIALLY_PROCESSED if found.waiting else REFERENCED
