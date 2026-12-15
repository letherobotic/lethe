# Standalone Dataset Passport Verifier

The `lethe-passport-verify` command is a recipient-side entry point for checking a signed Dataset Passport. It does not create Passports, scan media, or remediate datasets.

## Install

Install the package from a trusted source in a clean Python 3.11+ environment:

```bash
git clone https://github.com/letherobotic/lethe.git
cd lethe
python -m pip install .
```

For development from a checkout:

```bash
python -m pip install -e .
```

## Verify a Passport

The recipient needs:
- the signed Passport JSON file;
- the exact dataset revision being evaluated;
- the signer's trusted Ed25519 public key, obtained independently;
- any detached evidence files explicitly bound by the Passport.

```bash
lethe-passport-verify verify ./passport.json ./dataset \
  --pubkey ./trusted-signer-public.pem
```

The command emits a machine-readable JSON report. It returns exit code:
- `0`: cryptographic and inventory verification succeeded (`VERIFIED`), or all supplied buyer-profile checks passed (`ACCEPTED`);
- `1`: evidence failed, was modified, was not trusted, or the buyer profile requires review/rejects the dataset;
- `2`: the verification request could not be processed (for example, malformed profile input or inaccessible files).

## Apply a buyer acceptance profile

```bash
lethe-passport-verify verify ./passport.json ./dataset \
  --pubkey ./trusted-signer-public.pem \
  --profile ./buyer-profile.json \
  --output ./verification-report.json
```

The profile schema is documented in [External Dataset Acceptance](external-acceptance.md). The evaluator always enforces the cryptographic signature and inventory baseline, even if the profile omits that check.

## Verify detached evidence

If the Passport binds a scan report, Supabase source manifest, or remediation output, provide the exact corresponding evidence:

```bash
lethe-passport-verify verify ./passport.json ./dataset \
  --pubkey ./trusted-signer-public.pem \
  --report ./scan-report.json \
  --source-manifest ./source-manifest.json \
  --remediation-dir ./remediation-output
```

Only provide evidence that is actually bound by the Passport. A missing required artifact or an unexpected artifact causes verification to fail.

## Trust model and limitations

- Obtain the trusted public key independently (for example, through a buyer-controlled trust registry or a verified organizational channel). A key distributed only alongside the Passport is not an independent trust anchor.
- A valid Ed25519 signature proves that the signed payload matches the signature under the supplied public key. It does not prove the signer's real-world identity, authority, or legal rights.
- Dataset inventory verification checks the exact file set and SHA-256 content hashes represented by the Passport.
- Provenance, license, consent, and usage-policy fields remain signed declarations. The verifier does not independently establish their truth or legal sufficiency.
- A buyer-profile result is a technical assessment against that supplied profile, not a universal certification or an automatic purchasing decision.
- This CLI is a separate recipient workflow, but currently reuses the verification implementation shipped in the Lethe package. It is not yet a separately maintained, implementation-independent verifier.

For an independent implementation, publish a versioned Passport specification and test vectors, then validate them with a second implementation maintained outside the Lethe codebase.
