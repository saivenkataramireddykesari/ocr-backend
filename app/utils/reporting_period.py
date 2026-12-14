"""
Reporting period (month & year) extraction from scanned document content.

Extracts the actual reporting month and year from extracted document JSON
(plain_text, date field, table headers, and top rows) without falling back
to current date, hardcoded defaults, or portal upload timestamps.
"""

import calendar
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


MONTH_NAME_MAP: Dict[str, int] = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_MONTH_WORDS = (
    r"january|jan|february|feb|march|mar|april|apr|may|june|jun|"
    r"july|jul|august|aug|september|sept|sep|october|oct|november|nov|december|dec"
)

# Single-date regex building blocks (Indian DD-MM-YYYY, ISO YYYY-MM-DD, DD-MMM-YY(YY), MMM DD, YYYY)
_DATE_TOKEN_PATTERNS = [
    # 1. YYYY-MM-DD or YYYY/MM/DD
    rf"(?<!\d)(?P<y1>20\d{{2}})[-/](?P<m1>0?[1-9]|1[0-2])[-/](?P<d1>0?[1-9]|[12]\d|3[01])(?!\d)",
    # 2. DD-MM-YYYY or DD/MM/YYYY or DD.MM.YYYY
    rf"(?<!\d)(?P<d2>0?[1-9]|[12]\d|3[01])[-/.](?P<m2>0?[1-9]|1[0-2])[-/.](?P<y2>20\d{{2}})(?!\d)",
    # 3. DD-MMM-YYYY or DD-MMM-YY (e.g., 01-Apr-26, 31/Aug/2026, 28-Feb-26)
    rf"(?<!\d)(?P<d3>0?[1-9]|[12]\d|3[01])[-/.\s]+(?P<mn3>{_MONTH_WORDS})[-/.\s]+(?P<y3>(?:20)?\d{{2}})(?!\d)",
    # 4. MMM DD, YYYY (e.g., Aug 25, 2026 or Sep 1,2026)
    rf"(?<![a-zA-Z])(?P<mn4>{_MONTH_WORDS})[-/.\s,]+(?P<d4>0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?[-/.\s,]+(?P<y4>20\d{{2}})(?!\d)",
    # 5. DD-MM-YY or DD/MM/YY or DD.MM.YY (2-digit year 20-39)
    rf"(?<!\d)(?P<d5>0?[1-9]|[12]\d|3[01])[-/.](?P<m5>0?[1-9]|1[0-2])[-/.](?P<y5>[2-3]\d)(?!\d)",
]

_SINGLE_DATE_RE = re.compile("|".join(_DATE_TOKEN_PATTERNS), re.IGNORECASE)

# Date range: <DATE1> (to | upto | up to | through | till | - | –) [Date :] <DATE2>
_ANY_DATE_RAW = (
    r"(?:"
    r"20\d{2}[-/]\d{1,2}[-/]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]20\d{2}"
    rf"|\d{{1,2}}[-/.\s]+(?:{_MONTH_WORDS})[-/.\s]+(?:20)?\d{{2}}"
    rf"|(?:{_MONTH_WORDS})[-/.\s,]+\d{{1,2}}(?:st|nd|rd|th)?[-/.\s,]+20\d{{2}}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.][2-3]\d"
    r")"
)

_DATE_RANGE_RE = re.compile(
    rf"(?P<start>{_ANY_DATE_RAW})\s*(?:to|upto|up\s+to|through|till|-|–)\s*(?:date\s*[:\s]*)?(?P<end>{_ANY_DATE_RAW})",
    re.IGNORECASE,
)

