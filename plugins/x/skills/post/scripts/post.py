"""Post to an X (Twitter) account: text, with up to 20 images, one GIF or one video
(guarded: previews unless --publish).

    python post.py --account <name> --text-file <post.txt> \
        [--image <path> [--alt "<description>"]]... | [--video <path>] \
        [--made-with-ai] [--allow-long] [--publish]

The dry run checks the text and the files, and renews the sign-in if its access token
has run out (a token request, which is not on X's price list). It uploads and posts
nothing.

With --publish the media goes up first: one request opens an upload, the bytes follow
in pieces, one request closes it, and for a video the script waits until X has
processed it. None of that makes a post. The last request does, and it is sent once:
if it fails, the script stops without trying again.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass

import accounts
from accounts import NetworkError, XError, api_error

TEXT_MAX          = 280                 # weighted characters, for an account without X Premium
URL_WEIGHT        = 23                  # X counts every link as this many characters
CHUNK_SIZE        = 4 * 1024 * 1024     # X takes up to 8 MB per piece in a multipart request
MAX_IMAGES        = 20
IMAGE_MAX_BYTES   = 5 * 1024 * 1024
GIF_MAX_BYTES     = 15 * 1024 * 1024
VIDEO_WARN_BYTES  = 512 * 1024 * 1024   # the limit X's media guide gives an account without Premium
VIDEO_WARN_SECS   = 20 * 60
VIDEO_MIN_SECS    = 0.5
ALT_MAX           = 1000
MAX_RETRIES       = 4
RETRYABLE         = {429, 500, 502, 503, 504}
PROCESSING_LIMIT  = 20 * 60             # seconds to wait for X to process a video

IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
VIDEO_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}

# X's price list on 2026-12-26 (docs.x.com/x-api/getting-started/pricing). It can change.
PRICE_POST, PRICE_POST_WITH_LINK, PRICE_ALT_TEXT = 0.015, 0.200, 0.005


@dataclass
class Media:
    path: str
    kind: str        # "image", "gif" or "video"
    mime: str
    category: str    # X's media_category
    size: int
    alt: str = ""
    note: str = ""   # shape, for the preview


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #
_LINK_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
# 'example.com' with no http:// in front: X turns it into a link when the ending is a real domain ending.
_BARE_RE = re.compile(r"(?<![\w@./:-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?![\w@])(?:/[^\s]*)?", re.IGNORECASE)
# '$AAPL' or '$BRK.B', not '$5' or '$1.2B'. X's API takes one per post on pay-per-use access.
_CASHTAG_RE = re.compile(r"(?<![\w$])\$[A-Za-z]{1,6}(?:[._][A-Za-z]{1,2})?(?![\w$])")
_ATTACHED = {0xFE0E, 0xFE0F, 0x20E3} | set(range(0x1F3FB, 0x1F400)) | set(range(0xE0020, 0xE0080))


def find_links(text: str) -> list[tuple[int, int]]:
    """(start, end) of every http(s) link, without the punctuation that ends a sentence."""
    spans = []
    for m in _LINK_RE.finditer(text):
        end = m.end()
        while end > m.start() and text[end - 1] in ".,;:!?)]}'\"":
            end -= 1
        spans.append((m.start(), end))
    return spans


def find_bare_domains(text: str) -> list[str]:
    """Words such as example.com outside the http(s) links."""
    rest, pos = [], 0
    for start, end in find_links(text):
        rest.append(text[pos:start])
        pos = end
    rest.append(text[pos:])
    return [m.group(0) for m in _BARE_RE.finditer(" ".join(rest))]


def _light(cp: int) -> bool:
    """Code points X counts as 1; everything else counts as 2 (twitter-text, version 3)."""
    return cp <= 0x10FF or 0x2000 <= cp <= 0x200D or 0x2010 <= cp <= 0x201F or 0x2032 <= cp <= 0x2037


def _weigh(s: str) -> int:
    """Text without links. An emoji counts 2 however many code points it is built from."""
    total, i, n = 0, 0, len(s)
    in_emoji = False  # the last thing counted was a 2-weight symbol; marks and joiners extend it
    while i < n:
        cp = ord(s[i])
        if cp in _ATTACHED:                      # a variation selector, skin tone or keycap mark
            total += 1 if cp == 0x20E3 else 0   # digit + keycap = one emoji = 2
        elif cp == 0x200D and in_emoji and i + 1 < n and not _light(ord(s[i + 1])):
            i += 1                               # a joiner inside an emoji: it and the next part add nothing
        elif 0x1F1E6 <= cp <= 0x1F1FF and i + 1 < n and 0x1F1E6 <= ord(s[i + 1]) <= 0x1F1FF:
            total += 2                           # two regional indicators make one flag
            i += 1
            in_emoji = True
        else:
            light = _light(cp)
            total += 1 if light else 2
            in_emoji = not light
        i += 1
    return total


def weighted_length(text: str) -> int:
    """The length X counts: a link is 23, an emoji or a Chinese, Japanese or Korean
    character is 2, most other characters are 1. X's own count is the one that decides."""
    text = unicodedata.normalize("NFC", text)
    total, pos = 0, 0
    for start, end in find_links(text):
        total += _weigh(text[pos:start]) + URL_WEIGHT
        pos = end
    return total + _weigh(text[pos:])


