"""Arguments shared by the commands, and their way to a Config."""

from pathlib import Path

from ..config import SETTINGS, load_config
from ..workspace import Workspace


def add_settings(parser, *names):
    """Add --config, --data-dir and the options of the named settings."""
    parser.add_argument("--config", type=Path, help="configuration file (TOML)")
    options = {
        "data_dir": ("--data-dir", "private working directory"),
        "language": ("--language", "target language code, e.g. uk"),
        "translation_language": ("--translation-language", "language of the translations, e.g. en"),
        "repository": ("--repository", "folder of the vocabulary archive; only ever read"),
        "export_dir": ("--export-dir", "where archive proposals are staged"),
        "youtube_profile": ("--profile", "youtube3 profile of the account to read"),
        "youtube_client_secrets_file": ("--client-secrets", "OAuth client secrets file"),
        "youtube_subtitles_dir": ("--subtitles-dir", "folder of the subtitle files"),
    }
    for name in ("data_dir", *names):
        option, text = options[name]
        parser.add_argument(option, dest=name, help=f"{text} ({SETTINGS[name][0]})")


def config(args):
    return load_config({name: getattr(args, name, None) for name in SETTINGS}, file=args.config)


def workspace(args):
    return Workspace(config(args))


def print_collection(collection, changes):
    print(f"{collection.retrieved} entries retrieved, {len(collection.videos)} unique videos"
          f" ({collection.duplicates} duplicates, {collection.invalid} invalid)")
    print(f"Completeness: {collection.completeness}")
    for note in collection.notes:
        print(f"  {note}")
    print(f"Inventory: {len(changes.added)} added, {len(changes.updated)} updated, "
          f"{len(changes.no_longer_liked)} no longer liked (kept)")