# Month + Year expression (e.g., MAY-2026, July'26, Feb '26, Nov 2026, 12/2025)
_MONTH_YEAR_WORD_RE = re.compile(
    rf"(?<![a-zA-Z])(?P<mn>{_MONTH_WORDS})(?![a-zA-Z])[\s._'\-,/]*(?P<yr>20\d{{2}}|(?<!\d)[2-3]\d(?!\d))",
    re.IGNORECASE,
)
_YEAR_MONTH_WORD_RE = re.compile(
    rf"(?<!\d)(?P<yr>20\d{{2}})[\s._'\-,/]+(?P<mn>{_MONTH_WORDS})(?![a-zA-Z])",
    re.IGNORECASE,
)
_MONTH_YEAR_NUM_RE = re.compile(
    r"(?<![\d./-])(?P<m>0?[1-9]|1[0-2])[-/](?P<y>20\d{2})(?![\d./-])"
)
_YEAR_MONTH_NUM_RE = re.compile(
    r"(?<![\d./-])(?P<y>20\d{2})[-/](?P<m>0?[1-9]|1[0-2])(?![\d./-])"
)

_PRINT_NOISE_RE = re.compile(
    r"(?:printed\s+on|print\s+datetime|generated\s+on|download(?:ed)?\s+on|timestamp|"
    r"opening\s+(?:stock|bal(?:ance)?)\s+as\s+on|prev(?:ious)?\.?\s+month|last\s+month)",
    re.IGNORECASE,
)


def _normalize_year(year_str: str) -> Optional[int]:
    y = int(year_str)
    if len(year_str) == 2:
        y = 2000 + y
    if 2000 <= y <= 2099:
        return y
    return None


def _parse_single_date(text: str) -> Optional[date]:
    """Parse a single date string into a datetime.date if valid."""
    if not text:
        return None
    m = _SINGLE_DATE_RE.search(text.strip())
    if not m:
        return None
    try:
        if m.group("y1"):
            return date(int(m.group("y1")), int(m.group("m1")), int(m.group("d1")))
        if m.group("y2"):
            return date(int(m.group("y2")), int(m.group("m2")), int(m.group("d2")))
        if m.group("mn3"):
            yr = _normalize_year(m.group("y3"))
            if yr is None:
                return None
            return date(yr, MONTH_NAME_MAP[m.group("mn3").lower()], int(m.group("d3")))
        if m.group("mn4"):
            return date(int(m.group("y4")), MONTH_NAME_MAP[m.group("mn4").lower()], int(m.group("d4")))
        if m.group("y5"):
            yr = _normalize_year(m.group("y5"))
            if yr is None:
                return None
            return date(yr, int(m.group("m5")), int(m.group("d5")))
    except ValueError:
        return None
    return None


def _strip_print_lines(text: str) -> str:
    """Remove lines that look like print/generation timestamps rather than reporting periods."""
    if not text:
        return ""
    kept = []
    for line in text.splitlines():
        if _PRINT_NOISE_RE.search(line):
            # Keep line only if it also explicitly contains a period range
            if _DATE_RANGE_RE.search(line):
                kept.append(line)
        else:
            kept.append(line)
    return "\n".join(kept)


def _collect_content_segments(extracted_content: Dict[str, Any]) -> Dict[str, List[str]]:
    """Collect text segments from extracted document JSON grouped by reliability."""
    plain_text = str(extracted_content.get("plain_text") or "")
    date_field = str(extracted_content.get("date") or "")

    table_headers: List[str] = []
    table_banner_rows: List[str] = []
    table_data_rows: List[str] = []

    for table in extracted_content.get("tables") or []:
        tname = str(table.get("table_name") or "").strip()
        if tname:
            table_headers.append(tname)

        raw_cols = [str(c).strip() for c in (table.get("columns") or [])]
        unnamed_count = sum(1 for c in raw_cols if not c or c.startswith("Unnamed:"))
        has_unnamed_cols = unnamed_count > 0 or len(raw_cols) <= 2

        cols = [c for c in raw_cols if c and not c.startswith("Unnamed:")]
        if cols:
            table_headers.append(" | ".join(cols))

        for row in (table.get("rows") or [])[:12]:
            if isinstance(row, list):
                cells = [str(cell).strip() for cell in row if cell is not None and str(cell).strip()]
            elif isinstance(row, dict):
                cells = [str(v).strip() for v in row.values() if v is not None and str(v).strip()]
            else:
                cells = []
            if not cells:
                continue
            joined = " | ".join(cells)
            # Banner rows are rows in headerless/merged sheets (e.g. Unnamed columns or <= 2 non-empty cells)
            if has_unnamed_cols or len(cells) <= 2:
                table_banner_rows.append(joined)
            else:
                table_data_rows.append(joined)

    return {
        "plain_text": [plain_text] if plain_text else [],
        "table_headers": table_headers,
        "table_banner_rows": table_banner_rows,
        "table_data_rows": table_data_rows,
        "date_field": [date_field] if date_field else [],
    }


