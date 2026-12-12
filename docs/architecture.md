# Lethe architecture (v0.5)

## Product boundary

Lethe is a local-first inspection and evidence tool for Physical AI datasets. It records what was inspected, the coverage and limitations of that inspection, provider declarations, and cryptographic integrity evidence.

Lethe is not a legal compliance certification, consent authority, identity provider, dataset marketplace or remote storage service. The CLI operates on local dataset directories in this release.

## Supported input formats

- LeRobot Dataset v3, identified from meta/info.json.
- Generic video folders with a manifest.json containing the Lethe video-folder marker.

Other robotics dataset formats, streaming multi-terabyte manifests, point clouds, depth maps, meshes and geometry are not implemented. Optional acquisition adapters support pinned Hugging Face Hub revisions, versioned S3 objects and versioned Supabase Storage objects.

## High-level pipeline

1. Detect and validate the local dataset format.
2. Build a deterministic file inventory and SHA-256 digests.
3. Read supported dataset metadata.
4. Sample video frames using an explicit interval and maximum frame cap.
5. Run available scanners: face detection, frame-quality heuristics, OCR, container metadata and optional LeRobot Parquet inspection.
6. Record scanner availability, sample coverage, aggregate findings, bounded frame-local detection events, partial states and dataset stability in a machine-readable Scan Report.
7. Optionally evaluate a strict YAML policy against that report.
8. Build a Dataset Passport binding the inventory digest, inspection summary, policy evaluation, and provider declarations.
9. Sign the canonical payload using Ed25519 and verify it later using an independently trusted public key.

## Main modules

- dataset: local format detection and LeRobot v3 / video-folder descriptors.
- inventory: safe file traversal, SHA-256 hashing, inventory digest and path identifiers.
- scan: frame sampling, video decoding, scanner orchestration, bounded detection-event models, report models and renderers.
- scan/faces: Haar/YuNet face detection and robust image variants.
- scan/quality: low-light, contrast, blur and glare heuristics.
- scan/text: optional OCR and sensitive-pattern counters; recognized text is discarded.
- scan/tabular: optional bounded PyArrow inspection for LeRobot Parquet.
- policy: versioned YAML parsing, strict schema validation and deterministic rule evaluation.
- crypto: Ed25519 key generation/loading, RFC 8785 canonicalization and signature operations.
- passport: Dataset Passport model, builder and verifier.
- hub / s3 / supabase_storage: optional remote dataset acquisition adapters with detached source manifests and exact-revision/version integrity checks.
- reporting: JSON, Markdown and standalone HTML output.

## Scan Report and policy boundary

A Scan Report is a record of enabled scanners and their evidence. It does not claim that uninspected modalities are safe. Sampling is bounded and scanner quality varies.

A policy evaluates only fields present in the report. It does not trigger a new scan, add more frames or improve detector recall. The policy file's SHA-256 digest, effective rules, pass/fail result and violations are included in the report. Policy evaluation is copied into the signed passport inspection section when the report is supplied at passport creation.

## Cryptographic boundary

New Ed25519 private keys are encrypted as PKCS#8 PEM using a passphrase. The public key remains unencrypted. The CLI can prompt interactively or read a passphrase from a protected file for automation. Legacy unencrypted PEM keys remain loadable for compatibility; this does not encrypt them.

The passport signature covers the RFC 8785 canonicalized payload. Verification checks the signature against a public key supplied by the verifier and checks the current dataset inventory. If a report is supplied, its hash is also checked.

A signature proves that the corresponding private key signed the payload. It does not establish the signer's real-world identity, authority, consent, lawful provenance or truthfulness.

## CI and deployment

The maintained repository CI workflow runs lint, dependency checks and tests on Python 3.11 and 3.12. CodeQL analyzes Python changes, and Dependabot checks Python and GitHub Actions dependencies weekly. Organization-specific dataset gates remain a consumer-side workflow; see docs/ci-integration.md. Lethe does not yet ship a maintained composite GitHub Action.

The current key loader reads an encrypted PEM into process memory. It is not an HSM/KMS integration. The optional RFC 3161 command creates detached timestamp evidence over exact passport bytes; the passport created_at field itself still uses the local system clock. Hugging Face Hub, versioned S3 and versioned Supabase Storage acquisition are optional adapters. Supabase Storage versioning is Public Alpha; its S3-compatible endpoint does not yet support version-targeted reads, so Lethe uses the native Storage API.

## Stability and reproducibility

Lethe inventories the dataset before and after scanning. A changed inventory marks the report unstable/partial and prevents passport creation from that report. This is not an immutable filesystem snapshot and cannot detect a file changed and restored byte-for-byte between checks.

Reproducible runs should record Lethe/Python versions, OS/architecture, installed extras, scanner status, sampling options, model selection, dataset revision and policy digest.

See docs/scan-report.md, docs/detection-events.md, docs/dataset-passport.md, docs/policies-and-keys.md, docs/ci-integration.md and docs/limitations.md for operational details.
