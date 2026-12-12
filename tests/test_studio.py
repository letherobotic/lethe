from __future__ import annotations

import json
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
from lethe.studio import StudioError, build_studio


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

def _report(dataset: Path, video: Path, *, signal: str = "face") -> ScanReport:
    salt = "e" * 32
    path_id = path_identifier(video.name, salt)
    event = DetectionEvent(event_id="evt-studio", path_id=path_id, category="face", signals=(signal,),
        frame_index=0, bounding_box=DetectionBoundingBox(x=8, y=8, width=32, height=32),
        frame_width=64, frame_height=48, detector="test", detector_version="1")
    return ScanReport(report_id="studio-test", created_at="2026-01-01T00:00:00Z", lethe_version="0.5.0",
        dataset=ReportDataset(format="video-folder", format_version="1"),
        inventory_sha256=inventory_digest(build_inventory(dataset)), path_salt=salt, file_count=2,
        sampling=SamplingPolicy(), scanners=(ScannerResult(name="test", version="1", status="completed"),),
        videos=(VideoResult(path_id=path_id, readable=True),), events=(event,),
        summary=ScanSummary(overall="findings_detected", complete=True, videos_total=1, videos_readable=1,
            videos_with_face_detections=1, videos_with_audio=0, videos_with_sensitive_metadata=0))

def test_studio_builds_offline_workspace_with_verified_previews(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    report = _report(dataset, video)
    remediation = tmp_path / "remediated"
    create_remediation(dataset, report, remediation)
    output = tmp_path / "studio"
    result = build_studio(dataset, report, output, remediation)
    page = (output / "index.html").read_text(encoding="utf-8")
    assert result["status"] == "CREATED"
    assert result["preview_count"] == 1
    assert (output / "assets").is_dir()
    assert "https://" not in page
    assert "Blurred derivative preview" in page

def test_studio_escapes_untrusted_event_signals(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    report = _report(dataset, video, signal="<script>alert(1)</script>")
    output = tmp_path / "studio"
    build_studio(dataset, report, output)
    page = (output / "index.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;" in page
    assert "<script>alert(1)</script>" not in page

def test_studio_rejects_stale_scan_report(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    report = _report(dataset, video)
    (dataset / "new.txt").write_text("changed")
    with pytest.raises(StudioError, match="does not match"):
        build_studio(dataset, report, tmp_path / "studio")

def test_studio_rejects_output_inside_dataset(tmp_path: Path) -> None:
    dataset, video = _dataset(tmp_path / "dataset")
    with pytest.raises(StudioError, match="outside the source dataset"):
        build_studio(dataset, _report(dataset, video), dataset / "studio")
