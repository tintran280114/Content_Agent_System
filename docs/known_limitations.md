# Known limitations

- Facebook Page, Threads, X, and Bluesky adapters currently support text posts only;
  media, replies, scheduling, and social analytics are not implemented.
- Live Meta acceptance still depends on operator-owned apps, App Review,
  permissions, valid target IDs, and access tokens.
- Threads trend-aware tagging compares recent result counts only among up to
  five operator-approved candidates. It is not a global trending-topic feed,
  and it requires the `threads_keyword_search` permission.
- Threads OAuth and proactive long-lived-token refresh are available in the
  Streamlit sidebar. Persistent rotation requires
  `CONTENT_AGENT_TOKEN_ENCRYPTION_KEY`; local encrypted storage is not a
  substitute for a production secret manager.
- X OAuth 2.0 PKCE and refresh-token rotation are available in the same
  sidebar. The X Developer App must grant `offline.access`; revoked consent or
  a rejected refresh token requires reconnecting. X API plan availability,
  approval, quotas, and pricing remain external dependencies.
- Bluesky automatic publishing uses a revocable App Password to create a
  short-lived session for each delivery. It has no API billing but remains
  subject to PDS rate limits and moderation/anti-spam controls. The current
  adapter targets the Bluesky-hosted PDS at `bsky.social`.
- A Facebook Page token alone has no generic refresh-token flow. Automatic
  Page-token reissuance requires a Meta App plus the corresponding Facebook
  Login/user-token lifecycle, which is outside the current adapter.
- Research uses supplied context and model knowledge, not live web grounding.
- Source-content ingestion accepts UTF-8 `.md`/`.txt` or pasted text up to
  30,000 characters. PDF, Word, image OCR, URL fetching, and media generation
  are not included in this release.
- Provider quotas/catalogs can change and free tiers have no SLA.
- A configured key does not guarantee outbound connectivity. The in-app probe
  distinguishes missing/auth/permission/rate-limit/model/network states, but
  host firewall and proxy repair remains an operator responsibility.
- Estimated dollar cost is `null` when a provider reports tokens but no price.
- Community Cloud local SQLite is semi-persistent and separate from Actions;
  snapshot handoff is manual and must be downloaded before a reboot.
- GitHub artifact retention is bounded, so it is evidence storage rather than a
  durable operational database. The scheduled X flow also hands its encrypted
  rotated token store through this artifact; deleting/expiring the artifact may
  require bootstrapping the X token secrets again.
- The MVP has no authentication, RBAC, multi-tenancy, API server, or cloud DB.
- A publish reservation left `pending` after a process crash requires manual
  investigation; the system blocks automatic retry to avoid duplicate posts.
- Human edits remain in review until explicitly approved and rule-checked.
- Banned-term rules use normalized literal matching; semantic variants rely on
  the LLM Critic and reviewer.
- Scheduled GitHub workflows run only from the default branch and may be
  delayed during service load.
- The live 30-case evaluation consumes provider quota and is deliberately
  resumable rather than part of offline CI.
