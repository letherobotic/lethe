# S3 dataset snapshots

Lethe can download a dataset stored under an S3 bucket prefix and bind every downloaded object to
an immutable S3 `VersionId`. Install the optional S3 dependency:

~~~bash
python -m pip install -e ".[s3]"
~~~

## Requirements

- S3 bucket versioning must be enabled.
- Every selected object must have a non-null `VersionId`. Unversioned and suspended-versioning
  objects are rejected.
- The AWS identity needs `s3:ListBucketVersions` on the bucket and `s3:GetObjectVersion` on
  the selected objects. For SSE-KMS objects, the role may also need the relevant KMS permissions
  to read checksum metadata and object content.
- Lethe uses the standard AWS SDK credential chain. Use an IAM role, environment-based credentials,
  AWS IAM Identity Center/SSO, or a named shared-config profile. Do not put access keys or session
  tokens in command arguments, source files, manifests or logs.

Lethe does not create buckets, enable versioning, change bucket policies or upload dataset data.

## Download

~~~bash
lethe s3 download s3://my-robot-datasets/lerobot/run-001/ \
  --region us-east-1 \
  --output ./datasets/run-001
~~~

On Windows PowerShell, use a Windows path for `--output`, for example `./datasets/run-001`. The same command syntax works on Windows, macOS and Linux.

To use a named AWS profile:

~~~bash
lethe s3 download s3://my-robot-datasets/lerobot/run-001/ \
  --profile research-account \
  --region us-east-1 \
  --output ./datasets/run-001
~~~

For an S3-compatible service, pass its endpoint explicitly:

~~~bash
lethe s3 download s3://robot-datasets/run-001/ \
  --endpoint-url https://s3.example.net \
  --region us-east-1 \
  --output ./datasets/run-001
~~~

The destination must be new or empty. Lethe lists object versions below the prefix, selects the
latest visible non-delete version for each key, and downloads each object using that exact
`VersionId`. A bucket prefix is not an atomic multi-object transaction: if writers are changing
the prefix while Lethe lists it, different keys can reflect slightly different listing moments.
For reproducible snapshots, freeze writes to the prefix during the download or publish datasets
under immutable, never-reused prefixes.

Object keys that cannot be represented safely and consistently on Windows (reserved device names, trailing dots/spaces, or forbidden path characters) are rejected rather than silently renamed.

A successful download creates a detached manifest beside the dataset:
`<destination>.lethe-s3.json`. It records the bucket/prefix, each object key and VersionId,
byte size, ETag as informational metadata, SHA-256 and SHA-1 calculated from downloaded bytes,
and any S3 checksum metadata returned by the service.

## Verify later

~~~bash
lethe s3 verify s3://my-robot-datasets/lerobot/run-001/ ./datasets/run-001 \
  --manifest ./datasets/run-001.lethe-s3.json \
  --region us-east-1
~~~

Verification checks that the local file set matches the manifest, re-reads the exact remote
object versions using the recorded VersionIds, streams their contents, and compares remote and
local SHA-256 values with the manifest. It also checks that the S3 checksum metadata for those
versions has not changed. This reads the remote object bytes again and therefore incurs S3
request and data-transfer costs. For a custom endpoint or named profile, pass the same `--endpoint-url` or `--profile` again during verification.

## How integrity is reported

- **VersionId** identifies the exact S3 object version requested. It is not a content hash.
- **SHA-256** is computed locally from every downloaded file. During verification, the exact
  remote version is streamed again and compared to the local and manifest SHA-256.
- **S3 full-object checksum** is independently checked when S3 returns a supported
  `FULL_OBJECT` SHA-256 or SHA-1 checksum.
- **Composite checksums** (often used for multipart uploads) are retained as metadata but are not
  incorrectly compared to a full-file digest.
- **ETag is not treated as a checksum.** It may be an MD5 for some simple uploads, but multipart
  uploads and encryption make that assumption unsafe.

A successful local/remote comparison establishes that the local bytes match the selected S3
object versions at verification time. It does not prove who uploaded the objects, whether the
dataset is private, whether consent exists, or whether a license permits a given use. The detached
manifest is not signed; create a Dataset Passport to sign the local inventory and inspection
evidence.

## Scope

- This integration downloads complete objects under a prefix. It does not support ranged or
  selective downloads, S3 Select, Glacier restore workflows, or remote streaming.
- Versioned S3 objects are required; object-lock, retention and legal-hold status are not evaluated.
- The endpoint option supports S3-compatible APIs, but compatibility depends on the provider's
  implementation of object version listing, VersionId reads and checksum metadata.
- S3 is not contacted by `lethe scan` or `lethe passport create`; those commands continue to
  operate on the local dataset directory.
