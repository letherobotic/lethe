"""Build signed Dataset Passports from an inspected dataset."""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from lethe import __version__
from lethe.core.errors import PassportError
from lethe.crypto.signing import load_private_key, public_key_id, sign_payload
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory, hash_file, inventory_digest
from lethe.inventory.digest import path_identifier
from lethe.passport.models import (
    ConsentDeclarations,
    DatasetPassport,
    DatasetRecord,
    FileRecord,
    InspectionReference,
    PassportPayload,
    PassportSignature,
    ProvenanceDeclarations,
    RemediationReference,
    UsagePolicyDeclarations,
)
from lethe.passport.source import load_supabase_source_reference
from lethe.scan.models import ScanReport


def create_passport(
    dataset_root: Path,
    private_key_path: Path,
    *,
    report_path: Path | None = None,
    claims_path: Path | None = None,
    private_key_password: bytes | None = None,
    source_manifest_path: Path | None = None,
    remediation_output_dir: Path | None = None,
) -> DatasetPassport:
    descriptor = detect_dataset(dataset_root)
    root = descriptor.root
    for output in (report_path, claims_path, source_manifest_path, remediation_output_dir):
        if output is not None:
            resolved = output.expanduser().resolve()
            if resolved == root or root in resolved.parents:
                raise PassportError("Passport inputs/outputs must be outside the dataset directory")

    inventory = build_inventory(root, hash_files=True)
    current_digest = inventory_digest(inventory)
    inspection = InspectionReference()
    if report_path is not None:
        if not report_path.is_file():
            raise PassportError("Inspection report does not exist")
        try:
            report = ScanReport.model_validate_json(report_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise PassportError("Invalid scan report") from exc
        if report.inventory_sha256 != current_digest:
            raise PassportError("Scan report does not match current dataset files; re-run scan.")
        if not report.dataset_stable:
            raise PassportError("Scan report detected dataset changes during inspection; re-run scan.")
        path_salt = report.path_salt
        inspection = InspectionReference(
            status="complete" if report.summary.complete else "partial",
            report_path=None,
            report_sha256=hash_file(report_path),
            summary=report.summary,
            policy_evaluation=report.policy_evaluation,
        )
    else:
        path_salt = uuid.uuid4().hex

    files = tuple(
        FileRecord(
            path_id=path_identifier(item.path, path_salt),
            size_bytes=item.size_bytes,
            sha256=item.sha256 or "",
        )
        for item in inventory
    )

    provider_id = None
    provenance = ProvenanceDeclarations()
    consent = ConsentDeclarations()
    usage_policy = None
    duo_terms = ()
    if claims_path is not None:
        try:
            claims = json.loads(claims_path.read_text(encoding="utf-8"))
            if not isinstance(claims, dict):
                raise TypeError("claims root must be an object")
            provider_id = claims.get("provider_id")
            if provider_id is not None and (not isinstance(provider_id, str) or not provider_id.strip()):
                raise TypeError("provider_id must be a non-empty string")
            provenance = ProvenanceDeclarations.model_validate(claims.get("provenance", {}))
            consent = ConsentDeclarations.model_validate(claims.get("consent", {}))
            if "usage_policy" in claims:
                usage_policy = UsagePolicyDeclarations.model_validate(claims["usage_policy"])
            duo_terms = tuple(claims.get("duo_terms", ()))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
            raise PassportError("Invalid claims file") from exc

    source_reference = load_supabase_source_reference(source_manifest_path) if source_manifest_path is not None else None
    remediation_reference = None
    if remediation_output_dir is not None:
        from lethe.verification import verify_remediation

        verification = verify_remediation(root, remediation_output_dir)
        if verification.get("status") != "VERIFIED":
            raise PassportError(
                f"Remediation evidence failed verification: {verification.get('status')}"
            )
        if verification.get("source_inventory_sha256") != current_digest:
            raise PassportError("Remediation evidence is not bound to the current dataset inventory")
        remediation_reference = RemediationReference(
            manifest_sha256=verification["manifest_sha256"],
            source_inventory_sha256=current_digest,
            artifact_count=verification["artifacts_verified"],
            method="sampled_frame_derivatives",
            verification_status="verified",
        )

    payload = PassportPayload(
        passport_id=str(uuid.uuid4()),
        provider_id=provider_id,
        created_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        lethe_version=__version__,
        dataset=DatasetRecord(
            format=descriptor.format,
            format_version=descriptor.format_version,
            robot_type=descriptor.robot_type,
            fps=descriptor.fps,
            features=descriptor.features,
        ),
        inventory_sha256=current_digest,
        path_salt=path_salt,
        files=files,
        source=source_reference,
        remediation=remediation_reference,
        inspection=inspection,
        provenance=provenance,
        consent=consent,
        usage_policy=usage_policy,
        duo_terms=duo_terms,
    )
    private_key = load_private_key(private_key_path, password=private_key_password)
    public_key = private_key.public_key()
    signature = sign_payload(payload.model_dump(mode="json"), private_key)
    return DatasetPassport(
        payload=payload,
        signature=PassportSignature(
            key_id=public_key_id(public_key),
            value=signature,
        ),
    )
