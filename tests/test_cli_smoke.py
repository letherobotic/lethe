from typer.testing import CliRunner

from lethe import __version__
from lethe.cli import app

runner = CliRunner()


def test_version_command_reports_package_version() -> None:
    result = runner.invoke(app, ["version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_root_help_lists_primary_commands() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for command in ("inspect", "inventory", "scan", "passport", "verify"):
        assert command in result.stdout
