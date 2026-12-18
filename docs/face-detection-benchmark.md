# Face detection benchmark

This benchmark measures the face detector against human-labelled frames. It is designed to reveal false positives and missed faces before detector thresholds or model behaviour are changed.

## Evaluation protocol

Use a representative, permission-cleared set of frames. Label each selected frame with exactly one scenario:

- **frontal**
- **three_quarter**
- **profile**
- **distant**
- **partially_occluded**
- **glasses_or_headwear**
- **no_face**

A frame can contain multiple faces. Add one bounding box per visible face. For a negative frame, set the scenario to **no_face** and faces to an empty array. Do not label hands, clothing, ordinary objects or scenery as faces. Annotate all visible faces in each selected frame, including small or distant faces. Use pixel coordinates in the original frame dimensions.

To reduce annotation bias, label frames before reviewing detector boxes where practical. Have a second reviewer independently check a subset and resolve disagreements before treating labels as ground truth. Record the source dataset revision, frame selection method, annotation version and reviewer process alongside the benchmark artifact. Do not commit source videos or identifiable frames unless the dataset licence and consent permit redistribution; publish annotations only when permitted.

## Annotation file

Create a UTF-8 JSON file with this structure. The video value is the exact dataset-relative path used by the Scan Report inventory, with forward slashes. Frame indices are zero-based.

~~~json
{
  "schema_version": "1.0",
  "frames": [
    {
      "video": "clips/example.mp4",
      "frame_index": 0,
      "scenario": "frontal",
      "faces": [
        { "x": 120, "y": 60, "width": 80, "height": 95 }
      ]
    },
    {
      "video": "clips/example.mp4",
      "frame_index": 30,
      "scenario": "no_face",
      "faces": []
    }
  ]
}
~~~

The example coordinates are illustrative only. Use coordinates from the actual annotated frames. Every frame/path pair must be unique. A non-negative scenario must have at least one ground-truth face box; no_face must have none.

## Run a benchmark

First create a Scan Report with face detection enabled. For video benchmarks, use --all-frames when practical so the annotated frame indices are inspected. Keep the same Scan Report when comparing annotation revisions, and generate a new report when comparing detector versions.

~~~powershell
lethe scan .\datasets\benchmark-video --all-frames --no-metadata --ocr off --output .\out\benchmark-report.json
python -m lethe.benchmark.face_detection .\out\benchmark-report.json .\benchmarks\face-annotations.json --iou 0.5 --output .\out\face-benchmark-metrics.json
~~~

The face scanner must have completed and the report's detection events must not be truncated. The evaluator only scores annotated frames; detections on unannotated frames are intentionally excluded.

## Matching and metrics

A predicted box and a human-labelled box match when their intersection-over-union (IoU) is at least the configured threshold (default 0.5). Matching is one-to-one within each frame and maximizes the number of valid matches. Unmatched predictions are false positives (FP); unmatched labelled faces are false negatives (FN); matched pairs are true positives (TP).

- Precision = TP / (TP + FP)
- Recall = TP / (TP + FN)
- F1 = harmonic mean of precision and recall

Metrics are reported overall and separately for each scenario. A metric is null when its denominator is zero. The evaluator does not report TN or classification accuracy: object detection has no finite, meaningful background-instance count unless a separate background-region protocol is defined.

## Reporting discipline

- Report the number of annotated frames and the IoU threshold with every result.
- Compare detector versions on the exact same annotated frame set.
- Keep per-scenario results; a strong frontal score must not hide poor profile recall.
- Do not tune thresholds on the final held-out evaluation set. Use a separate development set for tuning, then evaluate once on held-out frames.
- A benchmark score is not a guarantee of privacy. Missed faces can remain unblurred, and detection accuracy does not establish de-identification quality.
- This evaluator measures frame-local face boxes only. It does not perform identity recognition, cross-video matching or person tracking.


## Visual review (recommended)

After evaluation, render every annotated frame with human ground-truth boxes in green and detector predictions in red. This makes missed faces and false positives inspectable before changing detector behaviour. The review tool reads source videos locally and writes review images plus a JSON index; do not commit identifiable source frames unless redistribution is permitted.

```powershell
python benchmarks/review_faces.py .\out\benchmark-report.json .\benchmarks\face-annotations.json .\datasets\benchmark-video .\out\face-review
```

Open the images in `face-review` and inspect dense scenes, overexposed frames, distant faces, profiles and all no-face examples. The generated `review-index.json` records each rendered frame and includes the evaluator metrics. Green boxes are human annotations; red boxes are detector predictions. A red box overlapping a green box is not automatically a correct match—the IoU evaluator determines TP/FP/FN.
