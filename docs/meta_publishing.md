# Facebook Page, Threads, X, and Bluesky publishing

## Security boundary

- Do not store a Facebook/Threads/X credential or Bluesky App Password in
  account Markdown. Do not store an app secret, access token, or
  refresh token in `accounts/*.md`.
- Markdown stores only public target IDs and `credential_ref`.
- Tokens are sent in the `Authorization: Bearer ...` header and are excluded
  from URLs, SQLite records, logs, and error messages.
- `python run.py --list-accounts` shows the referenced environment-variable
  name and present/missing status, never the secret value.
- `--publish-mode live` is an explicit operator gate. Every other path is mock
  or dry-run.
- The Page/User IDs bundled in the example account policies are placeholders.
  Replace them with operator-owned IDs before any live command.

## Facebook Page setup

1. Create/configure a Meta app and Facebook Login flow.
2. Obtain a User access token with the Page permissions required by the app,
   commonly `pages_show_list`, `pages_read_engagement`, and
   `pages_manage_posts`.
3. Retrieve the Page access token and Page ID through `/me/accounts`.
4. Put the Page token in the environment variable named by `credential_ref`.
5. Dry-run the approved run, then use live mode.

The adapter publishes text through:

```text
POST https://graph.facebook.com/{version}/{page_id}/feed
Authorization: Bearer {page_access_token}
message={rendered_post}
```

This project targets Facebook Pages, not password-based automation of personal
profiles. Personal or clone-account password/cookie/session automation is not
supported; it is brittle, unsafe for the account, and outside the official Page
publishing flow.

## Threads setup

1. Configure Threads OAuth for the app.
2. Request `threads_basic` and `threads_content_publish`. Also request
   `threads_keyword_search` when a policy enables `trend_search`.
3. Store the Threads User access token in the referenced environment variable.
4. Dry-run before enabling live mode.

The adapter performs the official two-step text flow:

```text
POST /{threads_user_id}/threads
POST /{threads_user_id}/threads_publish
```

### Topic/community tag selection

The Threads create-container request supports one `topic_tag`. Configure a
fixed tag, or a small candidate set:

```md
## Publishing
- adapter: threads
- target_id: me
- credential_ref: THREADS_RESPONSIBLE_AI_TOKEN
- topic_tag: Responsible AI
- topic_tag_candidates: Responsible AI | AI Tools | AI for Business
- trend_search: true
- approval_required: true
```

When `trend_search` is enabled, the publisher calls Threads keyword search in
`TAG` + `RECENT` mode for each configured candidate, considers results from the
last 24 hours, and selects the candidate with the largest returned result
count. The list is capped at five to bound API usage. This is a trend-aware
choice within the account's approved niche, not a claim to represent a global
Threads trending feed. The selected tag is saved in the publish receipt.

If the app lacks `threads_keyword_search`, either grant that permission or set
`trend_search: false`; the fixed `topic_tag` still works with the content
publishing flow.

### OAuth, encrypted storage, and automatic rotation

The sidebar **Facebook, Threads, X & Bluesky** flow is one-click after app setup. The
operator selects **Connect Threads**, grants permission at Meta, and the
callback automatically validates its single-use `state`, exchanges the code for
a short-lived Threads token, and exchanges that token for a long-lived token.
No authorization code or access token is copied by the operator. The pending
App Secret is kept only in short-lived server memory; the resulting long-lived
token can be encrypted in `CONTENT_AGENT_TOKEN_STORE`.

```dotenv
THREADS_APP_ID=
THREADS_APP_SECRET=
THREADS_REDIRECT_URI=http://localhost:8501
THREADS_TOKEN_REFRESH_DAYS=7
CONTENT_AGENT_TOKEN_ENCRYPTION_KEY=
CONTENT_AGENT_TOKEN_STORE=artifacts/meta_tokens.enc
```

Before each Threads publish, `ThreadsTokenManager` checks the recorded expiry.
Inside the configured refresh window it calls
`GET /refresh_access_token?grant_type=th_refresh_token` and atomically rotates
the encrypted record. A transient refresh network error falls back to the
still-valid token; a rejected or expired token requires OAuth reconnect.

A manually supplied long-lived token can still be used for the browser session.
Supplying `{credential_ref}_EXPIRES_AT` in ISO-8601 format enables proactive
refresh. Without an encryption key, a refreshed value cannot survive an app
restart.

For a new account, create a new uppercase `credential_ref` in its account
policy. Never put the token in Markdown. An HTTP 401/403 is reported as
`publish_authentication`; investigate any pending delivery reservation before
reconnecting or retrying.

## X setup

