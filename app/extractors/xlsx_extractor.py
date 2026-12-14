"""
Excel file extractor.
Extracts data from XLSX and XLS files using openpyxl and pandas.
"""

from pathlib import Path
from typing import Set, List
import pandas as pd
import openpyxl

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, ExtractedTable, DocumentMetadata
from ..utils.logger import get_logger


class XLSXExtractor(BaseExtractor):
    """
    Extractor for Excel files (XLSX, XLS).
    Extracts all sheets as separate tables.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {'.xlsx', '.xls'}
    
    def __init__(self):
        """Initialize the XLSX extractor."""
        super().__init__()
        self.logger = get_logger()
    
    @property
    def supported_extensions(self) -> Set[str]:
        """Get supported file extensions."""
        return self.SUPPORTED_EXTENSIONS
    
    def _convert_to_string_list(self, value) -> str:
        """Convert any value to string representation."""
        if pd.isna(value):
            return ""
        return str(value)
    
    def _extract_sheet(self, df: pd.DataFrame, sheet_name: str) -> ExtractedTable:
        """
        Extract a single sheet as a table.
        
        Args:
            df: DataFrame containing sheet data
            sheet_name: Name of the sheet
            
        Returns:
            ExtractedTable object
        """
        # Get columns
        columns = list(df.columns.astype(str))
        
        # Get rows
        rows = []
        for _, row in df.iterrows():
            row_data = [self._convert_to_string_list(val) for val in row]
            rows.append(row_data)
        
        return ExtractedTable(
            table_name=sheet_name,
            columns=columns,
            rows=rows,
            row_count=len(rows),
            col_count=len(columns),
            has_merged_cells=False
        )
    
    async def extract(
        self,
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from an Excel file.
        
        Args:
            file_path: Path to the Excel file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with all sheets as tables
        """
        self.logger.info(f"Extracting from Excel: {file_path.name}")
        
        try:
            # Read all sheets using context manager to ensure file is closed
            with pd.ExcelFile(file_path) as xl_file:
                sheet_names = xl_file.sheet_names
                
                tables = []
                all_text_parts = []
                
                for sheet_name in sheet_names:
                    df = pd.read_excel(xl_file, sheet_name=sheet_name)
                    
                    # Skip empty sheets
                    if df.empty:
                        continue
                    
                    table = self._extract_sheet(df, sheet_name)
                    tables.append(table)
                    
                    # Add to text representation
                    all_text_parts.append(
                        f"Sheet: {sheet_name}\n"
                        f"Rows: {table.row_count}, Columns: {table.col_count}\n"
                        f"Column names: {', '.join(table.columns[:10])}"
                        f"{'...' if len(table.columns) > 10 else ''}\n"
                    )
            
            # Create plain text
            plain_text = f"Excel file with {len(tables)} sheet(s):\n\n"
            plain_text += "\n---\n".join(all_text_parts)
            
            result = ExtractionResult(
                file_name=file_path.name,
                document_type="Excel Spreadsheet",
                company_name=None,
                date=None,
                tables=tables,
                plain_text=plain_text,
                metadata=metadata
            )
            
            self.logger.info(
                f"Successfully extracted from Excel: {file_path.name} "
                f"({len(tables)} sheets)"
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Failed to extract from Excel {file_path.name}: {str(e)}")
            raise
