# claude-plugins

A Claude Code plugin marketplace named `hugegene-tools`.

| Plugin | Skill | What it does |
|---|---|---|
| `facebook` | `/facebook:post` | Posts a Reel or a text or photo post to a Facebook Page. Dry run unless `--publish` is passed. |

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
  "enabledPlugins": { "facebook@hugegene-tools": true }
}
```

Then, once per clone: `claude plugin install facebook@hugegene-tools --scope project`.

The repo also needs the page's credentials in its `.env` (keep `.env` gitignored):

```
FACEBOOK_PAGE_<NAME>_ID=...
FACEBOOK_PAGE_<NAME>_TOKEN=...
```

## Use it in a cloud scheduled task

Cloud sessions ignore a repo's `extraKnownMarketplaces`, and a scheduled task's own
`extra_marketplaces` and `enabled_plugins` fields do not stick (both came back empty
on 2026-12-12). Cloud sessions get plugins from the claude.ai account instead:

1. At https://claude.ai/customize/plugins, add the marketplace `hugegene/claude-plugins`
   and install `facebook`.
2. Every new cloud session on the account then has `/facebook:post`, installed under
   `/root/.claude/plugins/synced/…`.
3. Put the page credentials in the cloud environment's variables
   (`FACEBOOK_PAGE_<NAME>_ID`, `FACEBOOK_PAGE_<NAME>_TOKEN`).

Tested 2026-12-12 in the jieeostocks environment: the skill loaded, and both dry runs
resolved the page id from the environment's variables.

## Test locally

```bash
claude plugin validate .
claude --plugin-dir ./plugins/facebook     # loads the plugin for one session
```

## Updating

Push to `master`. Installed copies pick it up at the next session start
(`autoUpdate: true`) or with `claude plugin marketplace update hugegene-tools`.
`plugin.json` has no `version` on purpose: each commit counts as a new version.
