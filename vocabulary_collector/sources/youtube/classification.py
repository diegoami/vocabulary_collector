"""Which videos are in the target language, how sure that is, and on what evidence.

Spoken-language evidence (automatic caption track, declared audio language,
transcript) outranks what is written about a video (title, description,
metadata language). A manual caption track may be a translation, so it only
supports a classification.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

from ...config import primary_language
from ...languages import detect_languages, is_english
from ...models import Video

TARGET, PREDOMINANT, MIXED, OTHER, UNKNOWN = "target", "predominantly_target", "mixed", "other", "unknown"
CLASSIFICATIONS = (TARGET, PREDOMINANT, MIXED, OTHER, UNKNOWN)
# The classes worth learning from.
LEARNABLE = (TARGET, PREDOMINANT, MIXED)
# Below this a person should look at the video.
REVIEW_BELOW = 0.6
WRITTEN = ("title", "description", "metadata_language")
# The share of the target language above which a mix is predominantly in it.
PREDOMINANT_SHARE = 0.7
# Declared values that name no language: no linguistic content, undetermined.
NO_LANGUAGE = {"zxx", "und", "mul"}


@dataclass
class Classification:
    classification: str
    confidence: float
    languages: list[str]
    needs_review: bool
    evidence: list[dict[str, Any]] = field(default_factory=list)
    manual: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _evidence(video, tracks, transcript):
    found = []

    def add(signal, languages):
        if languages:
            found.append({"signal": signal, "languages": languages})

    def declared(signal, code):
        language = primary_language(code)
        if language and language not in NO_LANGUAGE:
            add(signal, {language: 1.0})

    for track in tracks or ():
        if track["origin"] == "automatic":
            declared("automatic_captions", track["language"])
    declared("audio_language", video.audio_language)
    if transcript:
        add("transcript", detect_languages(transcript))
    declared("metadata_language", video.language)
    add("title", detect_languages(video.title))
    add("description", detect_languages(video.description))
    # Videos in any language get English titles, so one counts only without other written evidence.
    if is_english(video.title) and not any(item["signal"] in WRITTEN for item in found):
        add("english_title", {"en": 1.0})
    manual = {primary_language(track["language"]) for track in tracks or () if track["origin"] == "manual"}
    if len(manual) == 1:
        add("only_manual_captions", dict.fromkeys(manual, 1.0))
    return found


def classify(video: Video, target: str, *, tracks: list[dict[str, Any]] | None = None, transcript: str | None = None,
             override: str | None = None) -> Classification:
    """Classify one video for a target language code; override is a manual classification."""
    target = target.split("-")[0].lower()
    evidence = _evidence(video, tracks, transcript)
    languages = list(dict.fromkeys(language for item in evidence for language in item["languages"]))
    if override is not None:
        return Classification(override, 1.0, languages, False, evidence, manual=True)
    by_signal = {item["signal"]: item["languages"] for item in evidence}
    spoken = [by_signal[name] for name in ("automatic_captions", "audio_language", "transcript") if name in by_signal]
    written = [by_signal[name] for name in WRITTEN if name in by_signal]
    if spoken:
        kind, confidence = _from_spoken(spoken, written, target)
    elif written:
        kind, confidence = _from_written(by_signal, target)
    elif "english_title" in by_signal:
        kind, confidence = (TARGET if target == "en" else OTHER), 0.6
    elif "only_manual_captions" in by_signal:
        kind, confidence = (TARGET, 0.5) if target in by_signal["only_manual_captions"] else (UNKNOWN, 0.2)
    else:
        kind, confidence = UNKNOWN, 0.0
    return Classification(kind, confidence, languages, kind == UNKNOWN or confidence < REVIEW_BELOW, evidence)


def _kind(share):
    if share == 1:
        return TARGET
    if share >= PREDOMINANT_SHARE:
        return PREDOMINANT
    return MIXED if share > 0 else OTHER


def _from_spoken(spoken, written, target):
    shares = [languages.get(target, 0.0) for languages in spoken]
    declared_conflict = 1.0 in shares and 0.0 in shares
    if declared_conflict:
        return MIXED, 0.5  # two sources disagree outright: a mix, or a wrong declaration
    kind = _kind(min(shares, key=lambda share: abs(share - 0.5)))
    confidence = 0.95 if len(spoken) > 1 else 0.85
    # What is written about the video contradicts what is spoken in it.
    if written and all((target in languages) != (kind != OTHER) for languages in written):
        confidence = 0.5
    return kind, confidence


def _from_written(by_signal, target):
    # The metadata language describes the title and description, so it counts only without them.
    texts = [(by_signal[name], weight) for name, weight in (("title", 2), ("description", 1)) if name in by_signal]
    if not texts:
        return (TARGET, 0.5) if target in by_signal["metadata_language"] else (OTHER, 0.5)
    share = sum(languages.get(target, 0.0) * weight for languages, weight in texts) / sum(w for _, w in texts)
    kind = _kind(share)
    if kind in (MIXED, PREDOMINANT):
        return kind, 0.45
    return kind, 0.7 if len(texts) > 1 else 0.6
