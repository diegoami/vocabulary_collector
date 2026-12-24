# Architecture

## Who does what

| project | responsibility |
|---|---|
| youtube3 | YouTube API, OAuth, profiles, likes exports, subtitle downloads |
| reverso3 | the same for Reverso (planned; its repository is still empty) |
| **vocabulary_collector** | collecting, classifying, inventories, cross-references, reports |
| a vocabulary archive | curated data only: no code, no dependencies |
| a future trainer | flashcards, repetition, practice |

## Three separate locations

| location | holds | written by |
|---|---|---|
| this repository | code, documentation, synthetic fixtures | developers |
| the private working directory | account data, transcripts, reports, staged proposals | the collector |
| the vocabulary archive | curated vocabulary | its owner |

The collector refuses a working, subtitle, report or export folder inside a Git
repository. It opens the archive only for reading: an export is staged in the
working directory, and copying it over is a separate decision. The archive is
an ordinary folder; Git is not needed.

```
~/.local/share/vocabulary-collector/
    youtube/
        snapshots/likes-<time>.json     each collection, as retrieved
        metadata/inventory.json         the merged videos and their history
        state/overrides.json            your decisions
        state/subtitles.json            subtitle state per video and language
        subtitles/                      subtitle files
        reports/
    exports/archive-<language>/         staged archive proposals
```

## Modules

| module | does |
|---|---|
| `config` | settings and their precedence, the private-folder check |
| `models` | `Video`, `Collection`, `VocabularyEntry` |
| `storage` | versioned documents, atomic writes |
| `languages` | the only language-specific rules |
| `sources/youtube/inventory` | exports, merging, snapshots; offline |
| `sources/youtube/client` | live access, read only |
| `sources/youtube/classification` | language, confidence, evidence |
| `sources/youtube/overrides` | manual decisions, exclusion rules |
| `sources/youtube/subtitles` | discovery, retrieval, retries |
| `archive/markdown`, `archive/inventory` | reading an archive, which videos it uses |
| `archive/export` | staged proposals |
| `workspace` | ties the above to the folders |
| `report` | figures, and their Markdown, JSON and CSV |
| `doctor`, `cli/` | diagnostics; argument parsing and output |

A new source becomes a package under `sources/` with its own state under the
working directory. There is no common source interface yet: with one source,
it would be a guess.

## Rules of the stored data

- **Source data, local state and decisions are separate files.** A collection
  never writes your decisions or the subtitle state.
- **`null` means the source did not provide the field**; `""` and `[]` are real
  empty values. `metadata_status` tells whether the API was asked at all
  (`not_requested`), answered (`fetched`) or did not return the video
  (`not_returned`).
- **Nothing is deleted.** A video missing from a newer collection stays, with
  `currently_liked` false. A replaced value moves to the video's `history`.
  When a video is deleted or made private, what was known about it is kept.
- **A partial collection marks nothing as gone.** An older export only fills
  gaps.
- **One account per working directory.** Collecting from another channel is
  refused. An export carries no account, so that cannot be checked for imports.
- Every file is replaced atomically and has a schema version; another version
  is refused rather than rewritten.
- Reports show unknown figures as unknown, never as zero.
