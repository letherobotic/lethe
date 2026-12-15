import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from lethe.cli import app
from lethe.core.errors import DatasetDetectionError, DatasetValidationError, UnsafeDatasetError
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory


def make_lerobot_dataset(root: Path) -> Path:
    (root / "meta" / "episodes" / "chunk-000").mkdir(parents=True)
    (root / "data" / "chunk-000").mkdir(parents=True)
    info = {
        "codebase_version": "v3.0", "fps": 30, "robot_type": "so100_follower",
        "features": {
            "observation.state": {"dtype": "float32", "shape": [6]},
            "observation.images.front": {"dtype": "video", "shape": [3, 480, 640]},
        },
    }
    (root / "meta" / "info.json").write_text(json.dumps(info), encoding="utf-8")
    (root / "meta" / "episodes" / "chunk-000" / "file-000.parquet").write_bytes(b"episodes")
    (root / "data" / "chunk-000" / "file-000.parquet").write_bytes(b"frames")
    video_dir = root / "videos" / "observation.images.front" / "chunk-000"
    video_dir.mkdir(parents=True)
    (video_dir / "file-000.mp4").write_bytes(b"video")
    return root


def test_detect_lerobot_v3_reads_metadata(tmp_path: Path) -> None:
    descriptor = detect_dataset(make_lerobot_dataset(tmp_path / "dataset"))
    assert descriptor.format == "lerobot"
    assert descriptor.format_version == "v3.0"
    assert descriptor.fps == 30.0
    assert descriptor.robot_type == "so100_follower"
    assert descriptor.features == ("observation.images.front", "observation.state")


def test_rejects_missing_dataset(tmp_path: Path) -> None:
    with pytest.raises(DatasetDetectionError):
        detect_dataset(tmp_path / "missing")


def test_rejects_v2_metadata(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    (root / "meta").mkdir(parents=True)
    (root / "meta" / "info.json").write_text(json.dumps({"codebase_version": "v2.1"}))
    with pytest.raises(DatasetValidationError, match="Expected LeRobot v3"):
        detect_dataset(root)


def test_rejects_invalid_info_json(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    (root / "meta").mkdir(parents=True)
    (root / "meta" / "info.json").write_text("{invalid")
    with pytest.raises(DatasetValidationError, match="Cannot read"):
        detect_dataset(root)


def test_inventory_is_sorted_and_hashes_files(tmp_path: Path) -> None:
    entries = build_inventory(make_lerobot_dataset(tmp_path / "dataset"))
    paths = [entry.path for entry in entries]
    assert paths == sorted(paths)
    assert all(entry.sha256 and len(entry.sha256) == 64 for entry in entries)


def test_inventory_can_skip_hashing(tmp_path: Path) -> None:
    entries = build_inventory(make_lerobot_dataset(tmp_path / "dataset"), hash_files=False)
    assert entries
    assert all(entry.sha256 is None for entry in entries)


def test_inventory_rejects_symlinks(tmp_path: Path) -> None:
    root = make_lerobot_dataset(tmp_path / "dataset")
    target = tmp_path / "outside.txt"
    target.write_text("outside")
    link = root / "escape.txt"
    try:
        link.symlink_to(target)
    except OSError as exc:
        # Windows may deny symlink creation when the process lacks the
        # required privilege or Developer Mode is disabled. In that case
        # the security assertion cannot run on this host.
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink creation requires the SeCreateSymbolicLinkPrivilege")
        raise
    with pytest.raises(UnsafeDatasetError, match="Symlinks are not allowed"):
        build_inventory(root)


def test_cli_inspect_outputs_json(tmp_path: Path) -> None:
    root = make_lerobot_dataset(tmp_path / "dataset")
    result = CliRunner().invoke(app, ["inspect", str(root)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["format_version"] == "v3.0"


def test_cli_inventory_outputs_hashes(tmp_path: Path) -> None:
    root = make_lerobot_dataset(tmp_path / "dataset")
    result = CliRunner().invoke(app, ["inventory", str(root)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["file_count"] >= 3
    assert all(item["sha256"] for item in payload["files"])


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("features", [], "features.*object"),
        ("fps", "not-a-number", "fps.*numeric"),
        ("fps", 0, "fps.*greater than zero"),
    ],
)
def test_rejects_malformed_metadata_fields(
    tmp_path: Path, field: str, value: object, message: str
) -> None:
    root = make_lerobot_dataset(tmp_path / "dataset")
    info_path = root / "meta" / "info.json"
    info = json.loads(info_path.read_text(encoding="utf-8"))
    info[field] = value
    info_path.write_text(json.dumps(info), encoding="utf-8")
    with pytest.raises(DatasetValidationError, match=message):
        detect_dataset(root)
