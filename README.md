# claude-plugins

A Claude Code plugin marketplace named `hugegene-tools`.

| Plugin | Skill | What it does |
|---|---|---|
| `facebook` | `/facebook:post` | Posts a Reel or a text or photo post to a Facebook Page. Dry run unless `--publish` is passed. |
| `youtube` | `/youtube:post` | Uploads a video to a YouTube channel, as a Short when it is vertical and at most 3 minutes. Dry run unless `--publish` is passed. |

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
    "youtube@hugegene-tools": true
  }
}
```

Then, once per clone, for each plugin you enabled:
`claude plugin install facebook@hugegene-tools --scope project` (and `youtube@hugegene-tools`).

The repo also needs credentials in its `.env` (keep `.env` gitignored). For `facebook`,
the page's:

```
FACEBOOK_PAGE_<NAME>_ID=...
FACEBOOK_PAGE_<NAME>_TOKEN=...
```

For `youtube`, an OAuth client and, per channel, a refresh token and the channel id.
YouTube has no token you can copy from a settings page, so the skill's
[`SETUP.md`](plugins/youtube/skills/post/SETUP.md) walks through making the client
and signing in; its `authorize.py` writes the channel's two lines into `.env`:

```
YOUTUBE_CLIENT_ID=...
YOUTUBE_CLIENT_SECRET=...
YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN=...
YOUTUBE_CHANNEL_<NAME>_ID=...
```

## Use it in a cloud scheduled task

Cloud sessions ignore a repo's `extraKnownMarketplaces`, and a scheduled task's own
`extra_marketplaces` and `enabled_plugins` fields do not stick (both came back empty
on 2026-12-12). Cloud sessions get plugins from the claude.ai account instead:

1. At https://claude.ai/customize/plugins, add the marketplace `hugegene/claude-plugins`
   and install `facebook` and `youtube`.
2. Every new cloud session on the account then has `/facebook:post` and `/youtube:post`,
   installed under `/root/.claude/plugins/synced/…`.
3. Put the credentials in the cloud environment's variables: the `FACEBOOK_PAGE_<NAME>_*`
   and `YOUTUBE_*` lines above. Get the YouTube ones on your own machine first, with
   `authorize.py`: the sign-in needs a browser.

Tested 2026-12-12 in the jieeostocks environment: the skill loaded, and both dry runs
resolved the page id from the environment's variables. The `youtube` plugin has not
been run in a cloud session yet.

## Test locally

```bash
claude plugin validate .
claude --plugin-dir ./plugins/facebook     # loads the plugin for one session
claude --plugin-dir ./plugins/youtube
```

## Updating

Push to `master`. Installed copies pick it up at the next session start
(`autoUpdate: true`) or with `claude plugin marketplace update hugegene-tools`.
`plugin.json` has no `version` on purpose: each commit counts as a new version.
