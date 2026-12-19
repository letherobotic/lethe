import json
from pathlib import Path
from typing import Any, ClassVar

import pytest

pytest.importorskip("cv2")
pytest.importorskip("av")
import cv2
import numpy as np

from lethe.demo import create_demo_dataset
from lethe.inventory.digest import path_identifier
from lethe.scan import SamplingPolicy, render_markdown, run_scan
from lethe.scan.faces import FaceDetection, RobustFaceDetector
from lethe.scan.metadata import is_sensitive_key
from lethe.scan.models import ScanReport


def write_video(path: Path, frames: int = 30, size: tuple[int, int] = (160, 120)) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, size)
    rng = np.random.default_rng(0)
    for _ in range(frames):
        # Textured, mid-brightness frames: flat frames would (correctly) be quality-limited.
        writer.write(rng.integers(40, 215, (size[1], size[0], 3), dtype=np.uint8))
    writer.release()


def make_folder(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "manifest.json").write_text(
        json.dumps({"lethe_format": "video-folder"}), encoding="utf-8"
    )
    return root


class FakeDetector:
    name = "fake"
    version = "0"
    parameters: ClassVar[dict[str, str | int | float]] = {}

    def __init__(self, faces: int) -> None:
        self.faces = faces

    def count_faces(self, frame: Any) -> int:
        return self.faces


def test_scan_emits_timestamped_face_and_sensitive_text_events(tmp_path: Path) -> None:
    from lethe.scan.faces import FaceDetection
    from lethe.scan.ocr import TextFrameResult, TextRegionDetection

    class EventDetector(FakeDetector):
        def detect_faces(self, _frame: Any) -> tuple[FaceDetection, ...]:
            return (FaceDetection(12.0, 14.0, 24.0, 28.0, 0.93),)

    class EventTextScanner:
        name = "fake-ocr"
        version = "1"
        parameters: ClassVar[dict[str, str | int | float]] = {}

        def scan_frame(self, _frame: Any, *, degraded: bool = False) -> TextFrameResult:
            return TextFrameResult(
                regions=1,
                patterns={"email": 1},
                detections=(
                    TextRegionDetection(
                        bounding_box=(30.0, 40.0, 50.0, 12.0),
                        categories=("email",),
                        confidence=0.97,
                    ),
                ),
            )

    root = make_folder(tmp_path / "events")
    write_video(root / "private-recording.mp4")
    report = run_scan(
        root,
        face_detector=EventDetector(1),
        text="auto",
        text_scanner=EventTextScanner(),
        ocr_max_frames=1,
    )

    assert report.schema_version == "0.7.0"
    assert len(report.events) >= 2
    face_event = next(event for event in report.events if event.category == "face")
    text_event = next(event for event in report.events if event.category == "sensitive_text")
    assert face_event.bounding_box.x == 12.0
    assert face_event.bounding_box.width == 24.0
    assert face_event.confidence == pytest.approx(0.93)
    assert face_event.timestamp_seconds is not None
    assert face_event.frame_index >= 0
    assert text_event.signals == ("email",)
    assert text_event.bounding_box.height == 12.0
    serialized = report.model_dump_json()
    assert "private-recording.mp4" not in serialized
    assert "example" not in serialized
    assert report.events_truncated is False
    markdown = render_markdown(report)
    assert "## Detection events" in markdown
    assert face_event.event_id[:8] in markdown
    from lethe.scan.html import render_html

    html_report = render_html(report)
    assert "## Detection events" not in html_report
    assert "sensitive_text" in html_report
    assert "private-recording.mp4" not in html_report
    assert "example" not in html_report


def test_detection_event_rejects_invalid_geometry_and_confidence() -> None:
    from pydantic import ValidationError

    from lethe.scan.models import DetectionBoundingBox, DetectionEvent

    with pytest.raises(ValidationError):
        DetectionBoundingBox(x=0, y=0, width=0, height=10)

    with pytest.raises(ValidationError):
        DetectionEvent(
            event_id="event-1",
            path_id="a" * 64,
            category="face",
            frame_index=0,
            bounding_box={"x": 0, "y": 0, "width": 10, "height": 10},
            frame_width=100,
            frame_height=100,
            confidence=1.2,
            detector="test",
            detector_version="1",
        )


