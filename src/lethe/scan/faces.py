"""Face detectors and verified model setup.

Haar remains an offline fallback. YuNet is an optional, stronger ONNX detector;
its model is downloaded only by an explicit user command and checksum-verified.
"""

import hashlib
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.request import urlopen

from lethe.core.errors import MediaDependencyError
from lethe.scan._deps import import_cv2

YUNET_MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
YUNET_MODEL_URL = (
    "https://huggingface.co/opencv/opencv_zoo/resolve/"
    "d4938dfc9d4ec5d098bfa33e98b3f3345a236586/"
    "models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
)
YUNET_MODEL_NAME = "face_detection_yunet_2023mar.onnx"


def default_yunet_model_path() -> Path:
    return Path.home() / ".cache" / "lethe" / "models" / YUNET_MODEL_NAME


def download_yunet_model(output_dir: Path | None = None) -> Path:
    """Explicitly download the pinned MIT-licensed YuNet model and verify its SHA-256."""
    directory = output_dir or default_yunet_model_path().parent
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / YUNET_MODEL_NAME
    if destination.is_file():
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        if digest == YUNET_MODEL_SHA256:
            return destination

    temporary_path: Path | None = None
    try:
        with (
            urlopen(YUNET_MODEL_URL, timeout=60) as response,
            tempfile.NamedTemporaryFile(
                mode="wb", prefix="yunet-", suffix=".part", dir=directory, delete=False
            ) as temporary,
        ):
            temporary_path = Path(temporary.name)
            shutil.copyfileobj(response, temporary)
        digest = hashlib.sha256(temporary_path.read_bytes()).hexdigest()
        if digest != YUNET_MODEL_SHA256:
            raise MediaDependencyError(
                "Downloaded YuNet model failed SHA-256 verification; refusing to install it."
            )
        temporary_path.replace(destination)
        return destination
    except MediaDependencyError:
        raise
    except OSError as exc:
        raise MediaDependencyError(
            f"Could not download the YuNet model: {type(exc).__name__}"
        ) from exc
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


class FaceDetector(Protocol):
    name: str
    version: str
    parameters: dict[str, str | int | float]

    def count_faces(self, frame: Any) -> int:
        """Return the number of faces detected in a BGR frame (numpy array)."""
        ...


class HaarFaceDetector:
    """OpenCV Haar cascade, bundled with OpenCV 4.x. Fast, offline, modest recall."""

    name = "opencv-haar-frontalface-default"

    def __init__(
        self,
        scale_factor: float = 1.1,
        min_neighbors: int = 5,
        min_size: int = 30,
        max_side: int = 1280,
    ) -> None:
        cv2 = import_cv2()
        if not hasattr(cv2, "CascadeClassifier"):
            raise MediaDependencyError(
                "This OpenCV build has no Haar cascade support (OpenCV 5.x). "
                "Install opencv-python-headless>=4.9,<5."
            )
        cascade = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        classifier = cv2.CascadeClassifier(str(cascade))
        if classifier.empty():
            raise MediaDependencyError(f"Cannot load Haar cascade: {cascade}")
        self._cv2 = cv2
        self._classifier = classifier
        self._scale_factor = scale_factor
        self._min_neighbors = min_neighbors
        self._min_size = min_size
        self._max_side = max_side
        self.version = f"opencv-{cv2.__version__}"
        self.parameters: dict[str, str | int | float] = {
            "scale_factor": scale_factor,
            "min_neighbors": min_neighbors,
            "min_size_px": min_size,
            "max_side_px": max_side,
        }

    def count_faces(self, frame: Any) -> int:
        cv2 = self._cv2
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape[:2]
        longest = max(height, width)
        if longest > self._max_side:
            scale = self._max_side / longest
            gray = cv2.resize(gray, (round(width * scale), round(height * scale)))
        faces = self._classifier.detectMultiScale(
            gray,
            scaleFactor=self._scale_factor,
            minNeighbors=self._min_neighbors,
            minSize=(self._min_size, self._min_size),
        )
        return len(faces)


