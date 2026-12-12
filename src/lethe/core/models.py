"""Stable models shared by dataset and inventory modules."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class DatasetDescriptor:
    root: Path
    format: str
    format_version: str
    robot_type: str | None
    fps: float | None
    features: tuple[str, ...]
    metadata_path: str

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["root"] = self.root.as_posix()
        result["features"] = list(self.features)
        return result


@dataclass(frozen=True, slots=True)
class InventoryEntry:
    path: str
    size_bytes: int
    sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
