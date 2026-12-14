"""One-time setup: get the refresh token that lets the scripts post to a channel.

    python authorize.py url --channel <name>
        Prints a Google sign-in link. Open it in any browser, pick the channel's
        account, allow both permissions. The browser then goes to
        http://127.0.0.1:8765/?state=...&code=... and shows "can't connect":
        that is expected. Copy that whole address from the address bar.

    python authorize.py exchange --channel <name> '<the address you copied>'
        Trades the code for a refresh token, asks Google which channel it posts
        to, and writes YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN and
        YOUTUBE_CHANNEL_<NAME>_ID into ~/.config/hugegene-tools/.env, which every
        repo on this machine reads. Prints the channel, never the token.

Needs YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET (see SETUP.md).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from urllib.parse import parse_qs, unquote, urlencode, urlparse

import channels

AUTH_URL     = "https://accounts.google.com/o/oauth2/v2/auth"
REDIRECT_URI = "http://127.0.0.1:8765"  # a loopback address: Desktop app clients accept any port


def auth_link(channel: str) -> str:
    client_id, _ = channels.oauth_client()
    return AUTH_URL + "?" + urlencode({
        "client_id":     client_id,
        "redirect_uri":  REDIRECT_URI,
        "response_type": "code",
        "scope":         " ".join(channels.SCOPES),
        "access_type":   "offline",  # ask for a refresh token
        "prompt":        "consent",  # and get one even if this app was allowed before
        "state":         channel,
    })


def read_code(pasted: str, channel: str) -> str:
    """The authorization code from the pasted redirect address, or a bare code."""
    pasted = pasted.strip()
    if not pasted.startswith(("http://", "https://")):
        return unquote(pasted)
    query = parse_qs(urlparse(pasted).query)
    if "error" in query:
        raise RuntimeError(f"Google returned error={query['error'][0]}: access was not allowed.")
    if "code" not in query:
        raise RuntimeError("that address has no code= in it. Copy the whole address the browser "
                           "went to after you allowed access.")
    state = query.get("state", [""])[0]
    if state and state != channel:
        raise RuntimeError(f"that address is from a sign-in for the channel '{state}', not '{channel}'.")
    return query["code"][0]


def repo_env_file() -> str:
    """The .env the scripts find from the working directory, or "" if there is none."""
    return channels.find_dotenv(usecwd=True) if channels.find_dotenv else ""


def keys_in(path: str) -> set:
    keys = set()
    for line in open(path, encoding="utf-8").read().splitlines():
        key = line.split("=", 1)[0].strip()
        keys.add(key[len("export "):].strip() if key.startswith("export ") else key)
    return keys


def set_env_vars(path: str, values: dict) -> None:
    """Set KEY=value lines in a .env file, replacing the old lines for those keys."""
    created = not os.path.exists(path)
    if created:
        os.makedirs(os.path.dirname(os.path.abspath(path)), mode=0o700, exist_ok=True)
    lines = [] if created else open(path, encoding="utf-8").read().splitlines()
    out, written = [], set()
    for line in lines:
        key = line.split("=", 1)[0].strip()
        key = key[len("export "):].strip() if key.startswith("export ") else key
        if "=" in line and key in values:
            if key not in written:
                out.append(f"{key}={values[key]}")
                written.add(key)
            continue
        out.append(line)
    out += [f"{k}={v}" for k, v in values.items() if k not in written]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    if created:
        os.chmod(path, 0o600)


def warn_if_tracked(path: str) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    try:
        inside = subprocess.run(["git", "-C", folder, "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True).returncode == 0
        if inside and subprocess.run(["git", "-C", folder, "check-ignore", "-q", path]).returncode != 0:
            print(f"⚠️  {path} is not gitignored. Add .env to .gitignore before you commit: "
                  "it now holds a refresh token.")
    except FileNotFoundError:
        pass  # no git on this machine


def exchange(channel: str, pasted: str, env_file: str) -> int:
    code = read_code(pasted, channel)
    client_id, secret = channels.oauth_client()
    data = channels.token_request({
        "code":          code,
        "client_id":     client_id,
        "client_secret": secret,
        "redirect_uri":  REDIRECT_URI,
        "grant_type":    "authorization_code",
    })
    granted = set(data.get("scope", "").split())
    missing = [s.rsplit("/", 1)[1] for s in channels.SCOPES if s not in granted]
    if missing:
        print(f"❌ Access to {', '.join(missing)} was not allowed. Run `url` again and tick every box "
              "on Google's permission page.")
        return 1
    if not data.get("refresh_token"):
        print("❌ Google returned no refresh token. Remove this app at "
              "https://myaccount.google.com/permissions and run `url` again.")
        return 1

    channel_id, title = channels.whoami(data["access_token"])
    token_var, id_var = channels.env_key(channel, "REFRESH_TOKEN"), channels.env_key(channel, "ID")
    set_env_vars(env_file, {token_var: data["refresh_token"], id_var: channel_id})
    print(f"✅ '{channel}' posts to the YouTube channel {title!r} ({channel_id}).")
    print(f"   wrote {token_var} and {id_var} to {env_file}")
    warn_if_tracked(env_file)
    repo_env = repo_env_file()
    if repo_env and os.path.abspath(repo_env) != os.path.abspath(env_file):
        shadowing = sorted({token_var, id_var} & keys_in(repo_env))
        if shadowing:
            print(f"⚠️  {repo_env} also sets {' and '.join(shadowing)}, and a repo's .env wins over "
                  f"{env_file}. Delete those lines from it, or the old values stay in use there.")
    print("   For a cloud environment, copy YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET and these two\n"
          f"   lines from {env_file} into the environment's variables.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Authorize the scripts to post to a YouTube channel.")
    sub = parser.add_subparsers(dest="step", required=True)
    p_url = sub.add_parser("url", help="print the Google sign-in link")
    p_url.add_argument("--channel", required=True, help="the name you will pass as --channel when posting")
    p_ex = sub.add_parser("exchange", help="trade the code for a refresh token and write it to a .env")
    p_ex.add_argument("--channel", required=True)
    p_ex.add_argument("redirect", help="the address the browser went to after you allowed access (or its code)")
    p_ex.add_argument("--env-file", default=channels.SHARED_ENV,
                      help="the .env to write (default: %(default)s, which every repo on this machine reads)")
    args = parser.parse_args(argv)
    channel = args.channel.strip().lower()

    channels.ca_bootstrap()
    try:
        if args.step == "url":
            print("Open this link, pick the account that owns the channel, and allow access:\n")
            print(auth_link(channel))
            script = os.path.abspath(__file__)
            print(f"\nThe browser then opens {REDIRECT_URI}/?... and fails to load. Copy that whole address and run:\n"
                  f"  python \"{script}\" exchange --channel {channel} '<address>'")
            return 0
        return exchange(channel, args.redirect, args.env_file)
    except RuntimeError as e:
        print(f"❌ {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
