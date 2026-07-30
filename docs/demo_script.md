# Five-minute product demo

This is the short, repeatable product journey. Use `dry-run`; it proves the
approval and publishing guards without creating a real Facebook or Threads
or X post.

## Before recording

1. Start Streamlit against a clean demo database.
2. Keep the sidebar API-key fields blank to demonstrate system defaults, or
   paste temporary overrides while the fields are masked.
3. Open **Kết nối AI** and click **Kiểm tra 3 kết nối**. Start recording only
   after Research, Copywriter, and Critic all show ready.
4. Never show `.env`, Streamlit Secrets, request headers, or provider/social
   tokens.

## Recorded journey

1. Show the six-step header and the numbered tabs.
2. In **1 · Create content**, download the Generate template, use the
   `responsible-ai-lab` channel, fill its Topic/Instructions, and upload it.
3. Click **Chạy content Markdown**. Show the parsed contract, generated post, Critic score,
   workflow state, Run ID, Request ID, and the original input lineage.
4. Open **2 · Review & approve**. Show score, violations, suggestions, current
   post, and source content. Enter an operator and approval note, then click
   **Approve and move to Publish**.
5. Point out the persistent success panel: action, new state, Run ID, Draft ID,
   operator, and next command.
6. Open **3 · Publish** and click **Run publishing dry-run**. Show the saved
   receipt and explain that dry-run neither reads a social token nor sends an
   external request.
   Explain that live Publish is now one click; the typed `PUBLISH` operation
   input is gone while backend state/permission/idempotency guards remain.
7. Open **5 · Analytics**. Show run events, revisions, Critic results, audit
   actions, provider/model token usage, and **Data transfer**.
8. Download the uniquely named SQLite snapshot. Explain that one canonical
   operations database is used and at most 20 collision-safe local snapshots
   are retained.

## Optional extension

- Open **4 · Accounts & policies → Tạo kênh bằng form** to prove normal users
  can configure a channel without writing Markdown. The system generates the
  versioned policy behind the form.
- Show the Threads policy's fixed/candidate topic tags and `trend_search`.
- Open **Facebook, Threads, X & Bluesky**, show the X OAuth setup and explain that
  PKCE + `offline.access` removes manual token and user-ID copying.
- Run `python run.py --list-accounts` to validate every account without calling
  an AI provider.
- Repeat the dry-run CLI command for one approved Run ID and show idempotency:
  the same receipt is returned without another external request.

Only demonstrate `--publish-mode live` after replacing the Facebook placeholder
Page ID, connecting operator-owned Threads/X accounts through OAuth, or
configuring an operator-owned Bluesky App Password.
Personal/clone-profile password or cookie automation is intentionally
unsupported.
