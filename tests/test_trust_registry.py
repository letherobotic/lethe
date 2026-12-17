import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from typer.testing import CliRunner

from lethe.crypto.signing import generate_keypair, load_public_key, public_key_id
from lethe.passport import create_passport, verify_passport
from lethe.passport_verifier import app as passport_verifier_app
from lethe.trust import (
    REGISTRY_SCHEMA,
    create_registry,
    verify_passport_identity,
    verify_registry,
)
from lethe.trust_cli import app as trust_cli_app


def _keypair(root: Path, name: str) -> tuple[Path, Path]:
    private = root / f"{name}-private.pem"
    public = root / f"{name}-public.pem"
    generate_keypair(private, public, b"test-trust-passphrase")
    return private, public


def _payload(public_key_path: Path, *, key_status: str = "active") -> dict:
    public_key = load_public_key(public_key_path)
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    now = datetime.now(UTC)
    return {
        "schema": REGISTRY_SCHEMA,
        "registry_id": "registry-test-001",
        "issued_at": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(days=30)).isoformat(),
        "providers": [{
            "provider_id": "urn:lethe:provider:example",
            "display_name": "Example Robotics Data",
            "keys": [{
                "key_id": public_key_id(public_key),
                "public_key_pem": public_pem,
                "status": key_status,
                "not_before": (now - timedelta(days=1)).isoformat(),
                "not_after": (now + timedelta(days=10)).isoformat(),
                "revoked_at": now.isoformat() if key_status == "revoked" else None,
            }],
        }],
    }


def _signed_registry(tmp_path: Path, *, key_status: str = "active") -> tuple[dict, Path, str]:
    root_private, root_public = _keypair(tmp_path, "root")
    _, provider_public = _keypair(tmp_path, "provider")
    payload = _payload(provider_public, key_status=key_status)
    registry = create_registry(payload, root_private, root_private_key_password=b"test-trust-passphrase")
    return registry, root_public, payload["providers"][0]["keys"][0]["key_id"]


def test_root_signed_registry_trusts_registered_provider_key(tmp_path: Path) -> None:
    registry, root_public, key_id = _signed_registry(tmp_path)
    passport = {
        "payload": {"provider_id": "urn:lethe:provider:example"},
        "signature": {"key_id": key_id},
    }

    assert verify_registry(registry, root_public)["status"] == "REGISTRY_VALID"
    result = verify_passport_identity(passport, registry, root_public)
    assert result["status"] == "TRUSTED"
    assert result["provider_name"] == "Example Robotics Data"


def test_revoked_provider_key_is_rejected(tmp_path: Path) -> None:
    registry, root_public, key_id = _signed_registry(tmp_path, key_status="revoked")
    passport = {
        "payload": {"provider_id": "urn:lethe:provider:example"},
        "signature": {"key_id": key_id},
    }

    assert verify_passport_identity(passport, registry, root_public)["status"] == "SIGNING_KEY_REVOKED"


def test_unknown_provider_and_unknown_key_are_not_trusted(tmp_path: Path) -> None:
    registry, root_public, key_id = _signed_registry(tmp_path)
    unknown_provider = {
        "payload": {"provider_id": "urn:lethe:provider:unknown"},
        "signature": {"key_id": key_id},
    }
    unknown_key = {
        "payload": {"provider_id": "urn:lethe:provider:example"},
        "signature": {"key_id": "0" * 64},
    }

    assert verify_passport_identity(unknown_provider, registry, root_public)["status"] == "PROVIDER_NOT_TRUSTED"
    assert verify_passport_identity(unknown_key, registry, root_public)["status"] == "SIGNING_KEY_NOT_TRUSTED"


def test_registry_signature_tampering_is_rejected(tmp_path: Path) -> None:
    registry, root_public, _ = _signed_registry(tmp_path)
    registry["payload"]["providers"][0]["display_name"] = "Impersonated Provider"

    assert verify_registry(registry, root_public)["status"] == "REGISTRY_SIGNATURE_INVALID"


def test_registry_expiry_is_enforced(tmp_path: Path) -> None:
    registry, root_public, _ = _signed_registry(tmp_path)
    now = datetime.now(UTC)
    registry["payload"]["issued_at"] = (now - timedelta(days=2)).isoformat()
    registry["payload"]["expires_at"] = (now - timedelta(days=1)).isoformat()

    # Re-signing is intentionally required after changing any registry payload field.
    root_private = tmp_path / "root-private.pem"
    registry = create_registry(
        registry["payload"],
        root_private,
        root_private_key_password=b"test-trust-passphrase",
    )
    result = verify_registry(registry, root_public, now=now)
    assert result["status"] == "REGISTRY_EXPIRED"


