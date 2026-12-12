# Hugging Face Hub datasets

Lethe can download public or authenticated Hugging Face **dataset** repositories into a local
directory. The downloader resolves the requested branch, tag or commit to an immutable commit SHA
before downloading. It then checks every downloaded file against the metadata for that exact Hub
commit before reporting success.

## Install

~~~bash
python -m pip install -e ".[hub]"
~~~

For private or gated repositories, authenticate using the standard Hugging Face CLI or provide
HF_TOKEN in the process environment. Do not put tokens in command arguments, source files, logs,
or the dataset directory. Lethe does not upload dataset contents.

## Download

~~~bash
lethe hub download lerobot/aloha_sim_insertion_human \
  --revision main \
  --output ./datasets/aloha_sim_insertion_human
~~~

The command resolves main to the current commit SHA, then passes that SHA—not the mutable
branch name—to the downloader. A successful result includes resolved_commit, file count,
destination and a sidecar manifest named <destination>.lethe-hub.json.

Use the exact commit SHA for reproducible reruns:

~~~bash
lethe hub download lerobot/aloha_sim_insertion_human \
  --revision 0123456789abcdef0123456789abcdef01234567 \
  --output ./datasets/aloha-pinned
~~~

The example SHA above is a placeholder; use the SHA returned by your own download.

The destination must be new or empty. Lethe refuses to merge a Hub snapshot into an existing
directory because stale files could otherwise be mistaken for part of the pinned dataset.

## Verify later

Use the exact 40-character commit SHA recorded by the download:

~~~bash
lethe hub verify lerobot/aloha_sim_insertion_human ./datasets/aloha_sim_insertion_human \
  --revision <commit-sha>
~~~

Verification re-queries Hub metadata for that immutable commit and checks the local file set,
file sizes and Git blob IDs. For Git LFS objects, it additionally checks the upstream LFS SHA-256.
Lethe also calculates SHA-256 for every local file so the values can be retained in evidence.

A branch or tag is rejected by hub verify: verification must target the immutable commit SHA.
If the repository or revision is unavailable, or any file differs, verification fails.

## What the checks prove

- The downloaded file set matches the file list advertised by the pinned Hub commit.
- Every file has the advertised byte size.
- Regular Git files match their Git blob SHA-1; Git LFS objects match their advertised SHA-256 digest.
- Local SHA-256 digests are included in the sidecar manifest for later inventory and passport
  workflows.

This is integrity relative to the metadata returned by Hugging Face Hub. It is not an independent
proof that the dataset publisher is trustworthy, that the dataset is private, that consent was
obtained, or that the license permits a particular use. Authentication controls access; it does
not change these trust boundaries.

## Operational notes

- The Hub client uses its standard cache and authentication mechanisms. Temporary local download
  metadata under .cache/huggingface is removed from the final dataset directory after a
  successful download so the directory contains the dataset files only.
- The sidecar manifest is written beside the dataset, not inside it. It is not signed by itself;
  create a Dataset Passport to sign the local inventory and inspection evidence.
- Lethe downloads a complete local snapshot. Remote streaming, partial file selection and S3 are
  not part of this integration.
- The Hugging Face repository is treated as a dataset repository (repo_type="dataset"), not a
  model or Space repository.
