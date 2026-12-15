"""Versioned scan report contract.

Reports contain opaque, report-scoped file identifiers rather than raw paths.
They store counts and metadata key names only, never media payloads or tag values.
"""

from typing import Any, Literal

from pydantic import Field, model_validator

from lethe.core.strict import StrictModel

Sha256 = Field(pattern=r"^[a-f0-9]{64}$")

ScannerStatus = Literal["completed", "partial", "unavailable", "failed", "not_run"]
FaceOutcome = Literal["detections", "no_detection_in_sample", "unavailable", "unreadable", "failed", "not_run"]
TextOutcome = Literal[
    "text_detected", "no_text_in_sample", "unavailable", "unreadable", "failed", "not_run"
]
Overall = Literal["findings_detected", "incomplete", "no_detections_in_sample", "no_media_found"]

# Scanners whose absence does not by itself make a scan "incomplete". A partial or failed run
# of an optional scanner still does.
OPTIONAL_SCANNERS = frozenset({"ocr-text"})

DEFAULT_LIMITATIONS: tuple[str, ...] = (
    (
        "Face detection runs on selected frames; --all-frames can inspect every reported frame, "
        "but no detection does not prove that a video contains no faces."
    ),
    (
        "Face detection can miss small, profile, occluded, masked or motion-blurred faces; "
        "recall depends on the selected model and sampling policy. Enhancement variants "
        "(low-light, sharpen, upscale, rotation) improve recall on some hard frames but give "
        "no guarantee, and counts from variants are lower bounds."
    ),
    (
        "Frame quality (low light, low contrast, blur, glare) is measured per inspected frame; a "
        "video with mostly degraded frames is marked quality-limited and its negative results "
        "are not reliable. Reflections of people in mirrors or glass are not detected as such."
    ),
    "Audio is detected as a stream only; speech content is not analysed.",
    "Metadata inspection lists tag key names only; tag values are not stored in this report.",
    "File identifiers are salted hashes of relative paths; they are not reversible by this report.",
    "Parquet scanning checks schema labels and selected string patterns only; it does not infer identity from numeric trajectories.",
    "Motion and robot-control columns are flagged for review, not classified as personal data by themselves.",
    "Parquet values are streamed in bounded batches; reports contain aggregate counts and column names, never cell values.",
    (
        "OCR (when enabled) reads selected frames; default mode uses a bounded subset per video, "
        "while --all-frames processes every reported frame. OCR can "
        "miss small, blurred, stylised or partially hidden text. Recognised text is never stored; "
        "region counts, pattern labels and frame-local boxes are reported; recognized text is discarded."
    ),
    (
        "Licence plates are flagged only as plate-like strings found by OCR; there is no "
        "dedicated plate detector, and no object-level or scene-level privacy scanning."
    ),
    "This report is evidence of what was inspected, not a privacy or legal certification.",
)


class SamplingPolicy(StrictModel):
    strategy: Literal["uniform"] = "uniform"
    interval_seconds: float = Field(default=2.0, gt=0)
    min_frames_per_video: int = Field(default=3, ge=1)
    max_frames_per_video: int = Field(default=30, ge=1)
    all_frames: bool = False

    @model_validator(mode="after")
    def validate_frame_bounds(self) -> "SamplingPolicy":
        if self.min_frames_per_video > self.max_frames_per_video:
            raise ValueError("min_frames_per_video cannot exceed max_frames_per_video")
        return self


class ScannerResult(StrictModel):
    name: str
    version: str
    status: ScannerStatus
    detail: str | None = None
    parameters: dict[str, str | int | float] = Field(default_factory=dict)


class VideoResult(StrictModel):
    path_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    readable: bool
    sampling_complete: bool = False
    planned_sample_count: int = Field(default=0, ge=0)
    face_frames_examined: int = Field(default=0, ge=0)
    quality_frames_examined: int = Field(default=0, ge=0)
    scan_error: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    frame_count: int | None = None
    duration_seconds: float | None = None
    sampled_frame_indices: tuple[int, ...] = ()
    has_audio: bool | None = None
    metadata_keys: tuple[str, ...] = ()
    sensitive_metadata_keys: tuple[str, ...] = ()
    face_outcome: FaceOutcome = "not_run"
    frames_with_faces: int = Field(default=0, ge=0)
    total_face_detections: int = Field(default=0, ge=0)
    max_faces_in_frame: int = Field(default=0, ge=0)
    frames_low_light: int = Field(default=0, ge=0)
    frames_low_contrast: int = Field(default=0, ge=0)
    frames_blurry: int = Field(default=0, ge=0)
    frames_glare: int = Field(default=0, ge=0)
    quality_limited: bool = False
    text_outcome: TextOutcome = "not_run"
    text_frames_examined: int = Field(default=0, ge=0)
    frames_with_text: int = Field(default=0, ge=0)
    max_text_regions_in_frame: int = Field(default=0, ge=0)
    text_pattern_counts: dict[str, int] = Field(default_factory=dict)


class ScanSummary(StrictModel):
    overall: Overall
    complete: bool
    videos_total: int = Field(ge=0)
    videos_readable: int = Field(ge=0)
    videos_with_face_detections: int = Field(ge=0)
    videos_with_audio: int = Field(ge=0)
    videos_with_sensitive_metadata: int = Field(ge=0)
    sampled_frame_coverage: float | None = Field(default=None, ge=0, le=1)
    face_frame_coverage: float | None = Field(default=None, ge=0, le=1)
    quality_frame_coverage: float | None = Field(default=None, ge=0, le=1)
    text_frame_coverage: float | None = Field(default=None, ge=0, le=1)
    videos_with_text: int = Field(default=0, ge=0)
    videos_with_sensitive_text: int = Field(default=0, ge=0)
    videos_quality_limited: int = Field(default=0, ge=0)


