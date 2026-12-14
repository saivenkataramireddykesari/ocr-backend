"""
PowerPoint file extractor.
Extracts text from PPTX presentations.
"""

from pathlib import Path
from typing import Set, List
from pptx import Presentation

from .base_extractor import BaseExtractor
from ..models.document import ExtractionResult, ExtractedTable, DocumentMetadata
from ..utils.logger import get_logger


class PPTXExtractor(BaseExtractor):
    """
    Extractor for PowerPoint files (PPTX).
    Extracts text content from all slides.
    """
    
    SUPPORTED_EXTENSIONS: Set[str] = {'.pptx'}
    
    def __init__(self):
        """Initialize the PPTX extractor."""
        super().__init__()
        self.logger = get_logger()
    
    @property
    def supported_extensions(self) -> Set[str]:
        """Get supported file extensions."""
        return self.SUPPORTED_EXTENSIONS
    
    def _extract_text_from_slide(self, slide, slide_num: int) -> str:
        """
        Extract text from a single slide.
        
        Args:
            slide: Slide object
            slide_num: Slide number
            
        Returns:
            Extracted text
        """
        texts = []
        
        # Extract from all shapes
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                texts.append(shape.text.strip())
            
            # Extract from tables
            if shape.has_table:
                table = shape.table
                for row in table.rows:
                    row_text = " | ".join([cell.text.strip() for cell in row.cells])
                    if row_text:
                        texts.append(f"[TABLE ROW] {row_text}")
        
        slide_text = "\n".join(texts)
        return f"--- Slide {slide_num} ---\n{slide_text}" if slide_text else f"--- Slide {slide_num} ---\n[No text content]"
    
    async def extract(
        self,
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from a PowerPoint file.
        
        Args:
            file_path: Path to the PPTX file
            metadata: Document metadata
            
        Returns:
            ExtractionResult with slide text content
        """
        self.logger.info(f"Extracting from PPTX: {file_path.name}")
        
        try:
            # Load presentation
            prs = Presentation(file_path)
            
            # Extract text from all slides
            slide_texts = []
            for i, slide in enumerate(prs.slides, 1):
                slide_text = self._extract_text_from_slide(slide, i)
                slide_texts.append(slide_text)
            
            # Combine all text
            plain_text = "\n\n".join(slide_texts)
            
            # Try to extract title from first slide
            title = None
            if prs.slides:
                first_slide = prs.slides[0]
                for shape in first_slide.shapes:
                    if shape.is_placeholder:
                        if hasattr(shape, "text") and shape.text.strip():
                            title = shape.text.strip()
                            break
            
            result = ExtractionResult(
                file_name=file_path.name,
                document_type="PowerPoint Presentation",
                company_name=None,
                date=None,
                tables=[],  # PPTX tables are embedded in text
                plain_text=plain_text,
                metadata=metadata
            )
            
            self.logger.info(
                f"Successfully extracted from PPTX: {file_path.name} "
                f"({len(prs.slides)} slides)"
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Failed to extract from PPTX {file_path.name}: {str(e)}")
            raise
