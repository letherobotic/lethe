# Generic video ingestion and exhaustive scanning

## Manifest format

A generic video dataset is a directory containing a UTF-8 `manifest.json` with
`lethe_format` set to `video-folder`.

The legacy minimal manifest remains supported:

```json
{
  "lethe_format": "video-folder",
  "version": "0.1",
  "name": "optional label"
}
```

For large or mixed-source directories, use the optional `files` array to
explicitly define dataset membership:

```json
{
  "lethe_format": "video-folder",
  "version": "0.2",
  "name": "Physical AI video shard",
  "files": [
    "v2/clips/clip-a.mp4",
    "v2/clips/clip-b.mp4"
  ]
}
```

Paths are relative to the dataset root and use POSIX separators. Absolute paths,
parent traversal, duplicate entries, missing files, non-file entries and
symlinks are rejected. When `files` is present, the inventory contains the
manifest plus exactly the declared files; unrelated folders (for example,
download-client state or logs) are excluded. When `files` is absent, legacy
recursive inventory behavior is preserved.

The manifest is part of the inventory and therefore part of the inventory
digest and Dataset Passport binding. Do not edit it after scanning if you intend
to bind that scan report into a passport.

## Exhaustive frame mode

The default scan remains bounded sampling:

```powershell
lethe scan .\dataset --interval 2 --max-frames 30 --output .\out\scan.json
```

Use `--all-frames` to request every frame reported by each video container:

```powershell
lethe scan .\dataset --all-frames --faces --metadata --ocr on --output .\out\scan-all.json --markdown .\out\scan-all.md
```

In this mode:

- The scanner requires a positive frame count reported by the video container.
  A video without a reliable reported frame count is marked unreadable for
  exhaustive processing, with an explicit scan error.
- Every reported frame is decoded sequentially and passed to frame-quality and
  enabled face scanners.
- OCR also runs on every decoded frame; `--ocr-max-frames` does not cap OCR in
  exhaustive mode.
- LETHE checks for a decodable frame beyond the reported frame count and marks
  the video incomplete if the container count understates the stream.
- An early decode stop or failed frame retrieval makes sampling incomplete.
- Exhaustive frame processing can be CPU-intensive and may take substantially
  longer than bounded sampling.

The report distinguishes:

- overall decoded-frame coverage;
- face-detector frames examined;
- frame-quality frames examined;
- OCR frames examined.

A 100% frame count does not establish detector recall, OCR accuracy, visual
adequacy, privacy compliance or legal consent. Quality-limited frames still
make the overall scan incomplete.

## Report compatibility

The scan report schema advances to `0.6.0`. Older supported report schemas
remain readable. New coverage fields are additive and default to unknown when
loading older reports.
