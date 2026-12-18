"""Command-line interface for Lethe."""

import getpass
import hashlib
import json
from pathlib import Path
from typing import Any, Literal

import typer

from lethe import __version__, telemetry
from lethe.core.errors import LetheError, PassportError
from lethe.crypto.signing import generate_keypair
from lethe.dataset import detect_dataset
from lethe.inventory import build_inventory, hash_file
from lethe.passport import create_passport, verify_passport
from lethe.passport.acceptance import evaluate_acceptance
from lethe.passport.models import DatasetPassport
from lethe.policy import evaluate_policy, load_policy
from lethe.remediation import create_remediation
from lethe.scan import SamplingPolicy, ScanReport, render_html, render_markdown, run_scan
from lethe.scan.assessment import render_assessment_html
from lethe.scan.faces import YUNET_MODEL_SHA256, download_yunet_model
from lethe.studio import build_studio
from lethe.verification import verify_remediation

app = typer.Typer(
    name="lethe",
    help="Inspect Physical AI datasets and record privacy, provenance, and integrity evidence.",
    no_args_is_help=True,
)
passport_app = typer.Typer(help="Create and manage signed Dataset Passports.")
model_app = typer.Typer(help="Download and manage optional, checksum-verified detection models.")
hub_app = typer.Typer(help="Download and verify datasets from Hugging Face Hub.")
s3_app = typer.Typer(help="Download and verify version-pinned S3 datasets.")
supabase_app = typer.Typer(help="Download and verify version-pinned Supabase Storage datasets.")
telemetry_app = typer.Typer(help="Manage optional, privacy-preserving usage telemetry.")
app.add_typer(passport_app, name="passport")
app.add_typer(model_app, name="model")
app.add_typer(hub_app, name="hub")
app.add_typer(s3_app, name="s3")
app.add_typer(supabase_app, name="supabase")
app.add_typer(telemetry_app, name="telemetry")


@app.callback()
def telemetry_hook(ctx: typer.Context) -> None:
    """Send a minimal command event only when the user has opted in."""
    if ctx.invoked_subcommand and ctx.invoked_subcommand != "telemetry":
        telemetry.emit("command_invoked", ctx.invoked_subcommand)


@telemetry_app.command("enable")
def telemetry_enable(
    endpoint: str = typer.Option(..., "--endpoint", help="Supabase telemetry Edge Function HTTPS URL."),
    anon_key: str = typer.Option(..., "--anon-key", help="Supabase publishable/anon key; never use the service-role key."),
    confirm: bool = typer.Option(False, "--confirm", help="Confirm that you have read docs/telemetry.md and agree to opt in."),
) -> None:
    """Explicitly enable anonymous, minimal usage telemetry."""
    if not confirm:
        typer.echo("Read docs/telemetry.md, then repeat with --confirm to enable telemetry.", err=True)
        raise typer.Exit(code=2)
    try:
        path = telemetry.enable(endpoint, anon_key)
    except (OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"Telemetry enabled. Local configuration: {path}")
    typer.echo("You can disable it at any time with: lethe telemetry disable")


@telemetry_app.command("disable")
def telemetry_disable() -> None:
    """Disable telemetry and remove its local configuration."""
    removed = telemetry.disable()
    typer.echo("Telemetry disabled." if removed else "Telemetry was already disabled.")


@telemetry_app.command("status")
def telemetry_status() -> None:
    """Show whether optional telemetry is enabled on this installation."""
    typer.echo("enabled" if telemetry.status() else "disabled")


@app.command()
def version() -> None:
    """Print the installed Lethe version."""
    typer.echo(__version__)


@app.command()
def inspect(dataset: Path) -> None:
    """Detect a supported dataset and print its metadata summary as JSON."""
    try:
        descriptor = detect_dataset(dataset)
    except LetheError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(descriptor.to_dict(), indent=2, sort_keys=True))


