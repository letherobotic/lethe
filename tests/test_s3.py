import base64
import hashlib
import io
import json
from pathlib import Path

import pytest

from lethe.core.errors import LetheError
from lethe.s3 import download_s3_dataset, verify_s3_dataset


class FakePaginator:
    def __init__(self, versions, markers=None):
        self.versions = versions
        self.markers = markers or []

    def paginate(self, **kwargs):
        assert kwargs["Bucket"] == "robot-data"
        return [{"Versions": self.versions, "DeleteMarkers": self.markers}]


class FakeS3:
    def __init__(self, objects, markers=None):
        self.objects = objects
        self.markers = markers or []
        self.get_calls = []

    def get_paginator(self, name):
        assert name == "list_object_versions"
        versions = [
            {
                "Key": key,
                "VersionId": value["version_id"],
                "Size": len(value["data"]),
                "ETag": '"etag-is-not-a-checksum"',
                "IsLatest": value.get("is_latest", True),
            }
            for key, value in self.objects.items()
        ]
        return FakePaginator(versions, self.markers)

    def head_object(self, Bucket, Key, VersionId, ChecksumMode):
        assert Bucket == "robot-data"
        assert ChecksumMode == "ENABLED"
        value = self.objects[Key]
        assert VersionId == value["version_id"]
        data = value["data"]
        return {
            "ContentLength": len(data),
            "ChecksumSHA256": base64.b64encode(hashlib.sha256(data).digest()).decode(),
            "ChecksumType": "FULL_OBJECT",
        }

    def get_object(self, Bucket, Key, VersionId):
        value = self.objects[Key]
        self.get_calls.append((Key, VersionId))
        assert VersionId == value["version_id"]
        return {"Body": io.BytesIO(value["data"])}


def sample_client():
    return FakeS3({
        "robot-data/meta/info.json": {
            "version_id": "metadata-version-17",
            "data": b'{"codebase_version":"v3.0"}',
        },
        "robot-data/data/episode-000.parquet": {
            "version_id": "parquet-version-42",
            "data": b"PARQUET-CONTENT",
        },
    })


def install_client(monkeypatch, client):
    monkeypatch.setattr("lethe.s3._create_client", lambda **kwargs: client)


def test_download_pins_versions_and_writes_sha256_manifest(tmp_path, monkeypatch):
    client = sample_client()
    install_client(monkeypatch, client)
    destination = tmp_path / "robot-dataset"

    result = download_s3_dataset("s3://robot-data/robot-data/", destination, region="us-east-1")

    assert result["status"] == "DOWNLOADED_AND_VERSION_PINNED"
    assert result["version_ids_pinned"] is True
    assert result["file_count"] == 2
    assert (destination / "meta" / "info.json").read_bytes() == b'{"codebase_version":"v3.0"}'
    manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
    assert manifest["schema"] == "lethe-s3-source-1"
    assert {item["version_id"] for item in manifest["files"]} == {
        "metadata-version-17",
        "parquet-version-42",
    }
    assert all(len(item["sha256"]) == 64 for item in manifest["files"])
    assert all(item["provider_checksum_verification"] == "verified_s3_full_object_sha256" for item in manifest["files"])
    assert set(client.get_calls) == {
        ("robot-data/meta/info.json", "metadata-version-17"),
        ("robot-data/data/episode-000.parquet", "parquet-version-42"),
    }


def test_verify_compares_local_files_with_exact_remote_versions(tmp_path, monkeypatch):
    client = sample_client()
    install_client(monkeypatch, client)
    destination = tmp_path / "dataset"
    download = download_s3_dataset("s3://robot-data/robot-data", destination)
    result = verify_s3_dataset(
        "s3://robot-data/robot-data",
        destination,
        download["manifest"],
    )

    assert result["status"] == "INTEGRITY_VERIFIED"
    assert result["remote_content_compared"] is True
    assert result["pinned_object_versions_verified"] == 2


def test_verify_detects_local_tampering(tmp_path, monkeypatch):
    client = sample_client()
    install_client(monkeypatch, client)
    destination = tmp_path / "dataset"
    download = download_s3_dataset("s3://robot-data/robot-data", destination)
    (destination / "meta" / "info.json").write_bytes(b"changed")

    with pytest.raises(LetheError, match="integrity mismatch"):
        verify_s3_dataset("s3://robot-data/robot-data", destination, download["manifest"])


def test_unversioned_null_object_version_is_rejected(tmp_path, monkeypatch):
    client = sample_client()
    client.objects["robot-data/meta/info.json"]["version_id"] = "null"
    install_client(monkeypatch, client)

    with pytest.raises(LetheError, match="Enable bucket versioning"):
        download_s3_dataset("s3://robot-data/robot-data", tmp_path / "dataset")


def test_unsafe_s3_key_is_rejected(tmp_path, monkeypatch):
    client = FakeS3({
        "robot-data/../outside.txt": {"version_id": "v1", "data": b"unsafe"}
    })
    install_client(monkeypatch, client)

    with pytest.raises(LetheError, match="Unsafe"):
        download_s3_dataset("s3://robot-data/robot-data", tmp_path / "dataset")


def test_directory_marker_is_ignored(tmp_path, monkeypatch):
    client = sample_client()
    client.objects["robot-data/empty-folder/"] = {
        "version_id": "folder-v1",
        "data": b"",
    }
    install_client(monkeypatch, client)

    result = download_s3_dataset("s3://robot-data/robot-data", tmp_path / "dataset")

    assert result["file_count"] == 2


def test_s3_uri_requires_bucket_and_no_query():
    with pytest.raises(LetheError):
        download_s3_dataset("https://robot-data/robot-data", Path("unused"))
    with pytest.raises(LetheError):
        download_s3_dataset("s3://robot-data/prefix?versionId=abc", Path("unused"))


def test_existing_destination_is_not_overwritten(tmp_path, monkeypatch):
    client = sample_client()
    install_client(monkeypatch, client)
    destination = tmp_path / "dataset"
    destination.mkdir()
    (destination / "keep.txt").write_text("keep", encoding="utf-8")

    with pytest.raises(LetheError, match="empty directory"):
        download_s3_dataset("s3://robot-data/robot-data", destination)

    assert (destination / "keep.txt").read_text(encoding="utf-8") == "keep"


@pytest.mark.parametrize("unsafe_name", ["CON", "folder/NUL.txt", "trailing-dot.", "bad:name"])
def test_windows_unsafe_object_paths_are_rejected(tmp_path, monkeypatch, unsafe_name):
    client = FakeS3({
        f"robot-data/{unsafe_name}": {"version_id": "v1", "data": b"unsafe"}
    })
    install_client(monkeypatch, client)

    with pytest.raises(LetheError, match="Unsafe or non-portable"):
        download_s3_dataset("s3://robot-data/robot-data", tmp_path / "dataset")
