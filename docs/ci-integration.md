# CI integration

## Repository checks

The maintained repository workflow is `.github/workflows/ci.yml`. It runs on pushes to `main`, pull requests and manual dispatch. The matrix currently checks Python 3.11 and 3.12 and runs:

- Dependency consistency via `python -m pip check`.
- Known-vulnerability audit of installed Python dependencies via `pip-audit`.
- Ruff linting via `ruff check .`.
- The test suite with coverage reporting via `pytest --cov=lethe`.

Separate security workflows run CodeQL analysis for Python and Gitleaks secret scanning on repository history. Dependabot checks Python and GitHub Actions dependencies weekly.

The checks are read-only: pull-request workflows receive only the permissions they need and do not receive deployment or dataset-signing credentials. Security findings must be triaged before merging; dependency alerts should be resolved through reviewed updates rather than broad, unverified version-range changes.

## Run the same checks locally

Install the project and its test dependencies:

~~~bash
python -m pip install --upgrade pip pip-audit
python -m pip install -e ".[dev,demo]"
python -m pip check
python -m pip freeze --exclude-editable > audit-requirements.txt
pip-audit --strict --progress-spinner off --requirement audit-requirements.txt
ruff check .
pytest --cov=lethe --cov-report=term-missing
~~~

## Recommended repository rules

An administrator should protect `main` in GitHub repository settings:

1. Require pull requests before merging and require at least one independent approval when the project has multiple maintainers.
2. Require these checks before merge:
   - Python 3.11 · lint and tests
   - Python 3.12 · lint and tests
   - Python 3.11 · dependency vulnerability audit
   - Python 3.12 · dependency vulnerability audit
   - Build source and wheel distributions
   - CodeQL analysis
   - Gitleaks secret scanning
3. Require conversation resolution and prevent force pushes and branch deletion.
4. Do not allow privileged signing or deployment credentials in pull-request workflows.
5. Revisit the required-check names whenever workflows are renamed.

The connected GitHub integration used during this implementation does not expose the repository-administration permission needed to change branch protection. These rules therefore remain an administrator action and are not represented as already enabled.

## Dataset inspection in an organization's CI

The repository CI intentionally uses synthetic fixtures and does not access private datasets, upload recordings, or require signing credentials.

To inspect an organization's own dataset, make it available to a controlled runner first, then run a pinned Lethe installation and a version-controlled policy:

~~~bash
python -m pip install "lethe-dataset==0.5.0"
lethe scan ./dataset --policy ./examples/policy.yaml \
  --output ./out/report.json \
  --markdown ./out/report.md \
  --html ./out/report.html
~~~

Replace the package version with a published version that your organization has independently approved, or install a reviewed checkout. The example assumes the dataset and policy file already exist on the runner.

For private or very large datasets, use an isolated self-hosted runner with least-privilege storage access. Do not expose private datasets or signing secrets to untrusted pull-request code. Upload only approved reports and passport evidence; never upload the dataset itself by default.

## Signing and verification

Signing should be a separate, protected job or release process. Keep the encrypted private key and its passphrase in separate secret stores, use environment approvals where appropriate, and never expose signing credentials to untrusted pull requests.

~~~bash
lethe passport create ./dataset \
  --private-key ./keys/lethe-ed25519-private.pem \
  --report ./out/report.json \
  --output ./out/passport.json

lethe verify ./out/passport.json ./dataset \
  --pubkey ./keys/lethe-ed25519-public.pem \
  --report ./out/report.json
~~~

A valid signature proves that the signed payload matches the supplied public key. It does not establish the key holder's identity, lawful provenance, consent, or the absence of sensitive content.
