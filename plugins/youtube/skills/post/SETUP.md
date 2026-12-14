# Setting up a YouTube channel for the upload scripts

YouTube lets a script upload only for a Google account that has signed in and allowed
it. That takes two parts: an OAuth client in a Google Cloud project (once), and a
sign-in that picks the channel (once per channel). The user does everything in the
browser. Claude can run the two commands.

The commands below run `scripts/authorize.py` from the folder this file is in. The
credentials go in `~/.config/hugegene-tools/.env`, which the scripts read in every repo
on the machine, so a channel is set up once per machine, not once per repo.

## Part 1. An OAuth client (once per Google Cloud project)

1. At https://console.cloud.google.com/, create a project, or pick one.
2. **APIs & Services → Library**: find **YouTube Data API v3** and press **Enable**.
3. **Google Auth Platform → Branding**: fill in the app name, the user support email
   and the developer contact email. Leave the home page, privacy policy, terms of
   service and authorized domains empty.
4. **Google Auth Platform → Audience**: user type **External**. Leave the publishing
   status at **Testing**. Under **Test users**, add the email of the Google account
   you will sign in with in Part 2.
5. **Google Auth Platform → Clients → Create client**, type **Desktop app**. Copy the
   client id and secret into `~/.config/hugegene-tools/.env` (create the folder if it
   is missing, and keep the file to yourself: `chmod 600`):

   ```
   YOUTUBE_CLIENT_ID=<…>.apps.googleusercontent.com
   YOUTUBE_CLIENT_SECRET=<…>
   ```

**Testing means signing in again every 7 days.** Google ends a test user's sign-in
7 days after it, and uploads then fail with `invalid_grant` until the user repeats
Part 2, which takes about a minute. The other audiences do not suit a one-person app:

- **In production** (the **Publish app** button) removes the 7-day limit, but Google
  then requires a public home page, privacy policy and terms of service on a domain you
  own and have verified in Google Search Console. A free `github.io` address is unlikely
  to qualify: Google wants the top domain verified, and `github.io` belongs to GitHub.
- **Internal** exists only for a project inside a Google Workspace organization, and
  lets in only that organization's accounts.

One client can serve every channel. A project can upload 100 videos a day by default.
Since 2 November 2026, uploads from a project that has not passed YouTube's API audit
can be public; before that date they were locked to private.

## Part 2. Sign in for a channel (once per channel)

Pick a short name for the channel, for example `mychannel`. It becomes `--channel
mychannel` and the variables `YOUTUBE_CHANNEL_MYCHANNEL_*`.

1. Print the sign-in link:

   ```bash
   python "<this folder>/scripts/authorize.py" url --channel mychannel
   ```

2. The user opens the link in a browser, signs in with the test user's account, and
   **picks the channel**: an account with several channels (brand accounts) is asked
   which one, and that choice decides where the videos go. Google then shows *Google
   hasn't verified this app*, which is expected: press **Continue** (or **Advanced →
   Go to <app name>**). They tick both permissions and press **Continue**. *Access
   blocked* instead means the account is not on the test-user list (Part 1, step 4).
3. The browser goes to `http://127.0.0.1:8765/?state=mychannel&code=…` and shows *This
   site can't be reached*. That is expected: nothing listens there. The user copies the
   whole address from the address bar and pastes it into the chat (or runs the next
   command themselves). The code in it expires within minutes and works only once.
4. Trade it for the refresh token:

   ```bash
   python "<this folder>/scripts/authorize.py" exchange --channel mychannel '<the address>'
   ```

   It prints `✅ 'mychannel' posts to the YouTube channel '<title>' (<UC…id>)` and writes
   `YOUTUBE_CHANNEL_MYCHANNEL_REFRESH_TOKEN` and `YOUTUBE_CHANNEL_MYCHANNEL_ID` into
   `~/.config/hugegene-tools/.env` (`--env-file <path>` writes another file). It never
   prints the token. If it warns that the repo's `.env` also sets them, delete those
   lines there: a repo's `.env` wins over the shared file. Check with the user that the title is the right
   channel.
5. Run a dry run of an upload (SKILL.md, step 2) to confirm.

For a cloud environment, the user copies the four variables (`YOUTUBE_CLIENT_ID`,
`YOUTUBE_CLIENT_SECRET` and the channel's two) from `~/.config/hugegene-tools/.env` into
the environment's variables.

If a later run fails with `invalid_grant`, the sign-in expired (every 7 days in
Testing) or was revoked: repeat Part 2, then update the cloud environment's copy of
`YOUTUBE_CHANNEL_<NAME>_REFRESH_TOKEN` if there is one.
