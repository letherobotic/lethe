from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("skimage")
import cv2
import numpy as np
from skimage import data

from lethe.scan.faces import HaarFaceDetector, RobustFaceDetector
from lethe.scan.quality import analyze_frame
from lethe.scan.runner import run_scan


@pytest.fixture(scope="module")
def portrait() -> np.ndarray:
    return cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)


def test_robust_detector_recovers_dark_and_sideways_faces(portrait: np.ndarray) -> None:
    base = HaarFaceDetector()
    robust = RobustFaceDetector(base)
    dark = (portrait * 0.12).astype(np.uint8)
    sideways = cv2.rotate(portrait, cv2.ROTATE_90_CLOCKWISE)
    assert base.count_faces(portrait) == robust.count_faces(portrait) == 1
    assert base.count_faces(dark) == 0
    assert robust.count_faces(dark) >= 1
    assert base.count_faces(sideways) == 0
    assert robust.count_faces(sideways) >= 1


def test_robust_variants_do_not_invent_faces_in_noise() -> None:
    rng = np.random.default_rng(3)
    robust = RobustFaceDetector(HaarFaceDetector())
    for _ in range(5):
        assert robust.count_faces(rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)) == 0


def test_robust_parameters_are_recorded() -> None:
    detector = RobustFaceDetector(HaarFaceDetector())
    assert detector.name.endswith("+robust")
    assert "rot90" in str(detector.parameters["robust_variants"])


def test_quality_flags(portrait: np.ndarray) -> None:
    rng = np.random.default_rng(1)
    textured = rng.integers(40, 215, (240, 320, 3), dtype=np.uint8)
    assert not analyze_frame(cv2, textured).degraded
    assert analyze_frame(cv2, (textured * 0.1).astype(np.uint8)).low_light
    assert analyze_frame(cv2, np.full((240, 320, 3), 128, np.uint8)).low_contrast
    assert analyze_frame(cv2, cv2.GaussianBlur(portrait, (0, 0), 12)).blurry
    glare = textured.copy()
    glare[:100, :] = 255
    assert analyze_frame(cv2, glare).glare


def test_quality_limited_video_cannot_be_reported_as_negative(tmp_path: Path) -> None:
    root = tmp_path / "ds"
    root.mkdir()
    (root / "manifest.json").write_text('{"lethe_format": "video-folder"}', encoding="utf-8")
    writer = cv2.VideoWriter(str(root / "night.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 120))
    rng = np.random.default_rng(2)
    for _ in range(30):
        writer.write(rng.integers(0, 20, (120, 160, 3), dtype=np.uint8))
    writer.release()

    class Nothing:
        name, version, parameters = "none", "0", {}

        def count_faces(self, _frame: object) -> int:
            return 0

    report = run_scan(root, face_detector=Nothing())
    assert report.videos[0].quality_limited
    assert report.summary.videos_quality_limited == 1
    assert report.summary.overall == "incomplete"
    assert report.summary.complete is False
