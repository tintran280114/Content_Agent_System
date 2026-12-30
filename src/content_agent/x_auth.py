"""X OAuth 2.0 PKCE, encrypted token persistence, and refresh rotation."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from threading import RLock
from typing import Any, Protocol
from urllib.parse import quote, urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import Field

from .ai.models import StrictModel

X_API_HOST = "https://api.x.com"
X_AUTH_HOST = "https://x.com/i/oauth2/authorize"
X_TOKEN_ENDPOINT = f"{X_API_HOST}/2/oauth2/token"
DEFAULT_HTTP_TIMEOUT_SECONDS = 30.0
DEFAULT_REFRESH_WINDOW_MINUTES = 10
X_SCOPES = ("tweet.read", "tweet.write", "users.read", "offline.access")


class XAuthError(RuntimeError):
    """Safe X OAuth/token error that never includes credentials or response bodies."""

    def __init__(self, code: str, message: str, *, status_code: int | None = None) -> None:
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class XTokenRecord(StrictModel):
    credential_ref: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    access_token: str = Field(min_length=1)
    refresh_token: str = Field(min_length=1)
    expires_at: datetime
    scopes: list[str] = Field(default_factory=list)
    user_id: str = Field(min_length=1)
    username: str = Field(min_length=1)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def seconds_remaining(self, now: datetime | None = None) -> int:
        current = now or datetime.now(UTC)
        return max(0, int((self.expires_at - current).total_seconds()))


class XConnectionStatus(StrictModel):
    credential_ref: str
    configured: bool
    source: str
    user_id: str | None = None
    username: str | None = None
    expires_at: datetime | None = None
    seconds_remaining: int | None = None
    refresh_recommended: bool = False
    persistent_rotation: bool = False
    message: str


@dataclass(frozen=True, slots=True)
class XOAuthContext:
    """Short-lived server-only state for one X authorization round trip."""

    credential_ref: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str
    code_verifier: str = field(repr=False)
    code_challenge: str
    expires_at: datetime


class XOAuthPendingStore:
    """Keep the client secret and PKCE verifier off the browser callback URL."""

    def __init__(
        self,
        *,
        ttl_seconds: int = 10 * 60,
        max_entries: int = 100,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        if ttl_seconds < 60:
            raise ValueError("X OAuth pending-context TTL must be at least 60 seconds.")
        if max_entries < 1:
            raise ValueError("X OAuth pending-context capacity must be at least 1.")
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self.now = now or (lambda: datetime.now(UTC))
        self._contexts: dict[str, XOAuthContext] = {}
        self._lock = RLock()

    def _purge(self, current: datetime) -> None:
        for state in [state for state, context in self._contexts.items() if context.expires_at <= current]:
            self._contexts.pop(state, None)

    def issue(
        self,
        *,
        credential_ref: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> tuple[str, str]:
        values = {
            "credential_ref": credential_ref.strip(),
            "client_id": client_id.strip(),
            "client_secret": client_secret.strip(),
            "redirect_uri": redirect_uri.strip(),
        }
        if not all(values.values()):
            raise XAuthError(
                "x_oauth_configuration",
                "X credential reference, Client ID, Client Secret, and redirect URI are required.",
            )
        verifier = token_urlsafe(64)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        current = self.now()
        context = XOAuthContext(
            credential_ref=values["credential_ref"],
            client_id=values["client_id"],
            client_secret=values["client_secret"],
            redirect_uri=values["redirect_uri"],
            code_verifier=verifier,
            code_challenge=challenge,
            expires_at=current + timedelta(seconds=self.ttl_seconds),
        )
        with self._lock:
            self._purge(current)
            while len(self._contexts) >= self.max_entries:
                oldest = min(
                    self._contexts,
                    key=lambda state: self._contexts[state].expires_at,
                )
                self._contexts.pop(oldest, None)
            state = f"x.{token_urlsafe(32)}"
            self._contexts[state] = context
        return state, challenge

    def consume(self, state: str) -> XOAuthContext:
        normalized = state.strip()
        if not normalized.startswith("x."):
            raise XAuthError(
                "x_oauth_state",
                "X did not return a valid OAuth state. Start the connection again.",
            )
        current = self.now()
        with self._lock:
            self._purge(current)
            context = self._contexts.pop(normalized, None)
        if context is None:
            raise XAuthError(
                "x_oauth_state",
                "This X OAuth connection expired or was already used. Start the connection again.",
            )
        return context


X_OAUTH_PENDING_STORE = XOAuthPendingStore()


class EncryptedXTokenStore:
    """Encrypted X token store; the Fernet key remains in environment/secrets."""

    def __init__(self, path: str | Path, encryption_key: str | bytes) -> None:
        self.path = Path(path)
        try:
            self.fernet = Fernet(
                encryption_key.encode("ascii") if isinstance(encryption_key, str) else encryption_key
            )
        except (ValueError, TypeError) as exc:
            raise XAuthError(
                "invalid_token_encryption_key",
                "CONTENT_AGENT_TOKEN_ENCRYPTION_KEY is not a valid Fernet key.",
            ) from exc

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        base_dir: str | Path | None = None,
    ) -> EncryptedXTokenStore | None:
        runtime = os.environ if env is None else env
        key = runtime.get("CONTENT_AGENT_TOKEN_ENCRYPTION_KEY", "").strip()
        if not key:
            return None
        configured = runtime.get(
            "CONTENT_AGENT_X_TOKEN_STORE",
            "artifacts/x_tokens.enc",
        ).strip()
        path = Path(configured)
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
        return cls(path, key)

    def _read_all(self) -> dict[str, XTokenRecord]:
        if not self.path.exists():
            return {}
        try:
            plaintext = self.fernet.decrypt(self.path.read_bytes())
            payload = json.loads(plaintext.decode("utf-8"))
            records = payload.get("records", {})
            if payload.get("version") != 1 or not isinstance(records, dict):
                raise ValueError("unsupported X token-store payload")
            return {ref: XTokenRecord.model_validate(record) for ref, record in records.items()}
        except (OSError, UnicodeError, ValueError, InvalidToken, json.JSONDecodeError) as exc:
            raise XAuthError(
                "x_token_store_unreadable",
                "Encrypted X token store cannot be read; verify its key and file permissions.",
            ) from exc

    def get(self, credential_ref: str) -> XTokenRecord | None:
        return self._read_all().get(credential_ref)

    def put(self, record: XTokenRecord) -> None:
        records = self._read_all()
        records[record.credential_ref] = record
        payload = {
            "version": 1,
            "records": {ref: value.model_dump(mode="json") for ref, value in sorted(records.items())},
        }
        encrypted = self.fernet.encrypt(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            temporary.write_bytes(encrypted)
            os.replace(temporary, self.path)
        except OSError as exc:
            raise XAuthError(
                "x_token_store_write_failed",
                "Encrypted X token store could not be updated.",
            ) from exc


class XHttpClient(Protocol):
    def get(self, url: str, **kwargs: Any) -> Any:
        """Send one X GET request."""

    def post(self, url: str, **kwargs: Any) -> Any:
        """Send one X POST request."""


def _parse_expiry(value: str) -> datetime | None:
    normalized = value.strip()
    if not normalized:
        return None
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise XAuthError(
            "invalid_x_token_expiry",
            "X token expiry must be an ISO-8601 timestamp.",
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _scopes(value: object) -> list[str]:
    if isinstance(value, str):
        return [scope for scope in value.split() if scope]
    if isinstance(value, list):
        return [str(scope).strip() for scope in value if str(scope).strip()]
    return []


def _basic_auth(client_id: str, client_secret: str) -> str:
    raw = f"{client_id}:{client_secret}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


class XOAuthClient:
    """Exchange X PKCE authorization codes and refresh access tokens."""

    def __init__(
        self,
        *,
        client: XHttpClient | None = None,
        timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
        max_attempts: int = 3,
        base_backoff_seconds: float = 0.5,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("X OAuth max_attempts must be at least 1.")
        self.client = client or httpx.Client()
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.base_backoff_seconds = max(0.0, base_backoff_seconds)
        self.sleeper = sleeper

    def exchange_code(
        self,
        *,
        code: str,
        context: XOAuthContext,
    ) -> tuple[str, str, int, list[str], str, str]:
        if not code.strip():
            raise XAuthError("x_oauth_configuration", "X authorization code is required.")
        payload = self._token_request(
            data={
                "code": code.strip(),
                "grant_type": "authorization_code",
                "redirect_uri": context.redirect_uri,
                "code_verifier": context.code_verifier,
            },
            client_id=context.client_id,
            client_secret=context.client_secret,
        )
        access_token, refresh_token, expires_in, scopes = self._token_values(payload)
        user_payload = self._request_json(
            "GET",
            f"{X_API_HOST}/2/users/me",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
        data = user_payload.get("data")
        user_id = str(data.get("id", "")).strip() if isinstance(data, dict) else ""
        username = str(data.get("username", "")).strip() if isinstance(data, dict) else ""
        if not user_id or not username:
            raise XAuthError(
                "invalid_x_oauth_response",
                "X user response omitted the user ID or username.",
            )
        return access_token, refresh_token, expires_in, scopes, user_id, username

    def refresh_token(
        self,
        *,
        refresh_token: str,
        client_id: str,
        client_secret: str,
    ) -> tuple[str, str, int, list[str]]:
        payload = self._token_request(
            data={
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            client_id=client_id,
            client_secret=client_secret,
        )
        access, rotated_refresh, expires_in, scopes = self._token_values(
            payload,
            fallback_refresh_token=refresh_token,
        )
        return access, rotated_refresh, expires_in, scopes

    def _token_request(
        self,
        *,
        data: Mapping[str, str],
        client_id: str,
        client_secret: str,
    ) -> dict[str, Any]:
        if not client_id.strip() or not client_secret.strip():
            raise XAuthError(
                "x_oauth_configuration",
                "X Client ID and Client Secret are required.",
            )
        return self._request_json(
            "POST",
            X_TOKEN_ENDPOINT,
            data=data,
            headers={
                "Authorization": _basic_auth(client_id.strip(), client_secret.strip()),
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )

    @staticmethod
    def _token_values(
        payload: Mapping[str, Any],
        *,
        fallback_refresh_token: str = "",
    ) -> tuple[str, str, int, list[str]]:
        access_token = str(payload.get("access_token", "")).strip()
        refresh_token = str(payload.get("refresh_token", "")).strip() or fallback_refresh_token
        try:
            expires_in = int(payload.get("expires_in", 0))
        except (TypeError, ValueError):
            expires_in = 0
        scopes = _scopes(payload.get("scope"))
        if not access_token or not refresh_token or expires_in < 60:
            raise XAuthError(
                "invalid_x_oauth_response",
                "X token response omitted the access token, refresh token, or expiry.",
            )
        return access_token, refresh_token, expires_in, scopes

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        data: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        for attempt in range(1, self.max_attempts + 1):
            try:
                if method == "POST":
                    response = self.client.post(
                        url,
                        data=data or {},
                        headers=headers,
                        timeout=self.timeout_seconds,
                    )
                else:
                    response = self.client.get(
                        url,
                        params={},
                        headers=headers,
                        timeout=self.timeout_seconds,
                    )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt >= self.max_attempts:
                    raise XAuthError(
                        "x_oauth_connection",
                        "Could not reach X OAuth endpoints after bounded retries.",
                    ) from exc
                self.sleeper(self.base_backoff_seconds * (2 ** (attempt - 1)))
                continue
            status_code = int(response.status_code)
            if status_code == 429 or status_code >= 500:
                if attempt >= self.max_attempts:
                    raise XAuthError(
                        "x_oauth_connection",
                        "X OAuth endpoints are temporarily unavailable after bounded retries.",
                        status_code=status_code,
                    )
                self.sleeper(self.base_backoff_seconds * (2 ** (attempt - 1)))
                continue
            if status_code >= 400:
                raise XAuthError(
                    "x_oauth_rejected",
                    "X rejected the OAuth request. Check app settings, callback URL, and permissions.",
                    status_code=status_code,
                )
            try:
                payload = response.json()
            except ValueError as exc:
                raise XAuthError(
                    "invalid_x_oauth_response",
                    "X returned a non-JSON OAuth response.",
                    status_code=status_code,
                ) from exc
            if not isinstance(payload, dict):
                raise XAuthError(
                    "invalid_x_oauth_response",
                    "X returned an unexpected OAuth response.",
                    status_code=status_code,
                )
            return payload
        raise XAuthError("x_oauth_connection", "Could not reach X OAuth endpoints.")


class XTokenManager:
    """Resolve, persist, and silently rotate X OAuth access/refresh tokens."""

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        store: EncryptedXTokenStore | None = None,
        client: XHttpClient | None = None,
        now: Callable[[], datetime] | None = None,
        refresh_window_minutes: int | None = None,
    ) -> None:
        self.env = os.environ if env is None else env
        self.store = store
        self.client = client
        self.now = now or (lambda: datetime.now(UTC))
        configured = self.env.get(
            "X_TOKEN_REFRESH_MINUTES",
            str(DEFAULT_REFRESH_WINDOW_MINUTES),
        )
        try:
            self.refresh_window_minutes = (
                int(configured) if refresh_window_minutes is None else refresh_window_minutes
            )
        except ValueError as exc:
            raise XAuthError(
                "invalid_x_refresh_window",
                "X_TOKEN_REFRESH_MINUTES must be an integer.",
            ) from exc
        if not 1 <= self.refresh_window_minutes <= 60:
            raise XAuthError(
                "invalid_x_refresh_window",
                "X refresh window must be between 1 and 60 minutes.",
            )
        self._memory: dict[str, XTokenRecord] = {}

    def _record(self, credential_ref: str) -> tuple[XTokenRecord | None, str]:
        if credential_ref in self._memory:
            return self._memory[credential_ref], "session"
        if self.store:
            stored = self.store.get(credential_ref)
            if stored:
                return stored, "encrypted_store"
        access_token = self.env.get(credential_ref, "").strip()
        refresh_token = self.env.get(f"{credential_ref}_REFRESH_TOKEN", "").strip()
        expiry = _parse_expiry(self.env.get(f"{credential_ref}_EXPIRES_AT", ""))
        user_id = self.env.get(f"{credential_ref}_USER_ID", "").strip()
        username = self.env.get(f"{credential_ref}_USERNAME", "").strip()
        if not all((access_token, refresh_token, expiry, user_id, username)):
            return None, "missing"
        return (
            XTokenRecord(
                credential_ref=credential_ref,
                access_token=access_token,
                refresh_token=refresh_token,
                expires_at=expiry,
                scopes=_scopes(self.env.get(f"{credential_ref}_SCOPES", "")),
                user_id=user_id,
                username=username,
            ),
            "environment",
        )

    def status(self, credential_ref: str) -> XConnectionStatus:
        record, source = self._record(credential_ref)
        if not record:
            return XConnectionStatus(
                credential_ref=credential_ref,
                configured=False,
                source=source,
                persistent_rotation=bool(self.store),
                message="No renewable X user access token is configured.",
            )
        remaining = record.seconds_remaining(self.now())
        return XConnectionStatus(
            credential_ref=credential_ref,
            configured=True,
            source=source,
            user_id=record.user_id,
            username=record.username,
            expires_at=record.expires_at,
            seconds_remaining=remaining,
            refresh_recommended=(0 < remaining <= self.refresh_window_minutes * 60),
            persistent_rotation=bool(self.store),
            message="X OAuth token lifecycle is managed.",
        )

    def save(
        self,
        credential_ref: str,
        *,
        access_token: str,
        refresh_token: str,
        expires_in: int,
        scopes: list[str],
        user_id: str,
        username: str,
    ) -> XTokenRecord:
        if not access_token.strip() or not refresh_token.strip() or expires_in < 60:
            raise XAuthError(
                "invalid_x_token",
                "X access token, refresh token, and a valid expiry are required.",
            )
        record = XTokenRecord(
            credential_ref=credential_ref,
            access_token=access_token.strip(),
            refresh_token=refresh_token.strip(),
            expires_at=self.now() + timedelta(seconds=expires_in),
            scopes=scopes,
            user_id=user_id.strip(),
            username=username.strip().removeprefix("@"),
            updated_at=self.now(),
        )
        self._memory[credential_ref] = record
        if self.store:
            self.store.put(record)
        return record

    def refresh(self, credential_ref: str) -> XTokenRecord:
        record, _ = self._record(credential_ref)
        if not record:
            raise XAuthError(
                "missing_x_token",
                f"Publishing credential '{credential_ref}' is not configured.",
            )
        client_id = self.env.get("X_CLIENT_ID", "").strip()
        client_secret = self.env.get("X_CLIENT_SECRET", "").strip()
        try:
            access, refresh, expires_in, scopes = XOAuthClient(
                client=self.client,
            ).refresh_token(
                refresh_token=record.refresh_token,
                client_id=client_id,
                client_secret=client_secret,
            )
        except XAuthError:
            raise
        return self.save(
            credential_ref,
            access_token=access,
            refresh_token=refresh,
            expires_in=expires_in,
            scopes=scopes or record.scopes,
            user_id=record.user_id,
            username=record.username,
        )

    def resolve_record(self, credential_ref: str) -> XTokenRecord:
        record, _ = self._record(credential_ref)
        if not record:
            raise XAuthError(
                "missing_x_token",
                f"Publishing credential '{credential_ref}' is not configured.",
            )
        current = self.now()
        refresh_at = record.expires_at - timedelta(minutes=self.refresh_window_minutes)
        if current >= refresh_at:
            try:
                record = self.refresh(credential_ref)
            except XAuthError as exc:
                if record.expires_at <= current or exc.code != "x_oauth_connection":
                    raise
        return record

    def resolve(self, credential_ref: str) -> str:
        return self.resolve_record(credential_ref).access_token


def build_x_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
) -> str:
    """Build a least-privilege X OAuth 2.0 PKCE authorization URL."""

    if not all(value.strip() for value in (client_id, redirect_uri, state, code_challenge)):
        raise XAuthError(
            "x_oauth_configuration",
            "X Client ID, redirect URI, state, and PKCE challenge are required.",
        )
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id.strip(),
            "redirect_uri": redirect_uri.strip(),
            "scope": " ".join(X_SCOPES),
            "state": state.strip(),
            "code_challenge": code_challenge.strip(),
            "code_challenge_method": "S256",
        },
        quote_via=quote,
    )
    return f"{X_AUTH_HOST}?{query}"
