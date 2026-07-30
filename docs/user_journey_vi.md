# User journey: tạo, duyệt và đăng social content

Tài liệu này mô tả flow hiện tại của hệ thống từ lúc mở app đến khi có bài
Facebook Page, Threads, X hoặc Bluesky. Người tạo content chỉ làm việc với **một file
Markdown**. Account policy và credential được quản trị riêng.

## 1. Chuẩn bị và chạy app

```powershell
cd D:\Fantek_material\AI_AgentSystem\Content_Agent_System
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run streamlit_app.py
```

Mở `http://localhost:8501`. Trong sidebar:

1. Mở **Kết nối AI**.
2. Để trống các ô nếu `.env` đã có key; nếu không, paste key dùng riêng cho
   browser session hiện tại.
3. Bấm **Kiểm tra 3 kết nối**.
4. Mở **Facebook, Threads, X & Bluesky** để xem trạng thái social credential.

Key/token nhập trong password field không được ghi vào content Markdown hoặc
SQLite.

## 2. Chuẩn bị Facebook Page

Project chỉ đăng bằng Facebook Page API, không tự động hóa password/cookie của
profile cá nhân.

1. Mở `accounts/community-learning.md`.
2. Thay `target_id` bằng Page ID thật.
3. Giữ `credential_ref: FACEBOOK_COMMUNITY_PAGE_TOKEN`.
4. Đặt Page Access Token vào `.env`:

   ```dotenv
   FACEBOOK_COMMUNITY_PAGE_TOKEN=paste_page_access_token_here
   ```

5. Restart Streamlit sau khi sửa `.env`.

Page Token hiện có đủ để đăng. Nếu Meta trả `401/403`, app báo
`publish_authentication`. Chỉ Page Token thì app không thể tự tạo token Facebook
mới; muốn tự cấp lại cần bổ sung Meta App/Facebook Login và user-token flow.

## 3. Chọn một trong hai content template

Mở **1 · Create content** và tải một trong hai template bên phải.

### Template A — AI tự tạo bài

```md
---
mode: generate
task: create
pipeline: full
---

# Topic

Ba cách học Python hiệu quả cho người mới

# Instructions

Viết thành checklist ba bước, giọng thân thiện, có ví dụ thực tế và kết thúc
bằng một câu hỏi.

# Source

Phần này tùy chọn với task create. Đặt tài liệu nguồn tại đây nếu AI bắt buộc
phải sử dụng nó.
```

Các task:

| Task | Source bắt buộc | Ý nghĩa |
|---|---:|---|
| `create` | Không | Tạo bài mới từ topic, instructions và policy |
| `repurpose` | Có | Chuyển thể source cho đúng nền tảng/audience |
| `rewrite` | Có | Viết lại nhưng giữ ý chính |
| `summarize` | Có | Tóm tắt source thành social post |

`pipeline: full` chạy Research → Copywriter → hard-rule Critic → LLM Critic →
rewrite/review. `pipeline: draft` chỉ chạy Research và Copywriter.

### Template B — bài đã viết xong

```md
---
mode: publish
task: create
pipeline: full
---

# Topic

Học Python cho người mới

# Content

Bạn không cần học mọi thứ cùng lúc.

1. Chọn một bài toán nhỏ.
2. Viết phiên bản đầu tiên.
3. Sửa dựa trên lỗi thật.

Bạn đang muốn tự động hóa bài toán nào đầu tiên?

#HocPython #Python
```

Mode `publish` không gọi AI và không tiêu tốn AI token. App tạo một manual
draft có audit, chạy hard-rule validation rồi đưa vào Review hoặc trạng thái
Passed theo account policy.

Parser dùng CommonMark với raw HTML bị tắt. Heading, image, fenced code,
blockquote, ordered list và bullet list đều được nhận diện. Adapter hiện tại
đăng text; Markdown image được giữ trong cấu trúc nhưng chưa upload binary
image lên Meta.

## 4. Upload và chạy Markdown

1. Chọn **Kênh & phong cách**.
2. Upload đúng một file `.md` hoặc `.markdown`.
3. Đọc mode, task, block count, topic và preview app đã parse.
4. Bấm **Chạy content Markdown**.

Kết quả:

