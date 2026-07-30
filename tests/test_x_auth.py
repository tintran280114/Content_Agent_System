from __future__ import annotations

import base64
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.fernet import Fernet

import _bootstrap  # noqa: F401
from content_agent.x_auth import (
    EncryptedXTokenStore,
    XAuthError,
    XOAuthClient,
    XOAuthPendingStore,
    XTokenManager,
    build_x_authorization_url,
)


class FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self.payload = payload

    def json(self) -> dict:
        return self.payload


class FakeClient:
    def __init__(
        self,
        *,
        posts: list[FakeResponse] | None = None,
        gets: list[FakeResponse] | None = None,
    ) -> None:
        self.posts = list(posts or [])
        self.gets = list(gets or [])
        self.post_calls: list[dict] = []
        self.get_calls: list[dict] = []

    def post(self, url: str, **kwargs):
        self.post_calls.append({"url": url, **kwargs})
        return self.posts.pop(0)

    def get(self, url: str, **kwargs):
        self.get_calls.append({"url": url, **kwargs})
        return self.gets.pop(0)


class XAuthTests(unittest.TestCase):
    def test_pending_context_uses_pkce_and_is_single_use(self) -> None:
        now = datetime(2026, 7, 30, tzinfo=UTC)
        pending = XOAuthPendingStore(now=lambda: now)

        state, challenge = pending.issue(
            credential_ref="X_TEST_TOKEN",
            client_id="client-id",
            client_secret="client-secret",
            redirect_uri="http://localhost:8501",
        )
        context = pending.consume(state)

        self.assertTrue(state.startswith("x."))
        self.assertEqual(challenge, context.code_challenge)
        self.assertGreaterEqual(len(context.code_verifier), 43)
        self.assertNotIn("client-secret", state)
        self.assertNotIn(context.code_verifier, state)
        with self.assertRaisesRegex(XAuthError, "already used"):
            pending.consume(state)

    def test_authorization_url_requests_write_identity_offline_and_s256(self) -> None:
        url = build_x_authorization_url(
            client_id="client-id",
            redirect_uri="http://localhost:8501",
            state="x.csrf-state",
            code_challenge="pkce-challenge",
        )

        self.assertIn("tweet.write", url)
        self.assertIn("tweet.read", url)
        self.assertIn("users.read", url)
        self.assertIn("offline.access", url)
        self.assertIn("code_challenge_method=S256", url)
        self.assertNotIn("secret", url)

    def test_exchange_code_uses_basic_auth_pkce_and_reads_user(self) -> None:
        pending = XOAuthPendingStore()
        state, _ = pending.issue(
            credential_ref="X_TEST_TOKEN",
            client_id="client-id",
            client_secret="client-secret",
            redirect_uri="http://localhost:8501",
        )
        context = pending.consume(state)
        client = FakeClient(
            posts=[
                FakeResponse(
                    200,
                    {
                        "access_token": "access",
                        "refresh_token": "refresh",
                        "expires_in": 7200,
                        "scope": "tweet.read tweet.write users.read offline.access",
                    },
                )
            ],
            gets=[
                FakeResponse(
                    200,
                    {"data": {"id": "user-123", "username": "fantek"}},
                )
            ],
        )

        result = XOAuthClient(client=client).exchange_code(
            code="authorization-code",
            context=context,
        )

        self.assertEqual(
            result,
            (
                "access",
                "refresh",
                7200,
                ["tweet.read", "tweet.write", "users.read", "offline.access"],
                "user-123",
                "fantek",
            ),
        )
        expected_basic = "Basic " + base64.b64encode(b"client-id:client-secret").decode("ascii")
        self.assertEqual(
            client.post_calls[0]["headers"]["Authorization"],
            expected_basic,
        )
        self.assertEqual(
            client.post_calls[0]["data"]["code_verifier"],
            context.code_verifier,
        )
        self.assertEqual(
            client.get_calls[0]["headers"]["Authorization"],
            "Bearer access",
        )

    def test_refresh_retries_a_temporary_x_failure(self) -> None:
        client = FakeClient(
            posts=[
                FakeResponse(503, {"title": "temporarily unavailable"}),
                FakeResponse(
                    200,
                    {
                        "access_token": "new-access",
                        "refresh_token": "new-refresh",
                        "expires_in": 7200,
                        "scope": "tweet.read tweet.write users.read offline.access",
                    },
                ),
            ]
        )
        sleeps: list[float] = []

        result = XOAuthClient(
            client=client,
            sleeper=sleeps.append,
        ).refresh_token(
            refresh_token="old-refresh",
            client_id="client-id",
            client_secret="client-secret",
        )

        self.assertEqual(result[0], "new-access")
        self.assertEqual(result[1], "new-refresh")
        self.assertEqual(len(client.post_calls), 2)
        self.assertEqual(sleeps, [0.5])

    def test_encrypted_store_never_writes_access_or_refresh_token(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x_tokens.enc"
            store = EncryptedXTokenStore(path, Fernet.generate_key())
            manager = XTokenManager(env={}, store=store)
            manager.save(
                "X_TEST_TOKEN",
                access_token="private-access",
                refresh_token="private-refresh",
                expires_in=7200,
                scopes=["tweet.write"],
                user_id="user-123",
                username="fantek",
            )

            encrypted = path.read_bytes()
            self.assertNotIn(b"private-access", encrypted)
            self.assertNotIn(b"private-refresh", encrypted)
            self.assertTrue(XTokenManager(env={}, store=store).status("X_TEST_TOKEN").configured)

    def test_expired_access_token_silently_refreshes_and_rotates(self) -> None:
        now = datetime(2026, 7, 30, tzinfo=UTC)
        client = FakeClient(
            posts=[
                FakeResponse(
                    200,
                    {
                        "access_token": "new-access",
                        "refresh_token": "new-refresh",
                        "expires_in": 7200,
                        "scope": "tweet.read tweet.write users.read offline.access",
                    },
                )
            ]
        )
        manager = XTokenManager(
            env={
                "X_CLIENT_ID": "client-id",
                "X_CLIENT_SECRET": "client-secret",
                "X_TEST_TOKEN": "old-access",
                "X_TEST_TOKEN_REFRESH_TOKEN": "old-refresh",
                "X_TEST_TOKEN_EXPIRES_AT": (now - timedelta(seconds=1)).isoformat(),
                "X_TEST_TOKEN_USER_ID": "user-123",
                "X_TEST_TOKEN_USERNAME": "fantek",
            },
            client=client,
            now=lambda: now,
        )

        record = manager.resolve_record("X_TEST_TOKEN")

        self.assertEqual(record.access_token, "new-access")
        self.assertEqual(record.refresh_token, "new-refresh")
        self.assertEqual(
            client.post_calls[0]["data"]["grant_type"],
            "refresh_token",
        )


if __name__ == "__main__":
    unittest.main()
