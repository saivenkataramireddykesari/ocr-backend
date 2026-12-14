from pydantic import BaseModel, Field
from typing import List, Optional

class StoreMappingCompareRequest(BaseModel):
    filename: str = Field(...)
    stocklist_code: str = Field(...)
    division: Optional[str] = Field(None)
    extracted_column: str = Field(...)
    db_column: str = Field(...)
    extracted_product_column: str = Field(...)
    database_product_column: str = Field(...)
    table_index: int = Field(default=0)

class EditProposal(BaseModel):
    db_record_id: Optional[int]
    stocklist_code: str
    original_db_value: str
    new_extracted_value: str

class StoreMappingApplyRequest(BaseModel):
    stocklist_code: str = Field(...)
    extracted_column: str = Field(...)
    db_column: str = Field(...)
    extracted_product_column: Optional[str] = Field(None)
    database_product_column: Optional[str] = Field(None)
    edits: Optional[List[EditProposal]] = Field(default_factory=list)
