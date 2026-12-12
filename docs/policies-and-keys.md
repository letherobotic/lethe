# Scan policies and encrypted signing keys

This guide explains the YAML policy gate and Ed25519 key protection.

## 1. What a policy does

A policy evaluates evidence already present in a Lethe Scan Report. It does not run additional scanners, increase sampling or make detection exhaustive.

Use it to define a pass/fail contract for a dataset pipeline:

- Reject if sampled frames contain more than the permitted number of face detections.
- Reject if OCR detects a sensitive text pattern.
- Reject if sensitive container metadata is detected.
- Reject if a video is marked quality-limited.
- Reject if the scan is incomplete.

For a given report and policy file, evaluation is deterministic. The report stores the policy name, effective rules, pass/fail result, violations and SHA-256 digest of the policy file. A passport created with that report binds the report hash and policy evaluation into its signed payload.

## 2. Example policy

The repository includes examples/policy.yaml:

~~~yaml
version: 1
name: production-robotics-dataset
rules:
  # Reject if a sampled frame has more than zero detected faces.
  max_faces_per_frame: 0

  # Optional aggregate cap across sampled frames in each video.
  # null disables this check.
  max_faces_per_video: null

  # Reject if OCR reports one or more sensitive text pattern categories.
  fail_on_sensitive_text: true

  # Reject if sensitive container metadata keys are found.
  fail_on_sensitive_metadata: true

  # Reject if a video is marked quality-limited.
  fail_on_quality_limited: true

  # Reject if the report summary is incomplete.
  fail_on_incomplete_scan: true
~~~

This example is intentionally strict. It may reject legitimate datasets containing a robot operator or an expected screen. Adjust it to actual governance requirements and validate it against representative datasets before using it as a production gate.

## 3. Supported policy fields

The policy is UTF-8 YAML. The root must be a mapping with exactly the supported fields. Unknown fields are rejected rather than silently ignored.

| Field | Type | Meaning |
| --- | --- | --- |
| version | integer, currently 1 | Policy schema version. |
| name | string | Human-readable policy identifier (1–100 characters). |
| rules.max_faces_per_frame | integer >= 0 or null | Maximum face detections in any single sampled frame of each video. |
| rules.max_faces_per_video | integer >= 0 or null | Maximum aggregate detections across sampled frames in each video. This is not a count of unique people. |
| rules.fail_on_sensitive_text | boolean | Fail when OCR reports any sensitive pattern category in a video. |
| rules.fail_on_sensitive_metadata | boolean | Fail when the metadata scanner reports sensitive metadata key names. |
| rules.fail_on_quality_limited | boolean | Fail when any video is marked quality-limited. |
| rules.fail_on_incomplete_scan | boolean | Fail when the report summary says the scan is incomplete. |

Omitted fields use these defaults: sensitive text, quality-limited video and incomplete scans fail by default; sensitive metadata does not fail by default; face-count limits are disabled unless specified.

### Face count semantics

- max_faces_per_frame uses the largest detected face count in one sampled frame.
- max_faces_per_video sums detections across sampled frames in one video.
- A person appearing in ten sampled frames can contribute ten detections. This is not unique-person tracking.
- Detectors can produce false positives or miss faces. A zero count does not prove that no face exists.

### Sensitive text semantics

OCR is optional. Install the OCR extra and ensure the OCR scanner runs if this rule is part of the acceptance criteria. The scanner records pattern categories and counts, not recognized text. Categories are heuristic and can produce false positives and false negatives. If OCR did not run, do not interpret the absence of text findings as proof that no sensitive text exists; use fail_on_incomplete_scan and inspect scanner status.

### Metadata semantics

The metadata scanner reports sensitive tag/key names. It does not retain arbitrary tag values. A metadata key signal is a review trigger, not a legal conclusion.

### Quality and completeness

A quality-limited video means enough sampled frames crossed one or more image-quality thresholds (for example low light, blur, low contrast or glare). The thresholds are heuristics. Rejecting quality-limited footage prevents a weak negative scan from being treated as a pass.

An incomplete report can mean unreadable media, missing samples, an unavailable/failed scanner, a row cap, or dataset changes during inspection. Investigate a policy failure; do not simply disable the rule to make CI green.

## 4. Run a policy scan

~~~bash
lethe scan ./dataset \
  --policy ./examples/policy.yaml \
  --output ./out/report.json \
  --markdown ./out/report.md \
  --html ./out/report.html
~~~

PowerShell line continuation:

~~~powershell
lethe scan .\dataset `
  --policy .\examples\policy.yaml `
  --output .\out\report.json `
  --markdown .\out\report.md `
  --html .\out\report.html
~~~

One-line command for every shell:

~~~text
lethe scan ./dataset --policy ./examples/policy.yaml --output ./out/report.json --markdown ./out/report.md --html ./out/report.html
~~~

The JSON report contains policy_evaluation:

- policy_version, policy_name and the effective rules;
- policy_sha256: SHA-256 digest of the exact policy file bytes;
- passed: boolean;
- violations: rule identifiers and aggregate observations, without raw OCR text or dataset paths.

## 5. Exit codes

