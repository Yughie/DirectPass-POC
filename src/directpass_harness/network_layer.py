from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Protocol

from directpass_harness.auth_stream import AuthContext, RefreshedToken, RefreshTokenClient
from directpass_harness.pkce_storage import TokenRecord
from directpass_harness.response_connector import CodexResponsesConnector, SseEvent
import uuid


class NetworkTokenStore(Protocol):
    def get_token_record(
        self,
        subject: str,
        *,
        include_expired: bool = False,
    ) -> TokenRecord | None:
        """Return the stored token record for a user subject."""

    def save_token_record(
        self,
        *,
        subject: str,
        access_token: str,
        expires_in_seconds: int,
        account_id: str | None = None,
        refresh_token: str | None = None,
        token_type: str = "Bearer",
        scopes: Iterable[str] = (),
    ) -> TokenRecord:
        """Persist a token record and return the stored value."""


class DirectPassNetworkError(Exception):
    """Raised when a live DirectPass request cannot be authenticated or streamed."""


class DirectPassNetworkClient:
    """Unified network layer for stored ChatGPT auth and Codex SSE requests."""

    def __init__(
        self,
        *,
        store: NetworkTokenStore,
        connector: CodexResponsesConnector,
        refresh_client: RefreshTokenClient | None = None,
    ) -> None:
        self._store = store
        self._connector = connector
        self._refresh_client = refresh_client

    def stream_user_request(
        self,
        *,
        subject: str,
        payload: Mapping[str, Any] | str,
        account_id: str | None = None,
    ) -> Iterator[SseEvent]:
        """Stream a Codex response for a stored user token."""

        record = self._load_token(subject)
        context = self._auth_context(record, account_id=account_id)
        yield from self._connector.stream(context, normalize_user_payload(payload))

    def _load_token(self, subject: str) -> TokenRecord:
        record = self._store.get_token_record(subject)
        if record is not None:
            return record

        record = self._store.get_token_record(subject, include_expired=True)
        if record is None:
            raise DirectPassNetworkError("No active ChatGPT token for subject")
        return self._refresh(record)

    def _refresh(self, record: TokenRecord) -> TokenRecord:
        if self._refresh_client is None or not record.refresh_token:
            raise DirectPassNetworkError("Stored ChatGPT token is expired")
        refreshed = self._refresh_client.refresh(record.refresh_token)
        return self._store.save_token_record(
            subject=record.subject,
            account_id=record.account_id,
            access_token=refreshed.access_token,
            expires_in_seconds=refreshed.expires_in_seconds,
            refresh_token=refreshed.refresh_token or record.refresh_token,
            token_type=refreshed.token_type,
            scopes=refreshed.scopes if refreshed.scopes is not None else record.scopes,
        )

    def _auth_context(self, record: TokenRecord, *, account_id: str | None) -> AuthContext:
        chatgpt_account_id = account_id or record.account_id or record.subject
        if not chatgpt_account_id:
            raise DirectPassNetworkError("chatgpt account id is required")
        return AuthContext(
            subject=record.subject,
            scopes=frozenset(record.scopes),
            claims={
                "token_type": record.token_type,
                "access_token": record.access_token,
                "expires_at": record.expires_at,
                "chatgpt-account-id": chatgpt_account_id,
            },
        )


def normalize_user_payload(payload: Mapping[str, Any] | str) -> dict:
    if isinstance(payload, str):
        return {
            "model": "gpt-5.5",
            "instructions": "You are a helpful personal assistant.",
            "input": [
                {
                    "type": "message",
                    "id": f"msg_{uuid.uuid4().hex}",
                    "role": "user",
                    "content": [{"type": "input_text", "text": payload}],
                }
            ],
            "stream": True,
            "store": False,
        }

    if isinstance(payload.get("input"), list):
        normalized = dict(payload)
    else:
        prompt_text = payload.get("input") or payload.get("message") or payload.get("text") or ""
        normalized = {
            "model": "gpt-5.5",
            "instructions": "You are a helpful personal assistant.",
            "input": [
                {
                    "type": "message",
                    "id": f"msg_{uuid.uuid4().hex}",
                    "role": "user",
                    "content": [{"type": "input_text", "text": str(prompt_text)}],
                }
            ],
            "stream": True,
            "store": False,
        }

    previous_response_id = payload.get("previous_response_id")
    if previous_response_id:
        normalized["previous_response_id"] = previous_response_id

    return normalized
