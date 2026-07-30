# Demo guide — Social Content Agent Studio

Kịch bản này dùng `dry-run` để chứng minh full flow mà không tạo bài thật.
Hướng dẫn setup Facebook/Threads/X/Bluesky chi tiết nằm trong
[user journey](user_journey_vi.md).

## 1. Chuẩn bị

```powershell
cd D:\Fantek_material\AI_AgentSystem\Content_Agent_System
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Trong sidebar:

1. Nhập tên operator.
2. Mở **Kết nối AI** và bấm **Kiểm tra 3 kết nối**.
3. Mở **Facebook, Threads, X & Bluesky** và show trạng thái credential.

## 2. Tạo bài bằng một file Markdown

Mở **1 · Create content**:

1. Tải **template Generate**.
2. Sửa `# Topic`, `# Instructions` và tùy chọn `# Source`.
3. Chọn channel.
4. Upload file `.md`.
5. Show parser preview: mode, task, pipeline, block types và topic.
6. Bấm **Chạy content Markdown**.

App chạy Research → Copywriter → hard-rule Critic → LLM Critic. Show result,
score, Run ID, Request ID và Draft ID.

Để chứng minh không bắt buộc dùng AI, upload **template Publish** với
`mode: publish`. App nhập bài hoàn chỉnh vào workflow và usage AI bằng zero.

## 3. Review và approve

Mở **2 · Review & approve**:

1. Chọn run.
2. Show original Markdown request, current post, score và violations.
3. Nhập operator và approval note.
4. Bấm **Approve and move to Publish**.
5. Show result panel: action, state, Run ID, Draft ID và operator.

## 4. Publish

Mở **3 · Publish**:

1. Chọn approved post.
2. Kiểm tra preview, destination và credential reference.
3. Bấm **Run publishing dry-run**.
4. Show `Publish result: dry_run` và Delivery receipts.

Dry-run không đọc social token và không gọi nền tảng. Nếu quay live demo, chọn
policy có Facebook/Threads/X/Bluesky credential hợp lệ rồi bấm **Publish live now**. Không còn
checkbox hoặc ô nhập chuỗi `PUBLISH`; một click gửi ngay, trong khi backend vẫn
kiểm tra state, permission, credential, target và idempotency.

## 5. Threads

Trong sidebar **Facebook, Threads, X & Bluesky**:

1. Show Threads App ID/Redirect URI.
2. Bấm **Connect Threads**.
3. Allow ở Meta; callback tự exchange code và kết nối, không copy token.
4. Show User ID, expiry và encrypted-store status.
5. Giải thích app tự refresh long-lived token trong bảy ngày trước hạn.
6. Trong account policy, show `topic_tag_candidates` và `trend_search`.

## 6. X

Trong sidebar **Facebook, Threads, X & Bluesky**:

1. Show OAuth 2.0 Client ID/Redirect URI; không show Client Secret.
2. Chọn policy `startup-growth`, bấm **Connect X**.
3. Allow trên X; callback tự dùng PKCE exchange code, không copy token.
4. Show `@username`, hạn access token và trạng thái encrypted store.
5. Giải thích `offline.access` cho phép app tự rotate refresh token.
6. Generate hoặc upload content Markdown, bảo đảm dưới 280 ký tự, chạy dry-run.
7. Nếu có X API access phù hợp, bấm **Publish live now** và show remote Post ID.

## 7. Bluesky · live demo miễn phí

1. Tạo App Password trong Bluesky Settings; không dùng mật khẩu chính.
2. Tạo policy với adapter `bluesky`, full handle và secret reference.
3. Dán App Password trong sidebar hoặc đặt trong `.env`.
4. Generate/import bài dưới 300 ký tự, review và approve.
5. Bấm **Publish live now**; show bài thật trên Bluesky và `at://` URI trong receipt.

## 8. Audit

Mở **5 · Analytics**:

- Run history: input mode, state và terminal error.
- Score history: policy/account score.
- Tokens & quota: provider/model/request/retry.
- Data transfer: SQLite snapshot có tên timestamp + random suffix; tối đa 20
  snapshot local.

## 9. Câu kết video

“Một content Markdown đi xuyên suốt từ input tới audit. AI generation và manual
publish-ready content dùng chung policy/review/publisher. Nút Publish không còn
typed confirmation, nhưng tất cả backend guard vẫn còn. Facebook Page chạy bằng
Page Token; Threads có OAuth + trend-aware topic tag; X có OAuth 2.0 PKCE và
API credit; Bluesky đăng text tự động bằng App Password mà không cần mua API.”
