"""Human-readable rendering of a scan report."""

from lethe.scan.models import ScanReport

_HEADLINES = {
    "findings_detected": "Findings detected in inspected frames — review before sharing.",
    "incomplete": "Scan incomplete — some scanners or videos could not run. No clean claim.",
    "no_detections_in_sample": "No detections in inspected frames. This is NOT a clean bill of health.",
    "no_media_found": "No video files were found; nothing was inspected.",
}


def render_markdown(report: ScanReport) -> str:
    s = report.summary
    coverage = "unknown" if s.sampled_frame_coverage is None else f"{s.sampled_frame_coverage:.2%}"
    face_coverage = "not run" if s.face_frame_coverage is None else f"{s.face_frame_coverage:.2%}"
    quality_coverage = "unknown" if s.quality_frame_coverage is None else f"{s.quality_frame_coverage:.2%}"
    text_coverage = "not run" if s.text_frame_coverage is None else f"{s.text_frame_coverage:.2%}"
    lines = [
        "# Lethe scan report",
        "",
        f"**Result:** {_HEADLINES[s.overall]}",
        "",
        f"- Dataset format: {report.dataset.format} {report.dataset.format_version} ({report.file_count} files)",
        f"- Inventory digest: {report.inventory_sha256}",
        f"- Dataset stable during scan: {'yes' if report.dataset_stable else 'NO'}",
        f"- Report ID: {report.report_id} — created {report.created_at} with Lethe {report.lethe_version}",
        (
            "- Frame processing: every reported frame (exhaustive mode)"
            if report.sampling.all_frames
            else (
                f"- Sampling target interval: {report.sampling.interval_seconds}s; "
                f"{report.sampling.min_frames_per_video}–{report.sampling.max_frames_per_video} "
                f"frames per video (actual coverage: {coverage})"
            )
        ),
        f"- Face scanner frame coverage: {face_coverage}",
        f"- Frame-quality coverage: {quality_coverage}",
        f"- OCR frame coverage: {text_coverage}",
        "",
        "## Summary",
        "",
        f"- Videos: {s.videos_total} ({s.videos_readable} readable)",
        f"- Parquet files: {len(report.tabular_files)} ({sum(1 for item in report.tabular_files if item.readable)} readable)",
        f"- Tabular findings: {sum(len(item.findings) for item in report.tabular_files)}",
        f"- With face detections: {s.videos_with_face_detections}",
        f"- With an audio stream: {s.videos_with_audio}",
        f"- With sensitive metadata tags: {s.videos_with_sensitive_metadata}",
        (
            f"- With detected text (OCR): {s.videos_with_text} "
            f"(sensitive text patterns: {s.videos_with_sensitive_text})"
        ),
        f"- Quality-limited videos (negative results less reliable): {s.videos_quality_limited}",
        "",
        "## Scanners",
        "",
        "| Scanner | Version | Status | Detail |",
        "| --- | --- | --- | --- |",
    ]
    for scanner in report.scanners:
        lines.append(
            f"| {scanner.name} | {scanner.version} | {scanner.status} | "
            f"{scanner.detail or ''} |"
        )
    lines += ["", "## Videos", ""]
    if report.videos:
        lines += [
            (
                "| Video ID | Sampling | Faces | Frames with faces / face frames examined | Text | Text patterns "
                "| Quality | Audio | Sensitive tags | Scan note |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for video in report.videos:
            audio = "unknown" if video.has_audio is None else ("yes" if video.has_audio else "no")
            tags = ", ".join(video.sensitive_metadata_keys) or "-"
            sampling = (
                f"{len(video.sampled_frame_indices)}/{video.planned_sample_count} samples"
                if video.sampling_complete
                else f"PARTIAL {len(video.sampled_frame_indices)}/{video.planned_sample_count}"
            )
            patterns = ", ".join(
                f"{key}x{count}" for key, count in sorted(video.text_pattern_counts.items())
            ) or "-"
            quality = (
                f"dark {video.frames_low_light}/blur {video.frames_blurry}/"
                f"glare {video.frames_glare}/flat {video.frames_low_contrast}"
                + (" LIMITED" if video.quality_limited else "")
            )
            lines.append(
                f"| {video.path_id[:12]} | {sampling} | {video.face_outcome} | "
                f"{video.frames_with_faces}/{video.face_frames_examined} | "
                f"{video.text_outcome} {video.frames_with_text}/{video.text_frames_examined} | "
                f"{patterns} | {quality} | {audio} | {tags} | {video.scan_error or '-'} |"
            )
    else:
        lines.append("_No videos._")
    lines += ["", "## Parquet findings", ""]
    if report.tabular_files:
        lines += [
            "| File ID | Rows examined | Scan | Column | Category | Severity | Value matches |",
            "| --- | ---: | --- | --- | --- | --- | ---: |",
        ]
        for item in report.tabular_files:
            if not item.findings:
                state = "complete" if item.scan_complete else "PARTIAL"
                lines.append(f"| {item.path_id[:12]} | {item.rows_examined} | {state} | - | - | - | 0 |")
            for finding in item.findings:
                state = "complete" if item.scan_complete else "PARTIAL"
                lines.append(
                    f"| {item.path_id[:12]} | {item.rows_examined} | {state} | "
                    f"{finding.column} | {finding.category} | {finding.severity} | "
                    f"{finding.value_matches} |"
                )
    else:
        lines.append("_No tabular files inspected._")
    lines += ["", "## Detection events", ""]
    if report.events:
        lines += [
            (
                "| Event | Category | File ID | Timestamp | Frame | Bounding box (x, y, w, h) | "
                "Signals | Confidence | Detector |"
            ),
            "| --- | --- | --- | ---: | ---: | --- | --- | ---: | --- |",
        ]
        for event in report.events[:200]:
            box = event.bounding_box
            timestamp = (
                f"{event.timestamp_seconds:.3f}s"
                if event.timestamp_seconds is not None
                else "unknown"
            )
            confidence = (
                f"{event.confidence:.3f}" if event.confidence is not None else "not provided"
            )
            signals = ", ".join(event.signals) or "-"
            lines.append(
                f"| {event.event_id[:8]} | {event.category} | {event.path_id[:12]} | "
                f"{timestamp} | {event.frame_index} | "
                f"({box.x:.1f}, {box.y:.1f}, {box.width:.1f}, {box.height:.1f}) | "
                f"{signals} | {confidence} | {event.detector}@{event.detector_version} |"
            )
        if len(report.events) > 200:
            lines.append(
                f"\n_Only the first 200 of {len(report.events)} events are shown here; "
                "the JSON report embeds up to its event limit._"
            )
    else:
        lines.append("_No spatial detection events were recorded._")
    if report.events_total_count is not None:
        lines.append(f"\n- Total valid detection events: {report.events_total_count}")
    if report.events_jsonl_export is not None:
        export = report.events_jsonl_export
        lines.append(
            f"- Complete JSONL event stream: {export.file_name} "
            f"({export.event_count} events; SHA-256: {export.sha256})"
        )
    if report.events_truncated:
        lines.append("\n**Embedded event list truncated:** use the complete JSONL export when available.")
    lines += ["", "## Limitations", ""] + [f"- {item}" for item in report.limitations] + [""]
    return "\n".join(lines)
