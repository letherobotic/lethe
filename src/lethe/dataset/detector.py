"""Dataset format detection."""

from pathlib import Path

from lethe.core.errors import DatasetDetectionError
from lethe.core.models import DatasetDescriptor
from lethe.dataset.lerobot_v3 import inspect_lerobot_v3
from lethe.dataset.video_folder import inspect_video_folder, is_video_folder


def detect_dataset(path: str | Path) -> DatasetDescriptor:
    candidate = Path(path).expanduser()
    if not candidate.exists():
        raise DatasetDetectionError(f"Dataset path does not exist: {candidate}")
    if not candidate.is_dir():
        raise DatasetDetectionError(f"Dataset path is not a directory: {candidate}")
    candidate = candidate.resolve(strict=True)
    if (candidate / "meta" / "info.json").is_file():
        return inspect_lerobot_v3(candidate)
    if is_video_folder(candidate):
        return inspect_video_folder(candidate)
    raise DatasetDetectionError(
        "Unsupported or unrecognized dataset. Expected a LeRobot v3 directory "
        "(meta/info.json) or a video folder with manifest.json declaring "
        "lethe_format='video-folder'."
    )
