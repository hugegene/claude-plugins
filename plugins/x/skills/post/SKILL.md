---
name: post
description: Post to an X (Twitter) account — text, with up to 20 images, one GIF or one video. Writes the text, runs a dry-run preview that shows which account it posts as and what X will charge, then posts with --publish and returns the post's link. Use whenever a repo has something ready to post to X, or to sign an X account in the first time. The repo's own instructions decide what to post and where the link is recorded; this skill only publishes.
---

# Posting to X

You arrive here with a **finished artifact** (text, with optional images or one video)
and the **account name** to post it on. Four steps.

The scripts this skill runs are bundled with it, in `${CLAUDE_SKILL_DIR}/scripts/`.
Run them with the working directory at the repo root, so they find the repo's `.env`
if it has one.

## 0. The account and its credentials

Every command names the account: `--account <name>`. X needs two things, kept in two
places:

| What | Where | Holds |
|---|---|---|
| The app | `X_CLIENT_ID` and `X_CLIENT_SECRET`, from the first of: the environment, the `.env` of the folder you run in, `~/.config/hugegene-tools/.env` | the OAuth 2.0 client of the app in the X Developer Console. Typed once by hand |
| The account's sign-in | `~/.config/hugegene-tools/x-tokens.json`, one entry per account name | the refresh token, an access token, and the @handle that signed in. Written by `authorize.py`, rewritten by the scripts |

`X_DEFAULT_ACCOUNT` is optional: the name used when `--account` is left out.

- **Always pass `--account`.** If the repo's instructions do not say which account, ask.
  Never guess an account.
- **Never print a token or the client secret.** Do not run `env`, `printenv` or `set`,
  and do not cat, echo or grep a `.env` file or `x-tokens.json`. The dry run shows the
  account's @handle and id, which is enough to check.
- **Never copy, move or edit `x-tokens.json`.** X's refresh token works once: every
  refresh returns a new one and the old one stops working. A copy on another machine or
  in a cloud environment's variables dies at the first refresh here, or kills this one.
- **If the dry run says the account is not signed in, or the app is not configured,**
  read `${CLAUDE_SKILL_DIR}/SETUP.md` and walk the user through it. It needs an app in
  the X Developer Console with credits (once) and a sign-in in a browser on this machine
  (once per account). You can run the commands; only the user can sign in.
- **In a cloud session the account is not signed in,** because the sign-in file lives on
  the user's own machine and cannot be copied. Stop and report it. Do not try to sign in
  from a cloud session.

The scripts need Python 3.9+ and `requests`. `python-dotenv` is optional: without it
no `.env` file is read, only the environment. `ffprobe` (from ffmpeg) is optional:
with it the dry run shows a video's size and length. If an import fails, install them:
`pip install requests python-dotenv`.

## 1. Write the text to a file

Write it to a file next to the artifact (e.g. `out/<stem>_x.txt`). Never pass a long
text inline: emoji and newlines get mangled through the shell.

If the repo has its own voice or caption guide, follow it. Whatever the voice, these
are facts about how X takes and shows a post:

- **280 characters, counted X's way.** A link counts 23 whatever its length; an emoji
  or a Chinese, Japanese or Korean character counts 2. The dry run shows the count.
  Only an account with X Premium can post more (`--allow-long`).
- **A link in the text raises the price** of the post from $0.015 to $0.20 (X's price
  list on 2026-12-26). Leave links out unless the repo wants one. A bare `example.com`
  becomes a link too: the dry run warns.
- **One cashtag (`$AAPL`) per post.** X's API refuses more. Write the other tickers
  without the `$`. The dry run checks.
- **Plain text only.** Markdown posts literally: `**bold**` reaches the reader as four
  asterisks. Structure with line breaks and `·`.
- **Hashtags: one or two, at the end.** X's own advice is no more than two.
- **No @mentions** unless the repo's instructions name the account to mention. X's
  developer guidelines forbid unsolicited @mentions from automated posting.
- **Not the same text on two X accounts.** X treats identical posts across accounts as
  spam. It also refuses a post whose text matches a recent one from the same account.
- **Every number in the text must be in the artifact.** Never invent one.

What can be attached, and what to pass:

| Option | When |
|---|---|
| `--image <path>` | a `.jpg`, `.png` or `.webp` up to 5 MB. Repeat for up to 20 images |
| `--image <file.gif>` | one GIF up to 15 MB. It must be the only media in the post |
| `--alt "<description>"` | describes an image for people who cannot see it, up to 1,000 characters. One per `--image`, in the same order. Costs $0.005 each |
| `--video <path>` | one `.mp4`, `.mov` or `.webm`: H.264 video with AAC audio is what X asks for. Up to 20 minutes and 512 MB for an account without Premium. Not together with images |
| `--made-with-ai` | declares the attached media AI-generated. Use it when the image or video was made by an AI model |
| `--allow-long` | only for an account with X Premium: lets the text pass 280 characters |

## 2. Dry run — always first

Without `--publish` the script uploads and posts nothing. It checks the text and the
files and shows the account the sign-in belongs to. If the stored access token has run
out it renews the sign-in, which is free; it makes no other call.

```bash
# text only
python "${CLAUDE_SKILL_DIR}/scripts/post.py" --account <name> --text-file <post.txt>

# with a video
python "${CLAUDE_SKILL_DIR}/scripts/post.py" --account <name> --text-file <post.txt> \
  --video <video.mp4>

# with images
python "${CLAUDE_SKILL_DIR}/scripts/post.py" --account <name> --text-file <post.txt> \
  --image <chart.png> --alt "<what the chart shows>"
```

Read the preview. Stop and report if:

- there is a `❌` line. It names the problem. `not signed in` or `not configured` means
  the setup is missing (see step 0). `Sign in again` means the sign-in ended: the user
  repeats `SETUP.md` Part 2;
- the `account` line is not the account the repo means;
- there is a `link` line and the repo did not ask for a link: the post would cost $0.20;
- the video's size is 0 MB or its shape is not what was meant;
- the text is not the one you wrote.

A `⚠️` line does not stop the run. Read it and decide: it flags something X may refuse
or charge more for.

## 3. Publish — only when asked

Publish only when the user, or the repo's runbook for this run, says to post. A request
to test or check the skill is not a request to post: stop after the dry run.

Run the same command again with `--publish` added. Capture the link:

- `url       : https://x.com/<handle>/status/<id>`.

A video takes longer than its upload: X processes it before it can be posted, and the
script waits, up to 20 minutes.

Each post is billed to the X developer account's credits. `HTTP 402` means the credits
ran out: the user adds credits at https://console.x.com. `HTTP 429` means a rate limit:
the line says when X takes requests again.

## 4. If it fails, stop

If the publish fails (a `❌` line, a non-zero exit or a Python error), **stop and report
the error**. Do not run it again.

- `Nothing was posted.` after the error means it failed while sending the media. No post
  exists. The user decides whether to try again.
- `it is not known whether the post was made` means X did not answer the request that
  makes the post. The user looks at the account's profile before anything is run again:
  a second run could post twice.

Do not record a link anywhere for a post that failed. A record of a post that does not
exist is worse than a missed post.

## What this skill does not do

- **It does not render or decide.** The artifact exists before you get here, and the
  repo decides whether to post at all.
- **It does not record the post.** Saving the link (a store, a calendar, a commit) is
  the repo's job, done after step 3 returns a link.
- **It does not reply, quote, make threads or polls, schedule, edit or delete.** On
  pay-per-use access X's API takes a reply only to a post whose author mentioned or
  quoted the account, and quote posts need an Enterprise plan. Editing and deleting are
  done on x.com.
