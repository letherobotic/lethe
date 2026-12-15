# Dataset Passport v2 (schema 1.0.0)

## Purpose

A Dataset Passport binds a dataset inventory and selected declarations to an Ed25519
signature. It is an integrity and attribution primitive, not a privacy certification or
legal opinion.

## Envelope

The JSON document has two top-level properties: payload and signature.

- payload: versioned claims, inventory digest, path salt, opaque file identifiers and hashes.
- signature: algorithm, SHA-256 key identifier, and base64 Ed25519 signature.

The signature covers the RFC 8785 canonical JSON serialization of the payload object exactly
as stored in the file. Verification requires an external trusted public key supplied by the
verifier.

## Payload

- schema_version: 1.0.0 for newly created passports; 0.4.0 and 0.3.0 passports remain readable.
- passport_id, created_at, lethe_version.
- dataset: format and selected metadata.
- inventory_algorithm and inventory_sha256.
- path_salt: report-scoped salt used to derive opaque path identifiers.
- files: salted path identifier, byte size, and SHA-256 digest for each regular file.
- source: optional Supabase source-manifest SHA-256 plus bucket, prefix, file count and total bytes; the detached manifest contains immutable object version IDs and per-file hashes.
- inspection: optional report hash, signed summary and optional policy evaluation. Raw report filenames are not copied.
- provenance and consent: explicit provider declarations, separate from cryptographic evidence.
- usage_policy: optional structured ODRL permissions, prohibitions and obligations.
- duo_terms: optional, explicit DUO ontology identifiers; see the standards-export documentation for the supported release and domain limitations.
- limitations: trust-boundary statements included in the signed payload.

Consent status defaults to unknown. It must not be promoted to declared_obtained without an
explicit provider declaration. Even then, the status remains a claim, not legal validation.

## Verification outcomes

| Status | Meaning |
| --- | --- |
| INTACT | Trusted key matches, signature verifies, and the current inventory matches the signed inventory. |
| MODIFIED | The dataset cannot be reproduced or files were added, removed, or changed. |
| SOURCE_MISMATCH | The detached source manifest is missing, invalid, or differs from the signed reference. |
| REPORT_MISMATCH | The supplied report hash, inventory digest, path salt or file references do not match. |
| SIGNATURE_INVALID | The signed payload does not verify. |
| KEY_NOT_TRUSTED | The supplied public key does not match the passport signer key ID. |
| INVALID_PASSPORT | JSON or schema validation failed. |

If the passport contains a report hash but verify is run without --report, the dataset and
passport can still be INTACT, but report_verified is false and report_verification_required
is true. Supply --report to verify the report bytes and their dataset binding. If a passport includes a Supabase source reference, also supply `--source-manifest` with the exact detached manifest.

## Supabase source binding

Create a passport with `lethe passport create DATASET --private-key PRIVATE.pem --source-manifest DATASET.lethe-supabase.json`. Verification requires the same manifest via `lethe verify PASSPORT DATASET --pubkey PUBLIC.pem --source-manifest DATASET.lethe-supabase.json`. Lethe hashes the exact manifest bytes and signs that digest and selected metadata in the payload. This proves the supplied manifest is the one bound by the passport; it does not independently prove that Supabase historical version records are authentic or still available. Run `lethe supabase verify` separately to compare local bytes with the pinned remote object versions.

## Security notes

- Keep the private key outside the dataset and out of version control.
- Obtain the trusted public key independently. A key ID is not proof of identity.
- Path identifiers are pseudonyms, not anonymization. The salt is public to permit independent
  verification; common paths may be guessed. Do not treat this as protection against a determined
  party with knowledge of the dataset layout.
- Dataset inventory currently hashes files sequentially and stores the complete inventory in
  memory. Very large datasets need a streaming manifest design.
- Before/after inventory hashing detects most concurrent changes, but not a file changed and
  then restored byte-for-byte during the scan.
- The inventory covers regular files. Symlinks are rejected.
- A valid passport says nothing about whether the content contains faces, personal data, or
  other sensitive information.


## Policy evidence

When a Scan Report was created with --policy and supplied to passport create through --report, the signed inspection object includes the policy version/name, effective rules, policy file SHA-256 digest, pass/fail result and violations. The passport also binds the exact report bytes through report_sha256.

This makes later changes to the report or its policy evaluation detectable. It does not prove that the policy was appropriate, that the scanner results were accurate, or that the inspection was exhaustive. See policies-and-keys.md.

## Signing-key encryption

New private keys generated by lethe keygen are encrypted PKCS#8 PEM files. The CLI prompts for a passphrase of at least 12 characters. For automation, --password-file reads the passphrase from a protected UTF-8 text file. That file is plaintext and must be handled as a secret.

Legacy unencrypted private keys remain loadable for compatibility. They are not retroactively encrypted. The passport stores a key_id derived from the public key; it does not store the private key or prove the signer's identity.

## RFC 3161 trusted timestamp evidence

The passport's `created_at` remains a local-clock field. To obtain independent time evidence, Lethe can request a detached RFC 3161 timestamp over the **exact passport file bytes**:

```bash
pip install -e ".[timestamp]"
lethe passport timestamp ./out/passport.json \
  --tsa-url https://your-trusted-tsa.example/rfc3161 \
  --output ./out/passport.tsr.json
```

The timestamp evidence JSON contains the TSA endpoint, SHA-256 digest of the passport bytes, request nonce, base64-encoded DER TimeStampResponse and the signed generation time. It does not modify the passport or its Ed25519 signature. Keep the passport and timestamp evidence together.

Verify offline using the same trust roots (the default is the certifi CA bundle):

```bash
lethe passport verify-timestamp ./out/passport.json ./out/passport.tsr.json
```

Use `--ca-bundle ./trusted-tsa-roots.pem` when your TSA chain is not rooted in the default public CA bundle. The verifier checks the RFC 3161 response signature, TSA certificate chain and timestamping EKU, message imprint, nonce, and exact passport bytes. A valid token proves that the TSA attested to the passport bytes no later than its signed generation time; it does not prove that the passport's claims are true, that the TSA is legally qualified in your jurisdiction, or that the dataset itself was lawful or private.

Only use an HTTPS TSA endpoint and a root bundle obtained through a trusted channel. The public TSA endpoint is an external service and may have availability, rate, privacy, retention or fee policies. The timestamp request sends only a SHA-256 imprint, not the passport or dataset contents.


## External acceptance

The passport is intended to be portable evidence for dataset recipients. It can bind
cryptographic integrity, inspection references, policy outcomes and provider declarations.
Recipients should verify the passport with a public key obtained independently, then
evaluate the resulting evidence against their own requirements.

Use `lethe passport assess` with a buyer-defined profile to obtain a technical
`ACCEPTED`, `REVIEW_REQUIRED` or `REJECTED` result. The profile controls which
evidence is mandatory. `ACCEPTED` means only that every configured technical check
passed; it is not a legal, privacy, licensing or regulatory certification.

The core signed Passport remains Lethe-native. JSON-LD exports are now available for
W3C PROV-O, ODRL 2.2 and explicitly declared DUO terms. These exports are mapped
representations of signed declarations, not independent legal certifications or a
claim of full formal standards conformance. See [Passport standards exports](passport-standards-exports.md)
and [External Dataset Acceptance](external-acceptance.md).
