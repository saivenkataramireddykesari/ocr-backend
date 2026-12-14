import asyncio
import calendar
import hashlib
import re
import time
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
import json

def generate_document_id() -> str:
    return f"doc_{uuid.uuid4().hex[:16]}"

import requests
from bs4 import BeautifulSoup
from fastapi import APIRouter, BackgroundTasks, HTTPException, Depends
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text, inspect
from sqlalchemy.orm import Session

from ..schemas.api import (
    AllResultsResponse,
    ComparisonItem,
    ComparisonSummary,
    DatabaseQueryResponse,
    DatabaseRecord,
    ErrorResponse,
    FileResultResponse,
    HealthCheckResponse,
    ProcessFolderRequest,
    ProcessFolderResponse,
    ProcessingProgressResponse,
    StoreMappingCompareResponse,
    ScanExternalRequest,
    ScanExternalBatchRequest,
)
from ..services.database_service import get_database_service, initialize_database
from ..services.file_processor import get_file_processor
from ..services.external_file_scraper import ExternalFileScraper, get_external_file_scraper
from ..utils.config import (
    get_failed_folder,
    get_input_folder,
    get_output_folder,
    get_processed_folder,
    get_settings,
)
from ..utils.logger import get_logger
from ..utils.logger_helper import LoggableError, log_step, setup_logger_helper, time_and_log
from ..utils.database import get_db, ExtractedData, CompanyClosingColumn, StoreColumnMapping, ReconciledData, DocumentMapping, ProcessingHistory # Import models
from ..schemas.data import ExtractedDataSchema, ReconciledDataSchema, ReconciledDataRequestSchema, SecondarySalesRecord, SecondarySalesQueryResponse # Import schemas
from ..utils.filename_parser import parse_filename, DIVISION_MAP
from ..utils.reporting_period import extract_reporting_period

# Create router
router = APIRouter(prefix="/api/v1", tags=["document-extraction"])

# Get logger
logger = get_logger()
setup_logger_helper(logger)


@router.post("/process-folder", response_model=ProcessFolderResponse)
async def process_folder(
    background_tasks: BackgroundTasks,
    request: Optional[ProcessFolderRequest] = None
):
    """
    Start processing all files in the input folder.
    
    This endpoint scans the input folder for supported files and processes them
    asynchronously. Files are moved to processed/ or failed/ folders after handling.
    
    Args:
        background_tasks: FastAPI background tasks
        request: Optional processing configuration
        
    Returns:
        ProcessFolderResponse with processing status
    """
    try:
        processor = get_file_processor()
        
        # Get filter from request
        file_filter = request.file_filter if request else None
        
        # Start processing in background
        result = await processor.process_folder(file_filter)
        
        return ProcessFolderResponse(
            success=result["success"],
            message=result["message"],
            files_found=result["files_found"],
            files_queued=result["files_queued"]
        )
        
    except Exception as e:
        logger.error(f"Error in process_folder endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/results", response_model=AllResultsResponse)
async def get_all_results():
    """
    Get all processed extraction results.
    
    Returns a list of all extraction results from the output folder.
    
    Returns:
        AllResultsResponse with all extraction results
    """
    try:
        processor = get_file_processor()
        results = processor.get_all_results()
        
        return AllResultsResponse(
            success=True,
            count=len(results),
            results=results
        )
        
    except Exception as e:
        logger.error(f"Error in get_all_results endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/result/{filename}", response_model=FileResultResponse)
