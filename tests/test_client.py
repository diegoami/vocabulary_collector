import json

import pytest
from conftest import CHANNEL, EN, GONE, UK

from vocabulary_collector import load_config
from vocabulary_collector.errors import AuthenticationRequiredError, ConfigError, ReadOnlyError, RemoteError
from vocabulary_collector.sources.youtube import client

youtube3 = pytest.importorskip("youtube3")
from googleapiclient.discovery import build  # noqa: E402
from googleapiclient.http import HttpMockSequence  # noqa: E402

OWNER = {"items": [{"id": CHANNEL, "snippet": {"title": "Learner"}}]}
SECRET = "synthetic-secret-value"
INLINE = json.dumps({"installed": {
    "client_id": "id.example", "client_secret": SECRET, "auth_uri": "https://example.com/a",
    "token_uri": "https://example.com/t", "redirect_uris": ["http://localhost"]}})
PROFILE = json.dumps({"channel": {"id": CHANNEL, "title": "Learner"}, "credentials": {
    "token": SECRET, "refresh_token": SECRET, "client_id": "id.example", "client_secret": SECRET,
    "expiry": "2020-01-01T00:00:00Z"}})


def item(video_id, title="Їжа", available=True):
    snippet = {"title": title, "publishedAt": "2026-01-01T00:00:00Z", "resourceId": {"videoId": video_id}}
    if available:
        snippet |= {"videoOwnerChannelId": CHANNEL, "videoOwnerChannelTitle": "Example"}
    return {"id": f"i-{video_id}", "snippet": snippet, "contentDetails": {"videoId": video_id}}


def page(items, total, token=None):
    return {"items": items, "pageInfo": {"totalResults": total}, **({"nextPageToken": token} if token else {})}


def details(video_id, **snippet):
    return {"items": [{"id": video_id, "snippet": {"title": "Їжа", "description": "", **snippet},
                       "contentDetails": {"duration": "PT2M", "caption": "true"}, "status": {"privacyStatus": "public"}}]}


def fake(*responses):
    """A youtube3 client over canned responses: the requests are the real ones."""
    http = HttpMockSequence([({"status": str(status)}, json.dumps(body)) for status, body in
                             (r if isinstance(r, tuple) else (200, r) for r in responses)])
    youtube = youtube3.YoutubeClient(service=build("youtube", "v3", http=http, developerKey="test"))
    youtube.youtube = client.ReadOnlyService(youtube.youtube)
    return youtube, http


def collect(*responses):
    youtube, http = fake(OWNER, *responses)
    return client.collect_likes(youtube, sleep=lambda _: None), http


def test_a_complete_collection_with_details():
    collection, http = collect(page([item(UK)], 2, "next"), page([item(GONE, "Deleted video", False)], 2),
                               details(UK, defaultAudioLanguage="uk"))
    assert (collection.completeness, collection.retrieved, collection.account["id"]) == ("complete", 2, CHANNEL)
    video, gone = collection.videos
    assert (video.audio_language, video.duration_seconds, video.has_captions, video.privacy) == ("uk", 120, True, "public")
    # Provided empty, not provided, and never asked are three different things.
    assert (video.description, video.tags, video.metadata_status) == ("", None, "fetched")
    assert (gone.available, gone.metadata_status) == (False, "not_requested")
    assert all(method == "GET" for _, method, _, _ in http.request_sequence)


def test_fewer_videos_than_youtube_reports_is_partial():
    collection, _ = collect(page([item(UK)], 9), details(UK))
    assert collection.completeness == "partial" and "9" in collection.notes[0]


def test_no_total_is_unknown():
    collection, _ = collect({"items": [item(UK)]}, details(UK))
    assert collection.completeness == "unknown"


def test_a_failure_part_way_keeps_what_was_read():
    denied = {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}}
    collection, _ = collect(page([item(UK)], 2, "next"), (403, denied), details(UK))
    assert collection.completeness == "partial" and len(collection.videos) == 1
    assert "HTTP 403 quotaExceeded" in collection.notes[0]


def test_a_transient_failure_is_retried():
    collection, _ = collect((503, {}), page([item(UK)], 1), details(UK))
    assert collection.completeness == "complete"


def test_nothing_read_is_an_error_without_the_request_url():
    with pytest.raises(RemoteError) as error:
        collect((403, {}))
    assert "http" not in str(error.value).lower().replace("http 403", "")


def test_missing_details_are_reported():
    collection, _ = collect(page([item(UK), item(EN)], 2), (403, {}))
    assert collection.completeness == "complete"
    assert "no details for 2 videos" in collection.notes[0]


