"""Customer-facing dataset assessment report rendering.

This report packages scan evidence for a dataset owner. It does not upgrade sampled
inspection into an exhaustive privacy audit or a legal/compliance certification.
"""

import html

from lethe.passport.models import DatasetPassport
from lethe.scan.html import render_html
from lethe.scan.models import ScanReport


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def render_assessment_html(
    report: ScanReport,
    *,
    organization: str,
    dataset_name: str,
    source_url: str | None = None,
    revision: str | None = None,
    passport: DatasetPassport | None = None,
    report_sha256: str | None = None,
) -> str:
    """Render a prospect-ready cover followed by the full technical scan report."""
    videos = report.videos
    sampled_frames = sum(len(video.sampled_frame_indices) for video in videos)
    total_frames = sum(video.frame_count or 0 for video in videos)
    face_scanner = next((s for s in report.scanners if s.name == "face-detection"), None)
    ocr_scanner = next((s for s in report.scanners if s.name == "ocr-text"), None)
    face_count: str | int = (
        sum(video.total_face_detections for video in videos)
        if face_scanner is not None and face_scanner.status == "completed"
        else "Not available"
    )
    face_frames: str | int = (
        sum(video.frames_with_faces for video in videos)
        if face_scanner is not None and face_scanner.status == "completed"
        else "Not available"
    )
    ocr_pattern_matches: str | int = (
        sum(sum(video.text_pattern_counts.values()) for video in videos)
        if ocr_scanner is not None and ocr_scanner.status == "completed"
        else "Not available"
    )
    text_frames = (
        sum(video.frames_with_text for video in videos)
        if ocr_scanner is not None and ocr_scanner.status == "completed"
        else "Not available"
    )
    pattern_totals: dict[str, int] = {}
    if ocr_scanner is not None and ocr_scanner.status == "completed":
        for video in videos:
            for category, count in video.text_pattern_counts.items():
                pattern_totals[category] = pattern_totals.get(category, 0) + count
    pattern_breakdown = (
        ", ".join(f"{category}: {count}" for category, count in sorted(pattern_totals.items()))
        if pattern_totals else (
            "No sensitive text patterns detected in the OCR sample."
            if ocr_scanner is not None and ocr_scanner.status == "completed"
            else "Not available"
        )
    )
    tabular_findings = sum(len(item.findings) for item in report.tabular_files)
    tabular_rows = sum(item.rows_examined for item in report.tabular_files)
    quality_limited = report.summary.videos_quality_limited
    coverage = (
        "unknown" if report.summary.sampled_frame_coverage is None
        else f"{report.summary.sampled_frame_coverage:.3%}"
    )

    metadata = [
        ("Dataset format", f"{report.dataset.format} {report.dataset.format_version}"),
        ("Files inventoried", str(report.file_count)),
        ("Dataset revision", revision or "Not supplied"),
        ("Source", source_url or "Not supplied"),
        ("Assessment generated", report.created_at),
        ("Lethe version", report.lethe_version),
    ]
    metadata_html = "".join(
        f"<dt>{_e(label)}</dt><dd>{_e(value)}</dd>" for label, value in metadata
    )
    metrics = [
        (str(report.summary.videos_total), "videos in scan"),
        (f"{sampled_frames:,}", "frames sampled"),
        (f"{coverage}", "frame coverage"),
        (str(face_count), "face detections"),
        (str(face_frames), "sampled frames with faces"),
        (str(text_frames), "frames with OCR text"),
        (str(ocr_pattern_matches), "OCR sensitive-pattern matches"),
        (f"{tabular_rows:,}", "tabular rows examined"),
        (str(tabular_findings), "tabular review flags"),
    ]
    metrics_html = "".join(
        f'<div class="assessment-metric"><b>{_e(value)}</b><span>{_e(label)}</span></div>'
        for value, label in metrics
    )
    notes = [
        f"{quality_limited} video(s) were marked quality-limited; negative detections in those videos are less reliable.",
        f"Face detector status: {face_scanner.status if face_scanner else 'not configured'}.",
        f"OCR status: {ocr_scanner.status if ocr_scanner else 'not configured'}.",
        f"OCR pattern breakdown: {pattern_breakdown}",
        "OCR pattern matches are text-pattern signals, not confirmed identities or confirmed licence plates.",
        "No detections in the inspected sample do not establish that the full dataset is free of personal information.",
    ]
    if total_frames:
        notes.insert(0, f"Sampled {sampled_frames:,} of {total_frames:,} frames ({coverage}) across readable video.")
    notes_html = "".join(f"<li>{_e(note)}</li>" for note in notes)

    base = render_html(report, passport=passport, report_sha256=report_sha256)
    style = """
.assessment-cover{border:1px solid var(--line);border-radius:12px;padding:22px;margin:0 0 28px;
background:linear-gradient(135deg,var(--card),var(--bg))}
.assessment-brand{font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--muted);font-weight:700}
.assessment-cover h1{font-size:30px;margin:10px 0 4px}
.assessment-sub{color:var(--muted);margin:0 0 20px}
.assessment-meta{display:grid;grid-template-columns:max-content 1fr;gap:5px 16px;margin:16px 0}
.assessment-meta dt{color:var(--muted)}.assessment-meta dd{margin:0;overflow-wrap:anywhere}
.assessment-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:8px;margin:20px 0}
.assessment-metric{border:1px solid var(--line);border-radius:8px;padding:12px;background:var(--bg)}
.assessment-metric b{display:block;font-size:22px}.assessment-metric span{font-size:12px;color:var(--muted)}
.assessment-note{font-size:13px;color:var(--muted)}
@media print{.assessment-cover{break-inside:avoid}}
"""
    base = base.replace("</style>", style + "</style>", 1)
    cover = f"""
<section class="assessment-cover">
  <div class="assessment-brand">Lethe · Dataset assessment</div>
  <h1>Dataset inspection report</h1>
  <p class="assessment-sub">Prepared for <strong>{_e(organization)}</strong> · {_e(dataset_name)}</p>
  <dl class="assessment-meta">{metadata_html}</dl>
  <div class="assessment-metrics">{metrics_html}</div>
  <h2>Assessment notes</h2>
  <ul>{notes_html}</ul>
  <p class="assessment-note">This assessment describes only the files, frames, metadata and tabular rows inspected by this run. It is not an exhaustive privacy audit, legal opinion, consent verification or certification.</p>
</section>
"""
    return base.replace("<body><main>", "<body><main>" + cover, 1)
