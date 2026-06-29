from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import json
from typing import Any, Protocol


JsonObject = dict[str, Any]
JsonRpcHandler = Callable[["JsonRpcRequest", "AuthContext"], Any]


class JsonRpcError(Exception):
    """JSON-RPC error carrying a protocol code and response-safe message."""

    def __init__(self, code: int, message: str, data: Any | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def to_payload(self) -> JsonObject:
        payload: JsonObject = {"code": self.code, "message": self.message}
        if self.data is not None:
            payload["data"] = self.data
        return payload


@dataclass(frozen=True)
class AuthContext:
    subject: str
    scopes: frozenset[str]
    claims: Mapping[str, Any]

    def require_scope(self, scope: str) -> None:
        if scope not in self.scopes:
            raise JsonRpcError(-32003, "Forbidden", {"required_scope": scope})


@dataclass(frozen=True)
class JsonRpcRequest:
    request_id: str | int | None
    method: str
    params: Any
    auth: str


class BearerTokenVerifier(Protocol):
    def verify(self, token: str) -> AuthContext:
        """Return an auth context for a valid bearer token."""


class StaticTokenVerifier:
    """Deterministic verifier for development and tests."""

    def __init__(self, tokens: Mapping[str, AuthContext]) -> None:
        self._tokens = dict(tokens)

    def verify(self, token: str) -> AuthContext:
        context = self._tokens.get(token)
        if context is None:
            raise JsonRpcError(-32001, "Unauthorized")
        return context


class AuthStream:
    """Authenticated newline-delimited JSON-RPC 2.0 request stream."""

    def __init__(
        self,
        verifier: BearerTokenVerifier,
        handlers: Mapping[str, JsonRpcHandler],
    ) -> None:
        self._verifier = verifier
        self._handlers = dict(handlers)

    def handle_lines(self, lines: Iterable[str]) -> list[str]:
        responses: list[str] = []
        for line in lines:
            if not line.strip():
                continue
            responses.append(json.dumps(self.handle_line(line), separators=(",", ":")))
        return responses

    def handle_line(self, line: str) -> JsonObject:
        request_id: str | int | None = None
        try:
            envelope = self._decode(line)
            request_id = envelope.get("id")
            request = self._parse_request(envelope)
            context = self._authenticate(request.auth)
            result = self._dispatch(request, context)
            return {"jsonrpc": "2.0", "id": request.request_id, "result": result}
        except JsonRpcError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": exc.to_payload()}
        except Exception:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": JsonRpcError(-32603, "Internal error").to_payload(),
            }

    def _decode(self, line: str) -> JsonObject:
        try:
            decoded = json.loads(line)
        except json.JSONDecodeError as exc:
            raise JsonRpcError(-32700, "Parse error", {"position": exc.pos}) from exc
        if not isinstance(decoded, dict):
            raise JsonRpcError(-32600, "Invalid Request", {"reason": "expected object"})
        return decoded

    def _parse_request(self, envelope: JsonObject) -> JsonRpcRequest:
        if envelope.get("jsonrpc") != "2.0":
            raise JsonRpcError(-32600, "Invalid Request", {"reason": "jsonrpc must be 2.0"})
        method = envelope.get("method")
        if not isinstance(method, str) or not method:
            raise JsonRpcError(-32600, "Invalid Request", {"reason": "method is required"})
        request_id = envelope.get("id")
        if request_id is not None and not isinstance(request_id, str | int):
            raise JsonRpcError(-32600, "Invalid Request", {"reason": "id must be string or integer"})
        auth = envelope.get("auth")
        if not isinstance(auth, str) or not auth.startswith("Bearer "):
            raise JsonRpcError(-32001, "Unauthorized")
        return JsonRpcRequest(
            request_id=request_id,
            method=method,
            params=envelope.get("params"),
            auth=auth,
        )

    def _authenticate(self, auth_header: str) -> AuthContext:
        token = auth_header.removeprefix("Bearer ").strip()
        if not token:
            raise JsonRpcError(-32001, "Unauthorized")
        return self._verifier.verify(token)

    def _dispatch(self, request: JsonRpcRequest, context: AuthContext) -> Any:
        handler = self._handlers.get(request.method)
        if handler is None:
            raise JsonRpcError(-32601, "Method not found")
        return handler(request, context)
