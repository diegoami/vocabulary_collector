"""Diagnostics: where each setting comes from and which operations are ready. Shows no credential."""

import importlib.metadata
import importlib.util
import os
import sys
from collections.abc import Mapping
from typing import Any

from .config import CLIENT_SECRETS_VARIABLE, PROFILE_JSON_VARIABLE, SETTINGS, Config, enclosing_repository
from .errors import CollectorError
from .sources.youtube import client
from .sources.youtube.subtitles import javascript_runtimes


def _version(package):
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _oauth_client(config, environ):
    """Where a login would find its OAuth client, or None; never what it holds."""
    try:
        if config.youtube_client_secrets_file is None and client.inline_client_secrets(environ):
            return f"{CLIENT_SECRETS_VARIABLE}: a desktop-app client (value hidden)"
        with client.client_secrets_file(config, environ) as path:
            return f"file {path}"
    except CollectorError as error:
        return f"problem: {error}"


def diagnose(config: Config, environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """{"software", "settings", "youtube", "modes"}, offline and safe to print.

    modes: {name: list of what is missing}, an empty list meaning ready.
    """
    environ = os.environ if environ is None else environ
    installed = importlib.util.find_spec("youtube3") is not None
    downloader = installed and importlib.util.find_spec("yt_dlp") is not None
    software = {
        "Python": sys.version.split()[0],
        "vocabulary-collector": _version("vocabulary-collector"),
        "youtube3": _version("youtube3"), "yt-dlp": _version("yt-dlp"),
        "JavaScript runtime": ", ".join(javascript_runtimes()) or None,
    }
    settings = {name: {"value": str(getattr(config, name)) if getattr(config, name) is not None else None,
                       "origin": config.origins.get(name, "default"), "variable": variable}
                for name, (variable, _) in SETTINGS.items()}
    youtube: dict[str, Any] = {}
    live: list[str] = []
    if installed:
        youtube["OAuth client"] = _oauth_client(config, environ)
        youtube[PROFILE_JSON_VARIABLE] = "set (value hidden)" if environ.get(PROFILE_JSON_VARIABLE) else "not set"
        youtube["Profiles"] = [
            f"{item['name']}: " + (f"{item['title']} ({item['id']}), {client.saved_login(item['name'])}"
                                   if item["id"] else item["problem"]) for item in client.list_profiles()]
        if config.youtube_profile is None:
            live.append("choose a profile: --profile or YOUTUBE3_PROFILE")
        else:
            try:
                state = client.saved_login(config.youtube_profile)
            except CollectorError as error:
                state = str(error)
            if state != "ready":
                live.append(f"profile {config.youtube_profile!r}: {state}")
    else:
        live.append('install "vocabulary-collector[youtube]"')
    private = [f"{name} is inside the Git repository {found}" for name in ("data_dir", "youtube_subtitles_dir")
               if (found := enclosing_repository(getattr(config, name)))]
    language = [] if config.language else ["set the target language: --language or VOCABULARY_LANGUAGE"]
    archive = ["set the archive folder: --repository or VOCABULARY_REPOSITORY"] if config.repository is None else (
        [] if (config.repository / "SUMMARY.md").is_file() else [f"{config.repository} has no SUMMARY.md"])
    subtitles = private + language + ([] if downloader else ['install "vocabulary-collector[download]"'])
    return {"software": software, "settings": settings, "youtube": youtube, "modes": {
        "offline inventory": private + language,
        "live likes collection": private + live,
        "subtitle discovery": subtitles,
        "subtitle retrieval": subtitles,
        "archive cross-referencing": language + archive,
    }}
