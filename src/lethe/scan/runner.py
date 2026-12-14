"""Scan orchestration: inventory, sampling, scanners, report."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from lethe import __version__
from lethe.core.errors import LetheError, MediaDependencyError
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory, inventory_digest
from lethe.inventory.digest import path_identifier
from lethe.scan._deps import import_av, import_cv2
from lethe.scan.faces import FaceDetector, RobustFaceDetector, create_face_detector
from lethe.scan.metadata import ContainerInfo, inspect_container
from lethe.scan.models import (
    DetectionBoundingBox,
    DetectionEvent,
    ReportDataset,
    SamplingPolicy,
    ScannerResult,
    ScanReport,
    VideoResult,
    summarize,
)
from lethe.scan.ocr import TextFrameResult, TextScanner
from lethe.scan.quality import (
    BLUR_LAPLACIAN_VARIANCE,
    DARK_MEAN_LUMA,
    GLARE_MIN_FRACTION,
    LOW_CONTRAST_STD,
    QUALITY_LIMITED_SHARE,
    analyze_frame,
)
from lethe.scan.sampling import sample_indices
from lethe.scan.tabular import scan_parquet_files

VIDEO_EXTENSIONS = frozenset({".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"})
MAX_DETECTION_EVENTS = 10_000
MAX_EVENTS_PER_VIDEO = 1_000
Progress = Callable[[int, int, str], None]
TextMode = Literal["auto", "on", "off"]


class TextScannerLike(Protocol):
    name: str
    version: str
    parameters: dict[str, str | int | float]

    def scan_frame(self, frame: Any, *, degraded: bool = False) -> TextFrameResult: ...


def _pick_evenly(items: list[int], limit: int) -> set[int]:
    if limit <= 0 or not items:
        return set()
    if len(items) <= limit:
        return set(items)
    return {items[(2 * i + 1) * len(items) // (2 * limit)] for i in range(limit)}


def _scan_frames(
    cv2: Any,
    path: Path,
    policy: SamplingPolicy,
    detector: FaceDetector | None,
    text_scanner: TextScannerLike | None = None,
    ocr_max_frames: int = 8,
) -> dict[str, Any]:
    """Decode every planned sample and report incomplete reads explicitly."""
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            return {"readable": False, "sampling_complete": False, "planned_sample_count": 0}
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        known_count = count if count > 0 else None
        known_fps = fps if fps > 0 else None
        if policy.all_frames:
            if known_count is None or known_count <= 0:
                return {
                    "readable": False,
                    "sampling_complete": False,
                    "planned_sample_count": 0,
                    "scan_error": "Exhaustive scanning requires a reliable reported frame count.",
                }
            wanted = range(known_count)
            wanted_set = None
        else:
            wanted = sample_indices(known_count, known_fps, policy)
            wanted_set = set(wanted)
        if not wanted:
            return {"readable": False, "sampling_complete": False, "planned_sample_count": 0}
        last = wanted[-1]
        sampled: list[int] = []
        face_counts: list[int] = []
        face_detections: list[dict[str, Any]] = []
        text_detections: list[dict[str, Any]] = []
        events_truncated = False
        active_detector = detector
        face_error: str | None = None
        active_text = text_scanner
        text_error: str | None = None
        ocr_indices = None if policy.all_frames else _pick_evenly(list(wanted), ocr_max_frames)
        quality = {"low_light": 0, "low_contrast": 0, "blurry": 0, "glare": 0, "degraded": 0}
        text_frames_examined = 0
        text_regions: list[int] = []
        text_patterns: dict[str, int] = {}
        index = 0
        while index <= last:
            if not capture.grab():
                break
            if wanted_set is None or index in wanted_set:
                ok, frame = capture.retrieve()
                if ok:
                    sampled.append(index)
                    frame_quality = analyze_frame(cv2, frame)
                    quality["low_light"] += frame_quality.low_light
                    quality["low_contrast"] += frame_quality.low_contrast
                    quality["blurry"] += frame_quality.blurry
                    quality["glare"] += frame_quality.glare
                    quality["degraded"] += frame_quality.degraded
                    if active_text is not None and (ocr_indices is None or index in ocr_indices):
                        try:
                            found = active_text.scan_frame(frame, degraded=frame_quality.degraded)
                            text_frames_examined += 1
                            text_regions.append(found.regions)
                            for key, value in found.patterns.items():
                                text_patterns[key] = text_patterns.get(key, 0) + value
                            for detection in getattr(found, "detections", ()):
                                if len(face_detections) + len(text_detections) >= MAX_EVENTS_PER_VIDEO:
                                    events_truncated = True
                                    break
                                text_detections.append(
                                    {
                                        "frame_index": index,
                                        "bounding_box": detection.bounding_box,
                                        "signals": detection.categories,
                                        "confidence": detection.confidence,
                                    }
                                )
                        except Exception as exc:  # noqa: BLE001 - isolate third-party OCR failures
                            text_error = type(exc).__name__
                            active_text = None
                    if active_detector is not None:
                        try:
                            detect_method = getattr(active_detector, "detect_faces", None)
                            if callable(detect_method):
                                detections = tuple(detect_method(frame))
                                face_counts.append(len(detections))
                                for detection in detections:
                                    if (
                                        len(face_detections) + len(text_detections)
                                        >= MAX_EVENTS_PER_VIDEO
                                    ):
                                        events_truncated = True
                                        break
                                    face_detections.append(
                                        {
                                            "frame_index": index,
                                            "bounding_box": (
                                                detection.x,
                                                detection.y,
                                                detection.width,
                                                detection.height,
                                            ),
                                            "confidence": detection.confidence,
                                        }
                                    )
                            else:
                                face_counts.append(active_detector.count_faces(frame))
                        except Exception as exc:  # noqa: BLE001 - isolate third-party face detector failures
                            face_error = type(exc).__name__
                            active_detector = None
            index += 1

        readable = bool(sampled)
        extra_frame_detected = False
        if policy.all_frames and len(sampled) == len(wanted):
            # Detect containers whose reported frame count understates the decodable stream.
            extra_frame_detected = bool(capture.grab())
        sampling_complete = (
            readable and len(sampled) == len(wanted) and not extra_frame_detected
        )
        if not readable:
            return {
                "readable": False,
                "sampling_complete": False,
                "planned_sample_count": len(wanted),
                "width": width or None,
                "height": height or None,
                "fps": known_fps,
                "frame_count": known_count,
                "scan_error": "No planned frames could be decoded.",
            }
        return {
            "readable": True,
            "sampling_complete": sampling_complete,
            "planned_sample_count": len(wanted),
            "extra_frame_detected": extra_frame_detected,
            "scan_error": (
                "Container reports fewer frames than were decodable."
                if extra_frame_detected
                else (
                    (
                        "Decoder stopped before all reported frames were retrieved."
                        if policy.all_frames
                        else "Decoder stopped before all planned sample frames were retrieved."
                    )
                    if not sampling_complete
                    else None
                )
            ),
            "width": width or None,
            "height": height or None,
            "fps": known_fps,
            "frame_count": known_count,
            "duration_seconds": (
                round(known_count / known_fps, 3) if known_count and known_fps else None
            ),
            "sampled_frame_indices": tuple(sampled),
            "face_counts": face_counts,
            "face_detections": face_detections,
            "text_detections": text_detections,
            "events_truncated": events_truncated,
            "face_error": face_error,
            "quality": quality,
            "text_frames_examined": text_frames_examined,
            "text_regions": text_regions,
            "text_patterns": text_patterns,
            "text_error": text_error,
        }
    except cv2.error:
        return {"readable": False, "sampling_complete": False, "planned_sample_count": 0}
    finally:
        capture.release()


def run_scan(
    root: str | Path,
    *,
    policy: SamplingPolicy | None = None,
    faces: bool = True,
    metadata: bool = True,
    face_detector: FaceDetector | None = None,
    face_model: Literal["auto", "haar", "yunet"] = "auto",
    face_model_path: Path | None = None,
    progress: Progress | None = None,
    tabular: bool = True,
    robust: bool = True,
    text: TextMode = "off",
    text_scanner: TextScannerLike | None = None,
    ocr_max_frames: int = 8,
) -> ScanReport:
    policy = policy or SamplingPolicy()
    cv2 = import_cv2()
    descriptor = detect_dataset(root)
    inventory = build_inventory(descriptor.root, hash_files=True)
    videos_entries = [e for e in inventory if Path(e.path).suffix.lower() in VIDEO_EXTENSIONS]
    path_salt = uuid.uuid4().hex
    tabular_result: ScannerResult | None = None
    tabular_files = ()
    if descriptor.format == "lerobot":
        if tabular:
            tabular_result, tabular_files = scan_parquet_files(
                descriptor.root, inventory, path_salt=path_salt
            )
        else:
            tabular_result = ScannerResult(
                name="parquet-tabular", version="-", status="not_run",
                detail="Disabled by user.",
            )

    if not faces:
        face_result = ScannerResult(
            name="face-detection", version="-", status="not_run", detail="Disabled by user."
        )
        detector = None
    else:
        try:
            detector = face_detector or create_face_detector(face_model, face_model_path)
            if face_detector is None and robust:
                detector = RobustFaceDetector(detector)
            face_result = ScannerResult(
                name="face-detection",
                version=f"{detector.name}@{detector.version}",
                status="completed",
                parameters=dict(detector.parameters),
            )
        except MediaDependencyError as exc:
            detector = None
            face_result = ScannerResult(
                name="face-detection", version="-", status="unavailable", detail=str(exc)
            )

    active_text: TextScannerLike | None = None
    if text == "off":
        text_result = ScannerResult(
            name="ocr-text", version="-", status="not_run", detail="Disabled by user."
        )
    else:
        try:
            active_text = text_scanner or TextScanner()
            text_result = ScannerResult(
                name="ocr-text",
                version=f"{active_text.name}@{active_text.version}",
                status="completed",
                parameters={
                    **active_text.parameters,
                    "max_frames_per_video": "all" if policy.all_frames else ocr_max_frames,
                },
            )
        except MediaDependencyError as exc:
            if text == "on":
                raise
            text_result = ScannerResult(
                name="ocr-text", version="-", status="unavailable", detail=str(exc)
            )

    quality_result = ScannerResult(
        name="frame-quality",
        version="lethe-1",
        status="completed",
        parameters={
            "dark_mean_luma": DARK_MEAN_LUMA,
            "low_contrast_std": LOW_CONTRAST_STD,
            "blur_laplacian_variance": BLUR_LAPLACIAN_VARIANCE,
            "glare_min_fraction": GLARE_MIN_FRACTION,
            "limited_share": QUALITY_LIMITED_SHARE,
        },
    )

    if not metadata:
        meta_result = ScannerResult(
            name="container-metadata", version="-", status="not_run", detail="Disabled by user."
        )
        meta_enabled = False
    else:
        try:
            meta_result = ScannerResult(
                name="container-metadata",
                version=f"pyav-{import_av().__version__}",
                status="completed",
            )
            meta_enabled = True
        except MediaDependencyError as exc:
            meta_result = ScannerResult(
                name="container-metadata", version="-", status="unavailable", detail=str(exc)
            )
            meta_enabled = False

    results: list[VideoResult] = []
    detection_events: list[DetectionEvent] = []
    events_truncated = False
    meta_failures = 0
    meta_unexpected_failures = 0
    incomplete_decodes = 0
    for number, entry in enumerate(videos_entries, start=1):
        if progress:
            progress(number, len(videos_entries), entry.path)
        path = descriptor.root / entry.path
        frames = _scan_frames(cv2, path, policy, detector, active_text, ocr_max_frames)
        info: ContainerInfo | None = None
        if meta_enabled:
            try:
                info = inspect_container(path)
            except Exception as exc:  # noqa: BLE001 - isolate media parser failures
                meta_unexpected_failures += 1
                meta_error_type = type(exc).__name__
            else:
                if info is None:
                    meta_failures += 1

        if frames.get("face_error") and face_result.status == "completed":
            face_result = face_result.model_copy(
                update={
                    "status": "failed",
                    "detail": f"Face detector raised {frames['face_error']}; remaining face checks were stopped.",
                }
            )
            detector = None

        if frames.get("text_error") and text_result.status == "completed":
            text_result = text_result.model_copy(
                update={
                    "status": "failed",
                    "detail": f"OCR raised {frames['text_error']}; remaining text checks were stopped.",
                }
            )
            active_text = None

        readable = bool(frames["readable"])
        sampling_complete = bool(frames.get("sampling_complete", False))
        if not readable or not sampling_complete:
            incomplete_decodes += 1
        counts: list[int] = frames.get("face_counts", [])
        if face_result.status != "completed":
            if face_result.status == "unavailable":
                outcome = "unavailable"
            elif face_result.status == "failed":
                outcome = "failed"
            else:
                outcome = "not_run"
        elif not readable:
            outcome = "unreadable"
        elif any(counts):
            outcome = "detections"
        else:
            outcome = "no_detection_in_sample"
        quality = frames.get("quality", {})
        sampled_total = len(frames.get("sampled_frame_indices", ()))
        limited = bool(
            sampled_total and quality.get("degraded", 0) / sampled_total >= QUALITY_LIMITED_SHARE
        )
        text_regions = frames.get("text_regions", [])
        if text_result.status in ("unavailable", "failed", "not_run"):
            text_outcome = text_result.status
        elif not readable:
            text_outcome = "unreadable"
        elif any(text_regions):
            text_outcome = "text_detected"
        else:
            text_outcome = "no_text_in_sample"
        video_path_id = path_identifier(entry.path, path_salt)
        events_truncated = events_truncated or bool(frames.get("events_truncated", False))
        face_identity = face_result.version.split("@", 1)
        face_name = (
            face_identity[0] if len(face_identity) == 2 else "face-detector"
        )
        face_version = (
            face_identity[1] if len(face_identity) == 2 else face_result.version
        )
        for record in frames.get("face_detections", ()):
            for detection in (record,):
                if len(detection_events) >= MAX_DETECTION_EVENTS:
                    events_truncated = True
                    break
                x, y, box_width, box_height = detection["bounding_box"]
                frame_width = frames.get("width")
                frame_height = frames.get("height")
                if box_width <= 0 or box_height <= 0 or not frame_width or not frame_height:
                    continue
                x = max(0.0, min(float(frame_width), float(x)))
                y = max(0.0, min(float(frame_height), float(y)))
                box_width = max(0.0, min(float(frame_width) - x, float(box_width)))
                box_height = max(0.0, min(float(frame_height) - y, float(box_height)))
                if box_width <= 0 or box_height <= 0:
                    continue
                frame_index = int(detection["frame_index"])
                fps = frames.get("fps")
                detection_events.append(
                    DetectionEvent(
                        event_id=str(uuid.uuid4()),
                        path_id=video_path_id,
                        category="face",
                        frame_index=frame_index,
                        timestamp_seconds=round(frame_index / fps, 6) if fps else None,
                        bounding_box=DetectionBoundingBox(
                            x=x,
                            y=y,
                            width=box_width,
                            height=box_height,
                        ),
                        frame_width=frame_width,
                        frame_height=frame_height,
                        confidence=detection.get("confidence"),
                        detector=face_name,
                        detector_version=face_version,
                    )
                )
            if len(detection_events) >= MAX_DETECTION_EVENTS:
                break
        text_identity = text_result.version.split("@", 1)
        text_name = text_identity[0] if len(text_identity) == 2 else "ocr-text"
        text_version = (
            text_identity[1] if len(text_identity) == 2 else text_result.version
        )
        for detection in frames.get("text_detections", ()):
            if len(detection_events) >= MAX_DETECTION_EVENTS:
                events_truncated = True
                break
            x, y, box_width, box_height = detection["bounding_box"]
            frame_width = frames.get("width")
            frame_height = frames.get("height")
            if box_width <= 0 or box_height <= 0 or not frame_width or not frame_height:
                continue
            x = max(0.0, min(float(frame_width), float(x)))
            y = max(0.0, min(float(frame_height), float(y)))
            box_width = max(0.0, min(float(frame_width) - x, float(box_width)))
            box_height = max(0.0, min(float(frame_height) - y, float(box_height)))
            if box_width <= 0 or box_height <= 0:
                continue
            frame_index = int(detection["frame_index"])
            fps = frames.get("fps")
            detection_events.append(
                DetectionEvent(
                    event_id=str(uuid.uuid4()),
                    path_id=video_path_id,
                    category="sensitive_text",
                    signals=tuple(detection["signals"]),
                    frame_index=frame_index,
                    timestamp_seconds=round(frame_index / fps, 6) if fps else None,
                    bounding_box=DetectionBoundingBox(
                        x=x,
                        y=y,
                        width=box_width,
                        height=box_height,
                    ),
                    frame_width=frame_width,
                    frame_height=frame_height,
                    confidence=detection.get("confidence"),
                    detector=text_name,
                    detector_version=text_version,
                )
            )
        results.append(
            VideoResult(
                path_id=video_path_id,
                readable=readable,
                sampling_complete=sampling_complete,
                planned_sample_count=frames.get("planned_sample_count", 0),
                face_frames_examined=len(counts),
                quality_frames_examined=sampled_total,
                scan_error=frames.get("scan_error"),
                width=frames.get("width"),
                height=frames.get("height"),
                fps=frames.get("fps"),
                frame_count=frames.get("frame_count"),
                duration_seconds=frames.get("duration_seconds"),
                sampled_frame_indices=frames.get("sampled_frame_indices", ()),
                has_audio=info.has_audio if info else None,
                metadata_keys=info.metadata_keys if info else (),
                sensitive_metadata_keys=info.sensitive_metadata_keys if info else (),
                face_outcome=outcome,
                frames_with_faces=sum(1 for c in counts if c > 0),
                total_face_detections=sum(counts),
                max_faces_in_frame=max(counts, default=0),
                frames_low_light=quality.get("low_light", 0),
                frames_low_contrast=quality.get("low_contrast", 0),
                frames_blurry=quality.get("blurry", 0),
                frames_glare=quality.get("glare", 0),
                quality_limited=limited,
                text_outcome=text_outcome,
                text_frames_examined=frames.get("text_frames_examined", 0),
                frames_with_text=sum(1 for r in text_regions if r > 0),
                max_text_regions_in_frame=max(text_regions, default=0),
                text_pattern_counts=dict(frames.get("text_patterns", {})),
            )
        )

    if face_result.status == "completed" and incomplete_decodes:
        face_result = face_result.model_copy(
            update={
                "status": "partial",
                "detail": (
                    f"{incomplete_decodes} video(s) were unreadable or did not yield "
                    "every planned sample."
                ),
            }
        )
    if text_result.status == "completed" and incomplete_decodes:
        text_result = text_result.model_copy(
            update={
                "status": "partial",
                "detail": f"{incomplete_decodes} video(s) were unreadable or incompletely sampled.",
            }
        )
    if meta_result.status == "completed" and meta_unexpected_failures:
        meta_result = meta_result.model_copy(
            update={
                "status": "failed",
                "detail": f"Metadata scanner raised {meta_error_type}; affected containers were not inspected.",
            }
        )
    elif meta_result.status == "completed" and meta_failures:
        meta_result = meta_result.model_copy(
            update={"status": "partial", "detail": f"{meta_failures} container(s) unreadable."}
        )

    # A before/after inventory comparison detects files added, removed, or modified
    # during the scan. It cannot detect a file changed and then restored byte-for-byte.
    dataset_stable = True
    try:
        after_inventory = build_inventory(descriptor.root, hash_files=True)
        dataset_stable = inventory_digest(inventory) == inventory_digest(after_inventory)
    except (LetheError, OSError, ValueError):
        dataset_stable = False
    if not dataset_stable:
        stability_results = [
            ("face", face_result), ("metadata", meta_result), ("text", text_result)
        ]
        if tabular_result is not None:
            stability_results.append(("tabular", tabular_result))
        for name, result in stability_results:
            if result.status == "completed":
                updated = result.model_copy(
                    update={
                        "status": "partial",
                        "detail": "Dataset inventory changed during scan; results are not snapshot-consistent.",
                    }
                )
                if name == "face":
                    face_result = updated
                elif name == "metadata":
                    meta_result = updated
                elif name == "text":
                    text_result = updated
                else:
                    tabular_result = updated

    scanners = (face_result, meta_result, quality_result, text_result) + (
        (tabular_result,) if tabular_result else ()
    )
    videos = tuple(results)
    summary = summarize(videos, scanners)
    if any(file.findings for file in tabular_files):
        summary = summary.model_copy(update={"overall": "findings_detected"})
    return ScanReport(
        report_id=str(uuid.uuid4()),
        created_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        lethe_version=__version__,
        dataset=ReportDataset(format=descriptor.format, format_version=descriptor.format_version),
        inventory_sha256=inventory_digest(inventory),
        path_salt=path_salt,
        dataset_stable=dataset_stable,
        file_count=len(inventory),
        sampling=policy,
        scanners=scanners,
        videos=videos,
        tabular_files=tabular_files,
        events=tuple(detection_events),
        events_truncated=events_truncated,
        summary=summary,
    )
