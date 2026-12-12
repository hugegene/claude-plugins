import os
from typing import Optional

import requests
try:  # optional: without python-dotenv, credentials come from the environment alone
    from dotenv import find_dotenv, load_dotenv
except ImportError:
    find_dotenv = load_dotenv = None

from pages import get_page

if load_dotenv:
    load_dotenv(find_dotenv(usecwd=True))  # the .env of the folder you run in, not this script's

REEL_DESC  = os.getenv("REEL_DESCRIPTION", "")
REEL_TITLE = os.getenv("REEL_TITLE", "")

GRAPH_BASE = "https://graph.facebook.com/v19.0"


def upload_reel_to_facebook(
    video_path: str,
    page: Optional[str] = None,
    description: Optional[str] = None,
    title: Optional[str] = None,
    privacy: str = "EVERYONE",
    dry_run: bool = False,
) -> bool:
    """
    Upload a video file as a Facebook Reel to the named Page (default if page=None).
    Uses the Resumable Upload protocol required by the Graph API.

    Args:
        video_path:  Path to the .mp4 to publish.
        page:        Page name (FACEBOOK_PAGE_<NAME>_ID and _TOKEN); None = FACEBOOK_DEFAULT_PAGE.
        description: Reel caption. Falls back to the REEL_DESCRIPTION env var when None.
        title:       Reel title. Falls back to the REEL_TITLE env var when None.
        privacy:     Privacy value for the published Reel (default "EVERYONE").
        dry_run:     If True, validate + preview only — does NOT call the Graph API.

    Returns True on success (or a clean dry-run), False on failure.
    """
    description = description if description is not None else REEL_DESC
    title       = title if title is not None else REEL_TITLE

    if not os.path.exists(video_path):
        print(f"❌ Video not found: {video_path}")
        return False

    try:
        page_id, token = get_page(page)
    except RuntimeError as e:
        print(f"⚠️  Facebook upload skipped — {e}")
        return False

    video_size = os.path.getsize(video_path)

    if dry_run:
        preview = description if len(description) <= 400 else description[:397] + "..."
        print("🧪 dry_run=true — nothing will be posted")
        print(f"   page    : {page or 'default'}  (id={page_id})")
        print(f"   video   : {video_path}  ({video_size / 1_048_576:.1f} MB)")
        print(f"   title   : {title}")
        print(f"   privacy : {privacy}")
        print(f"   caption :\n{preview}")
        return True

    print(f"\n📤 Initialising Facebook Reel upload (page={page or 'default'})...")
    init_resp = requests.post(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        params={"access_token": token},
        json={"upload_phase": "start", "file_size": video_size},
    )
    init_data = init_resp.json()
    if "error" in init_data:
        print(f"❌ Upload init failed: {init_data['error']['message']}")
        return False

    video_id   = init_data.get("video_id")
    upload_url = init_data.get("upload_url")
    print(f"   video_id  : {video_id}")

    print("   Uploading video bytes...")
    with open(video_path, "rb") as f:
        video_bytes = f.read()

    upload_resp = requests.post(
        upload_url,
        headers={
            "Authorization": f"OAuth {token}",
            "offset":        "0",
            "file_size":     str(video_size),
        },
        data=video_bytes,
    )
    upload_data = upload_resp.json()
    if not upload_data.get("success"):
        print(f"❌ Binary upload failed: {upload_data}")
        return False
    print("   ✓ Video bytes uploaded")

    print("   Publishing Reel...")
    pub_resp = requests.post(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        params={"access_token": token},
        json={
            "upload_phase": "finish",
            "video_id":     video_id,
            "video_state":  "PUBLISHED",
            "description":  description,
            "title":        title,
            "privacy":      {"value": privacy},
        },
    )
    pub_data = pub_resp.json()
    if pub_data.get("success"):
        print(f"✅ Reel published to Facebook Page!  video_id={video_id}")
        print(f"   url       : https://www.facebook.com/reel/{video_id}")
        return True
    else:
        print(f"❌ Publish step failed: {pub_data}")
        return False


def _macos_ca_bootstrap() -> None:
    """Local-CLI convenience: behind a TLS-intercepting proxy Python's certifi
    bundle doesn't trust the corporate root, so requests to graph.facebook.com
    fail. Point requests at the keychain roots. No-op off macOS, in the
    container, or if already configured. (Mirrors fed_hike_probability.py.)"""
    import subprocess
    import sys
    import tempfile

    if os.environ.get("REQUESTS_CA_BUNDLE") or sys.platform != "darwin":
        return
    pem = os.path.join(tempfile.gettempdir(), "macos_ca_bundle.pem")
    if not (os.path.exists(pem) and os.path.getsize(pem) > 1000):
        try:
            with open(pem, "wb") as fh:
                for kc in ("/System/Library/Keychains/SystemRootCertificates.keychain",
                           "/Library/Keychains/System.keychain"):
                    try:
                        fh.write(subprocess.check_output(
                            ["security", "find-certificate", "-a", "-p", kc]))
                    except Exception:
                        pass
        except Exception:
            return
    if os.path.exists(pem) and os.path.getsize(pem) > 1000:
        for var in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE", "CURL_CA_BUNDLE"):
            os.environ.setdefault(var, pem)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Publish a video as a Facebook Reel (guarded: previews unless --publish).")
    parser.add_argument("video", help="Path to the .mp4 reel")
    parser.add_argument("--page", default=None,
                        help="Page name, as in FACEBOOK_PAGE_<NAME>_ID (default: FACEBOOK_DEFAULT_PAGE)")
    cap = parser.add_mutually_exclusive_group(required=True)
    cap.add_argument("--caption", help="Reel caption text")
    cap.add_argument("--caption-file", help="Read caption from a file (best for long/multiline/emoji)")
    parser.add_argument("--title", default=None, help="Reel title (default: REEL_TITLE env)")
    parser.add_argument("--privacy", default="EVERYONE", help="Privacy value (default EVERYONE)")
    parser.add_argument("--publish", action="store_true",
                        help="Actually publish. WITHOUT this flag it is a dry-run preview.")
    args = parser.parse_args()

    caption = args.caption
    if args.caption_file:
        with open(args.caption_file, "r", encoding="utf-8") as fh:
            caption = fh.read().strip()

    if args.publish:
        _macos_ca_bootstrap()  # make the live Graph API call work behind the local proxy

    ok = upload_reel_to_facebook(
        args.video,
        page=args.page,
        description=caption,
        title=args.title,
        privacy=args.privacy,
        dry_run=not args.publish,
    )
    raise SystemExit(0 if ok else 1)