@app.command()
def inventory(
    dataset: Path,
    hash_files: bool = typer.Option(True, "--hash/--no-hash", help="Compute SHA-256 for each file."),
) -> None:
    """List dataset files and optionally compute SHA-256 digests."""
    try:
        descriptor = detect_dataset(dataset)
        entries = build_inventory(descriptor.root, hash_files=hash_files)
    except (LetheError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    payload = {
        "dataset": descriptor.to_dict(),
        "file_count": len(entries),
        "total_size_bytes": sum(entry.size_bytes for entry in entries),
        "files": [entry.to_dict() for entry in entries],
    }
    typer.echo(json.dumps(payload, indent=2, sort_keys=True))


@app.command()
def keygen(
    output_dir: Path = typer.Option(Path("./lethe-keys"), "--output-dir", "-o"),  # noqa: B008
    password_file: Path | None = typer.Option(None, "--password-file", help="Read passphrase from a protected file."),  # noqa: B008
) -> None:
    """Generate an Ed25519 key pair with an encrypted private key."""
    private_path = output_dir / "lethe-ed25519-private.pem"
    public_path = output_dir / "lethe-ed25519-public.pem"
    try:
        password = password_file.read_text(encoding="utf-8").rstrip("\r\n").encode() if password_file else getpass.getpass("Private key passphrase (min 12 characters): ").encode()
        if len(password) < 12:
            raise PassportError("Passphrase must contain at least 12 characters")
        if not password_file and getpass.getpass("Confirm passphrase: ").encode() != password:
            raise PassportError("Passphrases do not match")
        key_id = generate_keypair(private_path, public_path, password)
    except PassportError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps({
        "private_key": str(private_path),
        "public_key": str(public_path),
        "key_id": key_id,
        "encryption": "Encrypted PEM; protect the passphrase separately.",
    }, indent=2))


@passport_app.command("create")
def passport_create(
    dataset: Path,
    private_key: Path = typer.Option(..., "--private-key", "-k"),  # noqa: B008
    output: Path = typer.Option(Path("lethe-passport.json"), "--output", "-o"),  # noqa: B008
    report: Path | None = typer.Option(None, "--report", help="Optional existing inspection report to hash."),  # noqa: B008
    claims: Path | None = typer.Option(None, "--claims", help="Optional JSON file with provenance, consent, ODRL and DUO declarations."),  # noqa: B008
    password_file: Path | None = typer.Option(None, "--password-file", help="Read private-key passphrase from a protected file."),  # noqa: B008
    source_manifest: Path | None = typer.Option(None, "--source-manifest", help="Bind a detached Supabase source manifest into the signed passport."),  # noqa: B008
    remediation_dir: Path | None = typer.Option(None, "--remediation-dir", help="Bind verified remediation output into Dataset Passport v2."),  # noqa: B008
) -> None:
    """Create a signed passport for a dataset."""
    try:
        resolved_dataset = dataset.expanduser().resolve(strict=True)
        resolved_output = output.expanduser().resolve()
        if resolved_output == resolved_dataset or resolved_dataset in resolved_output.parents:
            raise PassportError("Passport output must be outside the dataset directory")
        key_password = password_file.read_text(encoding="utf-8").rstrip("\r\n").encode() if password_file else getpass.getpass("Private key passphrase: ").encode()
        result = create_passport(dataset, private_key, report_path=report, claims_path=claims, private_key_password=key_password, source_manifest_path=source_manifest, remediation_output_dir=remediation_dir)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"Created Dataset Passport: {output}")
    typer.echo(f"Passport ID: {result.payload.passport_id}")
    summary = result.payload.inspection.summary
    if summary is not None:
        typer.echo(f"Inspection: {result.payload.inspection.status} ({summary.overall})")


@passport_app.command("assess")
def passport_assess(
    passport_file: Path,
    dataset: Path,
    public_key: Path = typer.Option(..., "--pubkey", "-k", help="Trusted Ed25519 public key obtained independently."),  # noqa: B008
    profile_file: Path = typer.Option(..., "--profile", "-p", help="Buyer-defined acceptance profile JSON."),  # noqa: B008
    report: Path | None = typer.Option(None, "--report", help="Exact Scan Report bound into the passport."),  # noqa: B008
    source_manifest: Path | None = typer.Option(None, "--source-manifest", help="Detached source manifest bound into the passport."),  # noqa: B008
    remediation_dir: Path | None = typer.Option(None, "--remediation-dir", help="Verified remediation output bound into the passport."),  # noqa: B008
) -> None:
    """Verify a signed passport and evaluate it against a buyer acceptance profile."""
    try:
        passport = json.loads(passport_file.read_text(encoding="utf-8"))
        profile = json.loads(profile_file.read_text(encoding="utf-8"))
        verification = verify_passport(
            passport_file,
            dataset,
            public_key,
            report_path=report,
            source_manifest_path=source_manifest,
            remediation_output_dir=remediation_dir,
        )
        result = evaluate_acceptance(passport, verification, profile)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, LetheError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))
    if result["decision"] != "ACCEPTED":
        raise typer.Exit(code=1)


