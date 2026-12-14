"""
File processor service.
Orchestrates the extraction workflow for all files in the input folder.
"""

import json
import time
from pathlib import Path
from typing import List, Optional, Dict, Any
from datetime import datetime

from ..extractors.extractor_factory import get_extractor_for_file
from ..models.document import ExtractionResult, DocumentMetadata
from ..utils.logger import get_logger, log_processing_start, log_processing_complete, log_processing_error
from ..utils.file_utils import (
    scan_input_folder, move_file, write_json_file,
    get_output_json_path
)
from ..utils.config import get_settings, get_input_folder, get_output_folder, get_processed_folder, get_failed_folder
from ..utils.logger_helper import time_and_log # Import time_and_log


class FileProcessor:
    """
    Service for processing files from the input folder.
    Handles the complete extraction workflow.
    """
    
    def __init__(self):
        """
        Initialize the file processor.
        """
        self.logger = get_logger()
        self.settings = get_settings()
        self._is_processing = False
        self._progress = {
            "total_files": 0,
            "processed_files": 0,
            "failed_files": 0,
            "current_file": None,
            "progress_percentage": 0.0,
            "current_step": "idle",
            "elapsed_time_seconds": 0,
            "estimated_time_remaining_seconds": 0,
            "average_time_per_file_seconds": 0
        }
        self._processing_start_time = None
        self._file_processing_times = []
    
    def _create_metadata(self, file_path: Path) -> DocumentMetadata:
        """
        Create metadata for a file.
        
        Args:
            file_path: Path to the file
            
        Returns:
            DocumentMetadata object
        """
        return DocumentMetadata(
            file_name=file_path.name,
            file_path=str(file_path),
            file_size=file_path.stat().st_size,
            file_extension=file_path.suffix.lower(),
            processed_at=datetime.now(),
            extraction_time_ms=None
        )
    
    async def _process_single_file(
        self,
        file_path: Path,
        output_folder: Path,
        processed_folder: Path,
        failed_folder: Path
    ) -> Dict[str, Any]:
        """
        Process a single file.
        
        Args:
            file_path: Path to the file
            output_folder: Folder for output JSON files
            processed_folder: Folder for successfully processed files
            failed_folder: Folder for failed files
            
        Returns:
            Dictionary with processing result
        """
        file_start_time = time.time()
        log_processing_start(file_path.name)
        
        # Track steps with timing
        steps = []
        
        def add_step(step_name: str, step_start: float):
            elapsed = time.time() - step_start
            steps.append({"name": step_name, "duration_seconds": round(elapsed, 2)})
            return time.time()
        
        try:
            self._progress["current_step"] = "detecting_file_type"
            step_start = time.time()
            
            # Get appropriate extractor
            extractor = get_extractor_for_file(file_path)
            
            if extractor is None:
                raise ValueError(f"No extractor available for file type: {file_path.suffix}")
            
            step_start = add_step("detect_file_type", step_start)
            self._progress["current_step"] = "reading_file"
            
            # Create metadata
            metadata = self._create_metadata(file_path)
            
            step_start = add_step("read_file", step_start)
            self._progress["current_step"] = "extracting_data"
            
            # Extract data
            result = await extractor.extract(file_path, metadata)
            
            step_start = add_step("extract_data", step_start)
            self._progress["current_step"] = "formatting_output"
            
            # Calculate extraction time
            extraction_time_ms = int((time.time() - file_start_time) * 1000)
            result.metadata.extraction_time_ms = extraction_time_ms
            
            # Convert to JSON
            result_dict = result.model_dump()
            json_content = json.dumps(result_dict, indent=2, default=str)
            
            step_start = add_step("format_output", step_start)
            self._progress["current_step"] = "saving_results"
            
            # Write output JSON
            output_path = get_output_json_path(file_path, output_folder)
            write_json_file(output_path, json_content)
            
            # Move to processed folder
            move_file(file_path, processed_folder)
            
            add_step("save_results", step_start)
            
            log_processing_complete(file_path.name, extraction_time_ms)
            
            return {
                "success": True,
                "file_name": file_path.name,
                "output_path": str(output_path),
                "processing_time_ms": extraction_time_ms,
                "tables_count": len(result.tables),
                "error": None,
                "steps": steps
            }
            
        except Exception as e:
            error_msg = str(e)
            error_type = type(e).__name__
            
            # Import GeminiServiceError here to avoid circular imports
            from ..services.gemini_service import GeminiServiceError
            
            # Check for GeminiServiceError with retry information
            is_transient_error = False
            is_permission_error = False
            user_friendly_message = error_msg
            
            if isinstance(e, GeminiServiceError):
                is_transient_error = e.is_transient
                if is_transient_error:
                    user_friendly_message = f"Gemini API is temporarily busy. Retrying automatically..."
                else:
                    user_friendly_message = error_msg
            elif (
                "PERMISSION_DENIED" in error_msg or
                "dunning" in error_msg.lower() or
                error_type == "PermissionError"
            ):
                is_permission_error = True
                user_friendly_message = (
                    "Google Cloud API Permission Denied. "
                    "To fix: 1) Enable billing at console.cloud.google.com/billing "
                    "2) Enable Gemini API at console.cloud.google.com/apis/library/aiplatform.googleapis.com "
                    "3) Or set MOCK_MODE=true in .env to test without API"
                )
                self.logger.error(f"Permission error processing {file_path.name}: {user_friendly_message}")
            
            log_processing_error(file_path.name, error_msg)
            
            # Move to failed folder
            try:
                move_file(file_path, failed_folder)
            except Exception as move_error:
                self.logger.error(f"Failed to move file to failed folder: {move_error}")
            
            # Determine error type for frontend
            determined_error_type = "general_error"
            if is_transient_error:
                determined_error_type = "transient_error"
            elif is_permission_error:
                determined_error_type = "permission_error"
            
            return {
                "success": False,
                "file_name": file_path.name,
                "output_path": None,
                "processing_time_ms": int((time.time() - file_start_time) * 1000),
                "tables_count": 0,
                "error": user_friendly_message,
                "error_type": determined_error_type,
                "steps": steps
            }
    
    async def process_folder(
        self,
        file_filter: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Process all files in the input folder.
        
        Args:
            file_filter: Optional file extension filter
            
        Returns:
            Dictionary with processing summary
        """
        if self._is_processing:
            return {
                "success": False,
                "message": "Processing already in progress",
                "files_found": 0,
                "files_queued": 0
            }
        
        self._is_processing = True
        
        try:
            # Get folder paths
            input_folder = get_input_folder()
            output_folder = get_output_folder()
            processed_folder = get_processed_folder()
            failed_folder = get_failed_folder()
            
            # Scan for files
            files = scan_input_folder(input_folder, file_filter)
            
            if not files:
                self._is_processing = False
                return {
                    "success": True,
                    "message": "No files found in input folder",
                    "files_found": 0,
                    "files_queued": 0
                }
            
            # Initialize progress with timing
            self._processing_start_time = time.time()
            self._file_processing_times = []
            self._progress = {
                "total_files": len(files),
                "processed_files": 0,
                "failed_files": 0,
                "current_file": None,
                "progress_percentage": 0.0,
                "current_step": "initializing",
                "elapsed_time_seconds": 0,
                "estimated_time_remaining_seconds": 0,
                "average_time_per_file_seconds": 0
            }
            
            self.logger.info(f"Starting batch processing of {len(files)} files")
            
            # Process each file
            results = []
            for i, file_path in enumerate(files):
                file_process_start = time.time()
                self._progress["current_file"] = file_path.name
                self._progress["progress_percentage"] = (i / len(files)) * 100
                
                # Update elapsed time
                self._progress["elapsed_time_seconds"] = int(time.time() - self._processing_start_time)
                
                result = await self._process_single_file(
                    file_path, output_folder, processed_folder, failed_folder
                )
                results.append(result)
                
                # Track file processing time
                file_process_time = time.time() - file_process_start
                self._file_processing_times.append(file_process_time)
                
                # Calculate average and estimated remaining time
                if self._file_processing_times:
                    avg_time = sum(self._file_processing_times) / len(self._file_processing_times)
                    self._progress["average_time_per_file_seconds"] = round(avg_time, 1)
                    remaining_files = len(files) - i - 1
                    self._progress["estimated_time_remaining_seconds"] = int(avg_time * remaining_files)
                
                if result["success"]:
                    self._progress["processed_files"] += 1
                else:
                    self._progress["failed_files"] += 1
            
            # Final progress update
            self._progress["progress_percentage"] = 100.0
            self._progress["current_file"] = None
            self._progress["current_step"] = "complete"
            self._progress["elapsed_time_seconds"] = int(time.time() - self._processing_start_time)
            self._progress["estimated_time_remaining_seconds"] = 0
            
            # Summary
            successful = sum(1 for r in results if r["success"])
            failed = len(results) - successful
            
            self.logger.info(
                f"Batch processing complete: {successful} successful, {failed} failed"
            )
            
            return {
                "success": True,
                "message": f"Processed {len(files)} files: {successful} successful, {failed} failed",
                "files_found": len(files),
                "files_queued": len(files),
                "results": results
            }
            
        except Exception as e:
            self.logger.error(f"Batch processing failed: {str(e)}")
            return {
                "success": False,
                "message": f"Processing failed: {str(e)}",
                "files_found": 0,
                "files_queued": 0
            }
            
        finally:
            self._is_processing = False
    
    def get_progress(self) -> Dict[str, Any]:
        """
        Get current processing progress.
        
        Returns:
            Dictionary with progress information including timing
        """
        # Update elapsed time if processing
        if self._is_processing and self._processing_start_time:
            self._progress["elapsed_time_seconds"] = int(time.time() - self._processing_start_time)
        
        # Format current step for display
        step_descriptions = {
            "idle": "Waiting to start",
            "initializing": "Initializing processing",
            "detecting_file_type": "Detecting file type",
            "reading_file": "Reading file contents",
            "extracting_data": "Extracting data with AI",
            "formatting_output": "Formatting extracted data",
            "saving_results": "Saving results",
            "complete": "Processing complete"
        }
        
        progress_copy = self._progress.copy()
        progress_copy["current_step_description"] = step_descriptions.get(
            self._progress.get("current_step", "idle"),
            "Processing"
        )
        
        return {
            "is_processing": self._is_processing,
            **progress_copy
        }
    
    def get_all_results(self) -> List[Dict[str, Any]]:
        """
        Get all processed results from the output folder.
        
        Returns:
            List of extraction results
        """
        output_folder = get_output_folder()
        results = []
        
        if not output_folder.exists():
            return results
        
        for json_file in sorted(output_folder.glob("*.json")):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    results.append(data)
            except Exception as e:
                self.logger.error(f"Failed to read result file {json_file.name}: {e}")
        
        return results
    
    @time_and_log
    def get_result(self, filename: str) -> Optional[Dict[str, Any]]:
        """
        Get a specific result by filename.
        
        Args:
            filename: Name of the original file
            
        Returns:
            Extraction result or None
        """
        # Try to find by original filename or JSON filename
        output_folder = get_output_folder()
        
        # Remove extension and add .json
        base_name = Path(filename).stem
        json_name = base_name + ".json"
        
        json_path = output_folder / json_name
        
        if json_path.exists():
            try:
                with open(json_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                self.logger.error(f"Failed to read result file {json_name}: {e}")
        
        return None
    
    def get_result_file_path(self, filename: str) -> Optional[Path]:
        """
        Get the file path for a result JSON file.
        
        Args:
            filename: Name of the original file
            
        Returns:
            Path to JSON file or None
        """
        output_folder = get_output_folder()
        base_name = Path(filename).stem
        json_name = base_name + ".json"
        json_path = output_folder / json_name
        
        if json_path.exists():
            return json_path
        
        return None


# Singleton instance
_processor: Optional[FileProcessor] = None


def get_file_processor() -> FileProcessor:
    """
    Get the singleton file processor instance.
    
    Returns:
        FileProcessor instance
    """
    global _processor
    if _processor is None:
        _processor = FileProcessor()
    return _processor
