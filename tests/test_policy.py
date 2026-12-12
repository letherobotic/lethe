from types import SimpleNamespace

import pytest

from lethe.policy import PolicyError, evaluate_policy, load_policy


def _report():
    video = SimpleNamespace(
        max_faces_in_frame=2,
        total_face_detections=5,
        text_pattern_counts={"email": 1},
        sensitive_metadata_keys=("location",),
        quality_limited=True,
    )
    return SimpleNamespace(videos=(video,), summary=SimpleNamespace(complete=False))


def test_policy_reports_all_configured_violations(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text(
        "version: 1\nname: strict\nrules:\n"
        "  max_faces_per_frame: 0\n"
        "  max_faces_per_video: 3\n"
        "  fail_on_sensitive_text: true\n"
        "  fail_on_sensitive_metadata: true\n"
        "  fail_on_quality_limited: true\n"
        "  fail_on_incomplete_scan: true\n",
        encoding="utf-8",
    )
    result = evaluate_policy(_report(), load_policy(path))
    assert result["passed"] is False
    assert {item["rule"] for item in result["violations"]} == {
        "max_faces_per_frame",
        "max_faces_per_video",
        "fail_on_sensitive_text",
        "fail_on_sensitive_metadata",
        "fail_on_quality_limited",
        "fail_on_incomplete_scan",
    }


def test_policy_rejects_unknown_keys(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("version: 1\nname: bad\nrules:\n  ignore_everything: true\n", encoding="utf-8")
    with pytest.raises(PolicyError):
        load_policy(path)


def test_policy_passes_when_no_rules_are_violated(tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text(
        "version: 1\nname: permissive\nrules:\n"
        "  max_faces_per_frame: 3\n"
        "  fail_on_sensitive_text: false\n"
        "  fail_on_sensitive_metadata: false\n"
        "  fail_on_quality_limited: false\n"
        "  fail_on_incomplete_scan: false\n",
        encoding="utf-8",
    )
    result = evaluate_policy(_report(), load_policy(path))
    assert result["passed"] is True
    assert result["violations"] == []
