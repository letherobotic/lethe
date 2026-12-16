import hashlib
import io
from pathlib import Path
from typing import Any

import pytest

from lethe.core.errors import MediaDependencyError
from lethe.scan import faces


def test_download_yunet_model_verifies_checksum_and_reuses_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"unit-test-model-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(faces, "YUNET_MODEL_SHA256", digest)
    calls = 0

    def fake_urlopen(_url: str, timeout: int):
        nonlocal calls
        calls += 1
        assert timeout == 60
        return io.BytesIO(payload)

    monkeypatch.setattr(faces, "urlopen", fake_urlopen)
    path = faces.download_yunet_model(tmp_path)
    assert path.read_bytes() == payload
    assert faces.download_yunet_model(tmp_path) == path
    assert calls == 1


def test_download_yunet_model_rejects_checksum_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(faces, "YUNET_MODEL_SHA256", "0" * 64)
    monkeypatch.setattr(faces, "urlopen", lambda *_args, **_kwargs: io.BytesIO(b"bad-model"))
    with pytest.raises(MediaDependencyError, match="SHA-256"):
        faces.download_yunet_model(tmp_path)
    assert not (tmp_path / faces.YUNET_MODEL_NAME).exists()


def test_yunet_detector_uses_verified_model_and_counts_faces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"unit-test-model-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    model_path = tmp_path / faces.YUNET_MODEL_NAME
    model_path.write_bytes(payload)
    monkeypatch.setattr(faces, "YUNET_MODEL_SHA256", digest)

    class FakeYuNet:
        def __init__(self) -> None:
            self.input_size: tuple[int, int] | None = None

        def setInputSize(self, size: tuple[int, int]) -> None:
            self.input_size = size

        def detect(self, _frame: Any):
            return 1, [
                [10, 20, 30, 40] + [0] * 10 + [0.91],
                [100, 20, 40, 50] + [110, 35, 130, 35, 120, 45, 112, 58, 128, 58] + [0.75],
            ]

    class FakeFaceDetectorYN:
        @staticmethod
        def create(*_args: Any):
            return FakeYuNet()

    class FakeCV2:
        FaceDetectorYN = FakeFaceDetectorYN

        class error(Exception):
            pass

    monkeypatch.setattr(faces, "import_cv2", lambda: FakeCV2)
    detector = faces.YuNetFaceDetector(model_path)
    frame = type("Frame", (), {"shape": (120, 160, 3)})()
    assert detector.count_faces(frame) == 2
    detections = detector.detect_faces(frame)
    assert detections[0].x == 10.0
    assert detections[0].y == 20.0
    assert detections[0].width == 30.0
    assert detections[0].height == 40.0
    assert detections[0].confidence == pytest.approx(0.91)
    assert detector._detector.input_size == (160, 120)


def test_auto_detector_falls_back_to_haar_when_model_is_not_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeHaar:
        name = "haar"

    monkeypatch.setattr(faces, "default_yunet_model_path", lambda: tmp_path / "missing.onnx")
    monkeypatch.setattr(faces, "HaarFaceDetector", FakeHaar)
    assert faces.create_face_detector("auto").name == "haar"


def test_auto_detector_rejects_an_explicit_missing_model_path(tmp_path: Path) -> None:
    with pytest.raises(MediaDependencyError, match="not installed"):
        faces.create_face_detector("auto", tmp_path / "missing.onnx")
