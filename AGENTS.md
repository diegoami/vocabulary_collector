> Guidance for coding agents. Tool entrypoints such as [`CLAUDE.md`](CLAUDE.md) link here.
> Shared principles and verdict protocol are in [`PRINCIPLES.md`](PRINCIPLES.md).
> **Read both before implementing.**

# Implementation and review

The process follows [youtube3](https://github.com/diegoami/youtube3)'s. The
owner decisions below are authoritative for this repository.

## Roles

| role | assignment |
|---|---|
| implementer | The coding agent working on the owner's request; no fixed tool or model |
| reviewer | Chosen by the owner per milestone, from a different model family than its implementers |

- The implementer works on a branch, verifies the affected gates and never
  reviews its own work. It signs its GitHub issues, comments and reviews
  `— Implementer (<actual tool>, <actual model>)`.
- The reviewer runs the [`review-handoff`](.claude/skills/review-handoff/SKILL.md)
  prompt in a fresh session, reviews a milestone as a whole and signs its own
  verdict. Guidance and handoffs never name or recommend a reviewer tool,
  model or provider.

## Change process

- Every change is made on a branch and submitted in a pull request against
  `main` when the owner asks for one.
- `design: none`: there is no design stage. Proposals, milestones and reviews
  are GitHub records; there are no `design/` or `reviews/` folders.
- A reviewer finding is reproduced before it is fixed or rebutted. A disputed
  one goes to the owner.
- Ask the owner before any live check, even though this project only reads: it
  uses the owner's account and quota.

## Milestones and independent review

A milestone is an annotated tag `vX.Y.Z` on `main`. The tag waits for the
review; pull requests do not. The implementer opens an issue labelled
`milestone` with the candidate SHA, the previous tag (none for the first: the
review then covers the whole tree), the pull requests, the gate results and the
owner decisions, and gives the owner a one-line handoff. A BLOCK is fixed in
ordinary pull requests and re-reviewed, within the round ceiling in
`PRINCIPLES.md`. On AGREE the implementer tags exactly the reviewed SHA.
Uploads to PyPI are the owner's.

## Project slot

<!-- SLOT:BEGIN -->

- **product:** vocabulary_collector, a language-independent library and CLI
  that collects and inventories vocabulary resources. YouTube, through
  youtube3, is the first source.
- **paths to inspect:** `vocabulary_collector/`, `tests/`, `docs/`, `README.md`,
  `pyproject.toml`.
- **the canonical source:** the package. `README.md` and `docs/` mirror it and
  change with it. `.env.example` lists every environment variable.
- **boundaries:** the software, the private working data and the curated
  archive are three separate places (`docs/architecture.md`).
  - Generic YouTube functions belong in youtube3, Reverso ones in reverso3.
    Never modify either from here: propose upstream (`docs/youtube.md`).
  - The vocabulary archive is data only. Never write to it, and never add code
    to it. No function here writes to an archive.
  - Nothing here may change a YouTube account. `ReadOnlyService` enforces it.
  - Only subtitles are downloaded, never audio or video.
- **never read or echo:** `client_secrets*.json`, youtube3's profiles, `.env*`,
  the values of `YOUTUBE_CLIENT_SECRETS` and `YOUTUBE3_PROFILE_JSON`, or any
  token or cookie, in test output either.
- **never commit:** anything from the working directory, a likes export, a
  subtitle file, or an entry copied from a real archive. Fixtures, examples
  and documentation use invented data.
- **the gates table:**

  | gate | command | covers | runs | repeats | failure model |
  |---|---|---|---|---|---|
  | G1 compile | `python -m compileall -q vocabulary_collector tests` | every module parses | every PR, CI | 1 | deterministic |
  | G2 lint | `ruff check` | the `pyproject.toml` rule set | every PR, CI | 1 | deterministic |
  | G3 unit tests | `pytest -q` | behaviour over synthetic data; real youtube3 requests over canned responses; a test that opens a socket fails | every PR, CI | 1 | deterministic, offline |
  | G4 package | `python -m build`, `twine check --strict`, install the wheel alone in a fresh venv and run an offline inventory | metadata, and that offline use needs no dependency | every PR, CI | 1 | deterministic given the package index |
  | G5 live | `youtube collect`, `youtube subtitles --discover` and `--apply --limit` on the owner's account | OAuth, pagination, quota, real caption data | by the owner, before a tag whose changes touch a request | 1 | a live service: reproduce a failure once before believing it |

- **conventions:**
  - English for code, comments, docs, commits and output. Commit subjects are
    imperative, sentence case, without a prefix.
  - Python 3.11+, BSD-3-Clause. Public functions are typed.
  - The base install has no dependency. A new one is named in the pull request
    with its reason, and optional if only one source needs it.
  - Language rules live in `languages.py`, not in the generic modules.
  - A downloader or API message can hold signed URLs: store and print a
    summary of ours, never the message.
  - A stored document has a `kind` and a `schema_version`. A change to its
    structure bumps the version and says how existing files are read.
  - No empty modules and no plugin framework. A second source may show what is
    really shared.
- **owner decisions:**
  1. Architecture, boundaries and milestones: the founding request, recorded
     in `docs/`.
  2. No PyPI upload and no public release yet.
  3. The owner merges pull requests; agents do not (unlike youtube3's
     `merge: auto`).
  4. An archive export is only staged and previewed. The owner copies it to the
     archive; no command does.
- **awaiting the owner:** the license; BSD-3-Clause, as in youtube3, is in use
  until then.
- **open work:** `docs/roadmap.md` and GitHub issues.

<!-- SLOT:END -->
