# Changelog

## Unreleased
- Reduce weak YuNet face false positives with landmark geometry checks; stronger detections remain unfiltered. Retry-variant confidence thresholds and detector parameters are recorded in reports.
- Report when automatic face detection falls back to Haar because YuNet is not installed.
- Stream YuNet model downloads with a size cap and incremental SHA-256 verification.
- Add `benchmarks/eval_faces.py --negatives DIR` to measure false positives on face-free images. Recall and false-positive effects must be validated on labelled data.

## 0.5.0
- Optional RFC 3161 timestamp evidence for exact passport bytes, with offline TSA-chain, nonce and message-imprint verification; detached evidence does not change the signed passport schema.
- Versioned YAML scan policies (`--policy`) with face-count, sensitive OCR text, sensitive metadata, quality-limited and incomplete-scan gates; policy digest and result are included in Scan Reports and signed passport inspection evidence.
- New Ed25519 private keys are encrypted PKCS#8 PEM files; interactive passphrase prompts and protected `--password-file` support for automation. Legacy unencrypted PEM loading remains compatible.
- Cross-platform installation, policy/key security and CI integration guides for Windows, macOS and Linux.
- Robust face detection: contrast/gamma, sharpen, upscale and rotation retries (`--robust`, default on).
- Per-frame quality metrics and `quality_limited` videos; limited videos can no longer yield a `no_detections_in_sample` verdict.
- OCR scanner (RapidOCR, optional `[ocr]` extra): counts text regions and sensitive patterns (email, URL, phone, payment card, ID-like, IP, plate-like); mirrored-text variant; never stores text.
- Self-contained HTML report (`scan --html`, `report --html [--passport]`) with in-browser Ed25519 signature verification (tested against RFC 8785 canonicalization under Node).
- Scan Report schema 0.4.0 (new fields are optional with defaults; 0.2.0/0.3.0 reports still load).
- `benchmarks/eval_faces.py` to measure recall under degraded conditions.
- Demo dataset now includes a dark-face clip and an on-screen-text clip.

## 0.4.0
- Add optional PyArrow-backed Parquet scanning for LeRobot v3 datasets.
- Stream rows in bounded batches; report schema-level identity/contact/location/motion signals and aggregate string-pattern counts without storing cell values.
- Mark unreadable or row-capped Parquet files partial; preserve unavailable state when the optional dependency is absent.
- Scan Report schema 0.3.0.

## 0.3.0
- Fail closed when planned video samples cannot all be decoded.
- Sampling interval is a target; maximum-frame thinning is explicit.
- Scan reports and passports use salted opaque file-path identifiers.
- Compare inventory hashes before and after scanning and mark changed datasets partial.
- Scan Report schema 0.2.0; Dataset Passport schema 0.3.0.
- Add adversarial scan tests and an opt-in integration workflow for a real LeRobot v3 dataset.

## 0.2.0
- `lethe scan`: sampling, face detection (OpenCV Haar), audio-stream and sensitive-tag detection.
- Scan Report v0.1.0 (counts only), Markdown rendering, `lethe report`.
- Dataset Passport v0.2.0: signed scan summary and report hash; `verify --report`.
- Verification now checks the stored payload bytes; new status `REPORT_MISMATCH`.
- Video-folder adapter (`manifest.json`); `lethe demo` synthetic dataset.
- Widen the `cryptography` pin to `<52` (tested with 50.x) so installing Lethe no longer downgrades it.
- Fix: `PassportError` was missing from `lethe.core.errors`.

## 0.1.0
- LeRobot v3 inspection, inventory, Ed25519 passport and verification.
