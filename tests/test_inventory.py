import json

import pytest
from conftest import EN, GONE, RU, UK, liked

from vocabulary_collector import storage
from vocabulary_collector.errors import DataError
from vocabulary_collector.models import Video, duration_seconds
from vocabulary_collector.sources.youtube.inventory import Inventory, read_likes_export


def files(folder):
    return {path.relative_to(folder): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def test_importing_an_export(space, export):
    collection, changes = space().import_likes(export())
    assert (collection.retrieved, len(changes.added), collection.completeness) == (4, 4, "unknown")
    videos = space().inventory.videos
    assert videos[UK].title == "Їжа та її історія"
    assert videos[UK].url == f"https://www.youtube.com/watch?v={UK}"
    assert (videos[GONE].available, videos[GONE].unavailable_reason) == (False, "deleted")
    # An export has no descriptions: that is unknown, not empty.
    assert videos[UK].description is None and videos[UK].metadata_status == "not_requested"


def test_an_export_written_by_youtube3_itself(space, tmp_path):
    likes = pytest.importorskip("youtube3").likes

    class Client:
        def iterate_liked_videos(self):
            yield likes.liked_record({
                "id": "x", "contentDetails": {"videoId": UK},
                "snippet": {"title": "Їжа", "publishedAt": "2026-01-01T00:00:00Z", "videoOwnerChannelId": "UCx",
                            "videoOwnerChannelTitle": "Example"}})

    likes.export_liked_videos(Client(), tmp_path / "liked.json")
    space().import_likes(tmp_path / "liked.json")
    assert space().inventory.videos[UK].channel_title == "Example"


def test_importing_twice_changes_no_file(space, export, tmp_path):
    space().import_likes(export())
    before = files(tmp_path / "private")
    _, changes = space().import_likes(export())
    assert not (changes.added or changes.updated or changes.no_longer_liked)
    assert files(tmp_path / "private") == before


def test_duplicates_and_invalid_entries_are_counted(space, export):
    videos = [liked(UK, "New"), liked(UK, "Old"), {"title": "no id"}, "text"]
    collection, _ = space().import_likes(export(videos))
    assert (collection.retrieved, collection.duplicates, collection.invalid) == (4, 1, 2)
    assert collection.completeness == "partial"
    assert space().inventory.videos[UK].title == "New"


def test_a_count_that_does_not_match_is_partial(space, export):
    collection, _ = space().import_likes(export([liked(UK, "One")], count=5))
    assert collection.completeness == "partial"


def test_a_disappeared_video_is_kept_and_marked(space, export):
    space().import_likes(export())
    _, changes = space().import_likes(export([liked(UK, "Їжа та її історія")], at="2026-02-01T00:00:00Z"))
    assert set(changes.no_longer_liked) == {RU, EN, GONE}
    video = space().inventory.videos[RU]
    assert not video.currently_liked and video.title == "Мы были в музее"
    assert video.history[-1] == {"at": "2026-02-01T00:00:00+00:00", "field": "currently_liked", "old": True, "new": False}
    space().import_likes(export(at="2026-03-01T00:00:00Z"))
    assert space().inventory.videos[RU].currently_liked


def test_a_partial_collection_marks_nothing_as_gone(space, export):
    space().import_likes(export())
    _, changes = space().import_likes(export([liked(UK, "x")], at="2026-02-01T00:00:00Z", count=9))
    assert changes.no_longer_liked == [] and space().inventory.videos[RU].currently_liked


def test_metadata_survives_deletion(space, export):
    space().import_likes(export())
    space().import_likes(export([liked(UK, "Private video", available=False)], at="2026-02-01T00:00:00Z"))
    video = space().inventory.videos[UK]
    assert (video.title, video.channel_title) == ("Їжа та її історія", "Example Channel")
    assert (video.available, video.unavailable_reason) == (False, "private")
    space().import_likes(export([liked(UK, "Back")], at="2026-03-01T00:00:00Z"))
    video = space().inventory.videos[UK]
    assert (video.title, video.available, video.unavailable_reason) == ("Back", True, None)


def test_a_new_title_is_kept_with_the_old_one_in_the_history(space, export):
    space().import_likes(export())
    space().import_likes(export([liked(UK, "Нова назва")], at="2026-02-01T00:00:00Z"))
    video = space().inventory.videos[UK]
    assert video.title == "Нова назва"
    assert {"at": "2026-02-01T00:00:00+00:00", "field": "title", "old": "Їжа та її історія", "new": "Нова назва"} in video.history


def test_an_older_export_only_fills_gaps(space, export):
    space().import_likes(export([liked(UK, "Current"), liked(GONE, "Deleted video", available=False)], at="2026-02-01T00:00:00Z"))
    older = [liked(UK, "Former"), liked(EN, "Only then"), liked(GONE, "Its real title")]
    space().import_likes(export(older, at="2026-01-01T00:00:00Z"))
    inventory = space().inventory
    assert inventory.videos[UK].title == "Current" and inventory.videos[UK].first_seen_at.startswith("2026-01-01")
    assert not inventory.videos[EN].currently_liked
    assert (inventory.videos[GONE].title, inventory.videos[GONE].available) == ("Its real title", False)
    assert inventory.last_collection["collected_at"].startswith("2026-02-01")


def test_another_account_is_refused(space, export):
    first = read_likes_export(export())
    first.account = {"id": "UC1", "title": "One"}
    space().store(first)
    second = read_likes_export(export([liked(RU, "x")], at="2026-02-01T00:00:00Z"))
    second.account = {"id": "UC2", "title": "Two"}
    with pytest.raises(DataError, match="another data directory"):
        space().store(second)
    assert len(space().inventory.videos) == 4


def test_each_collection_keeps_a_snapshot(space, export, tmp_path):
    space().import_likes(export())
    space().import_likes(export([liked(UK, "x")], at="2026-02-01T00:00:00Z"))
    snapshots = sorted((tmp_path / "private/youtube/snapshots").iterdir())
    assert [path.name for path in snapshots] == ["likes-20260110T000000Z.json", "likes-20260201T000000Z.json"]
    assert len(json.loads(snapshots[0].read_text(encoding="utf-8"))["videos"]) == 4


def test_an_interrupted_write_keeps_the_previous_file(space, export, monkeypatch):
    space().import_likes(export())
    current = space()
    before = current.inventory_path.read_bytes()

    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(storage.os, "replace", fail)
    with pytest.raises(OSError):
        current.inventory.save(current.inventory_path)
    assert current.inventory_path.read_bytes() == before
    assert [path.name for path in current.inventory_path.parent.iterdir()] == ["inventory.json"]


@pytest.mark.parametrize("text", ["[]", "{", '{"videos": 3}'])
def test_a_file_that_is_no_export_is_refused(tmp_path, text):
    path = tmp_path / "bad.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DataError):
        read_likes_export(path)


def test_a_newer_schema_is_not_overwritten(space, export):
    space().import_likes(export())
    path = space().inventory_path
    path.write_text(path.read_text(encoding="utf-8").replace('"schema_version": 1', '"schema_version": 2'), encoding="utf-8")
    with pytest.raises(DataError, match="schema 2"):
        Inventory.load(path)


@pytest.mark.parametrize("value, seconds", [
    ("PT1H2M3S", 3723), ("PT45S", 45), ("P1DT1M", 86460), ("P0D", 0), ("PT0S", 0), (None, None), ("", None), ("P", None)])
def test_durations(value, seconds):
    assert duration_seconds(value) == seconds
    assert Video(UK, duration=value).duration_seconds == seconds
