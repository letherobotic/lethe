"""Standalone recipient-side Dataset Passport verification CLI.

This entry point lets a recipient verify a Passport without invoking the
dataset inspection, scanning, remediation, or Passport creation commands.
It uses the same audited verification primitives shipped by the Lethe package.
"""

import json
from pathlib import Path

import typer

from lethe.passport.acceptance import evaluate_acceptance
from lethe.passport.verifier import verify_passport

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
    ),  # noqa: B008
    profile_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--profile",
        "-p",
        help="Optional buyer acceptance profile JSON.",
    ),  # noqa: B008
    report_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--report",
        help="Exact inspection report bound into the Passport.",
    ),  # noqa: B008
    source_manifest: Path | None = typer.Option(  # noqa: B008
        None,
        "--source-manifest",
        help="Detached source manifest bound into the Passport.",
    ),  # noqa: B008
    remediation_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--remediation-dir",
        help="Verified remediation output bound into the Passport.",
    ),  # noqa: B008
    output_file: Path | None = typer.Option(  # noqa: B008
        None,
        "--output",
        "-o",
        help="Optional path for the machine-readable verification report.",
    ),  # noqa: B008
) -> None:
    """Verify signature, dataset integrity and optional buyer requirements."""
    try:
        verification = verify_passport(
            passport_file,
            dataset,
            public_key,
            report_path=report_file,
            source_manifest_path=source_manifest,
            remediation_output_dir=remediation_dir,
        )

        acceptance = None
        if profile_file is not None:
            profile = json.loads(profile_file.read_text(encoding="utf-8"))
            if not isinstance(profile, dict):
                raise ValueError("Acceptance profile root must be a JSON object.")
            if verification.get("status") == "INTACT":
                acceptance = evaluate_acceptance(
                    {"payload": _read_passport_payload(passport_file)},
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

        result = {
            "report_schema": "lethe-verification-report-1",
            "verifier": "lethe-passport-verify",
            "decision": decision,
            "verification": verification,
            "acceptance": acceptance,
            "trust_boundary": (
                "The public key must be obtained through an independent trusted channel. "
                "A valid signature authenticates the signed payload relative to that key; "
                "it does not prove the signer's real-world identity, consent, legal rights, "
                "privacy, or regulatory compliance. Acceptance is evaluated only against "
                "the supplied buyer profile."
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


def _read_passport_payload(passport_file: Path) -> dict:
    """Read the payload for policy evaluation; cryptographic verification happens first."""
    passport = json.loads(passport_file.read_text(encoding="utf-8"))
    if not isinstance(passport, dict) or not isinstance(passport.get("payload"), dict):
        raise ValueError("Passport must contain a JSON payload object.")
    return passport["payload"]


if __name__ == "__main__":
    app()
