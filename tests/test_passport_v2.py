from __future__ import annotations

import json
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
from lethe.crypto.signing import generate_keypair
from lethe.inventory import build_inventory, inventory_digest
from lethe.inventory.digest import path_identifier
from lethe.passport import create_passport, verify_passport
from lethe.remediation import create_remediation
from lethe.scan.models import (
    DetectionBoundingBox,
    DetectionEvent,
    ReportDataset,
    SamplingPolicy,
    ScannerResult,
    ScanReport,
    ScanSummary,
    VideoResult,
)


def _dataset(root: Path) -> tuple[Path, Path]:
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({"lethe_format": "video-folder"}))
    video = root / "clip.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    assert writer.isOpened()
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    frame[8:40, 8:40] = 255
    writer.write(frame)
    writer.release()
    return root, video

def _report(dataset: Path, video: Path) -> ScanReport:
    salt = "d" * 32
    path_id = path_identifier(video.name, salt)
    event = DetectionEvent(event_id="evt-passport", path_id=path_id, category="face", frame_index=0,
        bounding_box=DetectionBoundingBox(x=8, y=8, width=32, height=32),
        frame_width=64, frame_height=48, detector="test", detector_version="1")
    return ScanReport(report_id="passport-v2", created_at="2026-01-01T00:00:00Z", lethe_version="0.5.0",
        dataset=ReportDataset(format="video-folder", format_version="1"),
        inventory_sha256=inventory_digest(build_inventory(dataset)), path_salt=salt, file_count=2,
        sampling=SamplingPolicy(), scanners=(ScannerResult(name="test", version="1", status="completed"),),
        videos=(VideoResult(path_id=path_id, readable=True),), events=(event,),
        summary=ScanSummary(overall="findings_detected", complete=True, videos_total=1, videos_readable=1,
            videos_with_face_detections=1, videos_with_audio=0, videos_with_sensitive_metadata=0))

def test_passport_v2_binds_verified_remediation(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    remediation_dir = tmp_path / "remediated"
    create_remediation(dataset, _report(dataset, video), remediation_dir)
    private_key, public_key = tmp_path / "private.pem", tmp_path / "public.pem"
    generate_keypair(private_key, public_key, b"passport-v2-test-passphrase")
    passport = create_passport(dataset, private_key, private_key_password=b"passport-v2-test-passphrase",
        remediation_output_dir=remediation_dir)
    assert passport.payload.schema_version == "1.0.0"
    assert passport.payload.remediation is not None
    assert passport.payload.remediation.verification_status == "verified"
    passport_path = tmp_path / "passport.json"
    passport_path.write_text(passport.model_dump_json(), encoding="utf-8")
    result = verify_passport(passport_path, dataset, public_key, remediation_output_dir=remediation_dir)
    assert result["status"] == "INTACT"
    assert result["remediation_verified"] is True

def test_passport_v2_detects_remediation_tampering(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    remediation_dir = tmp_path / "remediated"
    create_remediation(dataset, _report(dataset, video), remediation_dir)
    private_key, public_key = tmp_path / "private.pem", tmp_path / "public.pem"
    generate_keypair(private_key, public_key, b"passport-v2-test-passphrase")
    passport = create_passport(dataset, private_key, private_key_password=b"passport-v2-test-passphrase",
        remediation_output_dir=remediation_dir)
    passport_path = tmp_path / "passport.json"
    passport_path.write_text(passport.model_dump_json(), encoding="utf-8")
    artifact = next((remediation_dir / "frames").rglob("*.png"))
    artifact.write_bytes(b"tampered")
    assert verify_passport(passport_path, dataset, public_key,
        remediation_output_dir=remediation_dir)["status"] == "REMEDIATION_MISMATCH"

def test_passport_v2_requires_bound_remediation_directory(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    remediation_dir = tmp_path / "remediated"
    create_remediation(dataset, _report(dataset, video), remediation_dir)
    private_key, public_key = tmp_path / "private.pem", tmp_path / "public.pem"
    generate_keypair(private_key, public_key, b"passport-v2-test-passphrase")
    passport = create_passport(dataset, private_key, private_key_password=b"passport-v2-test-passphrase",
        remediation_output_dir=remediation_dir)
    passport_path = tmp_path / "passport.json"
    passport_path.write_text(passport.model_dump_json(), encoding="utf-8")
    assert verify_passport(passport_path, dataset, public_key)["status"] == "REMEDIATION_MISMATCH"
