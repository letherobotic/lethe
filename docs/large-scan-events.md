# Large scans and complete JSONL event exports

A Scan Report keeps a bounded, embedded event list so the main JSON document remains practical to load and inspect. The embedded list is limited to 10,000 events. When that bound is reached, `events_truncated` is true and `events_total_count` records the number of valid detection events observed.

For a complete event stream, use `--events-jsonl`:

```powershell
lethe scan .\datasets\my-dataset `
  --all-frames `
  --output .\out\scan-report.json `
  --events-jsonl .\out\scan-events.jsonl
```

The JSONL sidecar is written incrementally while frames are scanned. Each line is one complete `DetectionEvent` JSON object. It contains frame-local boxes, event category, detector information and opaque report-scoped file IDs; it does not contain source images, recognized OCR text or raw file paths.

The Scan Report records the JSONL file name, exported event count and SHA-256 digest under `events_jsonl_export`. Verify the sidecar digest before relying on it:

```powershell
Get-FileHash .\out\scan-events.jsonl -Algorithm SHA256
```

The JSONL export does not make the scan itself exhaustive. Sampling, decoder completeness, scanner status, quality limitations and dataset stability remain separate evidence. A complete event export means all valid events emitted by the enabled scanners during that run were written; it does not prove that the detectors found every sensitive item.

If the embedded report event list is truncated, remediation that consumes only the embedded report remains blocked. The JSONL sidecar is currently an evidence/export format, not a replacement input for remediation.
