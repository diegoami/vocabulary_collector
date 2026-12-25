"""Language-specific letter and word markers, kept apart from the generic classification.

A text is evidence for a language only when it uses letters or words its
neighbours do not. No marker means no evidence, never a guess. Languages without an entry
are still classified from declared languages and caption tracks.
"""

import re
from collections import Counter

# Letters that tell a language from the others listed here.
MARKERS = {
    "uk": frozenset("їєґ"),
    "ru": frozenset("ыэъё"),
}
# Used in Ukrainian and not in Russian, but also in other Cyrillic alphabets.
SHARED: dict[str, frozenset[str]] = {"uk": frozenset("і")}
# Whole words, and Russian endings Ukrainian writes otherwise, for short texts without those letters.
WORDS = {
    "uk": re.compile(r"\b(?:чому|як|що|це|але|чи|від|вже|ще|було)\b"),
    "ru": re.compile(r"\b(?:и|что|как|или|если|из|под|между|после|почему|только|когда)\b"
                     r"|\w(?:ской|ских|ская|ское|ские|тся)\b"),
}
ENGLISH = re.compile(r"\b(?:the|and|from|what|how|why|for|with|are|this|to)\b")
CYRILLIC = re.compile(r"[\u0400-\u04ff]")
# Letters of other Cyrillic alphabets: their texts would look like uk and ru mixed.
OTHER_CYRILLIC = frozenset("ўәғқңөұүһјљњџђћѓќѕ")
# Below this share of the markers a language is a quotation or a name, not a mix.
MINOR_SHARE = 0.1


def detect_languages(text: str | None) -> dict[str, float]:
    """{language: share of the distinctive letters and words}, empty when nothing distinguishes the text."""
    text = (text or "").lower()
    letters = Counter(text)
    if any(letters[letter] for letter in OTHER_CYRILLIC):
        return {}
    counts = {}
    for language, markers in MARKERS.items():
        found = sum(letters[letter] for letter in markers | SHARED.get(language, frozenset()))
        found += len(WORDS[language].findall(text))
        if found:
            counts[language] = found
    total = sum(counts.values())
    kept = {language: count for language, count in counts.items() if count / total >= MINOR_SHARE}
    total = sum(kept.values())
    return {language: round(count / total, 3) for language, count in sorted(kept.items(), key=lambda item: -item[1])}


def is_english(text: str | None) -> bool:
    """Whether a text without any Cyrillic letter uses common English words."""
    text = (text or "").lower()
    return CYRILLIC.search(text) is None and ENGLISH.search(text) is not None
