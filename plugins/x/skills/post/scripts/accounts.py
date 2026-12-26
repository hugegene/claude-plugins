"""Name-keyed registry of X (Twitter) accounts, and the calls every script needs:
keep an account's sign-in alive, and send a request to the X API as that account.

Two kinds of credential, kept in two places.

The app. Typed once by hand, never changes. Read from the environment, then the .env
of the folder you run in, then ~/.config/hugegene-tools/.env:
    X_CLIENT_ID         the OAuth 2.0 client id of the app in the X Developer Console
    X_CLIENT_SECRET     its client secret. Leave it unset for a "Native App" (a public client)
    X_DEFAULT_ACCOUNT   optional: the account name used when --account is left out
    X_TOKEN_FILE        optional: another path for the sign-in file below

Each account's sign-in. Written by authorize.py and rewritten by every refresh, in
~/.config/hugegene-tools/x-tokens.json:
    {"<name>": {"refresh_token", "access_token", "expires_at", "user_id", "username", ...}}

Why a second file: X's refresh token works once. Every refresh returns a new one, and
the one that was sent stops working. So it cannot sit in a hand-edited .env, and it
cannot be copied anywhere else (a cloud environment's variables, another machine): the
first refresh from one copy leaves every other copy dead.
"""
from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import requests

try:  # no file locking on Windows: two runs at once could then spend the same refresh token
    import fcntl
except ImportError:
    fcntl = None

try:  # optional: without python-dotenv, the app's credentials come from the environment alone
    from dotenv import find_dotenv, load_dotenv
except ImportError:
    find_dotenv = load_dotenv = None

# One file that every repo on this machine reads, so the app is set up once, not per repo.
SHARED_ENV = os.path.expanduser("~/.config/hugegene-tools/.env")
DEFAULT_TOKEN_FILE = "~/.config/hugegene-tools/x-tokens.json"

if load_dotenv:
    # Neither load replaces a variable that is already set: the environment wins, then
    # the repo's .env, then the shared file.
    load_dotenv(find_dotenv(usecwd=True))  # the .env of the folder you run in, not this script's
    if os.path.isfile(SHARED_ENV):
        load_dotenv(SHARED_ENV)

API_BASE      = "https://api.x.com"
AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
TOKEN_PATH    = "/2/oauth2/token"
SCOPES = (
    "tweet.read",      # required next to tweet.write
    "tweet.write",     # create a post
    "users.read",      # read which account the token is for
    "media",           # upload images and video (the older name was media.write)
    "offline.access",  # get a refresh token, so the sign-in outlives the 2-hour access token
)
REFRESH_MARGIN = 300  # seconds: an access token this close to its end is replaced before use


class XError(RuntimeError):
    pass


class NetworkError(XError):
    """The request got no answer, so it is not known whether X acted on it."""


@dataclass
class Account:
    name: str          # the local name, as passed to --account
    user_id: str
    username: str      # the @handle, without the @
    display_name: str


# --------------------------------------------------------------------------- #
# The app
# --------------------------------------------------------------------------- #
def resolve_name(name: Optional[str]) -> str:
    resolved = (name or os.getenv("X_DEFAULT_ACCOUNT") or "").strip().lower()
    if not resolved:
        raise XError("no X account named. Pass --account <name>, or set X_DEFAULT_ACCOUNT.")
    if not re.fullmatch(r"[a-z0-9_-]+", resolved):
        raise XError(f"the account name {resolved!r} may hold only letters, digits, '-' and '_'.")
    return resolved


def oauth_client() -> tuple[str, Optional[str]]:
    """(client id, client secret or None). A Native App has no secret."""
    client_id = (os.getenv("X_CLIENT_ID") or "").strip()
    if not client_id:
        raise XError("the X app is not configured. Expected X_CLIENT_ID (and X_CLIENT_SECRET, unless "
                     "the app's type is Native App). See SETUP.md.")
    return client_id, (os.getenv("X_CLIENT_SECRET") or "").strip() or None


# --------------------------------------------------------------------------- #
# The sign-in file
# --------------------------------------------------------------------------- #
def token_file() -> str:
    return os.path.abspath(os.path.expanduser(os.getenv("X_TOKEN_FILE") or DEFAULT_TOKEN_FILE))


