# External Dataset Acceptance

## Purpose

A Lethe Dataset Passport is a cryptographically signed evidence package for a specific
dataset revision. It binds an inventory, inspection references and declared provenance
or consent claims to an Ed25519 signature. It is designed to travel with a dataset and
be independently checked by a recipient.

A passport does **not** make a dataset legally compliant by itself. A signature proves
that the holder of the corresponding private key signed the payload; it does not prove
the signer's identity, the truth of provider declarations, legal consent, licensing
rights, or that a detector found every sensitive element.

The external-acceptance objective is therefore precise:

> Make the dataset's technical evidence portable, tamper-evident and machine-evaluable
> against requirements defined by the receiving organization.

The receiving organization remains the authority that decides whether its requirements
are satisfied.

## Three separate questions

1. **Cryptographic integrity:** Is this the exact dataset revision and passport that
   the trusted signer signed?
2. **Evidence completeness:** Are the required scan report, policy result, source
   manifest, remediation evidence and declarations present and verifiable?
3. **Recipient acceptance:** Does the evidence satisfy the buyer's own acceptance
   profile, contractual requirements and applicable law?

An `INTACT` verification answers the first question. It does not automatically answer
the second or third.

## Buyer-defined acceptance profiles

Lethe supports a machine-readable acceptance profile. The buyer controls which additional checks
are mandatory. Cryptographic signature and inventory verification are always required
and cannot be disabled by a profile. The profile is not signed by Lethe and should be
version-controlled by the buyer as part of its procurement policy.

Example `buyer-profile.json`:

```json
{
  "profile_schema": "lethe-acceptance-profile-1",
  "profile_id": "robotics-lab-standard",
  "name": "Robotics Lab Dataset Intake",
  "version": "1.0",
  "required_checks": [
    "passport_signature_and_inventory",
    "inspection_report_verified",
    "inspection_complete",
    "policy_passed",
    "provenance_declared",
    "license_declared",
    "consent_obtained"
  ]
}
```

Supported checks:

| Check | What it evaluates |
|---|---|
| `passport_signature_and_inventory` | Trusted Ed25519 signature and exact current dataset inventory. |
| `inspection_report_verified` | Exact report bytes match the report digest bound into the passport. |
| `inspection_complete` | Passport records a complete inspection, not a partial or failed one. |
| `policy_passed` | Signed policy evaluation records a pass. |
| `provenance_declared` | Provider, acquisition method and source reference are declared. |
| `license_declared` | A license reference is declared. |
| `consent_obtained` | Provider declares consent obtained; this is not independent legal validation. |
| `source_manifest_verified` | Bound source manifest is supplied and verified. |
| `remediation_verified` | Bound remediation evidence is supplied and verified. |
| `usage_policy_declared` | At least one structured ODRL permission, prohibition or obligation is present. |
| `duo_terms_declared` | Explicit DUO data-use terms are present. |

The evaluator returns:

- `ACCEPTED`: every required check passed.
- `REVIEW_REQUIRED`: no required check failed, but at least one is unknown or missing.
- `REJECTED`: at least one required check failed.

A buyer should treat `ACCEPTED` as “the configured technical evidence checks passed,”
not as a universal legal or regulatory certification. A buyer may require additional
human review or contractual evidence outside Lethe.

## Run an external acceptance assessment

First create the passport and key pair, then verify the passport against the dataset,
trusted public key and exact report:

```bash
lethe passport create ./dataset \
  --private-key ./keys/lethe-ed25519-private.pem \
  --report ./out/report.json \
  --claims ./claims.json \
  --output ./out/passport.json

lethe passport assess ./out/passport.json ./dataset \
  --pubkey ./keys/lethe-ed25519-public.pem \
  --profile ./buyer-profile.json \
  --report ./out/report.json
```

Add `--source-manifest` or `--remediation-dir` when the passport binds those
artifacts and the buyer profile requires them. The command exits with code 0 only
for `ACCEPTED`, code 1 for `REVIEW_REQUIRED` or `REJECTED`, and code 2 for
invalid input or profile definitions.

The buyer must obtain the trusted public key independently from the dataset supplier.
Do not trust a public key merely because it is included beside the passport.

## Interoperability direction

The passport's current JSON contract is Lethe-native. External acceptance will be
stronger when its evidence can be mapped into shared ecosystem formats. The intended
interoperability work is:

- **Croissant / MLCommons:** export dataset metadata and resource descriptions in a
  standard machine-readable dataset description.
- **W3C PROV-O:** represent dataset entities, inspection/remediation activities and
  responsible agents as provenance relations.
- **ODRL and DUO:** carry usage-policy and data-use declarations as structured,
  explicitly attributed claims.

These are planned mappings, not claims that the current passport already conforms to
those specifications. Each export must preserve the distinction between a verified
cryptographic fact, a provider declaration, a scanner observation and a buyer policy
decision. Standards conformance should be tested against the relevant published
schemas and validators before being advertised.

## Trust and legal boundary

Lethe can make evidence tamper-evident and independently verifiable. It cannot create
consent, grant a license, establish a lawful basis, identify every person in a recording,
or compel an external buyer to accept a dataset. The passport should reduce repeated
technical verification and make gaps visible; it must never convert missing evidence
into a positive claim.
