# claude-plugins

A Claude Code plugin marketplace named `hugegene-tools`.

| Plugin | Skill | What it does |
|---|---|---|
| `facebook` | `/facebook:post` | Posts a Reel or a text or photo post to a Facebook Page. Dry run unless `--publish` is passed. |
| `youtube` | `/youtube:post` | Uploads a video to a YouTube channel, as a Short when it is vertical and at most 3 minutes. Dry run unless `--publish` is passed. |
| `x` | `/x:post` | Posts text, with images or one video, to an X (Twitter) account. Dry run unless `--publish` is passed. Your own machine only: see below. |
| `jieeo` | `/jieeo:brand` | Gives the jieeo brand colors (purple `#4C157D`, cyan `#25B9DB`, yellow `#FCC316`, on white), the jieeo logo, and how to apply them. Loads by itself when something is designed for jieeo. No scripts, no credentials. |

## Use it in a repo, on your own machine

Add to the repo's `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "hugegene-tools": {
      "source": { "source": "github", "repo": "hugegene/claude-plugins" },
      "autoUpdate": true
    }
  },
  "enabledPlugins": {
    "facebook@hugegene-tools": true,
    "youtube@hugegene-tools": true,
    "x@hugegene-tools": true,
    "jieeo@hugegene-tools": true
  }
}
```

Then, once per clone, for each plugin you enabled:
`claude plugin install facebook@hugegene-tools --scope project` (and `youtube@hugegene-tools`,
`x@hugegene-tools`, `jieeo@hugegene-tools`).

The credentials go in one file per machine, `~/.config/hugegene-tools/.env`, which the
scripts read in every repo (keep it to yourself: `chmod 600`). For `facebook`, each
page's:

```
FACEBOOK_PAGE_<NAME>_ID=...
FACEBOOK_PAGE_<NAME>_TOKEN=...
```

For `youtube`, an OAuth client and, per channel, a refresh token and the channel id.
YouTube has no token you can copy from a settings page, so the skill's
[`SETUP.md`](plugins/youtube/skills/post/SETUP.md) walks through making the client
and signing in; its `authorize.py` writes the channel's two lines into the shared file:

```
YOUTUBE_CLIENT_ID=...
YOUTUBE_CLIENT_SECRET=...
YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN=...
YOUTUBE_CHANNEL_<NAME>_ID=...
```

For `x`, the client of an app in the X Developer Console. The skill's
[`SETUP.md`](plugins/x/skills/post/SETUP.md) walks through making the app, buying its
credits (X charges per post) and signing an account in:

```
X_CLIENT_ID=...
X_CLIENT_SECRET=...
```

The X sign-in itself is not in that file. Its `authorize.py` writes it to
`~/.config/hugegene-tools/x-tokens.json`, and the scripts rewrite it: X's refresh token
works once, and every renewal returns a new one. Never copy that file to another
machine or into a cloud environment's variables. The first renewal from either copy
leaves the other dead.

A variable is taken from the first place that sets it: the environment, then the repo's
own `.env` (keep it gitignored), then the shared file. So a repo's `.env` can override a
page or channel, or set `FACEBOOK_DEFAULT_PAGE` / `YOUTUBE_DEFAULT_CHANNEL` /
`X_DEFAULT_ACCOUNT` for that repo alone. A stale copy there also hides a renewed token, so keep each value in one place.

While the Google app is in Testing, the YouTube sign-in ends every 7 days and uploads
fail with `invalid_grant`. Repeat `SETUP.md` Part 2: it updates the shared file, and every
repo on the machine picks it up.

## Use it in a cloud scheduled task

Cloud sessions ignore a repo's `extraKnownMarketplaces`, and a scheduled task's own
`extra_marketplaces` and `enabled_plugins` fields do not stick (both came back empty
on 2026-12-12). Cloud sessions get plugins from the claude.ai account instead:

1. At https://claude.ai/customize/plugins, add the marketplace `hugegene/claude-plugins`
   and install `facebook` and `youtube`.
2. Every new cloud session on the account then has `/facebook:post` and `/youtube:post`,
   installed under `/root/.claude/plugins/synced/…`.
3. Put the credentials in one cloud environment's variables: the lines of
   `~/.config/hugegene-tools/.env`. Get the YouTube ones on your own machine first, with
   `authorize.py`: the sign-in needs a browser. Your `~/.claude/settings.json` and the
   shared file are not read in the cloud.
4. Use that environment for every cloud session and scheduled task, whatever the repo:
   an environment is not tied to a repo. Make it the default (the environment selector
   at claude.ai/code, or `/remote-env` in the CLI), and pick it in each scheduled task's
   **Cloud environment** setting.
5. Under Limited network access, add `graph.facebook.com` and `rupload.facebook.com`
   (where Facebook sends a Reel's video) to the environment's allowed domains. Google's
   API hosts are allowed by default.
6. Anyone who uses the environment can read its variables, so keep it a personal
   environment, not one shared with an organization. Its variables can be changed only
   on that web page: after each weekly YouTube sign-in, paste the new
   `YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN` there too.

The `x` plugin does not post from a cloud session. A cloud environment's variables
cannot be rewritten by a session, and X's refresh token has to be rewritten at every
renewal, so a sign-in copied there would work for one run and then be dead, there and
on your own machine. `/x:post` loads in a cloud session, and its dry run reports that
the account is not signed in.

Tested 2026-12-12 in the jieeostocks environment: the skill loaded, and both dry runs
resolved the page id from the environment's variables. The `youtube` plugin has not
been run in a cloud session yet.

## Test locally

```bash
claude plugin validate .
claude --plugin-dir ./plugins/facebook     # loads the plugin for one session
claude --plugin-dir ./plugins/youtube
claude --plugin-dir ./plugins/x
claude --plugin-dir ./plugins/jieeo
```

## Updating

`plugin.json` has no `version` on purpose: each commit counts as a new version.

1. Push to `master`.
2. At https://claude.ai/customize/plugins, click **Check for updates** on the
   marketplace. claude.ai lists it as `claude-plugins`, after the repo, not as
   `hugegene-tools`. That one click updates every plugin in it: there is no separate
   Update click per plugin.
3. Sessions that start after that get the new copy. Cloud sessions and scheduled tasks
   download it at session start; Claude Code on your own machine syncs it into
   `~/.claude/plugins/synced/…` at its next start. A session already running keeps the
   copy it started with until `/reload-plugins` or a new session.

To see which copy this machine has, `cat ~/.claude/plugins/synced/*/manifest.json`: it
lists each plugin with the version number claude.ai counts (commit `1a2426a` took
`facebook` from `0002` to `0003`).

A repo that installs the plugins itself, through `extraKnownMarketplaces` as in the first
section, picks up a push at its next session start (`autoUpdate: true`), or at once with
`claude plugin marketplace update hugegene-tools`. That command works only where a repo
has registered the `hugegene-tools` marketplace.
