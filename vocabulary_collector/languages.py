"""Language-specific letter markers, kept apart from the generic classification.

A text is evidence for a language only when it uses letters its neighbours do
not. No marker means no evidence, never a guess. Languages without an entry
are still classified from declared languages and caption tracks.
"""

from collections import Counter

# Letters that tell a language from the others listed here.
MARKERS = {
    "uk": frozenset("їєґ"),
    "ru": frozenset("ыэъё"),
}
# Used in Ukrainian and not in Russian, but also in other Cyrillic alphabets.
SHARED: dict[str, frozenset[str]] = {"uk": frozenset("і")}
# Letters of other Cyrillic alphabets: their texts would look like uk and ru mixed.
OTHER_CYRILLIC = frozenset("ўәғқңөұүһјљњџђћѓќѕ")
# Below this share of the markers a language is a quotation or a name, not a mix.
MINOR_SHARE = 0.1


def detect_languages(text: str | None) -> dict[str, float]:
    """{language: share of the distinctive letters}, empty when nothing distinguishes the text."""
    letters = Counter((text or "").lower())
    if any(letters[letter] for letter in OTHER_CYRILLIC):
        return {}
    counts = {}
    for language, markers in MARKERS.items():
        found = sum(letters[letter] for letter in markers | SHARED.get(language, frozenset()))
        if found:
            counts[language] = found
    total = sum(counts.values())
    kept = {language: count for language, count in counts.items() if count / total >= MINOR_SHARE}
    total = sum(kept.values())
    return {language: round(count / total, 3) for language, count in sorted(kept.items(), key=lambda item: -item[1])}
