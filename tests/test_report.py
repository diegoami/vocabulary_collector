import csv
import json

import pytest
from conftest import EN, GONE, RU, UK, liked

from vocabulary_collector.errors import ConfigError
from vocabulary_collector.report import render_markdown
from vocabulary_collector.sources.youtube.subtitles import SubtitleRecord


def test_the_figures(space, export, archive):
    space().import_likes(export())
    current = space(repository=archive)
    current.overrides.add_rule("title", "walk")
    current.subtitles.set(UK, "uk", SubtitleRecord(status="available", origin="manual", track_language="uk", tracks=[
        {"language": "uk", "origin": "manual", "formats": ["vtt"]}]))
    current.inventory.videos[UK].duration = "PT1H0M5S"
    report = current.report()
    collection = report["collection"]
    assert (collection["retrieved"], collection["unique"], collection["completeness"]) == (4, 4, "unknown")
    assert collection["classifications"] == {"target": 1, "predominantly_target": 0, "mixed": 0, "other": 1, "unknown": 1}
    assert (collection["excluded"], collection["unavailable"], collection["channels"]) == (1, 1, 1)
    assert collection["learning_duration_seconds"] == 3605
    assert report["subtitles"]["human_made"] == 1 and report["subtitles"]["statuses"]["available"] == 1
    assert report["vocabulary"]["entries_from_videos"] == 2 and report["vocabulary"]["awaiting_extraction"] == 0
    rows = {row["video_id"]: row for row in report["videos"]}
    assert rows[UK]["headwords"] == ["Їжак", "Ліс / лісок"] and rows[UK]["worth_processing"]
    assert rows[EN]["excluded"] and not rows[EN]["needs_review"]


def test_unknown_figures_are_not_zero(space, export):
    space().import_likes(export())
    report = space().report()
    assert report["vocabulary"] is None and report["videos"][0]["vocabulary_entries"] is None
    assert report["collection"]["learning_duration_seconds"] is None
    text = render_markdown(report)
    assert "not known to be complete" in text and "No vocabulary archive is configured" in text


def test_a_video_the_archive_knows_and_the_inventory_does_not(space, export, archive):
    space().import_likes(export([liked(RU, "Мы")]))
    assert space(repository=archive).report()["vocabulary"]["referenced_videos_not_in_inventory"] == [UK]


def test_the_files(space, export, tmp_path):
    space().import_likes(export())
    paths = space().write_reports(space().report())
    assert [path.name for path in paths] == ["inventory-uk.md", "inventory-uk.json", "inventory-uk.csv", "channels-uk.csv"]
    assert all(path.is_relative_to(tmp_path / "private") for path in paths)
    with open(paths[2], encoding="utf-8", newline="") as file:
        assert [row["video_id"] for row in csv.DictReader(file)] == [UK, RU, EN, GONE]
    assert len(json.loads(paths[1].read_text(encoding="utf-8"))["videos"]) == 4
    assert f"(https://www.youtube.com/watch?v={UK})" in paths[0].read_text(encoding="utf-8")


def test_reports_are_refused_inside_a_repository(space, export, tmp_path):
    space().import_likes(export())
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(ConfigError, match="inside the Git repository"):
        space().write_reports(space().report(), tmp_path / "repo")


def test_hostile_titles_stay_text(space, export):
    title = "=HYPERLINK(\"x\") | [ї](javascript:x) <b>\nнове"
    space().import_likes(export([liked(UK, title)]))
    current = space()
    markdown = render_markdown(current.report())
    row = next(line for line in markdown.splitlines() if UK in line)
    assert "\\| \\[ї\\](javascript:x) \\<b\\> нове" in row
    paths = current.write_reports(current.report())
    with open(paths[2], encoding="utf-8", newline="") as file:
        assert next(csv.DictReader(file))["title"] == f"'{title}"
    assert json.loads(paths[1].read_text(encoding="utf-8"))["videos"][0]["title"] == title
