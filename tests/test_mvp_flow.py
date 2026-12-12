import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

pytest.importorskip("cv2")
pytest.importorskip("av")
pytest.importorskip("skimage")

from lethe.cli import app
from lethe.core.errors import PassportError
from lethe.crypto.signing import generate_keypair
from lethe.demo import create_demo_dataset
from lethe.passport import create_passport, verify_passport
from lethe.scan import run_scan

KEY_PASSWORD = b'test-passphrase-123'

runner = CliRunner()


def _setup(tmp_path: Path):
    dataset = create_demo_dataset(tmp_path / "demo")
    out = tmp_path / "out"
    out.mkdir()
    report_path = out / "report.json"
    report_path.write_text(run_scan(dataset).model_dump_json(indent=2), encoding="utf-8")
    private, public = tmp_path / "keys" / "priv.pem", tmp_path / "keys" / "pub.pem"
    generate_keypair(private, public, KEY_PASSWORD)
    return dataset, out, report_path, private, public


def test_passport_embeds_signed_scan_summary(tmp_path: Path) -> None:
    dataset, out, report_path, private, public = _setup(tmp_path)
    passport = create_passport(dataset, private, report_path=report_path, private_key_password=KEY_PASSWORD)
    assert passport.payload.inspection.summary is not None
    assert passport.payload.inspection.status == (
        "complete" if passport.payload.inspection.summary.complete else "partial"
    )
    assert passport.payload.inspection.summary.videos_with_face_detections == 2
    path = out / "passport.json"
    path.write_text(passport.model_dump_json(indent=2), encoding="utf-8")

    result = verify_passport(path, dataset, public, report_path=report_path)
    assert result["status"] == "INTACT"
    assert result["report_verified"] is True
    assert result["inspection_overall"] == "findings_detected"



def test_policy_evaluation_is_embedded_in_signed_passport(tmp_path: Path) -> None:
    dataset, _out, report_path, private, public = _setup(tmp_path)
    raw = json.loads(report_path.read_text(encoding="utf-8"))
    raw["policy_evaluation"] = {
        "policy_version": 1,
        "policy_name": "ci-gate",
        "policy_sha256": "a" * 64,
        "rules": {"max_faces_per_frame": 0},
        "passed": False,
        "violations": [{"rule": "max_faces_per_frame", "video": "video_1", "observed": 1, "threshold": 0}],
    }
    report_path.write_text(json.dumps(raw), encoding="utf-8")
    passport = create_passport(
        dataset, private, report_path=report_path, private_key_password=KEY_PASSWORD
    )
    assert passport.payload.inspection.policy_evaluation == raw["policy_evaluation"]
    passport_path = tmp_path / "signed-policy-passport.json"
    passport_path.write_text(passport.model_dump_json(indent=2), encoding="utf-8")
    verified = verify_passport(passport_path, dataset, public, report_path=report_path)
    assert verified["status"] == "INTACT"
    assert verified["report_verified"] is True


def test_editing_the_summary_inside_the_passport_breaks_the_signature(tmp_path: Path) -> None:
    dataset, out, report_path, private, public = _setup(tmp_path)
    passport = create_passport(dataset, private, report_path=report_path, private_key_password=KEY_PASSWORD)
    path = out / "passport.json"
    path.write_text(passport.model_dump_json(indent=2), encoding="utf-8")
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["payload"]["inspection"]["summary"]["overall"] = "no_detections_in_sample"
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert verify_passport(path, dataset, public)["status"] == "SIGNATURE_INVALID"


