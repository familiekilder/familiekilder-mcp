"""Helpers shared by the provider auth modules, and the contract they follow.

Provider auth modules (``vigilo_auth``, ``skolemelding_auth``, ``ist_oauth``,
``spond_auth``, ``flyt_auth``) are named by the ``auth`` field of their
entry in ``sources.REGISTRY``, loaded on first use and called duck-typed.
A new module provides:

``session_path(root)``, ``client_config_path(root)``
    Paths from ``private_state.credential_path(root, "<source>-....json")``.
    ``auth_cli`` treats an existing session file as "logged in";
    ``auth_lifecycle`` reads ``<source>-session.json`` and the refresh marker
    ``<source>-refresh-blocked.json`` directly.
``configure_client(root, client_file) -> dict``
    Validate provider metadata read through the private-file boundary (owner,
    0600, no symlink), write it with ``atomic_write_private_json`` under
    ``private_source_lock``, refuse to change the auth identity while a session
    exists, and return a summary without secrets.
``load_client_config(root) -> ClientConfig``
    Read and revalidate the stored metadata; raise the module error if missing.
``consent_status(root)`` / ``record_consent(root, *, version, at)``
    Only for unofficial browser OAuth. Both return ``recorded``, ``current``,
    ``version`` and ``recorded_at``; login must refuse until ``current``.
``begin_login(root) -> (authorization_url, transaction)`` and
``login_with_callback(root, transaction, callback_url, *, replace_existing)``,
or ``import_session(root, source, *, replace_existing)``
    Create the first session. Never overwrite one unless ``replace_existing``.
``local_session_for_use(root) -> dict``
    Offline: read and validate the stored session, raise a
    ``SourceLoginRequired`` subclass when login is needed and a
    ``SourceUnavailable`` subclass while a refresh outcome is uncertain. Vigilo
    and Spond add
    ``access_token_for_use(root) -> (token, refreshed)``.
``refresh_session(root, *, at=None) -> dict``
    Rotate under the source lock. Write the refresh marker before a rotating
    request and clear it only after the new session is committed, so a lost
    response blocks reuse of the old grant. Record events via ``auth_lifecycle``.
    ``auth_lifecycle.maintenance`` calls it with ``at=``.
``auth_status(root) -> dict``
    Offline and secret-free; includes ``authenticated``.
``logout(root) -> dict``
    Remove the local session and refresh marker under the source lock, keep
    consent and client config, and return a secret-free summary. The keys
    differ per provider; callers only print them.

``hoopit_auth`` is different: the user pastes a personal access token, so it
has ``connect_token`` and ``token_for_use`` instead of a login and a refresh.

All user-facing errors are Norwegian and come from the module's own error
class. Exceptions from injected transports or validators must not be chained
onto them (``raise ... from None``), since they may carry tokens.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import math
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from .api_transport import ApiHTTPError, ApiRequestNotSent, ApiTransportError
from .private_state import (
    PrivateStateError,
    atomic_write_private_json,
    read_private_json,
    remove_private_file,
)

_T = TypeVar("_T")
_HOSTNAME = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")
OAUTH_FATAL_CLIENT_ERRORS = frozenset(
    {"invalid_client", "unauthorized_client", "invalid_scope", "invalid_request"}
)


def is_plain_text(value: Any, *, maximum: int, allow_space: bool = True) -> bool:
    """A non-empty string within ``maximum`` without control characters."""

    floor = 32 if allow_space else 33
    return (
        isinstance(value, str)
        and bool(value)
        and len(value) <= maximum
        and not any(ord(character) < floor or ord(character) == 127 for character in value)
    )


def normalize_public_host(value: Any, *, strict: bool = True) -> str | None:
    """Return a lower-case public DNS name or global IP, or ``None``.

    ``strict=False`` keeps Vigilo's older, looser rules (it accepts ``*``,
    spaces and ``_``). New modules use the default.
    """

    if not is_plain_text(value, maximum=253):
        return None
    host = value.lower().rstrip(".")
    if "/" in host or ":" in host or host.startswith(".") or (strict and "*" in host):
        return None
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if host == "localhost" or host.endswith(".localhost"):
        return None
    if strict and (".." in host or not _HOSTNAME.fullmatch(host)):
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    return host if address.is_global else None


def read_private_mapping(
    path: Path,
    missing_message: str,
    *,
    max_bytes: int,
    error: type[Exception],
    invalid_message: str,
) -> Mapping[str, Any]:
    try:
        value = read_private_json(path, max_bytes=max_bytes, missing_message=missing_message)
    except PrivateStateError as exc:
        raise error(str(exc)) from None
    if not isinstance(value, Mapping):
        raise error(invalid_message)
    return value


def canonical_sha256(value: Any, *, ensure_ascii: bool = True) -> str:
    """SHA-256 of compact, key-sorted JSON. Stored fingerprints depend on it."""

    encoded = json.dumps(
        value, ensure_ascii=ensure_ascii, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def fingerprint_matches(fingerprint: object, candidates: Iterable[str]) -> bool:
    if not isinstance(fingerprint, str) or not fingerprint.isascii():
        return False
    encoded = fingerprint.encode("ascii")
    return any(
        hmac.compare_digest(encoded, candidate.encode("ascii")) for candidate in candidates
    )


def base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def random_urlsafe(random_bytes: Callable[[int], bytes], error: type[Exception]) -> str:
    """32 random bytes as unpadded base64url, for OAuth state and PKCE."""

    value = random_bytes(32)
    if not isinstance(value, bytes) or len(value) != 32:
        raise error("Sikker tilfeldig generator returnerte ugyldige data")
    return base64url(value)


def has_invalid_percent_encoding(value: str) -> bool:
    hexdigits = frozenset("0123456789abcdefABCDEF")
    return any(
        character == "%"
        and (
            index + 2 >= len(value)
            or value[index + 1] not in hexdigits
            or value[index + 2] not in hexdigits
        )
        for index, character in enumerate(value)
    )


def safe_call(message: str, operation: Callable[[], _T], error: type[Exception]) -> _T:
    """Run an injected operation; any failure becomes ``error(message)``."""

    failed = False
    result: Any = None
    try:
        result = operation()
    except Exception:
        failed = True
    if failed:
        # Raised outside the except suite so an injected exception carrying a
        # token is not kept as ``__context__``.
        raise error(message) from None
    return result


def utc_iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat(timespec="seconds")


def validate_timestamp(at: float | None, message: str, error: type[Exception]) -> float:
    """Validate an optional POSIX timestamp or return the current time."""

    value = time.time() if at is None else at
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise error(message)
    return float(value)


def token_rotated(old_token: object, new_token: object) -> bool:
    """Return True when two refresh tokens differ, using constant-time comparison."""

    return not hmac.compare_digest(
        str(old_token).encode("utf-8"),
        str(new_token).encode("utf-8"),
    )


def clear_refresh_marker(path: Path) -> bool:
    """Remove a refresh marker; return True if cleanup could not finish."""

    try:
        remove_private_file(path)
        return False
    except PrivateStateError:
        return True


def refresh_diagnostic(exc: Exception, stage: str) -> dict[str, Any]:
    """Secret-free failure metadata stored on an in-flight refresh marker."""

    diagnostic: dict[str, Any] = {
        "stage": stage,
        "kind": (
            "http"
            if isinstance(exc, ApiHTTPError)
            else "transport"
            if isinstance(exc, ApiTransportError)
            else "local"
        ),
    }
    if isinstance(exc, ApiHTTPError):
        diagnostic["http_status"] = exc.status_code
    return diagnostic


@dataclass(frozen=True)
class RefreshFailurePolicy:
    """Provider-specific error classes and messages for a rotating refresh."""

    reauth_error: type[Exception]
    uncertain_error: type[Exception]
    fatal_error: type[Exception]
    not_sent_message: str
    fatal_message: str
    invalid_grant_message: str
    uncertain_message: str
    invalid_grant_codes: frozenset[str] = frozenset({"invalid_grant"})


def run_marker_backed_refresh(
    *,
    root: Path | str | None,
    source: str,
    timestamp: float,
    transaction_id: str,
    marker_path: Path,
    session_binding: Mapping[str, Any],
    kept_response_fields: Iterable[str],
    mark_blocked: Callable[..., Any],
    request_refresh: Callable[[], Any],
    commit_response: Callable[[Any], tuple[Mapping[str, Any], bool]],
    persist_session: Callable[[Mapping[str, Any]], None] | None = None,
    extract_oauth_error: Callable[[Exception], str | None],
    policy: RefreshFailurePolicy,
) -> dict[str, Any]:
    """Execute a rotating refresh that stores its raw reply in the refresh marker."""

    from . import auth_lifecycle as lifecycle

    mark_blocked(root, "refresh-in-flight", at=timestamp, transaction_id=transaction_id)
    response_saved = False
    stage = "request"
    try:
        value = request_refresh()
        stage = "persist-response"
        kept = tuple(kept_response_fields)
        atomic_write_private_json(
            marker_path,
            {
                "reason": "refresh-response-received",
                "transaction_id": transaction_id,
                "received_at": timestamp,
                "session_binding": session_binding,
                "response": (
                    {key: value[key] for key in kept if key in value}
                    if isinstance(value, Mapping)
                    else None
                ),
            },
        )
        response_saved = True
        lifecycle.record(root, source, "response_saved", value=value, at=timestamp)
        stage = "validate-response"
        stored, rotated = commit_response(value)
    except Exception as exc:
        if isinstance(exc, policy.reauth_error):
            raise
        if isinstance(exc, ApiRequestNotSent):
            remove_private_file(marker_path)
            raise policy.uncertain_error(policy.not_sent_message) from None
        oauth_error = extract_oauth_error(exc)
        if oauth_error in OAUTH_FATAL_CLIENT_ERRORS:
            mark_blocked(root, "fatal-client-configuration", at=timestamp)
            raise policy.fatal_error(policy.fatal_message) from None
        if oauth_error in policy.invalid_grant_codes:
            mark_blocked(
                root,
                "invalid-grant",
                at=timestamp,
                diagnostic={
                    "stage": "request",
                    "kind": "http",
                    "http_status": getattr(exc, "status_code", 400),
                },
            )
            raise policy.reauth_error(policy.invalid_grant_message) from None
        if not response_saved:
            mark_blocked(
                root,
                "refresh-in-flight",
                at=timestamp,
                transaction_id=transaction_id,
                diagnostic=refresh_diagnostic(exc, stage),
            )
        raise policy.uncertain_error(policy.uncertain_message) from None
    if persist_session is not None:
        persist_session(stored)
    cleanup_pending = clear_refresh_marker(marker_path)
    result: dict[str, Any] = {
        "refreshed": True,
        "refresh_token_rotated": rotated,
        "refresh_marker_cleanup_pending": cleanup_pending,
    }
    expires_at = stored.get("access_expires_at")
    if isinstance(expires_at, (int, float)):
        result["expires_at"] = utc_iso(float(expires_at))
    return result


@dataclass(frozen=True)
class ObtainedRefresh:
    """Result of recovering a saved refresh reply or fetching a fresh one."""

    response: Mapping[str, Any]
    transaction_id: str
    validation_time: float
    client: Any
    verify_remote: bool


def obtain_recoverable_refresh(
    *,
    root: Path | str | None,
    source: str,
    session: Mapping[str, Any],
    saved: Mapping[str, Any] | None,
    old_transaction: str | None,
    requested_at: float,
    at: float | None,
    new_transaction_id: Callable[[], str],
    mark_blocked: Callable[..., Any],
    clear_marker: Callable[[], Any],
    build_transport: Callable[[], Any],
    send_refresh: Callable[[Any], Any],
    extract_oauth_error: Callable[[Exception], str | None],
    policy: RefreshFailurePolicy,
    invalid_mapping_message: str,
) -> ObtainedRefresh:
    """Recover an in-flight saved refresh reply, or send one rotating request."""

    from . import auth_lifecycle as lifecycle

    if saved is not None:
        response = saved["response"]
        validation_time = lifecycle.recovery_validation_time(
            response, saved["received_at"], requested_at
        )
        client = lifecycle.observe_transport(
            root, source, build_transport(), at=validation_time, capture_response=False
        )
        lifecycle.record(root, source, "response_recovered", at=time.time() if at is None else at)
        return ObtainedRefresh(
            response=response,
            transaction_id=str(old_transaction),
            validation_time=validation_time,
            client=client,
            verify_remote=requested_at <= saved["received_at"] + 60,
        )

    transaction_id = new_transaction_id()
    mark_blocked(root, "refresh-in-flight", at=requested_at, transaction_id=transaction_id)
    client = lifecycle.observe_transport(
        root, source, build_transport(), at=requested_at, capture_response=False
    )
    response: Any = None
    rejected_error: str | None = None
    request_failed = False
    try:
        response = send_refresh(client)
    except ApiRequestNotSent:
        clear_marker()
        raise policy.uncertain_error(policy.not_sent_message) from None
    except Exception as exc:
        rejected_error = extract_oauth_error(exc)
        if rejected_error is None:
            request_failed = True

    if rejected_error in OAUTH_FATAL_CLIENT_ERRORS:
        mark_blocked(root, "fatal-client-configuration", at=requested_at)
        raise policy.fatal_error(policy.fatal_message)
    if rejected_error in policy.invalid_grant_codes:
        mark_blocked(root, "invalid-grant", at=requested_at)
        raise policy.reauth_error(policy.invalid_grant_message)
    if rejected_error is not None or request_failed:
        raise policy.uncertain_error(policy.uncertain_message)
    if not isinstance(response, Mapping):
        raise policy.reauth_error(invalid_mapping_message)

    validation_time = time.time() if at is None else float(at)
    lifecycle.save_response(root, source, session, transaction_id, response, at=validation_time)
    return ObtainedRefresh(
        response=response,
        transaction_id=transaction_id,
        validation_time=validation_time,
        client=client,
        verify_remote=True,
    )