class ReportDataset(StrictModel):
    format: str
    format_version: str


class TabularFinding(StrictModel):
    column: str
    category: str
    severity: str
    schema_match: bool = False
    value_matches: int = Field(default=0, ge=0)
    note: str


class TabularFileResult(StrictModel):
    path_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    readable: bool
    rows_total: int | None = Field(default=None, ge=0)
    rows_examined: int = Field(default=0, ge=0)
    scan_complete: bool
    columns_inspected: int = Field(default=0, ge=0)
    findings: tuple[TabularFinding, ...] = ()

class DetectionBoundingBox(StrictModel):
    """Axis-aligned pixel coordinates in the original sampled video frame."""

    x: float = Field(ge=0)
    y: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class DetectionEvent(StrictModel):
    """Privacy-safe, frame-local detection evidence; never contains source text or media."""

    event_id: str = Field(min_length=1, max_length=64)
    path_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    modality: Literal["video"] = "video"
    category: Literal["face", "sensitive_text"]
    signals: tuple[str, ...] = ()
    frame_index: int = Field(ge=0)
    timestamp_seconds: float | None = Field(default=None, ge=0)
    bounding_box: DetectionBoundingBox
    frame_width: int = Field(gt=0)
    frame_height: int = Field(gt=0)
    confidence: float | None = Field(default=None, ge=0, le=1)
    detector: str = Field(min_length=1, max_length=128)
    detector_version: str = Field(min_length=1, max_length=128)


class EventJsonlExport(StrictModel):
    """Integrity metadata for a complete newline-delimited detection event stream."""

    file_name: str = Field(min_length=1, max_length=255)
    event_count: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ScanReport(StrictModel):
    schema_version: Literal["0.2.0", "0.3.0", "0.4.0", "0.5.0", "0.6.0", "0.7.0"] = "0.7.0"
    report_id: str
    created_at: str
    lethe_version: str
    dataset: ReportDataset
    inventory_sha256: str = Sha256
    path_salt: str = Field(pattern=r"^[a-f0-9]{32}$")
    dataset_stable: bool = True
    file_count: int = Field(ge=0)
    sampling: SamplingPolicy
    scanners: tuple[ScannerResult, ...]
    videos: tuple[VideoResult, ...]
    tabular_files: tuple[TabularFileResult, ...] = ()
    events: tuple[DetectionEvent, ...] = ()
    events_truncated: bool = False
    events_total_count: int | None = Field(default=None, ge=0)
    events_jsonl_export: EventJsonlExport | None = None
    policy_evaluation: dict[str, Any] | None = None
    summary: ScanSummary
    limitations: tuple[str, ...] = DEFAULT_LIMITATIONS


def summarize(
    videos: tuple[VideoResult, ...], scanners: tuple[ScannerResult, ...]
) -> ScanSummary:
    readable = [v for v in videos if v.readable]
    with_faces = sum(1 for v in videos if v.face_outcome == "detections")
    with_audio = sum(1 for v in videos if v.has_audio)
    with_meta = sum(1 for v in videos if v.sensitive_metadata_keys)
    with_text = sum(1 for v in videos if v.text_outcome == "text_detected")
    with_sensitive_text = sum(1 for v in videos if v.text_pattern_counts)
    quality_limited = sum(1 for v in videos if v.quality_limited)
    complete = (
        bool(videos)
        and all(
            s.status == "completed"
            or (s.name in OPTIONAL_SCANNERS and s.status in ("not_run", "unavailable"))
            for s in scanners
        )
        and len(readable) == len(videos)
        and all(v.sampling_complete for v in videos)
        and not quality_limited
    )

    sampled = sum(len(v.sampled_frame_indices) for v in videos if v.frame_count)
    total = sum(v.frame_count for v in videos if v.frame_count)
    coverage = round(min(1.0, sampled / total), 6) if total else None

    def scanner_coverage(name: str, examined: int) -> float | None:
        status = next((item.status for item in scanners if item.name == name), "not_run")
        if status not in ("completed", "partial", "failed") or not total:
            return None
        return round(min(1.0, examined / total), 6)

    face_examined = sum(v.face_frames_examined for v in videos)
    quality_examined = sum(v.quality_frames_examined for v in videos)
    text_examined = sum(v.text_frames_examined for v in videos)

    if not videos:
        overall: Overall = "no_media_found"
    # Audio-stream presence and ordinary visible text are inventory signals, not
    # sensitive-data findings. Only classified privacy signals affect this status.
    elif with_faces or with_meta or with_sensitive_text:
        overall = "findings_detected"
    elif not complete:
        overall = "incomplete"
    else:
        overall = "no_detections_in_sample"
    return ScanSummary(
        overall=overall,
        complete=complete,
        videos_total=len(videos),
        videos_readable=len(readable),
        videos_with_face_detections=with_faces,
        videos_with_audio=with_audio,
        videos_with_sensitive_metadata=with_meta,
        sampled_frame_coverage=coverage,
        face_frame_coverage=scanner_coverage("face-detection", face_examined),
        quality_frame_coverage=scanner_coverage("frame-quality", quality_examined),
        text_frame_coverage=scanner_coverage("ocr-text", text_examined),
        videos_with_text=with_text,
        videos_with_sensitive_text=with_sensitive_text,
        videos_quality_limited=quality_limited,
    )
