"""Inventory digests and privacy-preserving file identifiers."""

import hashlib
from collections.abc import Iterable

from lethe.core.errors import LetheError
from lethe.core.models import InventoryEntry
from lethe.crypto.signing import canonical_bytes


def inventory_digest(entries: Iterable[InventoryEntry]) -> str:
    """SHA-256 over the RFC 8785 serialization of [path, size, sha256] rows."""
    rows: list[list[object]] = []
    for entry in entries:
        if entry.sha256 is None:
            raise LetheError("Inventory digest requires hashed entries")
        rows.append([entry.path, entry.size_bytes, entry.sha256])
    return hashlib.sha256(canonical_bytes(rows)).hexdigest()


def path_identifier(relative_path: str, salt: str) -> str:
    """Return a report-scoped opaque identifier without disclosing a file path."""
    return hashlib.sha256(f"{salt}\0{relative_path}".encode()).hexdigest()
