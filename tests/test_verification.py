from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from lethe.inventory import build_inventory, inventory_digest
from lethe.inventory.digest import path_identifier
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
from lethe.verification import DIGEST_NAME, MANIFEST_NAME, verify_remediation


def _write_video(path: Path) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    assert writer.isOpened()
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    frame[8:40, 8:40] = 255
    writer.write(frame)
    writer.release()

def _report(source: Path) -> ScanReport:
    salt = "c" * 32
    path_id = path_identifier(source.name, salt)
    event = DetectionEvent(event_id="evt-verify", path_id=path_id, category="face", frame_index=0,
        bounding_box=DetectionBoundingBox(x=8, y=8, width=32, height=32),
        frame_width=64, frame_height=48, detector="test", detector_version="1")
    return ScanReport(report_id="verify-report", created_at="2026-01-01T00:00:00Z", lethe_version="0.5.0",
        dataset=ReportDataset(format="video-folder", format_version="1"),
        inventory_sha256=inventory_digest(build_inventory(source.parent)), path_salt=salt,
        file_count=1, sampling=SamplingPolicy(),
        scanners=(ScannerResult(name="test", version="1", status="completed"),),
        videos=(VideoResult(path_id=path_id, readable=True),), events=(event,),
        summary=ScanSummary(overall="findings_detected", complete=True, videos_total=1, videos_readable=1,
            videos_with_face_detections=1, videos_with_audio=0, videos_with_sensitive_metadata=0))

def _make_output(tmp_path: Path) -> tuple[Path, Path]:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    output = tmp_path / "output"
    create_remediation(dataset, _report(source), output)
    return dataset, output

def test_verification_accepts_unchanged_sources_and_derivatives(tmp_path: Path) -> None:
    dataset, output = _make_output(tmp_path)
    result = verify_remediation(dataset, output)
    assert result["status"] == "VERIFIED"
    assert result["artifacts_verified"] == 1

def test_verification_detects_modified_derivative(tmp_path: Path) -> None:
    dataset, output = _make_output(tmp_path)
    artifact = next((output / "frames").rglob("*.png"))
    artifact.write_bytes(b"tampered")
    assert verify_remediation(dataset, output)["status"] == "ARTIFACT_MISMATCH"

def test_verification_detects_modified_source(tmp_path: Path) -> None:
    dataset, output = _make_output(tmp_path)
    (dataset / "new.txt").write_text("changed")
    assert verify_remediation(dataset, output)["status"] == "SOURCE_MISMATCH"

def test_verification_detects_manifest_tampering(tmp_path: Path) -> None:
    dataset, output = _make_output(tmp_path)
    manifest = output / MANIFEST_NAME
    manifest.write_text(manifest.read_text() + " ")
    assert verify_remediation(dataset, output)["status"] == "MANIFEST_MISMATCH"

def test_verification_requires_digest_sidecar(tmp_path: Path) -> None:
    dataset, output = _make_output(tmp_path)
    (output / DIGEST_NAME).unlink()
    assert verify_remediation(dataset, output)["status"] == "MANIFEST_INVALID"
