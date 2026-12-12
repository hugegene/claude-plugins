import os
import re
from typing import Optional

import requests

from pages import get_page

BASE_URL = "https://graph.facebook.com/v19.0"

_ZWSP = "​"  # zero-width space; invisible to readers, breaks FB's URL detection
_URL_RE = re.compile(r"https?://\S+")


def _defang_urls(text: str) -> str:
    """Make any URLs in `text` undetectable to Facebook's auto-linker while
    keeping them visible to readers.

    Inserts a zero-width space into the scheme (`https://` -> `https:<zwsp>//`)
    and before every `.` of the URL, so FB neither scrapes it into a preview
    card nor linkifies the lone scheme into a broken `invalid.invalid` redirect
    (the symptom of breaking only *after* `://`). The URL still reads
    identically but renders as plain, non-clickable text — the trade-off for
    suppressing the card.
    """
    def _defang(m: "re.Match") -> str:
        url = m.group(0)
        url = url.replace("://", ":" + _ZWSP + "//", 1)  # break the scheme
        url = url.replace(".", _ZWSP + ".")              # break each host/path dot
        return url

    return _URL_RE.sub(_defang, text)


def _upload_photo_from_url(page_id: str, token: str, url: str, published: bool) -> str:
    resp = requests.post(
        f"{BASE_URL}/{page_id}/photos",
        params={"access_token": token},
        data={"url": url, "published": "true" if published else "false"},
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"photo upload failed (url={url}): {data['error'].get('message')}")
    return data["id"]


def _upload_photo_from_path(page_id: str, token: str, path: str, published: bool) -> str:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"image not found: {path}")
    with open(path, "rb") as f:
        resp = requests.post(
            f"{BASE_URL}/{page_id}/photos",
            params={"access_token": token},
            data={"published": "true" if published else "false"},
            files={"source": f},
        )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"photo upload failed (path={path}): {data['error'].get('message')}")
    return data["id"]


def post_to_facebook(
    message: str,
    image_urls: Optional[list[str]] = None,
    image_paths: Optional[list[str]] = None,
    link: Optional[str] = None,
    page: Optional[str] = None,
    suppress_preview: bool = False,
) -> dict:
    """Publish a post to the named Facebook Page (default page if page=None).

    Shapes (picked by which args are set):
      - text only:    message only
      - link card:    message + link (FB auto-renders preview from OG tags)
      - single photo: message + exactly one image (url or path)
      - multi photo:  message + multiple images (urls and/or paths mixed)

    `link` is silently dropped when images are attached (FB ignores it then).
    `image_urls` are re-hosted by FB as photo attachments — not the same as
    `link`, which renders a card.

    `suppress_preview=True` stops FB from rendering a link preview card on
    text-only posts: defangs every URL in `message` with zero-width spaces so
    FB's scraper neither builds a card nor linkifies it into a broken
    `invalid.invalid` redirect (URLs stay visible to readers but render as
    plain, non-clickable text), and drops the explicit `link` arg. No effect on
    photo posts — they never render a link card.
    """
    page_id, token = get_page(page)

    image_urls   = list(image_urls or [])
    image_paths  = list(image_paths or [])
    total_images = len(image_urls) + len(image_paths)
    dropped_link = False
    if total_images and link:
        link = None
        dropped_link = True
    if total_images == 0 and suppress_preview and link:
        link = None
        dropped_link = True

    if total_images == 0:
        post_message = _defang_urls(message) if suppress_preview else message
        payload = {"message": post_message}
        if link:
            payload["link"] = link
        resp = requests.post(
            f"{BASE_URL}/{page_id}/feed",
            params={"access_token": token},
            data=payload,
        )
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"feed post failed: {data['error'].get('message')}")
        post_id = data.get("id")
        return {
            "page":               page or "default",
            "post_id":            post_id,
            "permalink":          f"https://facebook.com/{post_id}" if post_id else None,
            "kind":               "link" if link else "text",
            "suppressed_preview": suppress_preview,
            "dropped_link":       dropped_link,
        }

    if total_images == 1:
        if image_urls:
            resp = requests.post(
                f"{BASE_URL}/{page_id}/photos",
                params={"access_token": token},
                data={"url": image_urls[0], "caption": message, "published": "true"},
            )
        else:
            path = image_paths[0]
            if not os.path.isfile(path):
                raise FileNotFoundError(f"image not found: {path}")
            with open(path, "rb") as f:
                resp = requests.post(
                    f"{BASE_URL}/{page_id}/photos",
                    params={"access_token": token},
                    data={"caption": message, "published": "true"},
                    files={"source": f},
                )
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"single-photo post failed: {data['error'].get('message')}")
        post_id = data.get("post_id")
        return {
            "page":         page or "default",
            "post_id":      post_id,
            "photo_id":     data.get("id"),
            "permalink":    f"https://facebook.com/{post_id}" if post_id else None,
            "kind":         "single_photo",
            "dropped_link": dropped_link,
        }

    media_ids  = [_upload_photo_from_url(page_id, token, u, published=False) for u in image_urls]
    media_ids += [_upload_photo_from_path(page_id, token, p, published=False) for p in image_paths]

    payload = {"message": message}
    for i, mid in enumerate(media_ids):
        payload[f"attached_media[{i}]"] = '{"media_fbid":"' + mid + '"}'

    resp = requests.post(
        f"{BASE_URL}/{page_id}/feed",
        params={"access_token": token},
        data=payload,
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"multi-photo feed post failed: {data['error'].get('message')}")
    post_id = data.get("id")
    return {
        "page":               page or "default",
        "post_id":            post_id,
        "attached_photo_ids": media_ids,
        "permalink":          f"https://facebook.com/{post_id}" if post_id else None,
        "kind":               "multi_photo",
        "dropped_link":       dropped_link,
    }