@passport_app.command("export")
def passport_export(
    passport_file: Path,
    format: Literal["prov-o", "odrl", "duo", "all"] = typer.Option(
        ..., "--format", help="Standards representation to export."
    ),
    output: Path = typer.Option(  # noqa: B008
        Path("lethe-export.jsonld"), "--output", "-o",
        help="Output file, or output directory when --format all.",
    ),
) -> None:
    """Export signed passport declarations as PROV-O, ODRL or DUO JSON-LD."""
    from lethe.passport.exports import export_all, export_duo, export_odrl, export_prov_o

    try:
        passport = json.loads(passport_file.read_text(encoding="utf-8"))
        DatasetPassport.model_validate(passport)
        exporters = {
            "prov-o": export_prov_o,
            "odrl": export_odrl,
            "duo": export_duo,
        }
        if format == "all":
            output.mkdir(parents=True, exist_ok=True)
            exported = export_all(passport)
            for name, document in exported.items():
                target = output / f"lethe-{name}.jsonld"
                target.write_text(
                    json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                typer.echo(f"{name}: {target}")
        else:
            document = exporters[format](passport)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            typer.echo(f"Exported {format}: {output}")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        typer.echo(f"Export failed: {exc}", err=True)
        raise typer.Exit(code=2) from exc


@passport_app.command("timestamp")
def passport_timestamp(
    passport_file: Path,
    tsa_url: str = typer.Option(..., "--tsa-url", help="HTTPS RFC 3161 Time-Stamp Authority endpoint."),
    output: Path = typer.Option(Path("lethe-passport.tsr.json"), "--output", "-o"),  # noqa: B008
    ca_bundle: Path | None = typer.Option(None, "--ca-bundle", help="PEM bundle of trusted TSA root certificates; defaults to certifi roots."),  # noqa: B008
    timeout: float = typer.Option(30.0, "--timeout", min=1.0, max=120.0),
) -> None:
    """Obtain an RFC 3161 trusted timestamp over the exact passport file bytes."""
    try:
        from lethe.passport.timestamping import create_timestamp

        result = create_timestamp(
            passport_file, output, tsa_url, ca_bundle=ca_bundle, timeout=timeout
        )
    except ImportError as exc:
        typer.echo(
            'Timestamping dependencies are missing. Install with: pip install -e ".[timestamp]"',
            err=True,
        )
        raise typer.Exit(code=2) from exc
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@passport_app.command("verify-timestamp")
def passport_verify_timestamp(
    passport_file: Path,
    timestamp_file: Path,
    ca_bundle: Path | None = typer.Option(None, "--ca-bundle", help="PEM bundle of trusted TSA root certificates; defaults to certifi roots."),  # noqa: B008
) -> None:
    """Verify RFC 3161 timestamp evidence against trusted TSA roots and passport bytes."""
    try:
        from lethe.passport.timestamping import verify_timestamp

        result = verify_timestamp(passport_file, timestamp_file, ca_bundle=ca_bundle)
    except ImportError as exc:
        typer.echo(
            'Timestamp verification dependencies are missing. Install with: pip install -e ".[timestamp]"',
            err=True,
        )
        raise typer.Exit(code=2) from exc
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command()
def scan(
    dataset: Path,
    output: Path = typer.Option(Path("lethe-report.json"), "--output", "-o"),  # noqa: B008
    events_jsonl: Path | None = typer.Option(  # noqa: B008
        None, "--events-jsonl", help="Stream every detection event to a complete JSONL sidecar."
    ),
    markdown: Path | None = typer.Option(None, "--markdown", help="Also write a Markdown report."),  # noqa: B008
    interval: float = typer.Option(2.0, "--interval", help="Seconds between sampled frames."),
    max_frames: int = typer.Option(30, "--max-frames", help="Maximum sampled frames per video."),
    faces: bool = typer.Option(True, "--faces/--no-faces", help="Run face detection."),
    metadata: bool = typer.Option(True, "--metadata/--no-metadata", help="Inspect containers."),
    face_model: Literal["auto", "haar", "yunet"] = typer.Option(
        "auto", "--face-model", help="auto prefers installed YuNet, otherwise Haar."
    ),
    face_model_path: Path | None = typer.Option(  # noqa: B008
        None, "--face-model-path", help="Path to the pinned YuNet ONNX model."
    ),
    html_output: Path | None = typer.Option(None, "--html", help="Also write a self-contained HTML report."),  # noqa: B008
    robust: bool = typer.Option(True, "--robust/--no-robust", help="Retry face detection on enhanced/rotated frames (low light, blur, small faces, sideways cameras)."),
    ocr: Literal["auto", "on", "off"] = typer.Option("auto", "--ocr", help="OCR for on-screen/in-scene text: auto runs it when the [ocr] extra is installed."),
    ocr_max_frames: int = typer.Option(
        8, "--ocr-max-frames", help="Maximum OCR frames per video; ignored with --all-frames."
    ),
    all_frames: bool = typer.Option(
        False, "--all-frames", help="Decode and inspect every reported frame; requires a reliable frame count."
    ),
    fail_on_findings: bool = typer.Option(False, "--fail-on-findings", help="Exit 3 on findings."),
    tabular: bool = typer.Option(True, "--tabular/--no-tabular", help="Inspect LeRobot Parquet data (requires the parquet extra)."),
    policy_file: Path | None = typer.Option(None, "--policy", help="Apply a YAML policy and embed the result in the report."),  # noqa: B008
) -> None:
    """Inspect videos and write a Scan Report without storing media.

    Use --all-frames to disable frame subsampling. In this mode OCR also runs
    on every decoded frame and requires a reliable container frame count.
    """
    try:
        resolved = dataset.expanduser().resolve(strict=True)
        for target in (output, markdown, html_output, events_jsonl):
            if target is None:
                continue
            path = target.expanduser().resolve()
            if path == resolved or resolved in path.parents:
                raise PassportError("Report outputs must be outside the dataset directory")
        output_paths = [
            target.expanduser().resolve()
            for target in (output, markdown, html_output, events_jsonl)
            if target is not None
        ]
        if len(output_paths) != len(set(output_paths)):
            raise ValueError("Report, Markdown, HTML, and JSONL outputs must use different paths.")
        policy = SamplingPolicy(
            interval_seconds=interval,
            min_frames_per_video=min(3, max_frames),
            max_frames_per_video=max_frames,
            all_frames=all_frames,
        )

        def progress(number: int, total: int, name: str) -> None:
            typer.echo(f"[{number}/{total}] {name}", err=True)

        if events_jsonl is None:
            report = run_scan(
                dataset, policy=policy, faces=faces, metadata=metadata, face_model=face_model,
                face_model_path=face_model_path, progress=progress, tabular=tabular,
                robust=robust, text=ocr, ocr_max_frames=ocr_max_frames,
            )
        else:
            events_jsonl.parent.mkdir(parents=True, exist_ok=True)
            temporary_events = events_jsonl.with_name(events_jsonl.name + ".tmp")
            event_digest = hashlib.sha256()
            event_count = 0

            try:
                with temporary_events.open("wb") as stream:
                    def write_event(event: Any) -> None:
                        nonlocal event_count
                        line = (event.model_dump_json() + "\n").encode("utf-8")
                        stream.write(line)
                        event_digest.update(line)
                        event_count += 1

                    report = run_scan(
                        dataset,
                        policy=policy,
                        faces=faces,
                        metadata=metadata,
                        face_model=face_model,
                        face_model_path=face_model_path,
                        progress=progress,
                        tabular=tabular,
                        robust=robust,
                        text=ocr,
                        ocr_max_frames=ocr_max_frames,
                        event_callback=write_event,
                    )
                    if report.events_total_count != event_count:
                        raise OSError("JSONL event count does not match the scan report.")
                    stream.flush()
                temporary_events.replace(events_jsonl)
            except Exception:
                temporary_events.unlink(missing_ok=True)
                raise
            report = report.model_copy(update={
                "events_jsonl_export": {
                    "file_name": events_jsonl.name,
                    "event_count": event_count,
                    "sha256": event_digest.hexdigest(),
                }
            })
        if policy_file is not None:
            scan_policy = load_policy(policy_file)
            evaluation = evaluate_policy(report, scan_policy)
            evaluation["policy_sha256"] = hash_file(policy_file)
            report = report.model_copy(update={"policy_evaluation": evaluation})
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        if markdown is not None:
            markdown.parent.mkdir(parents=True, exist_ok=True)
            markdown.write_text(render_markdown(report), encoding="utf-8")
        if html_output is not None:
            html_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.write_text(
                render_html(report, report_sha256=hash_file(output)), encoding="utf-8"
            )
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps({
        "report": str(output),
        "summary": report.summary.model_dump(mode="json"),
        "policy": report.policy_evaluation,
    }, indent=2, sort_keys=True))
    if report.policy_evaluation is not None and not report.policy_evaluation["passed"]:
        raise typer.Exit(code=4)
    if fail_on_findings and report.summary.overall == "findings_detected":
        raise typer.Exit(code=3)


