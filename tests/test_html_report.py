import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

pytest.importorskip("cv2")
pytest.importorskip("av")
pytest.importorskip("skimage")

from lethe.cli import app
from lethe.crypto.signing import canonical_bytes, generate_keypair
from lethe.demo import create_demo_dataset
from lethe.inventory import hash_file
from lethe.passport import create_passport
from lethe.passport.models import DatasetPassport
from lethe.scan import render_html, run_scan
from lethe.scan.html import VERIFY_LIB_JS

runner = CliRunner()
NODE = shutil.which("node")


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("html")
    dataset = create_demo_dataset(root / "demo")
    report = run_scan(dataset)
    report_path = root / "report.json"
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    private, public = root / "k" / "priv.pem", root / "k" / "pub.pem"
    generate_keypair(private, public, b'test-passphrase-123')
    passport = create_passport(dataset, private, report_path=report_path, private_key_password=b'test-passphrase-123')
    passport_path = root / "passport.json"
    passport_path.write_text(passport.model_dump_json(indent=2), encoding="utf-8")
    return {"report": report, "report_path": report_path, "passport": passport,
            "passport_path": passport_path, "public": public, "root": root, "dataset": dataset}


def test_html_is_self_contained_and_never_says_clean(artifacts) -> None:
    page = render_html(artifacts["report"], report_sha256=hash_file(artifacts["report_path"]))
    assert "default-src 'none'" in page
    assert not re.search(r"(?:src|href)\s*=\s*[\"']?https?:", page)
    assert "<script" not in page  # no script without a passport
    assert "Findings detected" in page
    assert "clean bill of health" not in page.replace("not a clean bill of health", "")


def test_html_no_detections_wording(artifacts) -> None:
    report = artifacts["report"].model_copy(
        update={"summary": artifacts["report"].summary.model_copy(
            update={"overall": "no_detections_in_sample"})}
    )
    page = render_html(report)
    assert "not a clean bill of health" in page


def test_passport_json_cannot_break_out_of_script_tag(artifacts) -> None:
    passport = artifacts["passport"]
    page = render_html(artifacts["report"], passport=passport)
    block = page.split('id="passport-data">', 1)[1].split("</script>", 1)[0]
    assert "<" not in block and ">" not in block
    assert json.loads(block)["signature"]["key_id"] == passport.signature.key_id


def test_report_hash_mismatch_is_flagged(artifacts) -> None:
    page = render_html(artifacts["report"], passport=artifacts["passport"], report_sha256="0" * 64)
    assert "does NOT match" in page
    ok = render_html(
        artifacts["report"], passport=artifacts["passport"],
        report_sha256=hash_file(artifacts["report_path"]),
    )
    assert "matches the hash signed" in ok


def _node(script: str) -> str:
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return result.stdout.strip()


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_browser_canonicalization_matches_rfc8785(artifacts) -> None:
    payload = artifacts["passport"].model_dump(mode="json")["payload"]
    script = VERIFY_LIB_JS + f"\nprocess.stdout.write(letheCanonical({json.dumps(payload)}));"
    assert _node(script).encode("utf-8") == canonical_bytes(payload)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_browser_signature_verification(artifacts, tmp_path: Path) -> None:
    passport = artifacts["passport"].model_dump(mode="json")
    pem = artifacts["public"].read_text(encoding="utf-8")
    other_private, other_public = tmp_path / "o1.pem", tmp_path / "o2.pem"
    generate_keypair(other_private, other_public, b'test-passphrase-123')
    tampered = json.loads(json.dumps(passport))
    tampered["payload"]["inspection"]["summary"]["overall"] = "no_detections_in_sample"

    def run(p: dict, key: str) -> str:
        script = (
            VERIFY_LIB_JS
            + f"\nconst r = await letheVerify({json.dumps(p)}, {json.dumps(key)});"
            + "\nprocess.stdout.write(r.code);"
        )
        return _node(script)

    assert run(passport, pem) == "SIGNATURE_VALID"
    assert run(passport, other_public.read_text(encoding="utf-8")) == "KEY_NOT_TRUSTED"
    assert run(tampered, pem) == "SIGNATURE_INVALID"


def test_cli_scan_html_and_report_html(artifacts, tmp_path: Path) -> None:
    out = tmp_path / "out"
    scan = runner.invoke(app, ["scan", str(artifacts["dataset"]), "-o", str(out / "r.json"),
                               "--html", str(out / "r.html"), "--ocr", "off"])
    assert scan.exit_code == 0, scan.output
    assert "Lethe scan report" in (out / "r.html").read_text(encoding="utf-8")
    rendered = runner.invoke(app, ["report", str(artifacts["report_path"]), "--html",
                                   str(out / "p.html"), "--passport", str(artifacts["passport_path"])])
    assert rendered.exit_code == 0, rendered.output
    assert 'id="verify-button"' in (out / "p.html").read_text(encoding="utf-8")
    bad = runner.invoke(app, ["report", str(artifacts["report_path"]), "--passport",
                              str(artifacts["passport_path"])])
    assert bad.exit_code == 2


def test_passport_model_roundtrip_used_by_cli(artifacts) -> None:
    text = artifacts["passport_path"].read_text(encoding="utf-8")
    assert DatasetPassport.model_validate_json(text).signature.key_id
