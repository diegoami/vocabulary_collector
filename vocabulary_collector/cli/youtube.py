"""vocabulary-collector youtube ..."""

from collections import Counter

from ..errors import ConfigError
from ..sources.youtube import client, subtitles
from ..sources.youtube.classification import CLASSIFICATIONS
from ..sources.youtube.overrides import PROCESSING, RULE_FIELDS
from .common import add_settings, config, print_collection, workspace


def add_commands(commands):
    parser = commands.add_parser("youtube", help="liked videos and subtitles")
    actions = parser.add_subparsers(dest="action", required=True)

    def add(name, run, text, *settings):
        command = actions.add_parser(name, help=text, description=text)
        add_settings(command, *settings)
        command.set_defaults(run=run)
        return command

    command = add("inventory", inventory, "Import a youtube3 likes export, offline.", "language")
    command.add_argument("--from", dest="youtube_likes_file", help="the likes export (YOUTUBE3_LIKES_FILE)")
    add("collect", collect, "Read the liked videos of a youtube3 profile. Never changes the account.",
        "language", "youtube_profile")
    command = add("classify", classify, "Show the languages of the collected videos.", "language")
    command.add_argument("--review", action="store_true", help="list the videos a person should check, with the evidence")
    command = add("override", override, "Record a decision about videos. Refreshes keep it.", "language")
    command.add_argument("videos", nargs="+", metavar="VIDEO_ID", help="put -- before an ID that starts with -")
    command.add_argument("--classification", choices=CLASSIFICATIONS, help="for the target language")
    command.add_argument("--processing", choices=PROCESSING, help="how far its vocabulary was processed")
    choice = command.add_mutually_exclusive_group()
    choice.add_argument("--exclude", dest="excluded", action="store_true", default=None)
    choice.add_argument("--include", dest="excluded", action="store_false", help="keep it whatever the rules say")
    command.add_argument("--note")
    command = add("exclude", exclude, "Add a rule that excludes matching videos, such as a course.")
    command.add_argument("--field", choices=RULE_FIELDS, required=True)
    command.add_argument("--contains", required=True, help="text to find, ignoring case")
    command.add_argument("--reason")
    command = add("subtitles", run_subtitles, "Preview, discover or download subtitles. Never downloads media.",
                  "language", "youtube_subtitles_dir")
    mode = command.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="list the selection without any request (default)")
    mode.add_argument("--discover", action="store_true", help="check which tracks exist, without downloading them")
    mode.add_argument("--apply", action="store_true", help="download the subtitle files")
    command.add_argument("--video", action="append", help="only this video ID (repeatable)")
    command.add_argument("--limit", type=int, help="at most this many videos")
    command.add_argument("--manual-only", action="store_true", help="no automatic transcripts")
    command.add_argument("--include-unknown", action="store_true", help="also videos of unknown language")
    command.add_argument("--recheck", action="store_true", help="also videos with a final answer or used-up retries")
    add("report", report, "Write the Markdown, JSON and CSV reports, offline.",
        "language", "translation_language", "repository", "youtube_subtitles_dir")
    command = add("login", login, "Log in in the browser and save a youtube3 profile.",
                  "youtube_profile", "youtube_client_secrets_file")
    command.add_argument("--again", action="store_true", help="replace the login of an existing profile")
    add("import-profile", import_profile, "Save the profile in YOUTUBE3_PROFILE_JSON, for a cloud environment.",
        "youtube_profile")


def inventory(args):
    space = workspace(args)
    print_collection(*space.import_likes(space.config.require("youtube_likes_file")))
    _print_classes(space)


def collect(args):
    space = workspace(args)
    youtube = client.open_client(space.config.youtube_profile)
    channel = youtube.signed_in_channel()
    print(f"Signed in as {channel['title']} ({channel['id']}), reading only")
    collection = client.collect_likes(youtube, progress=print)
    print_collection(collection, space.store(collection))
    _print_classes(space)
    if collection.completeness == "partial":
        raise SystemExit(3)


