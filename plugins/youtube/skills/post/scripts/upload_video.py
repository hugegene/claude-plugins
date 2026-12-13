"""Upload a video to a YouTube channel (guarded: previews unless --publish).

    python upload_video.py <video.mp4> --channel <name> --title "<title>" \
        --description-file <description.txt> [--privacy public|unlisted|private] \
        [--tags "a,b,c"] [--category 22] [--publish-at 2026-12-20T09:00:00+08:00] \
        [--thumbnail <image>] [--made-for-kids] [--synthetic-media] [--no-notify] [--publish]

The dry run checks the file and the metadata, trades the refresh token for an
access token and reads which channel it posts to. It uploads nothing.

The upload uses YouTube's resumable protocol: one request opens an upload
session, then the bytes go up in chunks. A chunk that fails is resent inside the
same session, which never makes a second video. Running the script again does:
it opens a new session.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timezone

import requests

import channels
import thumbnail
from channels import api_error, auth

CHUNK_SIZE        = 16 * 1024 * 1024  # resumable chunks must be a multiple of 256 KiB
MAX_RETRIES       = 8
RETRYABLE         = {429, 500, 502, 503, 504}
TITLE_MAX         = 100   # characters
DESCRIPTION_MAX   = 5000  # bytes
TAGS_MAX          = 500   # characters, counted YouTube's way
SHORT_MAX_SECONDS = 180   # a square or vertical video up to 3 minutes is a Short
PRIVACY           = ("public", "unlisted", "private")


class UploadError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# Checks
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


def looks_like_short(info: dict | None) -> bool:
    return bool(info and info["width"] and info["height"] and info["duration"] is not None
                and info["height"] >= info["width"] and info["duration"] <= SHORT_MAX_SECONDS)


def tags_length(tags: list[str]) -> int:
    """YouTube counts a tag with a space as if quoted, and the commas between tags."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)


def check_metadata(title: str, description: str, tags: list[str]) -> list[str]:
    problems = []
    if not title.strip():
        problems.append("the title is empty")
    if len(title) > TITLE_MAX:
        problems.append(f"the title is {len(title)} characters; YouTube allows {TITLE_MAX}")
    if "<" in title or ">" in title:
        problems.append("the title contains < or >, which YouTube rejects")
    size = len(description.encode("utf-8"))
    if size > DESCRIPTION_MAX:
        problems.append(f"the description is {size} bytes; YouTube allows {DESCRIPTION_MAX}")
    if "<" in description or ">" in description:
        problems.append("the description contains < or >, which YouTube rejects")
    if tags_length(tags) > TAGS_MAX:
        problems.append(f"the tags come to {tags_length(tags)} characters; YouTube allows {TAGS_MAX}")
    return problems


def parse_publish_at(value: str) -> str:
    """An ISO 8601 time with a timezone, in the future → UTC, as YouTube wants it."""
    when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError(f"--publish-at {value!r} has no timezone; write it like 2026-12-20T09:00:00+08:00")
    if when <= datetime.now(timezone.utc):
        raise ValueError(f"--publish-at {value!r} is in the past")
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_body(title, description, tags, category, privacy, publish_at, made_for_kids, synthetic) -> dict:
    snippet = {"title": title, "description": description, "categoryId": category}
    if tags:
        snippet["tags"] = tags
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": made_for_kids}
    if publish_at:
        status["publishAt"] = publish_at
    if synthetic:
        status["containsSyntheticMedia"] = True
    return {"snippet": snippet, "status": status}