# --------------------------------------------------------------------------- #
# Media
# --------------------------------------------------------------------------- #
def probe(path: str) -> dict | None:
    """Width, height (after rotation) and duration via ffprobe; None without ffprobe."""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation:format=duration",
           "-of", "json", path]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        data = json.loads(out.stdout or "{}") if out.returncode == 0 else {}
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
        return None
    streams = data.get("streams") or []
    if not streams:
        return None
    s = streams[0]
    width, height = s.get("width"), s.get("height")
    rotation = (s.get("tags") or {}).get("rotate", 0)
    for side in s.get("side_data_list") or []:
        rotation = side.get("rotation", rotation)
    try:
        if abs(int(float(rotation))) % 180 == 90:
            width, height = height, width
    except (TypeError, ValueError):
        pass
    duration = (data.get("format") or {}).get("duration")
    return {"width": width, "height": height, "duration": float(duration) if duration else None}


def _mb(size: int) -> str:
    return f"{size / 1_048_576:.1f} MB"


def check_media(images: list[str], alts: list[str], video: str | None) -> tuple[list[Media], list[str], list[str]]:
    """The media to attach, what is wrong with it (stops the run) and what to know (does not)."""
    media, problems, warnings = [], [], []
    if video and images:
        problems.append("a post takes images or a video, not both")
    if len(alts) > len(images):
        problems.append(f"{len(alts)} --alt for {len(images)} --image: each --alt describes one image, in order")

    for i, path in enumerate(images):
        ext = os.path.splitext(path)[1].lower()
        if not os.path.isfile(path):
            problems.append(f"image not found: {path}")
            continue
        size = os.path.getsize(path)
        alt = alts[i].strip() if i < len(alts) else ""
        if len(alt) > ALT_MAX:
            problems.append(f"the description of {path} is {len(alt)} characters; X allows {ALT_MAX}")
        if ext == ".gif":
            if size > GIF_MAX_BYTES:
                problems.append(f"{path} is {_mb(size)}; X allows a GIF 15 MB")
            media.append(Media(path, "gif", "image/gif", "tweet_gif", size, alt))
        elif ext in IMAGE_TYPES:
            if size > IMAGE_MAX_BYTES:
                problems.append(f"{path} is {_mb(size)}; X allows an image 5 MB")
            media.append(Media(path, "image", IMAGE_TYPES[ext], "tweet_image", size, alt))
        else:
            problems.append(f"{path}: an image must be a .jpg, .png, .webp or .gif")
            continue
        if size == 0:
            problems.append(f"{path} is empty")
    if any(m.kind == "gif" for m in media) and len(images) > 1:
        problems.append("a GIF must be the only media in its post")
    if len(images) > MAX_IMAGES:
        problems.append(f"{len(images)} images; X allows {MAX_IMAGES} in one post")

    if video:
        ext = os.path.splitext(video)[1].lower()
        if not os.path.isfile(video):
            problems.append(f"video not found: {video}")
        elif ext not in VIDEO_TYPES:
            problems.append(f"{video}: a video must be a .mp4, .mov or .webm")
        else:
            size = os.path.getsize(video)
            item = Media(video, "video", VIDEO_TYPES[ext], "tweet_video", size)
            if size == 0:
                problems.append(f"{video} is empty")
            if size > VIDEO_WARN_BYTES:
                warnings.append(f"the video is {_mb(size)}; X's media guide allows an account without "
                                "Premium 512 MB, so X may refuse it")
            info = probe(video)
            if info and info["width"] and info["height"]:
                duration = info["duration"]
                item.note = f"{info['width']}x{info['height']}" + (f", {duration:.0f} s" if duration else "")
                ratio = info["width"] / info["height"]
                if not 1 / 3 <= ratio <= 3:
                    warnings.append("the video is wider than 3:1 or taller than 1:3, which X does not take")
                if duration is not None and duration < VIDEO_MIN_SECS:
                    problems.append(f"the video runs {duration:.2f} s; X needs at least {VIDEO_MIN_SECS} s")
                if duration is not None and duration > VIDEO_WARN_SECS:
                    warnings.append(f"the video runs {duration / 60:.0f} minutes; X allows an account without "
                                    "Premium 20 minutes, so X may refuse the post")
            else:
                item.note = "shape unknown (no ffprobe)"
            media.append(item)
    return media, problems, warnings


