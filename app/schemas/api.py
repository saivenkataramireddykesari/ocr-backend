"""
API request and response schemas.
Defines the structure of API inputs and outputs.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


class ProcessFolderRequest(BaseModel):
    """Request schema for processing the input folder."""
    force_reprocess: bool = Field(default=False, description="Reprocess already processed files")
    file_filter: Optional[str] = Field(default=None, description="Filter files by extension (e.g., '.pdf')")


class ProcessFolderResponse(BaseModel):
    """Response schema for folder processing initiation."""
    success: bool = Field(..., description="Whether processing started successfully")
    message: str = Field(..., description="Status message")
    files_found: int = Field(..., description="Number of files found")
    files_queued: int = Field(..., description="Number of files queued for processing")
    processing_id: Optional[str] = Field(default=None, description="Unique processing batch ID")


class FileResultResponse(BaseModel):
    """Response schema for a single file extraction result."""
    success: bool = Field(..., description="Whether extraction was successful")
    file_name: str = Field(..., description="File name")
    document_id: Optional[str] = Field(default=None, description="Unique document ID for this file instance")
    data: Optional[Dict[str, Any]] = Field(default=None, description="Extracted data")
    error: Optional[str] = Field(default=None, description="Error message if failed")
    processing_time_ms: Optional[int] = Field(default=None, description="Processing time")


class AllResultsResponse(BaseModel):
    """Response schema for all processed results."""
    success: bool = Field(..., description="Whether request was successful")
    count: int = Field(..., description="Number of results")
    results: List[Dict[str, Any]] = Field(default_factory=list, description="List of extraction results")


class ProcessingProgressResponse(BaseModel):
    """Response schema for processing progress."""
    is_processing: bool = Field(..., description="Whether processing is active")
    total_files: int = Field(..., description="Total files to process")
    processed_files: int = Field(..., description="Files processed so far")
    failed_files: int = Field(..., description="Files that failed")
    current_file: Optional[str] = Field(default=None, description="Currently processing file")
    progress_percentage: float = Field(..., description="Progress percentage (0-100)")
    current_step: Optional[str] = Field(default=None, description="Current processing step")
    current_step_description: Optional[str] = Field(default=None, description="Human-readable current step")
    elapsed_time_seconds: int = Field(default=0, description="Elapsed time in seconds")
    estimated_time_remaining_seconds: int = Field(default=0, description="Estimated remaining time in seconds")
    average_time_per_file_seconds: float = Field(default=0.0, description="Average processing time per file")


class HealthCheckResponse(BaseModel):
    """Response schema for health check endpoint."""
    status: str = Field(..., description="Service status")
    timestamp: datetime = Field(default_factory=datetime.now, description="Current timestamp")
    version: str = Field(default="1.0.0", description="API version")
    gemini_api_configured: bool = Field(..., description="Whether Gemini API is configured")


class ErrorResponse(BaseModel):
    """Standard error response schema."""
    success: bool = Field(default=False, description="Success status")
    error: str = Field(..., description="Error message")
    error_code: Optional[str] = Field(default=None, description="Error code")
    details: Optional[Dict[str, Any]] = Field(default=None, description="Additional error details")


class ParsedFilenameData(BaseModel):
    """Parsed data from filename."""
    division_code: Optional[str] = Field(default=None, description="3-character division code")
    division_name: Optional[str] = Field(default=None, description="Full division name")
    stocklist_code: Optional[str] = Field(default=None, description="Stocklist code")
    city: Optional[str] = Field(default=None, description="City name")
    store_name: Optional[str] = Field(default=None, description="Store name extracted from filename")
    is_valid: bool = Field(default=False, description="Whether parsing was successful")


class DatabaseRecord(BaseModel):
    """Single database record."""
    id: int = Field(..., description="Record ID")
    division: Optional[str] = Field(default=None, description="Division name")
    division_code: Optional[str] = Field(default=None, description="Division code")
    stocklist_code: Optional[str] = Field(default=None, description="Stocklist code")
    stocklist_name: Optional[str] = Field(default=None, description="Stocklist name")
    city: Optional[str] = Field(default=None, description="City")
    product_code: Optional[str] = Field(default=None, description="Product code")
    product_name: Optional[str] = Field(default=None, description="Product name")
    quantity: Optional[int] = Field(default=None, description="Quantity")
    amount: Optional[float] = Field(default=None, description="Amount")
    month: Optional[str] = Field(default=None, description="Month")
    year: Optional[int] = Field(default=None, description="Year")
    created_at: Optional[str] = Field(default=None, description="Creation timestamp")


class DatabaseQueryResponse(BaseModel):
    """Response schema for database query by filename."""
    success: bool = Field(..., description="Whether query was successful")
    parsed_data: ParsedFilenameData = Field(..., description="Parsed filename data")
    records: List[DatabaseRecord] = Field(default_factory=list, description="Matching records")
    record_count: int = Field(default=0, description="Number of records found")
    error: Optional[str] = Field(default=None, description="Error message if failed")


class ColumnMappingPair(BaseModel):
    extracted_column: str = Field(..., description="Source extracted column name")
    db_column: str = Field(..., description="Database target column name")


class StoreMappingCompareRequest(BaseModel):
    filename: str = Field(..., description="Filename of the extracted file")
    document_id: Optional[str] = Field(None, description="Unique document ID for this file instance")
    stocklist_code: Optional[str] = Field(None, description="Stocklist code")
    division: Optional[str] = Field(None, description="Division name")
    month: Optional[int] = Field(None, description="Reporting month (1-12)")
    year: Optional[int] = Field(None, description="Reporting year (e.g., 2026)")
    extracted_column: Optional[str] = Field(None, description="Single extracted column (legacy)")
    db_column: Optional[str] = Field(None, description="Single database column (legacy)")
    column_mappings: Optional[List[ColumnMappingPair]] = Field(None, description="List of all mapped column pairs to compare")
    extracted_product_column: str = Field(..., description="Source product/row-key column name")
    database_product_column: str = Field(..., description="Database product/row-key column name")
    table_index: int = Field(default=0, description="Table index inside extracted JSON")
    confidence_threshold: float = Field(default=75.0, description="Confidence threshold for fuzzy product matching (0-100)")


class ComparisonItem(BaseModel):
    database_record_id: Optional[Any] = Field(None, description="ID of the matched database record")
    product_name: str = Field(..., description="Product name (unified from extracted or database)")
    extracted_product_name: Optional[str] = Field(None, description="Original product name from extracted data")
    database_product_name: Optional[str] = Field(None, description="Original product name from database")
    extracted_column: str = Field(..., description="Name of the extracted column used for comparison")
    database_column: str = Field(..., description="Name of the database column used for comparison")
    extracted_value: Optional[Any] = Field(None, description="Value from extracted data")
    database_value: Optional[Any] = Field(None, description="Value from database")
    status: str = Field(..., description="Comparison status (e.g., MATCHED, MISMATCHED, PRODUCT NOT FOUND IN DATABASE)")
    product_match_score: Optional[float] = Field(None, description="Fuzzy match score for product name, if applicable")


class ComparisonSummary(BaseModel):
    matched: int = Field(..., description="Number of matched items")
    mismatched: int = Field(..., description="Number of mismatched items")
    product_not_found: int = Field(..., description="Number of extracted products not found in database")
    not_found_in_extracted: int = Field(..., description="Number of database products not found in extracted data")
    empty_value: int = Field(..., description="Number of comparisons with empty values on both sides")
    matching_percentage: float = Field(..., description="Percentage of matched items")


class StoreMappingCompareResponse(BaseModel):
    success: bool = Field(..., description="Whether the comparison was successful")
    summary: ComparisonSummary = Field(..., description="Summary of the comparison results")
    comparisons: List[ComparisonItem] = Field(default_factory=list, description="Detailed list of comparisons")


class ScanExternalRequest(BaseModel):
    url: str = Field(..., description="Full URL of the file to download and scan")
    filename: str = Field(..., description="Original filename of the file")
    document_id: Optional[str] = Field(None, description="Unique document ID for this file instance")


class ScanExternalBatchRequest(BaseModel):
    files: List[ScanExternalRequest] = Field(..., description="List of files to scan in batch")

