# Account Policy: Bluesky Demo

## Account
- account_id: bluesky-demo
- spec_version: 0.2
- active: true

## Goal
Share concise and useful lessons about practical AI adoption for small teams.

## Audience
Independent builders, creators, and small technology teams.

## Platform
Bluesky

## Tone
Friendly, concrete, curious, and free of exaggerated claims.

## Language
Vietnamese

## Constraints
- Lead with one useful takeaway.
- Use short sentences and one call to action.
- Do not invent statistics, customers, or product results.
- Keep the complete post under 300 characters.

## Banned Terms
- guaranteed
- thành công chắc chắn

## Required Hashtags
- #AI

## Examples
- AI hữu ích nhất khi đội ngũ bắt đầu từ một việc nhỏ, đo kết quả rồi điều chỉnh.
- Đừng tự động hóa một quy trình chưa rõ; hãy làm rõ đầu vào và người chịu trách nhiệm trước.

## Rubric
- policy_compliance: 35
- clarity: 30
- usefulness: 25
- originality: 10

## Threshold
80

## Maximum Length
300

## Model Route
- research: gemini@gemini-3.1-flash-lite
- copywriter: groq@openai/gpt-oss-120b
- critic: github_models@openai/gpt-4o-mini

## Publishing
- adapter: bluesky
- target_id: replace-me.bsky.social
- credential_ref: BLUESKY_DEMO_APP_PASSWORD
- approval_required: true
