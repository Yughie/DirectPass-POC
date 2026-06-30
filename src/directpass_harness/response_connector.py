from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
import json
from typing import Any
from urllib import request
from urllib.error import HTTPError

from directpass_harness.auth_stream import AuthContext


CODEX_RESPONSES_URL = "https://chatgpt.com/backend-api/codex/responses"


@dataclass(frozen=True)
class SseEvent:
    event: str
    data: str
    event_id: str | None = None

    def json(self) -> Any:
        return json.loads(self.data)


Transport = Callable[[str, Mapping[str, str], bytes], Iterable[str]]


class CodexAPIError(Exception):
    """Raised when the Codex responses endpoint rejects a request."""

    def __init__(self, status_code: int, details: str) -> None:
        super().__init__(f"Codex API rejected request with HTTP {status_code}: {details}")
        self.status_code = status_code
        self.details = details

    @property
    def previous_response_id_unsupported(self) -> bool:
        return "Unsupported parameter: previous_response_id" in self.details


class CodexResponsesConnector:
    """Streams Codex response events using the active ChatGPT access token."""

    def __init__(
        self,
        *,
        url: str = CODEX_RESPONSES_URL,
        transport: Transport | None = None,
    ) -> None:
        self.url = url
        self._transport = transport or _urllib_transport

    def stream(
        self,
        context: AuthContext,
        payload: Mapping[str, Any],
    ) -> Iterator[SseEvent]:
        access_token = context.claims.get("access_token")
        account_id = context.claims.get("chatgpt-account-id") or context.claims.get("chatgpt_account_id")

        if not isinstance(access_token, str) or not access_token:
            raise ValueError("Auth context must include an access_token claim")
        if not isinstance(account_id, str) or not account_id:
            raise ValueError("Auth context must include a chatgpt-account-id claim")

        headers = {
            "accept": "text/event-stream",
            "authorization": f"Bearer {access_token}",
            "chatgpt-account-id": account_id,
            "content-type": "application/json",
        }
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        yield from parse_sse_lines(self._transport(self.url, headers, body))


def parse_sse_lines(lines: Iterable[str]) -> Iterator[SseEvent]:
    event = "message"
    event_id: str | None = None
    data: list[str] = []

    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        if not line:
            if data:
                yield SseEvent(event=event, data="\n".join(data), event_id=event_id)
            event = "message"
            event_id = None
            data = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if field == "event":
            event = value
        elif field == "id":
            event_id = value
        elif field == "data":
            data.append(value)

    if data:
        yield SseEvent(event=event, data="\n".join(data), event_id=event_id)


def _urllib_transport(url: str, headers: Mapping[str, str], body: bytes) -> Iterable[str]:
    req = request.Request(url, data=body, headers=dict(headers), method="POST")
    try:
        response = request.urlopen(req, timeout=60)
        try:
            for line in response:
                yield line.decode("utf-8")
        finally:
            response.close()
    except HTTPError as error:
        details = error.read().decode("utf-8", errors="ignore")
        raise CodexAPIError(error.code, details) from error
