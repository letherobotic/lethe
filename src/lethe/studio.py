"""Offline, local-only review workspace for Scan Reports and remediation outputs."""
from __future__ import annotations

import hashlib
import html
import json
import shutil
from pathlib import Path
from typing import Any

from lethe.core.errors import LetheError
from lethe.inventory import build_inventory, hash_file, inventory_digest
from lethe.scan.models import ScanReport
from lethe.verification import MANIFEST_NAME, verify_remediation


class StudioError(LetheError):
    """Raised when a safe local Studio workspace cannot be built."""


def _escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def build_studio(
    dataset: str | Path,
    report: ScanReport,
    output: str | Path,
    remediation_output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build an offline HTML workspace without exposing raw source paths."""
    root = Path(dataset).expanduser().resolve(strict=True)
    destination = Path(output).expanduser().resolve()
    if not root.is_dir():
        raise StudioError("Dataset input must be a directory")
    if destination == root or root in destination.parents:
        raise StudioError("Studio output must be outside the source dataset")
    if destination.exists():
        raise StudioError("Studio output directory must not already exist")
    entries = build_inventory(root, hash_files=True)
    if inventory_digest(entries) != report.inventory_sha256:
        raise StudioError("Scan Report does not match the current dataset inventory")

    remediation_root: Path | None = None
    artifact_by_event: dict[str, str] = {}
    if remediation_output_dir is not None:
        remediation_root = Path(remediation_output_dir).expanduser().resolve(strict=True)
        if remediation_root == destination or remediation_root in destination.parents or destination in remediation_root.parents:
            raise StudioError("Studio output and remediation input directories must not overlap")
        verification = verify_remediation(root, remediation_root)
        if verification.get("status") != "VERIFIED":
            raise StudioError("Remediation output did not pass independent verification")
        manifest = json.loads((remediation_root / MANIFEST_NAME).read_text(encoding="utf-8"))
        destination.mkdir(parents=True, exist_ok=False)
        try:
            assets = destination / "assets"
            assets.mkdir()
            copied: dict[str, str] = {}
            for artifact in manifest["artifacts"]:
                relative = artifact["artifact"]
                candidate = Path(relative)
                if candidate.is_absolute() or ".." in candidate.parts:
                    raise StudioError("Unsafe derivative path in remediation manifest")
                unresolved = remediation_root / candidate
                if unresolved.is_symlink():
                    raise StudioError("Studio does not copy symlinked derivatives")
                source = unresolved.resolve(strict=True)
                if remediation_root not in source.parents or not source.is_file():
                    raise StudioError("Derivative path escapes remediation directory")
                if hash_file(source) != artifact["output_sha256"]:
                    raise StudioError("Derivative changed after verification")
                asset_name = hashlib.sha256(relative.encode()).hexdigest()[:20] + ".png"
                shutil.copyfile(source, assets / asset_name)
                if hash_file(assets / asset_name) != artifact["output_sha256"]:
                    raise StudioError("Copied derivative failed hash verification")
                copied[relative] = f"assets/{asset_name}"
                for operation in artifact.get("operations", []):
                    event_id = operation.get("event_id")
                    if isinstance(event_id, str):
                        artifact_by_event[event_id] = copied[relative]
            return _write_studio(root, report, destination, artifact_by_event, len(copied))
        except Exception:
            shutil.rmtree(destination, ignore_errors=True)
            raise

    destination.mkdir(parents=True, exist_ok=False)
    try:
        return _write_studio(root, report, destination, artifact_by_event, 0)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise


def _write_studio(
    root: Path,
    report: ScanReport,
    destination: Path,
    artifact_by_event: dict[str, str],
    artifact_count: int,
) -> dict[str, Any]:
    cards: list[str] = []
    for event in report.events:
        preview = artifact_by_event.get(event.event_id)
        image = (
            f'<img class="preview" src="{_escape(preview)}" alt="Blurred derivative preview">'
            if preview else '<div class="no-preview">No derivative preview attached</div>'
        )
        timestamp = (
            f"{event.timestamp_seconds:.3f} s" if event.timestamp_seconds is not None else "—"
        )
        confidence = f"{event.confidence:.2f}" if event.confidence is not None else "—"
        signals = ", ".join(event.signals) if event.signals else "—"
        cards.append(
            f'<article class="event" data-category="{_escape(event.category)}">'
            f'<div class="visual">{image}</div><div class="details">'
            f'<div class="eyebrow">{_escape(event.category.replace("_", " ").title())}</div>'
            f'<h3>Frame {event.frame_index}</h3>'
            f'<p>Event <code>{_escape(event.event_id)}</code></p>'
            f'<p>File ID <code>{_escape(event.path_id[:12])}</code></p>'
            f'<p>Timestamp <strong>{_escape(timestamp)}</strong></p>'
            f'<p>Confidence <strong>{_escape(confidence)}</strong></p>'
            f'<p>Signals <strong>{_escape(signals)}</strong></p>'
            f'<p>Detector <strong>{_escape(event.detector)} / {_escape(event.detector_version)}</strong></p>'
            f'</div></article>'
        )
    if not cards:
        cards.append('<p class="empty">No spatial detection events are available in this report.</p>')

    summary = report.summary
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Lethe Studio · Local Review</title>
<style>
:root{{color-scheme:light;--ink:#18212f;--muted:#667085;--line:#e4e7ec;--paper:#f7f8fa;--panel:#fff;--accent:#254b72}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:15px/1.55 Inter,ui-sans-serif,system-ui,sans-serif}}
header{{padding:28px max(22px,calc((100vw - 1120px)/2));background:#101b2a;color:#fff}}
header .kicker{{color:#a9bfd4;font-size:12px;letter-spacing:.13em;text-transform:uppercase}}
h1{{margin:6px 0;font-size:30px;letter-spacing:-.04em}}header p{{margin:4px 0;color:#c6d1dc}}
main{{max-width:1120px;margin:28px auto;padding:0 22px}}
.stats{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}}
.stat,.toolbar,.event{{background:var(--panel);border:1px solid var(--line);border-radius:12px}}
.stat{{padding:16px}}.stat span{{display:block;color:var(--muted);font-size:12px}}.stat strong{{font-size:25px}}
.toolbar{{display:flex;gap:12px;align-items:center;padding:14px;margin:20px 0}}
input,select{{border:1px solid var(--line);border-radius:7px;padding:10px;background:white;color:var(--ink);font:inherit}}
input{{flex:1;min-width:120px}}.events{{display:grid;gap:14px}}
.event{{display:grid;grid-template-columns:minmax(220px,340px) 1fr;overflow:hidden}}
.visual{{background:#eef1f4;min-height:190px;display:grid;place-items:center}}
.preview{{display:block;width:100%;height:100%;max-height:280px;object-fit:contain}}
.no-preview{{color:var(--muted);padding:24px;text-align:center;font-size:13px}}
.details{{padding:18px 22px}}.eyebrow{{color:var(--accent);font-size:11px;text-transform:uppercase;letter-spacing:.1em;font-weight:700}}
h3{{margin:4px 0 12px;font-size:20px}}.details p{{margin:5px 0;color:var(--muted);font-size:13px}}
.details strong{{color:var(--ink);font-weight:600}}code{{font-size:12px;overflow-wrap:anywhere}}
.empty{{padding:32px;background:white;border:1px solid var(--line);border-radius:12px;color:var(--muted)}}
footer{{padding:24px 0 40px;color:var(--muted);font-size:12px}}
@media(max-width:680px){{.stats{{grid-template-columns:repeat(2,minmax(0,1fr))}}.event{{grid-template-columns:1fr}}.visual{{min-height:150px}}.toolbar{{align-items:stretch;flex-direction:column}}}}
</style>
</head>
<body>
<header><div class="kicker">LETHE / LOCAL WORKSPACE</div><h1>Dataset Review</h1><p>Offline inspection workspace · generated from a Scan Report</p></header>
<main>
<section class="stats" aria-label="Scan summary">
<div class="stat"><span>Overall status</span><strong>{_escape(summary.overall.replace("_"," "))}</strong></div>
<div class="stat"><span>Videos inspected</span><strong>{summary.videos_readable}/{summary.videos_total}</strong></div>
<div class="stat"><span>Detection events</span><strong>{len(report.events)}</strong></div>
<div class="stat"><span>Derivative previews</span><strong>{artifact_count}</strong></div>
</section>
<section class="toolbar" aria-label="Event filters">
<input id="search" type="search" placeholder="Search event details…" aria-label="Search events">
<select id="category" aria-label="Filter by category"><option value="">All categories</option><option value="face">Faces</option><option value="sensitive_text">Sensitive text</option></select>
</section>
<section class="events" id="events" aria-label="Detection events">{''.join(cards)}</section>
<footer>Local-only HTML. No external scripts, fonts, analytics, or network requests. This workspace is review evidence, not a privacy certification.</footer>
</main>
<script>
const search=document.getElementById('search');
const category=document.getElementById('category');
const events=[...document.querySelectorAll('.event')];
function filterEvents(){{
 const query=search.value.toLowerCase();
 const selected=category.value;
 for(const item of events){{
  const matchesCategory=!selected||item.dataset.category===selected;
  const matchesText=item.textContent.toLowerCase().includes(query);
  item.hidden=!(matchesCategory&&matchesText);
 }}
}}
search.addEventListener('input',filterEvents);
category.addEventListener('change',filterEvents);
</script>
</body></html>"""
    index_path = destination / "index.html"
    index_path.write_text(document, encoding="utf-8")
    return {
        "status": "CREATED",
        "index": "index.html",
        "event_count": len(report.events),
        "preview_count": artifact_count,
        "report_id": report.report_id,
        "dataset_inventory_sha256": report.inventory_sha256,
        "offline": True,
        "source_mutation": False,
    }
