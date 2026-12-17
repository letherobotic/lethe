"""Standalone recipient-side Dataset Passport verification CLI.

This entry point lets a recipient verify a Passport without invoking the
dataset inspection, scanning, remediation, or Passport creation commands.
It uses the same verification primitives shipped by the Lethe package.
"""

import json
from pathlib import Path

import typer

from lethe.passport.acceptance import evaluate_acceptance
from lethe.passport.verifier import verify_passport_data
from lethe.trust import verify_passport_identity

app = typer.Typer(
    name="lethe-passport-verify",
    help="Verify a signed Lethe Dataset Passport as a recipient.",
    no_args_is_help=True,
)


@app.command()
def verify(
    passport_file: Path,
    dataset: Path,
    public_key: Path = typer.Option(  # noqa: B008
        ...,
        "--pubkey",
        "-k",
        help="Trusted Ed25519 public key obtained independently from the signer.",
    ),
    profile_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--profile",
        "-p",
        help="Optional buyer acceptance profile JSON.",
    ),
    report_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--report",
        help="Exact inspection report bound into the Passport.",
    ),
    source_manifest: Path | None = typer.Option(  # noqa: B008
        None,
        "--source-manifest",
        help="Detached source manifest bound into the Passport.",
    ),
    remediation_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--remediation-dir",
        help="Verified remediation output bound into the Passport.",
    ),
    trust_registry_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--trust-registry",
        help="Root-signed provider trust registry distributed independently of the Passport.",
    ),
    registry_root_key: Path | None = typer.Option(  # noqa: B008
        None,
        "--registry-root",
        help="Pinned Ed25519 public key for the trust-registry authority.",
    ),
    output_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--output",
        "-o",
        help="Optional path for the machine-readable verification report.",
    ),
) -> None:
    """Verify signature, dataset integrity and optional buyer requirements."""
    try:
        try:
            passport_data = json.loads(passport_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            passport_data = None
            verification = {"status": "INVALID_PASSPORT", "message": str(exc)}
        else:
            verification = verify_passport_data(
                passport_data,
                dataset,
                public_key,
                report_path=report_file,
                source_manifest_path=source_manifest,
                remediation_output_dir=remediation_dir,
            )

        trust = None
        if (trust_registry_file is None) != (registry_root_key is None):
            raise ValueError("--trust-registry and --registry-root must be supplied together.")
        if trust_registry_file is not None and registry_root_key is not None:
            try:
                registry = json.loads(trust_registry_file.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                trust = {"status": "REGISTRY_INVALID", "message": str(exc)}
            else:
                trust = verify_passport_identity(
                    passport_data,
                    registry,
                    registry_root_key,
                ) if verification.get("status") == "INTACT" else {
                    "status": "IDENTITY_NOT_CHECKED",
                    "message": "Passport signature and inventory must verify before identity is evaluated.",
                }

        acceptance = None
        if profile_file is not None:
            profile = json.loads(profile_file.read_text(encoding="utf-8"))
            if not isinstance(profile, dict):
                raise ValueError("Acceptance profile root must be a JSON object.")
            if verification.get("status") == "INTACT":
                acceptance = evaluate_acceptance(
                    passport_data,
                    verification,
                    profile,
                )
            else:
                acceptance = {
                    "profile_id": profile.get("profile_id"),
                    "decision": "REJECTED",
                    "checks": [{
                        "check": "passport_signature_and_inventory",
                        "status": "FAIL",
                        "detail": "Buyer checks were skipped because Passport verification did not succeed.",
                    }],
                }

        if acceptance is not None:
            decision = acceptance["decision"]
        else:
            decision = "VERIFIED" if verification.get("status") == "INTACT" else "REJECTED"
        if trust is not None and trust.get("status") != "TRUSTED":
            decision = "REJECTED"

        result = {
            "report_schema": "lethe-verification-report-1",
            "verifier": "lethe-passport-verify",
            "decision": decision,
            "verification": verification,
            "trust": trust,
            "acceptance": acceptance,
            "trust_boundary": (
                "The public key must be obtained through an independent trusted channel. "
                "A valid signature authenticates the signed payload relative to that key; "
                "it does not prove the signer's real-world identity, consent, legal rights, "
                "privacy, or regulatory compliance. When a trust registry is supplied, its "
                "root public key must be pinned independently; provider identity is only as "
                "reliable as the registry authority's enrolment and revocation process. "
                "Acceptance is evaluated only against the supplied buyer profile."
            ),
        }
        serialized = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False)
        if output_file is not None:
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(serialized + "\n", encoding="utf-8")
        typer.echo(serialized)
        if decision not in {"VERIFIED", "ACCEPTED"}:
            raise typer.Exit(code=1)
    except typer.Exit:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        typer.echo(f"Verification could not be completed: {exc}", err=True)
        raise typer.Exit(code=2) from exc


if __name__ == "__main__":
    app()