1. Create a Project/App in the [X Developer Console](https://developer.x.com/).
2. Enable OAuth 2.0 and choose a Web App / confidential-client application type.
3. Register the exact callback URL, for example `http://127.0.0.1:8501`.
4. Enable `tweet.read`, `tweet.write`, `users.read`, and `offline.access`.
5. Add the non-secret policy route:

   ```md
   ## Publishing
   - adapter: x
   - target_id: me
   - credential_ref: X_STARTUP_GROWTH_TOKEN
   - approval_required: false
   ```

6. Configure the app, without committing the values:

   ```dotenv
   X_CLIENT_ID=
   X_CLIENT_SECRET=
   X_REDIRECT_URI=http://127.0.0.1:8501
   X_REQUEST_TIMEOUT_SECONDS=30
   X_TOKEN_REFRESH_MINUTES=10
   CONTENT_AGENT_TOKEN_ENCRYPTION_KEY=
   CONTENT_AGENT_X_TOKEN_STORE=artifacts/x_tokens.enc
   ```

7. Restart Streamlit, open **Facebook, Threads, X & Bluesky**, select the policy, and
   click **Connect X**.

The browser is sent to X with OAuth 2.0 Authorization Code + PKCE (`S256`).
Single-use `state`, the PKCE verifier, and Client Secret stay in short-lived
server memory. The callback exchanges the authorization code immediately,
calls `GET /2/users/me`, and stores the resulting access/refresh token record
encrypted. The authorization code is short-lived, so do not pause on the X
consent callback page.

Before live delivery, `XTokenManager` refreshes a token inside the configured
window. Refresh-token rotation is written atomically to the encrypted store.
The scopes include `offline.access`, so normal access-token expiry does not
force the operator to sign in again. Revoked consent, an invalid Client Secret,
or a rejected refresh token does require **Connect X** again.

The adapter publishes text through:

```text
POST https://api.x.com/2/tweets
Authorization: Bearer {oauth_user_access_token}
Content-Type: application/json

{"text": "{rendered_post}"}
```

The remote Post ID from `data.id` is saved in the delivery receipt. X policy
length constraints remain enforced by the normal hard-rule critic; the bundled
policy uses 280 characters. API plan access, app approval, and usage charges
are controlled by X and are not bypassed by this implementation.

## Bluesky setup

Bluesky text publishing does not require a Developer App or paid API credit.
Create a separate App Password under **Settings → Privacy and security → App
passwords**; never provide the account's main password.

```md
## Publishing
- adapter: bluesky
- target_id: your-handle.bsky.social
- credential_ref: BLUESKY_MY_ACCOUNT_APP_PASSWORD
- approval_required: true
```

Place the App Password in local `.env`, Streamlit Secrets, GitHub Actions
Secrets, or the session-only sidebar field:

```dotenv
BLUESKY_MY_ACCOUNT_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
BLUESKY_REQUEST_TIMEOUT_SECONDS=30
```

For each live delivery, the adapter:

1. calls `com.atproto.server.createSession` with the handle and App Password;
2. validates the returned DID and short-lived access JWT;
3. calls `com.atproto.repo.createRecord` for `app.bsky.feed.post`;
4. stores the returned `at://` URI in the delivery receipt.

The App Password and JWT are never written to Markdown, SQLite, receipts, or
error messages. Bluesky has no API billing for this flow, but its hosted PDS
still applies request/write rate limits and anti-spam controls.

### Scheduled automatic publishing

The bundled GitHub Actions batch accepts social tokens from repository Secrets
and reads `CONTENT_AGENT_PUBLISH_MODE` from a repository Variable. Its default
is `dry-run`. Unattended live delivery requires all of these deliberate
changes:

1. Replace the example Facebook target ID with the operator-owned Page ID.
   Threads and X use the OAuth-owned `me` target. Bluesky uses the account's
   full public handle.
2. Add the exact `credential_ref` as a GitHub Actions Secret. For scheduled X,
   also supply its `_REFRESH_TOKEN`, `_EXPIRES_AT`, `_USER_ID`, and `_USERNAME`
   companion secrets plus `X_CLIENT_ID`, `X_CLIENT_SECRET`, and
   `CONTENT_AGENT_TOKEN_ENCRYPTION_KEY`.
3. Complete an offline test and a dry-run receipt.
4. Set repository Variable `CONTENT_AGENT_PUBLISH_MODE=live`.
5. Set that policy's `approval_required: false`.

Leave `approval_required: true` for a review-first account. The scheduler will
stop at human review and will not post it automatically.

`batch.yml` restores `artifacts/x_tokens.enc` from the latest completed batch
artifact and uploads the rotated encrypted file again even when the batch
fails. This is required because X rotates refresh tokens; repository Secrets
cannot be rewritten safely by the normal workflow token. The encrypted artifact
is useless without `CONTENT_AGENT_TOKEN_ENCRYPTION_KEY`, but production should
still replace artifact handoff with a durable secret manager.

Official Meta references:

- [Threads API collection](https://www.postman.com/meta/threads/overview)
- [Threads create and publish requests](https://www.postman.com/meta/threads/documentation/dht3nzz/threads-api)
- [Threads keyword search request](https://www.postman.com/meta/threads/request/34203612-b3b2c12a-7ce6-4d86-a3c6-6d31e3b66ea1)
- [Facebook API collection](https://www.postman.com/meta/facebook/overview)

Official X references:

- [OAuth 2.0 Authorization Code with PKCE](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code)
- [OAuth 2.0 user access-token lifecycle](https://docs.x.com/fundamentals/authentication/oauth-2-0/user-access-token)
- [Create Post](https://docs.x.com/x-api/posts/create-post)

## Reliability

All live adapters:

- reserve a deterministic idempotency key before external delivery;
- retry HTTP 429 and 5xx responses with bounded exponential backoff;
- never reuse the content rewrite budget for transport retries;
- persist status, destination, attempt count, HTTP status, remote post ID, and
  selected Threads topic tag when applicable;
- leave failed or uncertain delivery in a traceable state for manual handling.

Dry-run and live delivery use separate idempotency reservations, so the same
approved draft can be validated first and then published once. Repeating either
command returns its existing receipt and does not make another request.

If a process stops after reserving a delivery but before receiving a response,
the reservation remains blocked instead of risking a duplicate post.
