"""The private working directory: where each document lives, and the operations that span them."""

from datetime import datetime
from pathlib import Path
from typing import Any

from .archive.inventory import VideoVocabulary, cross_reference
from .archive.markdown import read_archive
from .config import Config, check_private
from .errors import ConfigError
from .models import Collection
from .report import build_report, write_reports
from .sources.youtube.classification import LEARNABLE, UNKNOWN, Classification, classify
from .sources.youtube.inventory import Changes, Inventory, read_likes_export, write_snapshot
from .sources.youtube.overrides import Overrides
from .sources.youtube.subtitles import SubtitleState


class Workspace:
    """Everything the collector knows, loaded from the folders a Config names.

        youtube/snapshots/                 each collection as it was retrieved
        youtube/metadata/inventory.json    the merged videos and their history
        youtube/state/overrides.json       manual decisions, never written by a refresh
        youtube/state/subtitles.json       local subtitle state
        youtube/subtitles/                 subtitle files
        youtube/reports/                   generated reports
        exports/                           staged archive proposals
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.youtube = check_private(config.data_dir, "data_dir") / "youtube"
        self.subtitles_dir = check_private(config.youtube_subtitles_dir, "youtube_subtitles_dir")
        self.inventory_path = self.youtube / "metadata" / "inventory.json"
        self.overrides_path = self.youtube / "state" / "overrides.json"
        self.subtitles_path = self.youtube / "state" / "subtitles.json"
        self.inventory = Inventory.load(self.inventory_path)
        self.overrides = Overrides.load(self.overrides_path)
        self.subtitles = SubtitleState.load(self.subtitles_path)

    def store(self, collection: Collection) -> Changes:
        """Merge a collection, keep its snapshot, and return the Changes."""
        changes = self.inventory.merge(collection)
        write_snapshot(self.youtube / "snapshots", collection)
        self.inventory.save(self.inventory_path)
        return changes

    def import_likes(self, path: str | Path) -> tuple[Collection, Changes]:
        """Import a youtube3 likes export: (Collection, Changes)."""
        collection = read_likes_export(path)
        return collection, self.store(collection)

    def transcript(self, video_id: str, language: str) -> str | None:
        path = self.subtitles.get(video_id, language).path(self.subtitles_dir)
        return path.read_text(encoding="utf-8", errors="replace") if path else None

    def classify(self) -> dict[str, Classification]:
        """{video ID: Classification} for the configured target language."""
        language = self.config.require("language")
        return {
            video.video_id: classify(
                video, language, tracks=self.subtitles.get(video.video_id, language).tracks,
                transcript=self.transcript(video.video_id, language),
                override=self.overrides.classification(video.video_id, language),
            )
            for video in self.inventory.videos.values()
        }

    def learning_videos(self, *, include_unknown: bool = False) -> list[str]:
        """The available, not excluded videos worth learning from, newest like first."""
        wanted = (*LEARNABLE, UNKNOWN) if include_unknown else LEARNABLE
        classes = self.classify()
        videos = [video for video in self.inventory.videos.values()
                  if video.available is not False and classes[video.video_id].classification in wanted
                  and self.overrides.exclusion(video) is None]
        return [video.video_id for video in sorted(videos, key=lambda video: video.liked_at or "", reverse=True)]

    def references(self) -> dict[str, VideoVocabulary] | None:
        """The archive's use of each video, or None when no archive is configured."""
        if self.config.repository is None:
            return None
        return cross_reference(*read_archive(self.config.repository, self.config.require("language"),
                                             self.config.translation_language))

    def report(self, *, now: datetime | None = None) -> dict[str, Any]:
        if not self.inventory.videos:
            raise ConfigError("the inventory is empty: import a likes export or collect first")
        return build_report(self.inventory, self.classify(), self.overrides, self.subtitles, self.references(),
                            self.config.require("language"), self.subtitles_dir, now=now)

    def write_reports(self, report: dict[str, Any], folder: str | Path | None = None) -> list[Path]:
        folder = check_private(Path(folder or self.youtube / "reports"), "report folder")
        return write_reports(report, folder)
