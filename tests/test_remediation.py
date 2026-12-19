from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from lethe.inventory import build_inventory, hash_file, inventory_digest
from lethe.inventory.digest import path_identifier
from lethe.remediation import RemediationError, create_remediation
from lethe.scan.models import (
    DetectionBoundingBox,
    DetectionEvent,
    EventJsonlExport,
    ReportDataset,
    SamplingPolicy,
    ScannerResult,
    ScanReport,
    ScanSummary,
    VideoResult,
)


def _report(source: Path, *, stable: bool = True, truncated: bool = False) -> ScanReport:
    salt = "a" * 32
    path_id = path_identifier(source.name, salt)
    event = DetectionEvent(event_id="evt-1", path_id=path_id, category="face", frame_index=0,
        bounding_box=DetectionBoundingBox(x=10, y=10, width=30, height=30),
        frame_width=64, frame_height=48, detector="test", detector_version="1")
    return ScanReport(report_id="test-report", created_at="2026-01-01T00:00:00Z", lethe_version="0.5.0",
        dataset=ReportDataset(format="video-folder", format_version="1"), inventory_sha256=inventory_digest(build_inventory(source.parent)),
        path_salt=salt, dataset_stable=stable, file_count=1, sampling=SamplingPolicy(),
        scanners=(ScannerResult(name="test", version="1", status="completed"),),
        videos=(VideoResult(path_id=path_id, readable=True),), events=(event,), events_truncated=truncated,
        summary=ScanSummary(overall="findings_detected", complete=True, videos_total=1, videos_readable=1,
            videos_with_face_detections=1, videos_with_audio=0, videos_with_sensitive_metadata=0))

def _write_video(path: Path) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    assert writer.isOpened()
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    frame[10:40, 10:40] = 255
    writer.write(frame)
    writer.release()

def test_remediation_writes_derivative_and_preserves_source(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    before = hash_file(source)
    output = tmp_path / "remediated"
    manifest = create_remediation(dataset, _report(source), output)
    assert hash_file(source) == before
    assert manifest["source_mutation"] is False
    assert len(manifest["artifacts"]) == 1
    artifact = output / manifest["artifacts"][0]["artifact"]
    assert artifact.is_file()
    assert hash_file(artifact) == manifest["artifacts"][0]["output_sha256"]
    persisted = json.loads((output / "remediation-manifest.json").read_text())
    assert persisted["method"] == "sampled_frame_derivatives"

@pytest.mark.parametrize(("stable", "truncated", "message"), [
    (False, False, "changed during scanning"), (True, True, "truncated detection events")])
def test_remediation_refuses_incomplete_evidence(tmp_path: Path, stable: bool, truncated: bool, message: str) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    with pytest.raises(RemediationError, match=message):
        create_remediation(dataset, _report(source, stable=stable, truncated=truncated), tmp_path / "out")

def test_remediation_refuses_output_inside_source_dataset(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    with pytest.raises(RemediationError, match="outside the source dataset"):
        create_remediation(dataset, _report(source), dataset / "out")

def test_remediation_refuses_existing_output_directory(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    output = tmp_path / "out"
    output.mkdir()
    with pytest.raises(RemediationError, match="must not already exist"):
        create_remediation(dataset, _report(source), output)



def test_remediation_accepts_verified_jsonl_when_embedded_events_are_truncated(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    report = _report(source, truncated=True)
    line = report.events[0].model_dump_json() + "\n"
    sidecar = tmp_path / "scan-events.jsonl"
    sidecar.write_text(line, encoding="utf-8")
    report = report.model_copy(update={
        "events_jsonl_export": EventJsonlExport(
            file_name=sidecar.name,
            event_count=1,
            sha256=hashlib.sha256(line.encode("utf-8")).hexdigest(),
        ),
        "events_total_count": 1,
    })

    output = tmp_path / "remediated"
    manifest = create_remediation(dataset, report, output, events_jsonl=sidecar)

    assert manifest["event_source"] == "verified_jsonl"
    assert manifest["event_stream_sha256"] == hashlib.sha256(line.encode("utf-8")).hexdigest()
    assert len(manifest["artifacts"]) == 1
    assert (output / manifest["artifacts"][0]["artifact"]).is_file()


def test_remediation_rejects_jsonl_digest_mismatch(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    source = dataset / "clip.mp4"
    _write_video(source)
    report = _report(source, truncated=True)
    line = report.events[0].model_dump_json() + "\n"
    sidecar = tmp_path / "scan-events.jsonl"
    sidecar.write_text(line, encoding="utf-8")
    report = report.model_copy(update={
        "events_jsonl_export": EventJsonlExport(
            file_name=sidecar.name,
            event_count=1,
            sha256="0" * 64,
        ),
        "events_total_count": 1,
    })

    with pytest.raises(RemediationError, match="digest"):
        create_remediation(dataset, report, tmp_path / "out", events_jsonl=sidecar)
