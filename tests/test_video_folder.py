import json
from pathlib import Path

import pytest

from lethe.core.errors import DatasetDetectionError, DatasetValidationError
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory


def test_video_folder_is_detected(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text(
        json.dumps({"lethe_format": "video-folder", "version": "0.2"}), encoding="utf-8"
    )
    descriptor = detect_dataset(tmp_path)
    assert descriptor.format == "video-folder"
    assert descriptor.format_version == "0.2"


def test_unrelated_manifest_is_not_guessed(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text(json.dumps({"name": "x"}), encoding="utf-8")
    with pytest.raises(DatasetDetectionError):
        detect_dataset(tmp_path)


def test_malformed_manifest_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(DatasetDetectionError):
        detect_dataset(tmp_path)


def test_explicit_manifest_files_scope_inventory(tmp_path: Path) -> None:
    clips = tmp_path / "v2" / "clips"
    clips.mkdir(parents=True)
    (clips / "selected.mp4").write_bytes(b"selected")
    (clips / "ignored.mp4").write_bytes(b"ignored")
    (tmp_path / ".lab22").mkdir()
    (tmp_path / ".lab22" / "manifest.csv.gz").write_bytes(b"lab22")
    (tmp_path / "manifest.json").write_text(
        json.dumps({
            "lethe_format": "video-folder",
            "version": "0.2",
            "files": ["v2/clips/selected.mp4"],
        }),
        encoding="utf-8",
    )

    descriptor = detect_dataset(tmp_path)
    entries = build_inventory(descriptor.root, hash_files=False)
    assert [entry.path for entry in entries] == [
        "manifest.json",
        "v2/clips/selected.mp4",
    ]


def test_explicit_manifest_rejects_parent_traversal(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text(
        json.dumps({
            "lethe_format": "video-folder",
            "files": ["../outside.mp4"],
        }),
        encoding="utf-8",
    )
    with pytest.raises(DatasetValidationError, match="Unsafe dataset file path"):
        detect_dataset(tmp_path)


def test_explicit_manifest_rejects_missing_file(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text(
        json.dumps({
            "lethe_format": "video-folder",
            "files": ["missing.mp4"],
        }),
        encoding="utf-8",
    )
    with pytest.raises(DatasetValidationError, match="missing or outside root"):
        detect_dataset(tmp_path)
