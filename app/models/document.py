"""
Pydantic models for document extraction data structures.
Defines the core data models used throughout the application.
"""

from typing import List, Optional, Any
from pydantic import BaseModel, Field
from datetime import datetime


class TableCell(BaseModel):
    """Represents a single cell in a table."""
    row: int = Field(..., description="Row index of the cell")
    col: int = Field(..., description="Column index of the cell")
    value: str = Field(..., description="Cell content value")
    is_header: bool = Field(default=False, description="Whether this cell is a header")


class TableColumn(BaseModel):
    """Represents a column definition in a table."""
    name: str = Field(..., description="Column name/header")
    index: int = Field(..., description="Column index")
    data_type: Optional[str] = Field(default="string", description="Data type of the column")


class TableRow(BaseModel):
    """Represents a row in a table."""
    index: int = Field(..., description="Row index")
    cells: List[str] = Field(default_factory=list, description="Cell values in the row")
    is_header: bool = Field(default=False, description="Whether this row is a header row")


class ExtractedTable(BaseModel):
    """Represents an extracted table from a document."""
    table_name: str = Field(default="", description="Name or identifier of the table")
    columns: List[str] = Field(default_factory=list, description="Column headers")
    rows: List[List[str]] = Field(default_factory=list, description="Table data rows")
    row_count: int = Field(default=0, description="Number of data rows")
    col_count: int = Field(default=0, description="Number of columns")
    has_merged_cells: bool = Field(default=False, description="Whether table has merged cells")


class DocumentMetadata(BaseModel):
    """Metadata about the extracted document."""
    file_name: str = Field(..., description="Original file name")
    file_path: str = Field(..., description="Path to the file")
    file_size: int = Field(..., description="File size in bytes")
    file_extension: str = Field(..., description="File extension")
    processed_at: datetime = Field(default_factory=datetime.now, description="Processing timestamp")
    extraction_time_ms: Optional[int] = Field(default=None, description="Extraction time in milliseconds")


class ExtractionResult(BaseModel):
    """
    Main extraction result model.
    Contains all extracted information from a document.
    """
    file_name: str = Field(..., description="Original file name")
    document_type: str = Field(default="", description="Type of document")
    company_name: Optional[str] = Field(default=None, description="Detected company name")
    date: Optional[str] = Field(default=None, description="Detected document date")
    tables: List[ExtractedTable] = Field(default_factory=list, description="Extracted tables")
    plain_text: str = Field(default="", description="Plain text content")
    metadata: Optional[DocumentMetadata] = Field(default=None, description="Document metadata")
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class ProcessingStatus(BaseModel):
    """Status of a file processing operation."""
    file_name: str = Field(..., description="File being processed")
    status: str = Field(..., description="Current status: pending, processing, completed, failed")
    message: Optional[str] = Field(default=None, description="Status message")
    started_at: Optional[datetime] = Field(default=None, description="Processing start time")
    completed_at: Optional[datetime] = Field(default=None, description="Processing completion time")
    error: Optional[str] = Field(default=None, description="Error message if failed")