class YuNetFaceDetector:
    """YuNet ONNX face detector with a pinned, checksum-verified model."""

    name = "opencv-zoo-yunet-2023mar"

    def __init__(
        self,
        model_path: Path | None = None,
        score_threshold: float = 0.7,
        nms_threshold: float = 0.3,
        top_k: int = 5000,
    ) -> None:
        cv2 = import_cv2()
        path = model_path or default_yunet_model_path()
        try:
            model_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise MediaDependencyError("YuNet model file is missing or unreadable.") from exc
        if model_digest != YUNET_MODEL_SHA256:
            raise MediaDependencyError("YuNet model SHA-256 does not match the pinned official model.")
        if not hasattr(cv2, "FaceDetectorYN"):
            raise MediaDependencyError("This OpenCV build does not provide FaceDetectorYN.")
        try:
            self._detector = cv2.FaceDetectorYN.create(
                str(path), "", (320, 320), score_threshold, nms_threshold, top_k
            )
        except cv2.error as exc:
            raise MediaDependencyError("OpenCV could not load the YuNet ONNX model.") from exc
        self.version = f"sha256:{model_digest[:12]}"
        self.parameters: dict[str, str | int | float] = {
            "score_threshold": score_threshold,
            "nms_threshold": nms_threshold,
            "top_k": top_k,
            "model_sha256": model_digest,
        }

    def count_faces(self, frame: Any) -> int:
        height, width = frame.shape[:2]
        self._detector.setInputSize((width, height))
        _status, faces = self._detector.detect(frame)
        return 0 if faces is None else len(faces)


def create_face_detector(
    model: Literal["auto", "haar", "yunet"] = "auto",
    model_path: Path | None = None,
) -> HaarFaceDetector | YuNetFaceDetector:
    """Choose YuNet when requested/installed, otherwise use the offline Haar fallback."""
    if model == "haar":
        if model_path is not None:
            raise ValueError("A model path can only be supplied with face model auto or yunet.")
        return HaarFaceDetector()
    if model not in {"auto", "yunet"}:
        raise ValueError("face model must be one of: auto, haar, yunet")
    path = model_path or default_yunet_model_path()
    if model == "auto" and model_path is None and not path.is_file():
        return HaarFaceDetector()
    if not path.is_file():
        raise MediaDependencyError(
            "YuNet model is not installed. Run 'lethe model download yunet' first."
        )
    return YuNetFaceDetector(path)


class RobustFaceDetector:
    """Retries a base detector on enhanced or re-oriented copies of a frame.

    Variants only run when the original frame yields no detection, so cost is paid on
    negative frames. Counts come from the first variant that detects faces and are therefore
    lower bounds. Variants target: low light (CLAHE + gamma), blur (unsharp mask), small
    faces (2x upscale) and cameras mounted sideways (90 degree rotations).
    """

    VARIANTS = ("clahe_gamma", "sharpen", "upscale2x", "rot90", "rot270")

    def __init__(self, base: FaceDetector) -> None:
        cv2 = import_cv2()
        self._cv2 = cv2
        self._base = base
        self.name = f"{base.name}+robust"
        self.version = base.version
        self.parameters: dict[str, str | int | float] = {
            **base.parameters,
            "robust_variants": ",".join(self.VARIANTS),
        }

    def _variant(self, name: str, frame: Any) -> Any | None:
        cv2 = self._cv2
        if name == "clahe_gamma":
            import numpy as np

            lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
            lightness, a, b = cv2.split(lab)
            lightness = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(lightness)
            if float(lightness.mean()) < 90.0:
                table = bytes(
                    min(255, round(255 * (i / 255) ** 0.6)) for i in range(256)
                )
                lightness = cv2.LUT(lightness, np.frombuffer(table, "uint8"))
            return cv2.cvtColor(cv2.merge((lightness, a, b)), cv2.COLOR_LAB2BGR)
        if name == "sharpen":
            blurred = cv2.GaussianBlur(frame, (0, 0), 3)
            return cv2.addWeighted(frame, 1.8, blurred, -0.8, 0)
        if name == "upscale2x":
            height, width = frame.shape[:2]
            if max(height, width) > 800:
                return None
            return cv2.resize(frame, (width * 2, height * 2), interpolation=cv2.INTER_CUBIC)
        if name == "rot90":
            return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
        if name == "rot270":
            return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
        return None

    def count_faces(self, frame: Any) -> int:
        count = self._base.count_faces(frame)
        if count:
            return count
        for name in self.VARIANTS:
            variant = self._variant(name, frame)
            if variant is None:
                continue
            count = self._base.count_faces(variant)
            if count:
                return count
        return 0
