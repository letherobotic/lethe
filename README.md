# Lethe

<p align="center">
  <img src="docs/lethe-logo.svg" alt="Lethe logo" width="220">
</p>

<p align="center">
  <strong>Privacy · Provenance · Integrity for Physical AI</strong>
</p>

<p align="center">
  <em>Make every robotics dataset more transparent, traceable and verifiable — before it reaches training.</em>
</p>

<p align="center">
  <a href="https://github.com/letherobotic/lethe"><img src="https://img.shields.io/badge/Physical_AI-Dataset_Trust-172554?style=for-the-badge" alt="Physical AI Dataset Trust"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="https://github.com/letherobotic/lethe/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-3DA639?style=for-the-badge" alt="Apache 2.0"></a>
  <a href="https://github.com/letherobotic/lethe/stargazers"><img src="https://img.shields.io/github/stars/letherobotic/lethe?style=for-the-badge&logo=github" alt="GitHub stars"></a>
</p>

<p align="center">
  <a href="#why-lethe">Why Lethe</a> ·
  <a href="#what-lethe-does">Capabilities</a> ·
  <a href="#supported-datasets">Datasets</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#dataset-passport">Dataset Passport</a> ·
  <a href="#documentation">Documentation</a>
</p>

---

## The data behind Physical AI deserves trust.

Robots learn from the world: human demonstrations, camera recordings, trajectories and real-world interactions. Every dataset carries valuable signals — and context that matters.

As Physical AI moves from research into real environments, teams need more than a folder of videos and a training-ready flag. They need to understand what a dataset contains, how it was inspected, where it came from and whether the exact files can still be verified.

**Lethe is an open-source dataset inspection and evidence toolkit for Physical AI.**

It helps robotics teams inspect datasets, identify privacy-related signals, record dataset integrity, preserve source provenance and create cryptographically signed Dataset Passports.

The goal is simple:

> **Turn robotics datasets into inspectable, traceable and verifiable assets.**

Lethe's Dataset Passport is designed to make that evidence portable to external data buyers. It binds a specific dataset revision to cryptographic integrity evidence and declarations, then lets recipients verify the evidence and evaluate it against their own intake requirements. The passport does not itself grant legal compliance or guarantee acceptance; it makes the evidence independently checkable.

## Why Lethe

Physical AI creates a new data infrastructure challenge.

- **Privacy at scale** — Human demonstrations and real-world recordings can contain faces, visible text, audio streams and sensitive contextual information.
- **Dataset integrity** — Training pipelines need confidence that the files being used match the dataset version that was reviewed.
- **Provenance** — Teams need a reproducible record of the source revision or object versions behind a dataset.
- **Evidence** — Engineering, research and governance teams need structured outputs they can inspect, share and verify.

Lethe brings these concerns into one local-first workflow, built to fit the way robotics and machine-learning teams already work.

## The Lethe workflow

<p align="center">
  <strong>DETECT</strong> &nbsp;→&nbsp; <strong>REMEDIATE</strong> &nbsp;→&nbsp; <strong>VERIFY</strong> &nbsp;→&nbsp; <strong>PASSPORT</strong>
</p>

| Stage | Purpose |
|---|---|
| **Detect** | Inspect supported dataset structures, inventory files, sample video frames and report privacy-related signals with explicit scanner and sampling coverage. |
| **Remediate** | Create blurred PNG derivatives only for event-bearing sampled video frames; original media remains unchanged. |
| **Verify** | Check the remediation manifest, current source inventory, derivative hashes, image dimensions and declared operation geometry. |
| **Passport** | Sign dataset identity, inspection evidence and provenance references; optionally bind independently verified remediation evidence. |

The current CLI includes inspection, inventory, scanning, policy evaluation, source acquisition, sampled-frame remediation, remediation verification, offline Studio workspaces and signed Dataset Passports. Remediation is limited to event-bearing sampled frames: it does not produce an anonymized video or process audio.

### Current evidence boundaries