@app.command()
def report(
    report_file: Path,
    html_output: Path | None = typer.Option(None, "--html", help="Write a self-contained HTML report instead of printing Markdown."),  # noqa: B008
    passport_file: Path | None = typer.Option(None, "--passport", help="Embed this passport for in-browser signature verification (with --html)."),  # noqa: B008
) -> None:
    """Render a Scan Report as Markdown, or as a self-contained HTML page with --html."""
    try:
        parsed = ScanReport.model_validate_json(report_file.read_text(encoding="utf-8"))
        passport = None
        if passport_file is not None:
            if html_output is None:
                raise ValueError("--passport requires --html")
            passport = DatasetPassport.model_validate_json(
                passport_file.read_text(encoding="utf-8")
            )
        if html_output is not None:
            html_output.parent.mkdir(parents=True, exist_ok=True)
            html_output.write_text(
                render_html(parsed, passport=passport, report_sha256=hash_file(report_file)),
                encoding="utf-8",
            )
            typer.echo(f"Wrote {html_output}")
            return
    except (OSError, ValueError) as exc:
        typer.echo(f"Error: invalid input: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(render_markdown(parsed))


@app.command()
def assessment(
    report_file: Path,
    organization: str = typer.Option(..., "--organization", help="Dataset owner or recipient organization."),
    dataset_name: str = typer.Option(..., "--dataset-name", help="Human-readable dataset name."),
    html_output: Path = typer.Option(Path("lethe-assessment.html"), "--html", "-o"),  # noqa: B008
    source_url: str | None = typer.Option(None, "--source-url", help="Public dataset source URL."),
    revision: str | None = typer.Option(None, "--revision", help="Immutable source revision or commit SHA."),
    passport_file: Path | None = typer.Option(None, "--passport", help="Optional signed Dataset Passport JSON."),  # noqa: B008
) -> None:
    """Create a recipient-specific assessment page from an existing Scan Report."""
    try:
        parsed = ScanReport.model_validate_json(report_file.read_text(encoding="utf-8"))
        passport = (
            DatasetPassport.model_validate_json(passport_file.read_text(encoding="utf-8"))
            if passport_file is not None else None
        )
        report_digest = hash_file(report_file)
        if passport is not None:
            signed_digest = passport.payload.inspection.report_sha256
            if signed_digest != report_digest:
                raise ValueError("Passport report hash does not match the supplied Scan Report")
        page = render_assessment_html(
            parsed,
            organization=organization,
            dataset_name=dataset_name,
            source_url=source_url,
            revision=revision,
            passport=passport,
            report_sha256=report_digest,
        )
        html_output.parent.mkdir(parents=True, exist_ok=True)
        html_output.write_text(page, encoding="utf-8")
    except (OSError, ValueError) as exc:
        typer.echo(f"Error: invalid assessment input: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"Wrote dataset assessment: {html_output}")


@app.command()
def demo(output_dir: Path = typer.Argument(Path("./lethe-demo"))) -> None:  # noqa: B008
    """Create a synthetic demo dataset and claims file (needs the [demo] extra)."""
    from lethe.demo import create_demo_dataset

    try:
        dataset = create_demo_dataset(output_dir)
    except (LetheError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"Demo dataset: {dataset}")
    typer.echo(f"Example claims: {output_dir / 'claims.json'}")
    typer.echo("Next: lethe scan, lethe keygen, lethe passport create, lethe verify (see README).")


@hub_app.command("download")
def hub_download(
    repo_id: str,
    output: Path = typer.Option(..., "--output", "-o", help="Empty destination directory for the dataset."),  # noqa: B008
    revision: str = typer.Option("main", "--revision", help="Hub branch, tag or commit; it is resolved and downloaded by commit SHA."),
) -> None:
    """Download a Hugging Face dataset at a pinned commit and verify every file."""
    try:
        from lethe.hub import download_hub_dataset

        result = download_hub_dataset(repo_id, output, revision=revision)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@hub_app.command("verify")
def hub_verify(
    repo_id: str,
    dataset: Path,
    revision: str = typer.Option(..., "--revision", help="Exact 40-character Hub commit SHA."),
) -> None:
    """Verify a local Hub dataset against its immutable upstream commit."""
    try:
        from lethe.hub import verify_hub_dataset

        result = verify_hub_dataset(repo_id, dataset, revision=revision)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))



