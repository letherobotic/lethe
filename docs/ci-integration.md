# CI integration

This guide explains the repository's CI checks and the manual dataset-inspection workflow. The normal CI workflow runs lint and tests. A separate workflow, `.github/workflows/lethe-dataset-inspection.yml`, can scan a dataset directory that is already available on the runner and enforce a committed YAML policy. It does not download private data or create a signed passport.

## Run the repository's dataset-inspection workflow

The repository includes an active, manual GitHub Actions workflow at `.github/workflows/lethe-dataset-inspection.yml`.

1. Make the dataset available to the runner. For small public fixtures, it may be checked into the repository. For large or private datasets, use a controlled self-hosted runner or add a storage-specific download step with short-lived credentials.
2. Keep the policy in the repository, for example `examples/policy.yaml`.
3. Open **Actions → Lethe dataset inspection → Run workflow**.
4. Enter the dataset directory path and policy file path. Both paths are relative to the checked-out repository or the runner's working directory.
5. The job runs the media, OCR and Parquet scanners, applies the policy, and uploads JSON, Markdown and HTML reports as an artifact.

A policy rejection fails the job with exit code 4. The evidence-upload step still runs so you can inspect the failed report. The workflow does not upload the dataset itself, does not sign a passport, and does not need private-key secrets. This separation avoids putting signing credentials into a routine inspection job.

The default runner is GitHub-hosted Ubuntu. It cannot see files on your personal computer. For private or very large data, configure an isolated self-hosted runner with least-privilege storage access. Do not expose private datasets or signing secrets to untrusted pull-request code.

## Pipeline design

1. Fetch or mount an immutable dataset revision.
2. Install a pinned Lethe version and the required extras.
3. Run lethe scan with a version-controlled policy file.
4. Stop if scanning fails, is incomplete, or the policy rejects the data.
5. Create a passport using a stable encrypted signing key.
6. Verify the passport, report and dataset.
7. Publish only approved report/passport artifacts, not the dataset or secret files.

Use a pinned dataset revision or immutable object version. If data changes between scan and passport creation, Lethe rejects the report binding.

## GitHub Actions example

Assumptions:

- The runner can access the dataset, for example from an approved public fixture or your organization storage.
- The policy file is committed at examples/policy.yaml.
- The encrypted private PEM is Base64-encoded in the GitHub Actions secret LETHE_PRIVATE_KEY_B64.
- Its passphrase is stored separately in LETHE_KEY_PASSPHRASE.
- The matching public key is provisioned at secrets/lethe-ed25519-public.pem or through your organization's trusted configuration. The public key is not secret, but its authenticity must be established independently.

Do not expose secrets to untrusted pull-request code. This sample runs only on manual dispatch and pushes to protected main. Adapt branch protections and environment approvals to your threat model.

Create .github/workflows/lethe-dataset-check.yml:

~~~yaml
name: Lethe dataset gate

on:
  workflow_dispatch:
  push:
    branches: [main]
    paths:
      - "examples/policy.yaml"
      - "dataset/**"
      - ".github/workflows/lethe-dataset-check.yml"

permissions:
  contents: read

