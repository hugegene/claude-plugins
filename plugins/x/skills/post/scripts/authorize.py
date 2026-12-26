"""One-time setup: sign an X account in, so the scripts can post as it.

    python authorize.py signin --account <name>
        Prints an X sign-in link, then waits on http://127.0.0.1:8765/callback for
        up to 10 minutes. Open the link in a browser ON THIS MACHINE that is logged
        in to the X account that should post, and press "Authorize app". X sends the
        browser back to this script, which trades the code for the tokens, reads
        which account signed in and writes ~/.config/hugegene-tools/x-tokens.json.
        It prints the account, never a token.

    python authorize.py exchange --account <name> '<the address the browser went to>'
        Only when the browser is on another machine, so the redirect cannot reach
        this script. The code in the address works for 30 seconds: run this at once.

Why the script listens instead of asking you to paste the address back: X's sign-in
code stops working 30 seconds after X hands it out.

Needs X_CLIENT_ID, and X_CLIENT_SECRET unless the app is a Native App (see SETUP.md).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import secrets
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

import accounts
from accounts import XError

HOST, PORT   = "127.0.0.1", 8765
REDIRECT_URI = f"http://{HOST}:{PORT}/callback"  # must be in the app's callback list, character for character
PENDING_TTL  = 15 * 60  # seconds a started sign-in stays usable by `exchange`


# --------------------------------------------------------------------------- #
# The started sign-in (the PKCE verifier has to outlive the `signin` process
# only for the `exchange` fallback)
# --------------------------------------------------------------------------- #
def pending_file() -> str:
    return os.path.join(os.path.dirname(accounts.token_file()), "x-pending.json")


def _read_pending() -> dict:
    try:
        with open(pending_file(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_pending(pending: dict) -> None:
    path = pending_file()
    if not pending:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(pending, fh)


def start(name: str) -> tuple[str, str, str]:
    """Begin a sign-in. Returns (link, state, verifier) and remembers the last two."""
    client_id, _ = accounts.oauth_client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = f"{name}.{secrets.token_urlsafe(16)}"
    pending = _read_pending()
    pending[name] = {"state": state, "verifier": verifier, "created": int(time.time())}
    _write_pending(pending)
    link = accounts.AUTHORIZE_URL + "?" + urlencode({
        "response_type":         "code",
        "client_id":             client_id,
        "redirect_uri":          REDIRECT_URI,
        "scope":                 " ".join(accounts.SCOPES),
        "state":                 state,
        "code_challenge":        challenge,
        "code_challenge_method": "S256",
    }, quote_via=quote)
    return link, state, verifier


def forget(name: str, state: str | None = None) -> None:
    """Drop a started sign-in; with state, only if it is still that one."""
    pending = _read_pending()
    if name in pending and (state is None or pending[name].get("state") == state):
        del pending[name]
        _write_pending(pending)


def _span(seconds: int) -> str:
    return f"{seconds // 60} minutes" if seconds >= 120 else f"{seconds} seconds"


# --------------------------------------------------------------------------- #
# Trade the code for the tokens
# --------------------------------------------------------------------------- #
def complete(name: str, code: str, verifier: str) -> list[str]:
    """Trade the code, read which account it is and save the sign-in.

    Returns the lines to print. Raises XError when X refuses or grants too little.
    """
    data = accounts.token_request({
        "grant_type":    "authorization_code",
        "code":          code,
        "redirect_uri":  REDIRECT_URI,
        "code_verifier": verifier,
    })
    granted = set(str(data.get("scope") or "").split())
    if granted:
        missing = [s for s in ("tweet.write", "users.read") if s not in granted]
        if not granted & {"media", "media.write"}:
            missing.append("media")
        if missing:
            raise XError(f"X did not grant {', '.join(missing)}. In the X Developer Console, set the app's "
                         "permissions to Read and write, then sign in again.")
    if not data.get("refresh_token"):
        raise XError("X returned no refresh token, so the sign-in would end in 2 hours. Sign in again; "
                     "if it repeats, the app is not allowed the offline.access permission.")

    user_id, username, display_name = accounts.whoami(data["access_token"])
    record = accounts.token_fields(data)
    record.update({"user_id": user_id, "username": username, "name": display_name,
                   "signed_in_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    with accounts.locked():
        store = accounts.read_store()
        same = sorted(other for other, rec in store.items()
                      if other != name and isinstance(rec, dict) and str(rec.get("user_id")) == user_id)
        store[name] = record
        accounts.write_store(store)
    forget(name)

    lines = [f"✅ '{name}' posts to X as @{username} ({display_name}, id {user_id}).",
             f"   wrote the sign-in to {accounts.token_file()}",
             "   Keep that file on this machine only. X's refresh token works once, so a copy anywhere\n"
             "   else (another machine, a cloud environment) stops working at this machine's next refresh,\n"
             "   or stops this machine's."]
    if same:
        lines.append(f"⚠️  {' and '.join(repr(s) for s in same)} in that file is the same X account. X keeps one "
                     f"sign-in per account per app, so the older entry has stopped working: use '{name}'.")
    return lines


# --------------------------------------------------------------------------- #
# signin: wait for the browser to come back
# --------------------------------------------------------------------------- #
def _page(title: str, body: str) -> bytes:
    return (f"<!doctype html><meta charset='utf-8'><title>{html.escape(title)}</title>"
            "<body style='font-family:system-ui,sans-serif;max-width:40em;margin:4em auto;line-height:1.5'>"
            f"<h2>{html.escape(title)}</h2><p>{html.escape(body)}</p></body>").encode("utf-8")


def wait_for_redirect(name: str, state: str, verifier: str, timeout: int) -> tuple[int, list[str]]:
    """Serve http://127.0.0.1:8765/callback until the sign-in comes back or time runs out."""
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # the request line holds the code: keep it out of the output
            pass

        def _reply(self, status: int, title: str, body: str) -> None:
            page = _page(title, body)
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_GET(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if url.path != "/callback":
                self._reply(404, "Not found", "This address only takes the X sign-in redirect.")
                return
            query = parse_qs(url.query)
            if query.get("state", [""])[0] != state:
                self._reply(400, "Not this sign-in",
                            "This address is not from the sign-in link that is waiting. Open the newest link.")
                return
            if "error" in query:
                result.update(code=1, lines=[f"❌ X returned error={query['error'][0]}: access was not allowed."])
                self._reply(200, "Access was not allowed", "X did not allow access. You can close this tab.")
                return
            if "code" not in query:
                self._reply(400, "No code", "This address has no code in it.")
                return
            try:
                lines = complete(name, query["code"][0], verifier)
                result.update(code=0, lines=lines)
                self._reply(200, "Signed in", lines[0].lstrip("✅ ") + " You can close this tab.")
            except XError as e:
                result.update(code=1, lines=[f"❌ {e}"])
                self._reply(200, "Sign-in failed", f"{e} You can close this tab.")

    try:
        server = HTTPServer((HOST, PORT), Handler)
    except OSError as e:
        return 1, [f"❌ cannot listen on {HOST}:{PORT} ({e.strerror or e}). Another sign-in may still be waiting: "
                   "stop it, or wait for it to time out."]
    server.timeout = 1
    deadline = time.monotonic() + timeout
    try:
        while not result and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if not result:
        forget(name, state)
        return 1, [f"❌ no sign-in came back within {_span(timeout)}. Run signin again for a new link."]
    return result["code"], result["lines"]


def signin(name: str, timeout: int) -> int:
    link, state, verifier = start(name)
    script = os.path.abspath(__file__)
    print("Open this link in a browser ON THIS MACHINE that is logged in to the X account that should post,\n"
          "check the account named on X's page, and press Authorize app:\n")
    print(link)
    print(f"\nWaiting up to {_span(timeout)} on {REDIRECT_URI} for X to send the browser back...\n"
          "(Browser on another machine? It will fail to load that address. Within 30 seconds, copy the\n"
          f" whole address and run:  python \"{script}\" exchange --account {name} '<address>')", flush=True)
    code, lines = wait_for_redirect(name, state, verifier, timeout)
    print("\n".join(lines))
    return code


# --------------------------------------------------------------------------- #
# exchange: the browser was on another machine
# --------------------------------------------------------------------------- #
def exchange(name: str, pasted: str) -> int:
    started = _read_pending().get(name)
    if not started or time.time() - started.get("created", 0) > PENDING_TTL:
        print(f"❌ no sign-in for '{name}' was started in the last {PENDING_TTL // 60} minutes. Run signin first.")
        return 1
    pasted = pasted.strip()
    if pasted.startswith(("http://", "https://")):
        query = parse_qs(urlparse(pasted).query)
        if "error" in query:
            print(f"❌ X returned error={query['error'][0]}: access was not allowed.")
            return 1
        if "code" not in query:
            print("❌ that address has no code= in it. Copy the whole address the browser went to after "
                  "you pressed Authorize app.")
            return 1
        if query.get("state", [""])[0] != started["state"]:
            print("❌ that address is not from the newest sign-in link for this account. Run signin again "
                  "and use its link.")
            return 1
        code = query["code"][0]
    else:
        code = unquote(pasted)
    print("\n".join(complete(name, code, started["verifier"])))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sign an X account in, so the scripts can post as it.")
    sub = parser.add_subparsers(dest="step", required=True)
    p_in = sub.add_parser("signin", help="print the sign-in link and wait for the browser to come back")
    p_in.add_argument("--account", required=True, help="the name you will pass as --account when posting")
    p_in.add_argument("--timeout", type=int, default=600, help="seconds to wait for the sign-in (default 600)")
    p_ex = sub.add_parser("exchange", help="trade a pasted redirect address for the tokens (30-second limit)")
    p_ex.add_argument("--account", required=True)
    p_ex.add_argument("redirect", help="the address the browser went to after Authorize app (or its code)")
    args = parser.parse_args(argv)

    accounts.ca_bootstrap()
    try:
        name = accounts.resolve_name(args.account)
        if args.step == "signin":
            return signin(name, max(args.timeout, 30))
        return exchange(name, args.redirect)
    except XError as e:
        print(f"❌ {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
