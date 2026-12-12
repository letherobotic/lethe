"""Container inspection: audio streams and sensitive metadata tag names (never values)."""

import re
from dataclasses import dataclass
from pathlib import Path

from lethe.scan._deps import import_av

_SENSITIVE_TOKENS = frozenset({
    "location", "gps", "iso6709", "latitude", "longitude", "serial", "make", "model",
    "device", "author", "artist", "owner", "creator", "copyright", "comment", "description",
})


@dataclass(frozen=True, slots=True)
class ContainerInfo:
    has_audio: bool
    metadata_keys: tuple[str, ...]
    sensitive_metadata_keys: tuple[str, ...]


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    tokens = set(re.split(r"[^a-z0-9]+", lowered))
    return bool(tokens & _SENSITIVE_TOKENS) or "creation_time" in lowered


def inspect_container(path: Path) -> ContainerInfo | None:
    """Return container facts, or None if the container cannot be opened."""
    av = import_av()
    try:
        with av.open(str(path)) as container:
            keys = set(container.metadata)
            has_audio = False
            for stream in container.streams:
                keys.update(stream.metadata)
                if stream.type == "audio":
                    has_audio = True
    except (av.error.FFmpegError, OSError, ValueError):
        return None
    ordered = tuple(sorted(keys))
    return ContainerInfo(
        has_audio=has_audio,
        metadata_keys=ordered,
        sensitive_metadata_keys=tuple(k for k in ordered if is_sensitive_key(k)),
    )
