# Supabase Storage dataset snapshots

Lethe can download a dataset from a private Supabase Storage file bucket and pin each
file to the exact Storage object version returned by the native Storage API.

> Object Versioning is currently Public Alpha. Supabase may change the API or behavior.
> Keep an independent copy of important datasets. See the
> [Supabase Object Versioning documentation](https://supabase.com/docs/guides/storage/buckets/object-versioning).

## Why this uses the native Storage API

Supabase's S3-compatible endpoint does not yet implement `ListObjectVersions` or reads
targeted at a specific `versionId`. Lethe therefore uses the native Storage API's
`list-v2` endpoint to enumerate current and noncurrent versions, then downloads each
current file with its exact `versionId`. The S3-compatible endpoint is not used by this
integration.

## Requirements

- A private **file bucket** with Object Versioning enabled.
- The objects must have been written after versioning was enabled. Existing objects that
  predate versioning need to be uploaded again before Lethe can treat them as version-pinned.
- A Supabase project URL and a server-side `service_role` API key with Storage access.
- The local CLI needs outbound HTTPS access to the Supabase project.

The CLI uses the `service_role` key because it bypasses Storage RLS. Keep it on the machine
running Lethe, never commit it, never put it in a passport or manifest, and never share it
in logs or chat. Do not use this key in a browser, frontend, public CI log, or distributed
client. The key is read from the environment and is not accepted as a command-line argument.

## Configure on Windows PowerShell

Set these values in the PowerShell session where Lethe will run:

~~~powershell
$env:SUPABASE_URL = "https://YOUR_PROJECT_REF.supabase.co"
$env:SUPABASE_BUCKET = "lethe-physical-ai"
$env:SUPABASE_SERVICE_ROLE_KEY = "YOUR_SERVICE_ROLE_KEY"
~~~

Find the project URL in **Project Settings → API**. Find the legacy `service_role` key
under **Project Settings → API Keys**. Use the server-side secret only.

macOS / Linux:

~~~bash
export SUPABASE_URL="https://YOUR_PROJECT_REF.supabase.co"
export SUPABASE_BUCKET="lethe-physical-ai"
export SUPABASE_SERVICE_ROLE_KEY="YOUR_SERVICE_ROLE_KEY"
~~~

## Download a version-pinned dataset

The prefix is the folder-like object key prefix inside the bucket. For example, if objects
are stored under `lerobot/run-001/`:

~~~powershell
lethe supabase download "lerobot/run-001/" --output .\datasets\run-001
~~~

The output directory contains the dataset files relative to the selected prefix. Lethe writes
a detached manifest beside it:

`datasets/run-001.lethe-supabase.json`

The manifest records the project URL, bucket, prefix, object paths, exact version IDs, file
sizes and locally computed SHA-256 digests. It does not contain credentials or file contents.

## Verify later

~~~powershell
lethe supabase verify .\datasets\run-001 --manifest .\datasets\run-001.lethe-supabase.json
~~~

Verification checks that the local file set matches the manifest, downloads each exact
remote version again, and compares remote and local bytes against the recorded SHA-256.
This reads the remote dataset again and incurs Storage bandwidth and request usage.

## Integrity boundary

- A `versionId` identifies the exact Storage version requested; it is not a content hash.
- SHA-256 is calculated locally from downloaded bytes and recalculated during verification.
- A successful result means the local files match the exact remote object versions read at
  verification time.
- It does not prove who uploaded the objects, dataset privacy, consent, licensing, provenance
  truthfulness, or legal compliance.
- A detached source manifest is not signed. Create a Dataset Passport to sign the local
  inventory and inspection evidence.
- Versioning is Public Alpha. It is not a substitute for independent backups.

The bucket should remain private. Supabase RLS policies apply to every version: a policy
allowing an object to be read also allows its noncurrent versions unless the policy explicitly
filters on `archived_at is null`. The CLI's service-role key bypasses RLS, so restrict access
to the key and the machine that stores it.
