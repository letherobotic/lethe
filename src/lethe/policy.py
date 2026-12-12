"""Configurable scan gates for CI and signed inspection reports."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from lethe.core.errors import LetheError
from lethe.scan.models import ScanReport


class PolicyRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    max_faces_per_frame: int | None = Field(default=None, ge=0)
    max_faces_per_video: int | None = Field(default=None, ge=0)
    fail_on_sensitive_text: bool = True
    fail_on_sensitive_metadata: bool = False
    fail_on_quality_limited: bool = True
    fail_on_incomplete_scan: bool = True


class ScanPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: int = Field(ge=1, le=1)
    name: str = Field(min_length=1, max_length=100)
    rules: PolicyRules = Field(default_factory=PolicyRules)


class PolicyError(LetheError):
    """Raised when a policy file cannot be loaded or validated."""


def load_policy(path: Path) -> ScanPolicy:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise TypeError("policy root must be a YAML mapping")
        return ScanPolicy.model_validate(raw)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError, TypeError) as exc:
        raise PolicyError(f"Invalid policy file {path}: {exc}") from exc


def evaluate_policy(report: ScanReport, policy: ScanPolicy) -> dict[str, Any]:
    """Return deterministic, report-safe policy results; never include raw OCR text or paths."""
    violations: list[dict[str, Any]] = []
    rules = policy.rules

    for index, video in enumerate(report.videos):
        label = f"video_{index + 1}"
        if rules.max_faces_per_frame is not None and video.max_faces_in_frame > rules.max_faces_per_frame:
            violations.append({
                "rule": "max_faces_per_frame",
                "video": label,
                "observed": video.max_faces_in_frame,
                "threshold": rules.max_faces_per_frame,
            })
        if rules.max_faces_per_video is not None and video.total_face_detections > rules.max_faces_per_video:
            violations.append({
                "rule": "max_faces_per_video",
                "video": label,
                "observed": video.total_face_detections,
                "threshold": rules.max_faces_per_video,
            })
        if rules.fail_on_sensitive_text and video.text_pattern_counts:
            violations.append({
                "rule": "fail_on_sensitive_text",
                "video": label,
                "categories": sorted(video.text_pattern_counts),
                "matches": sum(video.text_pattern_counts.values()),
            })
        if rules.fail_on_sensitive_metadata and video.sensitive_metadata_keys:
            violations.append({
                "rule": "fail_on_sensitive_metadata",
                "video": label,
                "categories": sorted(video.sensitive_metadata_keys),
            })
        if rules.fail_on_quality_limited and video.quality_limited:
            violations.append({"rule": "fail_on_quality_limited", "video": label})
    if rules.fail_on_incomplete_scan and not report.summary.complete:
        violations.append({"rule": "fail_on_incomplete_scan"})

    return {
        "policy_version": policy.version,
        "policy_name": policy.name,
        "rules": rules.model_dump(mode="json"),
        "passed": not violations,
        "violations": violations,
    }