def test_provider_identity_requires_a_stable_provider_id(tmp_path: Path) -> None:
    registry, root_public, key_id = _signed_registry(tmp_path)
    passport = {"payload": {}, "signature": {"key_id": key_id}}

    assert verify_passport_identity(passport, registry, root_public)["status"] == "PROVIDER_ID_MISSING"


def test_registry_rejects_duplicate_provider_ids(tmp_path: Path) -> None:
    root_private, _ = _keypair(tmp_path, "root")
    _, provider_public = _keypair(tmp_path, "provider")
    payload = _payload(provider_public)
    payload["providers"].append(payload["providers"][0].copy())

    try:
        create_registry(payload, root_private, root_private_key_password=b"test-trust-passphrase")
    except ValueError as exc:
        assert "Duplicate provider_id" in str(exc)
    else:
        raise AssertionError("Duplicate provider IDs must be rejected")


def test_provider_id_is_signed_and_verifiable_end_to_end(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    (dataset / "meta" / "episodes" / "chunk-000").mkdir(parents=True)
    (dataset / "data" / "chunk-000").mkdir(parents=True)
    (dataset / "meta" / "info.json").write_text(json.dumps({
        "codebase_version": "v3.0",
        "fps": 30,
        "features": {"observation.state": {"dtype": "float32", "shape": [6]}},
    }), encoding="utf-8")
    (dataset / "meta" / "episodes" / "chunk-000" / "file-000.parquet").write_bytes(b"episodes")
    (dataset / "data" / "chunk-000" / "file-000.parquet").write_bytes(b"frames")

    provider_private, provider_public = _keypair(tmp_path, "provider")
    root_private, root_public = _keypair(tmp_path, "root")
    claims = tmp_path / "claims.json"
    claims.write_text(json.dumps({
        "provider_id": "urn:lethe:provider:example",
        "provenance": {"provider": "Example Robotics Data"},
    }), encoding="utf-8")

    passport = create_passport(
        dataset,
        provider_private,
        claims_path=claims,
        private_key_password=b"test-trust-passphrase",
    )
    passport_file = tmp_path / "passport.json"
    passport_file.write_text(passport.model_dump_json(), encoding="utf-8")

    registry = create_registry(
        _payload(provider_public),
        root_private,
        root_private_key_password=b"test-trust-passphrase",
    )
    verification = verify_passport(passport_file, dataset, provider_public)
    assert verification["status"] == "INTACT"
    identity = verify_passport_identity(
        json.loads(passport_file.read_text(encoding="utf-8")),
        registry,
        root_public,
    )
    assert identity["status"] == "TRUSTED"
    assert identity["provider_id"] == "urn:lethe:provider:example"

    registry_file = tmp_path / "registry.json"
    registry_file.write_text(json.dumps(registry), encoding="utf-8")
    runner = CliRunner()
    verified = runner.invoke(passport_verifier_app, [
        "verify", str(passport_file), str(dataset),
        "--pubkey", str(provider_public),
        "--trust-registry", str(registry_file),
        "--registry-root", str(root_public),
    ])
    assert verified.exit_code == 0, verified.output
    assert json.loads(verified.output)["trust"]["status"] == "TRUSTED"

    revoked_registry = create_registry(
        _payload(provider_public, key_status="revoked"),
        root_private,
        root_private_key_password=b"test-trust-passphrase",
    )
    revoked_file = tmp_path / "revoked-registry.json"
    revoked_file.write_text(json.dumps(revoked_registry), encoding="utf-8")
    rejected = runner.invoke(passport_verifier_app, [
        "verify", str(passport_file), str(dataset),
        "--pubkey", str(provider_public),
        "--trust-registry", str(revoked_file),
        "--registry-root", str(root_public),
    ])
    assert rejected.exit_code == 1
    assert json.loads(rejected.output)["trust"]["status"] == "SIGNING_KEY_REVOKED"


def test_trust_registry_cli_sign_and_verify(tmp_path: Path) -> None:
    root_private, root_public = _keypair(tmp_path, "root")
    _, provider_public = _keypair(tmp_path, "provider")
    payload_file = tmp_path / "registry-payload.json"
    payload_file.write_text(json.dumps(_payload(provider_public)), encoding="utf-8")
    password_file = tmp_path / "root-password.txt"
    password_file.write_text("test-trust-passphrase", encoding="utf-8")
    registry_file = tmp_path / "registry.json"
    runner = CliRunner()

    signed = runner.invoke(trust_cli_app, [
        "sign", str(payload_file),
        "--root-private-key", str(root_private),
        "--password-file", str(password_file),
        "--output", str(registry_file),
    ])
    assert signed.exit_code == 0, signed.output
    checked = runner.invoke(trust_cli_app, [
        "verify", str(registry_file),
        "--root-public-key", str(root_public),
    ])
    assert checked.exit_code == 0, checked.output
    assert json.loads(checked.output)["status"] == "REGISTRY_VALID"