def _find_period_range(texts: List[str]) -> Optional[Tuple[int, int, str, str]]:
    """
    Find a monthly reporting date range and return (month, year, matched_text, source).
    Prioritizes date ranges where start and end dates belong to the same month & year;
    falls back to short billing-cycle ranges (<= 45 days) using the end date.
    """
    cross_month_candidate: Optional[Tuple[int, int, str, str]] = None
    for txt in texts:
        for match in _DATE_RANGE_RE.finditer(txt):
            start_d = _parse_single_date(match.group("start"))
            end_d = _parse_single_date(match.group("end"))
            if not start_d or not end_d or end_d < start_d:
                continue
            if start_d.month == end_d.month and start_d.year == end_d.year:
                return end_d.month, end_d.year, match.group(0).strip(), "extracted_period_range"
            span_days = (end_d - start_d).days
            if span_days <= 45 and cross_month_candidate is None:
                cross_month_candidate = (end_d.month, end_d.year, match.group(0).strip(), "extracted_cycle_range")
    return cross_month_candidate


def _find_month_year_phrase(texts: List[str]) -> Optional[Tuple[int, int, str]]:
    """Find explicit 'Month YY/YYYY', 'YYYY Month', 'MM/YYYY', or 'YYYY-MM' expressions in text."""
    for txt in texts:
        m = _MONTH_YEAR_WORD_RE.search(txt)
        if m:
            month_num = MONTH_NAME_MAP[m.group("mn").lower()]
            year_num = _normalize_year(m.group("yr"))
            if year_num:
                return month_num, year_num, m.group(0).strip()

        m_ym = _YEAR_MONTH_WORD_RE.search(txt)
        if m_ym:
            month_num = MONTH_NAME_MAP[m_ym.group("mn").lower()]
            year_num = _normalize_year(m_ym.group("yr"))
            if year_num:
                return month_num, year_num, m_ym.group(0).strip()

        m_num = _MONTH_YEAR_NUM_RE.search(txt)
        if m_num:
            month_num = int(m_num.group("m"))
            year_num = _normalize_year(m_num.group("y"))
            if year_num:
                return month_num, year_num, m_num.group(0).strip()

        m_ynum = _YEAR_MONTH_NUM_RE.search(txt)
        if m_ynum:
            month_num = int(m_ynum.group("m"))
            year_num = _normalize_year(m_ynum.group("y"))
            if year_num:
                return month_num, year_num, m_ynum.group(0).strip()
    return None


def _strip_long_ranges(text: str) -> str:
    """Remove multi-month date ranges (span > 45 days) such as fiscal year headers."""
    def _repl(match: re.Match) -> str:
        start_d = _parse_single_date(match.group("start"))
        end_d = _parse_single_date(match.group("end"))
        if start_d and end_d and abs((end_d - start_d).days) > 45:
            return " "
        return match.group(0)
    return _DATE_RANGE_RE.sub(_repl, text)


