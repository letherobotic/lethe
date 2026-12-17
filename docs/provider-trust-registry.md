# Provider Trust Registry

## Purpose and trust boundary

The provider trust registry binds a stable `provider_id` to one or more Ed25519
signing keys. The registry is signed by a registry authority's Ed25519 root key.
A recipient verifies the registry with a root public key obtained and pinned
through an independent channel, then checks that the Passport's
`payload.provider_id` and `signature.key_id` appear together in that registry.

This is an offline trust mechanism. Lethe does not operate a global identity
authority and does not independently establish that a provider is a real-world
legal entity. The registry authority must perform its own provider enrolment
and identity checks. A valid registry signature proves that the pinned
authority signed the provider/key association; it does not prove that the
authority performed adequate due diligence.

## Registry payload

The registry payload schema is `lethe-provider-trust-registry-1`:

```json
{
  "schema": "lethe-provider-trust-registry-1",
  "registry_id": "physical-ai-provider-registry-2026-01",
  "issued_at": "2026-12-17T00:00:00Z",
  "expires_at": "2027-03-17T00:00:00Z",
  "providers": [
    {
      "provider_id": "urn:lethe:provider:example",
      "display_name": "Example Robotics Data",
      "keys": [
        {
          "key_id": "<sha256-of-raw-ed25519-public-key>",
          "public_key_pem": "<Ed25519 public key PEM>",
          "status": "active",
          "not_before": "2026-12-17T00:00:00Z",
          "not_after": "2027-12-17T00:00:00Z",
          "revoked_at": null
        }
      ]
    }
  ]
}
```

The key fingerprint is checked against the PEM key. Provider IDs and key
fingerprints must be unique within a registry. Every key has an explicit
validity interval. Revoked keys require a `revoked_at` timestamp.

## Create and sign a registry

1. Generate a dedicated registry-authority key pair. Keep the private key
   offline and separate from provider signing keys.
2. Obtain each provider's public key and perform the authority's provider
   enrolment checks.
3. Create the payload JSON using the schema above. Set a short expiry so
   recipients must refresh registry state regularly.
4. Sign it:

```bash
lethe keygen --output-dir ./registry-root
lethe-trust-registry sign ./registry-payload.json \
  --root-private-key ./registry-root/lethe-ed25519-private.pem \
  --output ./provider-trust-registry.json
```

For automation, pass `--password-file` with a protected file. The registry
private key should not be stored alongside provider keys or distributed to
providers.

Verify the signed registry:

```bash
lethe-trust-registry verify ./provider-trust-registry.json \
  --root-public-key ./registry-root/lethe-ed25519-public.pem
```

The recipient must obtain the root public key independently (for example,
through a verified organization website, contract package, or direct
administrative channel). Downloading the registry and its root key from the
same untrusted location does not establish trust.

## Bind provider identity into a Passport

Add a stable provider identifier to the claims JSON used when creating a
Passport:

```json
{
  "provider_id": "urn:lethe:provider:example",
  "provenance": {
    "provider": "Example Robotics Data",
    "acquisition_method": "consented teleoperation",
    "source_reference": "collection-batch-2026-12",
    "license_reference": "https://example.org/dataset-license"
  },
  "consent": {
    "status": "unknown"
  }
}
```

Then create the Passport as usual:

```bash
lethe passport create ./dataset \
  --private-key ./provider-keys/lethe-ed25519-private.pem \
  --claims ./claims.json \
  --output ./dataset-passport.json
```

The provider identifier is included in the signed payload. It cannot be
changed without invalidating the Passport signature.

## Recipient verification

The buyer receives the dataset, Passport, provider's public key, the trust
registry and the registry authority's independently pinned root public key.
The existing public-key verification remains required. Add the registry
checks:

```bash
lethe-passport-verify verify ./dataset-passport.json ./dataset \
  --pubkey ./provider-public.pem \
  --trust-registry ./provider-trust-registry.json \
  --registry-root ./trusted-registry-root.pem
```

A successful identity result is `TRUSTED`. Unknown providers, unknown keys,
expired keys, revoked keys, invalid registry signatures and expired registries
are rejected. The Passport's own signature and dataset inventory must also
verify before the provider identity is evaluated.

## Rotation and revocation

To rotate a provider key, add the new public key with its own validity interval
and publish a newly signed registry. Keep the old key active only for the
period during which previously issued Passports are intended to remain
verifiable.

To revoke a key, publish a newly signed registry with that key's status set to
`revoked` and `revoked_at` populated. Recipients reject Passports signed by
that key. The registry is immutable evidence: changing any payload field
requires a new root signature.

Offline revocation has an unavoidable freshness limit. A recipient with an
old, still-unexpired registry cannot know that a newer registry has revoked a
key. Buyers should enforce a maximum registry age, refresh the registry before
acceptance, and retain the exact registry version used for each decision.
Registry expiry limits stale trust data but cannot provide instantaneous global
revocation.

## Security boundaries

- The root public key is the trust anchor and must be pinned independently.
- The root private key is an authority secret; protect it offline.
- The registry authority's enrolment process determines whether provider names
  and IDs correspond to real-world organizations.
- A provider's self-declared `provider_id` is not trusted unless it matches
  the signed registry entry for the Passport signing key.
- Registry validity and key validity are checked against the verifier's local
  clock. Use a trustworthy system clock.
- This mechanism does not prove consent, data rights, scanner accuracy,
  anonymization, legal compliance or regulatory conformity.
- This is a first offline trust-registry implementation, not a public
  certificate authority, transparency log, online revocation service or
  Sigstore integration.
