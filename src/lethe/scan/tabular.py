"""Bounded Parquet inspection for LeRobot tabular data.

Only schema signals and aggregate pattern counts are retained. Cell values and
raw relative paths are never written to the report.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from typing import Any

from lethe.inventory.digest import path_identifier
from lethe.scan.models import ScannerResult, TabularFileResult, TabularFinding

EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{7,}\d)(?!\w)")
MOTION_TERMS = re.compile(
    r"(?:^|[._-])(state|action|joint|pose|trajectory|position|velocity|acceleration|"
    r"rotation|orientation|qpos|qvel|end_effector|ee_pose)(?:$|[._-])",
    re.IGNORECASE,
)
IDENTITY_TERMS = re.compile(
    r"(?:^|[._-])(person|human|operator|participant|subject|user|customer|patient)"
    r"(?:_?(?:id|name|identifier))?(?:$|[._-])",
    re.IGNORECASE,
)
CONTACT_TERMS = re.compile(r"(email|e_mail|phone|telephone|mobile|contact|address)", re.IGNORECASE)
LOCATION_TERMS = re.compile(r"(gps|latitude|longitude|geolocation|geo_location|home_address)", re.IGNORECASE)


def _iter_scalar_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _iter_scalar_strings(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _iter_scalar_strings(child)


def _classify_column(name: str) -> tuple[str, str, str] | None:
    lowered = name.lower()
    if CONTACT_TERMS.search(lowered):
        return ("contact_information", "high", "Column name suggests direct contact information.")
    if LOCATION_TERMS.search(lowered):
        return ("location_data", "high", "Column name suggests geographic or location data.")
    if IDENTITY_TERMS.search(lowered):
        return ("person_or_operator_identifier", "high", "Column name suggests a person or operator identifier.")
    if MOTION_TERMS.search(lowered):
        return (
            "motion_or_control_data",
            "review",
            "Robot state/action or motion data may reveal behaviour; this is not proof of human identity.",
        )
    return None


def _looks_like_phone(value: str) -> bool:
    candidate = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?)?", candidate):
        return False
    digits = re.sub(r"\D", "", candidate)
    return (
        8 <= len(digits) <= 15
        and bool(re.search(r"[+ ().-]", candidate))
        and bool(PHONE_RE.search(candidate))
    )

def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value.strip())
        return True
    except ValueError:
        return False


def scan_parquet_files(
    root: Path,
    entries: list[Any],
    *,
    path_salt: str,
    max_rows_per_file: int = 250_000,
    batch_size: int = 2_048,
) -> tuple[ScannerResult, tuple[TabularFileResult, ...]]:
    parquet_entries = [entry for entry in entries if Path(entry.path).suffix.lower() == ".parquet"]
    if not parquet_entries:
        return (
            ScannerResult(
                name="parquet-tabular",
                version="1",
                status="partial",
                detail="LeRobot dataset contains no Parquet files to inspect.",
            ),
            (),
        )

    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        return (
            ScannerResult(
                name="parquet-tabular",
                version="-",
                status="unavailable",
                detail='Install the optional dependency with: pip install -e ".[parquet]".',
            ),
            (),
        )

    results: list[TabularFileResult] = []
    failures = 0
    capped = 0
    for entry in parquet_entries:
        path = root / entry.path
        try:
            parquet_file = pq.ParquetFile(path)
            schema = parquet_file.schema_arrow
            names = list(schema.names)
            findings: dict[tuple[str, str], dict[str, Any]] = {}
            for name in names:
                classification = _classify_column(name)
                if classification:
                    category, severity, note = classification
                    findings[(name, category)] = {
                        "column": name,
                        "category": category,
                        "severity": severity,
                        "schema_match": True,
                        "value_matches": 0,
                        "note": note,
                    }

            rows_examined = 0
            for batch in parquet_file.iter_batches(batch_size=batch_size):
                remaining = max_rows_per_file - rows_examined
                if remaining <= 0:
                    break
                take = min(batch.num_rows, remaining)
                for index, name in enumerate(batch.schema.names):
                    for raw in batch.column(index).slice(0, take).to_pylist():
                        for value in _iter_scalar_strings(raw):
                            matches = []
                            if EMAIL_RE.search(value):
                                matches.append(("contact_information", "high", "Email-like string detected."))
                            if _looks_like_phone(value):
                                matches.append(("contact_information", "high", "Phone-like string detected."))
                            if _is_ip(value):
                                matches.append(("network_identifier", "review", "IP-address-like string detected."))
                            for category, severity, note in matches:
                                key = (name, category)
                                record = findings.setdefault(
                                    key,
                                    {
                                        "column": name,
                                        "category": category,
                                        "severity": severity,
                                        "schema_match": False,
                                        "value_matches": 0,
                                        "note": note,
                                    },
                                )
                                record["value_matches"] += 1
                rows_examined += take
                if take < batch.num_rows:
                    break

            rows_total = parquet_file.metadata.num_rows
            complete = rows_examined == rows_total
            if not complete:
                capped += 1
            results.append(
                TabularFileResult(
                    path_id=path_identifier(entry.path, path_salt),
                    readable=True,
                    rows_total=rows_total,
                    rows_examined=rows_examined,
                    scan_complete=complete,
                    columns_inspected=len(names),
                    findings=tuple(TabularFinding(**item) for item in findings.values()),
                )
            )
        except Exception:  # noqa: BLE001 - malformed Parquet must not abort other files
            failures += 1
            results.append(
                TabularFileResult(
                    path_id=path_identifier(entry.path, path_salt),
                    readable=False,
                    scan_complete=False,
                )
            )

    if failures:
        status = "partial"
        detail = f"{failures} Parquet file(s) could not be read; affected files are marked unreadable."
    elif capped:
        status = "partial"
        detail = f"Row limit reached for {capped} Parquet file(s); results cover only the inspected prefix."
    else:
        status = "completed"
        detail = None
    return (
        ScannerResult(
            name="parquet-tabular",
            version=f"pyarrow-{pa.__version__}",
            status=status,
            detail=detail,
            parameters={"max_rows_per_file": max_rows_per_file, "batch_size": batch_size},
        ),
        tuple(results),
    )
