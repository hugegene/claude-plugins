# Setting up an X account for the posting scripts

X lets a script post only through an app registered in the X Developer Console, for
an X account that has signed in to that app and allowed it. That takes two parts: the
app (once), and a sign-in (once per account that posts). The user does everything in
the browser. Claude can run the commands.

The commands below run `scripts/authorize.py` from the folder this file is in.

```
 browser on this machine              authorize.py on this machine                X
 ───────────────────────              ────────────────────────────                ─
        │   1. sign-in link (printed, the user opens it)  │                       │
        │ ◄───────────────────────────────────────────────│                       │
        │   2. log in, press "Authorize app" ─────────────────────────────────────►
        │   3. redirect to http://127.0.0.1:8765/callback?code=…                  │
        │ ────────────────────────────────────────────────►                       │
        │                                                 │ 4. code ─────────────►│
        │                                                 │ ◄── 5. refresh token, │
        │                                                 │        access token   │
        │                                                 │ 6. "which account?" ─►│
        │                                                 │ ◄── 7. @handle, id    │
        │   8. page: "Signed in"                          │                       │
        │ ◄───────────────────────────────────────────────│                       │
        │                              9. writes ~/.config/hugegene-tools/x-tokens.json
```

The names of pages and buttons below are from X's documentation on 2026-12-26. If the
console shows something else, go by what the step is for.

## Part 1. The app (once)

1. Go to https://console.x.com and sign in with an X account. This account owns the app
   and pays for its use. It does not have to be the account that posts.
2. Create an app (**Create App** or **New App**): a name, a description and a use case,
   such as posting your own content to your own account.
3. **Add credits.** The X API is pay-per-use: you buy credits in the console and each
   request draws on them. With no credits, posting fails with `HTTP 402`. On X's price
   list of 2026-12-26:

   | Request | Price |
   |---|---|
   | a post | $0.015 |
   | a post whose text holds a link | $0.20 |
   | an image description (`--alt`) | $0.005 |
   | reading which account signed in (once per sign-in) | $0.01 |

   Uploading an image or a video is not on the price list.
4. In the app's settings, set up **user authentication** (OAuth 2.0):
   - **Type of app:** **Web App, Automated App or Bot**. X then gives the app a client
     secret. (**Native App** also works: it has no secret, so leave `X_CLIENT_SECRET`
     out.)
   - **App permissions:** **Read and write**.
   - **Callback URI / Redirect URL:** `http://127.0.0.1:8765/callback`, exactly: X
     compares it character for character. Not `localhost`, and no slash at the end.
   - **Website URL**, if the form asks for one: the X profile address of the account
     will do, such as `https://x.com/<handle>`.
5. Open the app's **Keys and tokens** tab and copy the **OAuth 2.0 Client ID** and
   **Client Secret** into `~/.config/hugegene-tools/.env` (create the folder if it is
   missing, and keep the file to yourself: `chmod 600`):

   ```
   X_CLIENT_ID=<…>
   X_CLIENT_SECRET=<…>
   ```

   The other values on that tab (API Key and Secret, Bearer Token, Access Token and
   Secret) are not used. They belong to OAuth 1.0a, which X has switched off for new
   apps and retires on 31 March 2027, and to app-only access, which cannot post.

One app can serve every account.

**An account that posts automatically.** X's developer guidelines ask that such an
account turns on the **Automated** label on its profile and says in its bio that it is
automated and who runs it. The label is set on x.com in the account's settings: look
for **Automation** under **Your account → Account information**.

## Part 2. Sign in an account (once per account)

Pick a short name for the account, for example `myaccount`. It becomes `--account
myaccount`.

1. In a browser **on the machine that runs the scripts**, log in to x.com as the
   account that should post. X authorizes whichever account that browser is logged in
   to.
2. Start the sign-in. It waits up to 10 minutes for the browser, so Claude runs it **in
   the background**, reads the link from its output and gives the link to the user:

   ```bash
   python "<this folder>/scripts/authorize.py" signin --account myaccount
   ```

3. The user opens the link. X's page names the app and the account: check the account,
   then press **Authorize app**. The browser goes to `http://127.0.0.1:8765/callback`
   and shows **Signed in**.
4. The command ends by itself and prints
   `✅ 'myaccount' posts to X as @<handle> (<name>, id <id>).` It has written the
   sign-in to `~/.config/hugegene-tools/x-tokens.json` and never prints a token. Check
   with the user that the handle is the right account.
5. Run a dry run of a post (SKILL.md, step 2) to confirm.

If the page X shows is an error instead of the Authorize button:

- *Something went wrong* or a callback error: the callback address in the app's
  settings is not exactly `http://127.0.0.1:8765/callback` (Part 1, step 4).
- A complaint about scopes or permissions: the app's permissions are not **Read and
  write**.

If the command prints `cannot listen on 127.0.0.1:8765`, another sign-in is still
waiting: stop it, or wait for it to time out.

**Browser on another machine?** The redirect then cannot reach the script, and the
browser shows *This site can't be reached*. The code in that address works for only 30
seconds, so pasting it into a chat is too slow. Have this command ready in a terminal
on the machine that runs the scripts, copy the whole address from the browser, and run
it at once:

```bash
python "<this folder>/scripts/authorize.py" exchange --account myaccount '<the address>'
```

## How long a sign-in lasts

- The access token lasts 2 hours. The scripts renew it by themselves with the refresh
  token, and save the new pair to `x-tokens.json`.
- **The refresh token works once.** Every renewal returns a new one, and the one that
  was sent stops working. That is why the sign-in is in its own file and not in `.env`,
  and why the file must never be copied: the first renewal from either copy leaves the
  other dead.
- A refresh token that is never used lasts about 6 months. Posting at least that often
  keeps the sign-in alive.
- X keeps one sign-in per account per app. Signing the same X account in again, under
  any name, ends the earlier sign-in.

If a run says `Sign in again with authorize.py`, the sign-in ended: it ran out, was
revoked on x.com (**Settings → Security and account access → Apps and sessions →
Connected apps**), or its refresh token was spent somewhere else. Repeat Part 2.

## A cloud session cannot use this sign-in

A cloud environment's variables cannot be rewritten by a session, and X's refresh token
has to be rewritten at every renewal. A sign-in copied into a cloud environment would
work for one run and then be dead, there and on this machine. So the `x` plugin posts
from the machine that holds `x-tokens.json`, and nowhere else.
