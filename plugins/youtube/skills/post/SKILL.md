---
name: post
description: Upload a video to a YouTube channel — a vertical clip of 3 minutes or less becomes a Short, anything else a regular video. Writes the title and description, runs a dry-run preview that shows which channel the credentials post to, then uploads with --publish and returns the video's link. Use whenever a repo has a video ready to post to YouTube, or to set up a channel's YouTube credentials the first time. The repo's own instructions decide what to post and where the link is recorded; this skill only publishes.
---

# Posting a video to YouTube

You arrive here with a **finished video file** and the **channel name** to post it on.
Four steps.

The scripts this skill runs are bundled with it, in `${CLAUDE_SKILL_DIR}/scripts/`.
Run them with the working directory at the repo root, so they find the repo's `.env`
if it has one.

## 0. The channel and its credentials

Every command names the channel: `--channel <name>`. Credentials come from the first of
these that sets them: the environment's variables (in a cloud session, the cloud
environment's), the `.env` of the folder you run the command from, or `~/.config/hugegene-tools/.env`,
which every repo on the machine shares:

| Variable | What it holds |
|---|---|
| `YOUTUBE_CLIENT_ID` | the id of the Google Cloud OAuth client (a "Desktop app" client) |
| `YOUTUBE_CLIENT_SECRET` | that client's secret |
| `YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN` | the channel's refresh token (`<NAME>` is the channel name, upper-cased) |
| `YOUTUBE_CHANNEL_<NAME>_ID` | the channel id the token must post to: the scripts refuse a token for any other channel |
| `YOUTUBE_DEFAULT_CHANNEL` | optional: the name used when `--channel` is left out |

- **Always pass `--channel`.** If the repo's instructions do not say which channel, ask.
  Never guess a channel.
- **Never print a token or the client secret.** Do not run `env`, `printenv` or `set`,
  and do not cat, echo or grep a `.env` file. The dry run shows the channel's name and id,
  which is enough to check.
- **If the variables are missing, the channel is not set up yet.** Read
  `${CLAUDE_SKILL_DIR}/SETUP.md` and walk the user through it. It needs a Google Cloud
  project (once) and a sign-in in the user's own browser (once per channel). You can
  run the commands; only the user can sign in.

The scripts need Python 3.9+ and `requests`. `python-dotenv` is optional: without it
no `.env` file is read, only the environment. `ffprobe` (from ffmpeg) is optional:
with it the dry run says whether the video will be a Short. If an import fails, install
them: `pip install requests python-dotenv`.

## 1. Write the title and description

Write the description to a file next to the video (e.g. `out/<stem>_youtube.txt`). Never
pass a long description inline: emoji and newlines get mangled through the shell. The
title is one line and goes inline with `--title`.

If the repo has its own voice or caption guide, follow it. Whatever the voice, these are
facts about how YouTube shows a video:

- **The title: at most 100 characters, but feeds and search cut it at about 60.** Put
  the point first. A Short shows its title over the video, so keep a Short's title brief.
- **The description is plain text.** Markdown shows literally: `**bold**` reaches the
  viewer as four asterisks. Structure with line breaks and `·`. At most 5,000 bytes.
- **Only the first two lines of the description show** before *...more*. They have to
  be complete on their own.
- **No `<` or `>` in the title or description.** YouTube rejects the upload. The dry
  run checks.
- **Links** in a regular video's description are clickable. In a Short's they are not.
- **Hashtags: 3–5, at the end of the description.** On a regular video the first three
  show above the title. With more than 60, YouTube ignores all of them.
- **Chapters:** on a regular video, lines like `0:00 Intro` turn into chapters if the
  first is `0:00`, there are at least three, and each runs 10 seconds or more.
- **Every number in the title and description must be in the video.** Never invent one.

The rest of the upload, with what to pass:

| Option | When |
|---|---|
| `--tags "a,b,c"` | optional; tags carry little weight. A few, 500 characters in all |
| `--category <id>` | default `22` People & Blogs. `24` Entertainment, `25` News & Politics, `26` Howto & Style, `27` Education, `28` Science & Technology |
| `--privacy public\|unlisted\|private` | default `public` |
| `--publish-at <ISO time with timezone>` | schedules it; needs `--privacy private`, which it becomes until then |
| `--thumbnail <.jpg/.png, ≤2 MB>` | optional. YouTube takes custom thumbnails only from a phone-verified channel |
| `--made-for-kids` | only if the video is made for children. Leaving it off declares it is not |
| `--synthetic-media` | when the video shows realistic altered or AI-made content a viewer could take as real: a real person saying what they did not, a cloned voice of a real person, a realistic made-up event. Not for AI-written scripts or clearly unreal visuals. If unsure, ask |
| `--no-notify` | do not notify subscribers |

## 2. Dry run — always first

Without `--publish` the script uploads nothing. It checks the file and the metadata, and
asks Google which channel the credentials post to (a read, nothing more).

```bash
python "${CLAUDE_SKILL_DIR}/scripts/upload_video.py" <video.mp4> \
  --channel <name> --title "<title>" --description-file <description.txt> \
  --tags "<tag>,<tag>" --category <id>
```

Read the preview. Stop and report if:

- there is a `❌` line. It names the problem. Missing variables mean the channel is not
  set up (see step 0). `invalid_grant` means the refresh token expired or was revoked:
  the user signs in again with `authorize.py` (see `${CLAUDE_SKILL_DIR}/SETUP.md`);
- the `channel` line is not the channel the repo means;
- the video size is 0 MB, or the shape is not what was meant (for example the repo
  wants a Short and the line says `a regular video`: Shorts must be vertical or square
  and at most 3 minutes);
- the description is not the one you wrote.

## 3. Publish — only when asked

Publish only when the user, or the repo's runbook for this run, says to post. A request
to test or check the skill is not a request to post: stop after the dry run.

Run the same command again with `--publish` added. Capture the link:

- `url       : https://www.youtube.com/watch?v=<id>` is always printed and works for
  every video. Record this one unless the repo asks for the Shorts link;
- `short     : https://www.youtube.com/shorts/<id>` is printed too when the video is a Short.

Two warnings can follow a successful upload. Neither means the upload failed, and the
link is good. Report both:

- `⚠️  thumbnail not set` prints the command that retries the thumbnail alone;
- `⚠️  YouTube set the video private, not public` (or similar): YouTube overrode the
  privacy. The user checks it in YouTube Studio.

Each upload uses the Google Cloud project's daily upload quota (100 uploads a day by
default). An error with `quotaExceeded` or `uploadLimitExceeded` means stop: the quota
resets at midnight Pacific time.

## 4. If it fails, stop

If the upload fails (a `❌` line, a non-zero exit or a Python error), **stop and report
the error**. Do not run it again. The script already resends a failed chunk itself,
inside the same upload session, which cannot make a second video. A new run opens a new
session, and if the first one got further than it said, the channel ends up with the
video twice. The user checks YouTube Studio and decides. Do not record a link anywhere
for a post that failed. A record of a post that does not exist is worse than a missed post.

## What this skill does not do

- **It does not render or decide.** The video exists before you get here, and the repo
  decides whether to post at all.
- **It does not record the post.** Saving the link (a store, a calendar, a commit) is
  the repo's job, done after step 3 returns a link.
- **It does not change a video after the upload:** no editing, deleting, captions or
  playlists. Those are done in YouTube Studio.