def _print_classes(space):
    if space.config.language:
        counts = Counter(item.classification for item in space.classify().values())
        print(f"Language {space.config.language}: "
              + ", ".join(f"{counts[name]} {name.replace('_', ' ')}" for name in CLASSIFICATIONS))


def classify(args):
    space = workspace(args)
    space.config.require("language")
    _print_classes(space)
    if not args.review:
        return
    for video_id, item in space.classify().items():
        video = space.inventory.videos[video_id]
        if item.needs_review and video.available is not False and space.overrides.exclusion(video) is None:
            signals = "; ".join(f"{found['signal']}: {', '.join(found['languages'])}" for found in item.evidence)
            print(f"{video_id} {item.classification} {item.confidence:.2f} {video.title or '(no title)'}"
                  f" [{signals or 'no evidence'}]")


def override(args):
    space = workspace(args)
    if all(value is None for value in (args.classification, args.processing, args.excluded, args.note)):
        raise ConfigError("nothing to record: use --classification, --processing, --exclude, --include or --note")
    language = space.config.require("language") if args.classification else None
    for video_id in args.videos:
        space.overrides.set(video_id, language=language, classification=args.classification,
                            excluded=args.excluded, processing=args.processing, note=args.note)
    space.overrides.save(space.overrides_path)
    print(f"Recorded for {len(args.videos)} videos in {space.overrides_path}")


def exclude(args):
    space = workspace(args)
    rule = space.overrides.add_rule(args.field, args.contains, args.reason)
    space.overrides.save(space.overrides_path)
    matches = sum(rule.matches(video) for video in space.inventory.videos.values())
    print(f"Rule saved in {space.overrides_path}; it matches {matches} collected videos")


def run_subtitles(args):
    space = workspace(args)
    language = space.config.require("language")
    if args.limit is not None and args.limit < 1:
        raise ConfigError("--limit must be at least 1")
    if args.video:
        missing = [video_id for video_id in args.video if video_id not in space.inventory.videos]
        if missing:
            raise ConfigError(f"not in the inventory: {', '.join(missing)}")
        candidates = list(dict.fromkeys(args.video))
    else:
        candidates = space.learning_videos(include_unknown=args.include_unknown)
    selected = subtitles.pending(candidates, space.subtitles, language, space.subtitles_dir,
                                 discover=args.discover, recheck=args.recheck)[:args.limit]
    print(f"{len(candidates)} videos match, {len(selected)} selected; folder: {space.subtitles_dir}")
    if not (args.discover or args.apply):
        for video_id in selected:
            record = space.subtitles.get(video_id, language)
            print(f"  {video_id} {record.status} {space.inventory.videos[video_id].title or ''}".rstrip())
        print("Preview only: nothing was requested. Use --discover to check tracks or --apply to download.")
        return

    def progress(video_id, record):
        detail = record.file or record.reason or record.origin
        print(f"  {video_id} {record.status}" + (f" ({detail})" if detail else ""))

    if args.discover:
        result = subtitles.discover(selected, space.subtitles, space.subtitles_path, language, progress=progress)
    else:
        result = subtitles.retrieve(selected, space.subtitles, space.subtitles_path, language, space.subtitles_dir,
                                    automatic=not args.manual_only, progress=progress)
    counts = Counter(result.processed.values())
    print(", ".join(f"{count} {status.replace('_', ' ')}" for status, count in counts.items()) or "Nothing done")
    if result.blocked:
        print(f"Stopped: {subtitles.BLOCKED}. {len(result.remaining)} videos remain; run again later to resume.")
    if result.blocked or counts[subtitles.FAILED]:
        raise SystemExit(3)


def report(args):
    space = workspace(args)
    built = space.report()
    for path in space.write_reports(built):
        print(path)


def login(args):
    settings = config(args)
    channel = client.login(settings.require("youtube_profile"), settings, again=args.again)
    print(f"{settings.youtube_profile}: {channel['title']} ({channel['id']})")


def import_profile(args):
    settings = config(args)
    channel = client.import_profile(settings.require("youtube_profile"))
    print(f"{settings.youtube_profile}: {channel['title']} ({channel['id']}), as recorded in the profile. "
          "Collecting checks it against the account.")
