"""Face detectors and verified model setup.

Haar remains an offline fallback. YuNet is an optional, stronger ONNX detector;
its model is downloaded only by an explicit user command and checksum-verified.
"""

import hashlib
import math
import tempfile
from dataclasses import dataclass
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
MAX_MODEL_BYTES = 8 * 1024 * 1024
YUNET_STRONG_SCORE = 0.90
YUNET_MIN_FACE_PX = 20
VARIANT_MIN_SCORE = 0.85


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
        digest_state = hashlib.sha256()
        size = 0
        with (
            urlopen(YUNET_MODEL_URL, timeout=60) as response,
            tempfile.NamedTemporaryFile(
                mode="wb", prefix="yunet-", suffix=".part", dir=directory, delete=False
            ) as temporary,
        ):
            temporary_path = Path(temporary.name)
            while chunk := response.read(64 * 1024):
                size += len(chunk)
                if size > MAX_MODEL_BYTES:
                    raise MediaDependencyError(
                        "Downloaded YuNet model exceeds the size limit; refusing to install it."
                    )
                digest_state.update(chunk)
                temporary.write(chunk)
        if digest_state.hexdigest() != YUNET_MODEL_SHA256:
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


@dataclass(frozen=True, slots=True)
class FaceDetection:
    """Face detection box in original-frame pixel coordinates."""

    x: float
    y: float
    width: float
    height: float
    confidence: float | None = None


class FaceDetector(Protocol):
    name: str
    version: str
    parameters: dict[str, str | int | float]

    def detect_faces(self, frame: Any) -> tuple[FaceDetection, ...]:
        """Return face boxes in the coordinate space of the supplied BGR frame."""
        ...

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

    def detect_faces(self, frame: Any) -> tuple[FaceDetection, ...]:
        cv2 = self._cv2
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape[:2]
        longest = max(height, width)
        scale = self._max_side / longest if longest > self._max_side else 1.0
        if scale != 1.0:
            gray = cv2.resize(gray, (round(width * scale), round(height * scale)))
        faces = self._classifier.detectMultiScale(
            gray,
            scaleFactor=self._scale_factor,
            minNeighbors=self._min_neighbors,
            minSize=(self._min_size, self._min_size),
        )
        return tuple(
            FaceDetection(
                x=float(x) / scale,
                y=float(y) / scale,
                width=float(box_width) / scale,
                height=float(box_height) / scale,
            )
            for x, y, box_width, box_height in faces
        )

    def count_faces(self, frame: Any) -> int:
        return len(self.detect_faces(frame))


def landmarks_plausible(row: Any) -> bool:
    """Reject weak YuNet detections whose landmark geometry is not face-like."""
    if len(row) < 15:
        return True
    values = [float(value) for value in row[:15]]
    if not all(math.isfinite(value) for value in values):
        return False
    x, y, width, height = values[:4]
    if not (width >= YUNET_MIN_FACE_PX and height >= YUNET_MIN_FACE_PX and 0.5 <= width / height <= 1.4):
        return False
    rex, rey, lex, ley, nx, ny, rmx, rmy, lmx, lmy = values[4:14]
    eye_gap = lex - rex
    if eye_gap <= 0 or lmx - rmx <= 0:
        return False
    if not ((rey + ley) / 2 < ny < (rmy + lmy) / 2):
        return False
    if abs(rey - ley) > 0.7 * eye_gap:
        return False
    margin_x, margin_y = 0.15 * width, 0.15 * height
    return all(
        x - margin_x <= px <= x + width + margin_x
        and y - margin_y <= py <= y + height + margin_y
        for px, py in ((rex, rey), (lex, ley), (nx, ny), (rmx, rmy), (lmx, lmy))
    )


class YuNetFaceDetector:
    """YuNet ONNX face detector with a pinned, checksum-verified model."""

    name = "opencv-zoo-yunet-2023mar"

    def __init__(
        self,
        model_path: Path | None = None,
        score_threshold: float = 0.7,
        nms_threshold: float = 0.3,
        top_k: int = 5000,
        strong_score: float = YUNET_STRONG_SCORE,
    ) -> None:
        cv2 = import_cv2()
        if not 0.0 <= strong_score <= 1.0:
            raise ValueError("strong_score must be between 0 and 1")
        self._strong_score = strong_score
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
            "strong_score": strong_score,
            "landmark_check": "below_strong_score",
            "model_sha256": model_digest,
        }

    def detect_faces(self, frame: Any) -> tuple[FaceDetection, ...]:
        height, width = frame.shape[:2]
        self._detector.setInputSize((width, height))
        _status, faces = self._detector.detect(frame)
        if faces is None:
            return ()
        return tuple(
            FaceDetection(
                x=float(row[0]),
                y=float(row[1]),
                width=float(row[2]),
                height=float(row[3]),
                confidence=max(0.0, min(1.0, float(row[-1]))),
            )
            for row in faces
            if float(row[-1]) >= self._strong_score or landmarks_plausible(row)
        )

    def count_faces(self, frame: Any) -> int:
        return len(self.detect_faces(frame))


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

    def __init__(self, base: FaceDetector, variant_min_score: float = VARIANT_MIN_SCORE) -> None:
        if not 0.0 <= variant_min_score <= 1.0:
            raise ValueError("variant_min_score must be between 0 and 1")
        cv2 = import_cv2()
        self._cv2 = cv2
        self._base = base
        self._variant_min_score = variant_min_score
        self.name = f"{base.name}+robust"
        self.version = base.version
        self.parameters: dict[str, str | int | float] = {
            **base.parameters,
            "robust_variants": ",".join(self.VARIANTS),
            "variant_min_score": variant_min_score,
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

    def _base_detections(self, frame: Any) -> tuple[FaceDetection, ...]:
        method = getattr(self._base, "detect_faces", None)
        if not callable(method):
            return ()
        return tuple(method(frame))

    def _restore_coordinates(
        self, name: str, detection: FaceDetection, original_shape: tuple[int, ...]
    ) -> FaceDetection:
        x, y, width, height = detection.x, detection.y, detection.width, detection.height
        original_height, original_width = original_shape[:2]
        if name == "upscale2x":
            return FaceDetection(x / 2, y / 2, width / 2, height / 2, detection.confidence)
        if name == "rot90":
            return FaceDetection(
                y, original_height - (x + width), height, width, detection.confidence
            )
        if name == "rot270":
            return FaceDetection(
                original_width - (y + height), x, height, width, detection.confidence
            )
        return detection

    def detect_faces(self, frame: Any) -> tuple[FaceDetection, ...]:
        detections = self._base_detections(frame)
        if detections:
            return detections
        for name in self.VARIANTS:
            variant = self._variant(name, frame)
            if variant is None:
                continue
            detections = tuple(
                item for item in self._base_detections(variant)
                if item.confidence is None or item.confidence >= self._variant_min_score
            )
            if detections:
                return tuple(
                    self._restore_coordinates(name, item, frame.shape) for item in detections
                )
        return ()

    def count_faces(self, frame: Any) -> int:
        return len(self.detect_faces(frame))
