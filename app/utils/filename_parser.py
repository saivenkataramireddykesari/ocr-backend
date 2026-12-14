"""
Filename parser utility.
Extracts division code, division name, and stockist code from filenames following the naming convention.
"""

import re
import logging
import hashlib
import calendar
from typing import Optional, Dict, Any, List, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)

MONTH_NAME_MAP = {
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

# Centralized Division Mapping (Code -> Full Division Name)
DIVISION_MAP = {
    "MAX": "MAXIMUS",
    "GLA": "GLADIUS",
    "GLS": "GLADIUS",
    "GLST": "GLADIUS",
    "STI": "STIMULUS",
    "STIM": "STIMULUS",
    "NUC": "NUCLEUS",
    "IMP": "IMPETUS",
}

# Alias for backwards compatibility
DIVISION_MAPPING = DIVISION_MAP


def parse_filename(file_name: str) -> Dict[str, Any]:
    """
    Parse filename to extract division code, mapped division name, and stockist code.
    
    Filename format: DIVISION-CITY-BM_STOCKISTCODE_sales_..._timestamp.ext
    Example: MAX-AURANGABAD-BM_MHBLD02_sales_rajat may 26_2026_05_31_23_27_16.PDF
    
    Returns structured dictionary with:
    - filename: Original filename
    - division_code: e.g. "MAX"
    - division_name: e.g. "MAXIMUS"
    - stockist_code: e.g. "MHBLD02"
    - is_valid: bool
    - error: Optional error message string
    """
    result = {
        "filename": file_name,
        "division_code": None,
        "division_name": None,
        "stockist_code": None,
        "stocklist_code": None,  # Backwards compatibility alias
        "city": None,
        "territory": None,
        "region": None,
        "store_name": None,
        "month": None,
        "year": None,
        "month_name": None,
        "is_valid": False,
        "error": None
    }
    
    try:
        if not file_name or not isinstance(file_name, str):
            result["error"] = "Invalid filename provided"
            return result

        # 1. Remove file extension
        name_without_ext = Path(file_name).stem.strip()
        
        # 2. Split by underscore to get parts
        parts = name_without_ext.split('_')
        
        if len(parts) < 2:
            result["error"] = "Filename format invalid: expected underscore separated sections"
            return result

        # 3. Extract Division Code (First part segment before hyphen or underscore)
        first_part = parts[0].strip()
        first_part_split = first_part.split('-')
        raw_div_code = first_part_split[0].strip().upper()
        
        if not raw_div_code:
            result["error"] = "Missing division code in filename"
            return result
            
        result["division_code"] = raw_div_code

        # Territory and Region parsing for extra info
        if len(first_part_split) >= 2:
            result["territory"] = f"{first_part_split[0]}-{first_part_split[1]}".upper()
            result["region"] = first_part_split[1].upper()
            result["city"] = first_part_split[1].upper()
        else:
            result["territory"] = first_part_split[0].upper()

        # 4. Convert Division Code to Division Name using DIVISION_MAP
        if raw_div_code not in DIVISION_MAP:
            result["error"] = f"Unknown division code: {raw_div_code}"
            logger.warning(f"[FILENAME PARSER] Unknown division code: {raw_div_code} in filename '{file_name}'")
            return result
            
        result["division_name"] = DIVISION_MAP[raw_div_code]

        # 5. Extract Stockist Code (immediately preceding '_sales' or part[1])
        stockist_code = None
        
        # Look for '_sales' index
        parts_lower = [p.lower() for p in parts]
        if "sales" in parts_lower:
            sales_idx = parts_lower.index("sales")
            if sales_idx > 0:
                stockist_code = parts[sales_idx - 1].strip().upper()
                
                # Store name is immediately after 'sales'
                if len(parts) > sales_idx + 1:
                    result["store_name"] = parts[sales_idx + 1]

        # Fallback to part[1] if 'sales' not in filename
        if not stockist_code and len(parts) >= 2:
            candidate = parts[1].strip().upper()
            if candidate and candidate.lower() != "sales":
                stockist_code = candidate

        if not stockist_code:
            result["error"] = "Missing stockist code in filename"
            return result

        result["stockist_code"] = stockist_code
        result["stocklist_code"] = stockist_code  # Alias

        # Validated successfully
        result["is_valid"] = True

        # 6. Extract target sales Month and Year from filename
        month_num, year_num = extract_month_year_from_filename(file_name)
        result["month"] = month_num
        result["year"] = year_num
        result["month_name"] = calendar.month_name[month_num] if month_num else None
        
        logger.info(
            f"\n[FILENAME PARSER]\n"
            f"Filename: {file_name}\n"
            f"Division Code: {result['division_code']}\n"
            f"Division Name: {result['division_name']}\n"
            f"Stockist Code: {result['stockist_code']}"
        )
        
    except Exception as e:
        logger.error(f"[FILENAME PARSER] Exception parsing {file_name}: {e}", exc_info=True)
        result["error"] = f"Parsing error: {str(e)}"
        result["is_valid"] = False

    return result


def _extract_numeric_date_month_year(text: str) -> Tuple[Optional[int], Optional[int]]:
    """Extract (month, year) from numeric date patterns in a filename stem."""
    # 1. Trailing upload timestamp: YYYY_MM_DD_HH_MM_SS
    ts_match = re.search(r'(?<!\d)(\d{4})[-_](\d{2})[-_](\d{2})[-_]\d{2}[-_]\d{2}[-_]\d{2}(?!\d)', text)
    ts_month, ts_year = None, None
    if ts_match:
        y, m, d = int(ts_match.group(1)), int(ts_match.group(2)), int(ts_match.group(3))
        if 2000 <= y <= 2099 and 1 <= m <= 12 and 1 <= d <= 31:
            ts_month, ts_year = m, y

    # 2. Descriptive YYYY-MM-DD or YYYY_MM_DD (not part of trailing HH_MM_SS timestamp)
    text_no_ts = text[:ts_match.start()] if ts_match else text
    ymd_match = re.search(r'(?<!\d)(\d{4})[-_](\d{2})[-_](\d{2})(?!\d)', text_no_ts)
    if ymd_match:
        y, m, d = int(ymd_match.group(1)), int(ymd_match.group(2)), int(ymd_match.group(3))
        if 2000 <= y <= 2099 and 1 <= m <= 12 and 1 <= d <= 31:
            return m, y

    # 3. Descriptive compact YYYYMMDD (e.g., IMG-20260901, Screenshot_20260502)
    compact_match = re.search(r'(?<!\d)(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)', text_no_ts)
    if compact_match:
        return int(compact_match.group(2)), int(compact_match.group(1))

    # 4. Descriptive DD-MM-YYYY / DD_MM_YYYY
    dmy_match = re.search(r'(?<!\d)(\d{2})[-_](\d{2})[-_](20\d{2})(?!\d)', text_no_ts)
    if dmy_match:
        d, m, y = int(dmy_match.group(1)), int(dmy_match.group(2)), int(dmy_match.group(3))
        if 1 <= m <= 12 and 1 <= d <= 31:
            return m, y

    # 5. Fall back to trailing upload timestamp
    if ts_month and ts_year:
        return ts_month, ts_year

    return None, None


def extract_month_year_from_filename(file_name: str) -> Tuple[Optional[int], Optional[int]]:
    """
    Extract (month, year) from a filename.

    Priority:
    1. Explicit sales month keyword in the filename (e.g., 'aug 26', 'AUG26', 'July 2026', 'December'),
       using any adjacent year (4-digit or 2-digit 20-39) or falling back to the numeric date's year.
    2. Numeric date / upload timestamp in the filename (e.g., '2026-11-20', '2026_11_20_14_53_07').
    """
    if not file_name or not isinstance(file_name, str):
        return None, None

    stem = Path(file_name).stem.strip()
    numeric_month, numeric_year = _extract_numeric_date_month_year(stem)

    # Search for month keyword in the descriptive section (after '_sales_' if present)
    search_area = stem
    sales_match = re.search(r'_sales_', stem, re.IGNORECASE)
    if sales_match:
        search_area = stem[sales_match.end():]
    # Strip trailing upload timestamp before searching for month keyword
    search_area = re.sub(r'[_-]?\d{4}[-_]\d{2}[-_]\d{2}[-_]\d{2}[-_]\d{2}[-_]\d{2}$', '', search_area)

    month_kw_pattern = (
        r'(?<![a-zA-Z])'
        r'(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|'
        r'august|aug|september|sept|sep|october|oct|november|nov|december|dec)'
        r'(?![a-zA-Z])'
        r"(?:[\s._'\-]*(?:(20\d{2})|(\d{2})(?!\d)))?"
    )
    kw_match = re.search(month_kw_pattern, search_area, re.IGNORECASE)
    if kw_match:
        month_num = MONTH_NAME_MAP[kw_match.group(1).lower()]
        year_num = None
        if kw_match.group(2):
            year_num = int(kw_match.group(2))
        elif kw_match.group(3):
            two_digit = int(kw_match.group(3))
            if 20 <= two_digit <= 39:
                year_num = 2000 + two_digit
        if year_num is None:
            # Check if a 4-digit year appears elsewhere in search_area (e.g. 'Jan 05_2023')
            four_digit = re.search(r'(?<!\d)(20\d{2})(?!\d)', search_area)
            if four_digit:
                year_num = int(four_digit.group(1))
            else:
                year_num = numeric_year
        return month_num, year_num

    return numeric_month, numeric_year


def get_division_from_code(division_code: str) -> str:
    """
    Get full division name from division code.
    """
    if not division_code:
        return ""
    code_upper = division_code.strip().upper()
    return DIVISION_MAP.get(code_upper, code_upper)


def extract_stocklist_from_text(text: str) -> Optional[str]:
    """
    Extract stocklist code from text content using regex patterns.
    """
    pattern = r'\b[A-Z]{2}[A-Z0-9]{3,6}\b'
    matches = re.findall(pattern, text.upper())
    filtered = [
        match for match in matches 
        if match not in ['IMG', 'JPG', 'PNG', 'PDF', 'DOC', 'XLS', 'CSV']
    ]
    return filtered[0] if filtered else None


def build_mapping_key(
    file_name: str = "",
    division: Optional[str] = None,
    stockist_code: Optional[str] = None,
    document_type: Optional[str] = None,
    file_extension: Optional[str] = None
) -> str:
    """
    Build a reusable mapping key based on:
    division, stockist code, document type, and file extension.
    
    Format: DIVISION|STOCKIST_CODE|DOC_TYPE|EXTENSION
    Example: MAXIMUS|MHBLD02|sales|pdf
    """
    parsed = parse_filename(file_name) if file_name else {}

    # 1. Division (normalize using DIVISION_MAP if code, else name)
    raw_div = division or parsed.get("division_name") or parsed.get("division_code") or "UNKNOWN"
    div_clean = DIVISION_MAP.get(raw_div.strip().upper(), raw_div.strip().upper())

    # 2. Stockist Code
    raw_stk = stockist_code or parsed.get("stockist_code") or parsed.get("stocklist_code") or "UNKNOWN"
    stk_clean = raw_stk.strip().upper()

    # 3. Document Type
    raw_doc = document_type or "sales"
    doc_clean = raw_doc.strip().lower()

    # 4. File Extension
    if file_extension:
        ext_clean = file_extension.strip().lower().lstrip('.')
    elif file_name and '.' in file_name:
        ext_clean = Path(file_name).suffix.lower().lstrip('.')
    else:
        ext_clean = "unknown"

    return f"{div_clean}|{stk_clean}|{doc_clean}|{ext_clean}"


def compute_header_fingerprint(columns: List[str]) -> str:
    """
    Compute SHA-256 header fingerprint for extracted column names.
    Columns are stripped, lowercased, sorted, joined by '|', and hashed.
    """
    if not columns:
        return ""
    normalized = [str(col).strip().lower() for col in columns if col and str(col).strip()]
    if not normalized:
        return ""
    normalized.sort()
    header_string = "|".join(normalized)
    return hashlib.sha256(header_string.encode('utf-8')).hexdigest()


