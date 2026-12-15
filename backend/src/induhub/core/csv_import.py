"""Shared CSV parsing for bulk import endpoints."""

from __future__ import annotations

import csv
import io

from induhub.core.errors import AppError


def read_csv_rows(
    csv_text: str,
    mapping: dict[str, str | None],
    *,
    max_rows: int,
) -> list[dict[str, str]]:
    """Parse ``csv_text`` and validate that every mapped header exists.

    ``mapping`` maps a logical column name to the CSV header that holds it;
    optional columns use ``None``. Rows are returned as logical-name keyed
    dictionaries with missing cells normalized to an empty string. More than
    ``max_rows`` data rows rejects the whole request with ``422`` before any
    row is processed.
    """
    reader = csv.DictReader(io.StringIO(csv_text))
    headers = reader.fieldnames
    if not headers:
        raise AppError("VALID_IMPORT_HEADER", "CSV 缺少表头", status_code=422)
    available = set(headers)
    missing = sorted(
        {header for header in mapping.values() if header and header not in available}
    )
    if missing:
        raise AppError(
            "VALID_IMPORT_HEADER",
            "映射的 CSV 列不存在",
            status_code=422,
            details={"missing": missing},
        )

    rows: list[dict[str, str]] = []
    for raw in reader:
        if len(rows) >= max_rows:
            raise AppError(
                "VALID_IMPORT_TOO_MANY_ROWS",
                f"CSV 数据行不能超过 {max_rows} 行",
                status_code=422,
                details={"limit": max_rows},
            )
        row = {
            logical: (raw.get(header) or "")
            for logical, header in mapping.items()
            if header is not None
        }
        rows.append(row)
    return rows
