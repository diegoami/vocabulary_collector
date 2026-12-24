# Migrating the archive's scripts

A proposal. The first archive, a private repository, holds data and three
scripts. Nothing in it was changed. It must stay usable on its own, so each
script stays there until its replacement here has proved equal.

`archive inspect` reads the whole archive without a malformed entry.

## What exists

| script | does | destination |
|---|---|---|
| `tools/srt_to_text.py` | drops cue numbers, timestamps and the translation from SRT; joins cues into lines | `transcripts.py`: parsing cues with their times; the alphabet test in `languages.py` |
| `tools/add_entries.py` | inserts entries in Ukrainian collation order, skips known headwords, checks the order | `archive/collation.py` for the order; insertion joins `archive/export.py` as a staged proposal |
| `vocab-candidates/scripts/find_candidates.py` | tokenizes, drops a stoplist, groups inflected forms by shared prefix, compares with the headwords | `candidates.py`, with the stoplist and token pattern per language |
| `vocab-candidates/SKILL.md` | tells an agent how to choose and write entries | stays, calling the collector |

## Compatibility requirements

- `SUMMARY.md` entries keep their four lines, spacing, `**` marks and source
  text. Existing entries are never reordered or reformatted, so a diff holds
  only additions.
- The order ignores case, apostrophes, spaces, hyphens and parentheses, and
  compares only the first variant before `/`: и before і, є after е, ґ after г.
- A headword that is already present is skipped and reported.
- `youtube:VIDEO_ID`, `user`, `generated:…`, paths and slugs all stay valid
  sources.
- The inbox keeps its format: a `##` heading names the source of the sentences
  under it.
- Transcripts never enter the archive.
- Subtitles come from youtube3 as WebVTT, often automatic: cue settings, inline
  timing tags and rolling repeated lines, which the SRT script does not handle.
  [Srt2html](https://github.com/diegoami/Srt2html) already strips tags and
  decodes windows-1251; its cases are worth copying as tests.

## Required tests

All on synthetic data, except the last.

- Collation: every letter pair of the alphabet, variants, apostrophes.
- Insertion: first, middle, last, duplicate; the rest stays byte for byte.
- Subtitles: SRT and WebVTT, either language first, wrapped lines, rolling
  captions, a BOM, timestamps preserved.
- Candidates: stoplist, grouping, a known headword, the known false pairs of
  the prefix match.
- By the owner, locally: the old and new tools give the same result on the
  real archive.

## Sequence

1. Collation and the order check: read only, easy to compare.
2. Subtitle parsing with timestamps.
3. Candidate extraction on top of it.
4. Insertion as a staged proposal.
5. The owner copies proposals to the archive and checks them there.
6. Only then remove the scripts from the archive, as the owner's own change.