# --------------------------------------------------------------------------- #
# Upload
# --------------------------------------------------------------------------- #
def _media_call(client: accounts.Client, method: str, path: str, what: str, **kwargs) -> dict:
    """A media request, resent on a network failure or a busy server. Safe to resend:
    no media request makes a post, and a piece resent with the same index replaces itself."""
    reason = ""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = client.request(method, path, **kwargs)
        except NetworkError as e:
            resp, reason = None, str(e)
        if resp is not None:
            if 200 <= resp.status_code < 300:
                return accounts._json(resp)
            if resp.status_code not in RETRYABLE:
                raise XError(f"could not {what}: {api_error(resp)}")
            reason = api_error(resp)
        if attempt == MAX_RETRIES:
            break
        wait = min(30, 2 ** attempt) + random.random()
        print(f"   ⟳ {reason}; trying again in {wait:.0f}s", flush=True)
        time.sleep(wait)
    raise XError(f"could not {what} after {MAX_RETRIES} tries ({reason})")


def upload(client: accounts.Client, item: Media) -> str:
    """Send one file to X and wait until it can be attached. Returns the media id."""
    started = _media_call(client, "POST", "/2/media/upload/initialize", f"start the upload of {item.path}",
                          json={"media_type": item.mime, "total_bytes": item.size,
                                "media_category": item.category})
    media_id = str((started.get("data") or {}).get("id") or "")
    if not media_id:
        raise XError(f"X started the upload of {item.path} but returned no media id")

    sent, index = 0, 0
    with open(item.path, "rb") as fh:
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            _media_call(client, "POST", f"/2/media/upload/{media_id}/append",
                        f"send piece {index + 1} of {item.path}", timeout=300,
                        data={"segment_index": str(index)},
                        files={"media": ("chunk", chunk, "application/octet-stream")})
            sent += len(chunk)
            index += 1
            if item.size > CHUNK_SIZE:
                print(f"   … {_mb(sent)} / {_mb(item.size)}", flush=True)

    done = _media_call(client, "POST", f"/2/media/upload/{media_id}/finalize", f"finish the upload of {item.path}")
    info = (done.get("data") or {}).get("processing_info")
    deadline = time.monotonic() + PROCESSING_LIMIT
    while info and info.get("state") in ("pending", "in_progress"):
        if time.monotonic() > deadline:
            raise XError(f"X is still processing {item.path} after {PROCESSING_LIMIT // 60} minutes")
        try:
            wait = float(info.get("check_after_secs") or 2)
        except (TypeError, ValueError):
            wait = 2.0
        percent = info.get("progress_percent")
        print(f"   … X is processing the {item.kind}" + (f" ({percent}%)" if percent is not None else ""), flush=True)
        time.sleep(min(max(wait, 1), 30))
        status = _media_call(client, "GET", "/2/media/upload", f"read the processing state of {item.path}",
                             params={"command": "STATUS", "media_id": media_id})
        info = (status.get("data") or {}).get("processing_info")
    if info and info.get("state") == "failed":
        error = info.get("error") or {}
        detail = error.get("message") or error.get("name") or "no reason given"
        raise XError(f"X could not process {item.path}: {detail}")

    if item.alt:
        _media_call(client, "POST", "/2/media/metadata", f"set the description of {item.path}",
                    json={"id": media_id, "metadata": {"alt_text": {"text": item.alt}}})
    print(f"   ✓ {item.path} uploaded ({_mb(item.size)})", flush=True)
    return media_id


