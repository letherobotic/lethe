"""Self-contained HTML rendering of a Scan Report (optionally with a Dataset Passport).

The page loads nothing from the network (a strict Content-Security-Policy enforces that),
contains no media and no recognised text, and can verify a passport signature in the
browser against a public key the reader supplies. The key inside the page is never trusted.
"""

import html
import json
from typing import TYPE_CHECKING, Any

from lethe import __version__
from lethe.scan.models import ScanReport

if TYPE_CHECKING:  # avoid a runtime import cycle with lethe.passport.models
    from lethe.passport.models import DatasetPassport

VERIFY_LIB_JS = r"""
function letheCanonical(v) {
  if (v === null) return "null";
  const t = typeof v;
  if (t === "number") {
    if (!Number.isFinite(v)) throw new Error("non-finite number");
    return JSON.stringify(v);
  }
  if (t === "string" || t === "boolean") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(letheCanonical).join(",") + "]";
  return "{" + Object.keys(v).sort().map(
    (k) => JSON.stringify(k) + ":" + letheCanonical(v[k])
  ).join(",") + "}";
}
function letheB64(text) {
  const bin = atob(text.replace(/\s+/g, ""));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function letheHex(buffer) {
  return Array.from(new Uint8Array(buffer)).map((b) => b.toString(16).padStart(2, "0")).join("");
}
async function letheVerify(passport, pem) {
  const subtle = globalThis.crypto && globalThis.crypto.subtle;
  if (!subtle) {
    return { ok: false, code: "NO_WEBCRYPTO", message: "This browser has no WebCrypto." };
  }
  let der;
  try {
    der = letheB64(pem.replace(/-----[A-Z ]+-----/g, ""));
  } catch (e) {
    return { ok: false, code: "BAD_KEY", message: "The public key is not valid PEM." };
  }
  if (der.length < 44) return { ok: false, code: "BAD_KEY", message: "Not an Ed25519 key." };
  const keyId = letheHex(await subtle.digest("SHA-256", der.slice(der.length - 32)));
  if (keyId !== passport.signature.key_id) {
    return {
      ok: false, code: "KEY_NOT_TRUSTED", keyId,
      message: "This key does not match the signer key ID in the passport.",
    };
  }
  let key;
  try {
    key = await subtle.importKey("spki", der, { name: "Ed25519" }, false, ["verify"]);
  } catch (e) {
    return {
      ok: false, code: "ED25519_UNSUPPORTED", keyId,
      message: "This browser cannot verify Ed25519. Use: lethe verify (command line).",
    };
  }
  const message = new TextEncoder().encode(letheCanonical(passport.payload));
  const valid = await subtle.verify(
    { name: "Ed25519" }, key, letheB64(passport.signature.value), message
  );
  return valid
    ? { ok: true, code: "SIGNATURE_VALID", keyId, message: "Signature is valid for this key." }
    : { ok: false, code: "SIGNATURE_INVALID", keyId, message: "Signature verification failed." };
}
"""

VERIFY_UI_JS = r"""
(function () {
  const button = document.getElementById("verify-button");
  if (!button) return;
  button.addEventListener("click", async function () {
    const out = document.getElementById("verify-result");
    out.className = "";
    out.textContent = "Checking...";
    try {
      const passport = JSON.parse(document.getElementById("passport-data").textContent);
      const result = await letheVerify(passport, document.getElementById("pubkey").value);
      out.className = result.ok ? "ok" : "bad";
      out.textContent = result.code + " - " + result.message;
    } catch (e) {
      out.className = "bad";
      out.textContent = "ERROR - " + e.message;
    }
  });
})();
"""

_CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1b1f24;--muted:#5b6672;--line:#d8dee4;--card:#f6f8fa;
--warn:#9a6700;--warnbg:#fff8c5;--bad:#cf222e;--badbg:#ffebe9;--ok:#1a7f37;--okbg:#dafbe1;
--info:#0969da;--infobg:#ddf4ff}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--muted:#8b949e;--line:#30363d;
--card:#161b22;--warn:#d29922;--warnbg:#3b2e00;--bad:#ff7b72;--badbg:#490202;--ok:#3fb950;
--okbg:#033a16;--info:#58a6ff;--infobg:#0c2d6b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 8px;border-bottom:1px solid var(--line);
padding-bottom:4px}.sub{color:var(--muted);margin:0 0 16px}
.verdict{border-radius:8px;padding:16px;margin:16px 0;border:1px solid var(--line)}
.verdict strong{display:block;font-size:18px}.v-findings{background:var(--badbg);border-color:var(--bad)}
.v-incomplete{background:var(--warnbg);border-color:var(--warn)}.v-none{background:var(--infobg);
border-color:var(--info)}.v-nomedia{background:var(--card)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px}
.card b{display:block;font-size:22px}.card span{color:var(--muted);font-size:12px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{border:1px solid var(--line);
padding:5px 8px;text-align:left;vertical-align:top}th{background:var(--card)}
.scroll{overflow-x:auto}code{font:12px ui-monospace,Consolas,monospace;word-break:break-all}
.badge{display:inline-block;border-radius:10px;padding:0 8px;font-size:12px;border:1px solid var(--line)}
.b-completed,.b-no_detection_in_sample,.b-no_text_in_sample{background:var(--okbg)}
.b-partial,.b-unavailable,.b-not_run,.b-unreadable{background:var(--warnbg)}
.b-failed,.b-detections,.b-text_detected{background:var(--badbg)}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px;margin:0}dt{color:var(--muted)}
dd{margin:0}textarea{width:100%;min-height:110px;font:12px ui-monospace,Consolas,monospace;
background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:8px}
button{padding:6px 14px;border-radius:6px;border:1px solid var(--line);background:var(--card);
color:var(--fg);cursor:pointer}#verify-result{margin-top:8px;font-weight:600}
#verify-result.ok{color:var(--ok)}#verify-result.bad{color:var(--bad)}
.note{color:var(--muted);font-size:13px}footer{margin-top:40px;color:var(--muted);font-size:12px}
@media print{button,textarea{display:none}}
"""

_VERDICTS = {
    "findings_detected": (
        "v-findings",
        "Findings detected in inspected frames — review before sharing.",
    ),
    "incomplete": (
        "v-incomplete",
        (
            "Scan incomplete — some scanners, videos or frames could not be relied on. "
            "No clean claim can be made."
        ),
    ),
    "no_detections_in_sample": (
        "v-none",
        "No detections in inspected frames. This is not a clean bill of health.",
    ),
    "no_media_found": ("v-nomedia", "No video files were found; nothing was inspected."),
}


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _badge(value: str) -> str:
    return f'<span class="badge b-{_e(value)}">{_e(value)}</span>'


def _json_for_script(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=True)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def render_html(
    report: ScanReport,
    *,
    passport: "DatasetPassport | None" = None,
    report_sha256: str | None = None,
) -> str:
    s = report.summary
    css_class, headline = _VERDICTS[s.overall]
    coverage = "unknown" if s.sampled_frame_coverage is None else f"{s.sampled_frame_coverage:.2%}"
    face_coverage = "not run" if s.face_frame_coverage is None else f"{s.face_frame_coverage:.2%}"
    quality_coverage = "unknown" if s.quality_frame_coverage is None else f"{s.quality_frame_coverage:.2%}"
    text_coverage = "not run" if s.text_frame_coverage is None else f"{s.text_frame_coverage:.2%}"
    tabular_findings = sum(len(item.findings) for item in report.tabular_files)

    facts = [
        ("Dataset", f"{report.dataset.format} {report.dataset.format_version}"),
        ("Files", str(report.file_count)),
        ("Inventory digest", f"<code>{_e(report.inventory_sha256)}</code>"),
        ("Report ID", f"<code>{_e(report.report_id)}</code>"),
        ("Created", f"{_e(report.created_at)} (Lethe {_e(report.lethe_version)})"),
        ("Dataset stable during scan", "yes" if report.dataset_stable else "<b>NO</b>"),
        (
            "Sampling",
            (
                "every reported frame (exhaustive mode)"
                if report.sampling.all_frames
                else (
                    f"every ~{_e(report.sampling.interval_seconds)}s, "
                    f"{report.sampling.min_frames_per_video}–{report.sampling.max_frames_per_video} "
                    f"frames/video; frame coverage {coverage}"
                )
            ),
        ),
        ("Face scanner frame coverage", face_coverage),
        ("Frame-quality coverage", quality_coverage),
        ("OCR frame coverage", text_coverage),
    ]
    if report_sha256:
        facts.append(("Report file SHA-256", f"<code>{_e(report_sha256)}</code>"))
    facts_html = "<dl>" + "".join(f"<dt>{_e(k)}</dt><dd>{v}</dd>" for k, v in facts) + "</dl>"

    cards = [
        (s.videos_total, "videos"),
        (s.videos_readable, "readable"),
        (s.videos_with_face_detections, "with faces"),
        (s.videos_with_text, "with text"),
        (s.videos_with_sensitive_text, "sensitive text patterns"),
        (s.videos_with_audio, "with audio"),
        (s.videos_with_sensitive_metadata, "sensitive tags"),
        (s.videos_quality_limited, "quality-limited"),
        (tabular_findings, "parquet findings"),
        (len(report.events), "spatial detection events"),
    ]
    cards_html = '<div class="cards">' + "".join(
        f'<div class="card"><b>{n}</b><span>{_e(label)}</span></div>' for n, label in cards
    ) + "</div>"

    scanner_rows = [
        [_e(x.name), _e(x.version), _badge(x.status), _e(x.detail or "")] for x in report.scanners
    ]
    video_rows = []
    for v in report.videos:
        audio = "unknown" if v.has_audio is None else ("yes" if v.has_audio else "no")
        sampling = (
            f"{len(v.sampled_frame_indices)}/{v.planned_sample_count}"
            if v.sampling_complete
            else f"<b>PARTIAL</b> {len(v.sampled_frame_indices)}/{v.planned_sample_count}"
        )
        patterns = ", ".join(f"{k}×{n}" for k, n in sorted(v.text_pattern_counts.items())) or "-"
        quality = _e(
            f"dark {v.frames_low_light}, flat {v.frames_low_contrast}, "
            f"blur {v.frames_blurry}, glare {v.frames_glare}"
        ) + (" — <b>LIMITED</b>" if v.quality_limited else "")
        video_rows.append([
            f"<code>{_e(v.path_id[:12])}</code>",
            sampling,
            f"{_badge(v.face_outcome)} {v.frames_with_faces}/{v.face_frames_examined}",
            f"{_badge(v.text_outcome)} {v.frames_with_text}/{v.text_frames_examined}",
            _e(patterns),
            quality,
            audio,
            _e(", ".join(v.sensitive_metadata_keys) or "-"),
            _e(v.scan_error or "-"),
        ])
    videos_html = (
        _table(
            ["Video", "Samples", "Faces (frames)", "Text (frames)", "Text patterns",
             "Frame quality", "Audio", "Sensitive tags", "Scan note"],
            video_rows,
        )
        if video_rows
        else "<p>No videos.</p>"
    )

    tab_rows = []
    for item in report.tabular_files:
        state = "complete" if item.scan_complete else "PARTIAL"
        if not item.findings:
            tab_rows.append([f"<code>{_e(item.path_id[:12])}</code>", str(item.rows_examined),
                             state, "-", "-", "-", "0"])
        for f in item.findings:
            tab_rows.append([f"<code>{_e(item.path_id[:12])}</code>", str(item.rows_examined),
                             state, _e(f.column), _e(f.category), _e(f.severity),
                             str(f.value_matches)])
    tab_html = (
        _table(["File", "Rows", "Scan", "Column", "Category", "Severity", "Matches"], tab_rows)
        if tab_rows else "<p>No tabular files inspected.</p>"
    )

    event_rows = []
    for event in report.events[:500]:
        box = event.bounding_box
        timestamp = (
            f"{event.timestamp_seconds:.3f}s"
            if event.timestamp_seconds is not None
            else "unknown"
        )
        confidence = (
            f"{event.confidence:.3f}" if event.confidence is not None else "not provided"
        )
        event_rows.append(
            [
                f"<code>{_e(event.event_id[:8])}</code>",
                _e(event.category),
                f"<code>{_e(event.path_id[:12])}</code>",
                _e(timestamp),
                str(event.frame_index),
                _e(f"{box.x:.1f}, {box.y:.1f}, {box.width:.1f}, {box.height:.1f}"),
                _e(", ".join(event.signals) or "-"),
                _e(confidence),
                _e(f"{event.detector}@{event.detector_version}"),
            ]
        )
    events_html = (
        _table(
            ["Event", "Category", "File", "Timestamp", "Frame", "Box (x, y, w, h)",
             "Signals", "Confidence", "Detector"],
            event_rows,
        )
        if event_rows
        else "<p>No spatial detection events were recorded.</p>"
    )
    if len(report.events) > 500:
        events_html += (
            f"<p class='note'>Showing the first 500 of {len(report.events)} events. "
            "The JSON report embeds only its bounded event list; run the scan with --events-jsonl to export the full stream.</p>"
        )
    if report.events_truncated:
        events_html += (
            "<p class='note'><b>Embedded event list truncated:</b> the report's event limit was reached. Run the scan with --events-jsonl for a complete event stream.</p>"
        )
    if report.events_total_count is not None:
        events_html += (
            f"<p class='note'>Total valid detection events: {report.events_total_count}.</p>"
        )
    if report.events_jsonl_export is not None:
        export = report.events_jsonl_export
        events_html += (
            f"<p class='note'>Complete JSONL event stream: <b>{_e(export.file_name)}</b> "
            f"({export.event_count} events; SHA-256: <code>{_e(export.sha256)}</code>).</p>"
        )

    passport_html = ""
    script_data = ""
    if passport is not None:
        insp = passport.payload.inspection
        match_note = ""
        if report_sha256 is not None:
            same = insp.report_sha256 == report_sha256
            match_note = (
                "<p><b>The report file hash matches the hash signed in the passport.</b></p>"
                if same else
                "<p><b>WARNING: this report's hash does NOT match the one signed in the "
                "passport.</b></p>"
            )
        passport_html = f"""
