"""Set a video's custom thumbnail (guarded: previews unless --publish).

    python thumbnail.py <video_id> <image.jpg|png> --channel <name> [--publish]

upload_video.py --thumbnail calls set_with_wait() itself. Run this script only
to retry a thumbnail that upload_video.py reported as not set. YouTube takes a
custom thumbnail only from a channel that is verified (by phone), and for a
Short only once the video has finished processing.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import requests

import channels
from channels import api_error, auth

MAX_BYTES  = 2 * 1024 * 1024
EXTENSIONS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def check(path: str) -> list[str]:
    """What is wrong with the image file, if anything."""
    if not os.path.isfile(path):
        return [f"thumbnail not found: {path}"]
    problems = []
    if os.path.splitext(path)[1].lower() not in EXTENSIONS:
        problems.append("the thumbnail must be a .jpg or .png")
    if os.path.getsize(path) > MAX_BYTES:
        problems.append(f"the thumbnail is {os.path.getsize(path) / 1_048_576:.1f} MB; YouTube allows 2 MB")
    return problems


def set_thumbnail(token: str, video_id: str, path: str) -> None:
    mime = EXTENSIONS[os.path.splitext(path)[1].lower()]
    with open(path, "rb") as fh:
        image = fh.read()
    try:
        resp = requests.post(f"{channels.UPLOAD_BASE}/thumbnails/set",
                             params={"videoId": video_id, "uploadType": "media"},
                             headers={**auth(token), "Content-Type": mime}, data=image, timeout=120)
    except requests.RequestException as e:
        raise RuntimeError(f"network error ({type(e).__name__})") from None
    if resp.status_code != 200:
        raise RuntimeError(api_error(resp))


def processing_status(token: str, video_id: str) -> str | None:
    try:
        resp = requests.get(f"{channels.API_BASE}/videos",
                            params={"part": "processingDetails", "id": video_id},
                            headers=auth(token), timeout=30)
    except requests.RequestException:
        return None
    if resp.status_code != 200:
        return None
    items = channels._json(resp).get("items") or []
    return (items[0].get("processingDetails") or {}).get("processingStatus") if items else None


def set_with_wait(token: str, video_id: str, path: str, wait_seconds: int = 600) -> str | None:
    """Set the thumbnail. If YouTube refuses, wait for processing to finish and try once more.

    Returns None when the thumbnail is set, else the error.
    """
    try:
        set_thumbnail(token, video_id, path)
        return None
    except RuntimeError as first:
        print(f"   thumbnail refused ({first}); waiting for YouTube to finish processing, then trying again")
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        time.sleep(20)
        if processing_status(token, video_id) != "processing":
            break
    try:
        set_thumbnail(token, video_id, path)
        return None
    except RuntimeError as e:
        return str(e)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set a YouTube video's thumbnail (previews unless --publish).")
    parser.add_argument("video_id")
    parser.add_argument("image", help="a .jpg or .png of at most 2 MB")
    parser.add_argument("--channel", default=None, help="channel name, as in YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN")
    parser.add_argument("--publish", action="store_true", help="Actually set it. WITHOUT this flag it is a dry run.")
    args = parser.parse_args(argv)

    problems = check(args.image)
    channels.ca_bootstrap()
    try:
        _, token, channel_id, title = channels.connect(args.channel)
        print(f"   channel : {title} ({channel_id})")
    except RuntimeError as e:
        problems.append(f"channel: {e}")
    print(f"   video   : https://www.youtube.com/watch?v={args.video_id}")
    print(f"   image   : {args.image}")
    if problems:
        for p in problems:
            print(f"❌ {p}")
        return 1
    if not args.publish:
        print("🧪 dry run — nothing changed. Re-run with --publish to set the thumbnail.")
        return 0
    error = set_with_wait(token, args.video_id, args.image)
    if error:
        print(f"❌ thumbnail not set: {error}")
        return 1
    print("✅ thumbnail set")
    return 0


if __name__ == "__main__":
    sys.exit(main())