def create_post(client: accounts.Client, text: str, media_ids: list[str], made_with_ai: bool) -> str:
    """Make the post. Sent once: a second request could post twice."""
    body: dict = {}
    if text:
        body["text"] = text
    if media_ids:
        body["media"] = {"media_ids": media_ids}
    if made_with_ai:
        body["made_with_ai"] = True
    try:
        resp = client.request("POST", "/2/tweets", json=body)
    except NetworkError as e:
        handle = client.account.username
        raise XError(f"{e}. X gave no answer, so it is not known whether the post was made: look at "
                     f"https://x.com/{handle} before running this again.") from None
    post_id = str((accounts._json(resp).get("data") or {}).get("id") or "")
    if resp.status_code not in (200, 201) or not post_id:
        raise XError(f"X did not make the post: {api_error(resp)}")
    return post_id


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Post to an X account (guarded: previews unless --publish).")
    parser.add_argument("--account", default=None,
                        help="Account name, as given to authorize.py (default: X_DEFAULT_ACCOUNT)")
    body = parser.add_mutually_exclusive_group()
    body.add_argument("--text", help="The post's text")
    body.add_argument("--text-file", help="Read the text from a file (best for multiline text and emoji)")
    parser.add_argument("--image", action="append", default=[], metavar="PATH",
                        help="Attach an image (.jpg, .png, .webp up to 5 MB) or one .gif. Repeatable, up to 20.")
    parser.add_argument("--alt", action="append", default=[], metavar="TEXT",
                        help="Describe an image for people who cannot see it. Repeatable: one per --image, in order.")
    parser.add_argument("--video", default=None, metavar="PATH", help="Attach one video (.mp4, .mov, .webm)")
    parser.add_argument("--made-with-ai", action="store_true",
                        help="Declare that the attached media is AI-generated")
    parser.add_argument("--allow-long", action="store_true",
                        help="Allow more than 280 characters: only an account with X Premium can post that")
    parser.add_argument("--publish", action="store_true",
                        help="Actually post. WITHOUT this flag it is a dry-run preview.")
    args = parser.parse_args(argv)

    problems, warnings = [], []
    text = args.text or ""
    if args.text_file:
        try:
            with open(args.text_file, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as e:
            problems.append(f"cannot read {args.text_file}: {e.strerror or e}")
    text = unicodedata.normalize("NFC", text.strip())

    media, media_problems, media_warnings = check_media(args.image, args.alt, args.video)
    problems += media_problems
    warnings += media_warnings
    if not text and not (args.image or args.video):
        problems.append("nothing to post: give --text or --text-file, an --image or a --video")
    if args.made_with_ai and not (args.image or args.video):
        problems.append("--made-with-ai declares AI-generated media, and no media is attached")

    length = weighted_length(text)
    if length > TEXT_MAX and not args.allow_long:
        problems.append(f"the text counts {length} characters; X allows {TEXT_MAX}. Shorten it, or pass "
                        "--allow-long if the account has X Premium")
    cashtags = _CASHTAG_RE.findall(text)
    if len(cashtags) > 1:
        problems.append(f"the text has {len(cashtags)} cashtags ({', '.join(cashtags)}); X's API takes one per "
                        "post. Keep one and write the others without the $")
    links = [text[s:e] for s, e in find_links(text)]
    bare = find_bare_domains(text)

    accounts.ca_bootstrap()
    account, client, sign_in = None, None, ""
    try:
        account = accounts.get_account(args.account)
        account_line = f"{account.name} → @{account.username} ({account.display_name}, id {account.user_id})"
        if not problems:
            client = accounts.Client(account)  # renews the sign-in if its access token ran out
        sign_in = accounts.sign_in_state(account.name)
    except XError as e:
        problems.append(f"account: {e}")
        if account is None:
            account_line = f"{args.account or 'default'} → <not signed in>"

    cost = PRICE_POST_WITH_LINK if links else PRICE_POST
    cost += PRICE_ALT_TEXT * sum(1 for m in media if m.alt)

    print("🧪 dry run — nothing will be posted" if not args.publish else "📤 posting to X")
    print(f"   account   : {account_line}")
    if sign_in:
        print(f"   sign-in   : {sign_in}")
    for m in media:
        print(f"   {m.kind:<10}: {m.path}  ({_mb(m.size)}{', ' + m.note if m.note else ''})"
              + (f"\n   {'':<10}  description: {m.alt}" if m.alt else ""))
    if not media:
        print("   media     : (none)")
    if args.made_with_ai:
        print("   AI media  : declared AI-generated")
    if links:
        print(f"   link      : {', '.join(links)}")
    print(f"   cost      : about ${cost:.3f} on X's price list of 2026-12-26"
          + (f" (a post with a link costs ${PRICE_POST_WITH_LINK:.2f}, without one ${PRICE_POST:.3f})"
             if links else ""))
    shown = text if len(text) <= 1000 else text[:997] + "..."
    print(f"   text ({length}/{TEXT_MAX} characters as X counts them):\n{shown or '(no text: media only)'}")

    if bare:
        warnings.append(f"{', '.join(sorted(set(bare)))} looks like a web address. If its ending is a real "
                        f"domain ending, X makes it a link: it then counts {URL_WEIGHT} characters and the post "
                        f"costs ${PRICE_POST_WITH_LINK:.2f}, not ${PRICE_POST:.3f}")
    for w in warnings:
        print(f"⚠️  {w}")
    if problems:
        for p in problems:
            print(f"❌ {p}")
        return 1
    if not args.publish:
        print("🧪 dry run OK. Re-run with --publish to post.")
        return 0

    try:
        media_ids = [upload(client, m) for m in media]
    except XError as e:
        print(f"❌ {e}\n   Nothing was posted.")
        return 1
    try:
        post_id = create_post(client, text, media_ids, args.made_with_ai)
    except XError as e:
        print(f"❌ {e}")
        return 1

    print(f"✅ Posted to X as @{account.username}  post_id={post_id}")
    print(f"   url       : https://x.com/{account.username}/status/{post_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
