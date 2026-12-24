# Roadmap

| milestone | state |
|---|---|
| 0 Investigation and architecture | done |
| 1 Project foundation | done |
| 2 Offline YouTube inventory | done |
| 3 Live YouTube collection | implemented; needs a check on the owner's account |
| 4 Subtitle management | implemented; discovery checked on two public videos, no real download yet |
| 5 Curated archive export | done: staging and preview; the owner copies the files |

Next: the live checks, then calibrating the classification on the real
inventory, then the [migration](migration.md).

Later, not started:

- Reverso favorites and history through reverso3
- Other sources: subtitle files, articles, manually supplied words
- Migrating the archive's scripts, vocabulary candidate extraction and its approval
- Timestamped example sentences
- Morphological analysis and lemmatization, as separate language modules
- Word frequency, personal frequency scoring, stress marks
- Deduplication across sources
- Anki and SuperMemo exports, and a vocabulary trainer, as consumers of the
  data; the stored models stay independent of them
