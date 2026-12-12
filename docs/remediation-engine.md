# Remediation Engine

## Scope

The first remediation implementation consumes a versioned Scan Report and emits **blurred PNG derivatives of event-bearing sampled video frames**. It does not rewrite, replace, rename, or delete source media. It is deliberately not described as full-video anonymization.

## Input contract

- A local dataset directory.
- A validated ScanReport JSON document using the v0.5 event contract.
- A destination directory that does not already exist and is outside the source dataset.

The engine maps report-scoped path_id values back to the current inventory using the report salt. It refuses unstable reports, truncated event lists, missing source files, unsupported event media, geometry mismatches, and undecodable frames.

## Transformation

For each event-bearing frame, the engine decodes the exact source frame index, validates dimensions, applies Gaussian blur to each event bounding box (pixelation for tiny regions), and writes one PNG derivative per frame. It records event IDs, category labels, applied pixel rectangles, source hashes, and output hashes in remediation-manifest.json.

Recognized OCR text, raw source paths, and image pixels are not copied into the manifest. Source identifiers are one-way SHA-256 values derived from relative paths.

## Integrity and failure behavior

- Source files are hashed before processing and re-hashed before success is returned.
- The output directory is created exclusively; an existing directory is never overwritten.
- Output must be outside the dataset tree.
- A failed run removes its partial output tree so it cannot be mistaken for a complete result.
- Files, frames, and events are processed in stable order. The informational creation timestamp differs between runs.

## Security and privacy boundaries

The engine does not follow symlinks during inventory construction. The report must not have truncated events and the source inventory must be stable. The engine does not store recognized text or raw paths. Event coordinates and timestamps remain sensitive metadata and should be access-controlled.

## Important limitations

- Only frames with events in the Scan Report are emitted.
- Frames between sampled timestamps are not transformed.
- Audio is not processed.
- This version does not create a playable, transformed video.
- Detection can miss content. Successful derivative generation is not a guarantee that the dataset is anonymous, safe to publish, or legally compliant.

## Tests

Run: pytest -q tests/test_remediation.py
Run: ruff check src/lethe/remediation.py tests/test_remediation.py
