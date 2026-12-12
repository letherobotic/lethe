"""Validation helpers for detached source manifests bound into passports."""

import hashlib
import json
import re
from pathlib import Path

from lethe.core.errors import PassportError
from lethe.passport.models import SupabaseSourceReference


def load_supabase_source_reference(manifest_path: Path) -> SupabaseSourceReference:
    try:
        raw_bytes = manifest_path.read_bytes()
        manifest = json.loads(raw_bytes)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PassportError("Invalid Supabase source manifest") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "lethe-supabase-source-1":
        raise PassportError("Unsupported Supabase source manifest schema")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise PassportError("Supabase source manifest must contain at least one file")
    for item in files:
        if not isinstance(item, dict):
            raise PassportError("Invalid file record in Supabase source manifest")
        for key in ("path", "relative_path", "version_id"):
            if not isinstance(item.get(key), str) or not item[key]:
                raise PassportError("Supabase source manifest contains an incomplete object identity")
        if item["version_id"] == "null":
            raise PassportError("Supabase source manifest contains a mutable version identity")
        if not isinstance(item.get("size_bytes"), int) or item["size_bytes"] < 0:
            raise PassportError("Supabase source manifest contains an invalid file size")
        if not isinstance(item.get("sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"]):
            raise PassportError("Supabase source manifest contains an invalid file digest")
    file_count = manifest.get("file_count")
    total_size = manifest.get("total_size_bytes")
    if file_count != len(files) or not isinstance(total_size, int) or total_size != sum(x["size_bytes"] for x in files):
        raise PassportError("Supabase source manifest totals do not match its file records")
    try:
        return SupabaseSourceReference(
            manifest_schema=manifest["schema"],
            manifest_sha256=hashlib.sha256(raw_bytes).hexdigest(),
            bucket=manifest["bucket"],
            prefix=manifest["prefix"],
            file_count=file_count,
            total_size_bytes=total_size,
        )
    except (KeyError, ValueError) as exc:
        raise PassportError("Supabase source manifest metadata is invalid") from exc
