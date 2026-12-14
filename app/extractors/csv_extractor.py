"""
CSV file extractor.
Extracts tabular data from CSV files using pandas.
"""

from pathlib import Path
from typing import Set
import pandas as pd

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, ExtractedTable, DocumentMetadata
from ..utils.logger import get_logger


class CSVExtractor(BaseExtractor):
    """
    Extractor for CSV files.
    Uses pandas to read and parse CSV data.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {'.csv'}
    
    def __init__(self):
        """Initialize the CSV extractor."""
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
    
    async def extract(
        self,
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from a CSV file.
        
        Args:
            file_path: Path to the CSV file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with tabular data
        """
        self.logger.info(f"Extracting from CSV: {file_path.name}")
        
        try:
            # Try different encodings
            encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
            df = None
            
            for encoding in encodings:
                try:
                    df = pd.read_csv(file_path, encoding=encoding)
                    break
                except UnicodeDecodeError:
                    continue
            
            if df is None:
                raise ValueError("Could not read CSV with any supported encoding")
            
            # Extract columns
            columns = list(df.columns.astype(str))
            
            # Extract rows as string lists
            rows = []
            for _, row in df.iterrows():
                row_data = [self._convert_to_string_list(val) for val in row]
                rows.append(row_data)
            
            # Create table
            table = ExtractedTable(
                table_name="CSV Data",
                columns=columns,
                rows=rows,
                row_count=len(rows),
                col_count=len(columns),
                has_merged_cells=False
            )
            
            # Create plain text representation
            plain_text = f"CSV file with {len(rows)} rows and {len(columns)} columns.\n\n"
            plain_text += f"Columns: {', '.join(columns)}\n\n"
            plain_text += "First 10 rows:\n"
            for i, row in enumerate(rows[:10], 1):
                plain_text += f"Row {i}: {', '.join(row)}\n"
            
            if len(rows) > 10:
                plain_text += f"... and {len(rows) - 10} more rows\n"
            
            result = ExtractionResult(
                file_name=file_path.name,
                document_type="CSV Spreadsheet",
                company_name=None,
                date=None,
                tables=[table],
                plain_text=plain_text,
                metadata=metadata
            )
            
            self.logger.info(
                f"Successfully extracted from CSV: {file_path.name} "
                f"({len(rows)} rows, {len(columns)} columns)"
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Failed to extract from CSV {file_path.name}: {str(e)}")
            raise
