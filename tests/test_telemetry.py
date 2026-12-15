from __future__ import annotations

import json
from pathlib import Path

import pytest

from lethe import telemetry


def test_telemetry_is_disabled_without_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(telemetry, "_config_path", lambda: tmp_path / "missing.json")
    assert telemetry.status() is False
    assert telemetry.emit("command_invoked", "scan") is False


def test_enable_requires_https(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(telemetry, "_config_path", lambda: tmp_path / "telemetry.json")
    with pytest.raises(ValueError):
        telemetry.enable("http://example.test/function", "public-key")


def test_enable_persists_random_installation_id(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "config" / "telemetry.json"
    monkeypatch.setattr(telemetry, "_config_path", lambda: path)
    monkeypatch.setattr(telemetry, "emit", lambda *args, **kwargs: False)
    telemetry.enable("https://example.supabase.co/functions/v1/telemetry-ingest", "public-key")
    config = json.loads(path.read_text(encoding="utf-8"))
    assert config["enabled"] is True
    assert len(config["installation_id"]) == 36
    assert telemetry.status() is True


def test_disable_removes_local_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "telemetry.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(telemetry, "_config_path", lambda: path)
    assert telemetry.disable() is True
    assert not path.exists()
    assert telemetry.disable() is False


def test_payload_contains_only_allowlisted_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telemetry, "_version", lambda: "0.5.0")
    payload = telemetry._payload("command_invoked", "scan C:/private/dataset")
    assert payload["command"] == "scan"
    assert "C:/private/dataset" not in json.dumps(payload)
    assert set(payload) == {
        "installation_id", "event", "lethe_version", "os_family", "python_version", "command"
    }


def test_unknown_events_are_rejected() -> None:
    with pytest.raises(ValueError):
        telemetry._payload("dataset_contents")