def _find_single_date(texts: List[str]) -> Optional[Tuple[int, int, str]]:
    """Find a single date in non-print-timestamp text."""
    for txt in texts:
        clean = _strip_long_ranges(_strip_print_lines(txt))
        m = _SINGLE_DATE_RE.search(clean)
        if m:
            d = _parse_single_date(m.group(0))
            if d:
                return d.month, d.year, m.group(0).strip()
    return None


def _row_cell_value(row: Any, idx: int, col_name: str) -> str:
    """Safely extract a stripped cell string from a list or dict table row."""
    if isinstance(row, list) and len(row) > idx:
        val = row[idx]
    elif isinstance(row, dict):
        val = row.get(col_name)
    else:
        return ""
    return "" if val is None else str(val).strip()


def _strip_trailing_dot_zero(val: str) -> str:
    return val[:-2] if val.endswith(".0") and val[:-2].isdigit() else val


def _find_tabular_date_column_period(extracted_content: Dict[str, Any]) -> Optional[Tuple[int, int, str]]:
    """
    If a spreadsheet/table has explicit Month/Year columns or a date column where all
    non-empty rows share a single (month, year), extract it. Mixed months return None.
    """
    for table in extracted_content.get("tables") or []:
        cols = [str(c).strip() for c in (table.get("columns") or [])]
        rows = table.get("rows") or []
        if not cols or not rows:
            continue

        lower_cols = [c.lower() for c in cols]

        # Case 1: Explicit Month and Year columns
        if "month" in lower_cols and "year" in lower_cols:
            m_idx = lower_cols.index("month")
            y_idx = lower_cols.index("year")
            pairs = set()
            for row in rows:
                mv = _strip_trailing_dot_zero(_row_cell_value(row, m_idx, cols[m_idx]))
                yv = _strip_trailing_dot_zero(_row_cell_value(row, y_idx, cols[y_idx]))
                if not mv or not yv:
                    continue
                month_num = MONTH_NAME_MAP.get(mv.lower())
                if month_num is None and mv.isdigit():
                    month_num = int(mv) if 1 <= int(mv) <= 12 else None
                year_num = _normalize_year(yv) if yv.isdigit() else None
                if month_num and year_num:
                    pairs.add((month_num, year_num))
            if len(pairs) == 1:
                m, y = next(iter(pairs))
                return m, y, f"Month={m}, Year={y}"

        # Case 2: FromDt/ToDt or StartDate/EndDate pairs
        from_col = next((i for i, lc in enumerate(lower_cols) if lc in {"fromdt", "from_dt", "from_date", "start_date", "period_from"}), None)
        to_col = next((i for i, lc in enumerate(lower_cols) if lc in {"todt", "to_dt", "to_date", "end_date", "period_to"}), None)
        if from_col is not None and to_col is not None:
            pairs = set()
            for row in rows:
                fv = _row_cell_value(row, from_col, cols[from_col])
                tv = _row_cell_value(row, to_col, cols[to_col])
                sd = _parse_single_date(fv)
                ed = _parse_single_date(tv)
                if sd and ed and ed >= sd and (ed - sd).days <= 45:
                    pairs.add((ed.month, ed.year))
            if len(pairs) == 1:
                m, y = next(iter(pairs))
                return m, y, f"columns:{cols[from_col]}..{cols[to_col]}"

        # Case 3: Single date columns (todt, end_date, invoice_date, bill_date, date, etc.)
        date_col_indices = [
            i for i, lc in enumerate(lower_cols)
            if lc in {
                "todt", "to_dt", "to_date", "end_date", "period_to",
                "date", "invoice_date", "invoice_dt", "inv_date",
                "bill_date", "bill_dt", "sales_date", "statement_date",
                "doc_date", "trans_date", "tran_date", "period",
            }
        ]
        for idx in date_col_indices:
            pairs = set()
            for row in rows:
                val = _row_cell_value(row, idx, cols[idx])
                if not val:
                    continue
                d = _parse_single_date(val)
                if d:
                    pairs.add((d.month, d.year))
            if len(pairs) == 1:
                m, y = next(iter(pairs))
                return m, y, f"column:{cols[idx]}"
    return None