A scan normally examines configured samples. The optional `--all-frames` mode requests every reported video frame and requires a reliable frame count from the media container. Reports distinguish overall decoded-frame coverage from face, quality and OCR scanner coverage. A report with no findings is not proof that a dataset contains no sensitive information. A successful remediation verification establishes consistency between the recorded manifest, source inventory and derivative files; it does not establish that the blur is visually sufficient or that detection was complete. A signed Dataset Passport authenticates the signed payload relative to the supplied public key; it does not certify scanner accuracy, legal compliance or the validity of consent.

## What Lethe does

### Dataset inspection

- Detects supported dataset structures and reads their metadata.
- Builds a deterministic file inventory with SHA-256 digests.
- Samples video frames using configurable intervals and frame limits, or inspects every reported frame with `--all-frames`.
- Records scanner availability, per-scanner frame coverage, findings and inspection status.
- Checks dataset stability by comparing inventories before and after a scan.

### Privacy signal detection

- **Faces** — YuNet detection with a Haar-based fallback and frame-local bounding-box events.
- **Visible text** — Optional offline OCR with sensitive-pattern counters and spatial events when the OCR backend supplies valid region boxes.
- **Video quality** — Heuristics for blur, low light, contrast and glare that help interpret inspection coverage.
- **Media metadata** — Audio-stream presence and sensitive container-tag detection.
- **Tabular data** — Optional bounded inspection of LeRobot Parquet schemas and selected string patterns.

### Provenance and source integrity

- Resolves Hugging Face dataset revisions to immutable commit identifiers.
- Retrieves versioned S3 objects and records their exact object versions.
- Retrieves versioned Supabase Storage objects through the native Storage API.
- Produces detached source manifests with file-level integrity information.
- Binds source evidence into the Dataset Passport workflow.

### Cryptographic evidence

- Generates Ed25519 signing keys, with passphrase-encrypted private keys.
- Canonicalizes signed payloads using RFC 8785.
- Binds dataset inventory and inspection report evidence to a signed passport.
- Verifies signatures and current dataset inventory.
- Supports detached RFC 3161 timestamp evidence.

## Supported datasets

Lethe currently accepts two local dataset layouts:

| Dataset format | Support | What Lethe reads |
|---|---|---|
| **LeRobot Dataset v3** | Native format detection | Dataset metadata, video files and Parquet data. |
| **Generic video folder** | Manifest-based format | Video files listed through a Lethe video-folder manifest; an optional `files` array scopes the inventory to selected relative paths. See [generic video ingestion](docs/generic-video-ingestion.md). |

### Video formats

The generic video-folder scanner recognizes:

`.mp4`, `.m4v`, `.mov`, `.mkv`, `.webm` and `.avi`.

### Data sources

Lethe can acquire and verify pinned dataset snapshots from:

- **Hugging Face Hub** — dataset repositories resolved to immutable commit SHAs.
- **Amazon S3 and S3-compatible storage** — versioned objects identified by S3 VersionId.
- **Supabase Storage** — versioned objects retrieved through the native Storage API.

These source integrations are optional and installed independently.

## Quickstart

**Requirements:** Python 3.11+ and Git.

### 1. Clone Lethe

```bash
git clone https://github.com/letherobotic/lethe.git
cd lethe
```

### 2. Install the full local inspection toolkit

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[media,ocr,parquet]"
```

### 3. Generate a sample dataset and run your first scan

```bash
lethe demo ./lethe-demo
lethe inspect ./lethe-demo/dataset
lethe scan ./lethe-demo/dataset --output ./out/report.json --markdown ./out/report.md --html ./out/report.html
```

The demo creates a synthetic dataset so you can explore the workflow and report formats locally.

### 4. Inspect your own dataset

```bash
lethe inspect ./path/to/dataset
lethe inventory ./path/to/dataset
lethe scan ./path/to/dataset --interval 2 --max-frames 30 --output ./out/report.json --markdown ./out/report.md --html ./out/report.html

