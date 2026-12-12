import json
from pathlib import Path

import pytest

from lethe.scan.ocr import TextFrameResult, find_patterns


def test_pattern_detection_counts_without_returning_values() -> None:
    text = "mail jane@example.org call +1 415 555 0134 id 123-45-6789 www.example.com 4111 1111 1111 1111"
    counts = find_patterns(text)
    assert counts["email"] == 1
    assert counts["national_id_like"] == 1
    assert counts["url"] == 1
    assert counts["payment_card"] == 1
    assert all(isinstance(value, int) for value in counts.values())


def test_ocr_returns_sensitive_region_geometry_without_recognized_text() -> None:
    from types import SimpleNamespace

    from lethe.scan.ocr import TextScanner

    scanner = TextScanner.__new__(TextScanner)
    scanner._engine = lambda _image: SimpleNamespace(
        txts=["private.person@example.org"],
        scores=[0.99],
        boxes=[[[10, 20], [70, 20], [70, 35], [10, 35]]],
    )
    frame = type("Frame", (), {"shape": (100, 120, 3)})()

    result = scanner.scan_frame(frame)

    assert result.regions == 1
    assert result.patterns == {"email": 1}
    assert len(result.detections) == 1
    assert result.detections[0].bounding_box == (10.0, 20.0, 60.0, 15.0)
    assert result.detections[0].categories == ("email",)
    assert result.detections[0].confidence == pytest.approx(0.99)
    assert "private.person@example.org" not in repr(result)


def test_non_luhn_digits_are_not_a_card() -> None:
    assert "payment_card" not in find_patterns("ref 1234 5678 9012 3456")


def test_ordinary_text_has_no_patterns() -> None:
    assert find_patterns("Order 2024 total 15.50 pick 3 items") == {}


class FakeText:
    name = "fake-ocr"
    version = "0"
    parameters: dict[str, str | int | float] = {}  # noqa: RUF012

    def scan_frame(self, _frame: object, *, degraded: bool = False) -> TextFrameResult:
        return TextFrameResult(regions=2, patterns={"email": 1})


def test_runner_reports_text_counts_never_text(tmp_path: Path) -> None:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from lethe.scan.runner import run_scan

    root = tmp_path / "ds"
    root.mkdir()
    (root / "manifest.json").write_text('{"lethe_format": "video-folder"}', encoding="utf-8")
    writer = cv2.VideoWriter(str(root / "a.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 120))
    rng = np.random.default_rng(0)
    for _ in range(30):
        writer.write(rng.integers(40, 215, (120, 160, 3), dtype=np.uint8))
    writer.release()

    class Zero:
        name, version, parameters = "z", "0", {}

        def count_faces(self, _frame: object) -> int:
            return 0

    report = run_scan(root, face_detector=Zero(), text="auto", text_scanner=FakeText(), ocr_max_frames=2)
    video = report.videos[0]
    assert video.text_outcome == "text_detected"
    assert video.text_frames_examined == 2
    assert video.text_pattern_counts == {"email": 2}
    assert report.summary.videos_with_sensitive_text == 1
    assert report.summary.overall == "findings_detected"
    dumped = json.dumps(report.model_dump(mode="json"))
    assert "example" not in dumped and "jane" not in dumped  # only counts are stored


def test_real_ocr_reads_mirrored_and_dark_text() -> None:
    pytest.importorskip("rapidocr")
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from lethe.scan.ocr import TextScanner

    scanner = TextScanner()
    frame = np.full((240, 640, 3), 255, np.uint8)
    cv2.putText(frame, "jane.roe@example.org", (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    cv2.putText(frame, "Call +1 415 555 0134", (20, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    for variant in (frame, (frame * 0.12).astype(np.uint8), cv2.flip(frame, 1)):
        found = scanner.scan_frame(variant)
        assert found.patterns.get("email") == 1
        assert found.patterns.get("phone") == 1