async def get_result(filename: str, db: Session = Depends(get_db)):
    """
    Get a single file extraction result by document_id or filename.
    """
    try:
        # 1. Try to find by document_id in DB first
        db_data = db.query(ExtractedData).filter(ExtractedData.document_id == filename).first()
        if not db_data:
            db_data = (
                db.query(ExtractedData)
                .filter(ExtractedData.file_name == filename)
                .order_by(ExtractedData.id.desc())
                .first()
            )

        if db_data and db_data.extracted_text:
            try:
                data_json = json.loads(db_data.extracted_text)
                return FileResultResponse(
                    success=True,
                    file_name=db_data.file_name,
                    document_id=db_data.document_id,
                    data=data_json,
                    error=None
                )
            except Exception:
                pass

        processor = get_file_processor()
        result = processor.get_result(filename)
        
        if result is None:
            raise HTTPException(
                status_code=404,
                detail=f"No result found for identifier: {filename}"
            )
        
        return FileResultResponse(
            success=True,
            file_name=filename,
            document_id=None,
            data=result,
            error=None
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in get_result endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/download/{filename}")
async def download_result(filename: str):
    """
    Download a result JSON file.
    
    Args:
        filename: Name of the file to download
        
    Returns:
        FileResponse with the JSON file
    """
    try:
        processor = get_file_processor()
        file_path = processor.get_result_file_path(filename)
        
        if file_path is None or not file_path.exists():
            raise HTTPException(
                status_code=404,
                detail=f"No result file found for: {filename}"
            )
        
        return FileResponse(
            path=str(file_path),
            filename=file_path.name,
            media_type="application/json"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in download_result endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/progress", response_model=ProcessingProgressResponse)
async def get_progress():
    """
    Get current processing progress.
    
    Returns real-time progress information for ongoing batch processing.
    
    Returns:
        ProcessingProgressResponse with progress details
    """
    try:
        processor = get_file_processor()
        progress = processor.get_progress()
        
        return ProcessingProgressResponse(
            is_processing=progress["is_processing"],
            total_files=progress["total_files"],
            processed_files=progress["processed_files"],
            failed_files=progress["failed_files"],
            current_file=progress["current_file"],
            progress_percentage=progress["progress_percentage"],
            current_step=progress.get("current_step"),
            current_step_description=progress.get("current_step_description"),
            elapsed_time_seconds=progress.get("elapsed_time_seconds", 0),
            estimated_time_remaining_seconds=progress.get("estimated_time_remaining_seconds", 0),
            average_time_per_file_seconds=progress.get("average_time_per_file_seconds", 0.0)
        )
        
    except Exception as e:
        logger.error(f"Error in get_progress endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/health", response_model=HealthCheckResponse)
async def health_check():
    """
    Health check endpoint.
    
    Returns service status and configuration information.
    
    Returns:
        HealthCheckResponse with service status
    """
    settings = get_settings()
    
    return HealthCheckResponse(
        status="healthy",
        version="1.0.0",
        gemini_api_configured=bool(settings.GEMINI_API_KEY),
        vertex_ai_configured=settings.USE_VERTEX_AI and settings.VERTEX_PROJECT_ID and settings.SERVICE_ACCOUNT_KEY_PATH
    )


from fastapi import UploadFile, File
from sqlalchemy.orm import Session
from ..utils.file_utils import save_upload_file, get_file_content, get_output_json_path # Assuming these exist or will be created
from ..utils.config import get_input_folder, get_output_folder
from ..utils.database import ExtractedData, get_db
from ..utils.filename_parser import parse_filename # Import parse_filename


@router.post("/uploadfile/")
async def upload_file(file: UploadFile = File(...), db: Session = Depends(get_db)):
    try:
        # Save the uploaded file
        input_folder = get_input_folder()
        file_path = save_upload_file(file, input_folder) # This function needs to be implemented in file_utils
        
        # Simulate text extraction (replace with actual extraction logic)
        extracted_text = await get_file_content(file_path) # This function needs to be implemented in file_utils
        
        # Store in database with unique document_id
        doc_id = generate_document_id()
        db_data = ExtractedData(document_id=doc_id, file_name=file.filename, extracted_text=extracted_text)
        db.add(db_data)
        db.commit()
        db.refresh(db_data)
        
        return {"message": "File processed and data stored successfully", "data_id": db_data.id, "document_id": doc_id}
    except Exception as e:
        logger.error(f"Error uploading and processing file: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/extracted-data", response_model=List[ExtractedDataSchema])
async def get_extracted_data(
    document_id: Optional[str] = None,
    file_name: Optional[str] = None,
    division: Optional[str] = None,
    stocklist_code: Optional[str] = None,
    db: Session = Depends(get_db)
):
    query = db.query(ExtractedData)
    if document_id:
        query = query.filter(ExtractedData.document_id == document_id)
    elif file_name:
        query = query.filter(ExtractedData.file_name.ilike(f"%{file_name}%"))
    if division:
        query = query.filter(ExtractedData.division == division)
    if stocklist_code:
        query = query.filter(ExtractedData.stocklist_code == stocklist_code)
        
    data = query.all()
    return data

@router.get("/compare-stocklist/{filename}")
async def compare_stocklist(filename: str):
    try:
        output_folder = get_output_folder()
        json_file_path = output_folder / (filename + ".json") # Assuming the filename already includes original extension before .json

        if not json_file_path.exists():
            raise HTTPException(status_code=404, detail=f"Processed JSON file not found for {filename}")

        with open(json_file_path, "r", encoding="utf-8") as f:
            file_content = json.load(f)
        
        # Extract stocklist code and division from filename
        parsed_filename_data = parse_filename(filename)

        if not parsed_filename_data["is_valid"]:
            raise HTTPException(status_code=400, detail="Could not parse division and stocklist code from filename")

        division = parsed_filename_data["division_name"]
        stocklist_code = parsed_filename_data["stocklist_code"]
        
        # Initialize database service and perform comparison
        db_service = get_database_service()
        comparison_result = db_service.compare_stocklist_data(file_content, division, stocklist_code)

        return comparison_result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error comparing stocklist for {filename}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/clear-extracted-data")
async def clear_extracted_data(db: Session = Depends(get_db)):
    try:
        num_deleted = db.query(ExtractedData).delete()
        db.commit()
        return {"message": f"{num_deleted} records deleted successfully."}
    except Exception as e:
        logger.error(f"Error clearing extracted data: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/supported-formats")
async def get_supported_formats():
    """
    Get list of supported file formats.
    
    Returns:
        JSON with supported file extensions grouped by category
    """
    from ..utils.file_utils import (
        SUPPORTED_DOCUMENT_EXTENSIONS,
        SUPPORTED_IMAGE_EXTENSIONS,
        SUPPORTED_PRESENTATION_EXTENSIONS,
        SUPPORTED_SPREADSHEET_EXTENSIONS,
    )
    
    return {
        "images": list(SUPPORTED_IMAGE_EXTENSIONS),
        "documents": list(SUPPORTED_DOCUMENT_EXTENSIONS),
        "spreadsheets": list(SUPPORTED_SPREADSHEET_EXTENSIONS),
        "presentations": list(SUPPORTED_PRESENTATION_EXTENSIONS)
    }


@router.get("/database/all-records", response_model=DatabaseQueryResponse)
async def get_all_database_records():
    """
    Get all records from the database.
    
    Returns:
        DatabaseQueryResponse with all database records
    """
    try:
        # Initialize database if not already done
        initialize_database(sample_data=True)
        
        # Get database service
        db_service = get_database_service()
        
        # Get all records
        records = db_service.get_all_records()
        
        # Convert records to DatabaseRecord models
        db_records = [DatabaseRecord(**record) for record in records]
        
        return DatabaseQueryResponse(
            success=True,
            parsed_data={}, # No parsed data for all records
            records=db_records,
            record_count=len(db_records)
        )
        
    except Exception as e:
        logger.error(f"Error fetching all database records: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/database/query/{filename}", response_model=DatabaseQueryResponse)
async def query_database_by_filename(filename: str):
    """
    Query database using filename to extract division and stocklist code.
    
    Parses the filename to extract:
    - Division code (first 3 characters)
    - Stocklist code (second part after underscore)
    
    Then queries the database for matching records.
    
    Returns:
        DatabaseQueryResponse with parsed data and matching records
    """
    try:
        # Initialize database if not already done
        initialize_database(sample_data=True)
        
        # Get database service
        db_service = get_database_service()
        
        # Query by filename
        result = db_service.query_by_filename(filename)
        
        if not result["success"]:
            return DatabaseQueryResponse(
                success=False,
                parsed_data=result["parsed_data"],
                records=[],
                record_count=0,
                error=result.get("error", "Unknown error")
            )
        
        # Convert records to DatabaseRecord models
        records = [DatabaseRecord(**record) for record in result["records"]]
        
        return DatabaseQueryResponse(
            success=True,
            parsed_data=result["parsed_data"],
            records=records,
            record_count=result["record_count"]
        )
        
    except Exception as e:
        logger.error(f"Error querying database for {filename}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


def _load_extracted_content(
    db: Session,
    filename: str,
    document_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Load scanned extracted JSON content for a file (by document_id first, then latest filename)."""
    db_data = None
    if document_id:
        db_data = db.query(ExtractedData).filter(ExtractedData.document_id == document_id).first()
    if not db_data and filename:
        db_data = (
            db.query(ExtractedData)
            .filter(ExtractedData.file_name == filename)
            .order_by(ExtractedData.id.desc())
            .first()
        )
    if db_data and db_data.extracted_text:
        try:
            parsed = json.loads(db_data.extracted_text)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    if filename:
        try:
            disk_res = get_file_processor().get_result(filename)
            if isinstance(disk_res, dict):
                return disk_res
        except Exception:
            pass
    return None


def _resolve_reporting_period(
    db: Session,
    filename: str,
    document_id: Optional[str] = None,
    extracted_content: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Resolve the reporting period strictly by extracting it from the scanned file content itself.
    Manual period overrides are intentionally disallowed.
    """
    content = extracted_content if extracted_content is not None else _load_extracted_content(db, filename, document_id)
    return extract_reporting_period(content, filename)


def _query_secondary_sales_records(
    db: Session,
    stockist_code: str,
    division_name: str,
    month: int,
    year: int,
) -> List[Dict[str, Any]]:
    """Query secondary_sales strictly filtered by stockist_code, division_name, Month, and Year."""
    sql_query = text("""
        SELECT *
        FROM secondary_sales
        WHERE UPPER(TRIM(Stockist_code)) = UPPER(TRIM(:stockist_code))
          AND UPPER(TRIM(Division_name)) = UPPER(TRIM(:division_name))
          AND Month = :month
          AND Year = :year
    """)
    params: Dict[str, Any] = {
        "stockist_code": stockist_code.strip().upper(),
        "division_name": division_name.strip().upper(),
        "month": int(month),
        "year": int(year),
    }

    res = db.execute(sql_query, params).mappings().all()

    records: List[Dict[str, Any]] = []
    for row in res:
        clean_row = {}
        for k, v in row.items():
            clean_key = str(k).replace("\ufeff", "").strip()
            clean_row[clean_key] = v
        records.append(clean_row)
    return records


def _format_no_records_message(
    division_name: str,
    stockist_code: str,
    month_name: Optional[str] = None,
    year: Optional[int] = None,
) -> str:
    """Build a clear message when no secondary_sales records exist for the queried filter."""
    period_parts = [p for p in (month_name, str(year) if year is not None else None) if p]
    if period_parts:
        period_label = " ".join(period_parts)
        return (
            f"No database records found for {period_label} "
            f"(Division: {division_name}, Stockist Code: {stockist_code})."
        )
    return f"No records found for division {division_name} and stockist code {stockist_code}"


@router.get("/secondary-sales/by-filename")
async def get_secondary_sales_by_filename(
    filename: str,
    document_id: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Query secondary_sales table using division_name, stockist_code, and reporting month/year
    strictly identified from the scanned file itself.
    Never retrieves records from another month if month/year cannot be identified.
    """
    try:
        if not filename:
            raise HTTPException(status_code=400, detail="Filename parameter is required")

        parsed_data = parse_filename(filename)

        div_code = parsed_data.get("division_code")
        div_name = parsed_data.get("division_name")
        stockist_code = parsed_data.get("stockist_code")
        error = parsed_data.get("error")

        # Always convert division code to the actual database division name
        if div_code:
            div_name = DIVISION_MAP.get(
                div_code.strip().upper(),
                div_name.strip().upper() if div_name else div_code.strip().upper()
            )
        elif div_name:
            div_name = DIVISION_MAP.get(
                div_name.strip().upper(),
                div_name.strip().upper()
            )

        # Keep parsed_data consistent with the value used for DB filtering
        parsed_data["division_name"] = div_name

        period_info = _resolve_reporting_period(
            db=db,
            filename=filename,
            document_id=document_id,
        )
        month_num = period_info["month"]
        year_num = period_info["year"]
        month_name = period_info["month_name"]

        response_parsed_data = {
            "filename": filename,
            "division_code": div_code,
            "division_name": div_name,
            "stockist_code": stockist_code,
            "month": month_num,
            "year": year_num,
            "month_name": month_name,
            "period_source": period_info["source"],
            "period_matched_text": period_info["matched_text"],
        }

        # Check for extraction errors
        if not parsed_data.get("is_valid") or error or not div_name or not stockist_code:
            err_msg = error or "Failed to extract division code or stockist code from filename"
            logger.warning(f"[DATABASE QUERY FAILED] {err_msg} for filename '{filename}'")
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "parsed_data": response_parsed_data,
                    "requires_period_confirmation": False,
                    "record_count": 0,
                    "records": [],
                    "error": err_msg,
                    "message": err_msg
                }
            )

        # Require reporting month & year from the scanned file before querying DB
        if not period_info["is_identified"]:
            msg = (
                "Reporting month and year could not be identified from the scanned file. "
                "No database records were fetched."
            )
            logger.warning(f"[REPORTING PERIOD MISSING] {msg} (filename='{filename}', doc_id='{document_id}')")
            return {
                "success": True,
                "parsed_data": response_parsed_data,
                "requires_period_confirmation": False,
                "record_count": 0,
                "records": [],
                "message": msg,
            }

        # Get DB name for logging
        try:
            db_name = db.execute(text("SELECT DATABASE()")).scalar() or "ocr"
        except Exception:
            db_name = "ocr"

        records = _query_secondary_sales_records(
            db=db,
            stockist_code=stockist_code,
            division_name=div_name,
            month=month_num,
            year=year_num,
        )

        record_count = len(records)

        logger.info(
            f"\n============================================\n"
            f"FILENAME & CONTENT PARSER\n"
            f"============================================\n"
            f"Filename: {filename}\n"
            f"Division Code: {div_code}\n"
            f"Division Name: {div_name}\n"
            f"Stockist Code: {stockist_code}\n"
            f"Month: {month_name or month_num} | Year: {year_num} (source={period_info['source']})\n\n"
            f"============================================\n"
            f"DATABASE LOOKUP\n"
            f"============================================\n"
            f"Database: {db_name}\n"
            f"Table: secondary_sales\n"
            f"Division: {div_name}\n"
            f"Stockist Code: {stockist_code}\n"
            f"Month: {month_num} | Year: {year_num}\n"
            f"Records Found: {record_count}\n\n"
            f"============================================\n"
            f"DATABASE LOOKUP SUCCESS\n"
            f"============================================"
        )

        if record_count == 0:
            return {
                "success": True,
                "parsed_data": response_parsed_data,
                "requires_period_confirmation": False,
                "record_count": 0,
                "records": [],
                "message": _format_no_records_message(div_name, stockist_code, month_name, year_num),
            }

        return {
            "success": True,
            "parsed_data": response_parsed_data,
            "requires_period_confirmation": False,
            "record_count": record_count,
            "records": records,
            "message": f"Successfully retrieved {record_count} record(s)"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error querying secondary sales by filename for '{filename}': {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Database query error: {str(e)}")


@router.get("/database/query-by-filename-details/{filename}")
async def query_database_by_filename_details(
    filename: str,
    division_name: Optional[str] = None,
    document_id: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Query secondary_sales database records using filename & scanned reporting period.
    Uses Stockist Code, Division Name, Month, and Year strictly from the scanned file.
    """
    try:
        parsed_data = parse_filename(filename)

        stocklist_code_from_filename = parsed_data.get("stockist_code")
        division_from_filename = parsed_data.get("division_name")
        final_division = (division_name or division_from_filename or "").strip()

        if not parsed_data["is_valid"] and not stocklist_code_from_filename:
            stocklist_code = filename.strip().upper()
            parsed_data["stocklist_code"] = stocklist_code
            parsed_data["stockist_code"] = stocklist_code
            parsed_data["is_valid"] = True
        else:
            stocklist_code = stocklist_code_from_filename

        period_info = _resolve_reporting_period(
            db=db,
            filename=filename,
            document_id=document_id,
        )
        month_num = period_info["month"]
        year_num = period_info["year"]
        month_name = period_info["month_name"]

        parsed_data["month"] = month_num
        parsed_data["year"] = year_num
        parsed_data["month_name"] = month_name
        parsed_data["period_source"] = period_info["source"]
        parsed_data["period_matched_text"] = period_info["matched_text"]

        if not period_info["is_identified"]:
            return {
                "success": True,
                "parsed_data": parsed_data,
                "stocklist_code": stocklist_code,
                "division": final_division,
                "month": None,
                "year": None,
                "month_name": None,
                "requires_period_confirmation": False,
                "records": [],
                "record_count": 0,
                "message": (
                    "Reporting month and year could not be identified from the scanned file. "
                    "No database records were fetched."
                ),
            }

        records = []
        if stocklist_code and final_division:
            records = _query_secondary_sales_records(
                db=db,
                stockist_code=stocklist_code,
                division_name=final_division,
                month=month_num,
                year=year_num,
            )

        message = (
            _format_no_records_message(final_division, stocklist_code, month_name, year_num)
            if len(records) == 0 and stocklist_code and final_division
            else f"Successfully retrieved {len(records)} record(s)"
        )

        return {
            "success": True,
            "parsed_data": parsed_data,
            "stocklist_code": stocklist_code,
            "division": final_division,
            "month": month_num,
            "year": year_num,
            "month_name": month_name,
            "requires_period_confirmation": False,
            "records": records,
            "record_count": len(records),
            "message": message,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error querying database by filename details for {filename}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/database/divisions")
async def get_divisions():
    """
    Get all unique divisions from the database.
    
    Returns:
        List of division names
    """
    try:
        initialize_database(sample_data=True)
        db_service = get_database_service()
        divisions = db_service.get_all_divisions()
        return {"success": True, "divisions": divisions}
    except Exception as e:
        logger.error(f"Error getting divisions: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/database/stocklists/{division}")
async def get_stocklists(division: str):
    """
    Get all stocklist codes for a specific division.
    
    Args:
        division: Division name
        
    Returns:
        List of stocklist codes
    """
    try:
        initialize_database(sample_data=True)
        db_service = get_database_service()
        stocklists = db_service.get_stocklists_by_division(division)
        return {"success": True, "division": division, "stocklists": stocklists}
    except Exception as e:
        logger.error(f"Error getting stocklists for {division}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/database/all-stocklist-codes", response_model=List[str])
async def get_all_stocklist_codes(db: Session = Depends(get_db)):
    """
    Get all unique stocklist codes present in the database.
    
    Returns:
        List of unique stocklist codes
    """
    try:
        stocklist_codes = db.query(ExtractedData.stocklist_code).distinct().all()
        return [code[0] for code in stocklist_codes if code[0] is not None]
    except Exception as e:
        logger.error(f"Error getting all stocklist codes: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/external-files", response_class=JSONResponse)
async def get_external_files(
    scraper: ExternalFileScraper = Depends(get_external_file_scraper),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    month: Optional[str] = None,
    year: Optional[str] = None,
    search_text: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Scrape list of files from the external secondary sales folder.
    Supports in-memory caching and optional filtering by year, month, date range, or stocklist code.
    """
    logger.info("Request received for /external-files")
    search_term = search_text
    logger.info(f"Parameters received: year={year}, month={month}, start_date={start_date}, end_date={end_date}, search_text={search_text}")

    # Allow request if date parameters OR a search term / stocklist code are provided
    if not ((start_date and end_date) or (year and month and year != 'all' and month != 'all') or search_text):
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Please enter a Stocklist Code or File Name in the search bar, or select a Year & Month / Date Range.",
                "failed_step": "Parameter validation"
            }
        )

    try:
        files = await scraper.fetch_external_files(
            start_date_str=start_date,
            end_date_str=end_date,
            month_str=month,
            year_str=year,
            search_text=search_text # Pass search_text to scraper for cache key and in-memory filtering
        )

        # Enrich each file with real is_processed status, document_id, and match_percentage from DB
        if files:
            file_names = [f["name"] for f in files]
            # Get scanned files in DB
            scanned_rows = db.query(ExtractedData).filter(
                ExtractedData.file_name.in_(file_names)
            ).all()

            scanned_map = {}
            for row in scanned_rows:
                if not row.document_id:
                    row.document_id = generate_document_id()
                    db.commit()
                scanned_map[row.file_name] = row

            enriched = []
            for f in files:
                f_copy = {k: v for k, v in f.items() if k != "upload_date_obj"}
                scanned_entry = scanned_map.get(f["name"])
                if scanned_entry:
                    f_copy["document_id"] = scanned_entry.document_id
                    f_copy["is_processed"] = True

                    recs = db.query(ReconciledData).filter(
                        ReconciledData.document_id == scanned_entry.document_id
                    ).all()
                    if not recs:
                        recs = db.query(ReconciledData).filter(
                            ReconciledData.file_name == f["name"]
                        ).all()
                    if recs:
                        total = len(recs)
                        matched = sum(1 for r in recs if r.status and r.status.upper() == "MATCHED")
                        f_copy["match_percentage"] = round(matched / total * 100, 1) if total > 0 else None
                        f_copy["status"] = scanned_entry.status or "Completed"
                    else:
                        f_copy["match_percentage"] = None
                        f_copy["status"] = scanned_entry.status or "Mapping Required"
                else:
                    h = hashlib.md5(f"{f['name']}_{f.get('url','')}".encode()).hexdigest()[:12]
                    f_copy["document_id"] = f"doc_ext_{h}"
                    f_copy["is_processed"] = False
                    f_copy["match_percentage"] = None
                    f_copy["status"] = "New"
                enriched.append(f_copy)
            files = enriched
        else:
            files = [{k: v for k, v in f.items() if k != "upload_date_obj"} for f in files]

        return {
            "success": True,
            "count": len(files),
            "files": files
        }
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        logger.error(f"Error in get_external_files endpoint: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail={
                "success": False,
                "error": "An unexpected error occurred while fetching external files.",
                "failed_step": "External file fetching",
                "details": str(e)
            }
        )


@router.post("/scan-external")
async def scan_external_file(request: ScanExternalRequest, db: Session = Depends(get_db)):
    """
    Download a file from an external URL, save it to the input directory,
    and process it using the AI extraction engine.
    """
    url = request.url
    filename = request.filename
    doc_id = request.document_id or generate_document_id()
    
    try:
        processor = get_file_processor()
        
        # Optimization: Check if DB record or cached result exists
        db_data = None
        if request.document_id:
            db_data = db.query(ExtractedData).filter(ExtractedData.document_id == request.document_id).first()
        if not db_data:
            db_data = (
                db.query(ExtractedData)
                .filter(ExtractedData.file_name == filename)
                .order_by(ExtractedData.id.desc())
                .first()
            )

        if db_data and db_data.extracted_text:
            if not db_data.document_id:
                db_data.document_id = doc_id
                db.commit()
            try:
                cached_json = json.loads(db_data.extracted_text)
            except Exception:
                cached_json = None
            reporting_period = extract_reporting_period(cached_json, filename)
            logger.info(f"Returning cached DB result for file instance {doc_id} ({filename})")
            return {
                "success": True,
                "message": "File already processed, returned cached results",
                "reporting_period": reporting_period,
                "result": ExtractedDataSchema.from_orm(db_data).dict()
            }

        cached_result = processor.get_result(filename)
        if cached_result:
            logger.info(f"Cache found on disk but DB record missing. Inserting into database for {filename} with doc_id {doc_id}")
            parsed_name_data = parse_filename(filename)
            db_data = ExtractedData(
                document_id=doc_id,
                file_name=filename,
                extracted_text=json.dumps(cached_result),
                division_code=parsed_name_data.get("division_code"),
                division=parsed_name_data.get("division_name"),
                stocklist_code=parsed_name_data.get("stocklist_code"),
                territory=parsed_name_data.get("territory"),
                region=parsed_name_data.get("region"),
                store_name=parsed_name_data.get("store_name")
            )
            db.add(db_data)
            db.commit()
            db.refresh(db_data)
            reporting_period = extract_reporting_period(cached_result, filename)
            return {
                "success": True,
                "message": "File restored from cache and saved to database",
                "reporting_period": reporting_period,
                "result": ExtractedDataSchema.from_orm(db_data).dict()
            }
            
        # Prepare folders
        input_folder = get_input_folder()
        output_folder = get_output_folder()
        processed_folder = get_processed_folder()
        failed_folder = get_failed_folder()
        
        file_path = input_folder / filename
        
        # Download the file
        logger.info(f"Downloading file from {url} to {file_path}")
        response = requests.get(url, stream=True, timeout=60)
        response.raise_for_status()
        
        with open(file_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        # Process the single file
        result = await processor._process_single_file(
            file_path, output_folder, processed_folder, failed_folder
        )
        
        if result["success"]:
            # Load result JSON
            res_data = processor.get_result(filename)
            
            # Parse filename for division and stocklist code
            parsed_name_data = parse_filename(filename)
            division_code = parsed_name_data.get("division_code")
            division = parsed_name_data.get("division_name")
            stocklist_code = parsed_name_data.get("stocklist_code")
            territory = parsed_name_data.get("territory")
            region = parsed_name_data.get("region")
            store_name = parsed_name_data.get("store_name")

            # Store in database
            db_data = ExtractedData(
                document_id=doc_id,
                file_name=filename,
                extracted_text=json.dumps(res_data),
                division_code=division_code,
                division=division,
                stocklist_code=stocklist_code,
                territory=territory,
                region=region,
                store_name=store_name,
                status="Scanning"
            )
            db.add(db_data)
            db.commit()
            db.refresh(db_data)

            # Auto-Pipeline: check reusable template & auto-reconcile
            auto_res = auto_process_file_pipeline(db, db_data)

            match_percentage = auto_res.get("match_percentage")

            # Invalidate scraper cache so the next /external-files search reflects is_processed=True
            try:
                scraper = get_external_file_scraper()
                scraper._cache.clear()
                logger.info(f"Scraper cache cleared after scanning {filename}")
            except Exception as cache_err:
                logger.warning(f"Could not clear scraper cache: {cache_err}")

            reporting_period = extract_reporting_period(res_data, filename)
            return {
                "success": True,
                "message": f"File scanned. Pipeline status: {db_data.status}",
                "status": db_data.status,
                "auto_applied": auto_res.get("auto_applied", False),
                "reporting_period": reporting_period,
                "result": ExtractedDataSchema.from_orm(db_data).dict(),
                "match_percentage": match_percentage,
                "pipeline": auto_res
            }
        else:
            return {
                "success": False,
                "error": result.get("error", "Extraction failed"),
                "error_type": result.get("error_type", "general_error")
            }
            
    except Exception as e:
        logger.error(f"Error scanning external file {filename}: {str(e)}")
        # Clean up input file if it exists and failed
        try:
            temp_file = get_input_folder() / filename
            if temp_file.exists():
                temp_file.unlink()
        except:
            pass
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/scan-external-batch")
async def scan_external_batch(request: ScanExternalBatchRequest, db: Session = Depends(get_db)):
    """
    Download and scan multiple external files in a batch.
    For each file in the batch:
    1. Downloads & extracts data via AI engine (or fetches cached result).
    2. Automatically checks if a previous template (DocumentMapping) exists.
    3. If a previous template exists, automatically applies column mapping, compares closing values with DB,
       calculates match percentage, and reconciles data.
    """
    results = []
    auto_mapped_count = 0
    mapping_required_count = 0
    failed_count = 0

    for item in request.files:
        try:
            res = await scan_external_file(item, db)
            if res.get("success"):
                if res.get("auto_applied"):
                    auto_mapped_count += 1
                else:
                    mapping_required_count += 1
            else:
                failed_count += 1
            results.append({
                "filename": item.filename,
                "document_id": item.document_id,
                "result": res
            })
        except Exception as item_err:
            logger.error(f"Batch item failed for {item.filename}: {item_err}")
            failed_count += 1
            results.append({
                "filename": item.filename,
                "document_id": item.document_id,
                "result": {"success": False, "error": str(item_err)}
            })

    # Clear scraper cache once for the entire batch
    try:
        scraper = get_external_file_scraper()
        scraper._cache.clear()
        logger.info(f"Scraper cache cleared after batch scanning {len(request.files)} files")
    except Exception as cache_err:
        logger.warning(f"Could not clear scraper cache: {cache_err}")

    return {
        "success": True,
        "message": f"Batch scan completed: {auto_mapped_count} auto-mapped using previous templates, {mapping_required_count} require mapping, {failed_count} failed.",
        "total_files": len(request.files),
        "processed_count": len(results) - failed_count,
        "auto_mapped_count": auto_mapped_count,
        "mapping_required_count": mapping_required_count,
        "failed_count": failed_count,
        "results": results
    }


# ───────────────────────────────────────────────────────────────────────────
# Company Closing Column Preferences
# ───────────────────────────────────────────────────────────────────────────

class CompanyClosingColumnRequest(BaseModel):
    company_name: str = Field(..., description="Company / store name")
    stocklist_code: Optional[str] = Field(None, description="Stocklist code for the company")
    closing_column: str = Field(..., description="Column name to use as closing stock")


@router.post("/company-closing-column")
async def save_company_closing_column(
    request: CompanyClosingColumnRequest,
    db: Session = Depends(get_db)
):
    """
    Save or update the closing column preference for a company.
    This is persistent – used for all monthly files from the same company.
    """
    try:
        existing = db.query(CompanyClosingColumn).filter(
            CompanyClosingColumn.company_name == request.company_name
        ).first()
        if existing:
            existing.closing_column = request.closing_column
            if request.stocklist_code:
                existing.stocklist_code = request.stocklist_code
        else:
            record = CompanyClosingColumn(
                company_name=request.company_name,
                stocklist_code=request.stocklist_code,
                closing_column=request.closing_column,
            )
            db.add(record)
        db.commit()
        return {"success": True, "message": f"Closing column '{request.closing_column}' saved for '{request.company_name}'"}
    except Exception as e:
        logger.error(f"Error saving company closing column: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/company-closing-column/all")
async def get_all_company_closing_columns(db: Session = Depends(get_db)):
    """Get all saved company closing column preferences."""
    try:
        records = db.query(CompanyClosingColumn).all()
        return {
            "success": True,
            "data": [
                {
                    "id": r.id,
                    "company_name": r.company_name,
                    "stocklist_code": r.stocklist_code,
                    "closing_column": r.closing_column,
                }
                for r in records
            ]
        }
    except Exception as e:
        logger.error(f"Error getting company closing columns: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/company-closing-column/{company_name}")
async def get_company_closing_column(
    company_name: str,
    db: Session = Depends(get_db)
):
    """Get saved closing column preference for a specific company."""
    try:
        record = db.query(CompanyClosingColumn).filter(
            CompanyClosingColumn.company_name == company_name
        ).first()
        if not record:
            return {"success": False, "closing_column": None}
        return {"success": True, "closing_column": record.closing_column, "stocklist_code": record.stocklist_code}
    except Exception as e:
        logger.error(f"Error getting company closing column for {company_name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ───────────────────────────────────────────────────────────────────────────
# Closing Column Comparison
# ───────────────────────────────────────────────────────────────────────────

class ClosingCompareRequest(BaseModel):
    filename: str = Field(..., description="Filename of the scanned file")
    company_name: str = Field(..., description="Company name")
    closing_column: str = Field(..., description="Column name used as closing stock in the file")
    product_column: str = Field(..., description="Column name used as product/item name in the file")
    table_index: int = Field(default=0, description="Index of the table inside the file to compare")


@router.post("/compare-closing-column")
async def compare_closing_column(
    request: ClosingCompareRequest,
    db: Session = Depends(get_db)
):
    """
    Compare the closing column values from the scanned file against the database records
    for the same file/stocklist. Returns matched and mismatched rows.
    """
    try:
        # Load extracted JSON for the file from DB
        db_extracted = db.query(ExtractedData).filter(
            ExtractedData.file_name == request.filename
        ).first()

        if not db_extracted or not db_extracted.extracted_text:
            raise HTTPException(status_code=404, detail=f"No extracted data found for file: {request.filename}")

        try:
            file_content = json.loads(db_extracted.extracted_text)
        except json.JSONDecodeError:
            raise HTTPException(status_code=422, detail="Stored extracted data is not valid JSON")

        tables = file_content.get("tables", [])
        if not tables or request.table_index >= len(tables):
            raise HTTPException(status_code=404, detail=f"Table index {request.table_index} not found in extracted data")

        table = tables[request.table_index]
        columns = table.get("columns", [])
        rows = table.get("rows", [])

        if request.closing_column not in columns:
            raise HTTPException(
                status_code=400,
                detail=f"Column '{request.closing_column}' not found. Available: {columns}"
            )

        product_col_idx = columns.index(request.product_column) if request.product_column in columns else 0
        closing_col_idx = columns.index(request.closing_column)

        # Build product -> file_closing_qty map from the scanned file
        file_map = {}
        for row in rows:
            prod_name = str(row[product_col_idx]).strip() if product_col_idx < len(row) else ""
            closing_val_str = str(row[closing_col_idx]).strip() if closing_col_idx < len(row) else "0"
            cleaned = closing_val_str.replace(",", "").replace(" ", "")
            try:
                closing_val = float(cleaned) if cleaned else 0.0
            except ValueError:
                closing_val = 0.0
            if prod_name:
                file_map[prod_name.lower()] = {"original_name": prod_name, "closing_qty": closing_val}

        # Get database records for this file (by stocklist code)
        db_service = get_database_service()
        result = db_service.query_by_filename(request.filename)
        db_records = result.get("records", []) if result.get("success") else []

        # Compare
        matched = []
        mismatched = []
        not_found_in_file = []

        def normalize(s):
            return str(s).lower().strip().replace(" ", "") if s else ""

        for db_rec in db_records:
            db_prod = db_rec.get("product_name", "") or ""
            db_qty = db_rec.get("quantity") or 0
            norm_db_prod = normalize(db_prod)

            # Find best match in file
            file_entry = None
            for key, val in file_map.items():
                if norm_db_prod == key or norm_db_prod in key or key in norm_db_prod:
                    file_entry = val
                    break

            if file_entry is None:
                not_found_in_file.append({
                    "product_name": db_prod,
                    "db_closing_qty": db_qty,
                    "file_closing_qty": None,
                    "status": "Not Found in File"
                })
            else:
                file_qty = file_entry["closing_qty"]
                if float(db_qty) == file_qty:
                    matched.append({
                        "product_name": db_prod,
                        "file_product_name": file_entry["original_name"],
                        "db_closing_qty": db_qty,
                        "file_closing_qty": file_qty,
                        "status": "Match"
                    })
                else:
                    mismatched.append({
                        "product_name": db_prod,
                        "file_product_name": file_entry["original_name"],
                        "db_closing_qty": db_qty,
                        "file_closing_qty": file_qty,
                        "difference": file_qty - float(db_qty),
                        "status": "Mismatch"
                    })

        return {
            "success": True,
            "filename": request.filename,
            "company_name": request.company_name,
            "closing_column": request.closing_column,
            "total_db_records": len(db_records),
            "matched_count": len(matched),
            "mismatched_count": len(mismatched),
            "not_found_count": len(not_found_in_file),
            "matched": matched,
            "mismatched": mismatched,
            "not_found_in_file": not_found_in_file,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in compare_closing_column for {request.filename}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ───────────────────────────────────────────────────────────────────────────
# Store Column Mapping & Reconciliation
# ───────────────────────────────────────────────────────────────────────────

from ..schemas.api import StoreMappingCompareRequest, ColumnMappingPair
from ..schemas.store_mapping import StoreMappingApplyRequest
import difflib
from ..utils.reconciliation_utils import normalize_product_name, normalize_comparison_value
from rapidfuzz import fuzz, process

@router.get("/store-column-mapping/{stocklist_code}")
async def get_store_column_mapping(stocklist_code: str, db: Session = Depends(get_db)):
    try:
        record = db.query(StoreColumnMapping).filter(
            StoreColumnMapping.stocklist_code == stocklist_code
        ).first()
        if not record:
            return {"success": False, "mapping": None}
        return {
            "success": True,
            "mapping": {
                "stocklist_code": record.stocklist_code,
                "extracted_column": record.extracted_column,
                "db_column": record.db_column
            }
        }
    except Exception as e:
        logger.error(f"Error getting store mapping for {stocklist_code}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

def compare_store_mapping_logic(db: Session, request: StoreMappingCompareRequest, key_corrections: Optional[List[Dict[str, str]]] = None):
    FUZZY_MATCH_THRESHOLD = request.confidence_threshold if request.confidence_threshold is not None else 75.0

    db_extracted = None
    if getattr(request, "document_id", None):
        db_extracted = db.query(ExtractedData).filter(ExtractedData.document_id == request.document_id).first()
    if not db_extracted:
        db_extracted = (
            db.query(ExtractedData)
            .filter(ExtractedData.file_name == request.filename)
            .order_by(ExtractedData.id.desc())
            .first()
        )
    if not db_extracted or not db_extracted.extracted_text:
        raise HTTPException(status_code=404, detail="Extracted data not found")
    
    file_content = json.loads(db_extracted.extracted_text)
    tables = file_content.get("tables", [])
    if not tables or request.table_index >= len(tables):
        raise HTTPException(status_code=404, detail="Table not found in extracted data")
        
    table = tables[request.table_index]
    columns = table.get("columns", [])
    rows = table.get("rows", [])
    
    mapped_pairs = []
    if request.column_mappings:
        for pair in request.column_mappings:
            mapped_pairs.append({
                "extracted_column": pair.extracted_column,
                "db_column": pair.db_column
            })
    elif request.extracted_column and request.db_column:
        mapped_pairs.append({
            "extracted_column": request.extracted_column,
            "db_column": request.db_column
        })

    if not mapped_pairs:
        raise HTTPException(status_code=400, detail="No column mappings specified for comparison")

    for pair in mapped_pairs:
        req_ext = pair["extracted_column"]
        ext_col_name = None
        if req_ext in columns:
            ext_col_name = req_ext
        else:
            for col in columns:
                if col.strip().lower() == req_ext.strip().lower():
                    ext_col_name = col
                    break
        if not ext_col_name:
            raise HTTPException(status_code=400, detail=f"Column '{req_ext}' not found in file")
        pair["resolved_extracted_column"] = ext_col_name

    parsed_name_data = parse_filename(request.filename)
    stocklist_code = request.stocklist_code or parsed_name_data.get("stocklist_code", request.filename.strip().upper())
    division = request.division
    if division:
        division = DIVISION_MAP.get(division.strip().upper(), division.strip().upper())
    else:
        division = parsed_name_data.get("division_name")

    period_info = _resolve_reporting_period(
        db=db,
        filename=request.filename,
        document_id=getattr(request, "document_id", None),
        extracted_content=file_content,
    )
    if not period_info["is_identified"]:
        raise HTTPException(
            status_code=400,
            detail="Reporting month and year could not be identified from the scanned file."
        )

    month_num = period_info["month"]
    year_num = period_info["year"]
    month_name = period_info["month_name"]

    inspector = inspect(db.get_bind())
    db_tables = inspector.get_table_names()
    target_table = None
    for t in ["secondary_sales", "april_secondarysales_extract", "stocklist_data"]:
        if t in db_tables:
            target_table = t
            break
    
    if not target_table:
        raise HTTPException(status_code=400, detail="No suitable database table found for reconciliation.")

    table_cols = {c["name"]: c["name"] for c in inspector.get_columns(target_table)}
    table_cols_lower = {k.lower(): k for k in table_cols}

    db_records = []
    stockist_col = table_cols_lower.get("stockist_code") or table_cols_lower.get("stocklist_code") or "Stockist_code"
    division_col = table_cols_lower.get("division_name") or table_cols_lower.get("division") or "Division_name"
    sql_clauses = [f"UPPER(TRIM(`{stockist_col}`)) = :stocklist_code"]
    params: Dict[str, Any] = {"stocklist_code": stocklist_code.strip().upper()}
    if division:
        sql_clauses.append(f"UPPER(TRIM(`{division_col}`)) = :division")
        params["division"] = division.strip().upper()
    if "month" in table_cols_lower:
        m_col = table_cols_lower["month"]
        if target_table == "stocklist_data":
            sql_clauses.append(f"LOWER(TRIM(`{m_col}`)) = :month_name")
            params["month_name"] = (month_name or "").lower()
        else:
            sql_clauses.append(f"`{m_col}` = :month")
            params["month"] = int(month_num)
    if "year" in table_cols_lower:
        y_col = table_cols_lower["year"]
        sql_clauses.append(f"`{y_col}` = :year")
        params["year"] = int(year_num)

    sql_query = f"SELECT * FROM `{target_table}` WHERE {' AND '.join(sql_clauses)}"
    res = db.execute(text(sql_query), params).mappings().all()
    for r in res:
        clean_row = {str(k).replace("\ufeff", "").strip(): v for k, v in r.items()}
        db_records.append(clean_row)

    if not db_records:
        raise HTTPException(
            status_code=404,
            detail=_format_no_records_message(division or "", stocklist_code, month_name, year_num)
        )

    requested_db_product_column = request.database_product_column
    db_product_column = None
    if db_records:
        if requested_db_product_column in db_records[0]:
            db_product_column = requested_db_product_column
        else:
            for col in db_records[0].keys():
                if col.lower() == requested_db_product_column.lower():
                    db_product_column = col
                    break
    if not db_product_column:
        raise HTTPException(
            status_code=400,
            detail=f"Database row-key column '{requested_db_product_column}' not found in database records."
        )

    for pair in mapped_pairs:
        req_db = pair["db_column"]
        db_col_name = req_db
        if db_records:
            if req_db in db_records[0]:
                db_col_name = req_db
            else:
                for col in db_records[0].keys():
                    if col.lower() == req_db.lower():
                        db_col_name = col
                        break
        pair["resolved_db_column"] = db_col_name

    extracted_products_map = {}
    extracted_product_names_list = []
    requested_ext_product_column = request.extracted_product_column
    extracted_product_column_name = None
    if requested_ext_product_column in columns:
        extracted_product_column_name = requested_ext_product_column
    else:
        for actual_col_name in columns:
            if actual_col_name.lower() == requested_ext_product_column.lower():
                extracted_product_column_name = actual_col_name
                break

    if not extracted_product_column_name:
        raise HTTPException(
            status_code=400,
            detail=f"Extracted row-key column '{requested_ext_product_column}' not found in file."
        )

    ext_prod_col_idx = columns.index(extracted_product_column_name)

    for i, row in enumerate(rows):
        original_extracted_product = str(row[ext_prod_col_idx]).strip() if ext_prod_col_idx < len(row) else ""
        if not original_extracted_product:
            continue

        normalized_extracted_product = normalize_product_name(original_extracted_product)
        row_values = {}
        for col_idx, col_name in enumerate(columns):
            row_values[col_name] = str(row[col_idx]).strip() if col_idx < len(row) else None

        if normalized_extracted_product not in extracted_products_map:
            extracted_products_map[normalized_extracted_product] = {
                "original_name": original_extracted_product,
                "row_values": row_values,
                "matched": False,
                "db_record_id": None,
                "db_product_name": None,
                "product_match_score": 0
            }
            extracted_product_names_list.append((original_extracted_product, normalized_extracted_product))
        else:
            extracted_products_map[normalized_extracted_product]["row_values"].update(row_values)

    comparisons = []
    db_matched_ids = set()

    def add_comparison_items_for_matched_pair(db_rec, db_prod_orig, ext_data, score):
        db_rec_id = db_rec.get("id") or db_rec.get("Id")
        for pair in mapped_pairs:
            ext_col = pair["resolved_extracted_column"]
            db_col = pair["resolved_db_column"]
            ext_val_raw = ext_data["row_values"].get(ext_col)
            db_val_raw = db_rec.get(db_col)

            ext_val_norm = normalize_comparison_value(ext_val_raw)
            db_val_norm = normalize_comparison_value(db_val_raw)

            if ext_val_norm is None and db_val_norm is None:
                status = "EMPTY VALUE"
            elif ext_val_norm == db_val_norm:
                status = "MATCHED"
            else:
                status = "MISMATCHED"

            comparisons.append({
                "database_record_id": db_rec_id,
                "product_name": db_prod_orig,
                "extracted_product_name": ext_data["original_name"],
                "database_product_name": db_prod_orig,
                "product_match_score": score,
                "database_column": pair["db_column"],
                "extracted_column": pair["extracted_column"],
                "database_value": db_val_raw,
                "extracted_value": ext_val_raw,
                "status": status,
            })

    # Stage 0: Key Corrections / Synonym Overrides
    if key_corrections:
        for corr in key_corrections:
            src_norm = normalize_product_name(corr.get("source_value") or "")
            db_norm = normalize_product_name(corr.get("db_value") or "")
            if src_norm and db_norm and src_norm in extracted_products_map:
                ext_data = extracted_products_map[src_norm]
                if not ext_data["matched"]:
                    target_db_rec = None
                    for drec in db_records:
                        rec_id = drec.get("id") or drec.get("Id")
                        if rec_id not in db_matched_ids:
                            p_orig = str(drec.get(db_product_column, "")).strip()
                            if normalize_product_name(p_orig) == db_norm:
                                target_db_rec = drec
                                break
                    if target_db_rec:
                        rec_id = target_db_rec.get("id") or target_db_rec.get("Id")
                        ext_data["matched"] = True
                        ext_data["db_record_id"] = rec_id
                        ext_data["db_product_name"] = str(target_db_rec.get(db_product_column, "")).strip()
                        ext_data["product_match_score"] = 100
                        db_matched_ids.add(rec_id)
                        add_comparison_items_for_matched_pair(target_db_rec, str(target_db_rec.get(db_product_column, "")).strip(), ext_data, 100)

    # Stage 1: Exact Normalized Match
    for db_rec in db_records:
        db_product_original = str(db_rec.get(db_product_column, "")).strip()
        db_product_normalized = normalize_product_name(db_product_original)
        db_record_id = db_rec.get("id") or db_rec.get("Id")
        if not db_record_id or db_record_id in db_matched_ids:
            continue

        if db_product_normalized in extracted_products_map and not extracted_products_map[db_product_normalized]["matched"]:
            ext_data = extracted_products_map[db_product_normalized]
            ext_data["matched"] = True
            ext_data["db_record_id"] = db_record_id
            ext_data["db_product_name"] = db_product_original
            ext_data["product_match_score"] = 100
            db_matched_ids.add(db_record_id)
            add_comparison_items_for_matched_pair(db_rec, db_product_original, ext_data, 100)

    # Stage 2: RapidFuzz Fuzzy Match
    unmatched_db_records = [rec for rec in db_records if rec.get("id") not in db_matched_ids and rec.get("Id") not in db_matched_ids]
    remaining_extracted_choices = {
        normalized_name: (original_name, extracted_products_map[normalized_name])
        for original_name, normalized_name in extracted_product_names_list
        if not extracted_products_map[normalized_name]["matched"]
    }

    for db_rec in unmatched_db_records:
        db_product_original = str(db_rec.get(db_product_column, "")).strip()
        db_product_normalized = normalize_product_name(db_product_original)
        db_record_id = db_rec.get("id") or db_rec.get("Id")
        if not db_product_normalized or not db_record_id:
            continue

        if remaining_extracted_choices:
            best_match = process.extractOne(
                db_product_normalized, 
                remaining_extracted_choices.keys(), 
                scorer=fuzz.token_set_ratio,
                processor=None
            )
            if best_match and best_match[1] >= FUZZY_MATCH_THRESHOLD:
                matched_normalized_ext_product = best_match[0]
                score = best_match[1]
                original_ext_product_name, ext_data = remaining_extracted_choices[matched_normalized_ext_product]
                if not ext_data["matched"]:
                    ext_data["matched"] = True
                    ext_data["db_record_id"] = db_record_id
                    ext_data["db_product_name"] = db_product_original
                    ext_data["product_match_score"] = score
                    db_matched_ids.add(db_record_id)
                    del remaining_extracted_choices[matched_normalized_ext_product]
                    add_comparison_items_for_matched_pair(db_rec, db_product_original, ext_data, score)
                    continue

        for pair in mapped_pairs:
            db_col = pair["resolved_db_column"]
            comparisons.append({
                "database_record_id": db_record_id,
                "product_name": db_product_original,
                "extracted_product_name": None,
                "database_product_name": db_product_original,
                "product_match_score": 0,
                "database_column": pair["db_column"],
                "extracted_column": pair["extracted_column"],
                "database_value": db_rec.get(db_col),
                "extracted_value": None,
                "status": "NOT FOUND IN EXTRACTED",
            })

    # Stage 3: Extracted products not found in DB
    for normalized_ext_prod, ext_data in extracted_products_map.items():
        if not ext_data["matched"]:
            for pair in mapped_pairs:
                ext_col = pair["resolved_extracted_column"]
                comparisons.append({
                    "database_record_id": None,
                    "product_name": ext_data["original_name"],
                    "extracted_product_name": ext_data["original_name"],
                    "database_product_name": None,
                    "product_match_score": 0,
                    "database_column": pair["db_column"],
                    "extracted_column": pair["extracted_column"],
                    "database_value": None,
                    "extracted_value": ext_data["row_values"].get(ext_col),
                    "status": "PRODUCT NOT FOUND IN DATABASE",
                })

    matched_count = sum(1 for c in comparisons if c["status"] == "MATCHED")
    mismatched_count = sum(1 for c in comparisons if c["status"] == "MISMATCHED")
    product_not_found_db_count = sum(1 for c in comparisons if c["status"] == "PRODUCT NOT FOUND IN DATABASE")
    not_found_extracted_count = sum(1 for c in comparisons if c["status"] == "NOT FOUND IN EXTRACTED")
    empty_value_count = sum(1 for c in comparisons if c["status"] == "EMPTY VALUE")
    total_comparable_products = matched_count + mismatched_count + empty_value_count
    matching_percentage = (matched_count / total_comparable_products * 100) if total_comparable_products > 0 else 0

    summary = ComparisonSummary(
        matched=matched_count,
        mismatched=mismatched_count,
        product_not_found=product_not_found_db_count,
        not_found_in_extracted=not_found_extracted_count,
        empty_value=empty_value_count,
        matching_percentage=round(matching_percentage, 2)
    )

    return {
        "summary": summary.dict(),
        "comparisons": comparisons
    }


def auto_process_file_pipeline(db: Session, db_data: ExtractedData):
    if not db_data or not db_data.extracted_text:
        db_data.status = "Mapping Required"
        db.commit()
        return {"status": "Mapping Required", "auto_applied": False, "match_percentage": None}

    file_name = db_data.file_name
    doc_id = db_data.document_id
    div_name = db_data.division
    stk_code = db_data.stocklist_code
    ext_clean = file_name.split(".")[-1].lower() if "." in file_name else ""

    try:
        content = json.loads(db_data.extracted_text)
        tables = content.get("tables", [])
        if not tables:
            db_data.status = "Mapping Required"
            db.commit()
            return {"status": "Mapping Required", "auto_applied": False, "match_percentage": None}
        table = tables[0]
        columns = table.get("columns", [])
    except Exception as e:
        logger.error(f"Error reading extracted text JSON for {file_name}: {e}")
        db_data.status = "Failed"
        db.commit()
        return {"status": "Failed", "auto_applied": False, "match_percentage": None}

    from ..utils.filename_parser import build_mapping_key, compute_header_fingerprint
    target_key = build_mapping_key(file_name, div_name, stk_code, "sales", ext_clean)
    mapping = db.query(DocumentMapping).filter(
        DocumentMapping.mapping_key == target_key,
        DocumentMapping.status == "active",
    ).order_by(DocumentMapping.updated_at.desc()).first()

    if not mapping and stk_code:
        mapping = db.query(DocumentMapping).filter(
            (DocumentMapping.document_pattern.like(f"%{stk_code}%")) |
            (DocumentMapping.mapping_name.like(f"%{stk_code}%")),
            DocumentMapping.status == "active",
        ).order_by(DocumentMapping.updated_at.desc()).first()

    if not mapping:
        db_data.status = "Mapping Required"
        db.commit()
        return {"status": "Mapping Required", "auto_applied": False, "match_percentage": None}

    current_fp = compute_header_fingerprint(columns)
    saved_fp = mapping.fingerprint
    if not saved_fp and mapping.mapping_config:
        try:
            cfg = json.loads(mapping.mapping_config)
            tpl_cols = [c.get("source_column_name") for c in cfg.get("columns", []) if c.get("source_column_name")]
            if tpl_cols:
                saved_fp = compute_header_fingerprint(tpl_cols)
        except Exception:
            pass

    if saved_fp and current_fp and saved_fp.strip().lower() != current_fp.strip().lower():
        db_data.status = "Mapping Required"
        db.commit()
        return {"status": "Mapping Required", "auto_applied": False, "fingerprint_match": False, "match_percentage": None}

    try:
        cfg = json.loads(mapping.mapping_config) if mapping.mapping_config else {}
        col_mappings = cfg.get("columns", [])
        rk_src = mapping.row_key_source
        rk_db = mapping.row_key_database
        key_corrections = cfg.get("key_corrections", [])
    except Exception as e:
        logger.error(f"Error parsing mapping config for {file_name}: {e}")
        db_data.status = "Mapping Required"
        db.commit()
        return {"status": "Mapping Required", "auto_applied": False, "match_percentage": None}

    if not col_mappings or not rk_src or not rk_db:
        db_data.status = "Mapping Required"
        db.commit()
        return {"status": "Mapping Required", "auto_applied": False, "match_percentage": None}

    period_info = extract_reporting_period(content, file_name)
    if not period_info["is_identified"]:
        db_data.status = "Mapping Required"
        db.commit()
        return {
            "status": "Mapping Required",
            "auto_applied": False,
            "requires_period_confirmation": False,
            "match_percentage": None,
            "message": "Reporting month and year could not be identified from the scanned file.",
        }

    db_data.status = "Comparing"
    db.commit()

    comp_req = StoreMappingCompareRequest(
        filename=file_name,
        document_id=doc_id,
        stocklist_code=stk_code,
        division=div_name,
        month=period_info["month"],
        year=period_info["year"],
        column_mappings=[
            ColumnMappingPair(
                extracted_column=c.get("source_column_name"),
                db_column=c.get("database_column")
            )
            for c in col_mappings if c.get("source_column_name") and c.get("database_column")
        ],
        extracted_product_column=rk_src,
        database_product_column=rk_db,
        confidence_threshold=75.0
    )

    try:
        res = compare_store_mapping_logic(db, comp_req, key_corrections)
        summary = res["summary"]
        comparisons = res["comparisons"]
        match_pct = summary["matching_percentage"]

        recon_rows = []
        for c in comparisons:
            if c["status"] in ["MATCHED", "MISMATCHED"]:
                recon_rows.append(ReconciledData(
                    document_id=doc_id,
                    file_name=file_name,
                    division=div_name,
                    stocklist_code=stk_code,
                    product_name=c["product_name"],
                    extracted_value=str(c.get("extracted_value") or ""),
                    database_value=str(c.get("database_value") or ""),
                    status="Matched" if c["status"] == "MATCHED" else "Mismatched"
                ))

        if doc_id:
            db.query(ReconciledData).filter(ReconciledData.document_id == doc_id).delete()
        else:
            db.query(ReconciledData).filter(ReconciledData.file_name == file_name).delete()

        db.add_all(recon_rows)
        db_data.status = "Completed"

        # Record ProcessingHistory entry
        matched_cnt = summary.get("matched", 0)
        mismatched_cnt = summary.get("mismatched", 0)
        not_found_cnt = summary.get("product_not_found", 0)
        version_used = mapping.version if mapping else 1
        cols_summary = [f"{c.get('source_column_name')} → {c.get('database_column')}" for c in col_mappings if c.get("source_column_name") and c.get("database_column")]

        history_item = ProcessingHistory(
            document_id=doc_id,
            file_name=file_name,
            division=div_name,
            stocklist_code=stk_code,
            mapping_version=version_used,
            processed_date=datetime.utcnow(),
            matched_count=matched_cnt,
            mismatched_count=mismatched_cnt,
            rows_not_found=not_found_cnt,
            match_percentage=round(match_pct, 2),
            status="Completed",
            columns_mapped=json.dumps(cols_summary),
            summary_text=f"Auto-mapped using template '{mapping.mapping_name if mapping else ''}' (v{version_used}). {matched_cnt} matched, {mismatched_cnt} mismatched, {not_found_cnt} not found."
        )
        db.add(history_item)
        db.commit()

        execution_summary = {
            "status": "Completed",
            "auto_applied": True,
            "mapping_version": version_used,
            "mapping_name": mapping.mapping_name if mapping else "",
            "mapping_key": mapping.mapping_key if mapping else "",
            "columns_mapped": cols_summary,
            "rows_matched": matched_cnt,
            "rows_mismatched": mismatched_cnt,
            "rows_not_found": not_found_cnt,
            "match_percentage": round(match_pct, 2),
            "summary_text": f"Auto-mapped using template '{mapping.mapping_name if mapping else ''}' (v{version_used}). {matched_cnt} matched, {mismatched_cnt} mismatched, {not_found_cnt} not found."
        }

        return {
            "status": "Completed",
            "auto_applied": True,
            "match_percentage": match_pct,
            "summary": summary,
            "execution_summary": execution_summary,
            "comparisons": comparisons,
            "mapping": _mapping_to_response(mapping)
        }
    except HTTPException as http_err:
        logger.warning(f"Auto pipeline compare skipped for {file_name}: {http_err.detail}")
        db_data.status = "Mapping Required"
        db.commit()
        return {
            "status": "Mapping Required",
            "auto_applied": False,
            "match_percentage": None,
            "message": http_err.detail,
        }
    except Exception as e:
        logger.error(f"Error executing auto pipeline compare for {file_name}: {e}", exc_info=True)
        db_data.status = "Failed"
        db.commit()
        return {"status": "Failed", "auto_applied": False, "match_percentage": None}


@router.post("/store-column-mapping/compare")
async def compare_store_mapping(request: StoreMappingCompareRequest, db: Session = Depends(get_db)):
    try:
        res = compare_store_mapping_logic(db, request)
        return StoreMappingCompareResponse(
            success=True,
            summary=res["summary"],
            comparisons=res["comparisons"]
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in compare_store_mapping endpoint: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/store-column-mapping/apply")
async def apply_store_mapping(request: StoreMappingApplyRequest, db: Session = Depends(get_db)):
    try:
        # Save mapping
        mapping = db.query(StoreColumnMapping).filter(
            StoreColumnMapping.stocklist_code == request.stocklist_code
        ).first()
        
        if mapping:
            mapping.extracted_column = request.extracted_column
            mapping.db_column = request.db_column
        else:
            mapping = StoreColumnMapping(
                stocklist_code=request.stocklist_code,
                extracted_column=request.extracted_column,
                db_column=request.db_column
            )
            db.add(mapping)
        db.commit()
        
        # Apply edits
        inspector = inspect(db.get_bind())
        db_tables = inspector.get_table_names()
        target_table = None
        for t in ["secondary_sales", "april_secondarysales_extract", "stocklist_data"]:
            if t in db_tables:
                target_table = t
                break
                
        if not target_table:
            raise HTTPException(status_code=500, detail="Database table not found to apply edits")
            
        applied_count = 0
        if request.edits:
            for edit in request.edits:
                # If we have db_record_id, use it, else use stocklist_code and original value
                if edit.db_record_id:
                    # Update only the specific record using its primary key (id)
                    sql = text(f"UPDATE `{target_table}` SET `{request.db_column}` = :new_val WHERE id = :id")
                    db.execute(sql, {"new_val": edit.new_extracted_value, "id": edit.db_record_id})
                else:
                    # This case should ideally not be reached if frontend is sending db_record_id for edits
                    # Or, handle it as an error as per the requirement
                    logger.error(f"Attempted to apply edit without db_record_id for stocklist_code: {request.stocklist_code}")
                    raise HTTPException(status_code=400, detail="Cannot apply edit: Missing database record ID.")
                applied_count += 1
            db.commit()
            
        return {
            "success": True,
            "message": f"Saved mapping and applied {applied_count} edits."
        }
    except Exception as e:
        logger.error(f"Error applying store mapping: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ───────────────────────────────────────────────────────────────────────────
# Normalization  (STEP 4 / 5 — new endpoint, does NOT replace scan-external)
# ───────────────────────────────────────────────────────────────────────────

from ..services.normalization_service import normalize_document as _normalize_document
from ..utils.database import DocumentMapping


class NormalizeDocumentRequest(BaseModel):
    filename: str = Field(..., description="Filename whose extracted_text should be normalized")


@router.post("/normalize-document")
async def normalize_document_endpoint(
    request: NormalizeDocumentRequest,
    db: Session = Depends(get_db),
):
    """
    Normalize the raw extracted data for a previously scanned file.
    Returns NormalizedDocument structure with stable col_N / row_N IDs.
    The original extracted_text in the DB is NOT modified.
    """
    try:
        db_extracted = db.query(ExtractedData).filter(
            ExtractedData.file_name == request.filename
        ).first()

        if not db_extracted or not db_extracted.extracted_text:
            raise HTTPException(
                status_code=404,
                detail=f"No extracted data found for file: {request.filename}"
            )

        try:
            raw_json = json.loads(db_extracted.extracted_text)
        except json.JSONDecodeError:
            raise HTTPException(status_code=422, detail="Stored extracted data is not valid JSON")

        normalized = _normalize_document(
            raw_extraction=raw_json,
            document_id=db_extracted.id,
            file_name=db_extracted.file_name,
        )

        return {"success": True, "normalized": normalized}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error normalizing document {request.filename}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to normalize document data")


# ───────────────────────────────────────────────────────────────────────────
# Document Mappings  — CRUD  (STEP 7)
# ───────────────────────────────────────────────────────────────────────────

from ..schemas.document_mapping import (
    DocumentMappingCreateRequest,
    DocumentMappingUpdateRequest,
    DocumentMappingResponse,
    ColumnMappingEntrySchema,
    ExplicitRowMappingSchema,
    KeyCorrectionSchema,
)


def _mapping_to_response(mapping: DocumentMapping) -> dict:
    """Serialize a DocumentMapping ORM object to a response dict."""
    try:
        config = json.loads(mapping.mapping_config) if mapping.mapping_config else {}
    except Exception:
        config = {}

    columns_raw = config.get("columns", [])
    columns = [ColumnMappingEntrySchema(**c).dict() for c in columns_raw]
    row_mappings_raw = config.get("explicit_row_mappings", [])
    row_mappings = [ExplicitRowMappingSchema(**r).dict() for r in row_mappings_raw]
    key_corrections_raw = config.get("key_corrections", [])
    key_corrections = [KeyCorrectionSchema(**k).dict() for k in key_corrections_raw]

    return {
        "id": mapping.id,
        "mapping_name": mapping.mapping_name,
        "mapping_key": mapping.mapping_key,
        "document_type": mapping.document_type,
        "document_pattern": mapping.document_pattern,
        "fingerprint": mapping.fingerprint,
        "source_table_identifier": mapping.source_table_identifier,
        "row_key_source": mapping.row_key_source,
        "row_key_database": mapping.row_key_database,
        "columns": columns,
        "explicit_row_mappings": row_mappings,
        "key_corrections": key_corrections,
        "status": mapping.status,
        "version": mapping.version,
        "created_at": mapping.created_at.isoformat() if mapping.created_at else None,
        "updated_at": mapping.updated_at.isoformat() if mapping.updated_at else None,
    }


@router.get("/document-mappings")
async def list_document_mappings(
    document_type: Optional[str] = None,
    fingerprint: Optional[str] = None,
    status: Optional[str] = "active",
    db: Session = Depends(get_db),
):
    """
    List all document mappings.
    Filter by document_type, fingerprint, or status.
    """
    try:
        query = db.query(DocumentMapping)
        if status:
            query = query.filter(DocumentMapping.status == status)
        if document_type:
            query = query.filter(DocumentMapping.document_type == document_type)
        if fingerprint:
            query = query.filter(DocumentMapping.fingerprint == fingerprint)
        mappings = query.order_by(DocumentMapping.updated_at.desc()).all()
        return {
            "success": True,
            "count": len(mappings),
            "mappings": [_mapping_to_response(m) for m in mappings],
        }
    except Exception as e:
        logger.error(f"Error listing document mappings: {e}")
        raise HTTPException(status_code=500, detail="Failed to list document mappings")


@router.get("/document-mappings/by-file/{filename}")
async def get_mapping_by_file(
    filename: str,
    division: Optional[str] = None,
    stockist_code: Optional[str] = None,
    document_type: Optional[str] = "sales",
    file_extension: Optional[str] = None,
    columns: Optional[str] = None,
    fingerprint: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Find the best active mapping for a given file or structure based on reusable key:
    DIVISION|STOCKIST_CODE|DOC_TYPE|EXTENSION
    Also verifies header fingerprint matching.
    """
    try:
        from ..utils.filename_parser import build_mapping_key, parse_filename, compute_header_fingerprint
        
        target_key = build_mapping_key(
            file_name=filename,
            division=division,
            stockist_code=stockist_code,
            document_type=document_type,
            file_extension=file_extension
        )
        
        parsed = parse_filename(filename)
        stk_code = (stockist_code or parsed.get("stockist_code") or "").strip().upper()
        ext = (file_extension or (Path(filename).suffix if '.' in filename else '')).strip().lower().lstrip('.')

        # Compute current file fingerprint if columns parameter is provided or lookup from ExtractedData
        current_fingerprint = fingerprint
        if not current_fingerprint and columns:
            if columns.startswith("[") and columns.endswith("]"):
                try:
                    col_list = json.loads(columns)
                except Exception:
                    col_list = [c.strip() for c in columns.split(",") if c.strip()]
            elif "," in columns:
                col_list = [c.strip() for c in columns.split(",") if c.strip()]
            elif "|" in columns:
                col_list = [c.strip() for c in columns.split("|") if c.strip()]
            else:
                col_list = [columns.strip()]
            current_fingerprint = compute_header_fingerprint(col_list)

        if not current_fingerprint and filename:
            db_extracted = db.query(ExtractedData).filter(ExtractedData.file_name == filename).first()
            if db_extracted and db_extracted.extracted_text:
                try:
                    parsed_json = json.loads(db_extracted.extracted_text)
                    extracted_cols = parsed_json.get("tables", [{}])[0].get("columns", [])
                    if extracted_cols:
                        current_fingerprint = compute_header_fingerprint(extracted_cols)
                except Exception:
                    pass

        # 1. Primary match: exact reusable mapping_key match
        mapping = db.query(DocumentMapping).filter(
            DocumentMapping.mapping_key == target_key,
            DocumentMapping.status == "active",
        ).order_by(DocumentMapping.updated_at.desc()).first()

        # 2. Match by stockist_code and file extension in mapping_key
        if not mapping and stk_code and ext:
            mapping = db.query(DocumentMapping).filter(
                (DocumentMapping.mapping_key.like(f"%|{stk_code}|%|{ext}")) |
                (DocumentMapping.document_pattern.like(f"%{stk_code}%")),
                DocumentMapping.status == "active",
            ).order_by(DocumentMapping.updated_at.desc()).first()

        # 3. Match by stockist_code only
        if not mapping and stk_code:
            mapping = db.query(DocumentMapping).filter(
                (DocumentMapping.mapping_key.like(f"%|{stk_code}|%")) |
                (DocumentMapping.document_pattern.like(f"%{stk_code}%")) |
                (DocumentMapping.mapping_name.like(f"%{stk_code}%")),
                DocumentMapping.status == "active",
            ).order_by(DocumentMapping.updated_at.desc()).first()

        # 4. Fallback: exact filename pattern match
        if not mapping:
            mapping = db.query(DocumentMapping).filter(
                DocumentMapping.document_pattern == filename,
                DocumentMapping.status == "active",
            ).order_by(DocumentMapping.updated_at.desc()).first()

        if not mapping:
            return {
                "success": True,
                "mapping": None,
                "mapping_key": target_key,
                "fingerprint_match": True,
                "current_fingerprint": current_fingerprint,
                "saved_fingerprint": None,
                "message": f"No saved mapping found for key: {target_key}"
            }

        saved_fingerprint = mapping.fingerprint
        if not saved_fingerprint and mapping.mapping_config:
            try:
                config = json.loads(mapping.mapping_config)
                tpl_cols = [c.get("source_column_name") for c in config.get("columns", []) if c.get("source_column_name")]
                if tpl_cols:
                    saved_fingerprint = compute_header_fingerprint(tpl_cols)
            except Exception:
                pass

        fingerprint_match = True
        if saved_fingerprint and current_fingerprint:
            fingerprint_match = (saved_fingerprint.strip().lower() == current_fingerprint.strip().lower())

        return {
            "success": True,
            "mapping_key": target_key,
            "mapping": _mapping_to_response(mapping),
            "fingerprint_match": fingerprint_match,
            "current_fingerprint": current_fingerprint,
            "saved_fingerprint": saved_fingerprint,
        }

    except Exception as e:
        logger.error(f"Error fetching mapping for file {filename}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch document mapping")


@router.get("/document-mappings/{mapping_id}")
async def get_document_mapping(mapping_id: int, db: Session = Depends(get_db)):
    """Get a single document mapping by ID."""
    try:
        mapping = db.query(DocumentMapping).filter(DocumentMapping.id == mapping_id).first()
        if not mapping:
            raise HTTPException(status_code=404, detail=f"Mapping {mapping_id} not found")
        return {"success": True, "mapping": _mapping_to_response(mapping)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching document mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch document mapping")


def _validate_mapping_request(
    row_matching,
    columns,
    normalized_columns: Optional[List[str]] = None,
) -> List[str]:
    """
    Validate mapping request data.
    Returns a list of validation error strings (empty = valid).
    """
    errors = []

    if not row_matching or not row_matching.source_key:
        errors.append("Row key source column is required")
    if not row_matching or not row_matching.database_key:
        errors.append("Row key database column is required")

    if not columns:
        errors.append("At least one column mapping is required")
        return errors

    seen_db_columns = {}
    for i, col in enumerate(columns):
        if not col.source_column_name:
            errors.append(f"Mapping row {i + 1}: source column name is required")
        if not col.database_column:
            errors.append(f"Mapping row {i + 1}: database column is required for '{col.source_column_name}'")
        # Check for duplicate DB columns
        if col.database_column:
            if col.database_column in seen_db_columns:
                errors.append(
                    f"Database column '{col.database_column}' is mapped more than once "
                    f"(rows {seen_db_columns[col.database_column] + 1} and {i + 1})"
                )
            else:
                seen_db_columns[col.database_column] = i

    return errors


@router.post("/document-mappings")
async def save_document_mapping(
    request: DocumentMappingCreateRequest,
    db: Session = Depends(get_db),
):
    """
    Save a new reusable document mapping template keyed by DIVISION|STOCKIST_CODE|DOC_TYPE|EXTENSION.
    Future files with the same structure will find and reuse this exact mapping.
    """
    try:
        errors = _validate_mapping_request(request.row_matching, request.columns)
        if errors:
            raise HTTPException(
                status_code=422,
                detail={"success": False, "validation_errors": errors},
            )

        from ..utils.filename_parser import build_mapping_key, parse_filename, compute_header_fingerprint
        
        target_key = request.mapping_key or build_mapping_key(
            file_name=request.file_name or "",
            division=request.division,
            stockist_code=request.stockist_code,
            document_type=request.document_type,
            file_extension=request.file_extension
        )

        # Compute header fingerprint if not passed explicitly
        source_col_names = [c.source_column_name for c in request.columns if c.source_column_name]
        calculated_fp = compute_header_fingerprint(source_col_names) if source_col_names else None
        fingerprint_val = request.fingerprint or calculated_fp

        parsed = parse_filename(request.file_name or "")
        stk_code = request.stockist_code or parsed.get("stockist_code") or ""
        file_pattern = request.document_pattern or target_key

        # Check if an active mapping template already exists for this mapping_key or mapping_name
        existing = None
        if target_key:
            existing = db.query(DocumentMapping).filter(
                DocumentMapping.mapping_key == target_key,
                DocumentMapping.status == "active",
            ).first()

        if not existing and request.mapping_name:
            existing = db.query(DocumentMapping).filter(
                DocumentMapping.mapping_name == request.mapping_name,
                DocumentMapping.status == "active",
            ).first()

        if not existing and stk_code:
            existing = db.query(DocumentMapping).filter(
                DocumentMapping.document_pattern == stk_code,
                DocumentMapping.status == "active",
            ).first()

        mapping_config = json.dumps({
            "columns": [c.dict() for c in request.columns],
            "row_matching": request.row_matching.dict(),
            "explicit_row_mappings": [r.dict() for r in request.explicit_row_mappings],
            "key_corrections": [k.dict() for k in request.key_corrections],
        })

        if existing:
            # Update in place — increment version
            existing.mapping_name = request.mapping_name or existing.mapping_name
            existing.mapping_key = target_key
            existing.document_type = request.document_type or existing.document_type
            existing.document_pattern = file_pattern
            existing.fingerprint = fingerprint_val or existing.fingerprint
            existing.source_table_identifier = request.source_table_identifier or existing.source_table_identifier
            existing.row_key_source = request.row_matching.source_key
            existing.row_key_database = request.row_matching.database_key
            existing.mapping_config = mapping_config
            existing.version = (existing.version or 1) + 1
            existing.updated_at = datetime.utcnow()
            db.commit()
            db.refresh(existing)
            return {
                "success": True,
                "message": f"Template updated successfully (v{existing.version}) for key '{target_key}'",
                "mapping_key": target_key,
                "mapping": _mapping_to_response(existing),
            }

        # Create new template with reusable mapping_key
        new_mapping = DocumentMapping(
            mapping_name=request.mapping_name,
            mapping_key=target_key,
            document_type=request.document_type,
            document_pattern=file_pattern,
            fingerprint=fingerprint_val,
            source_table_identifier=request.source_table_identifier,
            row_key_source=request.row_matching.source_key,
            row_key_database=request.row_matching.database_key,
            mapping_config=mapping_config,
            status="active",
            version=1,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(new_mapping)
        db.commit()
        db.refresh(new_mapping)

        return {
            "success": True,
            "message": f"Template saved successfully with reusable key '{target_key}'",
            "mapping_key": target_key,
            "mapping": _mapping_to_response(new_mapping),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error saving document mapping template: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to save document mapping")


@router.put("/document-mappings/{mapping_id}")
async def update_document_mapping(
    mapping_id: int,
    request: DocumentMappingUpdateRequest,
    db: Session = Depends(get_db),
):
    """Update an existing document mapping."""
    try:
        mapping = db.query(DocumentMapping).filter(DocumentMapping.id == mapping_id).first()
        if not mapping:
            raise HTTPException(status_code=404, detail=f"Mapping {mapping_id} not found")

        if request.row_matching is not None or request.columns is not None:
            row_matching = request.row_matching or type("obj", (), {
                "source_key": mapping.row_key_source,
                "database_key": mapping.row_key_database,
            })()
            columns = request.columns or []
            errors = _validate_mapping_request(row_matching, columns)
            if errors:
                raise HTTPException(
                    status_code=422,
                    detail={"success": False, "validation_errors": errors},
                )

        if request.mapping_name is not None:
            mapping.mapping_name = request.mapping_name
        if request.document_type is not None:
            mapping.document_type = request.document_type
        if request.document_pattern is not None:
            mapping.document_pattern = request.document_pattern
        if request.fingerprint is not None:
            mapping.fingerprint = request.fingerprint
        if request.source_table_identifier is not None:
            mapping.source_table_identifier = request.source_table_identifier
        if request.status is not None:
            mapping.status = request.status
        if request.row_matching is not None:
            mapping.row_key_source = request.row_matching.source_key
            mapping.row_key_database = request.row_matching.database_key

        if request.columns is not None or request.row_matching is not None or request.key_corrections is not None:
            try:
                existing_config = json.loads(mapping.mapping_config) if mapping.mapping_config else {}
            except Exception:
                existing_config = {}

            new_columns = [c.dict() for c in request.columns] if request.columns is not None else existing_config.get("columns", [])
            new_row_matching = request.row_matching.dict() if request.row_matching else existing_config.get("row_matching", {})
            new_explicit_row_mappings = [r.dict() for r in request.explicit_row_mappings] if request.explicit_row_mappings is not None else existing_config.get("explicit_row_mappings", [])
            new_key_corrections = [k.dict() for k in request.key_corrections] if request.key_corrections is not None else existing_config.get("key_corrections", [])
            mapping.mapping_config = json.dumps({"columns": new_columns, "row_matching": new_row_matching, "explicit_row_mappings": new_explicit_row_mappings, "key_corrections": new_key_corrections})

        mapping.version = (mapping.version or 1) + 1
        mapping.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(mapping)

        return {
            "success": True,
            "message": f"Mapping updated successfully (v{mapping.version})",
            "mapping": _mapping_to_response(mapping),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating document mapping {mapping_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update document mapping")


@router.delete("/document-mappings/{mapping_id}")
async def deactivate_document_mapping(mapping_id: int, db: Session = Depends(get_db)):
    """
    Soft-delete (deactivate) a document mapping.
    The record is kept in the database for audit purposes.
    """
    try:
        mapping = db.query(DocumentMapping).filter(DocumentMapping.id == mapping_id).first()
        if not mapping:
            raise HTTPException(status_code=404, detail=f"Mapping {mapping_id} not found")

        mapping.status = "inactive"
        mapping.updated_at = datetime.utcnow()
        db.commit()

        return {"success": True, "message": f"Mapping {mapping_id} deactivated"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deactivating document mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to deactivate document mapping")


# ───────────────────────────────────────────────────────────────────────────
# Reconciled Data
# ───────────────────────────────────────────────────────────────────────────


class MatchPercentagesRequest(BaseModel):
    file_names: List[str] = Field(..., description="List of filenames to look up")


@router.post("/match-percentages")
async def get_match_percentages(
    request: MatchPercentagesRequest,
    db: Session = Depends(get_db),
):
    """
    Return the reconciliation match percentage for each requested file.
    Useful for the Dashboard to refresh percentages in bulk without
    re-fetching the full external file listing.
    """
    result: Dict[str, Optional[float]] = {}
    try:
        for fname in request.file_names:
            recs = db.query(ReconciledData).filter(
                ReconciledData.file_name == fname
            ).all()
            if recs:
                total = len(recs)
                matched = sum(1 for r in recs if r.status and r.status.upper() == "MATCHED")
                result[fname] = round(matched / total * 100, 1) if total > 0 else None
            else:
                result[fname] = None
        return {"success": True, "percentages": result}
    except Exception as e:
        logger.error(f"Error computing match percentages: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to compute match percentages")

@router.post("/reconciled-data")
async def save_reconciled_data(
    request: ReconciledDataRequestSchema,
    db: Session = Depends(get_db),
):
    """
    Save reconciled/mapped data records to the reconciled_data table.
    Replaces any existing records for the same document_id (or file_name).
    Returns match_percentage alongside the saved count.
    """
    try:
        if not request.records:
            raise HTTPException(status_code=400, detail="No records provided")

        doc_id = request.document_id or (request.records[0].document_id if hasattr(request.records[0], 'document_id') else None)
        file_name = request.records[0].file_name

        # Delete existing records for this document_id or file so re-saves are idempotent
        if doc_id:
            db.query(ReconciledData).filter(ReconciledData.document_id == doc_id).delete()
        else:
            db.query(ReconciledData).filter(ReconciledData.file_name == file_name).delete()

        rows = [
            ReconciledData(
                document_id=doc_id or getattr(r, 'document_id', None),
                file_name=r.file_name,
                division=r.division,
                stocklist_code=r.stocklist_code,
                product_name=r.product_name,
                extracted_value=r.extracted_value,
                database_value=r.database_value,
                status=r.status,
            )
            for r in request.records
        ]
        db.add_all(rows)
        db.commit()

        # Compute match_percentage from the just-saved rows
        total = len(rows)
        matched = sum(1 for r in rows if r.status and r.status.upper() == "MATCHED")
        match_percentage = round(matched / total * 100, 1) if total > 0 else None

        return {
            "success": True,
            "message": f"Saved {len(rows)} reconciled record(s) for '{file_name}'",
            "document_id": doc_id,
            "count": len(rows),
            "match_percentage": match_percentage,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error saving reconciled data: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to save reconciled data")


@router.get("/reconciled-data/{filename}")
async def get_reconciled_data(filename: str, db: Session = Depends(get_db)):
    """
    Retrieve previously saved reconciled data for a given document_id or filename.
    """
    try:
        rows = (
            db.query(ReconciledData)
            .filter(ReconciledData.document_id == filename)
            .order_by(ReconciledData.id)
            .all()
        )
        if not rows:
            rows = (
                db.query(ReconciledData)
                .filter(ReconciledData.file_name == filename)
                .order_by(ReconciledData.id)
                .all()
            )
        return {
            "success": True,
            "file_name": rows[0].file_name if rows else filename,
            "document_id": rows[0].document_id if rows else filename,
            "count": len(rows),
            "records": [
                {
                    "id": r.id,
                    "document_id": r.document_id,
                    "file_name": r.file_name,
                    "division": r.division,
                    "stocklist_code": r.stocklist_code,
                    "product_name": r.product_name,
                    "extracted_value": r.extracted_value,
                    "database_value": r.database_value,
                    "status": r.status,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }
    except Exception as e:
        logger.error(f"Error fetching reconciled data for {filename}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch reconciled data")


@router.get("/processing-history")
async def get_processing_history(db: Session = Depends(get_db)):
    """
    Returns processing history showing each uploaded file instance with:
    document_id, file_name, division, stockist_code, mapping_version, processed_date,
    matched_count, mismatched_count, rows_not_found, match_percentage, status, summary.
    """
    try:
        history_records = db.query(ProcessingHistory).order_by(ProcessingHistory.processed_date.desc()).all()
        
        # If no explicit ProcessingHistory records exist yet, construct on-the-fly history from ExtractedData
        if not history_records:
            extracted_files = db.query(ExtractedData).order_by(ExtractedData.id.desc()).all()
            history = []
            for ext in extracted_files:
                doc_id = ext.document_id
                f_name = ext.file_name
                recon = db.query(ReconciledData).filter(
                    (ReconciledData.document_id == doc_id) if doc_id else (ReconciledData.file_name == f_name)
                ).all()
                
                matched = sum(1 for r in recon if r.status and r.status.upper() == "MATCHED")
                mismatched = sum(1 for r in recon if r.status and r.status.upper() == "MISMATCHED")
                total = matched + mismatched
                pct = round((matched / total * 100), 2) if total > 0 else 0.0
                
                history.append({
                    "id": ext.id,
                    "document_id": doc_id or "N/A",
                    "file_name": f_name,
                    "division": ext.division or "N/A",
                    "stocklist_code": ext.stocklist_code or "N/A",
                    "mapping_version": 1,
                    "processed_date": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                    "matched_count": matched,
                    "mismatched_count": mismatched,
                    "rows_not_found": 0,
                    "match_percentage": pct,
                    "status": ext.status or "Completed",
                    "columns_mapped": [],
                    "summary_text": f"Processed {f_name}. {matched} matched, {mismatched} mismatched."
                })
            return {"success": True, "history": history}

        history = []
        for r in history_records:
            cols = []
            if r.columns_mapped:
                try:
                    cols = json.loads(r.columns_mapped)
                except Exception:
                    cols = [r.columns_mapped]
            history.append({
                "id": r.id,
                "document_id": r.document_id or "N/A",
                "file_name": r.file_name,
                "division": r.division or "N/A",
                "stocklist_code": r.stocklist_code or "N/A",
                "mapping_version": r.mapping_version,
                "processed_date": r.processed_date.strftime("%Y-%m-%d %H:%M:%S") if r.processed_date else "",
                "matched_count": r.matched_count,
                "mismatched_count": r.mismatched_count,
                "rows_not_found": r.rows_not_found,
                "match_percentage": round(r.match_percentage, 2),
                "status": r.status,
                "columns_mapped": cols,
                "summary_text": r.summary_text or ""
            })
        return {"success": True, "history": history}
    except Exception as e:
        logger.error(f"Error fetching processing history: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to fetch processing history")
