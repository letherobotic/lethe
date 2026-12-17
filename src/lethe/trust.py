"""Offline, root-signed provider trust registry for Dataset Passports.

The registry is an independently distributed trust statement. Its root public
key must be pinned by the verifier through a channel outside the Passport.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from lethe.core.errors import PassportError
from lethe.crypto.signing import (
    load_private_key,
    load_public_key,
    public_key_id,
    sign_payload,
    verify_payload,
)

REGISTRY_SCHEMA = "lethe-provider-trust-registry-1"


def _parse_time(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(UTC)


def _validate_payload(payload: object) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema") != REGISTRY_SCHEMA:
        raise ValueError(f"Registry payload schema must be {REGISTRY_SCHEMA!r}")
    registry_id = payload.get("registry_id")
    if not isinstance(registry_id, str) or not registry_id.strip():
        raise ValueError("registry_id must be a non-empty string")
    issued_at = _parse_time(payload.get("issued_at"), "issued_at")
    expires_at = _parse_time(payload.get("expires_at"), "expires_at")
    if expires_at <= issued_at:
        raise ValueError("expires_at must be later than issued_at")

    providers = payload.get("providers")
    if not isinstance(providers, list) or not providers:
        raise ValueError("providers must be a non-empty list")

    provider_ids: set[str] = set()
    key_ids: set[str] = set()
    for provider in providers:
        if not isinstance(provider, dict):
            raise ValueError("Each provider must be an object")
        provider_id = provider.get("provider_id")
        display_name = provider.get("display_name")
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise ValueError("provider_id must be a non-empty stable identifier")
        if provider_id in provider_ids:
            raise ValueError(f"Duplicate provider_id: {provider_id}")
        provider_ids.add(provider_id)
        if not isinstance(display_name, str) or not display_name.strip():
            raise ValueError("display_name must be a non-empty string")
        keys = provider.get("keys")
        if not isinstance(keys, list) or not keys:
            raise ValueError(f"Provider {provider_id!r} must contain at least one key")
        for key in keys:
            if not isinstance(key, dict):
                raise ValueError("Each provider key must be an object")
            key_id = key.get("key_id")
            pem = key.get("public_key_pem")
            status = key.get("status")
            if not isinstance(key_id, str) or len(key_id) != 64:
                raise ValueError("key_id must be a SHA-256 hex digest")
            if any(char not in "0123456789abcdef" for char in key_id):
                raise ValueError("key_id must be lowercase hexadecimal")
            if key_id in key_ids:
                raise ValueError(f"Duplicate signing key: {key_id}")
            key_ids.add(key_id)
            if not isinstance(pem, str) or not pem.strip():
                raise ValueError("public_key_pem must contain an Ed25519 public key")
            try:
                public_key = serialization.load_pem_public_key(pem.encode("utf-8"))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Invalid public key PEM for {key_id}") from exc
            if not isinstance(public_key, Ed25519PublicKey):
                raise ValueError(f"Public key {key_id} must be Ed25519")
            if public_key_id(public_key) != key_id:
                raise ValueError(f"Public key fingerprint does not match key_id {key_id}")
            if status not in {"active", "revoked"}:
                raise ValueError("key status must be 'active' or 'revoked'")
            not_before = _parse_time(key.get("not_before"), f"{key_id}.not_before")
            not_after = _parse_time(key.get("not_after"), f"{key_id}.not_after")
            if not_after <= not_before:
                raise ValueError(f"Invalid validity interval for key {key_id}")
            revoked_at = key.get("revoked_at")
            if status == "revoked":
                _parse_time(revoked_at, f"{key_id}.revoked_at")
            elif revoked_at is not None:
                raise ValueError(f"Active key {key_id} must not have revoked_at")
    return payload


def create_registry(
    payload: dict[str, Any],
    root_private_key_path: Path,
    *,
    root_private_key_password: bytes | None = None,
) -> dict[str, Any]:
    """Validate and sign a provider registry with an offline Ed25519 root key."""
    validated = _validate_payload(payload)
    root_key = load_private_key(root_private_key_path, password=root_private_key_password)
    return {
        "payload": validated,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": public_key_id(root_key.public_key()),
            "value": sign_payload(validated, root_key),
        },
    }


def verify_registry(
    registry: object,
    root_public_key_path: Path,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify registry structure, root signature and registry validity interval."""
    if not isinstance(registry, dict) or not isinstance(registry.get("payload"), dict):
        return {"status": "REGISTRY_INVALID", "message": "Registry envelope must contain a payload object."}
    signature = registry.get("signature")
    if not isinstance(signature, dict) or signature.get("algorithm") != "Ed25519":
        return {"status": "REGISTRY_INVALID", "message": "Registry must contain an Ed25519 signature."}
    try:
        payload = _validate_payload(registry["payload"])
        root_key = load_public_key(root_public_key_path)
    except (PassportError, OSError, ValueError, TypeError) as exc:
        return {"status": "REGISTRY_INVALID", "message": str(exc)}
    expected_root_id = public_key_id(root_key)
    if signature.get("key_id") != expected_root_id:
        return {"status": "REGISTRY_ROOT_NOT_TRUSTED", "message": "Pinned root key does not match registry signer."}
    if not isinstance(signature.get("value"), str) or not verify_payload(
        payload, signature["value"], root_key
    ):
        return {"status": "REGISTRY_SIGNATURE_INVALID", "message": "Registry root signature is invalid."}
    try:
        current = (now or datetime.now(UTC)).astimezone(UTC)
        issued_at = _parse_time(payload["issued_at"], "issued_at")
        expires_at = _parse_time(payload["expires_at"], "expires_at")
    except (ValueError, TypeError) as exc:
        return {"status": "REGISTRY_INVALID", "message": str(exc)}
    if current < issued_at:
        return {"status": "REGISTRY_NOT_YET_VALID", "message": "Registry validity period has not started."}
    if current >= expires_at:
        return {"status": "REGISTRY_EXPIRED", "message": "Registry has expired and must be refreshed."}
    return {
        "status": "REGISTRY_VALID",
        "registry_id": payload["registry_id"],
        "issued_at": payload["issued_at"],
        "expires_at": payload["expires_at"],
        "provider_count": len(payload["providers"]),
    }


