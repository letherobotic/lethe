import pytest

pytest.importorskip("cv2")
pytest.importorskip("skimage")
import cv2
from skimage import data

from lethe.scan.faces import YuNetFaceDetector, create_face_detector, default_yunet_model_path


def test_yunet_detects_face_in_reference_image() -> None:
    if not default_yunet_model_path().is_file():
        pytest.skip("YuNet model is not installed; run lethe model download yunet.")
    detector = create_face_detector("yunet")
    image = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)
    assert isinstance(detector, YuNetFaceDetector)
    assert detector.count_faces(image) >= 1
