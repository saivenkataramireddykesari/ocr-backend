"""
DOCX file extractor.
Extracts text and tables from Word documents.
"""

from pathlib import Path
from typing import Set, List, Dict, Any
from docx import Document
from docx.table import Table

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, ExtractedTable, DocumentMetadata
from ..utils.logger import get_logger


class DOCXExtractor(BaseExtractor):
    """
    Extractor for DOCX files.
    Extracts text, tables, and metadata from Word documents.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {'.docx'}
    
    def __init__(self):
        """Initialize the DOCX extractor."""
        super().__init__()
        self.logger = get_logger()
    
    @property
    def supported_extensions(self) -> Set[str]:
        """Get supported file extensions."""
        return self.SUPPORTED_EXTENSIONS
    
    def _extract_tables(self, doc: Document) -> List[ExtractedTable]:
        """
        Extract tables from a Word document.
        
        Args:
            doc: Document object
            
        Returns:
            List of ExtractedTable objects
        """
        tables = []
        
        for table_idx, table in enumerate(doc.tables):
            # Extract column headers from first row
            columns = []
            rows_data = []
            
            for row_idx, row in enumerate(table.rows):
                row_data = []
                for cell in row.cells:
                    # Clean up cell text
                    cell_text = cell.text.strip().replace('\n', ' ')
                    row_data.append(cell_text)
                
                # First row is typically headers
                if row_idx == 0:
                    columns = row_data
                else:
                    rows_data.append(row_data)
            
            extracted_table = ExtractedTable(
                table_name=f"Table {table_idx + 1}",
                columns=columns,
                rows=rows_data,
                row_count=len(rows_data),
                col_count=len(columns),
                has_merged_cells=False  # DOCX doesn't expose merged cell info easily
            )
            tables.append(extracted_table)
        
        return tables
    
    def _extract_plain_text(self, doc: Document) -> str:
        """
        Extract plain text from a Word document.
        
        Args:
            doc: Document object
            
        Returns:
            Plain text content
        """
        paragraphs = []
        
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                paragraphs.append(text)
        
        return "\n\n".join(paragraphs)
    
    async def extract(
        self,
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from a DOCX file.
        
        Args:
            file_path: Path to the DOCX file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with extracted text and tables
        """
        self.logger.info(f"Extracting from DOCX: {file_path.name}")
        
        try:
            # Load document
            doc = Document(file_path)
            
            # Extract tables
            tables = self._extract_tables(doc)
            
            # Extract plain text
            plain_text = self._extract_plain_text(doc)
            
            # Try to extract document properties
            company_name = None
            date = None
            
            if doc.core_properties:
                if doc.core_properties.author:
                    company_name = doc.core_properties.author
                if doc.core_properties.created:
                    date = doc.core_properties.created.isoformat()
            
            result = ExtractionResult(
                file_name=file_path.name,
                document_type="Word Document",
                company_name=company_name,
                date=date,
                tables=tables,
                plain_text=plain_text,
                metadata=metadata
            )
            
            self.logger.info(
                f"Successfully extracted from DOCX: {file_path.name} "
                f"({len(tables)} tables, {len(plain_text)} chars)"
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Failed to extract from DOCX {file_path.name}: {str(e)}")
            raise
