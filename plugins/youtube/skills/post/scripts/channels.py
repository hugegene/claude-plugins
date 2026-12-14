"""Name-keyed registry of YouTube channel credentials, and the calls every script
needs: trade the refresh token for an access token, and ask which channel that
token posts to.

Env convention:
    YOUTUBE_CLIENT_ID                     OAuth client id (a "Desktop app" client)
    YOUTUBE_CLIENT_SECRET                 its client secret
    YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN  refresh token for the channel, from authorize.py
    YOUTUBE_CHANNEL_<NAME>_ID             optional: the channel id the token must post to
    YOUTUBE_DEFAULT_CHANNEL               optional: name used when --channel is left out

<NAME> is the channel name upper-cased, with anything but letters and digits as "_".
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional

import requests

try:  # optional: without python-dotenv, credentials come from the environment alone
    from dotenv import find_dotenv, load_dotenv
except ImportError:
    find_dotenv = load_dotenv = None

# One file that every repo on this machine reads, so a channel is set up once, not per repo.
SHARED_ENV = os.path.expanduser("~/.config/hugegene-tools/.env")

if load_dotenv:
    # Neither load replaces a variable that is already set: the environment wins, then
    # the repo's .env, then the shared file.
    load_dotenv(find_dotenv(usecwd=True))  # the .env of the folder you run in, not this script's
    if os.path.isfile(SHARED_ENV):
        load_dotenv(SHARED_ENV)

TOKEN_URL   = "https://oauth2.googleapis.com/token"
API_BASE    = "https://www.googleapis.com/youtube/v3"
UPLOAD_BASE = "https://www.googleapis.com/upload/youtube/v3"
SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",    # upload videos, set thumbnails
    "https://www.googleapis.com/auth/youtube.readonly",  # read which channel the token is for
)


@dataclass
class Channel:
    name: str
    client_id: str
    client_secret: str
    refresh_token: str
    expected_id: Optional[str]


def env_key(name: str, suffix: str) -> str:
    return "YOUTUBE_CHANNEL_" + re.sub(r"[^A-Z0-9]", "_", name.upper()) + "_" + suffix


def resolve_name(name: Optional[str]) -> str:
    resolved = (name or os.getenv("YOUTUBE_DEFAULT_CHANNEL") or "").strip().lower()
    if not resolved:
        raise RuntimeError("no YouTube channel named. Pass --channel <name>, or set YOUTUBE_DEFAULT_CHANNEL.")
    return resolved


def oauth_client() -> tuple[str, str]:
    client_id, secret = os.getenv("YOUTUBE_CLIENT_ID"), os.getenv("YOUTUBE_CLIENT_SECRET")
    missing = [k for k, v in (("YOUTUBE_CLIENT_ID", client_id), ("YOUTUBE_CLIENT_SECRET", secret)) if not v]
    if missing:
        raise RuntimeError(f"YouTube OAuth client not configured. Expected {' and '.join(missing)}.")
    return client_id, secret


def get_channel(name: Optional[str] = None) -> Channel:
    resolved = resolve_name(name)
    client_id, secret = oauth_client()
    token_var = env_key(resolved, "REFRESH_TOKEN")
    refresh_token = os.getenv(token_var)
    if not refresh_token:
        raise RuntimeError(f"YouTube channel '{resolved}' not configured. Expected {token_var} "
                           "(authorize.py writes it).")
    return Channel(resolved, client_id, secret, refresh_token, os.getenv(env_key(resolved, "ID")) or None)


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _json(resp: requests.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def api_error(resp: requests.Response) -> str:
    """One line from a Google API error response: status, reasons, message."""
    err = _json(resp).get("error")
    if isinstance(err, dict):
        reasons = ",".join(e.get("reason", "") for e in err.get("errors", []) if e.get("reason"))
        return f"HTTP {resp.status_code} {reasons}: {err.get('message', '')}".strip()
    return f"HTTP {resp.status_code}: {resp.text[:300]}"


_TOKEN_HINTS = {
    "invalid_grant": "the sign-in expired or was revoked. Run authorize.py again "
                     "(while the Google Cloud app is in Testing, Google ends it every 7 days).",
    "invalid_client": "YOUTUBE_CLIENT_ID or YOUTUBE_CLIENT_SECRET is wrong, or the client was deleted.",
    "unauthorized_client": "the refresh token was issued to a different OAuth client than YOUTUBE_CLIENT_ID.",
}


def token_request(fields: dict) -> dict:
    """POST to Google's token endpoint. Raises RuntimeError with a hint; never echoes a secret."""
    try:
        resp = requests.post(TOKEN_URL, data=fields, timeout=30)
    except requests.RequestException as e:
        raise RuntimeError(f"could not reach Google's token endpoint ({type(e).__name__})") from None
    data = _json(resp)
    if resp.status_code != 200 or "access_token" not in data:
        err = data.get("error", f"HTTP {resp.status_code}")
        hint = _TOKEN_HINTS.get(err, data.get("error_description", ""))
        raise RuntimeError(f"Google refused the token request ({err}): {hint}")
    return data


def access_token(ch: Channel) -> str:
    return token_request({
        "client_id":     ch.client_id,
        "client_secret": ch.client_secret,
        "refresh_token": ch.refresh_token,
        "grant_type":    "refresh_token",
    })["access_token"]


def whoami(token: str) -> tuple[str, str]:
    """(channel id, channel title) of the channel this access token posts to."""
    try:
        resp = requests.get(f"{API_BASE}/channels", params={"part": "snippet", "mine": "true"},
                            headers=auth(token), timeout=30)
    except requests.RequestException as e:
        raise RuntimeError(f"could not reach the YouTube API ({type(e).__name__})") from None
    if resp.status_code != 200:
        raise RuntimeError(f"could not read the channel: {api_error(resp)}")
    items = _json(resp).get("items") or []
    if not items:
        raise RuntimeError("this Google account has no YouTube channel. Run authorize.py again "
                           "and pick the account or brand account that owns the channel.")
    return items[0]["id"], items[0]["snippet"]["title"]


def connect(name: Optional[str]) -> tuple[Channel, str, str, str]:
    """Resolve the channel, get an access token and check whose channel it is.

    Returns (channel, access token, channel id, channel title). Raises RuntimeError
    when credentials are missing or wrong, or the token posts to another channel
    than YOUTUBE_CHANNEL_<NAME>_ID names.
    """
    ch = get_channel(name)
    token = access_token(ch)
    channel_id, title = whoami(token)
    if ch.expected_id and channel_id != ch.expected_id:
        raise RuntimeError(
            f"the token for '{ch.name}' posts to the channel {title!r} ({channel_id}), but "
            f"{env_key(ch.name, 'ID')} is {ch.expected_id}. Run authorize.py again and pick the right channel.")
    return ch, token, channel_id, title


def ca_bootstrap() -> None:
    """Local-CLI convenience: behind a TLS-intercepting proxy Python's certifi
    bundle doesn't trust the corporate root, so requests to googleapis.com fail.
    Point requests at the macOS keychain roots. No-op off macOS or if already
    configured. (Same as the facebook plugin's _macos_ca_bootstrap.)"""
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