@s3_app.command("download")
def s3_download(
    source_uri: str,
    output: Path = typer.Option(..., "--output", "-o", help="New or empty destination directory."),  # noqa: B008
    region: str | None = typer.Option(None, "--region", help="AWS region; otherwise use the SDK credential/configuration chain."),
    profile: str | None = typer.Option(None, "--profile", help="AWS shared-config profile name."),
    endpoint_url: str | None = typer.Option(None, "--endpoint-url", help="Optional S3-compatible endpoint URL."),
) -> None:
    """Download current S3 object versions and record their immutable VersionIds."""
    try:
        from lethe.s3 import download_s3_dataset

        result = download_s3_dataset(
            source_uri, output, region=region, profile=profile, endpoint_url=endpoint_url
        )
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@s3_app.command("verify")
def s3_verify(
    source_uri: str,
    dataset: Path,
    manifest: Path = typer.Option(..., "--manifest", "-m", help="Detached .lethe-s3.json source manifest."),  # noqa: B008
    region: str | None = typer.Option(None, "--region", help="AWS region; otherwise use manifest/SDK configuration."),
    profile: str | None = typer.Option(None, "--profile", help="AWS shared-config profile name."),
    endpoint_url: str | None = typer.Option(None, "--endpoint-url", help="Optional S3-compatible endpoint URL."),
) -> None:
    """Compare local files with exact S3 object versions recorded in a manifest."""
    try:
        from lethe.s3 import verify_s3_dataset

        result = verify_s3_dataset(
            source_uri,
            dataset,
            manifest,
            region=region,
            profile=profile,
            endpoint_url=endpoint_url,
        )
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@supabase_app.command("download")
def supabase_download(
    prefix: str = typer.Argument("", help="Object key prefix inside the bucket; omit to download the whole bucket."),
    output: Path = typer.Option(..., "--output", "-o", help="New or empty destination directory."),  # noqa: B008
) -> None:
    """Download current Supabase Storage object versions and record their version IDs."""
    try:
        from lethe.supabase_storage import download_supabase_dataset

        result = download_supabase_dataset(prefix, output)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@supabase_app.command("verify")
