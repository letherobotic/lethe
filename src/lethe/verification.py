"""Independent integrity verification for Remediation Engine outputs."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from lethe.inventory import build_inventory, hash_file, inventory_digest
from lethe.scan._deps import import_cv2

MANIFEST_NAME = "remediation-manifest.json"
DIGEST_NAME = "remediation-manifest.sha256"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _failure(status: str, message: str, **details: Any) -> dict[str, Any]:
    return {"status": status, "message": message, **details}


def verify_remediation(dataset: str | Path, output: str | Path) -> dict[str, Any]:
    """Verify manifest digest, source inventory, source declarations and derivatives."""
    try:
        root = Path(dataset).expanduser().resolve(strict=True)
        destination = Path(output).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return _failure("INVALID_INPUT", "Dataset or remediation output path cannot be resolved.")
    if not root.is_dir() or not destination.is_dir():
        return _failure("INVALID_INPUT", "Dataset and remediation output must be directories.")

    manifest_path = destination / MANIFEST_NAME
    digest_path = destination / DIGEST_NAME
    try:
        manifest_bytes = manifest_path.read_bytes()
        digest_fields = digest_path.read_text(encoding="ascii").strip().split()
        if not digest_fields:
            return _failure("MANIFEST_INVALID", "Manifest digest sidecar is empty.")
        expected_manifest_hash = digest_fields[0]
        if not _SHA256_RE.fullmatch(expected_manifest_hash):
            return _failure("MANIFEST_INVALID", "Manifest digest sidecar is malformed.")
        actual_manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
        if actual_manifest_hash != expected_manifest_hash:
            return _failure("MANIFEST_MISMATCH", "Remediation manifest digest does not match its sidecar.")
        manifest = json.loads(manifest_bytes)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _failure("MANIFEST_INVALID", "Manifest or digest sidecar is missing or invalid.")

    if not isinstance(manifest, dict) or manifest.get("schema_version") != "1.0.0":
        return _failure("MANIFEST_INVALID", "Unsupported remediation manifest schema.")
    if manifest.get("source_mutation") is not False or manifest.get("method") != "sampled_frame_derivatives":
        return _failure("MANIFEST_INVALID", "Manifest does not describe a supported source-preserving run.")

    try:
        entries = build_inventory(root, hash_files=True)
        actual_inventory_digest = inventory_digest(entries)
    except (OSError, ValueError):
        return _failure("SOURCE_MISMATCH", "Could not safely inventory the source dataset.")
    if actual_inventory_digest != manifest.get("source_dataset_inventory_sha256"):
        return _failure("SOURCE_MISMATCH", "Current source dataset inventory differs from remediation input.")

    source_by_id: dict[str, str] = {}
    for entry in entries:
        source_id = hashlib.sha256(entry.path.encode()).hexdigest()
        if source_id in source_by_id:
            return _failure("MANIFEST_INVALID", "Duplicate source identifier.")
        source_by_id[source_id] = entry.sha256 or ""

    source_records = manifest.get("source_files")
    artifacts = manifest.get("artifacts")
    if not isinstance(source_records, list) or not source_records:
        return _failure("MANIFEST_INVALID", "Manifest source records are missing or empty.")
    if not isinstance(artifacts, list) or not artifacts:
        return _failure("MANIFEST_INVALID", "Manifest artifact records are missing or empty.")

    declared_sources: dict[str, str] = {}
    for record in source_records:
        if not isinstance(record, dict):
            return _failure("MANIFEST_INVALID", "Malformed source record.")
        source_id, digest = record.get("source_id"), record.get("sha256")
        if not isinstance(source_id, str) or not _SHA256_RE.fullmatch(source_id):
            return _failure("MANIFEST_INVALID", "Source identifier is malformed.")
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            return _failure("MANIFEST_INVALID", "Source digest is malformed.")
        if source_id in declared_sources:
            return _failure("MANIFEST_INVALID", "Duplicate source record.")
        if source_id not in source_by_id or source_by_id[source_id] != digest:
            return _failure("SOURCE_MISMATCH", "A source file hash does not match the current dataset.")
        declared_sources[source_id] = digest

    cv2 = import_cv2()
    verified_artifacts: list[str] = []
    listed_paths: set[str] = set()
    artifact_sources: set[str] = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            return _failure("MANIFEST_INVALID", "Malformed artifact record.")
        relative = artifact.get("artifact")
        if (
            not isinstance(relative, str)
            or not relative
            or "\\" in relative
        ):
            return _failure("MANIFEST_INVALID", "Artifact path is missing or malformed.")
        candidate = Path(relative)
        if (
            candidate.is_absolute()
            or ".." in candidate.parts
            or "." in candidate.parts
            or relative != candidate.as_posix()
            or relative in listed_paths
        ):
            return _failure("MANIFEST_INVALID", "Artifact path is unsafe or duplicated.")
        listed_paths.add(relative)

        target_unresolved = destination / candidate
        current = destination
        for part in candidate.parts:
            current = current / part
            if current.is_symlink():
                return _failure("ARTIFACT_MISMATCH", "A derivative path contains a symlink.", artifact=relative)
        target = target_unresolved.resolve()
        if destination not in target.parents or not target.is_file():
            return _failure("ARTIFACT_MISMATCH", "A derivative artifact is missing or unsafe.", artifact=relative)

        source_id = artifact.get("source_id")
        source_digest = artifact.get("source_sha256")
        if (
            not isinstance(source_id, str)
            or source_id not in declared_sources
            or declared_sources[source_id] != source_digest
        ):
            return _failure("SOURCE_MISMATCH", "Artifact source binding is not declared or does not match.", artifact=relative)
        artifact_sources.add(source_id)

        output_digest = artifact.get("output_sha256")
        if not isinstance(output_digest, str) or not _SHA256_RE.fullmatch(output_digest):
            return _failure("MANIFEST_INVALID", "Artifact digest is malformed.", artifact=relative)
        if hash_file(target) != output_digest:
            return _failure("ARTIFACT_MISMATCH", "Derivative artifact hash does not match manifest.", artifact=relative)

        image = cv2.imread(str(target), cv2.IMREAD_UNCHANGED)
        frame_width, frame_height = artifact.get("frame_width"), artifact.get("frame_height")
        if (
            image is None
            or not isinstance(frame_width, int)
            or isinstance(frame_width, bool)
            or not isinstance(frame_height, int)
            or isinstance(frame_height, bool)
            or frame_width <= 0
            or frame_height <= 0
            or image.shape[1] != frame_width
            or image.shape[0] != frame_height
        ):
            return _failure("ARTIFACT_MISMATCH", "Derivative image dimensions do not match manifest.", artifact=relative)

        operations = artifact.get("operations")
        if not isinstance(operations, list) or not operations:
            return _failure("MANIFEST_INVALID", "Artifact operations are missing or malformed.", artifact=relative)
        for operation in operations:
            if not isinstance(operation, dict) or operation.get("operation") != "gaussian_blur_or_pixelation":
                return _failure("MANIFEST_INVALID", "Unknown remediation operation.", artifact=relative)
            box = operation.get("box_xywh")
            if not isinstance(box, list) or len(box) != 4:
                return _failure("MANIFEST_INVALID", "Malformed operation geometry.", artifact=relative)
            x, y, width, height = box
            if (
                not all(isinstance(value, int) and not isinstance(value, bool) for value in box)
                or x < 0 or y < 0 or width <= 0 or height <= 0
                or x + width > image.shape[1] or y + height > image.shape[0]
            ):
                return _failure("MANIFEST_INVALID", "Operation geometry exceeds artifact bounds.", artifact=relative)
        verified_artifacts.append(relative)

    if artifact_sources != set(declared_sources):
        return _failure(
            "MANIFEST_INVALID",
            "Source records and artifact source references are incomplete or inconsistent.",
        )

    return {
        "status": "VERIFIED",
        "manifest_sha256": actual_manifest_hash,
        "source_files_verified": len(declared_sources),
        "artifacts_verified": len(verified_artifacts),
        "source_inventory_sha256": actual_inventory_digest,
        "message": (
            "Manifest, current source inventory, complete source declarations, source bindings, "
            "derivative hashes and dimensions verified. This does not certify anonymity or detection completeness."
        ),
    }
