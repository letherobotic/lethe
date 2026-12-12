import json
from pathlib import Path

import pytest

from lethe.core.errors import DatasetDetectionError
from lethe.dataset import detect_dataset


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
