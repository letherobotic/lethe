import json
from pathlib import Path

from typer.testing import CliRunner

from lethe.crypto.signing import generate_keypair
from lethe.passport import create_passport
from lethe.passport_verifier import app


def _dataset(root: Path) -> Path:
    (root / "meta" / "episodes" / "chunk-000").mkdir(parents=True)
    (root / "data" / "chunk-000").mkdir(parents=True)
    (root / "meta" / "info.json").write_text(
        json.dumps({
            "codebase_version": "v3.0",
            "fps": 30,
            "features": {"observation.state": {"dtype": "float32", "shape": [6]}},
        }),
        encoding="utf-8",
    )
    (root / "meta" / "episodes" / "chunk-000" / "file-000.parquet").write_bytes(b"episodes")
    (root / "data" / "chunk-000" / "file-000.parquet").write_bytes(b"frames")
    return root


def _signed_passport(tmp_path: Path) -> tuple[Path, Path, Path]:
    dataset = _dataset(tmp_path / "dataset")
    private_key = tmp_path / "private.pem"
    public_key = tmp_path / "public.pem"
    generate_keypair(private_key, public_key, b"test-passphrase-123")
    passport = create_passport(
        dataset,
        private_key,
        private_key_password=b"test-passphrase-123",
    )
    passport_file = tmp_path / "passport.json"
    passport_file.write_text(passport.model_dump_json(indent=2), encoding="utf-8")
    return passport_file, dataset, public_key


def test_standalone_verifier_accepts_intact_passport(tmp_path: Path) -> None:
    passport, dataset, public_key = _signed_passport(tmp_path)
    result = CliRunner().invoke(
        app,
        ["verify", str(passport), str(dataset), "--pubkey", str(public_key)],
    )
    assert result.exit_code == 0
    report = json.loads(result.stdout)
    assert report["decision"] == "VERIFIED"
    assert report["verification"]["status"] == "INTACT"
    assert report["acceptance"] is None


def test_standalone_verifier_rejects_modified_dataset(tmp_path: Path) -> None:
    passport, dataset, public_key = _signed_passport(tmp_path)
    (dataset / "added.txt").write_text("unexpected file", encoding="utf-8")
    result = CliRunner().invoke(
        app,
        ["verify", str(passport), str(dataset), "--pubkey", str(public_key)],
    )
    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["decision"] == "REJECTED"
    assert report["verification"]["status"] == "MODIFIED"


def test_standalone_verifier_applies_buyer_profile_and_writes_report(tmp_path: Path) -> None:
    passport, dataset, public_key = _signed_passport(tmp_path)
    profile = tmp_path / "buyer-profile.json"
    profile.write_text(
        json.dumps({
            "profile_schema": "lethe-acceptance-profile-1",
            "profile_id": "buyer-test",
            "name": "Buyer test",
            "version": "1",
            "required_checks": ["inspection_complete"],
        }),
        encoding="utf-8",
    )
    output = tmp_path / "out" / "verification.json"
    result = CliRunner().invoke(
        app,
        [
            "verify",
            str(passport),
            str(dataset),
            "--pubkey",
            str(public_key),
            "--profile",
            str(profile),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["decision"] == "REVIEW_REQUIRED"
    assert output.is_file()
    assert json.loads(output.read_text(encoding="utf-8")) == report


def test_standalone_verifier_rejects_untrusted_key(tmp_path: Path) -> None:
    passport, dataset, _ = _signed_passport(tmp_path)
    wrong_private = tmp_path / "wrong-private.pem"
    wrong_public = tmp_path / "wrong-public.pem"
    generate_keypair(wrong_private, wrong_public, b"test-passphrase-123")
    result = CliRunner().invoke(
        app,
        ["verify", str(passport), str(dataset), "--pubkey", str(wrong_public)],
    )
    assert result.exit_code == 1
    assert json.loads(result.stdout)["verification"]["status"] == "KEY_NOT_TRUSTED"
