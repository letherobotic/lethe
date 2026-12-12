from pathlib import Path

import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from lethe.inventory import build_inventory
from lethe.scan.tabular import _looks_like_phone, scan_parquet_files


def test_parquet_scanner_finds_sensitive_columns_and_string_patterns(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    root.mkdir()
    table = pa.table(
        {
            "observation.state": [[0.1, 0.2], [0.3, 0.4]],
            "action": [[0.0, 0.0], [0.5, 0.6]],
            "operator_email": ["operator@example.test", "second@example.test"],
            "notes": ["call +1 202 555 0199", "routine sample"],
        }
    )
    pq.write_table(table, root / "frames.parquet")
    inventory = build_inventory(root)
    scanner, files = scan_parquet_files(root, inventory, path_salt="a" * 32)

    assert scanner.status == "completed"
    assert len(files) == 1
    result = files[0]
    assert result.rows_total == 2
    assert result.rows_examined == 2
    assert result.scan_complete is True
    by_category = {(finding.column, finding.category): finding for finding in result.findings}
    assert ("observation.state", "motion_or_control_data") in by_category
    assert ("action", "motion_or_control_data") in by_category
    assert by_category[("operator_email", "contact_information")].value_matches == 2
    assert by_category[("notes", "contact_information")].value_matches == 1
    serialized = result.model_dump_json()
    assert "operator@example.test" not in serialized
    assert "+1 202 555 0199" not in serialized
    assert "frames.parquet" not in serialized


def test_parquet_scanner_marks_row_cap_as_partial(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    root.mkdir()
    pq.write_table(pa.table({"observation.state": [[float(i)] for i in range(8)]}), root / "data.parquet")
    scanner, files = scan_parquet_files(
        root, build_inventory(root), path_salt="b" * 32, max_rows_per_file=3, batch_size=2
    )
    assert scanner.status == "partial"
    assert files[0].rows_total == 8
    assert files[0].rows_examined == 3
    assert files[0].scan_complete is False


def test_parquet_scanner_handles_corrupt_files_without_aborting(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    root.mkdir()
    (root / "broken.parquet").write_bytes(b"not parquet")
    scanner, files = scan_parquet_files(root, build_inventory(root), path_salt="c" * 32)
    assert scanner.status == "partial"
    assert files[0].readable is False
    assert files[0].scan_complete is False


def test_phone_pattern_does_not_treat_iso_timestamps_as_phone_numbers() -> None:
    assert _looks_like_phone("+1 202 555 0199") is True
    assert _looks_like_phone("2026-12-09 15:00:00") is False
