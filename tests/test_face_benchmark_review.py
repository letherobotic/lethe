from __future__ import annotations

from pathlib import Path

import pytest

from benchmarks.review_faces import _prediction_index, _video_path
from lethe.inventory.digest import path_identifier


def test_video_path_resolves_inside_dataset_root(tmp_path: Path) -> None:
    video = tmp_path / "clips" / "sample.mp4"
    video.parent.mkdir()
    video.write_bytes(b"video")

    assert _video_path(tmp_path, "clips/sample.mp4") == video.resolve()


def test_video_path_rejects_escape_from_dataset_root(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.mp4"
    outside.write_bytes(b"video")
    try:
        with pytest.raises(ValueError, match="escapes"):
            _video_path(tmp_path, "../outside.mp4")
    finally:
        outside.unlink(missing_ok=True)


def test_prediction_index_uses_hashed_video_path_and_frame() -> None:
    salt = "c" * 32
    path_id = path_identifier("clips/sample.mp4", salt)
    box = {"x": 1, "y": 2, "width": 30, "height": 40}
    report = {
        "path_salt": salt,
        "events": [
            {
                "category": "face",
                "path_id": path_id,
                "frame_index": 12,
                "bounding_box": box,
            },
            {
                "category": "ocr",
                "path_id": path_id,
                "frame_index": 12,
                "bounding_box": box,
            },
        ],
    }

    result = _prediction_index(report)

    assert result[(path_id, 12)] == [box]
    assert (path_id, 13) not in result
