"""Evaluate face detections against human-labelled video frames.

The evaluator uses one-to-one IoU matching. It intentionally reports TP, FP and FN
rather than accuracy/TN, which are not well-defined for object detection without a
separate universe of background regions.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from lethe.inventory.digest import path_identifier

SCENARIOS = (
    "frontal", "three_quarter", "profile", "distant",
    "partially_occluded", "glasses_or_headwear", "no_face",
)


def _number(value: Any, label: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{label} must be a number")
    result = float(value)
    if not math.isfinite(result) or (positive and result <= 0) or (not positive and result < 0):
        raise ValueError(f"{label} is outside the allowed range")
    return result


def _box(raw: Any, label: str) -> tuple[float, float, float, float]:
    if not isinstance(raw, dict):
        raise TypeError(f"{label} must be an object")
    return (
        _number(raw.get("x"), f"{label}.x"),
        _number(raw.get("y"), f"{label}.y"),
        _number(raw.get("width"), f"{label}.width", positive=True),
        _number(raw.get("height"), f"{label}.height", positive=True),
    )


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    left, top = max(ax, bx), max(ay, by)
    right, bottom = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    union = aw * ah + bw * bh - intersection
    return intersection / union if union else 0.0


def _metrics(tp: int, fp: int, fn: int) -> dict[str, int | float | None]:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else (0.0 if precision == 0 or recall == 0 else None)
    )
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def evaluate(report: dict[str, Any], annotations: dict[str, Any], iou_threshold: float = 0.5) -> dict[str, Any]:
    """Return aggregate and per-scenario object-detection metrics."""
    if not isinstance(report, dict):
        raise TypeError("Scan Report must be a JSON object")
    if not isinstance(annotations, dict):
        raise TypeError("Annotation file must be a JSON object")
    schema_version = annotations.get("schema_version")
    if schema_version is not None and schema_version != "1.0":
        raise ValueError("Unsupported annotation schema_version; expected 1.0")
    threshold = _number(iou_threshold, "IoU threshold")
    if threshold <= 0 or threshold > 1:
        raise ValueError("IoU threshold must be greater than 0 and at most 1")
    if report.get("events_truncated") is True:
        raise ValueError("Scan Report events are truncated; benchmark evaluation is unsafe")
    salt = report.get("path_salt")
    if not isinstance(salt, str) or len(salt) != 32:
        raise ValueError("Scan Report is missing a valid path_salt")
    scanners = report.get("scanners")
    if not isinstance(scanners, list) or any(not isinstance(item, dict) for item in scanners):
        raise ValueError("Scan Report scanners must be an array of objects")
    scanner = next((s for s in scanners if s.get("name") == "face-detection"), None)
    if not scanner or scanner.get("status") != "completed":
        raise ValueError("Face-detection scanner must have completed successfully")
    raw_events = report.get("events")
    if not isinstance(raw_events, list) or any(not isinstance(item, dict) for item in raw_events):
        raise ValueError("Scan Report events must be an array of objects")

    raw_frames = annotations.get("frames")
    if not isinstance(raw_frames, list) or not raw_frames:
        raise ValueError("Annotation file must contain a non-empty frames array")
    truth: dict[tuple[str, int], tuple[str, list[tuple[float, float, float, float]]]] = {}
    for index, frame in enumerate(raw_frames):
        if not isinstance(frame, dict):
            raise TypeError(f"frames[{index}] must be an object")
        video = frame.get("video")
        if not isinstance(video, str) or not video or "\x00" in video:
            raise ValueError(f"frames[{index}].video must be a safe dataset-relative path")
        video = video.replace("\\", "/")
        if video.startswith("/") or ":" in video or ".." in Path(video).parts or video in {".", ""}:
            raise ValueError(f"frames[{index}].video must be a safe dataset-relative path")
        frame_index = frame.get("frame_index")
        if isinstance(frame_index, bool) or not isinstance(frame_index, int) or frame_index < 0:
            raise ValueError(f"frames[{index}].frame_index must be a non-negative integer")
        scenario = frame.get("scenario")
        if scenario not in SCENARIOS:
            raise ValueError(f"frames[{index}].scenario must be one of: {', '.join(SCENARIOS)}")
        boxes_raw = frame.get("faces")
        if not isinstance(boxes_raw, list):
            raise TypeError(f"frames[{index}].faces must be an array (use [] for no face)")
        if scenario == "no_face" and boxes_raw:
            raise ValueError(f"frames[{index}] is no_face but contains face annotations")
        if scenario != "no_face" and not boxes_raw:
            raise ValueError(f"frames[{index}] needs at least one face annotation")
        key = (path_identifier(video, salt), frame_index)
        if key in truth:
            raise ValueError(f"Duplicate annotation for {video} frame {frame_index}")
        truth[key] = (scenario, [_box(box, f"frames[{index}].faces[{j}]") for j, box in enumerate(boxes_raw)])

    predictions: dict[tuple[str, int], list[tuple[float, float, float, float]]] = defaultdict(list)
    for event_index, event in enumerate(raw_events):
        if event.get("category") != "face":
            continue
        path_id = event.get("path_id")
        frame_index = event.get("frame_index")
        if not isinstance(path_id, str) or not path_id:
            raise ValueError(f"events[{event_index}].path_id must be a non-empty string")
        if isinstance(frame_index, bool) or not isinstance(frame_index, int) or frame_index < 0:
            raise ValueError(f"events[{event_index}].frame_index must be a non-negative integer")
        box = _box(event.get("bounding_box"), f"events[{event_index}].bounding_box")
        key = (path_id, frame_index)
        if key in truth:
            predictions[key].append(box)

    counts: dict[str, list[int]] = {scenario: [0, 0, 0] for scenario in SCENARIOS}
    for key, (scenario, expected) in truth.items():
        found = predictions.get(key, [])
        # Maximum-cardinality bipartite matching avoids greedy IoU assignments
        # that can incorrectly leave a second valid face unmatched.
        edges = [
            sorted(
                (( _iou(pred, actual), gi) for gi, actual in enumerate(expected)),
                reverse=True,
            )
            for pred in found
        ]
        edges = [[gi for overlap, gi in row if overlap >= threshold] for row in edges]
        matched_prediction_by_truth: dict[int, int] = {}

        def assign(
            pi: int,
            visited: set[int],
            adjacency: list[list[int]] = edges,
            matched: dict[int, int] = matched_prediction_by_truth,
        ) -> bool:
            for gi in adjacency[pi]:
                if gi in visited:
                    continue
                visited.add(gi)
                previous = matched.get(gi)
                if previous is None or assign(previous, visited, adjacency, matched):
                    matched[gi] = pi
                    return True
            return False

        for pi in range(len(found)):
            assign(pi, set())
        tp = len(matched_prediction_by_truth)
        bucket = counts[scenario]
        bucket[0] += tp
        bucket[1] += len(found) - tp
        bucket[2] += len(expected) - tp

    total = [sum(counts[name][i] for name in SCENARIOS) for i in range(3)]
    per_scenario = {
        name: {
            "annotated_frames": sum(1 for item in truth.values() if item[0] == name),
            **_metrics(*counts[name]),
        }
        for name in SCENARIOS
    }
    return {
        "benchmark_schema": "lethe-face-benchmark-1.0",
        "iou_threshold": threshold,
        "detector": {"name": scanner.get("version"), "parameters": scanner.get("parameters", {})},
        "annotated_frames": len(truth),
        "overall": _metrics(*total),
        "by_scenario": per_scenario,
        "limitations": [
            "Metrics apply only to explicitly annotated frames, not the full dataset or video.",
            "A detection is a true positive only when its IoU meets the configured threshold.",
            "True negatives and classification accuracy are not reported for object detection.",
            "Frames without annotations are excluded; annotate negative frames with no_face and faces [].",
            "This measures frame-local boxes, not unique people, identity, tracking or de-identification quality.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate a Lethe face Scan Report against human annotations.")
    parser.add_argument("report", type=Path, help="Lethe Scan Report JSON")
    parser.add_argument("annotations", type=Path, help="Human annotation JSON")
    parser.add_argument("--iou", type=float, default=0.5, help="Minimum IoU for a match (default: 0.5)")
    parser.add_argument("--output", type=Path, help="Write metrics JSON to this path (otherwise stdout)")
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
        result = evaluate(report, annotations, args.iou)
        rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
            print(f"Wrote benchmark metrics: {args.output}")
        else:
            sys.stdout.write(rendered)
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Benchmark error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
