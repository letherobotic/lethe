"""Opt-in integration test against a downloaded, real LeRobot v3 dataset."""

import os
from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("av")

from lethe.crypto.signing import generate_keypair
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory
from lethe.passport import create_passport, verify_passport
from lethe.scan import SamplingPolicy, run_scan


def test_real_lerobot_v3_dataset_end_to_end(tmp_path: Path) -> None:
    configured = os.environ.get("LETHE_LEROBOT_V3_DATASET")
    if not configured:
        pytest.skip("Set LETHE_LEROBOT_V3_DATASET to a downloaded real LeRobot v3 dataset.")
    dataset = Path(configured).expanduser().resolve(strict=True)

    descriptor = detect_dataset(dataset)
    assert descriptor.format == "lerobot"
    assert descriptor.format_version.startswith("v3.")
    inventory = build_inventory(dataset, hash_files=True)
    assert any(item.path.endswith(".parquet") for item in inventory)
    assert any(item.path.endswith(".mp4") for item in inventory)

    report = run_scan(
        dataset,
        policy=SamplingPolicy(interval_seconds=1, min_frames_per_video=1, max_frames_per_video=3),
    )
    assert report.file_count == len(inventory)
    assert report.dataset_stable is True
    assert report.videos
    assert any(video.readable and video.sampled_frame_indices for video in report.videos)
    tabular_scanner = next(scanner for scanner in report.scanners if scanner.name == "parquet-tabular")
    assert tabular_scanner.status == "completed"
    assert report.tabular_files
    assert any(item.rows_examined > 0 for item in report.tabular_files)
    assert any(finding.category == "motion_or_control_data" for item in report.tabular_files for finding in item.findings)
    face_scanner = next(scanner for scanner in report.scanners if scanner.name == "face-detection")
    assert face_scanner.status in {"completed", "partial"}
    assert "yunet" in face_scanner.version.lower()
    serialized_report = report.model_dump_json()
    assert str(dataset) not in serialized_report
    assert "file-000.mp4" not in serialized_report

    report_path = tmp_path / "real-dataset-report.json"
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    private_key = tmp_path / "private.pem"
    public_key = tmp_path / "public.pem"
    generate_keypair(private_key, public_key, b'test-passphrase-123')

    passport = create_passport(dataset, private_key, report_path=report_path, private_key_password=b'test-passphrase-123')
    passport_path = tmp_path / "passport.json"
    passport_path.write_text(passport.model_dump_json(indent=2), encoding="utf-8")
    verification = verify_passport(passport_path, dataset, public_key, report_path=report_path)
    assert verification["status"] == "INTACT"
    assert verification["report_verified"] is True