- `mode: generate`: AI tạo bài, chấm điểm và có thể rewrite tối đa hai lần.
- `mode: publish`: bài có sẵn được nhập thẳng vào workflow, không gọi AI.
- `approval_required: true`: bài vào **2 · Review & approve**.
- `approval_required: false` và hard rules pass: bài sẵn sàng trong
  **3 · Publish**.
- Hard-rule violation luôn yêu cầu sửa/duyệt, kể cả policy không bắt approval.

Không đặt `access_token`, `api_key`, `app_secret`, `password`, `cookie` hoặc
`refresh_token` trong front matter. Parser từ chối các field này.

## 5. Review và approve

Mở **2 · Review & approve**:

1. Chọn run.
2. So sánh original Markdown request với current post.
3. Kiểm tra score, violation, suggestion và policy threshold.
4. Có thể Edit hoặc Reject.
5. Nhập tên/email operator và approval note.
6. Bấm **Approve and move to Publish**.

Sau approve, app hiện result panel gồm action, state mới, run ID, draft ID và
operator. Đây là audit evidence cho demo.

## 6. Publish không còn phải nhập `PUBLISH`

Mở **3 · Publish**, chọn bài đã Approved/Passed:

1. Kiểm tra destination và post preview.
2. Có thể bấm **Run publishing dry-run**. Bước này được khuyến nghị nhưng không
   bắt buộc.
3. Với token và target ID thật, bấm **Publish live now**.

Không còn checkbox hoặc operation input để nhập cụm từ xác nhận. Một lần click
sẽ gọi publisher ngay. Backend vẫn giữ:

- workflow-state guard;
- approval/permission policy;
- target-ID validation;
- hard-rule validation trước approve;
- credential lookup;
- idempotency reservation;
- retry có giới hạn cho network, HTTP `429` và `5xx`;
- audit receipt và remote post ID.

## 7. Lấy và kết nối Threads

### 7.1 Tạo Meta App

