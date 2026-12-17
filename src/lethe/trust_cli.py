"""CLI for signing and validating offline provider trust registries."""

import getpass
import json
from pathlib import Path

import typer

from lethe.core.errors import PassportError
from lethe.trust import create_registry, verify_registry

app = typer.Typer(
    name="lethe-trust-registry",
    help="Sign and verify offline provider trust registries.",
    no_args_is_help=True,
)


@app.command("sign")
def sign(
    payload_file: Path,
    root_private_key: Path = typer.Option(..., "--root-private-key", "-k"),  # noqa: B008
    output: Path = typer.Option(Path("lethe-trust-registry.json"), "--output", "-o"),  # noqa: B008
    password_file: Path | None = typer.Option(None, "--password-file"),  # noqa: B008
) -> None:
    """Sign a registry payload with the registry authority's offline root key."""
    try:
        payload = json.loads(payload_file.read_text(encoding="utf-8"))
        password = (
            password_file.read_text(encoding="utf-8").rstrip("\r\n").encode()
            if password_file is not None
            else getpass.getpass("Registry root key passphrase: ").encode()
        )
        envelope = create_registry(
            payload,
            root_private_key,
            root_private_key_password=password,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(envelope, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, PassportError, TypeError, ValueError) as exc:
        typer.echo(f"Cannot sign trust registry: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"Signed provider trust registry: {output}")


@app.command("verify")
def verify(
    registry_file: Path,
    root_public_key: Path = typer.Option(..., "--root-public-key", "-k"),  # noqa: B008
) -> None:
    """Verify registry signature and validity using a pinned root public key."""
    try:
        registry = json.loads(registry_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        typer.echo(f"Cannot read trust registry: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    result = verify_registry(registry, root_public_key)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "REGISTRY_VALID":
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
