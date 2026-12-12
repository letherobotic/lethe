import base64
import hashlib
import json
from pathlib import Path

import pytest

from lethe.core.errors import PassportError
from lethe.passport.timestamping import TIMESTAMP_SCHEMA, verify_timestamp


def test_timestamp_evidence_rejects_wrong_passport_bytes(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    passport.write_bytes(b'{"payload":"original"}')
    evidence = tmp_path / "passport.tsr.json"
    evidence.write_text(json.dumps({
        "schema": TIMESTAMP_SCHEMA,
        "passport_sha256": hashlib.sha256(b"different passport").hexdigest(),
        "request_nonce": "123",
        "timestamp_response_der": base64.b64encode(b"not-a-token").decode(),
    }), encoding="utf-8")

    with pytest.raises(PassportError, match="does not bind"):
        verify_timestamp(passport, evidence)


def test_timestamp_evidence_rejects_unknown_schema(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    passport.write_bytes(b"passport")
    evidence = tmp_path / "timestamp.json"
    evidence.write_text('{"schema":"unknown"}', encoding="utf-8")

    with pytest.raises(PassportError, match="Unsupported"):
        verify_timestamp(passport, evidence)


def test_timestamp_evidence_rejects_malformed_nonce(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    passport.write_bytes(b"passport")
    evidence = tmp_path / "timestamp.json"
    evidence.write_text(json.dumps({
        "schema": TIMESTAMP_SCHEMA,
        "passport_sha256": hashlib.sha256(b"passport").hexdigest(),
        "request_nonce": "not-an-integer",
        "timestamp_response_der": base64.b64encode(b"der").decode(),
    }), encoding="utf-8")

    with pytest.raises(PassportError, match="malformed"):
        verify_timestamp(passport, evidence)


def test_verify_response_checks_exact_bytes_and_nonce(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from lethe.passport import timestamping

    gen_time = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    response = SimpleNamespace(tst_info=SimpleNamespace(gen_time=gen_time))
    calls: dict[str, object] = {}

    class FakeVerifier:
        def verify_message(self, parsed: object, message: bytes) -> bool:
            assert parsed is response
            assert message == b"exact passport bytes"
            calls["message_verified"] = True
            return True

    class FakeBuilder:
        def __init__(self, nonce: int) -> None:
            calls["nonce"] = nonce

        def add_root_certificate(self, root: object) -> "FakeBuilder":
            calls["root"] = root
            return self

        def build(self) -> FakeVerifier:
            return FakeVerifier()

    monkeypatch.setattr(timestamping, "decode_timestamp_response", lambda raw: response)
    monkeypatch.setattr(timestamping, "VerifierBuilder", FakeBuilder)

    assert timestamping._verify_response(
        b"der response", b"exact passport bytes", 42, [object()]
    ) == gen_time
    assert calls["nonce"] == 42
    assert calls["message_verified"] is True


def test_timestamp_creation_requires_https_before_network(tmp_path: Path) -> None:
    from lethe.passport.timestamping import create_timestamp

    with pytest.raises(PassportError, match="HTTPS"):
        create_timestamp(
            tmp_path / "does-not-need-to-exist.json",
            tmp_path / "timestamp.json",
            "http://tsa.example/rfc3161",
        )
