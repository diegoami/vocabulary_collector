"""Settings, from the command line, the environment, a TOML file, then defaults.

Nothing here reads a credential: settings that point to one hold its path, and
the inline OAuth client is looked up by name only when a login needs it.
"""

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ConfigError

APP = "vocabulary-collector"
CONFIG_VARIABLE = "VOCABULARY_CONFIG_FILE"
# The OAuth client as JSON text, and a whole youtube3 profile as JSON text, for
# environments where a file cannot be supplied. Values are never displayed.
CLIENT_SECRETS_VARIABLE = "YOUTUBE_CLIENT_SECRETS"
PROFILE_JSON_VARIABLE = "YOUTUBE3_PROFILE_JSON"

# setting: (environment variable, is a path). The setting is also its key in the file.
SETTINGS = {
    "language": ("VOCABULARY_LANGUAGE", False),
    "translation_language": ("VOCABULARY_TRANSLATION_LANGUAGE", False),
    "repository": ("VOCABULARY_REPOSITORY", True),
    "data_dir": ("VOCABULARY_DATA_DIR", True),
    "export_dir": ("VOCABULARY_EXPORT_DIR", True),
    "youtube_profile": ("YOUTUBE3_PROFILE", False),
    "youtube_client_secrets_file": ("YOUTUBE3_CLIENT_SECRETS_FILE", True),
    "youtube_likes_file": ("YOUTUBE3_LIKES_FILE", True),
    "youtube_subtitles_dir": ("YOUTUBE3_SUBTITLES_DIR", True),
}

LANGUAGE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")


def primary_language(code: str | None) -> str | None:
    """The primary subtag: uk for uk-UA. None stays None."""
    return code.split("-")[0].lower() if code else None


def _user_folder(environ, windows, windows_variable, windows_default, xdg_variable, xdg_default):
    if windows:
        base = environ.get(windows_variable) or Path.home() / "AppData" / windows_default
    else:
        base = environ.get(xdg_variable) or Path.home() / xdg_default
    return Path(base) / APP


def config_file(environ: Mapping[str, str] | None = None, windows: bool | None = None) -> Path:
    """The default configuration file, beside youtube3's folder in the user's config folder."""
    environ = os.environ if environ is None else environ
    windows = os.name == "nt" if windows is None else windows
    return _user_folder(environ, windows, "APPDATA", "Roaming", "XDG_CONFIG_HOME", ".config") / "config.toml"


def default_data_dir(environ: Mapping[str, str] | None = None, windows: bool | None = None) -> Path:
    environ = os.environ if environ is None else environ
    windows = os.name == "nt" if windows is None else windows
    return _user_folder(environ, windows, "LOCALAPPDATA", "Local", "XDG_DATA_HOME", ".local/share")


@dataclass(frozen=True)
class Config:
    data_dir: Path
    export_dir: Path
    youtube_subtitles_dir: Path
    translation_language: str = "en"
    language: str | None = None
    repository: Path | None = None
    youtube_profile: str | None = None
    youtube_client_secrets_file: Path | None = None
    youtube_likes_file: Path | None = None
    # setting -> "command line", "environment", "configuration file" or "default"
    origins: dict[str, str] = field(default_factory=dict, compare=False)
    file: Path | None = None

    def require(self, setting: str) -> Any:
        value = getattr(self, setting)
        if value is None:
            raise ConfigError(
                f"{setting} is not set: use --{setting.removeprefix('youtube_').replace('_', '-')}, "
                f"{SETTINGS[setting][0]} or {setting} in the configuration file"
            )
        return value

    @property
    def youtube_dir(self) -> Path:
        return self.data_dir / "youtube"


def _read_file(path, required):
    if not path.exists():
        if required:
            raise ConfigError(f"configuration file {path} does not exist")
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConfigError(f"configuration file {path} cannot be read as TOML ({type(error).__name__})") from None
    unknown = sorted(set(data) - set(SETTINGS))
    if unknown:
        raise ConfigError(f"configuration file {path}: unknown setting {', '.join(unknown)}")
    return data


def load_config(arguments: Mapping[str, Any] | None = None, environ: Mapping[str, str] | None = None,
                file: str | Path | None = None) -> Config:
    """Resolve every setting: arguments, then environ, then the file, then the default.

    arguments: {setting: value}; None means not given. An empty environment
    variable counts as not set, so a copied .env.example changes nothing.
    A relative path in the file is relative to the file's folder.
    """
    arguments = arguments or {}
    environ = os.environ if environ is None else environ
    chosen = file or environ.get(CONFIG_VARIABLE)
    path = Path(chosen).expanduser() if chosen else config_file(environ)
    stored = _read_file(path, required=bool(chosen))
    values: dict[str, Any] = {}
    origins: dict[str, str] = {}
    for setting, (variable, is_path) in SETTINGS.items():
        for origin, value in (
            ("command line", arguments.get(setting)),
            ("environment", environ.get(variable) or None),
            ("configuration file", stored.get(setting)),
        ):
            if value is None:
                continue
            if not isinstance(value, (str, Path)) or not str(value).strip():
                raise ConfigError(f"{setting} ({origin}): expected a nonempty string")
            if is_path:
                value = Path(value).expanduser()
                if origin == "configuration file" and not value.is_absolute():
                    value = path.parent / value
            values[setting], origins[setting] = value, origin
            break
        else:
            origins[setting] = "default"
    for setting in ("language", "translation_language"):
        if setting in values and not LANGUAGE.fullmatch(values[setting]):
            raise ConfigError(f"{setting}: {values[setting]!r} is not a language code such as uk or pt-BR")
    values.setdefault("data_dir", default_data_dir(environ))
    values.setdefault("export_dir", values["data_dir"] / "exports")
    values.setdefault("youtube_subtitles_dir", values["data_dir"] / "youtube" / "subtitles")
    return Config(**values, origins=origins, file=path if path.exists() else None)


def enclosing_repository(path: str | Path) -> Path | None:
    """The Git work tree that contains path, or None."""
    path = Path(path).expanduser().resolve()
    return next((folder for folder in (path, *path.parents) if (folder / ".git").exists()), None)


def check_private(path: str | Path, setting: str) -> Path:
    """Refuse to store account data or transcripts where they could be committed."""
    repository = enclosing_repository(path)
    if repository is not None:
        raise ConfigError(f"{setting}: {path} is inside the Git repository {repository}; private data must stay outside")
    return Path(path)