def _extract_filename_sales_keyword_period(file_name: Optional[str]) -> Optional[Tuple[int, int, str]]:
    """
    Fallback ONLY when scanned content lacks a reporting period:
    checks for an explicit sales month+year keyword in the descriptive filename
    (e.g., 'aug 26', 'NOV 2026'), ignoring portal upload timestamps.
    """
    if not file_name or not isinstance(file_name, str):
        return None
    stem = Path(file_name).stem.strip()
    search_area = stem
    sales_match = re.search(r"_sales_", stem, re.IGNORECASE)
    if sales_match:
        search_area = stem[sales_match.end():]
    # Strip trailing portal upload timestamp (_YYYY_MM_DD_HH_MM_SS)
    search_area = re.sub(r"[_-]?\d{4}[-_]\d{2}[-_]\d{2}[-_]\d{2}[-_]\d{2}[-_]\d{2}$", "", search_area)

    m = _MONTH_YEAR_WORD_RE.search(search_area)
    if m:
        month_num = MONTH_NAME_MAP[m.group("mn").lower()]
        year_num = _normalize_year(m.group("yr"))
        if year_num:
            return month_num, year_num, m.group(0).strip()
    return None


def extract_reporting_period(
    extracted_content: Optional[Dict[str, Any]] = None,
    file_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Identify the reporting (month, year) from the scanned file content itself.

    Never uses current system month/year, hardcoded defaults, or portal upload
    timestamps. Returns is_identified=False if month and year cannot be determined.
    """
    def _build(month: Optional[int], year: Optional[int], source: Optional[str], matched: Optional[str]) -> Dict[str, Any]:
        identified = month is not None and year is not None and 1 <= month <= 12
        return {
            "month": month if identified else None,
            "year": year if identified else None,
            "month_name": calendar.month_name[month] if identified else None,
            "source": source if identified else None,
            "matched_text": matched if identified else None,
            "is_identified": identified,
        }

    if isinstance(extracted_content, dict) and extracted_content:
        segs = _collect_content_segments(extracted_content)
        banner_texts = segs["table_headers"] + segs["table_banner_rows"]

        # 1. Explicit date range in plain_text / table headers / banner rows / date field / top data rows
        found_range = _find_period_range(
            segs["plain_text"] + banner_texts + segs["date_field"] + segs["table_data_rows"][:5]
        )
        if found_range:
            return _build(found_range[0], found_range[1], found_range[3], found_range[2])

        # 2. Explicit Month + Year phrase in table headers / banner rows / date field / clean plain_text / top data rows
        clean_plain = [_strip_print_lines(t) for t in segs["plain_text"]]
        for src, group in [
            ("extracted_table_header", banner_texts),
            ("extracted_date_field", segs["date_field"]),
            ("extracted_text", clean_plain),
            ("extracted_table_row", segs["table_data_rows"][:5]),
        ]:
            found = _find_month_year_phrase(group)
            if found:
                return _build(found[0], found[1], src, found[2])

        # 3. Single date in date field, banner rows, or non-print lines of plain_text
        for src, group in [
            ("extracted_date_field", segs["date_field"]),
            ("extracted_table_header", banner_texts),
            ("extracted_text", clean_plain),
        ]:
            found = _find_single_date(group)
            if found:
                return _build(found[0], found[1], src, found[2])

        # 4. Consistent Month/Year or Date column across structured table rows
        found = _find_tabular_date_column_period(extracted_content)
        if found:
            return _build(found[0], found[1], "extracted_table_column", found[2])

    # 5. Last resort: explicit sales month+year keyword in descriptive filename (never upload timestamp)
    kw_found = _extract_filename_sales_keyword_period(file_name)
    if kw_found:
        return _build(kw_found[0], kw_found[1], "filename_sales_keyword", kw_found[2])

    return _build(None, None, None, None)
