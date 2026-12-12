import hashlib
import json
from pathlib import Path

import pytest

from lethe.core.errors import LetheError
from lethe.supabase_storage import (
    _current_objects,
    _object_path,
    download_supabase_dataset,
    verify_supabase_dataset,
)


class FakeStorage:
    def __init__(self, objects):
        self.objects = objects
        self.download_calls = []

    def list_versions(self, bucket, prefix):
        assert bucket == "lethe-physical-ai"
        assert prefix == "lerobot/run-001/"
        return self.objects

    def download(self, bucket, path, version_id, destination):
        item = next(x for x in self.objects if x.get("path") == path and x.get("version") == version_id)
        data = item["body"]
        destination.write_bytes(data)
        self.download_calls.append((bucket, path, version_id))
        return len(data), hashlib.sha256(data).hexdigest()

    def hash_remote(self, bucket, path, version_id):
        item = next(x for x in self.objects if x.get("path") == path and x.get("version") == version_id)
        data = item["body"]
        return len(data), hashlib.sha256(data).hexdigest()


def sample_objects():
    return [
        {
            "path": "lerobot/run-001/meta/info.json",
            "version": "version-meta-2",
            "archived_at": None,
            "is_delete_marker": False,
            "is_versioned": True,
            "metadata": {"size": 27},
            "body": b'{"codebase_version":"v3.0"}',
        },
        {
            "path": "lerobot/run-001/meta/info.json",
            "version": "version-meta-1",
            "archived_at": "2026-12-01T10:00:00Z",
            "is_delete_marker": False,
            "is_versioned": True,
            "metadata": {"size": 26},
            "body": b'{"codebase_version":"v2.0"}',
        },
        {
            "path": "lerobot/run-001/data/episode.parquet",
            "version": "version-data-1",
            "archived_at": None,
            "is_delete_marker": False,
            "is_versioned": True,
            "metadata": {"size": 15},
            "body": b"PARQUET-CONTENT",
        },
        {
            "path": "lerobot/run-001/deleted.bin",
            "version": "delete-marker-1",
            "archived_at": None,
            "is_delete_marker": True,
            "is_versioned": True,
            "metadata": {"size": 0},
            "body": b"",
        },
    ]


def test_object_path_uses_full_key_or_prefix():
    assert _object_path({"key": "lerobot/run-001/a.bin"}, "lerobot/run-001/") == "lerobot/run-001/a.bin"
    assert _object_path({"name": "a.bin"}, "lerobot/run-001/") == "lerobot/run-001/a.bin"


def test_current_objects_selects_only_current_non_delete_versions():
    items = sample_objects()
    result = _current_objects(items, "lerobot/run-001/")
    assert [item["path"] for item in result] == [
        "lerobot/run-001/data/episode.parquet",
        "lerobot/run-001/meta/info.json",
    ]
    assert result[1]["version_id"] == "version-meta-2"


@pytest.mark.parametrize("bad", ["../escape.txt", "CON", "folder/NUL.txt", "bad:name", "trailing-dot."])
def test_unsafe_object_paths_are_rejected(bad):
    with pytest.raises(LetheError, match="Unsafe"):
        _object_path({"name": bad}, "")


def test_unversioned_object_is_rejected():
    item = {
        "name": "file.bin",
        "version": "null",
        "archived_at": None,
        "is_delete_marker": False,
        "is_versioned": False,
        "metadata": {"size": 1},
    }
    with pytest.raises(LetheError, match="immutable version ID"):
        _current_objects([item], "")


def test_pre_versioning_object_is_rejected():
    item = {
        "name": "file.bin",
        "version": "legacy",
        "archived_at": None,
        "is_delete_marker": False,
        "is_versioned": False,
        "metadata": {"size": 1},
    }
    with pytest.raises(LetheError, match="not written with versioning enabled"):
        _current_objects([item], "")


def test_download_and_verify_exact_supabase_versions(tmp_path, monkeypatch):
    objects = sample_objects()
    client = FakeStorage(objects)
    monkeypatch.setattr("lethe.supabase_storage._StorageClient", lambda *args, **kwargs: client)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-only-secret")
    monkeypatch.setenv("SUPABASE_BUCKET", "lethe-physical-ai")

    target = tmp_path / "dataset"
    result = download_supabase_dataset("lerobot/run-001", target)
    assert result["status"] == "DOWNLOADED_AND_VERSION_PINNED"
    assert result["file_count"] == 2
    assert (target / "meta/info.json").read_bytes() == b'{"codebase_version":"v3.0"}'
    manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
    assert manifest["schema"] == "lethe-supabase-source-1"
    assert {item["version_id"] for item in manifest["files"]} == {
        "version-meta-2", "version-data-1"
    }

    verified = verify_supabase_dataset(target, result["manifest"])
    assert verified["status"] == "INTEGRITY_VERIFIED"
    assert verified["pinned_object_versions_verified"] == 2
    assert verified["remote_content_compared"] is True


def test_verify_detects_local_tampering(tmp_path, monkeypatch):
    objects = sample_objects()
    client = FakeStorage(objects)
    monkeypatch.setattr("lethe.supabase_storage._StorageClient", lambda *args, **kwargs: client)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-only-secret")
    monkeypatch.setenv("SUPABASE_BUCKET", "lethe-physical-ai")
    target = tmp_path / "dataset"
    result = download_supabase_dataset("lerobot/run-001", target)
    (target / "meta/info.json").write_bytes(b"tampered")
    with pytest.raises(LetheError, match="integrity mismatch"):
        verify_supabase_dataset(target, result["manifest"])


def test_existing_destination_is_not_overwritten(tmp_path, monkeypatch):
    client = FakeStorage(sample_objects())
    monkeypatch.setattr("lethe.supabase_storage._StorageClient", lambda *args, **kwargs: client)
    target = tmp_path / "dataset"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(LetheError, match="empty directory"):
        download_supabase_dataset("lerobot/run-001", target,
                                  project_url="https://example.supabase.co",
                                  api_key="test", bucket="lethe-physical-ai")
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"