@pytest.mark.parametrize("write", [
    lambda c: c.like_video(UK), lambda c: c.subscribe_channel(CHANNEL),
    lambda c: c.update_snippet(UK, {}), lambda c: c.create_playlist("x", apply=True),
    lambda c: c.youtube.videos().rate(id=UK, rating="none"), lambda c: c.youtube.playlistItems().delete(id="x"),
])
def test_nothing_can_change_the_account(write):
    youtube, http = fake(OWNER)
    with pytest.raises(ReadOnlyError):
        write(youtube)
    assert all(method == "GET" for _, method, _, _ in http.request_sequence)


# Profiles and credentials


def test_an_account_is_never_chosen_silently(monkeypatch):
    monkeypatch.setenv("YOUTUBE3_PROFILE_JSON", PROFILE)
    client.import_profile("learning")
    with pytest.raises(ConfigError, match="saved profiles: learning"):
        client.open_client(None)


def test_a_missing_profile_asks_for_a_login():
    with pytest.raises(AuthenticationRequiredError, match="youtube login --profile nobody"):
        client.open_client("nobody")


def test_an_expired_login_never_opens_a_browser(monkeypatch):
    from google.auth.exceptions import RefreshError
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    def refuse(self, request):
        raise RefreshError("revoked")
    monkeypatch.setattr(Credentials, "refresh", refuse)
    monkeypatch.setattr(InstalledAppFlow, "run_local_server", lambda *a, **k: pytest.fail("a browser login started"))
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRETS", INLINE)
    monkeypatch.setenv("YOUTUBE3_PROFILE_JSON", PROFILE)
    client.import_profile("learning")
    with pytest.raises(AuthenticationRequiredError, match="--again"):
        client.open_client("learning")


def test_an_opened_client_can_only_read(monkeypatch):
    monkeypatch.setenv("YOUTUBE3_PROFILE_JSON", PROFILE)
    client.import_profile("learning")
    service = build("youtube", "v3", http=HttpMockSequence([({"status": "200"}, json.dumps(OWNER))]), developerKey="test")
    monkeypatch.setattr(youtube3.YoutubeClient, "_build", staticmethod(lambda credentials: service))
    monkeypatch.setattr("google.oauth2.credentials.Credentials.refresh", lambda self, request: None)
    with pytest.raises(ReadOnlyError):
        client.open_client("learning").like_video(UK)


def test_import_profile_never_replaces_one(monkeypatch):
    monkeypatch.setenv("YOUTUBE3_PROFILE_JSON", PROFILE)
    assert client.import_profile("learning")["title"] == "Learner"
    assert client.saved_login("learning") == "ready"
    with pytest.raises(ConfigError, match="already exists"):
        client.import_profile("learning")
    with pytest.raises(ConfigError, match="already exists"):
        client.login("learning", load_config())


@pytest.mark.parametrize("text", ["{", "[]", '{"channel": {}, "credentials": {}}', json.dumps({"token": SECRET})])
def test_a_bad_profile_is_refused_without_showing_it(monkeypatch, text):
    monkeypatch.setenv("YOUTUBE3_PROFILE_JSON", text)
    with pytest.raises(ConfigError) as error:
        client.import_profile("learning")
    assert SECRET not in str(error.value)


def test_inline_client_secrets_exist_as_a_file_only_during_the_login():
    with client.client_secrets_file(load_config(), {"YOUTUBE_CLIENT_SECRETS": INLINE}) as path:
        assert json.loads(path.read_text(encoding="utf-8"))["installed"]["client_secret"] == SECRET
    assert not path.exists()


def test_login_uses_the_inline_client(monkeypatch):
    seen = {}

    class Client:
        def __init__(self, path, *, profile, new_login):
            seen.update(text=path.read_text(encoding="utf-8"), profile=profile, new_login=new_login)

        def signed_in_channel(self):
            return {"id": CHANNEL, "title": "Learner"}
    monkeypatch.setattr(youtube3, "YoutubeClient", Client)
    client.login("learning", load_config(), environ={"YOUTUBE_CLIENT_SECRETS": INLINE})
    assert seen == {"text": INLINE, "profile": "learning", "new_login": True}


def test_a_configured_file_wins_over_the_inline_client(tmp_path):
    file = tmp_path / "secrets.json"
    file.write_text("{}", encoding="utf-8")
    config = load_config({"youtube_client_secrets_file": file})
    with client.client_secrets_file(config, {"YOUTUBE_CLIENT_SECRETS": INLINE}) as path:
        assert path == file


@pytest.mark.parametrize("text", [SECRET, json.dumps({"web": {"client_secret": SECRET}}), '{"installed": 3}'])
def test_bad_client_secrets_are_refused_without_showing_them(text):
    with pytest.raises(ConfigError) as error:
        client.inline_client_secrets({"YOUTUBE_CLIENT_SECRETS": text})
    assert SECRET not in str(error.value)
