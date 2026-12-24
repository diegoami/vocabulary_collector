"""Manual decisions: classifications, exclusions and processing status.

They live in their own file, which no collection or refresh ever writes.
"""

from dataclasses import asdict, dataclass
from pathlib import Path

from ...archive.inventory import FULLY_PROCESSED, PARTIALLY_PROCESSED
from ...errors import DataError
from ...models import Video, from_dict, is_video_id
from ...storage import read_document, write_json_atomically
from .classification import CLASSIFICATIONS

KIND, SCHEMA = "youtube_overrides", 1
RULE_FIELDS = ("title", "description", "channel_title", "channel_id", "tags")
PROCESSING = (FULLY_PROCESSED, PARTIALLY_PROCESSED)


@dataclass
class Override:
    """What was decided by hand about one video; None means not decided."""

    # Classifications by target language: "mixed" for one target is "other" for another.
    classifications: dict[str, str] | None = None
    excluded: bool | None = None
    processing: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class ExclusionRule:
    """Exclude the videos whose field contains text, ignoring case."""

    field: str
    contains: str
    reason: str | None = None

    def matches(self, video: Video) -> bool:
        value = getattr(video, self.field) or ""
        texts = value if isinstance(value, list) else [value]
        return any(self.contains.casefold() in text.casefold() for text in texts)


class Overrides:
    def __init__(self, videos: dict[str, Override] | None = None, rules: list[ExclusionRule] | None = None) -> None:
        self.videos = videos or {}
        self.rules = rules or []

    @classmethod
    def load(cls, path: str | Path) -> "Overrides":
        data = read_document(path, KIND, SCHEMA)
        if data is None:
            return cls()
        videos, rules = data.get("videos", {}), data.get("exclusion_rules", [])
        if not isinstance(videos, dict) or not isinstance(rules, list):
            raise DataError(f"{path}: unexpected structure")
        loaded = cls({key: from_dict(Override, value, f"override {key}") for key, value in videos.items()},
                     [from_dict(ExclusionRule, rule, "exclusion rule") for rule in rules])
        for video_id, override in loaded.videos.items():
            _check(video_id, override)
        for rule in loaded.rules:
            _check_rule(rule)
        return loaded

    def save(self, path: str | Path) -> None:
        write_json_atomically(path, {
            "kind": KIND, "schema_version": SCHEMA,
            "exclusion_rules": [asdict(rule) for rule in self.rules],
            "videos": {key: {name: value for name, value in asdict(self.videos[key]).items() if value is not None}
                       for key in sorted(self.videos)},
        })

    def set(self, video_id: str, *, language: str | None = None, classification: str | None = None,
            excluded: bool | None = None, processing: str | None = None, note: str | None = None) -> Override:
        """Record decisions about a video; None leaves the earlier decision as it is."""
        old = self.videos.get(video_id, Override())
        classifications = dict(old.classifications or {})
        if classification is not None:
            if not language:
                raise DataError("a classification needs its target language")
            classifications[language] = classification
        override = Override(
            classifications or None,
            old.excluded if excluded is None else excluded,
            old.processing if processing is None else processing,
            old.note if note is None else note,
        )
        _check(video_id, override)
        self.videos[video_id] = override
        return override

    def classification(self, video_id: str, language: str) -> str | None:
        override = self.videos.get(video_id)
        return (override.classifications or {}).get(language) if override else None

    def processing(self, video_id: str) -> str | None:
        override = self.videos.get(video_id)
        return override.processing if override else None

    def add_rule(self, field: str, contains: str, reason: str | None = None) -> ExclusionRule:
        rule = ExclusionRule(field, contains, reason)
        _check_rule(rule)
        if not any((known.field, known.contains.casefold()) == (field, contains.casefold()) for known in self.rules):
            self.rules.append(rule)
        return rule

    def exclusion(self, video: Video) -> str | None:
        """Why a video is excluded, or None. A decision on the video beats every rule."""
        override = self.videos.get(video.video_id)
        if override and override.excluded is not None:
            return (override.note or "excluded by hand") if override.excluded else None
        rule = next((rule for rule in self.rules if rule.matches(video)), None)
        return (rule.reason or f"{rule.field} contains {rule.contains!r}") if rule else None


def _check(video_id, override):
    if not is_video_id(video_id):
        raise DataError(f"{video_id!r} is not a video ID")
    chosen = override.classifications
    if chosen is not None and (not isinstance(chosen, dict) or not set(chosen.values()) <= set(CLASSIFICATIONS)):
        raise DataError(f"override {video_id}: a classification is one of {', '.join(CLASSIFICATIONS)}")
    if override.processing is not None and override.processing not in PROCESSING:
        raise DataError(f"override {video_id}: processing is one of {', '.join(PROCESSING)}")
    if override.excluded is not None and type(override.excluded) is not bool:
        raise DataError(f"override {video_id}: excluded is true or false")


def _check_rule(rule):
    if rule.field not in RULE_FIELDS:
        raise DataError(f"an exclusion rule's field is one of {', '.join(RULE_FIELDS)}")
    # An empty text would match, and so hide, every video.
    if not isinstance(rule.contains, str) or not rule.contains.strip():
        raise DataError("an exclusion rule needs a nonempty text")