def supabase_verify(
    dataset: Path,
    manifest: Path = typer.Option(..., "--manifest", "-m", help="Detached .lethe-supabase.json source manifest."),  # noqa: B008
) -> None:
    """Compare local files with the exact Supabase Storage versions in a manifest."""
    try:
        from lethe.supabase_storage import verify_supabase_dataset

        result = verify_supabase_dataset(dataset, manifest)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@model_app.command("download")
def model_download(
    name: str = typer.Argument("yunet"),
    output_dir: Path | None = typer.Option(  # noqa: B008
        None, "--output-dir", help="Directory for the model (default: user cache)."
    ),
) -> None:
    """Download the pinned YuNet face detector model and verify its SHA-256."""
    if name != "yunet":
        typer.echo("Only the 'yunet' model is currently supported.", err=True)
        raise typer.Exit(code=2)
    try:
        path = download_yunet_model(output_dir)
    except (LetheError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps({
        "model": "opencv-zoo-yunet-2023mar",
        "path": str(path),
        "sha256": YUNET_MODEL_SHA256,
        "license": "MIT",
    }, indent=2))


@app.command()
def remediate(
    dataset: Path,
    report_file: Path = typer.Option(..., "--report", "-r", help="Scan Report JSON containing spatial events."),  # noqa: B008
    output: Path = typer.Option(Path("./lethe-remediated-frames"), "--output", "-o", help="New output directory outside the dataset."),  # noqa: B008
    events_jsonl: Path | None = typer.Option(
        None, "--events-jsonl", help="Verified complete JSONL sidecar emitted by the same scan."
    ),  # noqa: B008
) -> None:
    """Create blurred frame derivatives from embedded or verified streamed detection events."""
    try:
        report = ScanReport.model_validate_json(report_file.read_text(encoding="utf-8"))
        result = create_remediation(dataset, report, output, events_jsonl=events_jsonl)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps({
        "output": str(output),
        "artifact_count": len(result["artifacts"]),
        "source_mutation": result["source_mutation"],
        "manifest": str(output / "remediation-manifest.json"),
    }, indent=2, sort_keys=True))