def test_detections_are_reported_with_counts_only(tmp_path: Path) -> None:
    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4")
    report = run_scan(root, face_detector=FakeDetector(2))
    video = report.videos[0]
    assert video.face_outcome == "detections"
    assert video.max_faces_in_frame == 2
    assert video.frames_with_faces == len(video.sampled_frame_indices)
    assert report.summary.overall == "findings_detected"
    # The report holds only counts and indices: no image payloads of any kind.
    assert set(video.model_dump()) == {
        "path_id", "readable", "sampling_complete", "planned_sample_count",
        "face_frames_examined", "quality_frames_examined", "scan_error", "width", "height",
        "fps", "frame_count", "duration_seconds", "sampled_frame_indices", "has_audio",
        "metadata_keys", "sensitive_metadata_keys", "face_outcome", "frames_with_faces",
        "total_face_detections", "max_faces_in_frame", "frames_low_light", "frames_low_contrast",
        "frames_blurry", "frames_glare", "quality_limited", "text_outcome",
        "text_frames_examined", "frames_with_text", "max_text_regions_in_frame",
        "text_pattern_counts",
    }
    assert "a.mp4" not in report.model_dump_json()
    assert video.sampling_complete is True


def test_no_detection_is_never_called_clean(tmp_path: Path) -> None:
    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4")
    report = run_scan(root, face_detector=FakeDetector(0), metadata=False)
    assert report.videos[0].face_outcome == "no_detection_in_sample"
    assert report.summary.overall == "incomplete"  # metadata scanner did not run
    full = run_scan(root, face_detector=FakeDetector(0))
    assert full.summary.overall == "no_detections_in_sample"
    assert "NOT a clean bill of health" in render_markdown(full)


def test_unreadable_video_makes_scan_incomplete(tmp_path: Path) -> None:
    root = make_folder(tmp_path / "ds")
    (root / "broken.mp4").write_bytes(b"not a video")
    report = run_scan(root, face_detector=FakeDetector(0))
    assert report.videos[0].readable is False
    assert report.videos[0].face_outcome == "unreadable"
    assert report.summary.overall == "incomplete"
    assert report.summary.complete is False


def test_dataset_without_videos(tmp_path: Path) -> None:
    root = make_folder(tmp_path / "ds")
    summary = run_scan(root, face_detector=FakeDetector(0)).summary
    assert summary.overall == "no_media_found"
    assert summary.complete is False


def test_sampling_respects_policy(tmp_path: Path) -> None:
    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4", frames=100)
    policy = SamplingPolicy(interval_seconds=1, min_frames_per_video=2, max_frames_per_video=4)
    report = run_scan(root, policy=policy, face_detector=FakeDetector(0))
    assert len(report.videos[0].sampled_frame_indices) == 4


def test_demo_dataset_finds_real_face_and_location_tag(tmp_path: Path) -> None:
    pytest.importorskip("skimage")
    dataset = create_demo_dataset(tmp_path / "demo")
    report = run_scan(dataset)
    by_name = {
        name: next(v for v in report.videos if v.path_id == path_identifier(name, report.path_salt))
        for name in (
            "clip_with_face.mp4", "clip_plain.mp4", "clip_geotagged.mp4",
            "clip_dark_face.mp4", "clip_screen_text.mp4",
        )
    }
    assert len(report.videos) == 5
    assert by_name["clip_with_face.mp4"].face_outcome == "detections"
    assert by_name["clip_dark_face.mp4"].face_outcome == "detections"  # robust mode
    assert by_name["clip_plain.mp4"].face_outcome == "no_detection_in_sample"
    assert by_name["clip_geotagged.mp4"].sensitive_metadata_keys
    assert by_name["clip_dark_face.mp4"].frames_low_light > 0
    assert "clip_with_face.mp4" not in report.model_dump_json()
    assert report.summary.videos_with_sensitive_metadata == 1
    assert report.summary.videos_with_face_detections == 2
    # values of tags must never be stored
    assert "+00.0000" not in report.model_dump_json()


def test_robust_detector_recovers_face_from_enhanced_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrightnessDetector:
        name = "brightness-test"
        version = "1"
        parameters: ClassVar[dict[str, str | int | float]] = {}

        def detect_faces(self, frame: Any) -> tuple[FaceDetection, ...]:
            if float(frame.mean()) >= 50.0:
                return (FaceDetection(10.0, 10.0, 30.0, 30.0, 0.95),)
            return ()

        def count_faces(self, frame: Any) -> int:
            return len(self.detect_faces(frame))

    monkeypatch.setattr(
        RobustFaceDetector,
        "_variant",
        lambda self, name, frame: (
            np.full_like(frame, 100) if name == "clahe_gamma" else None
        ),
    )
    frame = np.full((64, 64, 3), 20, dtype=np.uint8)
    base = BrightnessDetector()
    assert base.detect_faces(frame) == ()

    robust = RobustFaceDetector(base)
    detections = robust.detect_faces(frame)

    assert len(detections) == 1
    assert detections[0].confidence == pytest.approx(0.95)


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("location", True),
        ("com.apple.quicktime.location.ISO6709", True),
        ("creation_time", True),
        ("com.apple.quicktime.model", True),
        ("encoder", False),
        ("handler_name", False),
    ],
)
def test_sensitive_key_detection(key: str, expected: bool) -> None:
    assert is_sensitive_key(key) is expected


