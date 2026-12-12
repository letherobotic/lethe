from typer.testing import CliRunner

from lethe.cli import app
from lethe.scan.assessment import render_assessment_html
from lethe.scan.models import (
    ReportDataset,
    SamplingPolicy,
    ScannerResult,
    ScanReport,
    ScanSummary,
    TabularFileResult,
    TabularFinding,
    VideoResult,
)


def sample_report() -> ScanReport:
    return ScanReport(
        report_id="assessment-test",
        created_at="2026-12-10T12:00:00Z",
        lethe_version="0.5.0",
        dataset=ReportDataset(format="lerobot", format_version="v3.0"),
        inventory_sha256="a" * 64,
        path_salt="b" * 32,
        file_count=4,
        sampling=SamplingPolicy(interval_seconds=1.0, min_frames_per_video=3, max_frames_per_video=30),
        scanners=(
            ScannerResult(name="face-detection", version="yunet", status="completed"),
            ScannerResult(name="ocr-text", version="rapidocr", status="completed"),
        ),
        videos=(
            VideoResult(
                path_id="c" * 64, readable=True, sampling_complete=True,
                planned_sample_count=2, frame_count=100,
                sampled_frame_indices=(10, 50), face_outcome="no_detection_in_sample",
                text_outcome="text_detected", text_frames_examined=2,
                frames_with_text=1, text_pattern_counts={"email": 2},
                total_face_detections=0, frames_with_faces=0,
            ),
        ),
        tabular_files=(
            TabularFileResult(
                path_id="d" * 64, readable=True, rows_total=10, rows_examined=10,
                scan_complete=True, columns_inspected=2,
                findings=(TabularFinding(
                    column="action", category="motion_or_control_data", severity="review",
                    schema_match=True, value_matches=0, note="Review robot control data."
                ),),
            ),
        ),
        summary=ScanSummary(
            overall="findings_detected", complete=False, videos_total=1, videos_readable=1,
            videos_with_face_detections=0, videos_with_audio=0,
            videos_with_sensitive_metadata=0, sampled_frame_coverage=0.02,
            videos_with_text=1, videos_with_sensitive_text=1, videos_quality_limited=0,
        ),
    )


def test_assessment_contains_customer_context_and_measured_scope():
    page = render_assessment_html(
        sample_report(),
        organization="Example Robotics",
        dataset_name="warehouse-demo",
        source_url="https://huggingface.co/datasets/example/warehouse-demo",
        revision="abc123",
    )
    assert "Example Robotics" in page
    assert "warehouse-demo" in page
    assert "abc123" in page
    assert "2" in page
    assert "2.000%" in page
    assert "OCR sensitive-pattern matches" in page
    assert "not confirmed identities or confirmed licence plates" in page
    assert "not an exhaustive privacy audit" in page


def test_assessment_escapes_untrusted_metadata():
    page = render_assessment_html(
        sample_report(), organization='<script>alert("x")</script>',
        dataset_name="dataset & test",
    )
    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page
    assert "dataset &amp; test" in page


def test_assessment_does_not_report_zero_when_face_scanner_unavailable():
    report = sample_report().model_copy(
        update={"scanners": (ScannerResult(name="face-detection", version="none", status="unavailable"),)}
    )
    page = render_assessment_html(report, organization="Lab", dataset_name="data")
    assert ">Not available<" in page

def test_assessment_cli_writes_recipient_specific_html(tmp_path):
    report_path = tmp_path / "scan.json"
    report_path.write_text(sample_report().model_dump_json(), encoding="utf-8")
    output = tmp_path / "assessment.html"
    result = CliRunner().invoke(
        app,
        [
            "assessment", str(report_path),
            "--organization", "Robotics Lab",
            "--dataset-name", "warehouse-v2",
            "--html", str(output),
        ],
    )
    assert result.exit_code == 0, result.output
    page = output.read_text(encoding="utf-8")
    assert "Robotics Lab" in page
    assert "warehouse-v2" in page
