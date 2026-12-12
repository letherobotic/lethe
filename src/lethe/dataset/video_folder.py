"""Adapter for a plain folder of videos described by a manifest.json.

Minimal manifest (the file must exist so Lethe never guesses what a directory is):

    {"lethe_format": "video-folder", "version": "0.1", "name": "optional label"}

Other keys are allowed and ignored. All files under the folder are inventoried.
"""

import json
from pathlib import Path

from lethe.core.errors import DatasetValidationError
from lethe.core.models import DatasetDescriptor

FORMAT_NAME = "video-folder"
MANIFEST = "manifest.json"


def is_video_folder(root: Path) -> bool:
    manifest = root / MANIFEST
    if not manifest.is_file():
        return False
    try:
        value = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(value, dict) and value.get("lethe_format") == FORMAT_NAME


def inspect_video_folder(root: Path) -> DatasetDescriptor:
    root = root.expanduser().resolve(strict=True)
    try:
        value = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatasetValidationError(f"Cannot read {MANIFEST}") from exc
    if not isinstance(value, dict) or value.get("lethe_format") != FORMAT_NAME:
        raise DatasetValidationError(f"{MANIFEST} must declare lethe_format={FORMAT_NAME!r}")
    return DatasetDescriptor(
        root=root,
        format=FORMAT_NAME,
        format_version=str(value.get("version", "0.1")),
        robot_type=None,
        fps=None,
        features=(),
        metadata_path=MANIFEST,
    )
