# Dataset Passport v2

## Contract

Dataset Passport v2 uses payload schema version 1.0.0. It preserves the existing signed dataset inventory, provenance declarations, consent declarations, inspection evidence and Ed25519 signature.

The v2 payload adds an optional remediation reference:

- SHA-256 digest of the detached remediation manifest.
- SHA-256 digest of the source dataset inventory.
- Number of derivative artifacts.
- Explicit remediation method identifier.
- Verification state set only after the Verification Engine returns VERIFIED.

The reference contains no raw dataset paths, OCR text, image bytes, or private signing material.

## Create a passport with remediation evidence

First create and verify remediation output:

\`\`\`bash
lethe remediate ./dataset --report ./out/report.json --output ./out/remediated
lethe verify-remediation ./dataset --output ./out/remediated
\`\`\`

Then bind it into the signed passport:

\`\`\`bash
lethe passport create ./dataset --private-key ./keys/lethe-ed25519-private.pem --report ./out/report.json --remediation-dir ./out/remediated --output ./out/passport.json
\`\`\`

Verification requires the same remediation output directory:

\`\`\`bash
lethe verify ./out/passport.json ./dataset --pubkey ./keys/lethe-ed25519-public.pem --report ./out/report.json --remediation-dir ./out/remediated
\`\`\`

## Backward compatibility

The parser continues to accept payload schema versions 0.3.0 and 0.4.0. Older passports without a remediation reference remain verifiable using the original workflow. New passports are emitted as schema 1.0.0.

## Security semantics

The passport signature authenticates the remediation manifest digest as part of the signed payload. Verification checks the signature, dataset inventory, and remediation evidence. A valid passport does not establish consent, legal compliance, identity of the signer, or complete de-identification.

The current remediation method creates blurred sampled-frame PNG derivatives only. It does not transform full video streams or audio. The passport records this method explicitly so a consumer cannot confuse derivative evidence with full-dataset anonymization.
