"""
Normalization Service
=====================
Converts raw scanner output (ExtractedTable / JSON) into a stable
NormalizedDocument structure with:
  - Stable column IDs (col_1, col_2, …)
  - Stable row IDs (row_1, row_2, …)
  - Inferred data types
  - Preserved original values alongside normalized values

This service is intentionally side-effect free and reusable
by the future comparison engine.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import logging

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Data-type inference
# ─────────────────────────────────────────────────────────────────────────────

# Date patterns we recognise
_DATE_PATTERNS = [
    # DD/MM/YYYY or DD-MM-YYYY
    (re.compile(r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})$"), "%d/%m/%Y"),
    # YYYY-MM-DD
    (re.compile(r"^(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})$"), "%Y-%m-%d"),
    # MM/DD/YYYY (fallback)
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$"), "%m/%d/%Y"),
]

_DATETIME_PATTERNS = [
    re.compile(r"^\d{1,2}[/\-]\d{1,2}[/\-]\d{4}\s+\d{1,2}:\d{2}"),
    re.compile(r"^\d{4}[/\-]\d{1,2}[/\-]\d{1,2}[T\s]\d{1,2}:\d{2}"),
]

_BOOLEAN_MAP = {
    "true": True, "false": False,
    "yes": True, "no": False,
    "y": True, "n": False,
    "1": True, "0": False,
}


def infer_data_type(value: Any) -> str:
    """
    Infer the basic data type of a raw value.

    Returns one of: text | integer | decimal | date | datetime | boolean | empty
    """
    if value is None:
        return "empty"

    s = str(value).strip()

    if s == "" or s.lower() in ("none", "nan", "null", "-", "n/a", "na"):
        return "empty"

    # Boolean
    if s.lower() in _BOOLEAN_MAP:
        return "boolean"

    # DateTime (must check before date)
    for pat in _DATETIME_PATTERNS:
        if pat.match(s):
            return "datetime"

    # Date
    for pat, _ in _DATE_PATTERNS:
        if pat.match(s):
            return "date"

    # Numeric — strip commas and spaces but NOT leading zeros intentionally
    numeric_s = s.replace(",", "").replace(" ", "")
    # Integer: no decimal point, not leading-zero padded (00123 stays text)
    if re.match(r"^-?\d+$", numeric_s):
        # Preserve leading-zero strings as text (e.g. "00123" or "007")
        if s.lstrip("-").startswith("0") and len(s.lstrip("-")) > 1 and "." not in s:
            return "text"
        return "integer"

    # Decimal
    if re.match(r"^-?\d+\.\d*$", numeric_s) or re.match(r"^-?\.\d+$", numeric_s):
        return "decimal"

    return "text"


def normalize_value(value: Any, data_type: str) -> Any:
    """
    Produce the normalized representation of a value.

    Rules:
    - text      → stripped string
    - integer   → int
    - decimal   → float, trailing zeros removed (579.250 → 579.25)
    - date      → ISO string YYYY-MM-DD
    - datetime  → ISO string
    - boolean   → True/False
    - empty     → None
    """
    if value is None:
        return None

    s = str(value).strip()

    if data_type == "empty":
        return None

    if data_type == "boolean":
        return _BOOLEAN_MAP.get(s.lower(), None)

    if data_type == "integer":
        try:
            return int(s.replace(",", "").replace(" ", ""))
        except (ValueError, TypeError):
            return s

    if data_type == "decimal":
        try:
            numeric_s = s.replace(",", "").replace(" ", "")
            return float(numeric_s)
        except (ValueError, TypeError):
            return s

    if data_type == "date":
        for pat, fmt in _DATE_PATTERNS:
            if pat.match(s):
                try:
                    # Parse with the detected format, always output ISO
                    # Handle ambiguous DD/MM/YYYY vs MM/DD/YYYY:
                    # We prefer DD/MM/YYYY (Indian convention)
                    parts = re.split(r"[/\-]", s)
                    if len(parts) == 3:
                        if len(parts[2]) == 4:          # last part is year → DD/MM/YYYY
                            d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
                        else:                            # YYYY-MM-DD
                            y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
                        return f"{y:04d}-{m:02d}-{d:02d}"
                except Exception:
                    pass
        return s  # Could not parse, return as-is

    if data_type == "datetime":
        # Best-effort ISO conversion
        try:
            # Try a few formats
            for fmt in (
                "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
            ):
                try:
                    return datetime.strptime(s, fmt).isoformat()
                except ValueError:
                    continue
        except Exception:
            pass
        return s

    # text
    return s


# ─────────────────────────────────────────────────────────────────────────────
# Column-name cleaning
# ─────────────────────────────────────────────────────────────────────────────

def _clean_column_name(raw_name: str) -> str:
    """
    Clean raw column names from scanner output.
    - 'Unnamed: 1' → 'Column 2' (1-based for display)
    - Strips extra whitespace
    """
    s = str(raw_name).strip()
    # pandas 'Unnamed: N' columns
    match = re.match(r"^Unnamed:\s*(\d+)$", s, re.IGNORECASE)
    if match:
        col_index = int(match.group(1))
        return f"Column {col_index + 1}"
    return s


# ─────────────────────────────────────────────────────────────────────────────
# Column dominant type
# ─────────────────────────────────────────────────────────────────────────────

def _dominant_type(types: List[str]) -> str:
    """
    Given a list of inferred types for all cells in a column,
    return the dominant non-empty type.
    """
    non_empty = [t for t in types if t != "empty"]
    if not non_empty:
        return "empty"
    # Most common
    from collections import Counter
    return Counter(non_empty).most_common(1)[0][0]


# ─────────────────────────────────────────────────────────────────────────────
# Main normalization entry point
# ─────────────────────────────────────────────────────────────────────────────

def normalize_document(
    raw_extraction: Dict,
    document_id: Optional[int] = None,
    file_name: str = "",
) -> Dict:
    """
    Convert raw scanner output into a NormalizedDocument dict.

    raw_extraction is the parsed JSON from ExtractedData.extracted_text, which
    has the shape:
        {
            "file_name": "...",
            "document_type": "...",
            "tables": [
                {
                    "table_name": "...",
                    "columns": ["Col1", "Col2", ...],
                    "rows": [["val", "val", ...], ...]
                }
            ]
        }

    Returns a dict matching NormalizedDocumentSchema.
    """
    tables_raw = raw_extraction.get("tables", [])
    document_type = raw_extraction.get("document_type", "")

    normalized_tables = []

    for table_idx, table in enumerate(tables_raw):
        table_id = f"table_{table_idx + 1}"
        raw_columns: List[str] = table.get("columns", [])
        raw_rows: List[List] = table.get("rows", [])
        sheet_name: str = table.get("table_name", "") or ""

        # Build column descriptors with stable IDs
        columns = []
        col_types_per_col: Dict[int, List[str]] = {i: [] for i in range(len(raw_columns))}

        for col_idx, raw_col in enumerate(raw_columns):
            col_id = f"col_{col_idx + 1}"
            cleaned_name = _clean_column_name(raw_col)
            columns.append({
                "id": col_id,
                "index": col_idx,
                "name": cleaned_name,
                "original_name": str(raw_col).strip(),
                "data_type": "text",  # Will be updated after scanning rows
            })

        # Build rows with stable IDs and per-cell normalization
        normalized_rows = []
        for row_idx, raw_row in enumerate(raw_rows):
            row_id = f"row_{row_idx + 1}"
            cells: Dict[str, Any] = {}           # normalized values
            original_cells: Dict[str, Any] = {}  # raw values

            for col_idx, col_def in enumerate(columns):
                col_id = col_def["id"]
                raw_val = raw_row[col_idx] if col_idx < len(raw_row) else None
                dtype = infer_data_type(raw_val)
                norm_val = normalize_value(raw_val, dtype)

                cells[col_id] = norm_val
                original_cells[col_id] = raw_val

                # Accumulate per-column type info
                if col_idx in col_types_per_col:
                    col_types_per_col[col_idx].append(dtype)

            normalized_rows.append({
                "id": row_id,
                "index": row_idx,
                "cells": cells,
                "original_cells": original_cells,
            })

        # Back-fill dominant data type on each column descriptor
        for col_idx, col_def in enumerate(columns):
            col_def["data_type"] = _dominant_type(col_types_per_col.get(col_idx, []))

        normalized_tables.append({
            "id": table_id,
            "index": table_idx,
            "sheet_name": sheet_name or None,
            "title": sheet_name or None,
            "columns": columns,
            "rows": normalized_rows,
            "row_count": len(normalized_rows),
            "col_count": len(columns),
        })

    return {
        "document_id": document_id,
        "file_name": file_name or raw_extraction.get("file_name", ""),
        "document_type": document_type or None,
        "tables": normalized_tables,
        "normalized_at": datetime.utcnow().isoformat(),
    }
