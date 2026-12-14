"""
Extractor factory for creating appropriate extractors.
Provides a unified interface for file extraction.
"""

from pathlib import Path
from typing import Optional, Type

from .base_extractor import BaseExtractor
from .image_extractor import ImageExtractor
from .pdf_extractor import PDFExtractor
from .docx_extractor import DOCXExtractor
from .txt_extractor import TXTExtractor
from .csv_extractor import CSVExtractor
from .xlsx_extractor import XLSXExtractor
from .pptx_extractor import PPTXExtractor
from ..utils.logger import get_logger
from ..utils.file_utils import get_file_category


class ExtractorFactory:
    """
    Factory class for creating file extractors.
    Automatically selects the appropriate extractor based on file type.
    """
    
    # Mapping of file extensions to extractor classes
    EXTRACTOR_MAP: dict = {
        # Images
        '.jpg': ImageExtractor,
        '.jpeg': ImageExtractor,
        '.png': ImageExtractor,
        '.bmp': ImageExtractor,
        '.webp': ImageExtractor,
        '.tif': ImageExtractor,
        '.tiff': ImageExtractor,
        # Documents
        '.pdf': PDFExtractor,
        '.docx': DOCXExtractor,
        '.txt': TXTExtractor,
        # Spreadsheets
        '.csv': CSVExtractor,
        '.xlsx': XLSXExtractor,
        '.xls': XLSXExtractor,
        # Presentations
        '.pptx': PPTXExtractor,
    }
    
    def __init__(self):
        """Initialize the extractor factory."""
        self.logger = get_logger()
        self._extractor_cache: dict = {}
    
    def get_extractor(self, file_path: Path) -> Optional[BaseExtractor]:
        """
        Get the appropriate extractor for a file.
        
        Args:
            file_path: Path to the file
            
        Returns:
            Extractor instance or None if not supported
        """
        ext = file_path.suffix.lower()
        
        if ext not in self.EXTRACTOR_MAP:
            self.logger.warning(f"No extractor found for extension: {ext}")
            return None
        
        # Use cached instance if available
        if ext not in self._extractor_cache:
            extractor_class = self.EXTRACTOR_MAP[ext]
            self._extractor_cache[ext] = extractor_class()
            self.logger.debug(f"Created new extractor for {ext}: {extractor_class.__name__}")
        
        return self._extractor_cache[ext]
    
    def can_extract(self, file_path: Path) -> bool:
        """
        Check if a file can be extracted.
        
        Args:
            file_path: Path to the file
            
        Returns:
            True if an extractor exists for this file type
        """
        return file_path.suffix.lower() in self.EXTRACTOR_MAP
    
    def get_supported_extensions(self) -> list:
        """
        Get list of all supported file extensions.
        
        Returns:
            List of supported extensions
        """
        return list(self.EXTRACTOR_MAP.keys())


# Singleton instance
_factory: Optional[ExtractorFactory] = None


def get_extractor_factory() -> ExtractorFactory:
    """
    Get the singleton extractor factory instance.
    
    Returns:
        ExtractorFactory instance
    """
    global _factory
    if _factory is None:
        _factory = ExtractorFactory()
    return _factory


def get_extractor_for_file(file_path: Path) -> Optional[BaseExtractor]:
    """
    Convenience function to get an extractor for a file.
    
    Args:
        file_path: Path to the file
        
    Returns:
        Extractor instance or None
    """
    return get_extractor_factory().get_extractor(file_path)
