"""Supabase Storage version-pinned dataset downloads and integrity verification.

Uses the native Storage API because Supabase's S3-compatible endpoint does not
currently expose ListObjectVersions or versionId reads.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from lethe.core.errors import LetheError


class SupabaseDatasetError(LetheError):
    """Raised when a Supabase Storage snapshot cannot be safely read or verified."""


_MANIFEST_SCHEMA = "lethe-supabase-source-1"
_CHUNK_SIZE = 8 * 1024 * 1024
_DEFAULT_TIMEOUT = 60


def _safe_relative_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    reserved = {"CON", "PRN", "AUX", "NUL"} | {
        f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
    }
    forbidden = '<>:"|?*'
    unsafe = any(
        any(char in part for char in forbidden)
        or part.endswith((".", " "))
        or part.split(".", maxsplit=1)[0].upper() in reserved
        for part in path.parts
    )
    if (
        not name or not path.parts or path.is_absolute()
        or chr(92) in name or chr(0) in name or ":" in name
        or path.as_posix() != name
        or unsafe or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise SupabaseDatasetError(f"Unsafe or non-portable Storage object path: {name!r}")
    return path


def _configuration(
    project_url: str | None, api_key: str | None, bucket: str | None
) -> tuple[str, str, str]:
    project_url = project_url or os.getenv("SUPABASE_URL")
    api_key = api_key or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    bucket = bucket or os.getenv("SUPABASE_BUCKET")
    if not project_url or not api_key or not bucket:
        raise SupabaseDatasetError(
            "Set SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and SUPABASE_BUCKET, "
            "or pass the corresponding CLI options."
        )
    parsed = urlparse(project_url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment:
        raise SupabaseDatasetError("SUPABASE_URL must be an HTTPS project URL.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", bucket):
        raise SupabaseDatasetError("Invalid Supabase bucket name.")
    base_url = f"https://{parsed.netloc}{parsed.path.rstrip('/')}/storage/v1"
    return base_url, api_key, bucket


class _StorageClient:
    def __init__(self, base_url: str, api_key: str, timeout: int = _DEFAULT_TIMEOUT):
        self.base_url = base_url
        self.timeout = timeout
        self.headers = {
            "apikey": api_key,
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "lethe-dataset",
        }

    def _request(self, method: str, path: str, *, body: dict[str, Any] | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = dict(self.headers)
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            return urlopen(request, timeout=self.timeout)
        except HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", errors="replace")
            raise SupabaseDatasetError(
                f"Supabase Storage API returned HTTP {exc.code}: {detail[:500]}"
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise SupabaseDatasetError(f"Supabase Storage request failed: {exc}") from exc

    def list_versions(self, bucket: str, prefix: str) -> list[dict[str, Any]]:
        endpoint = f"/object/list-v2/{quote(bucket, safe='')}"
        cursor = None
        objects: list[dict[str, Any]] = []
        seen_cursors: set[str] = set()
        while True:
            body: dict[str, Any] = {
                "prefix": prefix,
                "limit": 1000,
                "with_delimiter": False,
                "noncurrentVersions": "include",
                "deleteMarkers": "include",
            }
            if cursor:
                body["cursor"] = cursor
            with self._request("POST", endpoint, body=body) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("objects"), list):
                raise SupabaseDatasetError("Supabase returned an invalid list-v2 response.")
            objects.extend(item for item in payload["objects"] if isinstance(item, dict))
            has_next = payload.get("hasNext", payload.get("has_next", False))
            next_cursor = payload.get("nextCursor", payload.get("next_cursor"))
            if not has_next:
                break
            if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                raise SupabaseDatasetError("Supabase returned an invalid or repeated pagination cursor.")
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        return objects

    def download(self, bucket: str, path: str, version_id: str, destination: Path) -> tuple[int, str]:
        endpoint = (
            f"/object/{quote(bucket, safe='')}/"
            + quote(path, safe="/")
            + "?"
            + urlencode({"versionId": version_id})
        )
        with self._request("GET", endpoint) as response:
            temporary = destination.with_name(destination.name + ".lethe-part")
            digest = hashlib.sha256()
            size = 0
            try:
                with temporary.open("wb") as output:
                    while chunk := response.read(_CHUNK_SIZE):
                        output.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                temporary.replace(destination)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
        return size, digest.hexdigest()

    def hash_remote(self, bucket: str, path: str, version_id: str) -> tuple[int, str]:
        endpoint = (
            f"/object/{quote(bucket, safe='')}/"
            + quote(path, safe="/")
            + "?"
            + urlencode({"versionId": version_id})
        )
        with self._request("GET", endpoint) as response:
            digest = hashlib.sha256()
            size = 0
            while chunk := response.read(_CHUNK_SIZE):
                digest.update(chunk)
                size += len(chunk)
        return size, digest.hexdigest()


def _object_path(item: dict[str, Any], prefix: str) -> str:
    value = item.get("key") or item.get("path") or item.get("name")
    if not isinstance(value, str) or not value:
        raise SupabaseDatasetError("Supabase returned a version without an object path.")
    if prefix and not value.startswith(prefix):
        value = prefix + value
    return _safe_relative_path(value).as_posix()


def _current_objects(items: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    current: dict[str, dict[str, Any]] = {}
    for item in items:
        path = _object_path(item, prefix)
        if item.get("is_delete_marker"):
            continue
        if item.get("archived_at") is not None:
            continue
        version = item.get("version")
        if not isinstance(version, str) or not version or version == "null":
            raise SupabaseDatasetError(
                f"Object {path!r} has no immutable version ID. Confirm bucket versioning is enabled."
            )
        if item.get("is_versioned") is False:
            raise SupabaseDatasetError(
                f"Object {path!r} was not written with versioning enabled; re-upload it after enabling versioning."
            )
        if path in current:
            raise SupabaseDatasetError(f"Supabase returned duplicate current versions for {path!r}.")
        metadata = item.get("metadata") or {}
        size = metadata.get("size") if isinstance(metadata, dict) else None
        if not isinstance(size, int) or size < 0:
            size = item.get("size")
        if not isinstance(size, int) or size < 0:
            raise SupabaseDatasetError(f"Supabase did not return a valid size for {path!r}.")
        current[path] = {
            "path": path,
            "relative_path": _safe_relative_path(path[len(prefix):] if prefix else path).as_posix(),
            "version_id": version,
            "size_bytes": size,
            "is_versioned": item.get("is_versioned"),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
        }
    if not current:
        raise SupabaseDatasetError(
            "No current versioned objects found under this prefix. Check the bucket, prefix and versioning status."
        )
    return [current[path] for path in sorted(current)]


def _local_files(root: Path) -> set[str]:
    result: set[str] = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise SupabaseDatasetError(f"Dataset contains an unexpected symlink: {path}")
        if path.is_file():
            result.add(path.relative_to(root).as_posix())
    return result


def download_supabase_dataset(
    prefix: str,
    output_dir: str | Path,
    *,
    project_url: str | None = None,
    api_key: str | None = None,
    bucket: str | None = None,
) -> dict[str, Any]:
    """Download current object versions from a Supabase Storage bucket."""
    base_url, secret, bucket_name = _configuration(project_url, api_key, bucket)
    normalized_prefix = prefix.lstrip("/")
    if normalized_prefix and not normalized_prefix.endswith("/"):
        normalized_prefix += "/"
    if normalized_prefix:
        _safe_relative_path(normalized_prefix.rstrip("/"))
    target = Path(output_dir).expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise SupabaseDatasetError("Download destination must not exist or must be an empty directory.")
    manifest_path = target.parent / f"{target.name}.lethe-supabase.json"
    if manifest_path.exists():
        raise SupabaseDatasetError(f"Refusing to overwrite existing source manifest: {manifest_path}")
    client = _StorageClient(base_url, secret)
    versions = client.list_versions(bucket_name, normalized_prefix)
    objects = _current_objects(versions, normalized_prefix)
    created_target = not target.exists()
    target.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    seen_casefold: set[str] = set()
    try:
        for item in objects:
            path_name = item["path"]
            relative = _safe_relative_path(item["relative_path"])
            if relative.as_posix().casefold() in seen_casefold:
                raise SupabaseDatasetError(f"Object paths collide on case-insensitive filesystems: {path_name!r}.")
            seen_casefold.add(relative.as_posix().casefold())
            destination = target.joinpath(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if target.resolve() not in destination.parent.resolve().parents and destination.parent.resolve() != target.resolve():
                raise SupabaseDatasetError(f"Object path escapes the destination: {path_name!r}.")
            size, digest = client.download(bucket_name, path_name, item["version_id"], destination)
            if size != item["size_bytes"]:
                raise SupabaseDatasetError(f"Downloaded size mismatch for {path_name!r}.")
            records.append({**item, "sha256": digest})
        manifest = {
            "schema": _MANIFEST_SCHEMA,
            "project_url": base_url.removesuffix("/storage/v1"),
            "bucket": bucket_name,
            "prefix": normalized_prefix,
            "versioning_required": True,
            "verification": "SHA-256 computed locally; exact Storage versionId re-read during verification",
            "file_count": len(records),
            "total_size_bytes": sum(item["size_bytes"] for item in records),
            "files": records,
        }
        temporary = manifest_path.with_name(manifest_path.name + ".lethe-part")
        temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(manifest_path)
    except Exception:
        if created_target:
            shutil.rmtree(target, ignore_errors=True)
        else:
            for child in target.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        manifest_path.with_name(manifest_path.name + ".lethe-part").unlink(missing_ok=True)
        raise
    return {
        "status": "DOWNLOADED_AND_VERSION_PINNED",
        "bucket": bucket_name,
        "prefix": normalized_prefix,
        "destination": str(target),
        "manifest": str(manifest_path),
        "file_count": len(records),
        "total_size_bytes": manifest["total_size_bytes"],
        "version_ids_pinned": True,
    }


def verify_supabase_dataset(
    dataset_dir: str | Path,
    manifest_file: str | Path,
    *,
    project_url: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Compare local bytes and exact remote Supabase Storage object versions."""
    root = Path(dataset_dir).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise SupabaseDatasetError("Dataset path must be a directory.")
    manifest_path = Path(manifest_file).expanduser().resolve(strict=True)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SupabaseDatasetError(f"Could not read Supabase source manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != _MANIFEST_SCHEMA:
        raise SupabaseDatasetError("Invalid Supabase source manifest schema.")
    base_url, secret, bucket = _configuration(
        project_url or manifest.get("project_url"), api_key, manifest.get("bucket")
    )
    if base_url.removesuffix("/storage/v1") != manifest.get("project_url"):
        raise SupabaseDatasetError("Supabase project URL does not match the source manifest.")
    records = manifest.get("files")
    if not isinstance(records, list) or not records:
        raise SupabaseDatasetError("Supabase source manifest contains no file records.")
    expected: set[str] = set()
    for item in records:
        if not isinstance(item, dict):
            raise SupabaseDatasetError("Supabase source manifest contains an invalid file record.")
        path = item.get("path")
        version = item.get("version_id")
        digest = item.get("sha256")
        size = item.get("size_bytes")
        _safe_relative_path(path if isinstance(path, str) else "")
        relative_path = item.get("relative_path")
        _safe_relative_path(relative_path if isinstance(relative_path, str) else "")
        if path in expected:
            raise SupabaseDatasetError("Supabase source manifest contains duplicate paths.")
        if not isinstance(version, str) or not version or version == "null":
            raise SupabaseDatasetError("Supabase source manifest contains a non-immutable version ID.")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SupabaseDatasetError("Supabase source manifest contains an invalid SHA-256.")
        if not isinstance(size, int) or size < 0:
            raise SupabaseDatasetError("Supabase source manifest contains an invalid size.")
        expected.add(relative_path)
    actual = _local_files(root)
    if actual != expected:
        raise SupabaseDatasetError(
            "Local dataset file set differs from the Supabase manifest "
            f"(missing={len(expected - actual)}, extra={len(actual - expected)})."
        )
    if manifest.get("file_count") != len(records):
        raise SupabaseDatasetError("Supabase source manifest file_count is inconsistent.")
    client = _StorageClient(base_url, secret)
    total = 0
    for item in records:
        remote_size, remote_digest = client.hash_remote(bucket, item["path"], item["version_id"])
        local_digest = hashlib.sha256()
        local_size = 0
        with root.joinpath(*PurePosixPath(item["relative_path"]).parts).open("rb") as stream:
            while chunk := stream.read(_CHUNK_SIZE):
                local_digest.update(chunk)
                local_size += len(chunk)
        if (
            remote_size != item["size_bytes"] or local_size != item["size_bytes"]
            or remote_digest != item["sha256"] or local_digest.hexdigest() != item["sha256"]
        ):
            raise SupabaseDatasetError(f"Local or remote content integrity mismatch for {item['path']!r}.")
        total += remote_size
    if manifest.get("total_size_bytes") != total:
        raise SupabaseDatasetError("Supabase source manifest total_size_bytes is inconsistent.")
    return {
        "status": "INTEGRITY_VERIFIED",
        "bucket": bucket,
        "file_count": len(records),
        "total_size_bytes": total,
        "pinned_object_versions_verified": len(records),
        "remote_content_compared": True,
    }
