from __future__ import annotations

import pytest

from lethe.benchmark.face_detection import evaluate


def fixture_data():
    from lethe.inventory.digest import path_identifier

    salt = "a" * 32
    path_id = path_identifier("clip.mp4", salt)
    report = {
        "path_salt": salt,
        "events_truncated": False,
        "scanners": [{"name": "face-detection", "status": "completed", "version": "test-detector", "parameters": {"threshold": 0.7}}],
        "events": [
            {"category": "face", "path_id": path_id, "frame_index": 0,
             "bounding_box": {"x": 10, "y": 10, "width": 20, "height": 20}},
            {"category": "face", "path_id": path_id, "frame_index": 1,
             "bounding_box": {"x": 70, "y": 70, "width": 10, "height": 10}},
        ],
    }
    annotations = {"frames": [
        {"video": "clip.mp4", "frame_index": 0, "scenario": "frontal",
         "faces": [{"x": 10, "y": 10, "width": 20, "height": 20}]},
        {"video": "clip.mp4", "frame_index": 1, "scenario": "no_face", "faces": []},
        {"video": "clip.mp4", "frame_index": 2, "scenario": "profile",
         "faces": [{"x": 30, "y": 30, "width": 12, "height": 12}]},
    ]}
    return report, annotations


def test_evaluate_counts_tp_fp_and_fn():
    report, annotations = fixture_data()
    result = evaluate(report, annotations)
    assert result["overall"]["tp"] == 1
    assert result["overall"]["fp"] == 1
    assert result["overall"]["fn"] == 1
    assert result["overall"]["precision"] == pytest.approx(0.5)
    assert result["overall"]["recall"] == pytest.approx(0.5)
    assert result["by_scenario"]["frontal"]["tp"] == 1
    assert result["by_scenario"]["no_face"]["fp"] == 1
    assert result["by_scenario"]["profile"]["fn"] == 1


def test_evaluate_rejects_truncated_events():
    report, annotations = fixture_data()
    report["events_truncated"] = True
    with pytest.raises(ValueError, match="truncated"):
        evaluate(report, annotations)


def test_evaluate_rejects_invalid_scenario_and_iou():
    report, annotations = fixture_data()
    annotations["frames"][0]["scenario"] = "unknown"
    with pytest.raises(ValueError, match="scenario"):
        evaluate(report, annotations)
    report, annotations = fixture_data()
    with pytest.raises(ValueError, match="IoU"):
        evaluate(report, annotations, 0)


def test_evaluate_requires_completed_face_scanner():
    report, annotations = fixture_data()
    report["scanners"][0]["status"] = "partial"
    with pytest.raises(ValueError, match="completed"):
        evaluate(report, annotations)


def test_matching_maximizes_valid_one_to_one_pairs():
    from lethe.inventory.digest import path_identifier

    salt = "b" * 32
    path_id = path_identifier("clip.mp4", salt)
    report = {
        "path_salt": salt,
        "events_truncated": False,
        "scanners": [{"name": "face-detection", "status": "completed", "version": "test", "parameters": {}}],
        "events": [
            {"category": "face", "path_id": path_id, "frame_index": 4,
             "bounding_box": {"x": 0, "y": 0, "width": 10, "height": 10}},
            {"category": "face", "path_id": path_id, "frame_index": 4,
             "bounding_box": {"x": 0, "y": 2, "width": 10, "height": 10}},
        ],
    }
    annotations = {"frames": [
        {"video": "clip.mp4", "frame_index": 4, "scenario": "frontal", "faces": [
            {"x": 0, "y": 0, "width": 10, "height": 10},
            {"x": 2, "y": 0, "width": 10, "height": 10},
        ]}
    ]}
    result = evaluate(report, annotations, 0.5)
    assert result["overall"]["tp"] == 2
    assert result["overall"]["fp"] == 0
    assert result["overall"]["fn"] == 0



def test_evaluate_rejects_non_object_inputs():
    with pytest.raises(TypeError, match="Scan Report"):
        evaluate([], {})
    with pytest.raises(TypeError, match="Annotation file"):
        evaluate(fixture_data()[0], [])


def test_evaluate_rejects_unknown_annotation_schema():
    report, annotations = fixture_data()
    annotations["schema_version"] = "99.0"
    with pytest.raises(ValueError, match="schema_version"):
        evaluate(report, annotations)


@pytest.mark.parametrize("events", [None, {}, ["not-an-object"]])
def test_evaluate_rejects_malformed_event_collection(events):
    report, annotations = fixture_data()
    report["events"] = events
    with pytest.raises(ValueError, match="events"):
        evaluate(report, annotations)


@pytest.mark.parametrize(
    "event_update, message",
    [
        ({"path_id": None}, "path_id"),
        ({"frame_index": True}, "frame_index"),
        ({"frame_index": -1}, "frame_index"),
        ({"bounding_box": {"x": 0, "y": 0, "width": 0, "height": 10}}, "width"),
    ],
)
def test_evaluate_rejects_malformed_face_events(event_update, message):
    report, annotations = fixture_data()
    report["events"][0].update(event_update)
    with pytest.raises((TypeError, ValueError), match=message):
        evaluate(report, annotations)


def test_evaluate_rejects_malformed_scanner_collection():
    report, annotations = fixture_data()
    report["scanners"] = [{"name": "face-detection"}, None]
    with pytest.raises(ValueError, match="scanners"):
        evaluate(report, annotations)
