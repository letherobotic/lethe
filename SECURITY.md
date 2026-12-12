# Security Policy

## Supported versions

Security fixes are currently developed against the latest version on the `main` branch. Until a formal release-support policy is published, do not assume older releases receive security updates.

## Reporting a vulnerability

Please do not report exploitable vulnerabilities in public GitHub issues, discussions, or pull requests.

Use GitHub's **Report a vulnerability** option in the repository's Security tab if it is available. If private vulnerability reporting is not enabled, contact a repository maintainer privately through their GitHub profile and ask for a secure reporting channel.

Include, where possible:
- A concise description and potential impact.
- Affected version, commit, operating system, and Python version.
- Reproduction steps or a proof of concept that does not expose real personal data.
- Any suggested mitigation.

Please allow maintainers reasonable time to investigate and coordinate a fix before public disclosure. Do not include real datasets, personal recordings, credentials, private keys, or unredacted scan outputs in a report.

## Security-sensitive areas

Please pay particular attention to:
- Dataset path handling and symlink behavior.
- Archive and media parsing.
- Cryptographic key generation, storage, and signature verification.
- Passport parsing and canonicalization.
- Privacy scan reports and accidental disclosure of raw paths or values.
- Dependency and model downloads, including integrity verification.

Lethe is a security and evidence tool, but its output is bounded by the formats, detectors, sampling strategy, and declarations actually inspected. A valid passport is not a guarantee that a dataset is safe, lawful, private, or consented.
