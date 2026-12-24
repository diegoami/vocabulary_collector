"""Live, read-only access to one account, through youtube3's profiles.

youtube3 owns the OAuth flow, the saved logins and the requests. This module
adds what a collector needs around them: it never opens a browser by itself,
it can only call list methods, and it reports how complete a run was.
"""

import json
import os
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from ...config import CLIENT_SECRETS_VARIABLE, PROFILE_JSON_VARIABLE, Config
from ...errors import (
    AuthenticationRequiredError, ConfigError, DataError, MissingDependencyError, ReadOnlyError, RemoteError,
)
from ...models import FETCHED, NOT_RETURNED, Collection, Video, timestamp
from .inventory import collect_records

READ_METHODS = frozenset({"list", "list_next"})
DETAILS_PAGE = 50
RETRIES = 3


def _youtube3():
    try:
        import youtube3
    except ModuleNotFoundError as error:
        if error.name != "youtube3":
            raise
        raise MissingDependencyError(
            'live collection needs youtube3: pip install "vocabulary-collector[youtube]"') from None
    return youtube3


class ReadOnlyService:
    """The API service youtube3 calls, reduced to its list methods.

    youtube3's OAuth scopes allow writing, so the restriction is enforced
    here: a rating, an insert, an update or a delete raises before any request.
    """

    def __init__(self, service: Any) -> None:
        self._service = service

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        collection = getattr(self._service, name)
        return lambda *args, **kwargs: _ReadOnlyCollection(name, collection(*args, **kwargs))


class _ReadOnlyCollection:
    def __init__(self, name, collection):
        self._name, self._collection = name, collection

    def __getattr__(self, method):
        if method not in READ_METHODS:
            raise ReadOnlyError(f"{self._name}.{method} is not a read operation; the collector never changes an account")
        return getattr(self._collection, method)


# Profiles and logins


def _check_name(profile):
    profiles = _youtube3().profiles
    try:
        return profiles.check_name(profile)
    except profiles.ProfileError as error:
        raise ConfigError(str(error)) from None


def list_profiles() -> list[dict[str, Any]]:
    """The saved youtube3 profiles: name, channel id and title, or the problem with it."""
    return _youtube3().profiles.list_profiles()


def saved_login(profile: str) -> str:
    """"ready", or why the profile cannot be used unattended. Offline; reads no value out."""
    profiles = _youtube3().profiles
    _check_name(profile)
    if not profiles.profile_path(profile).exists():
        return "no such profile"
    try:
        saved = profiles.read(profile)
    except profiles.ProfileError:
        return "its file cannot be read"
    if saved.channel is None:
        return "no channel recorded"
    if not (saved.credentials or {}).get("refresh_token"):
        return "no refresh token"
    return "ready"


def inline_client_secrets(environ: Mapping[str, str] | None = None) -> str | None:
    """The checked text of the OAuth client in the environment, or None when it is not set."""
    text = (os.environ if environ is None else environ).get(CLIENT_SECRETS_VARIABLE)
    if not text:
        return None
    try:
        client = json.loads(text)["installed"]
        valid = all(isinstance(client[key], str) and client[key]
                    for key in ("client_id", "client_secret", "auth_uri", "token_uri"))
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ConfigError(f"{CLIENT_SECRETS_VARIABLE} must hold the JSON text of a desktop-app OAuth client")
    return text


@contextmanager
def client_secrets_file(config: Config, environ: Mapping[str, str] | None = None) -> Iterator[Path]:
    """The path youtube3 needs for a login: the configured file, the environment's, or youtube3's own.

    The inline value is written to a private temporary folder for the duration of the login only.
    """
    if config.youtube_client_secrets_file is not None:
        if not config.youtube_client_secrets_file.is_file():
            raise ConfigError(f"client secrets file {config.youtube_client_secrets_file} does not exist")
        yield config.youtube_client_secrets_file
        return
    text = inline_client_secrets(environ)
    if text is not None:
        with tempfile.TemporaryDirectory(prefix="vocabulary-collector-") as folder:
            path = Path(folder) / "client_secrets.json"
            path.touch(mode=0o600)
            path.write_text(text, encoding="utf-8")
            yield path
        return
    path = _youtube3().profiles.config_dir().parent / "client_secrets.json"
    if not path.is_file():
        raise ConfigError(f"no OAuth client: set {CLIENT_SECRETS_VARIABLE} or YOUTUBE3_CLIENT_SECRETS_FILE, "
                          "or run youtube3 setup CLIENT_SECRETS.json")
    yield path


