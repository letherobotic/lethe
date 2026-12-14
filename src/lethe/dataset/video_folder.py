"""Adapter for a plain folder of videos described by a manifest.json.

Minimal manifest (the file must exist so Lethe never guesses what a directory is):

    {"lethe_format": "video-folder", "version": "0.1", "name": "optional label"}

The optional "files" array selects dataset-relative files explicitly. The manifest
itself is always inventoried. Without "files", legacy recursive inventory is retained.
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

    declared_files = value.get("files")
    if declared_files is not None:
        if not isinstance(declared_files, list) or not declared_files:
            raise DatasetValidationError("manifest.json 'files' must be a non-empty array")
        seen: set[str] = {MANIFEST}
        for item in declared_files:
            if not isinstance(item, str) or not item or "\\" in item:
                raise DatasetValidationError("manifest.json 'files' entries must be relative POSIX paths")
            relative = Path(item)
            if (
                relative.is_absolute()
                or ":" in item.split("/", 1)[0]
                or any(part in ("", ".", "..") for part in relative.parts)
            ):
                raise DatasetValidationError(f"Unsafe dataset file path in manifest: {item!r}")
            normalized = relative.as_posix()
            if normalized in seen:
                raise DatasetValidationError(f"Duplicate dataset file path in manifest: {normalized}")
            seen.add(normalized)
            candidate = root / relative
            current = root
            for part in relative.parts:
                current = current / part
                if current.is_symlink():
                    raise DatasetValidationError(f"Symlinks are not allowed in dataset files: {normalized}")
            try:
                candidate.resolve(strict=True).relative_to(root)
            except (OSError, ValueError) as exc:
                raise DatasetValidationError(f"Dataset file is missing or outside root: {normalized}") from exc
            if not candidate.is_file():
                raise DatasetValidationError(f"Dataset entry is not a regular file: {normalized}")

    return DatasetDescriptor(
        root=root,
        format=FORMAT_NAME,
        format_version=str(value.get("version", "0.1")),
        robot_type=None,
        fps=None,
        features=(),
        metadata_path=MANIFEST,
    )
