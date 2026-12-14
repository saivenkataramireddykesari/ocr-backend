from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class ExtractedDataSchema(BaseModel):
    id: int
    document_id: Optional[str] = None
    file_name: str
    division_code: Optional[str] = None
    division: Optional[str] = None
    stocklist_code: Optional[str] = None
    territory: Optional[str] = None
    region: Optional[str] = None
    store_name: Optional[str] = None
    status: Optional[str] = "New"
    extracted_text: str

    class Config:
        from_attributes = True


class ReconciledDataSchema(BaseModel):
    document_id: Optional[str] = None
    file_name: str
    division: Optional[str] = None
    stocklist_code: Optional[str] = None
    product_name: Optional[str] = None
    extracted_value: Optional[str] = None
    database_value: Optional[str] = None
    status: Optional[str] = None


class ReconciledDataRequestSchema(BaseModel):
    document_id: Optional[str] = None
    records: List[ReconciledDataSchema]


class ProcessingHistorySchema(BaseModel):
    id: Optional[int] = None
    document_id: Optional[str] = None
    file_name: str
    division: Optional[str] = None
    stocklist_code: Optional[str] = None
    mapping_version: int = 1
    processed_date: Optional[str] = None
    matched_count: int = 0
    mismatched_count: int = 0
    rows_not_found: int = 0
    match_percentage: float = 0.0
    status: str = "Completed"
    columns_mapped: Optional[List[str]] = Field(default_factory=list)
    summary_text: Optional[str] = None

    class Config:
        from_attributes = True


class SecondarySalesRecord(BaseModel):
    id: Optional[int] = None
    Salesid: Optional[int] = None
    Sales_details_id: Optional[int] = None
    Division_name: Optional[str] = None
    Region_name: Optional[str] = None
    Teritory_name: Optional[str] = None
    Teritory_code: Optional[str] = None
    Stockist_name: Optional[str] = None
    Stockist_code: Optional[str] = None
    Month: Optional[int] = None
    Year: Optional[int] = None
    Product_name: Optional[str] = None
    Product_code: Optional[str] = None
    Pack_size: Optional[str] = None
    Price: Optional[float] = None
    Opening_units: Optional[float] = None
    Opening_value: Optional[float] = None
    Primary_units: Optional[float] = None
    Primary_value: Optional[float] = None
    Saleable_return: Optional[float] = None
    Non_saleable_return: Optional[float] = None
    Free_goods: Optional[float] = None
    Transit: Optional[float] = None
    Closing_unit: Optional[float] = None
    Secondary_units: Optional[float] = None
    Closing_value: Optional[float] = None
    Sales_value: Optional[float] = None
    Status: Optional[str] = None
    Attachment: Optional[str] = None

    class Config:
        from_attributes = True


class SecondarySalesQueryResponse(BaseModel):
    success: bool
    parsed_data: Dict[str, Any]
    records: List[Dict[str, Any]] = Field(default_factory=list)
    record_count: int = 0
    error: Optional[str] = None
    message: Optional[str] = None