def _failure(error):
    """A description of a request failure without its URL or response body."""
    status = getattr(getattr(error, "resp", None), "status", None)
    if status is None:
        return type(error).__name__
    details = getattr(error, "error_details", None)
    reasons = [item["reason"] for item in details if isinstance(item, dict) and isinstance(item.get("reason"), str)] \
        if isinstance(details, list) else []
    return f"HTTP {status}" + (f" {reasons[0]}" if reasons else "")


def _request_errors():
    from google.auth.exceptions import GoogleAuthError
    from googleapiclient.errors import HttpError
    from httplib2 import HttpLib2Error
    return GoogleAuthError, HttpError, HttpLib2Error, OSError


def login(profile: str, config: Config, *, again: bool = False,
          environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Save a login for profile through youtube3's browser flow, and return its channel.

    An existing profile is replaced only with again, and youtube3 then keeps
    it unless the new login is for the same channel.
    """
    youtube3 = _youtube3()
    _check_name(profile)
    if youtube3.profiles.profile_path(profile).exists() and not again:
        raise ConfigError(f"profile {profile!r} already exists; use --again to log in again")
    with client_secrets_file(config, environ) as path:
        try:
            return youtube3.YoutubeClient(path, profile=profile, new_login=True).signed_in_channel()
        except youtube3.profiles.ProfileError as error:
            raise AuthenticationRequiredError(str(error)) from None
        except _request_errors() as error:
            raise RemoteError(f"the login failed ({_failure(error)})") from None


def import_profile(profile: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Save the youtube3 profile held in the environment, never over an existing one."""
    profiles = _youtube3().profiles
    _check_name(profile)
    text = (os.environ if environ is None else environ).get(PROFILE_JSON_VARIABLE)
    if not text:
        raise ConfigError(f"{PROFILE_JSON_VARIABLE} is not set")
    if profiles.profile_path(profile).exists():
        raise ConfigError(f"profile {profile!r} already exists")
    try:
        data = json.loads(text)
        channel, credentials = data["channel"], data["credentials"]
        valid = (all(isinstance(channel[key], str) for key in ("id", "title"))
                 and all(isinstance(credentials[key], str) and credentials[key]
                         for key in ("refresh_token", "client_id", "client_secret")))
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ConfigError(f"{PROFILE_JSON_VARIABLE} must hold the JSON text of a youtube3 profile with a refresh token")
    profiles.write(profile, channel, credentials)
    return {"id": channel["id"], "title": channel["title"]}


def open_client(profile: str | None) -> Any:
    """A read-only youtube3 client for a saved profile, and never a browser login.

    youtube3 falls back to its browser flow when a login cannot be refreshed.
    The client secrets path it would need is one that does not exist, so that
    fallback fails at once instead of waiting for a browser nobody watches.
    """
    youtube3 = _youtube3()
    if not profile:
        names = ", ".join(item["name"] for item in list_profiles()) or "none"
        raise ConfigError(f"choose the account with --profile or YOUTUBE3_PROFILE (saved profiles: {names})")
    state = saved_login(profile)
    if state != "ready":
        raise AuthenticationRequiredError(
            f"profile {profile!r}: {state}; run vocabulary-collector youtube login --profile {profile}")
    with tempfile.TemporaryDirectory(prefix="vocabulary-collector-") as folder:
        missing = Path(folder) / "no-interactive-login.json"
        try:
            client = youtube3.YoutubeClient(missing, profile=profile)
        except FileNotFoundError:
            raise AuthenticationRequiredError(
                f"profile {profile!r}: its login has expired or was revoked; run "
                f"vocabulary-collector youtube login --profile {profile} --again") from None
        except youtube3.profiles.ProfileError as error:
            raise AuthenticationRequiredError(str(error)) from None
        except _request_errors() as error:
            raise RemoteError(f"could not check the login ({_failure(error)})") from None
    client.youtube = ReadOnlyService(client.youtube)
    return client


# Collection


def _attempt(call, errors, sleep):
    for attempt in range(RETRIES + 1):
        try:
            return call()
        except errors as error:
            status = getattr(getattr(error, "resp", None), "status", None)
            transient = isinstance(error, OSError) if status is None else int(status) == 429 or int(status) >= 500
            if not transient or attempt == RETRIES:
                raise
            sleep(2 ** attempt)


def collect_likes(client: Any, *, now: datetime | None = None, progress: Callable[[str], None] | None = None,
                  sleep: Callable[[float], None] = time.sleep) -> Collection:
    """Retrieve every liked video of client's account, with its details, as a Collection.

    A failure part-way keeps what was retrieved and marks the collection
    partial. It is complete only when every page was read and YouTube's own
    total was reached.
    """
    from youtube3.likes import LIKES_PLAYLIST, liked_record

    errors = _request_errors()
    account = dict(client.signed_in_channel())
    records: list[dict[str, Any]] = []
    notes: list[str] = []
    total, token, exhausted = None, None, False
    while not exhausted:
        try:
            page = _attempt(lambda token=token: client.videos_in_playlist(LIKES_PLAYLIST, token), errors, sleep)
        except errors as error:
            if not records:
                raise RemoteError(f"could not read the liked videos ({_failure(error)})") from None
            notes.append(f"stopped after {len(records)} entries ({_failure(error)})")
            break
        records.extend(liked_record(item) for item in page.get("items", []))
        total = page.get("pageInfo", {}).get("totalResults", total)
        token = page.get("nextPageToken")
        exhausted = token is None
        if progress:
            progress(f"{len(records)} liked videos read")
    if not exhausted:
        completeness = "partial"
    elif total is None:
        completeness = "unknown"
        notes.append("YouTube gave no total to compare with")
    elif len(records) < total:
        completeness = "partial"
        notes.append(f"YouTube reports {total} liked videos but returned {len(records)}")
    else:
        completeness = "complete"
    collected_at = timestamp(now)
    collection = collect_records(records, collected_at=collected_at, origin="live", completeness=completeness,
                                 reported_total=total, notes=notes, account={"id": account["id"], "title": account["title"]})
    _add_details(client, collection, errors, sleep)
    return collection


def _add_details(client, collection, errors, sleep):
    wanted = [video for video in collection.videos if video.available]
    for start in range(0, len(wanted), DETAILS_PAGE):
        batch = wanted[start:start + DETAILS_PAGE]
        try:
            details = _attempt(lambda batch=batch: client.video_details([video.video_id for video in batch]), errors, sleep)
        except errors as error:
            collection.notes.append(f"no details for {len(wanted) - start} videos ({_failure(error)})")
            return
        for video in batch:
            apply_details(video, details.get(video.video_id), collection.collected_at)


def apply_details(video: Video, item: Any, at: str) -> None:
    """Add a videos.list item to video; None means that the API did not return the video."""
    video.metadata_at = at
    if item is None:
        video.metadata_status = NOT_RETURNED
        return
    if not isinstance(item, dict):
        raise DataError(f"video {video.video_id}: unexpected details")
    video.metadata_status = FETCHED
    snippet, content = item.get("snippet", {}), item.get("contentDetails", {})
    for name, key in (("title", "title"), ("description", "description"), ("channel_id", "channelId"),
                      ("channel_title", "channelTitle"), ("published_at", "publishedAt"), ("category_id", "categoryId"),
                      ("tags", "tags"), ("language", "defaultLanguage"), ("audio_language", "defaultAudioLanguage")):
        if key in snippet:
            setattr(video, name, snippet[key])
    video.duration = content.get("duration")
    if "caption" in content:
        video.has_captions = content["caption"] == "true"
    video.privacy = item.get("status", {}).get("privacyStatus")
