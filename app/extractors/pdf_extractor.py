"""
PDF file extractor using Gemini Vision.
Handles PDF documents by converting pages to images.
"""

from pathlib import Path
from typing import Set

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, DocumentMetadata
from ..services.gemini_service import get_gemini_service


class PDFExtractor(BaseExtractor):
    """
    Extractor for PDF files.
    Uses Gemini Vision API to extract text and tables from PDFs.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {'.pdf'}
    
    def __init__(self):
        """Initialize the PDF extractor."""
        super().__init__()
        self.gemini_service = get_gemini_service()
    
    @property
    def supported_extensions(self) -> Set[str]:
        """Get supported file extensions."""
        return self.SUPPORTED_EXTENSIONS
    
    async def extract(
        self,
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from a PDF file.
        
        Args:
            file_path: Path to the PDF file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with extracted text and tables
        """
        return await self.gemini_service.extract_from_pdf(file_path, metadata)
