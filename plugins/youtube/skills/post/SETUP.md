# Setting up a YouTube channel for the upload scripts

YouTube lets a script upload only for a Google account that has signed in and allowed
it. That takes two parts: an OAuth client in a Google Cloud project (once), and a
sign-in that picks the channel (once per channel). The user does everything in the
browser. Claude can run the two commands.

The commands below run `scripts/authorize.py` from the folder this file is in. Run them
with the working directory at the repo root: `authorize.py` writes to that repo's `.env`.

## Part 1. An OAuth client (once per Google Cloud project)

1. At https://console.cloud.google.com/, create a project, or pick one.
2. **APIs & Services → Library**: find **YouTube Data API v3** and press **Enable**.
3. **Google Auth Platform → Branding**: fill in an app name and the support email.
   **Audience**: user type **External**, then press **Publish app** so the status reads
   **In production**. While it says Testing, Google expires the refresh token after
   7 days and the uploads stop.
   Google does not need to verify the app for the owner to use it: at sign-in Google
   shows *Google hasn't verified this app*; choose **Advanced → Go to <app name>**.
4. **Google Auth Platform → Clients → Create client**, type **Desktop app**. Copy the
   client id and secret into the repo's `.env` (keep `.env` gitignored):

   ```
   YOUTUBE_CLIENT_ID=<…>.apps.googleusercontent.com
   YOUTUBE_CLIENT_SECRET=<…>
   ```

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

2. The user opens the link in a browser, signs in, and **picks the channel**: an account
   with several channels (brand accounts) is asked which one, and that choice decides
   where the videos go. They tick both permissions and press **Continue**.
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
   `.env`. It never prints the token. Check with the user that the title is the right
   channel.
5. Run a dry run of an upload (SKILL.md, step 2) to confirm.

For a cloud environment, the user copies the four variables (`YOUTUBE_CLIENT_ID`,
`YOUTUBE_CLIENT_SECRET` and the channel's two) from `.env` into the environment's
variables.

If a later run fails with `invalid_grant`, the token was revoked or expired: repeat Part 2.
