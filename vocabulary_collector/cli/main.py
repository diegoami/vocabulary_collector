"""The vocabulary-collector command."""

import argparse
import sys

from ..doctor import diagnose
from ..errors import CollectorError
from . import archive, youtube
from .common import add_settings, config


def parser():
    result = argparse.ArgumentParser(
        prog="vocabulary-collector", description="Collect and inventory vocabulary resources for a target language.")
    commands = result.add_subparsers(dest="command", required=True)
    command = commands.add_parser("doctor", help="check the configuration, offline and without showing credentials")
    add_settings(command, "language", "translation_language", "repository", "export_dir", "youtube_profile",
                 "youtube_client_secrets_file", "youtube_subtitles_dir")
    command.set_defaults(run=doctor)
    youtube.add_commands(commands)
    archive.add_commands(commands)
    return result


def doctor(args):
    settings = config(args)
    found = diagnose(settings)
    print("Software")
    for name, version in found["software"].items():
        print(f"  {name}: {version or 'not found'}")
    print(f"Settings (configuration file: {settings.file or 'none'})")
    for name, item in found["settings"].items():
        print(f"  {name}: {item['value'] or 'not set'} [{item['origin']}; {item['variable']}]")
    print("YouTube")
    for name, value in found["youtube"].items():
        print(f"  {name}: {('; '.join(value) or 'none') if isinstance(value, list) else value}")
    print("Operations")
    for name, missing in found["modes"].items():
        print(f"  {name}: {'ready' if not missing else 'not ready: ' + '; '.join(missing)}")


def main(arguments=None):
    """Exit status: 0 done, 1 an error, 2 wrong usage, 3 done in part."""
    # Titles are in any script; a Windows console or pipe may not be UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    args = parser().parse_args(arguments)
    try:
        args.run(args)
    except CollectorError as error:
        raise SystemExit(f"Error: {error}") from None
