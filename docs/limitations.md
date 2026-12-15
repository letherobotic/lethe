# Limitations and trust model

Lethe is an inspection and evidence tool. It is not a legal compliance certification.

- A scan can only report what its enabled scanners detect in the inspected content.
- Sampled video inspection is not exhaustive.
- A no-detections result does not prove that a dataset contains no personal information.
- YuNet is preferred when its checksum-verified model is installed; otherwise Lethe falls back
  to the offline Haar detector. Both can miss small, profile, occluded, masked or motion-blurred
  faces. Published model benchmarks are not a guarantee of recall on a specific robot dataset.
- Audio is detected as a stream only; speech content is not analysed.
- The initial Parquet scanner checks schema labels and selected string patterns in bounded batches. It does not infer identity from numeric trajectories or understand arbitrary numeric arrays. Motion/control columns are review signals, not proof of personal data.
- Depth maps, point clouds, meshes, 3D poses and geometry are not yet semantically inspected.
- Container metadata inspection records tag key names, not tag values.
- File paths in scan reports and passports are represented by salted identifiers. These are
  pseudonyms, not anonymization; common paths may be guessed because verification requires the
  salt to be public.
- The scan hashes the inventory before and after media inspection. This detects ordinary
  concurrent changes, but it is not an immutable snapshot and cannot detect a file changed and
  then restored byte-for-byte between checks.
- A file hash proves integrity relative to a recorded digest; it does not prove who created it.
- An Ed25519 signature proves that the corresponding private key signed a payload; it does not
  establish the signer's real-world identity or authority.
- A signed consent statement proves that the statement was signed, not that consent was genuinely
  obtained, informed, valid, or legally sufficient.
- A hash of a consent document binds the referenced bytes; it does not prove authenticity or
  legal effect.
- Consent, collection provenance, dataset licensing, and permission for a specific training use
  are distinct claims.

Lethe must preserve unknown and unavailable states. It must never convert missing evidence into
a positive verification result.
- Enhancement variants (low-light, sharpen, upscale, rotation) raise recall on some hard frames
  but guarantee nothing. Very small faces, heavy occlusion, masks, extreme angles and faces seen
  only as reflections in mirrors, glass or screens may still be missed.
- Frame-quality checks are simple heuristics. Bright white screens or documents can be flagged
  as glare, and dark but valid scenes as low light. A quality-limited video's negative results
  are explicitly unreliable; the reverse (good quality) does not make a negative result proof.
- OCR reads a bounded subset of sampled frames, and can miss small, stylised, low-resolution or
  partly hidden text. Pattern matches (phone, ID-like, plate-like) are heuristics: they produce
  false positives and false negatives, and there is no dedicated licence-plate detector.
- The HTML page verifies a signature only. It cannot check that dataset files are unchanged
  and it depends on the browser's WebCrypto support for Ed25519.


## Policy limitations

A YAML policy is a deterministic gate over the Scan Report; it is not an independent scanner. It can only evaluate evidence the configured scanners produced. A rule that checks OCR patterns is meaningful only when OCR actually ran. Face-count rules count detections across sampled frames, not unique individuals. Policy pass does not mean the dataset is private or legally cleared.

The policy file digest is included in the report, and the report hash is bound into the passport when supplied during passport creation. This proves which policy bytes and report were signed; it does not prove the policy was adequate or that the underlying detectors were accurate.

## Private-key protection

New private keys are encrypted with a passphrase, but encryption does not protect a key after it is unlocked in process memory. A passphrase file is plaintext and must be protected as a secret. Legacy unencrypted private keys remain supported for compatibility. Lethe does not currently integrate with HSMs, KMS, hardware tokens or a centralized key-rotation/revocation service.

## Timestamp and remote storage limitations

The passport created_at value comes from the local system clock and is not trusted time. The optional RFC 3161 command creates detached timestamp evidence over the exact passport bytes. Its validity depends on the selected TSA and trusted root bundle; it does not validate passport claims or dataset legality. The timestamp is not embedded in the passport, so passport and timestamp evidence must be retained together. Timestamping sends a cryptographic digest to the TSA, not the passport or dataset content.

Hugging Face Hub dataset download is supported through the optional `[hub]` extra. Lethe resolves a requested branch or tag to a commit SHA, downloads by that immutable SHA, and verifies the file set, sizes and Git blob IDs; Git LFS files are also checked against their advertised SHA-256. Later verification requires the exact commit SHA and a live metadata lookup. This proves consistency with metadata returned by Hugging Face Hub, not publisher identity or dataset legality.

S3 dataset downloads are supported through the optional `[s3]` extra. Lethe requires non-null S3 `VersionId` values, downloads the latest visible non-delete version of each object under the prefix, and records those versions in a detached manifest. It computes SHA-256 locally and checks S3 full-object SHA-256/SHA-1 checksums when available. `lethe s3 verify` re-reads the exact recorded remote versions and compares remote bytes with the local files. ETags are not treated as content hashes. A prefix listing is not an atomic multi-object snapshot; freeze writes during acquisition or use immutable prefixes. This proves byte equality with the selected object versions, not publisher identity, privacy, consent or licensing.


## External acceptance boundary

A valid Dataset Passport is not a universal declaration that a dataset is compliant or
ready for every buyer. It proves the integrity of the signed payload relative to a
trusted public key. The buyer must still assess signer trust, collection authority,
consent, license scope, privacy risk, applicable law and fitness for the intended use.

Buyer-defined acceptance profiles can make technical evidence requirements repeatable
and machine-readable. A passing profile means only that its configured checks passed.
It does not turn provider declarations into independently validated facts, and it
cannot compensate for incomplete scanner coverage or unsupported modalities.

JSON-LD exports for W3C PROV-O, ODRL 2.2 and explicitly declared DUO terms are implemented.
The current release has unit tests for its mapping structures but does not yet claim full
formal conformance: automated validation against pinned official contexts/ontology releases,
independent ODRL validation and DUO semantic suitability checks remain to be added. Do not
advertise full standards conformance until those validations and recipient interoperability
tests pass. DUO is primarily designed for human biomedical/genomics data-use conditions.
