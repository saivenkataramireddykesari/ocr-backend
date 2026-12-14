"""
Base extractor interface.
Defines the contract that all file extractors must implement.
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from ..models.document import ExtractionResult, DocumentMetadata


class BaseExtractor(ABC):
    """
    Abstract base class for all file extractors.
    All extractors must inherit from this class and implement extract method.
    """
    
    def __init__(self):
        """Initialize the extractor."""
        pass
    
    @abstractmethod
    async def extract(
        self,
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from a file.
        
        Args:
            file_path: Path to the file to extract
            metadata: Document metadata
            
        Returns:
            ExtractionResult containing extracted data
            
        Raises:
            Exception: If extraction fails
        """
        pass
    
    @property
    @abstractmethod
    def supported_extensions(self) -> set:
        """
        Get the set of file extensions supported by this extractor.
        
        Returns:
            Set of file extensions (e.g., {'.txt', '.csv'})
        """
        pass
    
    def can_extract(self, file_path: Path) -> bool:
        """
        Check if this extractor can handle the given file.
        
        Args:
            file_path: Path to the file
            
        Returns:
            True if the file extension is supported
        """
        return file_path.suffix.lower() in self.supported_extensions
