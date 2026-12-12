"""Version-pinned S3 dataset downloads and remote/local integrity verification."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from lethe.core.errors import LetheError


class S3DatasetError(LetheError):
    """Raised when an S3 snapshot cannot be safely downloaded or verified."""


_MANIFEST_SCHEMA = "lethe-s3-source-1"
_CHUNK_SIZE = 8 * 1024 * 1024


def _safe_key_path(key: str, prefix: str) -> PurePosixPath:
    if not key.startswith(prefix):
        raise S3DatasetError("S3 returned an object outside the requested prefix.")
    relative_name = key[len(prefix) :]
    path = PurePosixPath(relative_name)
    windows_reserved = {"CON", "PRN", "AUX", "NUL"} | {
        f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
    }
    forbidden_windows_characters = '<>:"|?*'
    unsafe_windows_component = any(
        any(character in part for character in forbidden_windows_characters)
        or part.endswith((".", " "))
        or part.split(".", maxsplit=1)[0].upper() in windows_reserved
        for part in path.parts
    )
    if (
        not relative_name
        or relative_name.endswith("/")
        or not path.parts
        or path.is_absolute()
        or chr(92) in relative_name
        or chr(0) in relative_name
        or path.as_posix() != relative_name
        or ":" in relative_name
        or unsafe_windows_component
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise S3DatasetError(f"Unsafe or non-portable S3 object key: {key!r}")
    return path


def _parse_s3_uri(uri: str) -> tuple[str, str]:
    parsed = urlparse(uri)
    if parsed.scheme != "s3" or not parsed.netloc:
        raise S3DatasetError("Source must be an S3 URI in the form s3://bucket/prefix.")
    if parsed.query or parsed.fragment:
        raise S3DatasetError("S3 source URI must not contain a query string or fragment.")
    bucket = parsed.netloc
    prefix = parsed.path.lstrip("/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    if not re.fullmatch(r"[a-zA-Z0-9.!_-]{3,255}", bucket):
        raise S3DatasetError("Invalid S3 bucket name.")
    return bucket, prefix


def _create_client(
    *, region: str | None, profile: str | None, endpoint_url: str | None
):
    try:
        import boto3
    except ImportError as exc:
        raise S3DatasetError(
            'S3 support is optional. Install it with: pip install -e ".[s3]"'
        ) from exc
    try:
        session = boto3.Session(profile_name=profile, region_name=region)
        return session.client("s3", endpoint_url=endpoint_url, region_name=region)
    except Exception as exc:
        raise S3DatasetError(f"Could not initialize the S3 client: {exc}") from exc


def _list_latest_versions(client: Any, bucket: str, prefix: str) -> list[dict[str, Any]]:
    try:
        paginator = client.get_paginator("list_object_versions")
        latest: dict[str, dict[str, Any]] = {}
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            for version in page.get("Versions", []):
                if version.get("IsLatest"):
                    latest[version["Key"]] = {
                        "key": version["Key"],
                        "version_id": version.get("VersionId"),
                        "size_bytes": version.get("Size"),
                        "etag": version.get("ETag"),
                        "is_delete_marker": False,
                    }
            for marker in page.get("DeleteMarkers", []):
                if marker.get("IsLatest"):
                    latest[marker["Key"]] = {
                        "key": marker["Key"],
                        "version_id": marker.get("VersionId"),
                        "is_delete_marker": True,
                    }
    except Exception as exc:
        raise S3DatasetError(f"Could not list versioned S3 objects: {exc}") from exc

    objects = [
        item
        for item in latest.values()
        if not item["is_delete_marker"]
        and not (item["key"].endswith("/") and item.get("size_bytes") == 0)
    ]
    if not objects:
        raise S3DatasetError(
            "No current objects found under this prefix. The bucket must have versioning enabled."
        )
    for item in objects:
        version_id = item.get("version_id")
        if not isinstance(version_id, str) or not version_id or version_id == "null":
            raise S3DatasetError(
                f"Object {item['key']!r} has no immutable VersionId. Enable bucket versioning first."
            )
        if not isinstance(item.get("size_bytes"), int) or item["size_bytes"] < 0:
            raise S3DatasetError(f"S3 did not return a valid size for {item['key']!r}.")
    return sorted(objects, key=lambda item: item["key"])


def _head_version(client: Any, bucket: str, key: str, version_id: str) -> dict[str, Any]:
    try:
        return client.head_object(
            Bucket=bucket, Key=key, VersionId=version_id, ChecksumMode="ENABLED"
        )
    except Exception as exc:
        raise S3DatasetError(
            f"Could not read metadata for pinned S3 object {key!r} ({version_id}): {exc}"
        ) from exc


def _checksum_metadata(response: dict[str, Any]) -> dict[str, Any]:
    return {
        "checksum_sha256": response.get("ChecksumSHA256"),
        "checksum_sha1": response.get("ChecksumSHA1"),
        "checksum_type": response.get("ChecksumType"),
    }


def _verify_provider_checksum(
    checksum: dict[str, Any], sha256_hex: str, sha1_hex: str, key: str
) -> str:
    checksum_type = checksum.get("checksum_type")
    if checksum_type != "FULL_OBJECT":
        return "not_verified_provider_checksum_not_full_object"
    try:
        if checksum.get("checksum_sha256"):
            expected = base64.b64decode(checksum["checksum_sha256"], validate=True).hex()
            if expected != sha256_hex:
                raise S3DatasetError(f"S3 full-object SHA-256 mismatch for {key!r}.")
            return "verified_s3_full_object_sha256"
        if checksum.get("checksum_sha1"):
            expected = base64.b64decode(checksum["checksum_sha1"], validate=True).hex()
            if expected != sha1_hex:
                raise S3DatasetError(f"S3 full-object SHA-1 mismatch for {key!r}.")
            return "verified_s3_full_object_sha1"
    except (ValueError, TypeError) as exc:
        raise S3DatasetError(f"S3 returned an invalid full-object checksum for {key!r}.") from exc
    return "not_provided_by_s3"


def _stream_object(
    response: dict[str, Any], output_path: Path | None = None
) -> tuple[int, str, str]:
    body = response.get("Body")
    if body is None:
        raise S3DatasetError("S3 returned an object response without a body.")
    sha256 = hashlib.sha256()
    sha1 = hashlib.sha1()
    size = 0
    try:
        if output_path is None:
            while chunk := body.read(_CHUNK_SIZE):
                sha256.update(chunk)
                sha1.update(chunk)
                size += len(chunk)
        else:
            temporary = output_path.with_name(output_path.name + ".lethe-part")
            try:
                with temporary.open("wb") as stream:
                    while chunk := body.read(_CHUNK_SIZE):
                        stream.write(chunk)
                        sha256.update(chunk)
                        sha1.update(chunk)
                        size += len(chunk)
                temporary.replace(output_path)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
    except S3DatasetError:
        raise
    except Exception as exc:
        raise S3DatasetError(f"Could not stream S3 object content: {exc}") from exc
    finally:
        close = getattr(body, "close", None)
        if close:
            close()
    return size, sha256.hexdigest(), sha1.hexdigest()


def _local_files(root: Path) -> set[str]:
    files: set[str] = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise S3DatasetError(f"Dataset contains an unexpected symlink: {path}")
        if path.is_file():
            files.add(path.relative_to(root).as_posix())
    return files


def _download_snapshot(
    client: Any, bucket: str, prefix: str, objects: list[dict[str, Any]], target: Path
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen_casefold: set[str] = set()
    for item in objects:
        key = item["key"]
        relative = _safe_key_path(key, prefix)
        relative_name = relative.as_posix()
        folded = relative_name.casefold()
        if folded in seen_casefold:
            raise S3DatasetError(
                f"S3 keys collide on case-insensitive filesystems: {relative_name!r}."
            )
        seen_casefold.add(folded)
        path = target.joinpath(*relative.parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        resolved_parent = path.parent.resolve()
        if target.resolve() not in (resolved_parent, *resolved_parent.parents):
            raise S3DatasetError(f"S3 key escapes the destination directory: {key!r}")

        version_id = item["version_id"]
        metadata = _head_version(client, bucket, key, version_id)
        if metadata.get("ContentLength") != item["size_bytes"]:
            raise S3DatasetError(f"S3 object size changed during snapshot: {key!r}.")
        checksum = _checksum_metadata(metadata)
        try:
            response = client.get_object(Bucket=bucket, Key=key, VersionId=version_id)
        except Exception as exc:
            raise S3DatasetError(f"Could not download pinned S3 object {key!r}: {exc}") from exc
        size, sha256, sha1 = _stream_object(response, path)
        if size != item["size_bytes"]:
            raise S3DatasetError(f"Downloaded size mismatch for S3 object {key!r}.")
        provider_status = _verify_provider_checksum(checksum, sha256, sha1, key)
        records.append({
            "key": key,
            "path": relative_name,
            "version_id": version_id,
            "size_bytes": size,
            "etag": item.get("etag"),
            "sha256": sha256,
            "sha1": sha1,
            **checksum,
            "provider_checksum_verification": provider_status,
        })
    return records


def download_s3_dataset(
    source_uri: str,
    output_dir: str | Path,
    *,
    region: str | None = None,
    profile: str | None = None,
    endpoint_url: str | None = None,
) -> dict[str, Any]:
    """Download the latest visible version of each object under a versioned S3 prefix."""
    bucket, prefix = _parse_s3_uri(source_uri)
    target = Path(output_dir).expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise S3DatasetError("Download destination must not exist or must be an empty directory.")
    manifest_path = target.parent / f"{target.name}.lethe-s3.json"
    temporary_manifest = manifest_path.with_name(manifest_path.name + ".lethe-part")
    if manifest_path.exists() or temporary_manifest.exists():
        raise S3DatasetError(f"Refusing to overwrite existing S3 source manifest: {manifest_path}")
    client = _create_client(region=region, profile=profile, endpoint_url=endpoint_url)
    objects = _list_latest_versions(client, bucket, prefix)
    created_target = not target.exists()
    target.mkdir(parents=True, exist_ok=True)
    try:
        records = _download_snapshot(client, bucket, prefix, objects, target)
        manifest = {
            "schema": _MANIFEST_SCHEMA,
            "source_uri": source_uri,
            "bucket": bucket,
            "prefix": prefix,
            "region": region,
            "snapshot_selection": "latest visible non-delete version for each key at listing time",
            "versioning_required": True,
            "created_at": datetime.now(UTC).isoformat(),
            "file_count": len(records),
            "total_size_bytes": sum(item["size_bytes"] for item in records),
            "files": records,
        }
        temporary_manifest.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        temporary_manifest.replace(manifest_path)
    except Exception:
        temporary_manifest.unlink(missing_ok=True)
        if created_target:
            shutil.rmtree(target, ignore_errors=True)
        else:
            for path in target.iterdir():
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)
        raise
    return {
        "status": "DOWNLOADED_AND_VERSION_PINNED",
        "source_uri": source_uri,
        "destination": str(target),
        "manifest": str(manifest_path),
        "file_count": len(records),
        "total_size_bytes": manifest["total_size_bytes"],
        "provider_checksum_verified_files": sum(
            item["provider_checksum_verification"].startswith("verified_")
            for item in records
        ),
        "version_ids_pinned": True,
    }


def verify_s3_dataset(
    source_uri: str,
    dataset_dir: str | Path,
    manifest_file: str | Path,
    *,
    region: str | None = None,
    profile: str | None = None,
    endpoint_url: str | None = None,
) -> dict[str, Any]:
    """Compare local files with the exact S3 object versions recorded in a manifest."""
    bucket, prefix = _parse_s3_uri(source_uri)
    root = Path(dataset_dir).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise S3DatasetError("Dataset path must be a directory.")
    manifest_path = Path(manifest_file).expanduser().resolve(strict=True)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise S3DatasetError(f"Could not read S3 source manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise S3DatasetError("S3 source manifest must be a JSON object.")
    if (
        manifest.get("schema") != _MANIFEST_SCHEMA
        or manifest.get("bucket") != bucket
        or manifest.get("prefix") != prefix
        or manifest.get("source_uri") != source_uri
    ):
        raise S3DatasetError("S3 source manifest does not match the requested bucket and prefix.")
    records = manifest.get("files")
    if not isinstance(records, list) or not records:
        raise S3DatasetError("S3 source manifest contains no file records.")
    expected_paths: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise S3DatasetError("S3 source manifest contains an invalid file record.")
        key = record.get("key")
        path_name = record.get("path")
        if not isinstance(key, str) or not isinstance(path_name, str):
            raise S3DatasetError("S3 source manifest contains an invalid object key or path.")
        relative = _safe_key_path(key, prefix)
        if relative.as_posix() != path_name:
            raise S3DatasetError("S3 source manifest contains inconsistent object paths.")
        if path_name in expected_paths:
            raise S3DatasetError("S3 source manifest contains duplicate file paths.")
        if not isinstance(record.get("version_id"), str) or record["version_id"] in {"", "null"}:
            raise S3DatasetError("S3 source manifest contains a non-immutable VersionId.")
        if not isinstance(record.get("size_bytes"), int) or record["size_bytes"] < 0:
            raise S3DatasetError("S3 source manifest contains an invalid file size.")
        digest = record.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise S3DatasetError("S3 source manifest contains an invalid SHA-256 digest.")
        sha1_digest = record.get("sha1")
        if not isinstance(sha1_digest, str) or not re.fullmatch(r"[0-9a-f]{40}", sha1_digest):
            raise S3DatasetError("S3 source manifest contains an invalid SHA-1 digest.")
        expected_paths.add(path_name)
    actual_paths = _local_files(root)
    if actual_paths != expected_paths:
        raise S3DatasetError(
            "Local dataset file set differs from the S3 source manifest "
            f"(missing={len(expected_paths - actual_paths)}, extra={len(actual_paths - expected_paths)})."
        )

    if manifest.get("file_count") != len(records):
        raise S3DatasetError("S3 source manifest file_count does not match its file records.")
    client = _create_client(region=region or manifest.get("region"), profile=profile, endpoint_url=endpoint_url)
    verified_size = 0
    provider_verified = 0
    for record in records:
        key = record["key"]
        version_id = record["version_id"]
        metadata = _head_version(client, bucket, key, version_id)
        if metadata.get("ContentLength") != record["size_bytes"]:
            raise S3DatasetError(f"Pinned S3 object size changed for {key!r}.")
        response = client.get_object(Bucket=bucket, Key=key, VersionId=version_id)
        remote_size, remote_sha256, remote_sha1 = _stream_object(response)
        local_path = root.joinpath(*PurePosixPath(record["path"]).parts)
        local_sha256 = hashlib.sha256()
        local_size = 0
        with local_path.open("rb") as stream:
            while chunk := stream.read(_CHUNK_SIZE):
                local_sha256.update(chunk)
                local_size += len(chunk)
        if (
            remote_size != record["size_bytes"]
            or local_size != record["size_bytes"]
            or remote_sha256 != record["sha256"]
            or remote_sha1 != record["sha1"]
            or local_sha256.hexdigest() != record["sha256"]
        ):
            raise S3DatasetError(f"Local or remote content integrity mismatch for {key!r}.")
        current_checksum = _checksum_metadata(metadata)
        for checksum_name in ("checksum_sha256", "checksum_sha1", "checksum_type"):
            if record.get(checksum_name) != current_checksum.get(checksum_name):
                raise S3DatasetError(
                    f"Pinned S3 checksum metadata changed for {key!r} ({checksum_name})."
                )
        provider_status = _verify_provider_checksum(
            current_checksum, remote_sha256, remote_sha1, key
        )
        if provider_status.startswith("verified_"):
            provider_verified += 1
        verified_size += remote_size
    if manifest.get("total_size_bytes") != verified_size:
        raise S3DatasetError("S3 source manifest total_size_bytes does not match verified content.")
    return {
        "status": "INTEGRITY_VERIFIED",
        "source_uri": source_uri,
        "file_count": len(records),
        "total_size_bytes": verified_size,
        "pinned_object_versions_verified": len(records),
        "provider_checksum_verified_files": provider_verified,
        "remote_content_compared": True,
    }
