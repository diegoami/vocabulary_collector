import json
import sys
import types

import pytest

from vocabulary_collector import Workspace, load_config
from vocabulary_collector.config import CONFIG_VARIABLE, SETTINGS

# Synthetic data only: invented IDs, titles, channels and words.
UK, RU, EN, GONE = "ukVideo0001", "ruVideo0001", "enVideo0001", "goneVideo01"
CHANNEL = "UC" + "a" * 22


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """No test sees the real configuration, credentials, profiles or home folder."""
    for name in [variable for variable, _ in SETTINGS.values()] + [
            CONFIG_VARIABLE, "YOUTUBE_CLIENT_SECRETS", "YOUTUBE3_PROFILE_JSON"]:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    for name, folder in (("HOME", ""), ("USERPROFILE", ""), ("XDG_CONFIG_HOME", ".config"), ("APPDATA", ".config"),
                         ("XDG_DATA_HOME", "data"), ("LOCALAPPDATA", "data")):
        monkeypatch.setenv(name, str(home / folder))
    return home


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def liked(video_id, title, *, liked_at="2026-01-05T10:00:00Z", available=True, **fields):
    """A record as youtube3 likes export writes it."""
    return {"video_id": video_id, "item_id": f"item-{video_id}", "title": title,
            "channel_id": CHANNEL if available else None, "channel_title": "Example Channel" if available else None,
            "liked_at": liked_at, "published_at": "2025-12-01T00:00:00Z" if available else None,
            "thumbnail": None, "available": available, **fields}


DEFAULT = [
    liked(UK, "Їжа та її історія", liked_at="2026-01-04T10:00:00Z"),
    liked(RU, "Мы были в музее", liked_at="2026-01-03T10:00:00Z"),
    liked(EN, "A walk in the park", liked_at="2026-01-02T10:00:00Z"),
    liked(GONE, "Deleted video", liked_at="2026-01-01T10:00:00Z", available=False),
]


@pytest.fixture
def export(tmp_path):
    def write(videos=DEFAULT, at="2026-01-10T00:00:00+00:00", name="export.json", **extra):
        path = tmp_path / name
        path.write_text(json.dumps({"exported_at": at, "count": len(videos), "videos": videos, **extra}), encoding="utf-8")
        return path
    return write


@pytest.fixture
def space(tmp_path):
    """space() opens the same workspace again, as a new run would."""
    def open_workspace(**settings):
        return Workspace(load_config({"data_dir": tmp_path / "private", "language": "uk", **settings}))
    return open_workspace


SUMMARY = f"""# Example vocabulary

- Їжак — hedgehog
  > UK: У саду живе **їжак**.
  > EN: A hedgehog lives in the garden.
  > Source: youtube:{UK}
- Ліс / лісок — forest / small forest
  > UK: Ми йдемо в ліс.
  > EN: We are going to the forest.
  > Source: youtube:{UK}
- Річка — river
  > UK: Річка дуже широка.
  > EN: The river is very wide.
  > Source: user
"""


@pytest.fixture
def archive(tmp_path):
    folder = tmp_path / "archive"
    folder.mkdir()
    (folder / "SUMMARY.md").write_text(SUMMARY, encoding="utf-8")
    return folder


@pytest.fixture
def fake_ytdlp(monkeypatch):
    """Replace yt-dlp with canned answers: {video id: info dict, (warning, info dict) or exception}."""
    answers, options = {}, []

    class YoutubeDL:
        def __init__(self, given):
            options.append(given)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def extract_info(self, url, download):
            assert download is False
            answer = answers[url.split("v=")[-1]]
            if isinstance(answer, tuple):  # (warning, info)
                options[-1]["logger"].warning(answer[0])
                answer = answer[1]
            if isinstance(answer, Exception):
                raise answer
            return answer

    class DownloadError(Exception):
        pass

    module = types.ModuleType("yt_dlp")
    module.YoutubeDL = YoutubeDL
    module.utils = types.SimpleNamespace(DownloadError=DownloadError)
    module.answers, module.options = answers, options
    monkeypatch.setitem(sys.modules, "yt_dlp", module)
    return module
