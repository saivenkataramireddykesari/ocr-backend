"""
Text file extractor.
Handles plain text files.
"""

from pathlib import Path
from typing import Set

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, DocumentMetadata
from ..utils.logger import get_logger
from ..utils.file_utils import read_text_file_async


class TXTExtractor(BaseExtractor):
    """
    Extractor for plain text files.
    Reads text content directly.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {'.txt'}
    
    def __init__(self):
        """Initialize the TXT extractor."""
        super().__init__()
        self.logger = get_logger()
    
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
        Extract information from a text file.
        
        Args:
            file_path: Path to the text file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with text content
        """
        self.logger.info(f"Extracting from TXT: {file_path.name}")
        
        try:
            # Read file content
            content = await read_text_file_async(file_path)
            
            result = ExtractionResult(
                file_name=file_path.name,
                document_type="Text Document",
                company_name=None,
                date=None,
                tables=[],  # Text files don't have structured tables
                plain_text=content,
                metadata=metadata
            )
            
            self.logger.info(
                f"Successfully extracted from TXT: {file_path.name} "
                f"({len(content)} chars)"
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Failed to extract from TXT {file_path.name}: {str(e)}")
            raise
