"""RFC 3161 timestamp creation and offline verification for Dataset Passports."""

import base64
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import certifi
import requests
from cryptography import x509
from pydantic import ValidationError
from rfc3161_client import (
    HashAlgorithm,
    TimestampRequestBuilder,
    VerificationError,
    VerifierBuilder,
    decode_timestamp_response,
)

from lethe.core.errors import PassportError
from lethe.passport.models import DatasetPassport

TIMESTAMP_SCHEMA = "lethe-rfc3161-timestamp-1"


def _load_roots(ca_bundle: Path | None) -> list[x509.Certificate]:
    bundle = ca_bundle or Path(certifi.where())
    try:
        roots = x509.load_pem_x509_certificates(bundle.read_bytes())
    except (OSError, ValueError) as exc:
        raise PassportError(f"Cannot load trusted CA bundle: {bundle}") from exc
    if not roots:
        raise PassportError("Trusted CA bundle contains no PEM certificates")
    return roots


def _verify_response(
    response_der: bytes,
    passport_bytes: bytes,
    nonce: int,
    roots: list[x509.Certificate],
) -> datetime:
    try:
        response = decode_timestamp_response(response_der)
    except (ValueError, TypeError) as exc:
        raise PassportError("Invalid RFC 3161 timestamp response") from exc

    verifier_builder = VerifierBuilder(nonce=nonce)
    for root in roots:
        verifier_builder = verifier_builder.add_root_certificate(root)
    try:
        verifier_builder.build().verify_message(response, passport_bytes)
    except (VerificationError, ValueError, TypeError) as exc:
        raise PassportError(
            "Timestamp verification failed: the token, nonce, passport hash, or TSA trust chain is invalid"
        ) from exc
    return response.tst_info.gen_time


def create_timestamp(
    passport_path: Path,
    output_path: Path,
    tsa_url: str,
    *,
    ca_bundle: Path | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Request a TSA timestamp over the exact passport file bytes and save a verifiable envelope."""
    if not tsa_url.startswith("https://"):
        raise PassportError("TSA URL must use HTTPS")
    if timeout <= 0 or timeout > 120:
        raise PassportError("Timestamp request timeout must be between 0 and 120 seconds")
    passport_bytes = passport_path.read_bytes()
    if not passport_bytes:
        raise PassportError("Passport file is empty")
    try:
        DatasetPassport.model_validate_json(passport_bytes)
    except ValidationError as exc:
        raise PassportError("Input is not a valid Lethe Dataset Passport") from exc
    if output_path.expanduser().resolve() == passport_path.expanduser().resolve():
        raise PassportError("Timestamp evidence output must not overwrite the passport")

    request = (
        TimestampRequestBuilder(data=passport_bytes, hash_algorithm=HashAlgorithm.SHA256)
        .nonce(nonce=True)
        .cert_request(cert_request=True)
        .build()
    )
    try:
        http_response = requests.post(
            tsa_url,
            data=request.as_bytes(),
            headers={
                "Content-Type": "application/timestamp-query",
                "Accept": "application/timestamp-reply",
            },
            timeout=timeout,
        )
        http_response.raise_for_status()
    except requests.RequestException as exc:
        raise PassportError(f"RFC 3161 TSA request failed: {exc}") from exc

    if len(http_response.content) > 1_000_000:
        raise PassportError("TSA response exceeds the 1 MB safety limit")
    roots = _load_roots(ca_bundle)
    gen_time = _verify_response(
        http_response.content, passport_bytes, request.nonce, roots
    )
    envelope = {
        "schema": TIMESTAMP_SCHEMA,
        "tsa_url": tsa_url,
        "passport_sha256": hashlib.sha256(passport_bytes).hexdigest(),
        "request_nonce": str(request.nonce),
        "timestamp_response_der": base64.b64encode(http_response.content).decode("ascii"),
        "gen_time": gen_time.isoformat(),
        "verification": "verified_at_creation",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(envelope, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "status": "TIMESTAMPED",
        "timestamp_file": str(output_path),
        "tsa_url": tsa_url,
        "gen_time": gen_time.isoformat(),
        "passport_sha256": envelope["passport_sha256"],
    }


def verify_timestamp(
    passport_path: Path,
    timestamp_path: Path,
    *,
    ca_bundle: Path | None = None,
) -> dict[str, Any]:
    """Verify the detached RFC 3161 token, TSA chain, nonce and exact passport bytes."""
    try:
        envelope = json.loads(timestamp_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PassportError("Cannot read timestamp evidence JSON") from exc
    if not isinstance(envelope, dict) or envelope.get("schema") != TIMESTAMP_SCHEMA:
        raise PassportError("Unsupported timestamp evidence format")

    passport_bytes = passport_path.read_bytes()
    actual_hash = hashlib.sha256(passport_bytes).hexdigest()
    if envelope.get("passport_sha256") != actual_hash:
        raise PassportError("Timestamp evidence does not bind to these passport bytes")

    try:
        nonce = int(envelope["request_nonce"])
        response_der = base64.b64decode(envelope["timestamp_response_der"], validate=True)
    except (KeyError, TypeError, ValueError) as exc:
        raise PassportError("Timestamp evidence is malformed") from exc
    if nonce < 0 or not response_der:
        raise PassportError("Timestamp evidence is malformed")

    gen_time = _verify_response(
        response_der, passport_bytes, nonce, _load_roots(ca_bundle)
    )
    recorded_time = envelope.get("gen_time")
    if recorded_time != gen_time.isoformat():
        raise PassportError("Recorded timestamp time does not match the signed token")
    return {
        "status": "TIMESTAMP_VALID",
        "tsa_url": envelope.get("tsa_url"),
        "gen_time": gen_time.isoformat(),
        "passport_sha256": actual_hash,
        "message": "RFC 3161 token, TSA certificate chain, nonce and passport bytes are verified.",
    }
