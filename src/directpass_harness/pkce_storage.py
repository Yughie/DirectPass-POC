from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
from typing import Any


PKCE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"


class PkceStorageError(Exception):
    """Raised when PKCE or token storage cannot satisfy a safe operation."""


@dataclass(frozen=True)
class PkceRecord:
    state: str
    code_verifier: str
    code_challenge: str
    code_challenge_method: str
    redirect_uri: str
    scopes: tuple[str, ...]
    created_at: int
    expires_at: int

    @property
    def is_expired(self) -> bool:
        return self.expires_at <= int(time.time())


@dataclass(frozen=True)
class TokenRecord:
    subject: str
    account_id: str | None
    access_token: str
    refresh_token: str | None
    token_type: str
    scopes: tuple[str, ...]
    issued_at: int
    expires_at: int

    @property
    def is_expired(self) -> bool:
        return self.expires_at <= int(time.time())


def generate_code_verifier(length: int = 64) -> str:
    if length < 43 or length > 128:
        raise ValueError("PKCE code verifier length must be between 43 and 128")
    return "".join(secrets.choice(PKCE_ALPHABET) for _ in range(length))


def code_challenge_s256(verifier: str) -> str:
    if not _is_valid_verifier(verifier):
        raise ValueError("PKCE code verifier must be 43-128 RFC 7636 characters")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class FilePkceTokenStore:
    """Atomic JSON-backed store for PKCE verifier state and OAuth token sets."""

    def __init__(self, path: str | Path, clock: Callable[[], int] | None = None) -> None:
        self.path = Path(path)
        self._clock = clock or (lambda: int(time.time()))

    def create_pkce_record(
        self,
        *,
        state: str,
        redirect_uri: str,
        scopes: Iterable[str],
        ttl_seconds: int = 600,
        code_verifier: str | None = None,
    ) -> PkceRecord:
        if not state:
            raise ValueError("state is required")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        verifier = code_verifier or generate_code_verifier()
        now = self._clock()
        record = PkceRecord(
            state=state,
            code_verifier=verifier,
            code_challenge=code_challenge_s256(verifier),
            code_challenge_method="S256",
            redirect_uri=redirect_uri,
            scopes=tuple(sorted(set(scopes))),
            created_at=now,
            expires_at=now + ttl_seconds,
        )
        data = self._read()
        data["pkce"][state] = _record_to_json(record)
        self._write(data)
        return record

    def consume_pkce_verifier(self, state: str) -> str:
        data = self._read()
        payload = data["pkce"].pop(state, None)
        if payload is None:
            self._write(data)
            raise PkceStorageError("Unknown PKCE state")
        record = _pkce_from_json(payload)
        if record.expires_at <= self._clock():
            self._write(data)
            raise PkceStorageError("Expired PKCE state")
        self._write(data)
        return record.code_verifier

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
        if not subject:
            raise ValueError("subject is required")
        if not access_token:
            raise ValueError("access_token is required")
        if expires_in_seconds <= 0:
            raise ValueError("expires_in_seconds must be positive")
        now = self._clock()
        record = TokenRecord(
            subject=subject,
            account_id=account_id,
            access_token=access_token,
            refresh_token=refresh_token,
            token_type=token_type,
            scopes=tuple(sorted(set(scopes))),
            issued_at=now,
            expires_at=now + expires_in_seconds,
        )
        data = self._read()
        data["tokens"][subject] = _record_to_json(record)
        self._write(data)
        return record

    def get_token_record(self, subject: str, *, include_expired: bool = False) -> TokenRecord | None:
        data = self._read()
        payload = data["tokens"].get(subject)
        if payload is None:
            return None
        record = _token_from_json(payload)
        if record.expires_at <= self._clock() and not include_expired:
            return None
        return record

    def latest_token_record(self, *, include_expired: bool = False) -> TokenRecord | None:
        data = self._read()
        records = [_token_from_json(payload) for payload in data["tokens"].values()]
        if not include_expired:
            records = [record for record in records if record.expires_at > self._clock()]
        if not records:
            return None
        return max(records, key=lambda record: record.issued_at)

    def find_token_by_access_token(
        self,
        access_token: str,
        *,
        include_expired: bool = False,
    ) -> TokenRecord | None:
        data = self._read()
        for subject, payload in list(data["tokens"].items()):
            record = _token_from_json(payload)
            if record.access_token != access_token:
                continue
            if record.expires_at > self._clock() or include_expired:
                return record
            del data["tokens"][subject]
            self._write(data)
            return None
        return None

    def revoke_token_record(self, subject: str) -> bool:
        data = self._read()
        removed = data["tokens"].pop(subject, None) is not None
        if removed:
            self._write(data)
        return removed

    def purge_expired(self) -> int:
        now = self._clock()
        data = self._read()
        before = len(data["pkce"]) + len(data["tokens"])
        data["pkce"] = {
            state: payload
            for state, payload in data["pkce"].items()
            if _pkce_from_json(payload).expires_at > now
        }
        data["tokens"] = {
            subject: payload
            for subject, payload in data["tokens"].items()
            if _token_from_json(payload).expires_at > now
        }
        after = len(data["pkce"]) + len(data["tokens"])
        if after != before:
            self._write(data)
        return before - after

    def _read(self) -> dict[str, dict[str, Mapping[str, Any]]]:
        if not self.path.exists():
            return {"pkce": {}, "tokens": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise PkceStorageError(f"Corrupt token store: {self.path}") from exc
        if not isinstance(data, dict):
            raise PkceStorageError("Token store root must be a JSON object")
        pkce = data.get("pkce", {})
        tokens = data.get("tokens", {})
        if not isinstance(pkce, dict) or not isinstance(tokens, dict):
            raise PkceStorageError("Token store must contain pkce and tokens objects")
        return {"pkce": pkce, "tokens": tokens}

    def _write(self, data: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f".{self.path.name}.tmp")
        tmp_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, self.path)


def _is_valid_verifier(verifier: str) -> bool:
    return 43 <= len(verifier) <= 128 and all(char in PKCE_ALPHABET for char in verifier)


def _record_to_json(record: PkceRecord | TokenRecord) -> dict[str, Any]:
    return asdict(record)


def _pkce_from_json(payload: Mapping[str, Any]) -> PkceRecord:
    return PkceRecord(
        state=str(payload["state"]),
        code_verifier=str(payload["code_verifier"]),
        code_challenge=str(payload["code_challenge"]),
        code_challenge_method=str(payload["code_challenge_method"]),
        redirect_uri=str(payload["redirect_uri"]),
        scopes=tuple(payload.get("scopes", ())),
        created_at=int(payload["created_at"]),
        expires_at=int(payload["expires_at"]),
    )


def _token_from_json(payload: Mapping[str, Any]) -> TokenRecord:
    refresh_token = payload.get("refresh_token")
    account_id = payload.get("account_id")
    return TokenRecord(
        subject=str(payload["subject"]),
        account_id=None if account_id is None else str(account_id),
        access_token=str(payload["access_token"]),
        refresh_token=None if refresh_token is None else str(refresh_token),
        token_type=str(payload.get("token_type", "Bearer")),
        scopes=tuple(payload.get("scopes", ())),
        issued_at=int(payload["issued_at"]),
        expires_at=int(payload["expires_at"]),
    )
