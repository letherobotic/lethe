"""Pinned Hugging Face Hub dataset downloads with upstream integrity checks."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path, PurePosixPath
from typing import Any

from lethe.core.errors import LetheError


class HubDatasetError(LetheError):
    """Raised when a Hub dataset cannot be resolved or verified."""


def _field(value: Any, name: str) -> Any:
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


def _git_blob_sha1(path: Path) -> str:
    size = path.stat().st_size
    digest = hashlib.sha1()
    digest.update(f"blob {size}\0".encode("ascii"))
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (
        not name
        or not path.parts
        or path.is_absolute()
        or chr(92) in name
        or chr(0) in name
        or ":" in name
        or path.as_posix() != name
        or (path.parts and ":" in path.parts[0])
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise HubDatasetError(f"Unsafe path reported by Hugging Face Hub: {name!r}")
    return path


def _resolve_snapshot(repo_id: str, revision: str, token: str | None):
    try:
        from huggingface_hub import HfApi
    except ImportError as exc:
        raise HubDatasetError(
            'Hugging Face support is optional. Install it with: pip install -e ".[hub]"'
        ) from exc

    try:
        info = HfApi(token=token).dataset_info(
            repo_id=repo_id, revision=revision, files_metadata=True
        )
    except Exception as exc:
        raise HubDatasetError(f"Could not resolve Hub dataset {repo_id!r}: {exc}") from exc

    commit_sha = _field(info, "sha")
    if not isinstance(commit_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
        raise HubDatasetError("Hub did not return a valid immutable 40-character commit SHA.")

    siblings = _field(info, "siblings")
    if not isinstance(siblings, list) or not siblings:
        raise HubDatasetError("Hub returned no file metadata for this dataset revision.")

    expected: dict[str, dict[str, Any]] = {}
    for sibling in siblings:
        name = _field(sibling, "rfilename")
        if not isinstance(name, str):
            raise HubDatasetError("Hub returned a file entry without a path.")
        _safe_relative_path(name)
        size = _field(sibling, "size")
        blob_id = _field(sibling, "blob_id")
        lfs = _field(sibling, "lfs")
        lfs_sha256 = _field(lfs, "sha256") if lfs else None
        if not isinstance(size, int) or size < 0:
            raise HubDatasetError(f"Hub did not provide a valid file size for {name!r}.")
        if lfs and not isinstance(lfs_sha256, str):
            raise HubDatasetError(f"Hub did not provide an LFS SHA-256 for {name!r}.")
        if lfs_sha256 is None and (not isinstance(blob_id, str) or not re.fullmatch(r"[0-9a-f]{40}", blob_id)):
            raise HubDatasetError(f"Hub did not provide a valid Git blob SHA-1 for {name!r}.")
        if lfs_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", lfs_sha256):
            raise HubDatasetError(f"Hub returned an invalid LFS SHA-256 for {name!r}.")
        if name in expected:
            raise HubDatasetError(f"Hub returned a duplicate file path: {name!r}.")
        expected[name] = {
            "size_bytes": size,
            "blob_id": blob_id,
            "lfs_sha256": lfs_sha256,
        }
    return commit_sha, expected


def _verify_local_files(root: Path, expected: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    actual: set[str] = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise HubDatasetError(f"Downloaded dataset contains an unexpected symlink: {path}")
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())

    expected_names = set(expected)
    if actual != expected_names:
        missing = sorted(expected_names - actual)
        extra = sorted(actual - expected_names)
        raise HubDatasetError(
            f"Downloaded file set differs from Hub metadata (missing={len(missing)}, extra={len(extra)})."
        )

    records: list[dict[str, Any]] = []
    for name in sorted(expected):
        relative = _safe_relative_path(name)
        path = root.joinpath(*relative.parts)
        resolved = path.resolve(strict=True)
        if root.resolve() not in resolved.parents:
            raise HubDatasetError(f"Downloaded path escapes the destination: {name!r}")
        metadata = expected[name]
        size = path.stat().st_size
        if size != metadata["size_bytes"]:
            raise HubDatasetError(f"Downloaded size mismatch for {name!r}.")
        sha256 = _sha256(path)
        if metadata["lfs_sha256"]:
            if sha256 != metadata["lfs_sha256"]:
                raise HubDatasetError(f"Downloaded Git LFS SHA-256 mismatch for {name!r}.")
            git_sha1 = None
        else:
            git_sha1 = _git_blob_sha1(path)
            if git_sha1 != metadata["blob_id"]:
                raise HubDatasetError(f"Downloaded Git blob hash mismatch for {name!r}.")
        records.append({
            "path": name,
            "size_bytes": size,
            "git_blob_sha1": git_sha1,
            "sha256": sha256,
            "lfs_sha256": metadata["lfs_sha256"],
        })
    return records


def download_hub_dataset(
    repo_id: str,
    output_dir: str | Path,
    *,
    revision: str = "main",
    token: str | None = None,
) -> dict[str, Any]:
    """Download a Hub dataset at a resolved commit and verify every file."""
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise HubDatasetError(
            'Hugging Face support is optional. Install it with: pip install -e ".[hub]"'
        ) from exc

    if not repo_id or "/" not in repo_id or not revision:
        raise HubDatasetError("Provide a Hub dataset repo_id (namespace/name) and revision.")
    target = Path(output_dir).expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise HubDatasetError("Download destination must not exist or must be an empty directory.")
    manifest_path = target.parent / f"{target.name}.lethe-hub.json"
    if manifest_path.exists():
        raise HubDatasetError(f"Refusing to overwrite existing source manifest: {manifest_path}")
    commit_sha, expected = _resolve_snapshot(repo_id, revision, token)
    target.mkdir(parents=True, exist_ok=True)

    try:
        snapshot_download(
            repo_id=repo_id,
            repo_type="dataset",
            revision=commit_sha,
            local_dir=str(target),
            token=token,
        )
        cache_metadata = target / ".cache" / "huggingface"
        if cache_metadata.exists():
            shutil.rmtree(cache_metadata)
        cache_root = target / ".cache"
        if cache_root.exists() and not any(cache_root.iterdir()):
            cache_root.rmdir()
        records = _verify_local_files(target, expected)
    except HubDatasetError:
        raise
    except Exception as exc:
        raise HubDatasetError(f"Hub download or integrity verification failed: {exc}") from exc

    manifest = {
        "schema": "lethe-huggingface-source-1",
        "repo_id": repo_id,
        "repo_type": "dataset",
        "requested_revision": revision,
        "resolved_commit": commit_sha,
        "integrity": "verified",
        "verification": "Git blob SHA-1 for Git files; LFS SHA-256 for LFS objects; local SHA-256 for every file",
        "file_count": len(records),
        "files": records,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "status": "DOWNLOADED_AND_VERIFIED",
        "repo_id": repo_id,
        "requested_revision": revision,
        "resolved_commit": commit_sha,
        "destination": str(target),
        "file_count": len(records),
        "manifest": str(manifest_path),
    }


def verify_hub_dataset(
    repo_id: str,
    dataset_dir: str | Path,
    *,
    revision: str,
    token: str | None = None,
) -> dict[str, Any]:
    """Verify a local dataset against immutable Hub revision metadata."""
    root = Path(dataset_dir).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise HubDatasetError("Dataset path must be a directory.")
    commit_sha, expected = _resolve_snapshot(repo_id, revision, token)
    if revision != commit_sha:
        raise HubDatasetError(
            f"Verification requires the immutable commit SHA, not a branch or tag. Resolved SHA: {commit_sha}"
        )
    records = _verify_local_files(root, expected)
    return {
        "status": "INTEGRITY_VERIFIED",
        "repo_id": repo_id,
        "resolved_commit": commit_sha,
        "file_count": len(records),
        "total_size_bytes": sum(item["size_bytes"] for item in records),
    }
