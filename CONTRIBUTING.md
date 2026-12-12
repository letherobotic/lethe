# Contributing to Lethe

Thank you for helping improve Lethe. Contributions of code, tests, documentation, examples, bug reports, dataset-format adapters, and careful feedback are welcome.

Lethe is local-first: dataset contents should stay on the contributor's machine unless a test explicitly uses a public fixture. Never commit private datasets, recordings, faces, credentials, private keys, generated passports, or scan reports containing sensitive metadata.

## Start here

1. Read the [README](README.md), [cross-platform installation guide](docs/installation.md), [limitations](docs/limitations.md), [scan report documentation](docs/scan-report.md), [dataset passport documentation](docs/dataset-passport.md), [policy and key guide](docs/policies-and-keys.md), and [CI integration guide](docs/ci-integration.md).
2. Check [open issues](https://github.com/christopherdikesa/lethe/issues) and existing pull requests before starting substantial work.
3. For a large change or a new format, open an issue first so we can agree on scope and compatibility.
4. Pick an issue labelled `good first issue` or `help wanted` if you are new.

## Development setup

Requirements: Python 3.11 or newer and Git.

```bash
git clone https://github.com/christopherdikesa/lethe.git
cd lethe
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -e ".[dev,demo,parquet]"
```

Run the checks before opening a pull request:

```bash
ruff check .
pytest
```

For a lightweight core-only setup, install with `pip install -e ".[dev]`. Media and Parquet features have optional dependencies; see `pyproject.toml`.

## What makes a useful contribution

- A focused bug fix with a minimal reproducer.
- Tests for new behavior and regression tests for fixed bugs.
- Clear documentation of supported formats, scan coverage, limitations, and failure states.
- Improvements to deterministic inventory, integrity verification, privacy inspection, provenance, and usability.
- New dataset adapters with fixtures that are small, redistributable, and privacy-safe.

Please avoid:
- Claiming a dataset is "clean" or fully private based on sampled inspection.
- Treating a valid signature as proof of legal identity, consent, or truthful provenance.
- Silently changing passport semantics or breaking historical verification.
- Uploading real personal data or large datasets in tests.
- Adding dependencies without explaining why they are necessary.

## Pull request process

1. Create a branch from `main` and keep the change focused on one logical outcome.
2. Add or update tests and documentation.
3. Run `ruff check .` and `pytest`.
4. Complete the pull request template, including limitations and compatibility impact.
5. Link related issues and explain what changed, why, and how you tested it.
6. Be responsive to review feedback. A maintainer may ask to split broad changes.

Small documentation-only fixes are welcome. If a check cannot be run locally, say so explicitly rather than reporting it as passed.

## Privacy and test data

Use synthetic fixtures or public datasets whose licenses permit the intended use. Do not add private robot recordings, identifiable faces, voices, license plates, screens, GPS traces, or other personal data to the repository. Tests should not require network access unless they are explicitly marked as integration tests and opt-in.

## AI-assisted contributions

AI-assisted work is welcome. Contributors remain responsible for reviewing, understanding, testing, and disclosing substantial AI-generated code or documentation in the pull request. Never submit unverified generated code.

## Communication

Use GitHub Issues for bugs, feature proposals, questions about implementation, and discussion. Be specific and respectful. If you are unsure where to start, open a discussion issue and describe your background and the area you want to help with.

By submitting a contribution, you agree that it is provided under the repository's Apache-2.0 license.
