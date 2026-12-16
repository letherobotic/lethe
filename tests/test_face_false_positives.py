"""Regression tests for face false-positive controls and safe model downloads."""

import hashlib
import io
from pathlib import Path
from typing import Any

import pytest

from lethe.core.errors import MediaDependencyError
from lethe.scan import faces
from lethe.scan.faces import FaceDetection, RobustFaceDetector, landmarks_plausible

GOOD = [100, 20, 40, 50, 110, 35, 130, 35, 120, 45, 112, 58, 128, 58, 0.75]


def test_plausible_landmark_geometry_is_accepted() -> None:
    assert landmarks_plausible(GOOD)


@pytest.mark.parametrize(
    "bad",
    [
        [10, 20, 30, 40] + [0] * 10 + [0.75],
        [100, 20, 10, 10] + GOOD[4:],
        [100, 20, 90, 30] + GOOD[4:],
        GOOD[:4] + [130, 35, 110, 35] + GOOD[8:],
        GOOD[:8] + [120, 70] + GOOD[10:],
        GOOD[:4] + [float("nan")] + GOOD[5:],
    ],
)
def test_implausible_landmark_geometry_is_rejected(bad: list[float]) -> None:
    assert not landmarks_plausible(bad)


def test_unknown_landmark_layout_is_not_filtered() -> None:
    assert landmarks_plausible([1, 2, 3, 4, 0.8])


def _yunet_detector(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[list[float]]):
    payload = b"unit-test-model-bytes"
    model_path = tmp_path / faces.YUNET_MODEL_NAME
    model_path.write_bytes(payload)
    monkeypatch.setattr(faces, "YUNET_MODEL_SHA256", hashlib.sha256(payload).hexdigest())

    class FakeYuNet:
        def setInputSize(self, _size: tuple[int, int]) -> None:
            pass

        def detect(self, _frame: Any):
            return 1, rows

    class FakeFaceDetectorYN:
        @staticmethod
        def create(*_args: Any):
            return FakeYuNet()

    class FakeCV2:
        FaceDetectorYN = FakeFaceDetectorYN

        class error(Exception):
            pass

    monkeypatch.setattr(faces, "import_cv2", lambda: FakeCV2)
    return faces.YuNetFaceDetector(model_path), type("Frame", (), {"shape": (240, 320, 3)})()


def test_weak_bad_detection_is_dropped_but_strong_detection_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    weak_bad = [10, 20, 30, 40] + [0] * 10 + [0.78]
    strong_bad = [10, 20, 30, 40] + [0] * 10 + [0.97]
    detector, frame = _yunet_detector(tmp_path, monkeypatch, [weak_bad, strong_bad, GOOD])
    assert sorted(item.confidence for item in detector.detect_faces(frame)) == [0.75, 0.97]
    assert detector.parameters["strong_score"] == faces.YUNET_STRONG_SCORE


class ScriptedDetector:
    name, version = "scripted", "0"

    def __init__(self, retry: tuple[FaceDetection, ...]) -> None:
        self.parameters: dict[str, str | int | float] = {}
        self.retry = retry
        self.calls = 0

    def detect_faces(self, _frame: Any) -> tuple[FaceDetection, ...]:
        self.calls += 1
        return () if self.calls == 1 else self.retry

    def count_faces(self, frame: Any) -> int:
        return len(self.detect_faces(frame))


def _frame():
    np = pytest.importorskip("numpy")
    return np.full((120, 160, 3), 90, np.uint8)


def test_low_confidence_retry_detection_is_ignored() -> None:
    pytest.importorskip("cv2")
    weak = FaceDetection(10, 10, 40, 40, confidence=0.72)
    robust = RobustFaceDetector(ScriptedDetector((weak,)))
    assert robust.detect_faces(_frame()) == ()
    assert robust.parameters["variant_min_score"] == faces.VARIANT_MIN_SCORE


def test_high_confidence_retry_detection_is_kept() -> None:
    pytest.importorskip("cv2")
    strong = FaceDetection(10, 10, 40, 40, confidence=0.93)
    assert len(RobustFaceDetector(ScriptedDetector((strong,))).detect_faces(_frame())) == 1


def test_unscored_retry_detection_is_not_filtered() -> None:
    pytest.importorskip("cv2")
    unscored = FaceDetection(10, 10, 40, 40, confidence=None)
    assert len(RobustFaceDetector(ScriptedDetector((unscored,))).detect_faces(_frame())) == 1


def test_model_download_refuses_oversized_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(faces, "MAX_MODEL_BYTES", 1024)
    monkeypatch.setattr(faces, "urlopen", lambda *_args, **_kwargs: io.BytesIO(b"x" * 4096))
    with pytest.raises(MediaDependencyError, match="size limit"):
        faces.download_yunet_model(tmp_path)
    assert list(tmp_path.iterdir()) == []
