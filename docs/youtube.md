# YouTube

Requires youtube3 2.11.0 or later, the first release with
`download.plan_subtitles` and `download.download_subtitles`. Subtitles need its
`download` extra (yt-dlp, and a JavaScript runtime such as Deno or Node).

## Logging in

You need a desktop-app OAuth client from the Google Cloud console with the
YouTube Data API v3 enabled.

If youtube3 already has a profile for the account, use it as it is:

```bash
youtube3 profiles list
vocabulary-collector youtube collect --profile NAME
```

Otherwise save one. The browser asks which account or brand channel to use:

```bash
vocabulary-collector youtube login --profile NAME --client-secrets client_secrets.json
```

With the client's JSON in `YOUTUBE_CLIENT_SECRETS`, leave out
`--client-secrets`. The result is an ordinary youtube3 profile. An existing
one is replaced only with `--again`, and only by a login for the same channel.

After that, collecting is unattended: youtube3 refreshes the login. If it was
revoked or has expired, the collector stops with an error and never opens a
browser. Google expires the logins of an OAuth app in *Testing* status after
seven days; publish the app to *Production* to avoid that.

### In a cloud environment

Log in on your own computer, then store the content of
`~/.config/youtube3/profiles/NAME.json` as `YOUTUBE3_PROFILE_JSON` in the
environment, and run once per container:

```bash
vocabulary-collector youtube import-profile --profile NAME
```

That file is a full login to the YouTube account, with permission to change it.
Everyone who can use or edit the environment can read it. Remove access at
<https://myaccount.google.com/permissions>.

### Read only

youtube3 requests the scopes `youtube` and `youtube.force-ssl`, which allow
writing, and has no read-only option. The collector therefore replaces the
client's API service with one that offers only `list` methods: a rating, an
insert, an update or a delete raises before any request is made.

## Collecting

`youtube collect` reads the whole likes playlist, then the details of the
available videos. It costs one quota unit per 50 videos for each of the two, of
10,000 a day by default.

A collection is

- **complete** when every page was read and YouTube's own total was reached;
- **partial** when a request failed or fewer videos came back than YouTube
  reports. What was read is kept, and the exit status is 3;
- **unknown** when there is nothing to compare with. That is always so for an
  export, which does not record the account's total.

YouTube is known to stop listing very long playlists early, which shows up as
partial. An export has the ID, title, channel, dates, thumbnail and
availability only; duration, description, tags, category (as an ID), languages
and privacy need a live collection.

## Languages

Evidence, strongest first: the automatic caption track, the declared audio
language, the transcript once downloaded; then the title, the description and
the metadata language. A manual caption track may be a translation, so it only
counts when there is nothing else.

| class | meaning |
|---|---|
| `target` | only the target language |
| `predominantly_target` | at least 70% of the distinctive letters and words |
| `mixed` | less than that, or sources that contradict each other |
| `other` | another language |
| `unknown` | no evidence |

Letters tell Ukrainian (ї є ґ і) from Russian (ы э ъ ё), as do some common
words (чому, що; что, между). An English title counts as `other` only when
nothing else was written or declared, because videos in any language get one;
a declared audio language corrects it. A title without any of these proves
nothing, so some videos stay `unknown` until a live
collection or discovery adds evidence. The confidence values are a ranking, not
a probability. `classify --review` lists the uncertain videos, `override`
settles them. The 70% and the other thresholds are not calibrated on real data.

Rules added with `youtube exclude` leave matching videos out of the learning
inventory; they stay in the data. `override --include` exempts one video.

## Subtitles

- `youtube subtitles` previews, without a request.
- `--discover` records every track: manual, automatic, or translated.
- `--apply` downloads one file per video through youtube3: a manual track, else
  the automatic transcript. Never a translation, never media.

Without discovery, `--apply` asks for exactly the target language code.
Discovery also finds variants such as `uk-UA`.

| state | tried again by later runs |
|---|---|
| `not_checked`, `available` | yes |
| `downloaded` | only if the file is gone |
| `failed` | yes, three attempts in all |
| `unavailable`, `video_unavailable`, `authentication_required` | with `--recheck` |

Runs pause five seconds between videos and stop at a rate limit or bot
challenge, which counts against no video. State is saved after each video, so
an interrupted run resumes. Browser cookies are not supported here.
From a data-center address, such as a cloud session, expect a bot challenge
after very few videos.

## Proposed for youtube3

The collector works around these; none was changed there.

1. A public function that lists a video's subtitle tracks with their origin.
   Until then `subtitles.list_tracks` asks yt-dlp directly.
2. Read-only OAuth scopes.
3. A login that fails instead of opening a browser. Until then `open_client`
   passes a client secrets path that does not exist.
4. The channel, YouTube's total and the video details in a likes export.
5. A reason in `SubtitleResult`, to tell a sign-in requirement from a failure.
6. Client secrets as data, not only as a file.