1. Vào [Meta for Developers](https://developers.facebook.com/apps/).
2. Bấm **Create App** và chọn Threads use case.
3. Trong App Dashboard, lấy **Threads App ID** và **Threads App Secret**.
4. Trong Threads API settings, thêm OAuth Redirect URI:

   ```text
   http://localhost:8501
   ```

   Giá trị phải giống hoàn toàn `THREADS_REDIRECT_URI`.

5. Khi app còn Development mode, thêm Threads account của bạn vào role/tester
   phù hợp và accept invitation.
6. Xin tối thiểu:

   - `threads_basic`
   - `threads_content_publish`
   - `threads_keyword_search` nếu policy dùng `trend_search: true`

Meta mô tả luồng authorization-code, đổi short-lived token sang long-lived
token và refresh token chưa hết hạn trong
[Threads API Authorization](https://www.postman.com/meta/threads/folder/34203612-e0373e84-de6b-46f1-b90d-3fea76ba6782).

### 7.2 Bật encrypted token store

Tạo Fernet key một lần:

```powershell
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copy output vào `.env`:

```dotenv
THREADS_APP_ID=your_threads_app_id
THREADS_APP_SECRET=your_threads_app_secret
THREADS_REDIRECT_URI=http://localhost:8501
THREADS_TOKEN_REFRESH_DAYS=7
CONTENT_AGENT_TOKEN_ENCRYPTION_KEY=paste_generated_fernet_key
CONTENT_AGENT_TOKEN_STORE=artifacts/meta_tokens.enc
```

Không commit `.env`, encryption key hoặc `artifacts/meta_tokens.enc`.

### 7.3 Kết nối ngay trong UI

1. Restart Streamlit.
2. Mở sidebar **Facebook, Threads, X & Bluesky**.
3. Chọn Threads account policy.
4. Mở **Kết nối Threads tự động bằng OAuth**.
5. Kiểm tra App ID, App Secret và Redirect URI.
6. Bấm **Connect Threads**.
7. Đăng nhập Threads và Allow.
8. Meta redirect về app; app tự kiểm tra `state`, exchange `code`, lấy
   long-lived token và báo **Threads đã kết nối tự động**.

Không copy authorization code, access token hoặc Threads User ID. Publisher dùng
endpoint `/me`, nên OAuth token tự xác định đúng tài khoản đã cấp quyền. App lưu
expiry và tự gọi `th_refresh_token` trong bảy ngày trước hạn. Refresh thành công
được rotate vào encrypted store, nên restart app không làm mất kết nối.

Nếu bạn đã có long-lived token, có thể paste vào
**Dự phòng · nhập long-lived token thủ công**, chọn số ngày còn lại rồi bấm
**Lưu/kích hoạt Threads token**. Đây không phải flow mặc định.

### 7.4 Community/topic tag

Trong Threads account policy:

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

Khi `trend_search: true`, app tìm recent activity trong tối đa năm candidate,
chọn candidate có nhiều kết quả nhất rồi gửi một `topic_tag`. Đây là lựa chọn
trend-aware trong niche đã được operator phê duyệt, không phải global trending
feed.

## 8. Kết nối và đăng lên X tự động

### 8.1 Tạo X Developer App

1. Vào [X Developer Portal](https://developer.x.com/), tạo Project và App.
2. Mở **User authentication settings** và bật OAuth 2.0.
3. Chọn loại app **Web App / confidential client**.
4. Đặt Callback URI đúng tuyệt đối:

   ```text
   http://127.0.0.1:8501
   ```

5. Bật các scope:

   - `tweet.read`
   - `tweet.write`
   - `users.read`
   - `offline.access`

6. Lưu **OAuth 2.0 Client ID** và **Client Secret**. Đây không phải API Key/API
   Key Secret cũ; app cần đúng OAuth 2.0 Client ID/Secret.

`offline.access` là phần giúp hệ thống nhận refresh token và tự duy trì kết nối.
Không có scope này, access token ngắn hạn sẽ hết và phải kết nối lại.

### 8.2 Cấu hình an toàn

Dùng chung Fernet key đã tạo cho Threads, rồi bổ sung vào `.env`:

```dotenv
X_CLIENT_ID=your_oauth2_client_id
X_CLIENT_SECRET=your_oauth2_client_secret
X_REDIRECT_URI=http://127.0.0.1:8501
X_REQUEST_TIMEOUT_SECONDS=30
X_TOKEN_REFRESH_MINUTES=10
CONTENT_AGENT_TOKEN_ENCRYPTION_KEY=paste_generated_fernet_key
CONTENT_AGENT_X_TOKEN_STORE=artifacts/x_tokens.enc
```

Giữ policy `accounts/startup-growth.md` như sau:

```md
## Publishing
- adapter: x
- target_id: me
- credential_ref: X_STARTUP_GROWTH_TOKEN
- approval_required: false
```

Không cần hỏi người dùng X User ID. Mỗi người bấm OAuth sẽ cấp token cho tài
khoản X của chính họ; `/2/users/me` xác định ID và username, còn
`credential_ref` chọn đúng slot token trong hệ thống.

### 8.3 Connect X và publish

1. Restart Streamlit.
2. Mở **Facebook, Threads, X & Bluesky**.
3. Chọn X account policy.
4. Mở **Kết nối X tự động bằng OAuth**.
5. Kiểm tra Client ID, Client Secret và Redirect URI.
6. Bấm **Connect X**, đăng nhập X và cấp quyền.
7. X redirect ngay về app; app kiểm tra `state`, dùng PKCE đổi code, gọi
   `/2/users/me`, mã hóa access/refresh token và hiện `@username`.
8. Tạo bài bằng content Markdown, duyệt nếu policy yêu cầu, mở **3 · Publish**,
   chạy dry-run rồi bấm **Publish live now**.

Nút live gửi `POST https://api.x.com/2/tweets` với content đã qua policy và cần X API
credit. Không
cần copy access token hoặc nhập X ID. Trước mỗi lần đăng, app kiểm tra hạn và tự
rotate refresh token trong encrypted store. Nếu người dùng revoke app hoặc X từ
chối refresh token thì mới cần **Connect X** lại.

## 9. Kết nối Bluesky và đăng tự động miễn phí

Bluesky không yêu cầu tạo Developer App hoặc mua API credit. Hệ thống dùng App
Password tách biệt với mật khẩu chính, tạo access JWT ngắn hạn và tự gọi API đăng bài.

### 9.1 Tạo tài khoản và App Password

1. Tạo hoặc đăng nhập tài khoản tại [Bluesky](https://bsky.app/).
2. Ghi lại full handle, ví dụ `tenban.bsky.social`.
3. Mở **Settings → Privacy and security → App passwords**.
4. Chọn **Add App Password**, đặt tên `Content Agent`.
5. Copy App Password vừa tạo. Không dùng mật khẩu chính.

### 9.2 Tạo Bluesky policy trong UI

Mở **4 · Accounts & policies** và điền:

- Platform: `Bluesky`
- Publisher adapter: `bluesky`
- Target: full handle, ví dụ `tenban.bsky.social`
- Secret environment variable: `BLUESKY_MY_ACCOUNT_APP_PASSWORD`
- Maximum length: `300`

Hoặc copy [Bluesky policy mẫu](../examples/bluesky-policy.md) vào `accounts/`, đổi
`account_id`, handle và `credential_ref`, rồi restart Streamlit.

Policy chỉ chứa tên biến bí mật:

```md
## Publishing
- adapter: bluesky
- target_id: tenban.bsky.social
- credential_ref: BLUESKY_MY_ACCOUNT_APP_PASSWORD
- approval_required: true
```

### 9.3 Nhập secret và publish

1. Mở sidebar **Facebook, Threads, X & Bluesky**.
2. Trong **Bluesky · automatic free-tier**, chọn policy vừa tạo.
3. Dán App Password vào ô password. Giá trị chỉ sống trong browser session.
4. Nếu muốn dùng system default, đặt trong `.env` rồi restart:

   ```dotenv
   BLUESKY_MY_ACCOUNT_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
   BLUESKY_REQUEST_TIMEOUT_SECONDS=30
   ```

5. Generate/import content, review và approve như các nền tảng khác.
6. Mở **3 · Publish**, chọn bài, chạy dry-run nếu muốn rồi bấm
   **Publish live now**.

App tự gọi `com.atproto.server.createSession`, lấy access JWT ngắn hạn, gọi
`com.atproto.repo.createRecord`, lưu `at://` Post URI vào delivery receipt và chuyển
workflow sang Published. Không cần thao tác xác nhận trên Bluesky.

## 10. Kịch bản demo ngắn

1. Mở sidebar và show ba AI connections sẵn sàng.
2. Show Bluesky App Password configured; X vẫn để nguyên cho đến khi có API credit.
3. Download `content-generate.md`, chỉnh Topic/Instructions, upload lại.
4. Bấm **Chạy content Markdown** và show AI result/score.
5. Approve kèm operator + note; show result panel.
6. Trong Publish, chạy dry-run và show receipt.
7. Chọn Bluesky policy, kiểm tra bài dưới 300 ký tự rồi bấm
   **Publish live now** một lần; show `at://` remote Post URI.
8. Mở Analytics để show run events, token usage, publish receipt và SQLite
   snapshot có tên ngẫu nhiên.

## 11. Rủi ro và cách xử lý

- Page/Threads token bị revoke: Meta trả `401/403`; điều tra trước khi retry.
- Threads token đã hết hạn: token hết hạn không silent-refresh được, phải OAuth
  reconnect.
- X thiếu `offline.access`: không có refresh token; bật lại scope và Connect X.
- X refresh token bị revoke hoặc Client Secret bị rotate: app báo
  `publish_authentication`; cập nhật secret rồi Connect X lại.
- X API plan/quota không cho tạo Post: app giữ receipt thất bại và không tự gửi
  vô hạn; kiểm tra quyền/app plan trong Developer Portal.
- Bluesky App Password bị revoke hoặc sai handle: app báo `publish_authentication`;
  tạo App Password mới và cập nhật session/system secret.
- Bluesky trả HTTP `429`: publisher retry có giới hạn; không tăng retry vô hạn vì
  có thể tạo spam hoặc bài trùng.
- App Secret lộ: rotate ngay trong Meta Dashboard và thay secret hệ thống.
- Process crash sau khi reserve publish: hệ thống giữ reservation để tránh đăng
  trùng; cần điều tra receipt trước khi thao tác tiếp.
- File có raw HTML: parser không render HTML.
- Markdown image: adapter text không tự upload file ảnh.
- SQLite/local encrypted store trên Streamlit Cloud có thể mất khi container
  reboot; production nên thay bằng database/secret manager bền vững.
