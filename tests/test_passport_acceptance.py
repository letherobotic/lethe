from lethe.passport.acceptance import evaluate_acceptance


def _passport():
    return {
        "payload": {
            "passport_id": "passport-test",
            "inspection": {"status": "complete", "report_sha256": "a" * 64,
                           "policy_evaluation": {"passed": True}},
            "provenance": {"provider": "Lab A", "acquisition_method": "recorded",
                           "source_reference": "source-123", "license_reference": "license-1"},
            "consent": {"status": "declared_obtained"},
            "source": None,
            "remediation": None,
        }
    }


def _profile(checks):
    return {"profile_schema": "lethe-acceptance-profile-1", "profile_id": "buyer-a",
            "name": "Buyer A", "version": "1", "required_checks": checks}


def test_acceptance_profile_passes_when_all_required_evidence_is_verified():
    result = evaluate_acceptance(
        _passport(),
        {"status": "INTACT", "report_verified": True},
        _profile(["passport_signature_and_inventory", "inspection_report_verified",
                  "inspection_complete", "policy_passed", "provenance_declared",
                  "license_declared", "consent_obtained"]),
    )
    assert result["decision"] == "ACCEPTED"
    assert all(item["status"] == "PASS" for item in result["checks"])


def test_missing_evidence_requires_review_not_acceptance():
    result = evaluate_acceptance(
        _passport(), {"status": "INTACT", "report_verified": False},
        _profile(["passport_signature_and_inventory", "inspection_report_verified",
                  "source_manifest_verified"]),
    )
    assert result["decision"] == "REVIEW_REQUIRED"


def test_failed_verification_rejects_profile():
    result = evaluate_acceptance(
        _passport(), {"status": "MODIFIED"},
        _profile(["passport_signature_and_inventory"]),
    )
    assert result["decision"] == "REJECTED"


def test_unknown_profile_check_is_rejected():
    import pytest
    with pytest.raises(ValueError, match="Unsupported acceptance checks"):
        evaluate_acceptance(_passport(), {"status": "INTACT"},
                             _profile(["legal_compliance_certified"]))


def test_cryptographic_baseline_cannot_be_omitted_from_profile():
    result = evaluate_acceptance(
        _passport(), {"status": "SIGNATURE_INVALID"},
        _profile(["inspection_complete"]),
    )
    assert result["decision"] == "REJECTED"
    assert result["checks"][0]["check"] == "passport_signature_and_inventory"
    assert result["checks"][0]["status"] == "FAIL"


def test_buyer_can_require_structured_usage_policy_and_duo_terms():
    result = evaluate_acceptance(
        _passport(),
        {"status": "INTACT"},
        _profile(["usage_policy_declared", "duo_terms_declared"]),
    )
    assert result["decision"] == "REVIEW_REQUIRED"
    assert {item["status"] for item in result["checks"]} == {"PASS", "UNKNOWN"}
