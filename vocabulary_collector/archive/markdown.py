"""Read an archive's Markdown: the vocabulary list and its inbox. Never writes."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import DataError
from ..models import VocabularyEntry

SUMMARY, INBOX = "SUMMARY.md", "TO_BE_ADDED.md"
_FIELD = re.compile(r"\s+>\s*([A-Za-z][A-Za-z-]*):\s*(.*)")
_SEPARATOR = re.compile(r"\s+—\s+")


@dataclass
class Vocabulary:
    entries: list[VocabularyEntry] = field(default_factory=list)
    problems: list[tuple[int, str]] = field(default_factory=list)  # (line number, what is wrong)


def parse_summary(text: str, language: str, translation_language: str) -> Vocabulary:
    """Parse a vocabulary list; anything unexpected becomes a problem, not a lost entry.

        - Headword — translation
          > UK: example sentence
          > EN: its translation
          > Source: youtube:VIDEO_ID

    The example lines are labelled with the two language codes.
    """
    result = Vocabulary()
    labels = {language.split("-")[0].upper(): "example",
              translation_language.split("-")[0].upper(): "example_translation", "SOURCE": "source"}
    current: dict[str, Any] | None = None

    def finish():
        if current is not None:
            result.problems.extend((current["line"], f"no {name.replace('_', ' ')}")
                                   for name in ("translation", *labels.values()) if current[name] is None)
            result.entries.append(VocabularyEntry(**current))

    for number, line in enumerate(text.removeprefix("\ufeff").splitlines(), 1):
        if line.startswith("- "):
            finish()
            headword, *translation = _SEPARATOR.split(line[2:].strip(), maxsplit=1)
            current = {"headword": headword, "translation": translation[0] if translation else None,
                       "example": None, "example_translation": None, "source": None, "line": number}
        elif not line.strip() or line.startswith("#"):
            continue
        elif current is None:
            continue  # an introduction before the first entry
        else:
            match = _FIELD.fullmatch(line)
            name = labels.get(match[1].upper()) if match else None
            if match is None or name is None:
                result.problems.append((number, "unexpected line"))
            elif current[name] is not None:
                result.problems.append((number, f"second {name.replace('_', ' ')}"))
            else:
                current[name] = match[2].strip()
    finish()
    return result


def parse_inbox(text: str) -> dict[str, int]:
    """{source: number of waiting sentences}, by the ## heading that names their source."""
    waiting: dict[str, int] = {}
    source, fenced = None, False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif fenced:
            continue
        elif line.startswith("#"):
            # "## youtube:ID — 2026-01-31"
            source = _SEPARATOR.split(line.lstrip("# ").strip())[0] if line.startswith("## ") else None
        elif source and re.search(r"\*\*[^*]+\*\*", line):
            waiting[source] = waiting.get(source, 0) + 1
    return waiting


def read_archive(folder: str | Path, language: str, translation_language: str) -> tuple[Vocabulary, dict[str, int]]:
    """(Vocabulary, waiting sentences by source) of an ordinary folder; Git is not needed."""
    folder = Path(folder)
    try:
        summary = (folder / SUMMARY).read_text(encoding="utf-8")
        inbox = (folder / INBOX).read_text(encoding="utf-8") if (folder / INBOX).exists() else ""
    except FileNotFoundError:
        raise DataError(f"vocabulary archive: {folder / SUMMARY} does not exist") from None
    except (OSError, UnicodeError):
        raise DataError(f"vocabulary archive: {folder} cannot be read") from None
    return parse_summary(summary, language, translation_language), parse_inbox(inbox)