<h2>Passport verification</h2>
<dl>
<dt>Passport ID</dt><dd><code>{_e(passport.payload.passport_id)}</code></dd>
<dt>Signer key ID</dt><dd><code>{_e(passport.signature.key_id)}</code></dd>
<dt>Signed report hash</dt><dd><code>{_e(insp.report_sha256 or "none")}</code></dd>
<dt>Signed inspection</dt><dd>{_e(insp.status)}{
    " / " + _e(insp.summary.overall) if insp.summary else ""}</dd>
</dl>
{match_note}
<p class="note">Paste the signer's public key (PEM) obtained <i>independently</i> from the
data provider. The page never trusts a key embedded in the passport. This checks the
signature and key only; to check that the files are unchanged run
<code>lethe verify passport.json ./dataset -k public.pem</code>.</p>
<textarea id="pubkey" spellcheck="false"
placeholder="-----BEGIN PUBLIC KEY-----"></textarea>
<button id="verify-button" type="button">Verify signature in this browser</button>
<div id="verify-result" role="status"></div>
<noscript><p>JavaScript is required for in-browser verification.</p></noscript>
"""
        script_data = (
            f'<script type="application/json" id="passport-data">'
            f"{_json_for_script(passport.model_dump(mode='json'))}</script>"
            f"<script>{VERIFY_LIB_JS}{VERIFY_UI_JS}</script>"
        )

    limits = "".join(f"<li>{_e(item)}</li>" for item in report.limitations)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lethe scan report</title><style>{_CSS}</style></head>
<body><main>
<h1>Lethe scan report</h1>
<p class="sub">Evidence of what was inspected in a dataset — not a privacy or legal certification.</p>
<div class="verdict {css_class}"><strong>{_e(headline)}</strong>
Lethe never labels a dataset “clean”: results cover sampled frames only.</div>
{cards_html}
<h2>Details</h2>{facts_html}
<h2>Scanners</h2>{_table(["Scanner", "Version", "Status", "Detail"], scanner_rows)}
<h2>Videos</h2>{videos_html}
<h2>Parquet findings</h2>{tab_html}
<h2>Detection events</h2>{events_html}
{passport_html}
<h2>Limitations</h2><ul>{limits}</ul>
<footer>Generated by Lethe {_e(__version__)}. This page contains no media or recognised text
and makes no network requests.</footer>
</main>{script_data}</body></html>
"""