def test_tampered_report_is_detected(tmp_path: Path) -> None:
    dataset, out, report_path, private, public = _setup(tmp_path)
    passport = create_passport(dataset, private, report_path=report_path, private_key_password=KEY_PASSWORD)
    path = out / "passport.json"
    path.write_text(passport.model_dump_json(indent=2), encoding="utf-8")
    report_path.write_text(report_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    result = verify_passport(path, dataset, public, report_path=report_path)
    assert result["status"] == "REPORT_MISMATCH"


def test_stale_report_cannot_be_attached(tmp_path: Path) -> None:
    dataset, _out, report_path, private, _public = _setup(tmp_path)
    (dataset / "extra.txt").write_text("new file", encoding="utf-8")
    with pytest.raises(PassportError, match="re-run"):
        create_passport(dataset, private, report_path=report_path, private_key_password=KEY_PASSWORD)


def test_cli_end_to_end_and_tamper_exit_code(tmp_path: Path) -> None:
    demo = tmp_path / "demo"
    assert runner.invoke(app, ["demo", str(demo)]).exit_code == 0
    dataset, out, keys = demo / "dataset", tmp_path / "out", tmp_path / "keys"
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(
        "version: 1\nname: permissive-ci\nrules:\n"
        "  max_faces_per_frame: 100\n"
        "  fail_on_sensitive_text: false\n"
        "  fail_on_sensitive_metadata: false\n"
        "  fail_on_quality_limited: false\n"
        "  fail_on_incomplete_scan: false\n",
        encoding="utf-8",
    )
    scan = runner.invoke(
        app, ["scan", str(dataset), "-o", str(out / "r.json"), "--markdown", str(out / "r.md"), "--policy", str(policy_file)]
    )
    assert scan.exit_code == 0, scan.output
    report_json = json.loads((out / "r.json").read_text(encoding="utf-8"))
    assert report_json["policy_evaluation"]["passed"] is True
    assert report_json["policy_evaluation"]["policy_sha256"]
    strict_policy = tmp_path / "strict-policy.yaml"
    strict_policy.write_text("version: 1\nname: strict\nrules:\n  max_faces_per_frame: 0\n", encoding="utf-8")
    rejected = runner.invoke(app, ["scan", str(dataset), "--policy", str(strict_policy), "-o", str(out / "rejected.json")])
    assert rejected.exit_code == 4
    assert "Lethe scan report" in (out / "r.md").read_text(encoding="utf-8")
    assert runner.invoke(app, ["scan", str(dataset), "--fail-on-findings",
                               "-o", str(out / "r2.json")]).exit_code == 3
    password_file = tmp_path / "password.txt"
    password_file.write_text("test-passphrase-123", encoding="utf-8")
    assert runner.invoke(app, ["keygen", "-o", str(keys), "--password-file", str(password_file)]).exit_code == 0
    priv, pub = keys / "lethe-ed25519-private.pem", keys / "lethe-ed25519-public.pem"
    create = runner.invoke(app, ["passport", "create", str(dataset), "-k", str(priv),
                                 "-o", str(out / "p.json"), "--report", str(out / "r.json"),
                                 "--claims", str(demo / "claims.json"), "--password-file", str(tmp_path / "password.txt")])
    assert create.exit_code == 0, create.output
    ok = runner.invoke(app, ["verify", str(out / "p.json"), str(dataset), "-k", str(pub),
                             "--report", str(out / "r.json")])
    assert ok.exit_code == 0 and '"INTACT"' in ok.output
    signed_passport = json.loads((out / "p.json").read_text(encoding="utf-8"))
    assert signed_passport["payload"]["inspection"]["policy_evaluation"]["policy_name"] == "permissive-ci"
    with (dataset / "clip_plain.mp4").open("ab") as stream:
        stream.write(b"x")
    bad = runner.invoke(app, ["verify", str(out / "p.json"), str(dataset), "-k", str(pub)])
    assert bad.exit_code == 1 and '"MODIFIED"' in bad.output


def test_scan_outputs_must_be_outside_dataset(tmp_path: Path) -> None:
    demo = tmp_path / "demo"
    runner.invoke(app, ["demo", str(demo)])
    dataset = demo / "dataset"
    result = runner.invoke(app, ["scan", str(dataset), "-o", str(dataset / "report.json")])
    assert result.exit_code == 2