jobs:
  inspect:
    runs-on: ubuntu-latest
    environment: dataset-inspection
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: pip

      - name: Install Lethe
        run: |
          python -m pip install --upgrade pip
          python -m pip install ".[media,ocr,parquet,timestamp]"

      - name: Materialize signing secrets
        shell: bash
        env:
          LETHE_PRIVATE_KEY_B64: ${{ secrets.LETHE_PRIVATE_KEY_B64 }}
          LETHE_KEY_PASSPHRASE: ${{ secrets.LETHE_KEY_PASSPHRASE }}
        run: |
          umask 077
          mkdir -p "$RUNNER_TEMP/lethe"
          printf '%s' "$LETHE_PRIVATE_KEY_B64" | base64 --decode > "$RUNNER_TEMP/lethe/private.pem"
          printf '%s' "$LETHE_KEY_PASSPHRASE" > "$RUNNER_TEMP/lethe/passphrase.txt"
          chmod 600 "$RUNNER_TEMP/lethe/private.pem" "$RUNNER_TEMP/lethe/passphrase.txt"

      - name: Inspect dataset and enforce policy
        run: |
          lethe scan ./dataset \
            --policy ./examples/policy.yaml \
            --output "$RUNNER_TEMP/report.json" \
            --markdown "$RUNNER_TEMP/report.md" \
            --html "$RUNNER_TEMP/report.html"

      - name: Create signed passport
        run: |
          lethe passport create ./dataset \
            --private-key "$RUNNER_TEMP/lethe/private.pem" \
            --password-file "$RUNNER_TEMP/lethe/passphrase.txt" \
            --report "$RUNNER_TEMP/report.json" \
            --output "$RUNNER_TEMP/passport.json"

      - name: Verify passport, report and dataset
        run: |
          lethe verify "$RUNNER_TEMP/passport.json" ./dataset \
            --pubkey ./secrets/lethe-ed25519-public.pem \
            --report "$RUNNER_TEMP/report.json"

      - name: Obtain RFC 3161 timestamp
        env:
          LETHE_TSA_URL: ${{ vars.LETHE_TSA_URL }}
        run: |
          test -n "$LETHE_TSA_URL"
          lethe passport timestamp "$RUNNER_TEMP/passport.json" \
            --tsa-url "$LETHE_TSA_URL" \
            --output "$RUNNER_TEMP/passport.tsr.json"

      - name: Verify RFC 3161 timestamp
        run: |
          lethe passport verify-timestamp "$RUNNER_TEMP/passport.json" \
            "$RUNNER_TEMP/passport.tsr.json"

      - name: Upload inspection evidence
        uses: actions/upload-artifact@v4
        with:
          name: lethe-inspection-evidence
          path: |
            ${{ runner.temp }}/report.json
            ${{ runner.temp }}/report.md
            ${{ runner.temp }}/report.html
            ${{ runner.temp }}/passport.json
            ${{ runner.temp }}/passport.tsr.json
          if-no-files-found: error
          retention-days: 14

      - name: Remove temporary signing material
        if: always()
        shell: bash
        run: rm -rf "$RUNNER_TEMP/lethe"
~~~

### Adapt the example

- Replace ./dataset with the actual path mounted or downloaded by the runner.
- For private data, fetch it using a short-lived storage credential with least privilege. Do not put dataset access tokens in the policy file.
- This sample installs the repository checkout. If you install a published package instead, pin an exact release, for example lethe-dataset==0.5.0 only after that release is actually published to your package index.
- The Base64 secret contains the encrypted private-key PEM, not the plaintext passphrase. Never echo the decoded key.
- Set the repository variable `LETHE_TSA_URL` to an HTTPS RFC 3161 endpoint. The default `certifi` root bundle must trust its TSA chain; otherwise supply a separately managed trusted CA bundle with `--ca-bundle`.
- Protect the workflow and policy file with branch protection and code review. A contributor who can change the policy may weaken the gate.
- Do not run secret-bearing jobs on pull requests from forks or untrusted branches.
- The public key path is illustrative. Pin and trust it independently; do not accept a key supplied by the same untrusted dataset source.
- For high-value keys, prefer an HSM/KMS-backed signing architecture. The current CLI loads an encrypted PEM into process memory; it is not an HSM integration.

## Local CI rehearsal

~~~bash
python -m pip install -e ".[media,ocr,parquet]"
lethe scan ./dataset --policy ./examples/policy.yaml --output ./out/report.json
lethe passport create ./dataset --private-key ./keys/lethe-ed25519-private.pem --report ./out/report.json --output ./out/passport.json
lethe verify ./out/passport.json ./dataset --pubkey ./keys/lethe-ed25519-public.pem --report ./out/report.json
~~~

The passport command prompts for the key passphrase. In automation, use a protected passphrase file as described in policies-and-keys.md.

## Exit codes

- Scan policy rejection: 4.
- Scan execution/configuration error: 2.
- Optional --fail-on-findings rejection: 3.
- Passport verification failure: 1.
- Successful scan and verification: 0.

Do not use continue-on-error: true unless a later step explicitly interprets the exit code and still blocks publication. A policy rejection must stop passport publication.

## What is not automated yet

The active manual workflow above is maintained in this repository, but it is not a reusable/composite GitHub Action. The signed-passport example below remains a template that must be adapted and tested for your storage and key-management setup. Hugging Face Hub and S3 dataset acquisition are not implemented; the runner must first make the dataset available as a local directory. RFC 3161 trusted timestamping is also not implemented: passport created_at uses the local system clock and is not independent proof of signing time.