| Exit code | Meaning | Pipeline action |
| ---: | --- | --- |
| 0 | Scan completed and policy passed (or no policy supplied). | Continue to passport creation. |
| 1 | lethe verify reports a non-INTACT result. | Reject the artifact. |
| 2 | Invalid input, policy file, dataset or scan execution error. | Fail the job and fix configuration/input. |
| 3 | --fail-on-findings was requested and overall scan reported findings. | Fail the job and review findings. |
| 4 | A configured policy did not pass. | Fail the job and inspect policy_evaluation.violations. |

Policy failure has its own exit code. Do not use --fail-on-findings as a substitute for an explicit policy; they express different conditions.

## 6. Bind policy evidence into a passport

Create the passport from the same dataset and report:

~~~bash
lethe passport create ./dataset \
  --private-key ./keys/lethe-ed25519-private.pem \
  --report ./out/report.json \
  --output ./out/passport.json
~~~

The CLI prompts for the private-key passphrase. The signed inspection section includes the policy evaluation. The report SHA-256 binds the exact report bytes, including policy digest and violations. If the dataset changed after scanning, passport creation rejects the report and requires a new scan.

Verify dataset, passport, report and public key together:

~~~bash
lethe verify ./out/passport.json ./dataset \
  --pubkey ./keys/lethe-ed25519-public.pem \
  --report ./out/report.json
~~~

Successful verification establishes signature validity under the public key supplied, dataset inventory integrity and report hash consistency. It does not prove the policy was appropriate, the scanners accurate, or the data lawful or consented.

## 7. Generate encrypted keys

~~~bash
lethe keygen --output-dir ./keys
~~~

Lethe prompts for a passphrase and confirmation. It must contain at least 12 characters. The private key is written as encrypted PKCS#8 PEM using the cryptography library's best-available encryption; the public key is an ordinary PEM. The private-key file is created with restrictive permissions where the OS supports them.

- keys/lethe-ed25519-private.pem: secret; keep encrypted and access-controlled.
- keys/lethe-ed25519-public.pem: share with verifiers through a trusted channel.
- key_id: SHA-256 identifier of the public key, included in passport signature metadata.

Lethe refuses to overwrite existing key files. Back up the encrypted private key and passphrase separately. If the passphrase is lost, Lethe cannot recover it. If the private key is lost, old passports remain verifiable with the matching public key, but new passports cannot be signed with that key.

### Legacy unencrypted keys

Older private keys generated before encrypted-key support may be unencrypted PEM files. The loader remains compatible with them. This does not encrypt them retroactively. Generate a new encrypted pair and distribute its public key to verifiers; do not discard the old key until a key-rotation plan is in place.

## 8. Non-interactive use with a password file

For automation, keygen and passport create accept --password-file:

~~~bash
lethe keygen --output-dir ./keys --password-file ./secrets/lethe-passphrase.txt

lethe passport create ./dataset \
  --private-key ./keys/lethe-ed25519-private.pem \
  --password-file ./secrets/lethe-passphrase.txt \
  --report ./out/report.json \
  --output ./out/passport.json
~~~

The file must contain the passphrase as UTF-8 text on one line. Lethe removes final newline characters. Do not include quotes around the passphrase.

**A password file is plaintext at rest.** It is an automation interface, not an encryption mechanism. Protect it with OS permissions or a secret manager, create it only for the job, and remove it afterwards. Never commit it, print it, upload it as an artifact, or expose it in logs. Prefer a secret manager that materializes a short-lived file.

PowerShell example; configure the environment variable through your secret manager, not in source code:

~~~powershell
$secretPath = Join-Path $env:RUNNER_TEMP "lethe-passphrase.txt"
[System.IO.File]::WriteAllText($secretPath, $env:LETHE_KEY_PASSPHRASE, [System.Text.UTF8Encoding]::new($false))
try {
    lethe passport create .\dataset --private-key .\keys\lethe-ed25519-private.pem --password-file $secretPath --report .\out\report.json --output .\out\passport.json
}
finally {
    Remove-Item -LiteralPath $secretPath -Force -ErrorAction SilentlyContinue
}
~~~

Bash example:

~~~bash
umask 077
password_file="$(mktemp)"
trap 'rm -f "$password_file"' EXIT
printf '%s' "$LETHE_KEY_PASSPHRASE" > "$password_file"
lethe passport create ./dataset --private-key ./keys/lethe-ed25519-private.pem --password-file "$password_file" --report ./out/report.json --output ./out/passport.json
~~~

On Windows, deleting a file is not guaranteed secure erasure on SSDs or journaled filesystems. Use an approved secret store and ephemeral runner where possible.

## 9. Security checklist

- Generate a dedicated signing key for the organization or pipeline.
- Store the private key in an approved secret manager; never put it in the dataset, repository, container image or build artifact.
- Store the passphrase separately from the encrypted key.
- Distribute the public key out of band and pin/trust it independently.
- Restrict who can create or replace signing keys.
- Document key rotation and revocation outside the passport format.
- Do not trust a public key merely because it is embedded in a passport or downloaded from the same untrusted source.
- Treat reports and passports as potentially sensitive metadata, even though raw media and OCR text are not stored.
