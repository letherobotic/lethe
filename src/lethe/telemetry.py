"""Opt-in, privacy-preserving usage telemetry.

No event is sent until the user explicitly enables telemetry. Only a random
installation UUID and a small allow-listed set of software metadata are sent.
"""
from __future__ import annotations

import json
import os
import platform
import secrets
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

CONFIG_NAME = "telemetry.json"
ALLOWED_EVENTS = {"command_invoked", "installation_activated"}


def _config_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        return Path(base) / "Lethe" if base else Path.home() / "AppData" / "Roaming" / "Lethe"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Lethe"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "lethe"


def _config_path() -> Path:
    return _config_dir() / CONFIG_NAME


def load_config() -> dict[str, Any] | None:
    path = _config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("enabled") is not True:
        return None
    return data


def enable(endpoint: str, anon_key: str) -> str:
    if not endpoint.startswith("https://") or not anon_key.strip():
        raise ValueError("A valid HTTPS endpoint and Supabase publishable/anon key are required.")
    installation_id = str(uuid.uuid4())
    config = {
        "enabled": True,
        "endpoint": endpoint.rstrip("/"),
        "anon_key": anon_key.strip(),
        "installation_id": installation_id,
        "schema_version": 1,
    }
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    emit("installation_activated")
    return str(path)


def disable() -> bool:
    path = _config_path()
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def status() -> bool:
    return load_config() is not None


def _payload(event: str, command: str | None = None) -> dict[str, Any]:
    if event not in ALLOWED_EVENTS:
        raise ValueError("Unsupported telemetry event.")
    payload: dict[str, Any] = {
        "installation_id": "",
        "event": event,
        "lethe_version": _version(),
        "os_family": _os_family(),
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}",
    }
    if command:
        # Only a fixed command name is accepted; never include arguments or paths.
        safe_command = command.split()[0].lower()
        if safe_command.isidentifier() and len(safe_command) <= 32:
            payload["command"] = safe_command
    return payload


def _version() -> str:
    try:
        from lethe import __version__
        return __version__
    except ImportError:
        return "unknown"


def _os_family() -> str:
    system = platform.system().lower()
    return system if system in {"windows", "linux", "darwin"} else "other"


def emit(event: str, command: str | None = None) -> bool:
    config = load_config()
    if config is None:
        return False
    try:
        body = _payload(event, command)
        body["installation_id"] = str(uuid.UUID(config["installation_id"]))
        request = urllib.request.Request(
            config["endpoint"],
            data=json.dumps(body, separators=(",", ":")).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "apikey": config["anon_key"],
                "Authorization": f"Bearer {config['anon_key']}",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2.5) as response:
            return 200 <= response.status < 300
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        # Telemetry must never interrupt or fail a LETHE operation.
        return False
