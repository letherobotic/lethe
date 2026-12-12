# Security Policy

## Supported versions

Security fixes are developed against the latest code on the `main` branch. Users should upgrade to the latest reviewed release when one is available.

## Reporting a vulnerability

Please do not disclose suspected vulnerabilities in public issues, discussions or pull requests.

Use GitHub's **Report a vulnerability** feature in the repository's Security tab to contact the maintainers privately. Include:

- A concise description and potential impact.
- Affected versions, files or components.
- Reproduction steps or a minimal proof of concept that does not expose real personal data, credentials or private datasets.
- Any suggested mitigation.

If private vulnerability reporting is unavailable, contact the maintainers privately through their GitHub profile and request a secure reporting channel. Do not send credentials, private keys, personal recordings or private datasets.

## Response and disclosure

The maintainers will acknowledge reports as soon as reasonably possible, assess severity and coordinate a fix and disclosure timeline with the reporter. Please allow time for investigation and remediation before publishing technical details.

No fixed response-time or remediation-time guarantee is made.

## Scope and safe testing

- Test only repositories, datasets and systems you own or are explicitly authorized to assess.
- Avoid destructive testing, service disruption and access to data belonging to others.
- Use synthetic or redacted data in reproduction steps.
- Do not publish an exploit before maintainers have had a reasonable opportunity to investigate.

## Security-sensitive areas

Please pay particular attention to dataset path handling and symlinks, archive and media parsing, cryptographic key handling, Passport parsing and canonicalization, accidental disclosure in reports, and dependency/model downloads.

## Secret handling

If a credential is exposed, revoke or rotate it immediately. Removing it from the latest commit is not sufficient: exposed credentials must be treated as compromised, and affected Git history and downstream copies should be assessed.
