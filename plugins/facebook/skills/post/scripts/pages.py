"""Name-keyed registry of Facebook Page credentials.

Env convention:
    FACEBOOK_PAGE_<NAME>_ID      — page id
    FACEBOOK_PAGE_<NAME>_TOKEN   — non-expiring Page access token
    FACEBOOK_DEFAULT_PAGE        — name used when callers pass page=None

Names are case-insensitive in the API but uppercased when looking up env vars.

Legacy fallback: if a lookup is for the default page and its named env vars are
missing, fall back to FACEBOOK_PAGE_ID / FACEBOOK_PAGE_ACCESS_TOKEN so the old
single-page setup keeps working unchanged.
"""

import os
from typing import Optional

try:  # optional: without python-dotenv, credentials come from the environment alone
    from dotenv import find_dotenv, load_dotenv
except ImportError:
    find_dotenv = load_dotenv = None

# One file that every repo on this machine reads, so a page is set up once, not per repo.
SHARED_ENV = os.path.expanduser("~/.config/hugegene-tools/.env")

if load_dotenv:
    # Neither load replaces a variable that is already set: the environment wins, then
    # the repo's .env, then the shared file.
    load_dotenv(find_dotenv(usecwd=True))  # the .env of the folder you run in, not this script's
    if os.path.isfile(SHARED_ENV):
        load_dotenv(SHARED_ENV)

_LEGACY_ID    = "FACEBOOK_PAGE_ID"
_LEGACY_TOKEN = "FACEBOOK_PAGE_ACCESS_TOKEN"
_PREFIX       = "FACEBOOK_PAGE_"
_SUFFIX_ID    = "_ID"
_SUFFIX_TOKEN = "_TOKEN"


def _default_name() -> Optional[str]:
    name = os.getenv("FACEBOOK_DEFAULT_PAGE")
    return name.strip().lower() if name else None


def get_page(name: Optional[str] = None) -> tuple[str, str]:
    """Resolve (page_id, access_token) for the named page.

    name=None → uses FACEBOOK_DEFAULT_PAGE. Falls back to legacy single-page
    env vars (FACEBOOK_PAGE_ID / FACEBOOK_PAGE_ACCESS_TOKEN) if the named
    entry isn't set and this is the default lookup.
    """
    resolved = (name or _default_name() or "").strip()
    is_default_lookup = (name is None) or (resolved == (_default_name() or ""))

    if resolved:
        key = resolved.upper()
        page_id = os.getenv(f"{_PREFIX}{key}{_SUFFIX_ID}")
        token   = os.getenv(f"{_PREFIX}{key}{_SUFFIX_TOKEN}")
        if page_id and token:
            return page_id, token

    if is_default_lookup:
        page_id = os.getenv(_LEGACY_ID)
        token   = os.getenv(_LEGACY_TOKEN)
        if page_id and token and page_id != "your_page_id_here" and token != "your_page_access_token_here":
            return page_id, token

    if not resolved:
        raise RuntimeError(
            "No Facebook page configured. Set FACEBOOK_DEFAULT_PAGE plus "
            "FACEBOOK_PAGE_<NAME>_ID and FACEBOOK_PAGE_<NAME>_TOKEN, or pass page= explicitly."
        )
    raise RuntimeError(
        f"Facebook page '{resolved}' not configured. Expected "
        f"{_PREFIX}{resolved.upper()}{_SUFFIX_ID} and {_PREFIX}{resolved.upper()}{_SUFFIX_TOKEN}."
    )

