# Configuration

Each setting is taken from the first of:

1. the command-line option
2. the environment variable, unless it is empty
3. the configuration file
4. the default

| setting (file key) | option | variable | default |
|---|---|---|---|
| `language` | `--language` | `VOCABULARY_LANGUAGE` | none |
| `translation_language` | `--translation-language` | `VOCABULARY_TRANSLATION_LANGUAGE` | `en` |
| `repository` | `--repository` | `VOCABULARY_REPOSITORY` | none |
| `data_dir` | `--data-dir` | `VOCABULARY_DATA_DIR` | see below |
| `export_dir` | `--export-dir` | `VOCABULARY_EXPORT_DIR` | `<data_dir>/exports` |
| `youtube_profile` | `--profile` | `YOUTUBE3_PROFILE` | none |
| `youtube_likes_file` | `--from` | `YOUTUBE3_LIKES_FILE` | none |
| `youtube_subtitles_dir` | `--subtitles-dir` | `YOUTUBE3_SUBTITLES_DIR` | `<data_dir>/youtube/subtitles` |
| `youtube_client_secrets_file` | `--client-secrets` | `YOUTUBE3_CLIENT_SECRETS_FILE` | see below |

All of these belong to the collector. youtube3 itself reads no environment
variable except the folder ones (`XDG_CONFIG_HOME`, `APPDATA`).

| | Linux, macOS | Windows |
|---|---|---|
| configuration file | `~/.config/vocabulary-collector/config.toml` | `%APPDATA%\vocabulary-collector\config.toml` |
| working directory | `~/.local/share/vocabulary-collector` | `%LOCALAPPDATA%\vocabulary-collector` |

`XDG_CONFIG_HOME` and `XDG_DATA_HOME` are respected. `--config` or
`VOCABULARY_CONFIG_FILE` names another file. Example:

```toml
language = "uk"
translation_language = "en"
repository = "/path/to/archive"
youtube_profile = "learning"
```

A relative path in the file is relative to the file. An unknown key is an error.

The collector does not read a `.env` file by itself. Copy
[`.env.example`](../.env.example) outside any repository and load it in the
shell: `set -a; . /path/to/your.env; set +a`.

## Credentials

| variable | holds | used by |
|---|---|---|
| `YOUTUBE_CLIENT_SECRETS` | the JSON text of a desktop-app OAuth client | `youtube login` only |
| `YOUTUBE3_PROFILE_JSON` | the JSON text of a youtube3 profile file, a full login | `youtube import-profile` only |

A login looks for its OAuth client in `youtube_client_secrets_file`, then
`YOUTUBE_CLIENT_SECRETS`, then youtube3's own `client_secrets.json` (installed
by `youtube3 setup`). They cannot be put in the configuration file. Their
values are never printed or stored by the collector; the inline client exists
as a private temporary file while the login runs.

## What each operation needs

| operation | install | settings | credentials |
|---|---|---|---|
| offline inventory, classification, reports | base | `VOCABULARY_LANGUAGE`; `YOUTUBE3_LIKES_FILE` or `--from` to import | none |
| live likes collection | `[youtube]` | `YOUTUBE3_PROFILE` | a saved youtube3 profile |
| subtitle discovery | `[download]` | `VOCABULARY_LANGUAGE` | none |
| subtitle retrieval | `[download]` | `VOCABULARY_LANGUAGE` | none |
| archive cross-referencing | base | `VOCABULARY_LANGUAGE`, `VOCABULARY_REPOSITORY` | none |

`vocabulary-collector doctor` shows every setting with its origin and what each
operation still misses. It makes no request and shows no credential.

## Cloud environments

- Network: `oauth2.googleapis.com`, `youtube.googleapis.com` and
  `www.googleapis.com` for likes; `www.youtube.com` for subtitles. YouTube often
  challenges data-center addresses as bots, so subtitles may only work locally.
- `YOUTUBE_CLIENT_SECRETS` alone does not log in. The login ends with a
  redirect to `localhost` on the machine running the command, so log in on your
  own computer and carry the profile over: see
  [youtube.md](youtube.md#in-a-cloud-environment).
- A container's disk is temporary. Point `VOCABULARY_DATA_DIR` at storage that
  lasts, or copy the working directory out.
