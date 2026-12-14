"""
Image file extractor using Gemini Vision.
Handles all image formats (jpg, jpeg, png, bmp, webp, tif, tiff).
"""

from pathlib import Path
from typing import Set

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, DocumentMetadata
from ..services.gemini_service import get_gemini_service


class ImageExtractor(BaseExtractor):
    """
    Extractor for image files.
    Uses Gemini Vision API to extract text and tables from images.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {
        '.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff'
    }
    
    def __init__(self):
        """Initialize the image extractor."""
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
        Extract information from an image file.
        
        Args:
            file_path: Path to the image file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with extracted text and tables
        """
        from ..utils.file_utils import validate_image_file
        validate_image_file(file_path)
        return await self.gemini_service.extract_from_image(file_path, metadata)