def test_sampling_policy_rejects_minimum_above_maximum() -> None:
    with pytest.raises(ValueError, match="cannot exceed"):
        SamplingPolicy(min_frames_per_video=5, max_frames_per_video=4)


def test_partial_decode_marks_face_scanner_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from lethe.scan import runner

    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4")
    monkeypatch.setattr(
        runner,
        "_scan_frames",
        lambda *_args, **_kwargs: {
            "readable": True,
            "sampling_complete": False,
            "planned_sample_count": 3,
            "sampled_frame_indices": (4, 14),
            "face_counts": [0, 0],
        },
    )
    report = run_scan(root, face_detector=FakeDetector(0), metadata=False)
    assert report.videos[0].readable is True
    assert report.videos[0].sampling_complete is False
    assert report.scanners[0].status == "partial"
    assert report.summary.complete is False


def test_dataset_mutation_during_scan_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from lethe.scan import runner

    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4")
    original = runner.build_inventory
    calls = 0

    def changing_inventory(*args: Any, **kwargs: Any):
        nonlocal calls
        calls += 1
        result = original(*args, **kwargs)
        if calls == 1:
            (root / "new-file.txt").write_text("changed during scan", encoding="utf-8")
        return result

    monkeypatch.setattr(runner, "build_inventory", changing_inventory)
    report = run_scan(root, face_detector=FakeDetector(0), metadata=False)
    assert report.dataset_stable is False
    assert report.scanners[0].status == "partial"
    assert report.summary.complete is False


def test_face_detector_exception_is_reported_as_failed(tmp_path: Path) -> None:
    class DetectorCrash(Exception):
        pass

    class BrokenDetector:
        name = "broken"
        version = "test"
        parameters: ClassVar[dict[str, str | int | float]] = {}

        def count_faces(self, frame: Any) -> int:
            raise DetectorCrash("synthetic detector failure")

    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4")
    report = run_scan(root, face_detector=BrokenDetector(), metadata=False)
    assert report.scanners[0].status == "failed"
    assert "DetectorCrash" in (report.scanners[0].detail or "")
    assert report.videos[0].face_outcome == "failed"
    assert report.summary.complete is False


def test_unexpected_metadata_scanner_exception_is_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lethe.scan import runner

    root = make_folder(tmp_path / "ds")
    write_video(root / "a.mp4")

    class MetadataCrash(Exception):
        pass

    def broken_metadata(_path: Path):
        raise MetadataCrash("synthetic metadata failure")

    monkeypatch.setattr(runner, "inspect_container", broken_metadata)
    report = run_scan(root, faces=False, metadata=True)
    assert report.scanners[1].status == "failed"
    assert "MetadataCrash" in (report.scanners[1].detail or "")
    assert report.summary.complete is False


def test_legacy_scan_report_v0_2_remains_readable(tmp_path: Path) -> None:
    root = make_folder(tmp_path / "legacy")
    write_video(root / "clip.mp4")
    payload = run_scan(root, face_detector=FakeDetector(0)).model_dump(mode="json")
    payload["schema_version"] = "0.2.0"
    payload.pop("tabular_files", None)
    parsed = ScanReport.model_validate(payload)
    assert parsed.schema_version == "0.2.0"
    assert parsed.tabular_files == ()


def test_all_frames_scans_every_decodable_frame_with_each_enabled_scanner(
    tmp_path: Path,
) -> None:
    from lethe.scan.ocr import TextFrameResult

    class CountingTextScanner:
        name = "counting-ocr"
        version = "1"
        parameters: ClassVar[dict[str, str | int | float]] = {}

        def __init__(self) -> None:
            self.calls = 0

        def scan_frame(self, _frame: Any, *, degraded: bool = False) -> TextFrameResult:
            self.calls += 1
            return TextFrameResult(regions=0, patterns={})

    root = make_folder(tmp_path / "all-frames")
    write_video(root / "clip.mp4", frames=30)
    ocr_scanner = CountingTextScanner()
    report = run_scan(
        root,
        policy=SamplingPolicy(
            all_frames=True, min_frames_per_video=1, max_frames_per_video=1
        ),
        face_detector=FakeDetector(0),
        text="on",
        text_scanner=ocr_scanner,
        ocr_max_frames=1,
    )

    video = report.videos[0]
    assert video.sampling_complete is True
    assert video.planned_sample_count == 30
    assert len(video.sampled_frame_indices) == 30
    assert video.face_frames_examined == 30
    assert video.quality_frames_examined == 30
    assert video.text_frames_examined == 30
    assert ocr_scanner.calls == 30
    assert report.summary.sampled_frame_coverage == 1.0
    assert report.summary.face_frame_coverage == 1.0
    assert report.summary.quality_frame_coverage == 1.0
    assert report.summary.text_frame_coverage == 1.0


