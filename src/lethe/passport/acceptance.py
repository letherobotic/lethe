"""Buyer-defined acceptance profiles for signed Dataset Passports."""

from typing import Any

PROFILE_SCHEMA = "lethe-acceptance-profile-1"

CHECKS = {
    "passport_signature_and_inventory",
    "inspection_report_verified",
    "inspection_complete",
    "policy_passed",
    "provenance_declared",
    "license_declared",
    "consent_obtained",
    "source_manifest_verified",
    "remediation_verified",
    "usage_policy_declared",
    "duo_terms_declared",
}


def evaluate_acceptance(
    passport: dict[str, Any],
    verification: dict[str, Any],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate a verified passport against a buyer-owned acceptance profile.

    This evaluates evidence requirements only. It does not issue a legal,
    privacy, licensing, or regulatory certification.
    """
    if not isinstance(profile, dict) or profile.get("profile_schema") != PROFILE_SCHEMA:
        raise ValueError(f"Profile must declare profile_schema={PROFILE_SCHEMA!r}")

    required = profile.get("required_checks")
    if not isinstance(required, list) or not required:
        raise ValueError("Profile required_checks must be a non-empty list")
    if any(not isinstance(item, str) for item in required):
        raise ValueError("Profile required_checks must contain strings")
    unknown = sorted(set(required) - CHECKS)
    if unknown:
        raise ValueError(f"Unsupported acceptance checks: {', '.join(unknown)}")

    payload = passport.get("payload") if isinstance(passport, dict) else None
    if not isinstance(payload, dict):
        raise ValueError("Passport payload must be a JSON object")

    inspection = payload.get("inspection") or {}
    policy = inspection.get("policy_evaluation") or {}
    provenance = payload.get("provenance") or {}
    consent = payload.get("consent") or {}
    source = payload.get("source")
    remediation = payload.get("remediation")

    def check(check_id: str) -> tuple[str, str]:
        if check_id == "passport_signature_and_inventory":
            passed = verification.get("status") == "INTACT"
            return ("PASS" if passed else "FAIL", "Trusted signature and current dataset inventory verified." if passed else "Passport signature or dataset inventory verification did not succeed.")
        if check_id == "inspection_report_verified":
            if inspection.get("report_sha256") is None:
                return "UNKNOWN", "The passport does not bind an inspection report."
            passed = verification.get("report_verified") is True
            return ("PASS" if passed else "FAIL", "The exact inspection report was verified." if passed else "The bound inspection report was not verified.")
        if check_id == "inspection_complete":
            if inspection.get("status") == "not_run":
                return "UNKNOWN", "No inspection status is recorded."
            passed = inspection.get("status") == "complete"
            return ("PASS" if passed else "FAIL", "The signed passport records a complete inspection." if passed else "The signed passport records a partial or failed inspection.")
        if check_id == "policy_passed":
            if not policy:
                return "UNKNOWN", "No policy evaluation is bound into the passport."
            passed = policy.get("passed") is True
            return ("PASS" if passed else "FAIL", "The signed policy evaluation passed." if passed else "The signed policy evaluation did not pass.")
        if check_id == "provenance_declared":
            passed = bool(provenance.get("provider") and provenance.get("acquisition_method") and provenance.get("source_reference"))
            return ("PASS" if passed else "UNKNOWN", "Provider, acquisition method and source reference are declared." if passed else "One or more provenance declarations are missing.")
        if check_id == "license_declared":
            passed = bool(provenance.get("license_reference"))
            return ("PASS" if passed else "UNKNOWN", "A license reference is declared." if passed else "No license reference is declared.")
        if check_id == "consent_obtained":
            status = consent.get("status", "unknown")
            if status == "declared_obtained":
                return "PASS", "The provider declares consent obtained; legal validity is not independently established."
            if status in {"declared_partial", "declared_not_obtained"}:
                return "FAIL", f"Consent declaration does not satisfy this requirement ({status})."
            return "UNKNOWN", "Consent status is unknown or not applicable."
        if check_id == "source_manifest_verified":
            if source is None:
                return "UNKNOWN", "No source manifest is bound into the passport."
            passed = verification.get("source_manifest_verified") is True
            return ("PASS" if passed else "FAIL", "The bound source manifest was verified." if passed else "The required source manifest was not verified.")
        if check_id == "usage_policy_declared":
            rules = (payload.get("usage_policy") or {})
            passed = any(rules.get(key) for key in ("permissions", "prohibitions", "obligations"))
            return ("PASS" if passed else "UNKNOWN", "A structured ODRL usage policy is declared." if passed else "No structured ODRL usage policy is declared.")
        if check_id == "duo_terms_declared":
            passed = bool(payload.get("duo_terms"))
            return ("PASS" if passed else "UNKNOWN", "Explicit DUO data-use terms are declared." if passed else "No DUO data-use terms are declared.")
        if check_id == "remediation_verified":
            if remediation is None:
                return "UNKNOWN", "No remediation evidence is bound into the passport."
            passed = verification.get("remediation_verified") is True
            return ("PASS" if passed else "FAIL", "The bound remediation evidence was verified." if passed else "The required remediation evidence was not verified.")
        raise AssertionError(f"Unhandled check: {check_id}")

    # A buyer profile may add requirements, but cannot waive the cryptographic baseline.
    checks_to_run = list(dict.fromkeys(["passport_signature_and_inventory", *required]))
    results = []
    for check_id in checks_to_run:
        status, detail = check(check_id)
        results.append({"check": check_id, "status": status, "detail": detail})

    statuses = {item["status"] for item in results}
    decision = "REJECTED" if "FAIL" in statuses else "REVIEW_REQUIRED" if "UNKNOWN" in statuses else "ACCEPTED"
    return {
        "profile_schema": PROFILE_SCHEMA,
        "profile_id": profile.get("profile_id"),
        "profile_name": profile.get("name"),
        "profile_version": profile.get("version"),
        "passport_id": payload.get("passport_id"),
        "verification_status": verification.get("status"),
        "decision": decision,
        "checks": results,
        "notice": "This is a technical evidence assessment against the supplied buyer profile, not a legal, privacy, consent, or regulatory certification. The buyer remains responsible for its acceptance decision.",
    }
