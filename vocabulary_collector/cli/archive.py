"""vocabulary-collector archive ..."""

from ..archive.export import propose, stage
from ..archive.inventory import cross_reference
from ..archive.markdown import read_archive
from ..config import check_private
from .common import add_settings, config, workspace


def add_commands(commands):
    parser = commands.add_parser("archive", help="an external vocabulary archive, read only")
    actions = parser.add_subparsers(dest="action", required=True)
    shared = ("language", "translation_language", "repository")
    text = "Count the entries of an archive and the videos they come from."
    command = actions.add_parser("inspect", help=text, description=text)
    add_settings(command, *shared)
    command.set_defaults(run=inspect)
    text = "Stage curated YouTube data outside the archive and show how it differs. Never writes to the archive."
    command = actions.add_parser("export", help=text, description=text)
    add_settings(command, *shared, "export_dir", "youtube_subtitles_dir")
    command.add_argument("--dry-run", action="store_true", help="only show the differences; stage nothing")
    command.set_defaults(run=export)


def inspect(args):
    settings = config(args)
    vocabulary, waiting = read_archive(settings.require("repository"), settings.require("language"),
                                       settings.translation_language)
    videos = cross_reference(vocabulary, waiting)
    print(f"{len(vocabulary.entries)} entries, {sum(len(video.entries) for video in videos.values())} "
          f"from {len(videos)} YouTube videos")
    for video_id, video in sorted(videos.items(), key=lambda item: -len(item[1].entries)):
        print(f"  {video_id}: {len(video.entries)} entries, {video.waiting} waiting in the inbox")
    for line, problem in vocabulary.problems:
        print(f"  line {line}: {problem}")


def export(args):
    space = workspace(args)
    repository = space.config.require("repository")
    proposals = propose(space.report(), repository)
    for proposal in proposals:
        print(f"{proposal.status}: {proposal.path}")
        print(proposal.diff, end="")
    if args.dry_run:
        print("Dry run: nothing was staged.")
        return
    folder = check_private(space.config.export_dir, "export_dir") / f"archive-{space.config.language}"
    stage(proposals, folder, repository)
    print(f"Staged in {folder}. The archive was not changed.")
