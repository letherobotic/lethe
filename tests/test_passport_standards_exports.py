from __future__ import annotations

import copy

import pytest

from lethe.passport.exports import export_all, export_duo, export_odrl, export_prov_o
from lethe.passport.models import DatasetPassport


def _passport() -> dict:
    payload = {
        "schema_version": "1.0.0",
        "passport_id": "7cc4a95c-7c3b-4e7e-8a64-27a92f1db8b2",
        "created_at": "2026-12-15T10:00:00Z",
        "lethe_version": "0.5.0",
        "dataset": {"format": "video-folder", "format_version": "1"},
        "inventory_algorithm": "sha256",
        "inventory_sha256": "a" * 64,
        "path_salt": "b" * 32,
        "files": [],
        "inspection": {"status": "complete", "report_sha256": "c" * 64},
        "provenance": {
            "provider": "Robotics Lab",
            "acquisition_method": "consented demonstration recording",
            "source_reference": "collection-2026-01",
            "license_reference": "https://example.org/license",
            "claims": [],
        },
        "consent": {"status": "declared_obtained", "evidence": [], "note": None},
        "usage_policy": {
            "policy_id": "https://example.org/policies/robotics-dataset-1",
            "policy_type": "Set",
            "assigner": "https://example.org/organizations/provider",
            "assignee": "https://example.org/organizations/buyer",
            "permissions": [{"action": "use"}],
            "prohibitions": [{"action": "commercialize"}],
            "obligations": [{"action": "distribute"}],
        },
        "duo_terms": ["DUO:0000042", "DUO:0000046"],
        "limitations": [],
    }
    return {
        "payload": payload,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": "d" * 64,
            "value": "c2lnbmF0dXJl",
        },
    }


def test_prov_o_export_models_entities_activities_and_agents():
    result = export_prov_o(_passport())
    assert result["@context"]["prov"] == "http://www.w3.org/ns/prov#"
    types = {node.get("@type") for node in result["@graph"]}
    assert "prov:Entity" in types
    assert "prov:Activity" in types
    assert "prov:Agent" in types
    assert "lethe:sourcePassport" in result


def test_odrl_export_uses_standard_context_and_all_rule_types():
    result = export_odrl(_passport())
    assert result["@context"][0] == "http://www.w3.org/ns/odrl.jsonld"
    assert result["@type"] == "Set"
    assert result["permission"][0]["action"] == "use"
    assert result["prohibition"][0]["action"] == "commercialize"
    assert result["obligation"][0]["action"] == "distribute"
    assert "lethe:sourcePassport" in result


def test_odrl_rejects_relative_policy_identifiers():
    passport = _passport()
    passport["payload"]["usage_policy"]["policy_id"] = "buyer-policy-1"
    with pytest.raises(ValueError, match="absolute IRI"):
        export_odrl(passport)


def test_duo_export_uses_official_duo_iris():
    result = export_duo(_passport())
    assert result["dcterms:subject"] == [
        {"@id": "obo:DUO_0000042"},
        {"@id": "obo:DUO_0000046"},
    ]
    assert "biomedical" in result["dcterms:description"]


def test_duo_export_requires_explicit_terms():
    passport = _passport()
    passport["payload"]["duo_terms"] = []
    with pytest.raises(ValueError, match="no explicit duo_terms"):
        export_duo(passport)


def test_export_all_skips_unprovided_optional_policy_vocabularies():
    passport = _passport()
    passport["payload"]["usage_policy"] = None
    passport["payload"]["duo_terms"] = []
    assert list(export_all(passport)) == ["prov-o"]


def test_new_passport_claim_fields_are_schema_validated():
    parsed = DatasetPassport.model_validate(_passport())
    assert parsed.payload.usage_policy is not None
    assert parsed.payload.duo_terms == ("DUO:0000042", "DUO:0000046")

    invalid = copy.deepcopy(_passport())
    invalid["payload"]["duo_terms"] = ["DUO:9999999"]
    with pytest.raises(ValueError):
        DatasetPassport.model_validate(invalid)
