"""Local filesystem adapter for the LeRobot Dataset v3 layout.

This module validates the v3 metadata contract without importing LeRobot or
loading large Parquet files. It deliberately does not infer episode boundaries
from shard filenames.
"""

import json
from pathlib import Path
from typing import Any

from lethe.core.errors import DatasetValidationError
from lethe.core.models import DatasetDescriptor


def _read_info(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatasetValidationError(f"Cannot read LeRobot metadata: {path}") from exc
    if not isinstance(value, dict):
        raise DatasetValidationError("meta/info.json must contain a JSON object")
    return value


def inspect_lerobot_v3(root: Path) -> DatasetDescriptor:
    root = root.expanduser().resolve(strict=True)
    info_path = root / "meta" / "info.json"
    if not info_path.is_file():
        raise DatasetValidationError("Missing required file: meta/info.json")

    info = _read_info(info_path)
    version = str(info.get("codebase_version", ""))
    if not version.startswith("v3."):
        raise DatasetValidationError(
            f"Expected LeRobot v3 metadata (codebase_version='v3.x'), got {version!r}"
        )

    storage_format = info.get("storage_format", "parquet")
    if storage_format != "parquet":
        raise DatasetValidationError(
            f"Unsupported LeRobot storage_format: {storage_format!r}; v0.1 supports parquet"
        )

    features_value = info.get("features", {})
    if not isinstance(features_value, dict):
        raise DatasetValidationError("meta/info.json field 'features' must be an object")

    fps_value = info.get("fps")
    fps: float | None
    try:
        fps = float(fps_value) if fps_value is not None else None
    except (TypeError, ValueError) as exc:
        raise DatasetValidationError("meta/info.json field 'fps' must be numeric") from exc
    if fps is not None and fps <= 0:
        raise DatasetValidationError("meta/info.json field 'fps' must be greater than zero")

    required_dirs = (root / "meta" / "episodes", root / "data")
    missing = [p.relative_to(root).as_posix() for p in required_dirs if not p.is_dir()]
    if missing:
        raise DatasetValidationError("Missing required directories: " + ", ".join(missing))

    # Video shards are optional for datasets recorded without video.
    robot_type = info.get("robot_type")
    return DatasetDescriptor(
        root=root,
        format="lerobot",
        format_version=version,
        robot_type=str(robot_type) if robot_type is not None else None,
        fps=fps,
        features=tuple(sorted(str(key) for key in features_value)),
        metadata_path="meta/info.json",
    )
