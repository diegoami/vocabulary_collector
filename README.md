# vocabulary-collector

Collect and inventory vocabulary resources for learning a language from
authentic media. The first source is YouTube: your liked videos and their
subtitles, through [youtube3](https://github.com/diegoami/youtube3).

It answers questions such as: which of my liked videos are in the language I am
learning, which have subtitles made by a person, and which has my vocabulary
list already drawn on?

- Works for any target language; the letter-based detection of titles and
  transcripts currently knows Ukrainian and Russian.
- Works offline from a youtube3 likes export, with no credentials and no
  dependencies.
- Only reads your YouTube account, and only reads your vocabulary archive.
- Keeps your data in a private folder outside any repository.

Status: 0.1.0, not on PyPI. Subtitle discovery was tried on two public
videos; collecting likes and downloading subtitles are tested against canned
responses only.

## Install

Python 3.11 or later, from a checkout:

```bash
python3 -m venv ~/.venvs/vocabulary-collector
source ~/.venvs/vocabulary-collector/bin/activate
python -m pip install -e .               # offline inventory and reports
python -m pip install -e ".[youtube]"    # and live collection
python -m pip install -e ".[download]"   # and subtitles
```

## Use

```bash
export VOCABULARY_LANGUAGE=uk
vocabulary-collector doctor
```

Offline, from an export made with `youtube3 likes export --out liked.json`:

```bash
vocabulary-collector youtube inventory --from liked.json
vocabulary-collector youtube classify --review
vocabulary-collector youtube report --repository /path/to/archive
```

Live, once a profile is saved ([docs/youtube.md](docs/youtube.md)):

```bash
vocabulary-collector youtube login --profile learning
vocabulary-collector youtube collect --profile learning
```

Your decisions, which later collections never overwrite:

```bash
vocabulary-collector youtube override VIDEO_ID --classification mixed
vocabulary-collector youtube override VIDEO_ID --processing fully_processed
vocabulary-collector youtube exclude --field title --contains "Example Course" --reason "course material"
```

Subtitles of the videos in the target language. Without `--discover` or
`--apply` it only lists what it would do:

```bash
vocabulary-collector youtube subtitles
vocabulary-collector youtube subtitles --discover --limit 20
vocabulary-collector youtube subtitles --apply --limit 20
```

The vocabulary archive is any folder with a `SUMMARY.md`. `export` stages
curated files in the private folder and shows how they differ from the archive:

```bash
vocabulary-collector archive inspect --repository /path/to/archive
vocabulary-collector archive export --repository /path/to/archive --dry-run
```

The exit status is 0 when done, 1 for an error, 2 for wrong usage, and 3 when a
run finished only in part, such as a partial collection or a rate limit.

## Python

```python
from vocabulary_collector import Workspace, load_config

space = Workspace(load_config({"language": "uk"}))
collection, changes = space.import_likes("liked.json")
print(collection.completeness, len(changes.added))
report = space.report()
space.write_reports(report)
```

`vocabulary_collector.sources.youtube.client` has `open_client` and
`collect_likes`; `...youtube.subtitles` has `discover` and `retrieve`.

## Documentation

- [Architecture](docs/architecture.md): the three locations, modules, stored data
- [Configuration](docs/configuration.md): settings, precedence, what each operation needs
- [YouTube](docs/youtube.md): logins, collection, classification, subtitles, limits
- [Migration](docs/migration.md): moving existing archive scripts here
- [Roadmap](docs/roadmap.md)

## Development

```bash
python -m pip install -e ".[dev,download]"
python -m compileall -q vocabulary_collector tests
ruff check
pytest -q
```

Read [AGENTS.md](AGENTS.md) and [PRINCIPLES.md](PRINCIPLES.md) first.

BSD-3-Clause.