# Inspect every reported frame in each video (OCR also runs on every frame)
lethe scan ./path/to/video-dataset --all-frames --ocr on --output ./out/full-report.json --markdown ./out/full-report.md
```

The scan produces machine-readable JSON, Markdown and standalone HTML reports.

## Dataset Passport

A dataset should carry evidence about the exact version that was inspected.

A **Lethe Dataset Passport** is a signed, machine-readable record that can bind together:

- Dataset inventory digest and file-level identifiers.
- Inspection summary and scanner coverage.
- Policy evaluation, when a policy is supplied.
- Provider declarations and provenance references.
- Dataset and report integrity evidence.
- Ed25519 signature and signing-key identifier.

### Create a key pair

```bash
lethe keygen --output-dir ./keys
```

Lethe prompts for a passphrase and encrypts the private key. Store the private key and passphrase securely and separately.

### Add structured usage declarations and export standards formats

A Passport can also sign structured provider usage declarations and explicit DUO terms in the claims file. Export the resulting signed claims as PROV-O, ODRL or DUO JSON-LD with `lethe passport export`. See [standards exports](docs/passport-standards-exports.md) for the claims schema, examples and trust boundaries.

```bash
lethe passport export ./out/passport.json --format all --output ./out/standards
```

### Create a signed passport

```bash
lethe passport create ./path/to/dataset --private-key ./keys/lethe-ed25519-private.pem --report ./out/report.json --output ./out/passport.json
```

### Verify the passport

```bash
lethe verify ./out/passport.json ./path/to/dataset --pubkey ./keys/lethe-ed25519-public.pem --report ./out/report.json
```

Verification checks the signature against the public key supplied by the verifier and compares the current dataset inventory with the signed inventory. Consent and provenance fields are provider declarations: Lethe records and signs those statements but does not independently establish that consent was obtained, informed, legally valid or applicable to a particular use.

### Verify as an external recipient

Recipients can verify a signed Passport without running Lethe's scanning, remediation or Passport-creation workflow:

```bash
git clone https://github.com/letherobotic/lethe.git
cd lethe
python -m pip install .
lethe-passport-verify verify ./passport.json ./dataset --pubkey ./trusted-public.pem
```

Add `--profile ./buyer-profile.json` to evaluate evidence against buyer requirements, and `--output ./verification.json` to save a machine-readable report. The public key must be obtained independently. This is a separate recipient workflow, but it currently reuses the verification implementation shipped in Lethe; it is not yet a separately maintained, implementation-independent verifier. See [Passport Verifier](docs/passport-verifier.md).

### Evaluate against an external buyer's requirements

A buyer can define a versioned JSON acceptance profile and run `lethe passport assess`. The evaluator reports `ACCEPTED`, `REVIEW_REQUIRED` or `REJECTED` based only on the checks the buyer selected. This is a technical evidence decision, not a universal compliance certificate. See [External Dataset Acceptance](docs/external-acceptance.md) for the profile format, supported checks and trust boundaries.

## Install optional integrations

Choose the capabilities required by your workflow:

| Extra | Adds |
|---|---|
| `media` | Video decoding and image processing. |
| `ocr` | Offline OCR for text visible in sampled frames. |
| `parquet` | LeRobot Parquet inspection through PyArrow. |
| `hub` | Hugging Face Hub dataset download and verification. |
| `s3` | Version-pinned S3 dataset download and verification. |
| `timestamp` | RFC 3161 timestamp evidence. |
| `demo` | Synthetic demo dataset generation. |

Install one or several extras:

```bash
python -m pip install -e ".[hub,s3,timestamp]"
```

## CLI at a glance

| Command | Purpose |
|---|---|
| `lethe inspect <dataset>` | Detect the dataset format and display metadata. |
| `lethe inventory <dataset>` | Build a SHA-256 file inventory. |
| `lethe scan <dataset>` | Run configured inspection and privacy checks; use `--all-frames` for exhaustive reported-frame processing. |
| `lethe remediate <dataset> --report <report.json>` | Create source-preserving blurred sampled-frame derivatives. |
| `lethe verify-remediation <dataset> --output <dir>` | Verify remediation manifest, source inventory and derivative hashes. |
| `lethe studio <dataset> --report <report.json>` | Build an offline local review workspace. |
| `lethe report <report.json>` | Render a Scan Report. |
| `lethe assessment <report.json>` | Generate a recipient-specific assessment page. |
| `lethe keygen` | Generate an Ed25519 key pair. |
| `lethe passport create <dataset>` | Create a signed Dataset Passport v2, optionally binding verified remediation evidence. |
| `lethe passport assess <passport> <dataset>` | Verify evidence and evaluate it against a buyer-defined acceptance profile. |
| `lethe-passport-verify <passport> <dataset>` | Recipient-side Passport verification with optional buyer profile and JSON report. |
| `lethe passport export <passport>` | Export signed provenance, usage-policy or DUO declarations as JSON-LD. |
| `lethe verify <passport> <dataset>` | Verify the passport and dataset inventory. |
| `lethe passport timestamp <passport>` | Obtain detached RFC 3161 timestamp evidence. |
| `lethe hub download / verify` | Acquire and verify a pinned Hugging Face dataset revision. |
| `lethe s3 download / verify` | Acquire and verify versioned S3 objects. |
| `lethe supabase download / verify` | Acquire and verify versioned Supabase Storage objects. |
| `lethe schema` | Print the Dataset Passport JSON Schema. |

Run `lethe --help` or `lethe <command> --help` for complete options.

## Built for robotics and ML workflows

Lethe is local-first and CLI-driven. It is designed to fit into:

- Dataset preparation and curation workflows.
- Robotics research labs and data-collection teams.
- LeRobot-based training pipelines.
- Dataset publishing and handoff processes.
- Reproducibility, review and internal governance workflows.
- Automated checks in engineering environments.

The Python package and CLI share the same core, making Lethe suitable for both interactive inspection and scripted workflows.

## Product vision

Lethe is being shaped into a trusted data layer for Physical AI — connecting dataset privacy, traceability and integrity throughout the data lifecycle.

| Product layer | Direction |
|---|---|
| **Lethe Core** | Shared Python engine for dataset inspection, evidence and verification. |
| **Lethe CLI** | Scriptable interface for engineers, researchers and automated pipelines. |
| **Lethe Studio** | Offline local review workspace for exploring detection events and verified sampled-frame derivatives. |
| **Lethe API** | Integration layer for robotics platforms, internal tools and data pipelines. |

The product roadmap advances the workflow from detection and evidence toward supervised remediation, post-transformation verification and richer dataset passports.

## Documentation

- [Installation and first run](docs/installation.md)
- [Architecture](docs/architecture.md)
- [Scan Report reference](docs/scan-report.md)
- [Detection Events](docs/detection-events.md)
- [Large scans and complete JSONL event exports](docs/large-scan-events.md)
- [Face detection benchmark](docs/face-detection-benchmark.md)
- [Dataset Passport reference](docs/dataset-passport.md)
- [External Dataset Acceptance](docs/external-acceptance.md)
- [Standalone Passport Verifier](docs/passport-verifier.md)
- [Provider Trust Registry](docs/provider-trust-registry.md)
- [Passport standards exports (PROV-O, ODRL, DUO)](docs/passport-standards-exports.md)
- [Policies and encrypted keys](docs/policies-and-keys.md)
- [CI integration](docs/ci-integration.md)
- [Limitations and trust model](docs/limitations.md)
- [Hugging Face Hub datasets](docs/huggingface-hub.md)
- [S3 dataset snapshots](docs/s3-datasets.md)
- [Supabase Storage datasets](docs/supabase-storage.md)

## Development

Set up the contributor environment:

```bash
python -m pip install -e ".[dev,demo,parquet]"
ruff check .
pytest
```

Python 3.11+ is required. The repository test suite uses local fixtures; the real LeRobot v3 integration test can be run against a local dataset by setting `LETHE_LEROBOT_V3_DATASET` and running:

```bash
pytest tests/test_real_lerobot_dataset.py
```

See the [Contributing Guide](CONTRIBUTING.md) for development conventions.

## Community

Lethe grows through feedback from the people building Physical AI.

- **Explore the code:** [GitHub repository](https://github.com/letherobotic/lethe)
- **Report an issue:** [GitHub Issues](https://github.com/letherobotic/lethe/issues)
- **Share an idea:** [GitHub Discussions](https://github.com/letherobotic/lethe/discussions)
- **Contribute:** [Contributing Guide](CONTRIBUTING.md)
- **Security:** [Security Policy](SECURITY.md)
- **Community standards:** [Code of Conduct](CODE_OF_CONDUCT.md)

If your team collects, curates or trains on robotics datasets, we would love to learn how you manage dataset privacy, provenance and integrity.

## License

Apache License 2.0. See [LICENSE](LICENSE).
