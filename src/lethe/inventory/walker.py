"""Deterministic, non-following filesystem inventory."""

import hashlib
import json
from pathlib import Path

from lethe.core.errors import UnsafeDatasetError
from lethe.core.models import InventoryEntry


def hash_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest_file_selection(base: Path) -> list[Path] | None:
    """Return explicitly selected video-folder files, or None for legacy inventory."""
    manifest = base / "manifest.json"
    if not manifest.is_file():
        return None
    try:
        value = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(value, dict) or value.get("lethe_format") != "video-folder":
        return None
    declared = value.get("files")
    if declared is None:
        return None
    if not isinstance(declared, list) or not declared:
        raise UnsafeDatasetError("manifest.json 'files' must be a non-empty array")

    selected = [manifest]
    seen: set[str] = {"manifest.json"}
    for item in declared:
        if not isinstance(item, str) or not item or "\\" in item:
            raise UnsafeDatasetError("manifest.json 'files' entries must be relative POSIX paths")
        relative = Path(item)
        if (
            relative.is_absolute()
            or ":" in item.split("/", 1)[0]
            or any(part in ("", ".", "..") for part in relative.parts)
        ):
            raise UnsafeDatasetError(f"Unsafe dataset file path in manifest: {item!r}")
        normalized = relative.as_posix()
        if normalized in seen:
            raise UnsafeDatasetError(f"Duplicate dataset file path in manifest: {normalized}")
        seen.add(normalized)
        candidate = base / relative
        current = base
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise UnsafeDatasetError(
                    f"Symlinks are not allowed in dataset inventory: {normalized}"
                )
        try:
            candidate.resolve(strict=True).relative_to(base)
        except (OSError, ValueError) as exc:
            raise UnsafeDatasetError(
                f"Dataset file is missing or outside root: {normalized}"
            ) from exc
        if not candidate.is_file():
            raise UnsafeDatasetError(f"Dataset entry is not a regular file: {normalized}")
        selected.append(candidate)
    return selected


def build_inventory(root: str | Path, *, hash_files: bool = True) -> list[InventoryEntry]:
    """Build a deterministic inventory.

    Video-folder manifests with an explicit files array scope the inventory
    to those files plus the manifest. Legacy manifests and LeRobot datasets keep
    recursive inventory. Symlinks are rejected rather than followed.
    """
    base = Path(root).expanduser().resolve(strict=True)
    if not base.is_dir():
        raise UnsafeDatasetError(f"Inventory root is not a directory: {base}")

    selected = _manifest_file_selection(base)
    candidates = selected if selected is not None else list(base.rglob("*"))
    entries: list[InventoryEntry] = []
    for path in sorted(candidates, key=lambda item: item.as_posix()):
        if path.is_symlink():
            relative = path.relative_to(base).as_posix()
            raise UnsafeDatasetError(f"Symlinks are not allowed in dataset inventory: {relative}")
        if path.is_file():
            relative = path.relative_to(base).as_posix()
            entries.append(
                InventoryEntry(
                    path=relative,
                    size_bytes=path.stat().st_size,
                    sha256=hash_file(path) if hash_files else None,
                )
            )
    return entries