# --------------------------------------------------------------------------- #
# Guarded CLI — previews unless --publish (mirrors upload_reel.py)
# --------------------------------------------------------------------------- #
def _classify_images(images: list[str]) -> tuple[list[str], list[str]]:
    """Split --image values into (urls, local paths) by scheme."""
    urls  = [i for i in images if i.startswith(("http://", "https://"))]
    paths = [i for i in images if not i.startswith(("http://", "https://"))]
    return urls, paths


if __name__ == "__main__":
    import argparse
    import json as _json

    from pages import get_page as _get_page  # importing pages loads the .env

    parser = argparse.ArgumentParser(
        description="Publish a post to a Facebook Page (guarded: previews unless --publish).")
    msg = parser.add_mutually_exclusive_group(required=True)
    msg.add_argument("message", nargs="?", help="Post text")
    msg.add_argument("--message-file", help="Read post text from a file (long/multiline/emoji)")
    parser.add_argument("--page", default=None,
                        help="Page name, as in FACEBOOK_PAGE_<NAME>_ID (default: FACEBOOK_DEFAULT_PAGE)")
    parser.add_argument("--image", action="append", default=[], metavar="PATH_OR_URL",
                        help="Attach a photo (local path or http(s) URL). Repeatable.")
    parser.add_argument("--link", default=None,
                        help="Attach a link (renders a preview card; dropped if images present)")
    parser.add_argument("--suppress-preview", action="store_true",
                        help="Stop FB rendering a link-preview card on a text-only post")
    parser.add_argument("--publish", action="store_true",
                        help="Actually post. WITHOUT this flag it is a dry-run preview.")
    args = parser.parse_args()

    message = args.message
    if args.message_file:
        with open(args.message_file, "r", encoding="utf-8") as fh:
            message = fh.read().strip()

    image_urls, image_paths = _classify_images(args.image)
    total_images = len(image_urls) + len(image_paths)

    if not args.publish:
        kind = ("multi_photo" if total_images > 1
                else "single_photo" if total_images == 1
                else "link" if args.link and not args.suppress_preview
                else "text")
        # resolve the page id without leaking the token
        try:
            page_id, _ = _get_page(args.page)
        except Exception as e:  # noqa: BLE001
            page_id = f"<unresolved: {e}>"
        preview = {
            "action":      "dry_run (no --publish)",
            "page":        args.page or "default",
            "page_id":     page_id,
            "kind":        kind,
            "message":     message,
            "image_urls":  image_urls,
            "image_paths": image_paths,
            "link":        args.link if total_images == 0 and not args.suppress_preview else None,
            "dropped_link": bool(args.link and (total_images > 0 or args.suppress_preview)),
        }
        print("🧪 dry-run — nothing posted. Re-run with --publish to post.")
        print(_json.dumps(preview, indent=2, ensure_ascii=False))
        raise SystemExit(0)

    # live post — make the Graph API call work behind the local TLS proxy
    from upload_reel import _macos_ca_bootstrap
    _macos_ca_bootstrap()

    result = post_to_facebook(
        message=message,
        image_urls=image_urls or None,
        image_paths=image_paths or None,
        link=args.link,
        page=args.page,
        suppress_preview=args.suppress_preview,
    )
    print(_json.dumps(result, indent=2, ensure_ascii=False))
