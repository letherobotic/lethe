"""Deterministic, non-following filesystem inventory."""

import hashlib
from pathlib import Path

from lethe.core.errors import UnsafeDatasetError
from lethe.core.models import InventoryEntry


def hash_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def build_inventory(root: str | Path, *, hash_files: bool = True) -> list[InventoryEntry]:
    """List regular files below root in stable relative-path order.

    Symlinks are rejected rather than followed, preventing traversal outside the
    dataset root and avoiding ambiguous identity for hashed content.
    Lethe output files are not implicitly excluded; callers must choose an
    explicit output directory outside the dataset root.
    """
    base = Path(root).expanduser().resolve(strict=True)
    if not base.is_dir():
        raise UnsafeDatasetError(f"Inventory root is not a directory: {base}")

    entries: list[InventoryEntry] = []
    for path in sorted(base.rglob("*"), key=lambda item: item.as_posix()):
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