@app.command("verify-remediation")
def verify_remediation_command(
    dataset: Path,
    output: Path = typer.Option(..., "--output", "-o", help="Remediation output directory."),  # noqa: B008
) -> None:
    """Verify source inventory, remediation manifest and derivative artifacts."""
    try:
        result = verify_remediation(dataset, output)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "VERIFIED":
        raise typer.Exit(code=1)


@app.command()
def studio(
    dataset: Path,
    report_file: Path = typer.Option(..., "--report", "-r", help="Scan Report JSON to review."),  # noqa: B008
    output: Path = typer.Option(Path("./lethe-studio"), "--output", "-o", help="New local workspace directory."),  # noqa: B008
    remediation_dir: Path | None = typer.Option(None, "--remediation-dir", help="Optional independently verified remediation output."),  # noqa: B008
) -> None:
    """Build an offline HTML review workspace for a dataset and Scan Report."""
    try:
        report = ScanReport.model_validate_json(report_file.read_text(encoding="utf-8"))
        result = build_studio(dataset, report, output, remediation_dir)
    except (LetheError, OSError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps({
        "workspace": str(output),
        "index": str(output / "index.html"),
        "event_count": result["event_count"],
        "preview_count": result["preview_count"],
        "offline": result["offline"],
    }, indent=2, sort_keys=True))


@app.command()
def schema() -> None:
    """Print the JSON Schema for the current Dataset Passport contract."""
    from lethe.passport.models import DatasetPassport

    typer.echo(json.dumps(DatasetPassport.model_json_schema(), indent=2, sort_keys=True))


@app.command()
def verify(
    passport_file: Path,
    dataset: Path,
    public_key: Path = typer.Option(..., "--pubkey", "-k"),  # noqa: B008
    report_file: Path | None = typer.Option(None, "--report", help="Also check the inspection report hash."),  # noqa: B008
    source_manifest: Path | None = typer.Option(None, "--source-manifest", help="Verify the detached source manifest bound into the passport."),  # noqa: B008
    remediation_dir: Path | None = typer.Option(None, "--remediation-dir", help="Verify the remediation output bound into the passport."),  # noqa: B008
) -> None:
    """Verify passport signature and compare the dataset file inventory."""
    result = verify_passport(passport_file, dataset, public_key, report_path=report_file, source_manifest_path=source_manifest, remediation_output_dir=remediation_dir)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "INTACT":
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
