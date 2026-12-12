"""Lazy imports of optional media dependencies."""

from types import ModuleType

from lethe.core.errors import MediaDependencyError

INSTALL_HINT = "Install media support with: pip install 'lethe-dataset[media]'"


def import_cv2() -> ModuleType:
    try:
        import cv2
    except ImportError as exc:
        raise MediaDependencyError(f"OpenCV is not installed. {INSTALL_HINT}") from exc
    return cv2


def import_av() -> ModuleType:
    try:
        import av
    except ImportError as exc:
        raise MediaDependencyError(f"PyAV is not installed. {INSTALL_HINT}") from exc
    return av