def verify_passport_identity(
    passport: object,
    registry: object,
    root_public_key_path: Path,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bind a Passport provider_id and signer key to a root-trusted registry entry.

    This establishes only that the registry's root authority vouched for the
    provider/key association. The verifier must independently trust that root
    authority and its provider-enrolment process.
    """
    registry_result = verify_registry(registry, root_public_key_path, now=now)
    if registry_result["status"] != "REGISTRY_VALID":
        return {"status": registry_result["status"], "message": registry_result["message"]}
    if not isinstance(passport, dict):
        return {"status": "IDENTITY_UNVERIFIED", "message": "Passport must be an object."}
    payload = passport.get("payload")
    signature = passport.get("signature")
    if not isinstance(payload, dict) or not isinstance(signature, dict):
        return {"status": "IDENTITY_UNVERIFIED", "message": "Passport payload or signature is missing."}
    provider_id = payload.get("provider_id")
    signer_key_id = signature.get("key_id")
    if not isinstance(provider_id, str) or not provider_id:
        return {"status": "PROVIDER_ID_MISSING", "message": "Passport does not declare a stable provider_id."}
    if not isinstance(signer_key_id, str):
        return {"status": "IDENTITY_UNVERIFIED", "message": "Passport signer key_id is missing."}

    registry_payload = registry["payload"]
    provider = next(
        (item for item in registry_payload["providers"] if item["provider_id"] == provider_id),
        None,
    )
    if provider is None:
        return {"status": "PROVIDER_NOT_TRUSTED", "message": "Provider is not present in the trusted registry."}
    key = next((item for item in provider["keys"] if item["key_id"] == signer_key_id), None)
    if key is None:
        return {"status": "SIGNING_KEY_NOT_TRUSTED", "message": "Provider has not registered this signing key."}
    current = (now or datetime.now(UTC)).astimezone(UTC)
    if key["status"] == "revoked":
        return {
            "status": "SIGNING_KEY_REVOKED",
            "message": "The provider signing key is revoked.",
            "revoked_at": key["revoked_at"],
        }
    if current < _parse_time(key["not_before"], "not_before"):
        return {"status": "SIGNING_KEY_NOT_YET_VALID", "message": "Provider signing key is not yet valid."}
    if current >= _parse_time(key["not_after"], "not_after"):
        return {"status": "SIGNING_KEY_EXPIRED", "message": "Provider signing key has expired."}
    return {
        "status": "TRUSTED",
        "provider_id": provider_id,
        "provider_name": provider["display_name"],
        "signer_key_id": signer_key_id,
        "registry_id": registry_payload["registry_id"],
        "message": "The root-trusted registry binds this provider identity to the Passport signing key.",
    }
