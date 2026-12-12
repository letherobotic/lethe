# Verification Engine

## Purpose

The Verification Engine independently checks the integrity of a Remediation Engine output against the current source dataset. It does not rerun detection and cannot prove that all sensitive content was found.

## Verification sequence

1. Read remediation-manifest.json and its detached SHA-256 sidecar.
2. Validate the manifest schema and source-preservation declaration.
3. Rebuild the source inventory and compare its digest with the recorded input digest.
4. Resolve each source identifier against the current inventory and compare source hashes.
5. Validate every derivative path against traversal and symlink attacks.
6. Recompute each derivative hash and decode the image to verify dimensions.
7. Validate operation names and ensure each recorded rectangle lies within the derivative dimensions.

## Result states

- VERIFIED: all manifest, source and derivative integrity checks passed.
- MANIFEST_INVALID / MANIFEST_MISMATCH: malformed or altered evidence.
- SOURCE_MISMATCH: source inventory or source file hashes differ.
- ARTIFACT_MISMATCH: a derivative is missing, unsafe, altered or structurally inconsistent.
- INVALID_INPUT: required directories are unavailable.

## Trust boundary

The manifest digest sidecar detects accidental or unauthorized changes only when the sidecar itself is protected by a trusted distribution channel. For authenticity, bind the manifest digest into a signed Dataset Passport (the next roadmap stage). SHA-256 integrity is not a digital signature.

A VERIFIED result means that the evidence and files match the recorded hashes. It does not mean the source or derivative is anonymous, that the scan was exhaustive, or that the dataset is suitable for a particular legal purpose.

## Tests

Run: pytest -q tests/test_verification.py
