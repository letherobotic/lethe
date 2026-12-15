"""Verify Dataset Passport signatures and dataset file integrity."""

import json
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from lethe.core.errors import LetheError, PassportError
from lethe.crypto.signing import load_public_key, public_key_id, verify_payload
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory, hash_file, inventory_digest
from lethe.inventory.digest import path_identifier
from lethe.passport.models import DatasetPassport
from lethe.scan.models import ScanReport

VerificationStatus = Literal[
    "INTACT",
    "MODIFIED",
    "REPORT_MISMATCH",
    "SOURCE_MISMATCH",
    "SIGNATURE_INVALID",
    "KEY_NOT_TRUSTED",
    "INVALID_PASSPORT",
    "REMEDIATION_MISMATCH",
]


def verify_passport(
    passport_path: Path,
    dataset_root: Path,
    trusted_public_key_path: Path,
    report_path: Path | None = None,
    source_manifest_path: Path | None = None,
    remediation_output_dir: Path | None = None,
) -> dict:
    """Verify a Passport loaded from disk."""
    try:
        raw = json.loads(passport_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "INVALID_PASSPORT", "message": str(exc)}
    return verify_passport_data(
        raw,
        dataset_root,
        trusted_public_key_path,
        report_path=report_path,
        source_manifest_path=source_manifest_path,
        remediation_output_dir=remediation_output_dir,
    )


def verify_passport_data(
    raw: object,
    dataset_root: Path,
    trusted_public_key_path: Path,
    report_path: Path | None = None,
    source_manifest_path: Path | None = None,
    remediation_output_dir: Path | None = None,
) -> dict:
    """Verify an already-loaded Passport object without re-reading its source file."""
    try:
        passport = DatasetPassport.model_validate(raw)
    except ValidationError as exc:
        return {"status": "INVALID_PASSPORT", "message": str(exc)}
    if not isinstance(raw, dict):
        return {"status": "INVALID_PASSPORT", "message": "Passport root must be a JSON object."}

    try:
        trusted_key = load_public_key(trusted_public_key_path)
        actual_key_id = public_key_id(trusted_key)
    except PassportError as exc:
        return {"status": "KEY_NOT_TRUSTED", "message": str(exc)}

    if actual_key_id != passport.signature.key_id:
        return {"status": "KEY_NOT_TRUSTED", "message": "Trusted public key does not match passport signer."}

    if not verify_payload(raw["payload"], passport.signature.value, trusted_key):
        return {"status": "SIGNATURE_INVALID", "message": "Ed25519 signature verification failed."}

    signed_source = passport.payload.source
    if signed_source is not None:
        if source_manifest_path is None:
            return {"status": "SOURCE_MISMATCH", "message": "Passport requires its detached Supabase source manifest."}
        try:
            from lethe.passport.source import load_supabase_source_reference
            supplied_source = load_supabase_source_reference(source_manifest_path)
        except (PassportError, OSError, ValueError) as exc:
            return {"status": "SOURCE_MISMATCH", "message": f"Cannot validate source manifest: {exc}"}
        if supplied_source != signed_source:
            return {"status": "SOURCE_MISMATCH", "message": "Source manifest hash or metadata does not match the signed passport."}
    elif source_manifest_path is not None:
        return {"status": "SOURCE_MISMATCH", "message": "A source manifest was supplied but is not bound by this passport."}

    try:
        descriptor = detect_dataset(dataset_root)
        current = build_inventory(descriptor.root, hash_files=True)
    except (LetheError, OSError, ValueError):
        return {"status": "MODIFIED", "message": "Cannot reproduce dataset inventory; dataset may be unsafe or inaccessible."}

    expected = {item.path_id: (item.size_bytes, item.sha256) for item in passport.payload.files}
    observed = {
        path_identifier(item.path, passport.payload.path_salt): (item.size_bytes, item.sha256)
        for item in current
    }
    missing = sorted(set(expected) - set(observed))
    added = sorted(set(observed) - set(expected))
    changed = sorted(
        identifier for identifier in set(expected) & set(observed)
        if expected[identifier] != observed[identifier]
    )
    if missing or added or changed:
        return {
            "status": "MODIFIED",
            "missing_file_ids": missing,
            "added_file_ids": added,
            "changed_file_ids": changed,
        }
    if inventory_digest(current) != passport.payload.inventory_sha256:
        return {"status": "MODIFIED", "message": "Current inventory digest does not match passport."}

    inspection = passport.payload.inspection
    report_verified = False
    if report_path is not None:
        try:
            actual_hash = hash_file(report_path)
            supplied_report = ScanReport.model_validate_json(report_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, ValidationError) as exc:
            return {"status": "REPORT_MISMATCH", "message": f"Cannot validate report: {exc}"}
        if (
            inspection.report_sha256 != actual_hash
            or supplied_report.inventory_sha256 != passport.payload.inventory_sha256
            or supplied_report.path_salt != passport.payload.path_salt
            or not supplied_report.dataset_stable
        ):
            return {
                "status": "REPORT_MISMATCH",
                "message": "Report hash, dataset binding, or path pseudonymization does not match passport.",
            }
        if not {video.path_id for video in supplied_report.videos}.issubset(set(expected)):
            return {"status": "REPORT_MISMATCH", "message": "Report references files outside signed inventory."}
        report_verified = True

    signed_remediation = passport.payload.remediation
    if signed_remediation is not None:
        if remediation_output_dir is None:
            return {"status": "REMEDIATION_MISMATCH", "message": "Passport requires its remediation output directory."}
        from lethe.verification import verify_remediation

        remediation_result = verify_remediation(dataset_root, remediation_output_dir)
        if (
            remediation_result.get("status") != "VERIFIED"
            or remediation_result.get("manifest_sha256") != signed_remediation.manifest_sha256
            or remediation_result.get("source_inventory_sha256") != signed_remediation.source_inventory_sha256
            or remediation_result.get("artifacts_verified") != signed_remediation.artifact_count
        ):
            return {"status": "REMEDIATION_MISMATCH", "message": "Remediation evidence does not match the signed passport."}
    elif remediation_output_dir is not None:
        return {"status": "REMEDIATION_MISMATCH", "message": "Remediation output was supplied but is not bound by this passport."}

    return {
        "status": "INTACT",
        "passport_id": passport.payload.passport_id,
        "files_verified": len(expected),
        "source_manifest_verified": signed_source is not None,
        "signer_key_id": actual_key_id,
        "inspection_status": inspection.status,
        "inspection_overall": inspection.summary.overall if inspection.summary else None,
        "report_verified": report_verified,
        "report_verification_required": inspection.report_sha256 is not None and not report_verified,
        "remediation_verified": signed_remediation is not None,
        "message": "Signature and dataset file inventory are valid. This is not a privacy or consent certification.",
    }
