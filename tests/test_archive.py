import json

import pytest
from conftest import EN, RU, SUMMARY, UK

from vocabulary_collector.archive import export as archive_export
from vocabulary_collector.archive.inventory import cross_reference, processing_status, video_ids
from vocabulary_collector.archive.markdown import parse_inbox, parse_summary, read_archive
from vocabulary_collector.errors import ConfigError, DataError


def files(folder):
    return {path.relative_to(folder): (path.read_bytes(), path.stat().st_mtime_ns) for path in folder.rglob("*")
            if path.is_file()}


def test_entries_are_read_as_written():
    result = parse_summary(SUMMARY, "uk", "en")
    assert result.problems == [] and len(result.entries) == 3
    entry = result.entries[1]
    assert (entry.headword, entry.translation) == ("Ліс / лісок", "forest / small forest")
    assert (entry.example, entry.example_translation) == ("Ми йдемо в ліс.", "We are going to the forest.")
    assert result.entries[0].example == "У саду живе **їжак**."


def test_the_labels_follow_the_languages():
    text = "- Haus — casa\n  > DE: Das Haus.\n  > IT: La casa.\n  > Source: user\n"
    assert parse_summary(text, "de", "it").problems == []
    assert parse_summary(text, "uk", "en").problems


def test_malformed_entries_are_kept_and_reported():
    result = parse_summary("- Слово\n  > UK: Одне.\n  > UK: Два.\nstray\n- Дім — house\n", "uk", "en")
    assert [entry.headword for entry in result.entries] == ["Слово", "Дім"]
    assert (3, "second example") in result.problems and (4, "unexpected line") in result.problems
    assert (1, "no translation") in result.problems and (5, "no source") in result.problems


def test_sources():
    assert video_ids(f"youtube:{UK}, youtube:{RU}") == [UK, RU]
    assert video_ids("user") == video_ids(None) == video_ids("youtube:tooshort") == video_ids(f"youtube:{UK}x") == []


def test_the_inbox_counts_waiting_sentences():
    text = (f"# Inbox\n```\nприклад **слова**\n```\n---\nодне **слово**\n## youtube:{RU} — 2026-01-01\n"
            "Тут **річка**.\nHere is a river.\nТут **ліс**.\n")
    assert parse_inbox(text) == {f"youtube:{RU}": 2}


def test_a_reference_is_not_proof_of_processing(archive):
    (archive / "TO_BE_ADDED.md").write_text(f"## youtube:{RU} — 2026-01-01\nТут **річка**.\n", encoding="utf-8")
    videos = cross_reference(*read_archive(archive, "uk", "en"))
    assert videos[UK].headwords == ["Їжак", "Ліс / лісок"]
    assert processing_status(videos[UK]) == "previously_referenced"
    assert processing_status(videos[RU]) == "partially_processed"
    assert processing_status(videos.get(EN)) == "unknown"
    assert processing_status(videos[UK], "fully_processed") == "fully_processed"


def test_a_folder_without_a_list_is_refused(tmp_path):
    with pytest.raises(DataError, match="SUMMARY.md does not exist"):
        read_archive(tmp_path, "uk", "en")


@pytest.fixture
def report(space, export, archive):
    space().import_likes(export())
    return space(repository=archive).report()


def test_a_proposal_leaves_the_archive_alone(report, archive, tmp_path):
    before = files(archive)
    proposals = archive_export.propose(report, archive)
    archive_export.stage(proposals, tmp_path / "staged", archive)
    assert files(archive) == before
    assert {item.status for item in proposals} == {"new"}
    assert sorted(path.suffix for path in (tmp_path / "staged").rglob("*.*")) == [".json", ".json", ".md"]


def test_only_curated_videos_are_proposed(report):
    texts = archive_export.curated_files(report)
    data = json.loads(texts["sources/youtube/videos.json"])
    assert [video["video_id"] for video in data["videos"]] == [UK]
    assert data["videos"][0]["vocabulary_entries"] == 2
    for text in texts.values():
        assert RU not in text and EN not in text and "liked" not in text and "generated_at" not in text


def test_the_preview_tells_changed_from_unchanged(report, archive):
    for proposal in archive_export.propose(report, archive):
        (archive / proposal.path).parent.mkdir(parents=True, exist_ok=True)
        (archive / proposal.path).write_text(proposal.text, encoding="utf-8")
    (archive / "sources/youtube/inventory.md").write_text("old\n", encoding="utf-8")
    proposals = {item.path: item for item in archive_export.propose(report, archive)}
    assert proposals["sources/youtube/videos.json"].status == "unchanged"
    changed = proposals["sources/youtube/inventory.md"]
    assert changed.status == "changed" and "-old" in changed.diff


def test_staging_inside_the_archive_is_refused(report, archive):
    proposals = archive_export.propose(report, archive)
    before = files(archive)
    with pytest.raises(ConfigError, match="outside the vocabulary archive"):
        archive_export.stage(proposals, archive / "new", archive)
    assert files(archive) == before