def test_audio_stream_and_ordinary_text_are_not_sensitive_findings() -> None:
    from lethe.scan.models import ScannerResult, VideoResult, summarize

    video = VideoResult(
        path_id="a" * 64,
        readable=True,
        sampling_complete=True,
        planned_sample_count=1,
        face_frames_examined=1,
        quality_frames_examined=1,
        frame_count=1,
        sampled_frame_indices=(0,),
        has_audio=True,
        face_outcome="no_detection_in_sample",
        text_outcome="text_detected",
        text_frames_examined=1,
        frames_with_text=1,
        text_pattern_counts={},
    )
    scanners = (
        ScannerResult(name="face-detection", version="test", status="completed"),
        ScannerResult(name="container-metadata", version="test", status="completed"),
        ScannerResult(name="frame-quality", version="test", status="completed"),
        ScannerResult(name="ocr-text", version="test", status="completed"),
    )

    summary = summarize((video,), scanners)

    assert summary.videos_with_audio == 1
    assert summary.videos_with_text == 1
    assert summary.videos_with_sensitive_text == 0
    assert summary.overall == "no_detections_in_sample"
    assert summary.complete is True


def test_sensitive_text_pattern_is_a_sensitive_finding() -> None:
    from lethe.scan.models import ScannerResult, VideoResult, summarize

    video = VideoResult(
        path_id="b" * 64,
        readable=True,
        sampling_complete=True,
        planned_sample_count=1,
        face_frames_examined=1,
        quality_frames_examined=1,
        frame_count=1,
        sampled_frame_indices=(0,),
        face_outcome="no_detection_in_sample",
        text_outcome="text_detected",
        text_frames_examined=1,
        frames_with_text=1,
        text_pattern_counts={"email": 1},
    )
    scanners = (
        ScannerResult(name="face-detection", version="test", status="completed"),
        ScannerResult(name="container-metadata", version="test", status="completed"),
        ScannerResult(name="frame-quality", version="test", status="completed"),
        ScannerResult(name="ocr-text", version="test", status="completed"),
    )

    assert summarize((video,), scanners).overall == "findings_detected"


def test_scan_streams_all_events_beyond_per_video_and_report_bounds(tmp_path: Path) -> None:
    from lethe.scan.faces import FaceDetection

    class ManyFacesDetector(FakeDetector):
        def detect_faces(self, _frame: Any) -> tuple[FaceDetection, ...]:
            return tuple(
                FaceDetection(float(index % 120), 10.0, 8.0, 8.0, 0.9)
                for index in range(400)
            )

    root = make_folder(tmp_path / "large-event-stream")
    write_video(root / "many-faces.mp4", frames=30)
    streamed = []
    report = run_scan(
        root,
        policy=SamplingPolicy(
            all_frames=True, min_frames_per_video=1, max_frames_per_video=1
        ),
        face_detector=ManyFacesDetector(0),
        metadata=False,
        event_callback=streamed.append,
    )

    assert len(streamed) == 12_000
    assert report.events_total_count == 12_000
    assert len(report.events) == 10_000
    assert report.events_truncated is True
    assert report.videos[0].total_face_detections == 12_000



def test_event_stream_write_error_aborts_scan(tmp_path: Path) -> None:
    from lethe.scan.faces import FaceDetection

    class OneFaceDetector(FakeDetector):
        def detect_faces(self, _frame: Any) -> tuple[FaceDetection, ...]:
            return (FaceDetection(10.0, 10.0, 20.0, 20.0, 0.9),)

    root = make_folder(tmp_path / "event-stream-error")
    write_video(root / "clip.mp4")

    def broken_writer(_event: Any) -> None:
        raise OSError("disk full")

    with pytest.raises(OSError, match="Detection event export failed"):
        run_scan(root, face_detector=OneFaceDetector(0), event_callback=broken_writer)
