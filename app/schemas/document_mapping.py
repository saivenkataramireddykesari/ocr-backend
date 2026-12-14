"""
Pydantic schemas for:
  - Normalized document representation (NormalizedDocument, NormalizedTable, etc.)
  - Document mapping CRUD (DocumentMappingCreateRequest, DocumentMappingResponse, etc.)

These are NEW schemas that do NOT replace or conflict with existing schemas.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field


# ─────────────────────────────────────────────────────────────────────────────
# Normalized document representation
# ─────────────────────────────────────────────────────────────────────────────

class NormalizedCellSchema(BaseModel):
    """A single cell with its original and normalized value."""
    original_value: Optional[Any] = Field(None, description="Raw value from scanner output")
    normalized_value: Optional[Any] = Field(None, description="Cleaned / typed value")
    data_type: str = Field("empty", description="Inferred type: text|integer|decimal|date|datetime|boolean|empty")
    row_index: int = Field(..., description="Zero-based row index")
    col_index: int = Field(..., description="Zero-based column index")


class NormalizedColumnSchema(BaseModel):
    """Column descriptor with a stable ID."""
    id: str = Field(..., description="Stable ID, e.g. col_1")
    index: int = Field(..., description="Zero-based column index")
    name: str = Field(..., description="Display name (cleaned)")
    original_name: str = Field(..., description="Raw column name from scanner")
    data_type: str = Field("text", description="Dominant data type for the column")


class NormalizedRowSchema(BaseModel):
    """Row with stable ID. Cells keyed by column ID."""
    id: str = Field(..., description="Stable ID, e.g. row_1")
    index: int = Field(..., description="Zero-based row index")
    cells: Dict[str, Any] = Field(
        default_factory=dict,
        description="Normalized cell values keyed by column ID (col_1, col_2, …)"
    )
    original_cells: Dict[str, Any] = Field(
        default_factory=dict,
        description="Original raw values keyed by column ID — preserved for debugging"
    )


class NormalizedTableSchema(BaseModel):
    """One table within a document."""
    id: str = Field(..., description="Stable ID, e.g. table_1")
    index: int = Field(..., description="Zero-based table index")
    sheet_name: Optional[str] = Field(None, description="Sheet name (Excel) or table title")
    title: Optional[str] = Field(None, description="Optional human title")
    columns: List[NormalizedColumnSchema] = Field(default_factory=list)
    rows: List[NormalizedRowSchema] = Field(default_factory=list)
    row_count: int = Field(0)
    col_count: int = Field(0)


class NormalizedDocumentSchema(BaseModel):
    """Top-level normalized document, one per scanned file."""
    document_id: Optional[int] = Field(None, description="ID in extracted_data table")
    file_name: str = Field(..., description="Original file name")
    document_type: Optional[str] = Field(None)
    tables: List[NormalizedTableSchema] = Field(default_factory=list)
    normalized_at: Optional[str] = Field(None, description="ISO timestamp of normalization")


# ─────────────────────────────────────────────────────────────────────────────
# Mapping structures
# ─────────────────────────────────────────────────────────────────────────────

class RowMatchingSchema(BaseModel):
    """Key-based row matching config. Row NUMBERS are never stored."""
    source_key: str = Field(..., description="Source column name used as row key")
    database_key: str = Field(..., description="Database column name used as row key")


class ColumnMappingEntrySchema(BaseModel):
    """One source-column → database-column mapping pair."""
    source_column_id: str = Field(..., description="Stable column ID from normalized data, e.g. col_1")
    source_column_name: str = Field(..., description="Display name of the source column")
    database_column: str = Field(..., description="Database column name")
    enabled: bool = Field(True, description="Whether this mapping is active for comparison")


class ExplicitRowMappingSchema(BaseModel):
    """Explicit mapping between a source row index and a database row index."""
    source_index: int = Field(..., description="Zero-based index of the row in the source file")
    db_index: int = Field(..., description="Zero-based index of the row in the database table")
    pair_index: int = Field(..., description="Order/ID of this pair in the UI")


class KeyCorrectionSchema(BaseModel):
    """Manual row-key correction mapping between source product/key value and database product/key value."""
    source_value: str = Field(..., description="Original unmatched source product/key string")
    db_value: str = Field(..., description="Target database product/key string selected by user")


# ─────────────────────────────────────────────────────────────────────────────
# CRUD request / response schemas
# ─────────────────────────────────────────────────────────────────────────────

class DocumentMappingCreateRequest(BaseModel):
    """Request body for POST /api/v1/document-mappings."""
    mapping_name: str = Field(..., description="Human-readable mapping name")
    mapping_key: Optional[str] = Field(None, description="Reusable key: DIVISION|STOCKIST_CODE|DOC_TYPE|EXT")
    division: Optional[str] = Field(None, description="Division name or code, e.g. MAXIMUS")
    stockist_code: Optional[str] = Field(None, description="Stockist code, e.g. MHBLD02")
    file_extension: Optional[str] = Field(None, description="File extension, e.g. pdf")
    document_type: Optional[str] = Field(None, description="e.g. 'sales'")
    document_pattern: Optional[str] = Field(None, description="Filename pattern or key for auto-matching")
    fingerprint: Optional[str] = Field(None, description="Reserved for future fingerprint matching")
    source_table_identifier: Optional[str] = Field(None, description="table_1, table_2, etc.")

    # Row matching
    row_matching: RowMatchingSchema

    # Column mappings
    columns: List[ColumnMappingEntrySchema] = Field(default_factory=list)

    # Explicit row mappings & Key corrections
    explicit_row_mappings: List[ExplicitRowMappingSchema] = Field(default_factory=list)
    key_corrections: List[KeyCorrectionSchema] = Field(default_factory=list)

    # Link to the extracted_data record (optional — mapping may be reused across files)
    document_id: Optional[int] = Field(None, description="ID in extracted_data table")
    file_name: Optional[str] = Field(None, description="File name used to find or create the mapping")


class DocumentMappingUpdateRequest(BaseModel):
    """Request body for PUT /api/v1/document-mappings/{mapping_id}."""
    mapping_name: Optional[str] = None
    mapping_key: Optional[str] = None
    document_type: Optional[str] = None
    document_pattern: Optional[str] = None
    fingerprint: Optional[str] = None
    source_table_identifier: Optional[str] = None
    row_matching: Optional[RowMatchingSchema] = None
    columns: Optional[List[ColumnMappingEntrySchema]] = None
    explicit_row_mappings: Optional[List[ExplicitRowMappingSchema]] = None
    key_corrections: Optional[List[KeyCorrectionSchema]] = None
    status: Optional[str] = None


class DocumentMappingResponse(BaseModel):
    """Full mapping response returned to the frontend."""
    id: int
    mapping_name: str
    mapping_key: Optional[str] = None
    document_type: Optional[str] = None
    document_pattern: Optional[str] = None
    fingerprint: Optional[str] = None
    source_table_identifier: Optional[str] = None
    row_key_source: str
    row_key_database: str
    columns: List[ColumnMappingEntrySchema]
    explicit_row_mappings: List[ExplicitRowMappingSchema] = Field(default_factory=list)
    key_corrections: List[KeyCorrectionSchema] = Field(default_factory=list)
    status: str
    version: int
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    class Config:
        from_attributes = True