# --------------------------------------------------------------------------- #
# Resumable upload
# --------------------------------------------------------------------------- #
def open_session(token: str, body: dict, size: int, mime: str, notify: bool) -> str:
    try:
        resp = requests.post(
            f"{channels.UPLOAD_BASE}/videos",
            params={"uploadType": "resumable", "part": "snippet,status",
                    "notifySubscribers": "true" if notify else "false"},
            headers={**auth(token),
                     "Content-Type":            "application/json; charset=UTF-8",
                     "X-Upload-Content-Length": str(size),
                     "X-Upload-Content-Type":   mime},
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
    except requests.RequestException as e:
        raise UploadError(f"could not start the upload: network error ({type(e).__name__})") from None
    if resp.status_code != 200 or "Location" not in resp.headers:
        raise UploadError(f"could not start the upload: {api_error(resp)}")
    return resp.headers["Location"]


def _received(resp: requests.Response) -> int:
    """Bytes YouTube holds, from a 308 reply's Range header (bytes=0-N)."""
    rng = resp.headers.get("Range")
    return int(rng.rsplit("-", 1)[1]) + 1 if rng else 0


def send_bytes(session: str, path: str, size: int, mime: str, ch: channels.Channel, token: str) -> dict:
    """Send the file in chunks; after a failure ask YouTube what it has and resume from there."""
    offset, ask, failures = 0, False, 0
    with open(path, "rb") as fh:
        while True:
            reason = None
            try:
                if ask or offset >= size:
                    resp = requests.put(session, data=b"", timeout=60, headers={
                        **auth(token), "Content-Length": "0", "Content-Range": f"bytes */{size}"})
                else:
                    fh.seek(offset)
                    chunk = fh.read(CHUNK_SIZE)
                    resp = requests.put(session, data=chunk, timeout=300, headers={
                        **auth(token), "Content-Type": mime,
                        "Content-Range": f"bytes {offset}-{offset + len(chunk) - 1}/{size}"})
            except requests.RequestException as e:
                resp, reason = None, f"network error ({type(e).__name__})"

            if resp is not None:
                if resp.status_code in (200, 201):
                    print(f"   ✓ {size / 1_048_576:.1f} MB uploaded")
                    return resp.json()
                if resp.status_code == 308:
                    new_offset = _received(resp)
                    if new_offset > offset:
                        print(f"   … {new_offset / 1_048_576:.1f} / {size / 1_048_576:.1f} MB")
                    offset, ask, failures = new_offset, False, 0
                    continue
                if resp.status_code == 401:
                    token, reason = channels.access_token(ch), "access token expired; refreshed it"
                elif resp.status_code in RETRYABLE:
                    reason = api_error(resp)
                elif resp.status_code == 404:
                    raise UploadError("the upload session expired before the whole file was sent, "
                                      "so YouTube kept nothing from it.")
                else:
                    raise UploadError(f"upload failed: {api_error(resp)}")

            failures += 1
            if failures > MAX_RETRIES:
                raise UploadError(f"upload failed after {MAX_RETRIES} retries ({reason})")
            wait = min(60, 2 ** failures) + random.random()
            print(f"   ⟳ {reason}; resuming in {wait:.0f}s")
            time.sleep(wait)
            ask = True


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Upload a video to a YouTube channel (guarded: previews unless --publish).")
    parser.add_argument("video", help="Path to the video file (.mp4, .mov, ...)")
    parser.add_argument("--channel", default=None,
                        help="Channel name, as in YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN (default: YOUTUBE_DEFAULT_CHANNEL)")
    parser.add_argument("--title", required=True, help="Video title, at most 100 characters")
    desc = parser.add_mutually_exclusive_group(required=True)
    desc.add_argument("--description", help="Description text")
    desc.add_argument("--description-file", help="Read the description from a file (best for long/multiline/emoji)")
    parser.add_argument("--tags", default="", help="Comma-separated tags")
    parser.add_argument("--category", default="22", help="Category id (default 22, People & Blogs)")
    parser.add_argument("--privacy", choices=PRIVACY, default=None,
                        help="public (default), unlisted or private; --publish-at needs private")
    parser.add_argument("--publish-at", default=None,
                        help="Schedule: an ISO 8601 time with timezone. The video stays private until then.")
    parser.add_argument("--thumbnail", default=None, help="A .jpg or .png of at most 2 MB")
    parser.add_argument("--made-for-kids", action="store_true", help="Declare the video made for children")
    parser.add_argument("--synthetic-media", action="store_true",
                        help="Declare realistic altered or AI-generated content")
    parser.add_argument("--no-notify", action="store_true", help="Do not notify subscribers")
    parser.add_argument("--publish", action="store_true",
                        help="Actually upload. WITHOUT this flag it is a dry-run preview.")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.video):
        print(f"❌ Video not found: {args.video}")
        return 1
    if args.description_file:
        with open(args.description_file, encoding="utf-8") as fh:
            description = fh.read().strip()
    else:
        description = args.description.strip()
    title = args.title.strip()
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    size = os.path.getsize(args.video)
    mime = mimetypes.guess_type(args.video)[0] or ""
    mime = mime if mime.startswith("video/") else "application/octet-stream"

    problems = check_metadata(title, description, tags)
    if size == 0:
        problems.append("the video file is empty")
    publish_at = None
    if args.publish_at:
        try:
            publish_at = parse_publish_at(args.publish_at)
        except ValueError as e:
            problems.append(str(e))
    privacy = args.privacy or ("private" if args.publish_at else "public")
    if args.publish_at and privacy != "private":
        problems.append("--publish-at needs --privacy private: YouTube makes it public at that time")
    if args.thumbnail:
        problems += thumbnail.check(args.thumbnail)

    info = probe(args.video)
    short = looks_like_short(info)
    if info and info["width"]:
        shape = f"{info['width']}x{info['height']}, {info['duration'] or 0:.0f} s → " + \
                ("a Short" if short else "a regular video")
    else:
        shape = "shape unknown (no ffprobe): YouTube decides Short or regular video"

    channels.ca_bootstrap()
    ch = token = None
    try:
        ch, token, channel_id, channel_title = channels.connect(args.channel)
        channel_line = f"{ch.name} → {channel_title} ({channel_id})"
    except RuntimeError as e:
        problems.append(f"channel: {e}")
        channel_line = f"{args.channel or 'default'} → <unresolved>"

    preview = description if len(description) <= 600 else description[:597] + "..."
    print("🧪 dry run — nothing will be uploaded" if not args.publish else "📤 uploading to YouTube")
    print(f"   channel   : {channel_line}")
    print(f"   video     : {args.video}  ({size / 1_048_576:.1f} MB, {shape})")
    print(f"   title     : {title}  ({len(title)}/{TITLE_MAX})")
    print(f"   privacy   : {privacy}" + (f", goes public at {publish_at}" if publish_at else ""))
    print(f"   category  : {args.category}")
    print(f"   tags      : {', '.join(tags) or '(none)'}")
    print(f"   kids      : {'made for kids' if args.made_for_kids else 'not made for kids'}")
    print(f"   synthetic : {'declared altered/synthetic' if args.synthetic_media else 'not declared'}")
    print(f"   thumbnail : {args.thumbnail or '(YouTube picks one)'}")
    print(f"   notify    : {'no' if args.no_notify else 'yes'}")
    print(f"   description ({len(description.encode('utf-8'))}/{DESCRIPTION_MAX} bytes):\n{preview}")

    if problems:
        for p in problems:
            print(f"❌ {p}")
        return 1
    if not args.publish:
        print("🧪 dry run OK. Re-run with --publish to upload.")
        return 0

    body = build_body(title, description, tags, args.category, privacy, publish_at,
                      args.made_for_kids, args.synthetic_media)
    try:
        session = open_session(token, body, size, mime, notify=not args.no_notify)
        video = send_bytes(session, args.video, size, mime, ch, token)
    except UploadError as e:
        print(f"❌ {e}")
        return 1

    video_id = video.get("id")
    status = video.get("status") or {}
    if not video_id or status.get("uploadStatus") in ("rejected", "failed"):
        print(f"❌ YouTube took the upload but did not keep it: uploadStatus={status.get('uploadStatus')} "
              f"{status.get('rejectionReason') or status.get('failureReason') or ''}".rstrip())
        return 1

    print(f"✅ Uploaded to YouTube channel {channel_title!r}  video_id={video_id}")
    print(f"   url       : https://www.youtube.com/watch?v={video_id}")
    if short:
        print(f"   short     : https://www.youtube.com/shorts/{video_id}")
    if status.get("privacyStatus") and status["privacyStatus"] != privacy:
        print(f"⚠️  YouTube set the video {status['privacyStatus']}, not {privacy}. Check it in YouTube Studio.")
    print("   YouTube is still processing it: the link works, the video may take minutes to play in HD.")

    if args.thumbnail:  # the video is posted: from here on, a failure is a warning, not an exit code
        try:
            error = thumbnail.set_with_wait(channels.access_token(ch), video_id, args.thumbnail)
        except Exception as e:  # noqa: BLE001
            error = str(e)
        if error:
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "thumbnail.py")
            print(f"⚠️  thumbnail not set: {error}\n   The video is posted. To retry the thumbnail later:\n"
                  f"   python \"{script}\" {video_id} \"{args.thumbnail}\" --channel {ch.name} --publish")
        else:
            print("   ✓ thumbnail set")
    return 0


if __name__ == "__main__":
    sys.exit(main())
