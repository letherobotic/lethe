"""Render human annotations and detector predictions for visual benchmark review.

Usage:
    python benchmarks/review_faces.py REPORT ANNOTATIONS DATASET_ROOT OUTPUT_DIR

Ground-truth boxes are green; detector predictions are red. Source videos and rendered
frames stay local and are not added to the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from lethe.benchmark.face_detection import evaluate
from lethe.inventory.digest import path_identifier
from lethe.scan._deps import import_cv2


def _video_path(root: Path, relative: str) -> Path:
    """Resolve a dataset-relative video path without allowing escape from root."""
    base = root.resolve()
    candidate = (base / relative).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Video path escapes dataset root: {relative}") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"Annotated video does not exist: {candidate}")
    return candidate


def _prediction_index(report: dict[str, Any]) -> dict[tuple[str, int], list[dict[str, Any]]]:
    salt = report["path_salt"]
    indexed: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for event in report["events"]:
        if event.get("category") == "face":
            indexed[(event["path_id"], event["frame_index"])].append(event["bounding_box"])
    return indexed


def _draw_box(cv2: Any, frame: Any, box: dict[str, Any], color: tuple[int, int, int],
              label: str) -> None:
    x = round(float(box["x"]))
    y = round(float(box["y"]))
    width = round(float(box["width"]))
    height = round(float(box["height"]))
    cv2.rectangle(frame, (x, y), (x + width, y + height), color, 2)
    cv2.putText(
        frame, label, (x, max(18, y - 6)),
        cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA,
    )


def render_review(
    report: dict[str, Any],
    annotations: dict[str, Any],
    dataset_root: Path,
    output_dir: Path,
    iou_threshold: float = 0.5,
) -> dict[str, Any]:
    """Render every annotated frame with GT (green) and predictions (red)."""
    metrics = evaluate(report, annotations, iou_threshold)
    cv2 = import_cv2()
    predictions = _prediction_index(report)
    output_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[dict[str, Any]] = []
    capture_cache: dict[Path, Any] = {}
    salt = report["path_salt"]

    try:
        for index, item in enumerate(annotations["frames"]):
            relative = item["video"].replace("\\", "/")
            video = _video_path(dataset_root, relative)
            capture = capture_cache.get(video)
            if capture is None:
                capture = cv2.VideoCapture(str(video))
                if not capture.isOpened():
                    capture.release()
                    raise OSError(f"Could not open annotated video: {video}")
                capture_cache[video] = capture

            frame_index = item["frame_index"]
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = capture.read()
            if not ok or frame is None:
                raise ValueError(f"Could not read frame {frame_index} from {relative}")

            for box in item["faces"]:
                _draw_box(cv2, frame, box, (0, 200, 0), "GROUND TRUTH")
            path_id = path_identifier(relative, salt)
            for box in predictions.get((path_id, frame_index), []):
                _draw_box(cv2, frame, box, (0, 0, 255), "PREDICTION")

            title = f"{item['scenario']} | frame {frame_index} | GT green / prediction red"
            cv2.putText(
                frame, title, (12, 28), cv2.FONT_HERSHEY_SIMPLEX,
                0.65, (255, 255, 255), 2, cv2.LINE_AA,
            )
            filename = f"{index:05d}_{item['scenario']}_frame_{frame_index:08d}.jpg"
            destination = output_dir / filename
            if not cv2.imwrite(str(destination), frame):
                raise OSError(f"Could not write review image: {destination}")
            rendered.append({
                "video": relative,
                "frame_index": frame_index,
                "scenario": item["scenario"],
                "image": filename,
                "ground_truth_faces": len(item["faces"]),
                "predictions": len(predictions.get((path_id, frame_index), [])),
            })
    finally:
        for capture in capture_cache.values():
            capture.release()

    result = {
        "review_schema": "lethe-face-review-1.0",
        "annotated_frames": len(rendered),
        "images": rendered,
        "metrics": metrics,
        "legend": {"green": "human ground truth", "red": "detector prediction"},
    }
    (output_dir / "review-index.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render annotated face benchmark frames for visual review."
    )
    parser.add_argument("report", type=Path, help="Lethe Scan Report JSON")
    parser.add_argument("annotations", type=Path, help="Human annotation JSON")
    parser.add_argument("dataset_root", type=Path, help="Root directory of the source videos")
    parser.add_argument("output_dir", type=Path, help="Directory for local review images")
    parser.add_argument("--iou", type=float, default=0.5, help="IoU threshold (default: 0.5)")
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
        result = render_review(
            report, annotations, args.dataset_root, args.output_dir, args.iou
        )
        print(
            f"Rendered {result['annotated_frames']} review frames to {args.output_dir}"
        )
        print(f"Metrics: {args.output_dir / 'review-index.json'}")
        return 0
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        print(f"Face review error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