@contextmanager
def locked():
    """One process at a time may read, refresh and rewrite the sign-in file: X fails the
    second of two refreshes made with the same refresh token."""
    path = token_file() + ".lock"
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path, "a") as fh:
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
        yield  # closing the file releases the lock


def read_store() -> dict:
    path = token_file()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except ValueError:
        raise XError(f"{path} is not valid JSON. Restore it, or delete it and sign in again "
                     "with authorize.py.") from None
    if not isinstance(data, dict):
        raise XError(f"{path} does not hold a JSON object. Delete it and sign in again with authorize.py.")
    return data


def write_store(store: dict) -> None:
    """Replace the sign-in file in one step, readable by its owner only."""
    path = token_file()
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".x-tokens-", suffix=".tmp")  # created with mode 600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(store, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _record(name: str, store: dict) -> dict:
    rec = store.get(name)
    if not isinstance(rec, dict) or not rec.get("refresh_token"):
        raise XError(f"the X account '{name}' is not signed in on this machine: {token_file()} has no "
                     f"entry for it. Sign in with: authorize.py signin --account {name}  (see SETUP.md)")
    return rec


def get_account(name: Optional[str] = None) -> Account:
    """The account as the sign-in recorded it. Reads the file; calls nothing."""
    resolved = resolve_name(name)
    rec = _record(resolved, read_store())
    return Account(resolved, str(rec.get("user_id") or ""), str(rec.get("username") or ""),
                   str(rec.get("name") or ""))


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #
def _json(resp: requests.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


_TOKEN_HINTS = {
    "invalid_request": "X did not accept the code or refresh token. A sign-in code works once and for "
                       "30 seconds; a refresh token works once and lasts about 6 months unused. "
                       "Sign in again with authorize.py.",
    "invalid_grant": "the sign-in ended: the refresh token was already used, ran out or was revoked. "
                     "Sign in again with authorize.py.",
    "invalid_client": "X_CLIENT_ID or X_CLIENT_SECRET is wrong. An app of type 'Web App, Automated App "
                      "or Bot' needs X_CLIENT_SECRET; a 'Native App' must not have one set.",
    "unauthorized_client": "X_CLIENT_ID or X_CLIENT_SECRET is wrong. An app of type 'Web App, Automated "
                           "App or Bot' needs X_CLIENT_SECRET; a 'Native App' must not have one set.",
}


def token_request(fields: dict) -> dict:
    """POST to X's token endpoint. Raises XError with a hint; never echoes a secret or a token."""
    client_id, secret = oauth_client()
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    fields = dict(fields)
    if secret:  # a confidential client proves itself with HTTP Basic
        basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
        headers["Authorization"] = f"Basic {basic}"
    else:       # a public client names itself in the body
        fields["client_id"] = client_id
    try:
        resp = requests.post(API_BASE + TOKEN_PATH, data=fields, headers=headers, timeout=30)
    except requests.RequestException as e:
        raise XError(f"could not reach X's token endpoint ({type(e).__name__}). If the next run says the "
                     "sign-in ended, X got this request and its reply was lost: sign in again.") from None
    data = _json(resp)
    if resp.status_code != 200 or "access_token" not in data:
        err = str(data.get("error") or f"HTTP {resp.status_code}")
        described = str(data.get("error_description") or "")
        hint = _TOKEN_HINTS.get(err, "")
        raise XError(f"X refused the token request ({err}{': ' + described if described else ''}). {hint}".strip())
    return data


def token_fields(data: dict) -> dict:
    """What a token response adds to an account's record."""
    fields = {
        "access_token": data["access_token"],
        "expires_at":   int(time.time()) + int(data.get("expires_in") or 7200),
        "refreshed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if data.get("refresh_token"):
        fields["refresh_token"] = data["refresh_token"]
    if data.get("scope"):
        fields["scope"] = data["scope"]
    return fields


def access_token(name: str, *, force: bool = False) -> str:
    """A working access token for the account, refreshing the sign-in when the stored one
    has run out (or always, with force).

    The refresh spends the refresh token, so before it is sent the sign-in file is
    rewritten once to prove the replacement can be saved, and the replacement is saved
    before the new access token is handed out.
    """
    with locked():
        store = read_store()
        rec = _record(name, store)
        left = float(rec.get("expires_at") or 0) - time.time()
        if not force and rec.get("access_token") and left > REFRESH_MARGIN:
            return rec["access_token"]
        try:
            write_store(store)
        except OSError as e:
            raise XError(f"cannot write {token_file()} ({e.strerror or e}). Not refreshing the sign-in: "
                         "X's refresh token works once, and its replacement could not be saved.") from None
        data = token_request({"grant_type": "refresh_token", "refresh_token": rec["refresh_token"]})
        rec.update(token_fields(data))
        store[name] = rec
        write_store(store)
        return rec["access_token"]


def sign_in_state(name: str) -> str:
    """One line on the stored sign-in, for a preview. Reads the file; calls nothing."""
    rec = _record(name, read_store())
    left = float(rec.get("expires_at") or 0) - time.time()
    if rec.get("access_token") and left > REFRESH_MARGIN:
        return f"access token good for another {int(left // 60)} min"
    return "access token ran out; the refresh token renews it"


# --------------------------------------------------------------------------- #
# Requests as the account
# --------------------------------------------------------------------------- #
def api_error(resp: requests.Response) -> str:
    """One line from an X API error response: status, what X said, and what to do about it."""
    data = _json(resp)
    said = []
    for part in (data.get("title"), data.get("detail")):
        if part and str(part) not in said:
            said.append(str(part))
    for err in data.get("errors") or []:
        message = err.get("message") or err.get("detail") if isinstance(err, dict) else None
        if message and str(message) not in said:
            said.append(str(message))
    text = " ".join(said) or resp.text[:300].strip() or "(empty reply)"
    kind = str(data.get("type") or "")
    hint = ""
    if resp.status_code == 402 or "credits" in kind:
        hint = "The developer account has no credits left: add credits at https://console.x.com."
    elif resp.status_code == 429:
        reset = resp.headers.get("x-rate-limit-reset")
        wait = resp.headers.get("retry-after")
        if wait and wait.isdigit():
            hint = f"Rate limit: X takes requests again in {wait} s."
        elif reset and reset.isdigit():
            when = datetime.fromtimestamp(int(reset), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            hint = f"Rate limit: X takes requests again at {when}."
        else:
            hint = "Rate limit reached."
    elif resp.status_code == 401:
        hint = "X did not accept the sign-in. Sign in again with authorize.py."
    elif resp.status_code == 403 and "duplicate" in text.lower():
        hint = "X refuses a post whose text matches a recent post from the same account."
    elif resp.status_code == 403 and ("scope" in kind or data.get("missing_scopes")):
        missing = ", ".join(data.get("missing_scopes") or [])
        hint = f"The sign-in lacks a permission{' (' + missing + ')' if missing else ''}: sign in again with authorize.py."
    return f"HTTP {resp.status_code}: {text}" + (f" {hint}" if hint else "")


class Client:
    """Sends requests to the X API as one account."""

    def __init__(self, account: Account):
        self.account = account
        self.token = access_token(account.name)

    def request(self, method: str, path: str, *, timeout: int = 60, **kwargs) -> requests.Response:
        """One request. A 401 reply gets one fresh access token and one more try; nothing
        else is retried here. A request that gets no answer raises NetworkError."""
        for attempt in (1, 2):
            try:
                resp = requests.request(method, API_BASE + path, timeout=timeout,
                                        headers={"Authorization": f"Bearer {self.token}"}, **kwargs)
            except requests.RequestException as e:
                raise NetworkError(f"network error ({type(e).__name__}) on {method} {path}") from None
            if resp.status_code == 401 and attempt == 1:
                self.token = access_token(self.account.name, force=True)
                continue
            return resp
        return resp


def whoami(token: str) -> tuple[str, str, str]:
    """(user id, username, display name) of the account an access token acts for."""
    try:
        resp = requests.get(f"{API_BASE}/2/users/me", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    except requests.RequestException as e:
        raise XError(f"could not reach the X API ({type(e).__name__})") from None
    user = _json(resp).get("data")
    if resp.status_code != 200 or not isinstance(user, dict) or not user.get("id"):
        raise XError(f"could not read which account signed in: {api_error(resp)}")
    return str(user["id"]), str(user.get("username") or ""), str(user.get("name") or "")


def ca_bootstrap() -> None:
    """Local-CLI convenience: behind a TLS-intercepting proxy Python's certifi bundle
    doesn't trust the corporate root, so requests to api.x.com fail. Point requests at
    the macOS keychain roots. No-op off macOS or if already configured. (Same as the
    facebook and youtube plugins.)"""
    import subprocess
    import sys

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
