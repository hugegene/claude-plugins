---
name: post
description: Post to a Facebook Page — a rendered video as a Reel, or a text, link or photo post. Writes the caption, runs a dry-run preview, then publishes with --publish and returns the post's link. Use whenever a repo has something ready to post to Facebook. The repo's own instructions decide what to post and where the link is recorded; this skill only publishes.
---

# Posting to a Facebook Page

You arrive here with a **finished artifact** (a video file, or text with optional
photos) and the **page name** to post it on. Four steps.

The scripts this skill runs are bundled with it, in `${CLAUDE_SKILL_DIR}/scripts/`.
Run them with the working directory at the repo root, so they find the repo's `.env`
if it has one.

## 0. The page and its credentials

Every command names the page: `--page <name>`. Credentials come from the first of
these that sets them: the environment's variables (in a cloud session, the cloud
environment's), the `.env` of the folder you run the command from, or `~/.config/hugegene-tools/.env`,
which every repo on the machine shares:

| Variable | What it holds |
|---|---|
| `FACEBOOK_PAGE_<NAME>_ID` | the page's numeric id (`<NAME>` is the page name, upper-cased) |
| `FACEBOOK_PAGE_<NAME>_TOKEN` | a non-expiring Page access token |
| `FACEBOOK_DEFAULT_PAGE` | optional: the name used when `--page` is left out |

- **Always pass `--page`.** If the repo's instructions do not say which page, ask.
  Never guess a page.
- **Never print a token.** Do not run `env`, `printenv` or `set`, and do not cat,
  echo or grep a `.env` file. The dry run shows the page id, which is enough to check.

The scripts need Python 3.9+ and `requests`. `python-dotenv` is optional: without it
no `.env` file is read, only the environment. If an import fails, install them:
`pip install requests python-dotenv`.

## 1. Write the caption to a file

Write it to a file next to the artifact (e.g. `out/<stem>_caption.txt`). Never pass a
long caption inline: emoji and newlines get mangled through the shell.

If the repo has its own voice or caption guide, follow it. Whatever the voice, these
are facts about how Facebook shows a caption:

- **Plain text only.** Markdown posts literally: `**bold**` reaches the viewer as four
  asterisks, and `# ` and `- ` show as typed. Structure with line breaks and `·`.
- **The first ~125 characters are all most viewers see.** Everything after sits
  behind *See more*. The first line has to be complete and worth reading on its own.
- **Hashtags: 3–6, lowercase, at the end.** No wall of tags.
- **Every number in the caption must be in the artifact.** Never invent one.

## 2. Dry run — always first

Without `--publish` neither script calls Facebook. It checks the file, resolves the
page id and prints what it would post.

```bash
# a video, as a Reel
python "${CLAUDE_SKILL_DIR}/scripts/upload_reel.py" <video.mp4> \
  --page <name> --title "<title>" --caption-file <caption.txt>

# a text post (add --image <path-or-url> per photo, or --link <url> for a link card)
python "${CLAUDE_SKILL_DIR}/scripts/post.py" --message-file <post.txt> \
  --page <name> --suppress-preview
```

Read the preview. Stop and report if:

- the page id says `<unresolved: …>` or the script says the page is `not configured`
  — the credentials are missing; name the two variables it expected;
- the video size is 0 MB or the file is not found;
- the caption is not the one you wrote.

`--suppress-preview` stops Facebook from turning a URL in a text post into a preview
card. Leave it off only when the post is meant to show a link card.

## 3. Publish — only when asked

Publish only when the user, or the repo's runbook for this run, says to post. A
request to test or check the skill is not a request to post: stop after the dry run.

Run the same command again with `--publish` added. Capture the link:

- a Reel prints `url       : https://www.facebook.com/reel/<video_id>`;
- a text or photo post prints JSON whose `permalink` is the link.

## 4. If it fails, stop

If the publish fails (an `❌` line, a non-zero exit or a Python error), **stop and
report the error**. Do not retry: a Reel can fail after Facebook already has the
upload, and a second attempt can post it twice. Do not record a link anywhere for a
post that failed. A record of a post that does not exist is worse than a missed post.

## What this skill does not do

- **It does not render or decide.** The artifact exists before you get here, and the
  repo decides whether to post at all.
- **It does not record the post.** Saving the link (a store, a calendar, a commit)
  is the repo's job, done after step 3 returns a link.
