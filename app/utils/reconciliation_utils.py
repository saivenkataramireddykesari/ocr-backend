import re
from typing import Any

def normalize_product_name(value: str) -> str:
    """
    Normalizes a product name string for consistent matching.
    - Converts to uppercase
    - Trims leading/trailing spaces
    - Collapses multiple spaces to a single space
    - Removes unnecessary punctuation (keeping some like / for now, can be adjusted)
    - Normalizes dots and hyphens (e.g., "XTRACAL P SUSP." and "XTRACAL P SUSP" should match)
    - Handles common OCR spacing differences (e.g., "DEKSEL NEO 60000IU SOL." and "DEKSEL NEO 60000IU SOL")
    """
    if not isinstance(value, str):
        return ""

    # Convert to uppercase and trim spaces
    normalized_value = value.upper().strip()

    # Collapse multiple spaces
    normalized_value = re.sub(r'\s+', ' ', normalized_value)

    # Remove specific punctuation and normalize dots/hyphens
    # Remove all characters that are not alphanumeric, space, or hyphen
    # This will remove periods, commas, etc., which are often formatting differences
    normalized_value = re.sub(r'[^A-Z0-9\s\-]', '', normalized_value)
    
    # Consolidate multiple spaces and trim
    normalized_value = re.sub(r'\s+', ' ', normalized_value).strip()

    # Remove all periods/dots. They are often inconsistencies.
    normalized_value = normalized_value.replace('.', '')


    # Replace multiple hyphens with a single one (if needed)
    normalized_value = re.sub(r'-+', '-', normalized_value)

    # Trim spaces around hyphens
    normalized_value = re.sub(r'\s*-\s*', '-', normalized_value)
    
    return normalized_value.strip()

def normalize_comparison_value(value: Any) -> Any:
    """
    Normalizes a comparison value (typically numeric) for consistent comparison.
    - Converts to float if possible for numeric values.
    - Treats common representations of missing values (null, None, "", "-") as None.
    """
    if value is None or value == "" or value == "-":
        return None
    
    if isinstance(value, (int, float)):
        return float(value)
    
    if isinstance(value, str):
        cleaned_value = value.strip().replace(",", "")
        # Extract the first numeric sequence (including optional minus sign and decimal)
        match = re.search(r'-?\d+(?:\.\d+)?', cleaned_value)
        if match:
            return float(match.group())
        else:
            return None # No numeric value found
            
    return None
