"""Privacy-preserving remediation derivatives from a versioned Scan Report.

This first remediation target emits blurred sampled-frame derivatives. It never
rewrites source media and does not claim to produce a fully anonymized video.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lethe.core.errors import LetheError
from lethe.inventory import build_inventory, hash_file, inventory_digest
from lethe.inventory.digest import path_identifier
from lethe.scan._deps import import_cv2
from lethe.scan.models import DetectionEvent, ScanReport

VIDEO_EXTENSIONS = frozenset({".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"})
BLUR_KERNEL = 51
MANIFEST_NAME = "remediation-manifest.json"
DIGEST_NAME = "remediation-manifest.sha256"

class RemediationError(LetheError):
    """Raised when remediation cannot be performed safely."""

def _blur_region(cv2: Any, frame: Any, box: Any) -> tuple[Any, tuple[int, int, int, int]]:
    height, width = frame.shape[:2]
    x1 = max(0, min(width, int(box.x)))
    y1 = max(0, min(height, int(box.y)))
    x2 = max(x1, min(width, int(box.x + box.width + 0.999)))
    y2 = max(y1, min(height, int(box.y + box.height + 0.999)))
    if x2 <= x1 or y2 <= y1:
        raise RemediationError("Detection bounding box is outside the decoded frame")
    roi = frame[y1:y2, x1:x2]
    kernel_x = min(BLUR_KERNEL, roi.shape[1] if roi.shape[1] % 2 else roi.shape[1] - 1)
    kernel_y = min(BLUR_KERNEL, roi.shape[0] if roi.shape[0] % 2 else roi.shape[0] - 1)
    if kernel_x < 3 or kernel_y < 3:
        scale_w, scale_h = max(1, roi.shape[1] // 8), max(1, roi.shape[0] // 8)
        reduced = cv2.resize(roi, (scale_w, scale_h), interpolation=cv2.INTER_AREA)
        blurred = cv2.resize(reduced, (roi.shape[1], roi.shape[0]), interpolation=cv2.INTER_NEAREST)
    else:
        blurred = cv2.GaussianBlur(roi, (kernel_x, kernel_y), 0)
    output = frame.copy()
    output[y1:y2, x1:x2] = blurred
    return output, (x1, y1, x2 - x1, y2 - y1)

def create_remediation(
    dataset: str | Path,
    report: ScanReport,
    output: str | Path,
    *,
    events_jsonl: str | Path | None = None,
) -> dict[str, Any]:
    """Create blurred PNG derivatives for event-bearing sampled frames.

    Original video/audio files are read-only inputs. The output directory must
    not exist and must be outside the source dataset.
    """
    root = Path(dataset).expanduser().resolve(strict=True)
    destination = Path(output).expanduser().resolve()
    if not root.is_dir():
        raise RemediationError("Dataset input must be a directory")
    if destination == root or root in destination.parents:
        raise RemediationError("Remediation output must be outside the source dataset")
    if destination.exists():
        raise RemediationError("Remediation output directory must not already exist")
    if not report.dataset_stable:
        raise RemediationError("The source dataset changed during scanning; create a fresh scan")
    if report.events_truncated and events_jsonl is None:
        raise RemediationError(
            "The scan report truncated detection events; supply its verified --events-jsonl sidecar"
        )

    entries = build_inventory(root, hash_files=True)
    if inventory_digest(entries) != report.inventory_sha256:
        raise RemediationError("The current dataset inventory does not match the Scan Report")
    path_by_id = {path_identifier(entry.path, report.path_salt): entry.path for entry in entries}
    grouped: dict[str, dict[int, list[Any]]] = defaultdict(lambda: defaultdict(list))
    event_db: sqlite3.Connection | None = None
    event_db_path: Path | None = None
    event_stream_sha256: str | None = None

    if events_jsonl is None:
        for event in report.events:
            relative = path_by_id.get(event.path_id)
            if relative is None:
                raise RemediationError("A detection event does not map to a current dataset file")
            if Path(relative).suffix.lower() not in VIDEO_EXTENSIONS:
                raise RemediationError("A detection event references an unsupported media type")
            grouped[relative][event.frame_index].append(event)
        if not grouped:
            raise RemediationError("The scan report contains no spatial detection events")
        frame_groups = ((relative, frames) for relative, frames in sorted(grouped.items()))
        event_source = "embedded_report"
    else:
        export = report.events_jsonl_export
        if export is None:
            raise RemediationError("The Scan Report does not declare a verified JSONL event export")
        sidecar_input = Path(events_jsonl).expanduser()
        if sidecar_input.is_symlink():
            raise RemediationError("The JSONL event sidecar must not be a symbolic link")
        sidecar = sidecar_input.resolve(strict=True)
        if not sidecar.is_file() or sidecar.name != export.file_name:
            raise RemediationError("The JSONL sidecar filename does not match the Scan Report")
        if sidecar == root or root in sidecar.parents:
            raise RemediationError("The JSONL sidecar must be outside the source dataset")
        if report.events_total_count is not None and report.events_total_count != export.event_count:
            raise RemediationError("The JSONL event count does not match the Scan Report")
        fd, db_name = tempfile.mkstemp(prefix="lethe-remediation-", suffix=".sqlite3")
        os.close(fd)
        event_db_path = Path(db_name)
        event_db = sqlite3.connect(event_db_path)
        event_db.execute(
            "CREATE TABLE events (path_id TEXT NOT NULL, frame_index INTEGER NOT NULL, payload TEXT NOT NULL)"
        )
        digest = hashlib.sha256()
        count = 0
        try:
            with sidecar.open("rb") as stream:
                for raw_line in stream:
                    digest.update(raw_line)
                    if not raw_line.strip():
                        raise RemediationError("The JSONL sidecar contains an empty line")
                    try:
                        event = DetectionEvent.model_validate_json(raw_line)
                    except ValueError as exc:
                        raise RemediationError("The JSONL sidecar contains an invalid detection event") from exc
                    relative = path_by_id.get(event.path_id)
                    if relative is None:
                        raise RemediationError("A JSONL event does not map to a current dataset file")
                    if Path(relative).suffix.lower() not in VIDEO_EXTENSIONS:
                        raise RemediationError("A JSONL event references an unsupported media type")
                    event_db.execute(
                        "INSERT INTO events(path_id, frame_index, payload) VALUES (?, ?, ?)",
                        (event.path_id, event.frame_index, event.model_dump_json()),
                    )
                    count += 1
            event_stream_sha256 = digest.hexdigest()
            if count != export.event_count:
                raise RemediationError("The JSONL event count does not match its declared export")
            if event_stream_sha256 != export.sha256:
                raise RemediationError("The JSONL event digest does not match the Scan Report")
            if count == 0:
                raise RemediationError("The JSONL sidecar contains no spatial detection events")
            event_db.execute("CREATE INDEX events_by_path_frame ON events(path_id, frame_index)")
            event_db.commit()
        except Exception:
            event_db.close()
            event_db = None
            event_db_path.unlink(missing_ok=True)
            event_db_path = None
            raise

        def iter_stream_groups():
            assert event_db is not None
            for (path_id,) in event_db.execute("SELECT DISTINCT path_id FROM events ORDER BY path_id"):
                relative = path_by_id[path_id]
                current_frame: int | None = None
                frame_events: list[DetectionEvent] = []
                for frame_index, payload in event_db.execute(
                    "SELECT frame_index, payload FROM events WHERE path_id = ? ORDER BY frame_index",
                    (path_id,),
                ):
                    if current_frame is not None and frame_index != current_frame:
                        yield relative, {current_frame: frame_events}
                        frame_events = []
                    current_frame = frame_index
                    frame_events.append(DetectionEvent.model_validate_json(payload))
                if current_frame is not None:
                    yield relative, {current_frame: frame_events}

        frame_groups = iter_stream_groups()
        event_source = "verified_jsonl"

    artifacts: list[dict[str, Any]] = []
    source_hashes: dict[str, str] = {}
    destination_created = False
    try:
        cv2 = import_cv2()
        destination.mkdir(parents=True, exist_ok=False)
        destination_created = True
        for relative, frame_events in frame_groups:
            source = (root / relative).resolve(strict=True)
            if root not in source.parents or source.is_symlink():
                raise RemediationError("Unsafe source path encountered")
            source_hash = hash_file(source)
            source_hashes[relative] = source_hash
            capture = cv2.VideoCapture(str(source))
            try:
                if not capture.isOpened():
                    raise RemediationError("A source video could not be decoded")
                actual_width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                actual_height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                for frame_index, events in sorted(frame_events.items()):
                    if any(event.frame_width != actual_width or event.frame_height != actual_height for event in events):
                        raise RemediationError("Scan geometry does not match the source video")
                    capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        raise RemediationError("A detected source frame could not be decoded")
                    operations: list[dict[str, Any]] = []
                    for event in sorted(events, key=lambda item: item.event_id):
                        frame, applied_box = _blur_region(cv2, frame, event.bounding_box)
                        operations.append({
                            "event_id": event.event_id,
                            "category": event.category,
                            "signals": list(event.signals),
                            "operation": "gaussian_blur_or_pixelation",
                            "box_xywh": list(applied_box),
                        })
                    relative_output = Path("frames") / hashlib.sha256(relative.encode()).hexdigest()[:16] / f"frame-{frame_index:08d}.png"
                    target = destination / relative_output
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not cv2.imwrite(str(target), frame):
                        raise RemediationError("Could not write a remediation derivative")
                    artifacts.append({
                        "artifact": relative_output.as_posix(),
                        "source_id": hashlib.sha256(relative.encode()).hexdigest(),
                        "source_sha256": source_hash,
                        "frame_index": frame_index,
                        "frame_width": actual_width,
                        "frame_height": actual_height,
                        "operations": operations,
                        "output_sha256": hash_file(target),
                    })
            finally:
                capture.release()

        for relative, expected_hash in source_hashes.items():
            if hash_file(root / relative) != expected_hash:
                raise RemediationError("Source media changed during remediation")
        manifest: dict[str, Any] = {
            "schema_version": "1.0.0",
            "engine": "lethe-remediation",
            "created_at": datetime.now(UTC).isoformat(),
            "method": "sampled_frame_derivatives",
            "event_source": event_source,
            "event_stream_sha256": event_stream_sha256,
            "source_dataset_inventory_sha256": report.inventory_sha256,
            "source_files": [
                {"source_id": hashlib.sha256(path.encode()).hexdigest(), "sha256": digest}
                for path, digest in sorted(source_hashes.items())
            ],
            "artifacts": artifacts,
            "source_mutation": False,
            "limitations": [
                "Outputs are blurred sampled-frame derivatives, not transformed video files.",
                "Audio is not processed.",
                "Only events present in the Scan Report are transformed.",
                "A sampled scan is not proof that unobserved frames contain no sensitive content.",
            ],
        }
        manifest_path = destination / MANIFEST_NAME
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        manifest_digest = hash_file(manifest_path)
        (destination / DIGEST_NAME).write_text(
            f"{manifest_digest}  {MANIFEST_NAME}\n", encoding="ascii"
        )
        manifest["manifest_sha256"] = manifest_digest
        return manifest
    except Exception:
        if destination_created:
            shutil.rmtree(destination, ignore_errors=True)
        raise
    finally:
        if event_db is not None:
            event_db.close()
        if event_db_path is not None:
            event_db_path.unlink(missing_ok=True)
