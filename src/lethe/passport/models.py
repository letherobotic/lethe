"""Versioned Dataset Passport data contract."""

from typing import Any, Literal

from pydantic import Field

from lethe.core.strict import StrictModel
from lethe.scan.models import ScanSummary


DuoTermId = Literal[
    "DUO:0000001",
    "DUO:0000004",
    "DUO:0000006",
    "DUO:0000007",
    "DUO:0000011",
    "DUO:0000012",
    "DUO:0000015",
    "DUO:0000016",
    "DUO:0000017",
    "DUO:0000018",
    "DUO:0000019",
    "DUO:0000020",
    "DUO:0000021",
    "DUO:0000022",
    "DUO:0000024",
    "DUO:0000025",
    "DUO:0000026",
    "DUO:0000027",
    "DUO:0000028",
    "DUO:0000029",
    "DUO:0000042",
    "DUO:0000043",
    "DUO:0000044",
    "DUO:0000045",
    "DUO:0000046",
]


class FileRecord(StrictModel):
    path_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class DatasetRecord(StrictModel):
    format: str
    format_version: str
    robot_type: str | None = None
    fps: float | None = Field(default=None, gt=0)
    features: tuple[str, ...] = ()


class EvidenceReference(StrictModel):
    status: Literal["provided", "not_provided", "unknown"] = "unknown"
    document_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    reference: str | None = None


class ConsentDeclarations(StrictModel):
    status: Literal[
        "declared_obtained", "declared_partial", "declared_not_obtained", "unknown", "not_applicable"
    ] = "unknown"
    evidence: tuple[EvidenceReference, ...] = ()
    note: str | None = None


class ProvenanceDeclarations(StrictModel):
    provider: str | None = None
    acquisition_method: str | None = None
    source_reference: str | None = None
    license_reference: str | None = None
    claims: tuple[str, ...] = ()


class InspectionReference(StrictModel):
    status: Literal["not_run", "partial", "complete", "failed"] = "not_run"
    report_path: str | None = None
    report_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    summary: ScanSummary | None = None
    policy_evaluation: dict[str, Any] | None = None


class SupabaseSourceReference(StrictModel):
    manifest_schema: Literal["lethe-supabase-source-1"]
    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    bucket: str
    prefix: str
    file_count: int = Field(ge=1)
    total_size_bytes: int = Field(ge=0)


class RemediationReference(StrictModel):
    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_inventory_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    artifact_count: int = Field(ge=1)
    method: Literal["sampled_frame_derivatives"]
    verification_status: Literal["verified"]



class UsageRule(StrictModel):
    action: Literal[
        "use", "reproduce", "distribute", "derive", "commercialize",
        "modify", "archive", "display", "index"
    ]
    target: str | None = None
    assigner: str | None = None
    assignee: str | None = None


class UsagePolicyDeclarations(StrictModel):
    policy_id: str | None = None
    policy_type: Literal["Set", "Offer", "Agreement"] = "Set"
    assigner: str | None = None
    assignee: str | None = None
    permissions: tuple[UsageRule, ...] = ()
    prohibitions: tuple[UsageRule, ...] = ()
    obligations: tuple[UsageRule, ...] = ()


class PassportPayload(StrictModel):
    schema_version: Literal["0.3.0", "0.4.0", "1.0.0"] = "1.0.0"
    passport_id: str
    created_at: str
    lethe_version: str
    dataset: DatasetRecord
    inventory_algorithm: Literal["sha256"] = "sha256"
    inventory_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    path_salt: str = Field(pattern=r"^[a-f0-9]{32}$")
    files: tuple[FileRecord, ...]
    source: SupabaseSourceReference | None = None
    remediation: RemediationReference | None = None
    inspection: InspectionReference = Field(default_factory=InspectionReference)
    provenance: ProvenanceDeclarations = Field(default_factory=ProvenanceDeclarations)
    consent: ConsentDeclarations = Field(default_factory=ConsentDeclarations)
    usage_policy: UsagePolicyDeclarations | None = None
    duo_terms: tuple[DuoTermId, ...] = ()
    limitations: tuple[str, ...] = (
        "Declarations are claims and are not independently validated by this passport.",
        "A valid signature does not establish the real-world identity or authority of the signer.",
        "Inspection results do not prove the absence of personal or sensitive information.",
        "File paths are represented by salted hashes, not disclosed in this passport.",
        "Remediation references cover only the declared derivatives; they do not certify full-video or audio anonymization.",
    )


class PassportSignature(StrictModel):
    algorithm: Literal["Ed25519"] = "Ed25519"
    key_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    value: str


class DatasetPassport(StrictModel):
    payload: PassportPayload
    signature: PassportSignature
