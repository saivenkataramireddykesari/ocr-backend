import asyncio
import re
import time
import urllib.parse
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from calendar import monthrange

import requests
from bs4 import BeautifulSoup
from fastapi import HTTPException
from httpx import HTTPStatusError

from ..utils.config import get_settings
from ..utils.logger import get_logger
from ..utils.logger_helper import LoggableError, log_step, setup_logger_helper, time_and_log

logger = get_logger()
setup_logger_helper(logger)

MONTH_ABBREVIATIONS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12
}

# Supported file extensions for scraping
SUPPORTED_EXTENSIONS = {
    '.pdf', '.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tiff', '.tif',
    '.xls', '.xlsx', '.csv', '.pptx', '.docx', '.txt'
}

class ExternalFileScraper:
    """
    Manages scraping external file lists, caching, and concurrency.
    """
    _instance: Optional['ExternalFileScraper'] = None
    _lock: asyncio.Lock = asyncio.Lock()
    _cache: Dict[str, Dict] = {}
    CACHE_EXPIRATION_SECONDS: int = 300  # 5 minutes
    SCRAPER_TIMEOUT_SECONDS: int = 900  # Backend timeout (increased from 300s to 900s)

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ExternalFileScraper, cls).__new__(cls)
        return cls._instance

    @time_and_log
    async def fetch_external_files(
        self,
        start_date_str: Optional[str] = None,
        end_date_str: Optional[str] = None,
        month_str: Optional[str] = None,
        year_str: Optional[str] = None,
        search_text: Optional[str] = None
    ) -> List[Dict]:
        """
        Scrapes list of files from the external secondary sales folder with caching and concurrency control.
        """
        logger.info(f"fetch_external_files called with year={year_str}, month={month_str}, start={start_date_str}, end={end_date_str}, search={search_text}")
        
        # Determine filter parameters and construct base cache key (for scraping the remote server)
        base_cache_key_parts = []
        
        # Store filter date objects as instance variables for access in _perform_scraping_sync
        self.filter_start_date_obj = None
        self.filter_end_date_obj = None

        if year_str and year_str != 'all':
            base_cache_key_parts.append(f"year_{year_str}")
            try:
                filter_year_int = int(year_str)
            except ValueError:
                filter_year_int = None # Should not happen with dropdown
        else:
            filter_year_int = None

        if month_str and month_str != 'all':
            base_cache_key_parts.append(f"month_{month_str}")
            if filter_year_int:
                try:
                    month_num = int(month_str)
                    self.filter_start_date_obj = date(filter_year_int, month_num, 1)
                    _, last_day = monthrange(filter_year_int, month_num)
                    self.filter_end_date_obj = date(filter_year_int, month_num, last_day)
                except ValueError:
                    pass
        
        if start_date_str and end_date_str:
            base_cache_key_parts.append(f"start_{start_date_str}")
            base_cache_key_parts.append(f"end_{end_date_str}")
            try:
                self.filter_start_date_obj = datetime.fromisoformat(start_date_str).date()
                self.filter_end_date_obj = datetime.fromisoformat(end_date_str).date()
            except ValueError:
                pass
        
        base_cache_key = "_".join(base_cache_key_parts) if base_cache_key_parts else "all_files"

        # Construct the full cache key (for final filtered results, including search)
        full_cache_key_parts = list(base_cache_key_parts) # Start with base date filters
        if search_text:
            full_cache_key_parts.append(f"search_{search_text.lower()}") # Normalize search text for cache key
        full_cache_key = "_".join(full_cache_key_parts) if full_cache_key_parts else "all_files"

        logger.info(f"Scraper request - Base Cache Key (for remote scrape): {base_cache_key}, Full Cache Key (for final result): {full_cache_key}")
        logger.info(f"Filter values - Start Date: {self.filter_start_date_obj}, End Date: {self.filter_end_date_obj}, Search Text: {search_text}")

        now = time.time()

        # 1. Try to retrieve from the full cache key first for immediate response
        with log_step(f"Checking full cache for {full_cache_key}") as full_cache_log:
            if full_cache_key in self._cache and (now - self._cache[full_cache_key]["timestamp"]) < self.CACHE_EXPIRATION_SECONDS:
                files = self._cache[full_cache_key]["files"]
                logger.info(f"Cache hit for full key: {full_cache_key}. Returning {len(files)} files. (Took {full_cache_log.duration:.2f}s)")
                return files
            logger.info(f"Cache miss for full key: {full_cache_key}. (Took {full_cache_log.duration:.2f}s)")
        
        scraped_files_for_date_range = []

        # 2. Acquire lock to perform scraping or retrieve from base cache
        async with self._lock:
            # Double-check base cache after acquiring lock (another request might have populated it while waiting)
            now_after_lock = time.time()
            with log_step(f"Double-checking base cache for {base_cache_key} after acquiring lock") as base_cache_log:
                if base_cache_key in self._cache and (now_after_lock - self._cache[base_cache_key]["timestamp"]) < self.CACHE_EXPIRATION_SECONDS:
                    scraped_files_for_date_range = self._cache[base_cache_key]["files"]
                    logger.info(f"Base cache hit after lock for key: {base_cache_key}. Found {len(scraped_files_for_date_range)} files. (Took {base_cache_log.duration:.2f}s)")
                else:
                    logger.info(f"Base cache miss after lock for key: {base_cache_key}. Starting actual remote scrape for date range. (Took {base_cache_log.duration:.2f}s)")
                    try:
                        loop = asyncio.get_event_loop()
                        
                        # Execute the synchronous scraping in a thread pool
                        scraped_files_with_all_dates = await asyncio.wait_for(
                            loop.run_in_executor(
                                None, 
                                self._perform_scraping_sync
                            ),
                            timeout=self.SCRAPER_TIMEOUT_SECONDS
                        )
                        logger.info(f"Total files scraped from remote (before date filter): {len(scraped_files_with_all_dates)}.")

                        # Apply date filters here, after scraping all files
                        files_after_date_filter = []
                        for file_item in scraped_files_with_all_dates:
                            upload_date = file_item.get("upload_date_obj") # Access the stored date object
                            
                            if upload_date:
                                if self.filter_start_date_obj and upload_date < self.filter_start_date_obj:
                                    logger.debug(f"Skipping file {file_item['name']} (Upload Date: {upload_date}) older than start_date ({self.filter_start_date_obj}).")
                                    continue
                                if self.filter_end_date_obj and upload_date > self.filter_end_date_obj:
                                    logger.debug(f"Skipping file {file_item['name']} (Upload Date: {upload_date}) newer than end_date ({self.filter_end_date_obj}).")
                                    continue
                            elif self.filter_start_date_obj or self.filter_end_date_obj: # If date filter is active but no upload date found
                                logger.debug(f"Skipping file {file_item['name']} as no valid upload date could be extracted for date filtering and date filter is active.")
                                continue
                            
                            files_after_date_filter.append(file_item)

                        scraped_files_for_date_range = files_after_date_filter
                        logger.info(f"Number of files after applying date filters: {len(scraped_files_for_date_range)}.")

                        self._cache[base_cache_key] = {
                            "timestamp": now_after_lock,
                            "files": scraped_files_for_date_range
                        }
                        logger.info(f"Scrape for base key {base_cache_key} completed and cached. Scraped {len(scraped_files_for_date_range)} files.")

                    except asyncio.TimeoutError:
                        logger.error(f"Scraping timed out after {self.SCRAPER_TIMEOUT_SECONDS} seconds for base key: {base_cache_key}")
                        raise HTTPException(
                            status_code=504,
                            detail={
                                "success": False,
                                "error": "Scraping timed out",
                                "failed_step": "Fetching external files"
                            }
                        )
                    except LoggableError as e:
                        logger.error(f"Scraper failed with LoggableError for base key {base_cache_key}: {e.failed_step} - {e.original_exception}")
                        raise HTTPException(
                            status_code=500,
                            detail={
                                "success": False,
                                "error": str(e.original_exception),
                                "failed_step": e.failed_step
                            }
                        )
                    except Exception as e:
                        logger.error(f"An unexpected error occurred during scraping for base key {base_cache_key}: {e}", exc_info=True)
                        raise HTTPException(
                            status_code=500,
                            detail={
                                "success": False,
                                "error": "Failed to fetch file index from remote",
                                "failed_step": "General scraping process"
                            }
                        )
            
            # 3. Apply search filter in-memory after obtaining date-filtered files
            logger.info(f"Applying search filter '{search_text}' to {len(scraped_files_for_date_range)} files (from base cache/fresh scrape).")
            final_filtered_files = self._apply_search_filter(scraped_files_for_date_range, search_text)
            logger.info(f"Number of files after applying search filter: {len(final_filtered_files)}.")

            # 4. Store the fully filtered results in cache
            self._cache[full_cache_key] = {
                "timestamp": now_after_lock,
                "files": final_filtered_files
            }
            logger.info(f"Full filter completed and cached for key: {full_cache_key}. Returning {len(final_filtered_files)} files.")
            return final_filtered_files

    def _apply_search_filter(self, files: List[Dict], search_text: Optional[str]) -> List[Dict]:
        """Applies search filter to a list of files in-memory."""
        if not search_text:
            return files
        
        query = search_text.strip().lower()
        query_clean = query.replace("-", "").replace("_", "").replace(" ", "")
        filtered = []
        for file_item in files:
            fname = file_item["name"].lower()
            fname_clean = fname.replace("-", "").replace("_", "").replace(" ", "")
            stocklist_code_val = file_item.get("stocklist_code")
            stocklist_code_lower = stocklist_code_val.lower() if stocklist_code_val else None
            
            logger.info(f"Processing file: {file_item["name"]}")
            logger.info(f"  fname: {repr(fname)}, len(fname)={len(fname)}")
            logger.info(f"  fname_clean: {repr(fname_clean)}, len(fname_clean)={len(fname_clean)}")
            logger.info(f"  query: {repr(query)}, len(query)={len(query)}")
            logger.info(f"  query_clean: {repr(query_clean)}, len(query_clean)={len(query_clean)}")
            logger.info(f"  stocklist_code_lower: {repr(stocklist_code_lower)}")
            
            # Evaluate match conditions
            res_query_in_fname = query in fname
            res_query_clean_in_fname_clean = query_clean in fname_clean
            res_query_in_stocklist = bool(stocklist_code_lower and query in stocklist_code_lower) # Ensure boolean

            logger.info(f"  Result: {repr(query)} in {repr(fname)} -> {res_query_in_fname}")
            logger.info(f"  Result: {repr(query_clean)} in {repr(fname_clean)} -> {res_query_clean_in_fname_clean}")
            logger.info(f"  Result: {repr(query)} in {repr(stocklist_code_lower)} -> {res_query_in_stocklist}")
            
            match_found = res_query_clean_in_fname_clean or res_query_in_stocklist
            
            if match_found:
                filtered.append(file_item)
                logger.info(f"  Match found for '{query}' in file '{fname}'. Appending to filtered list. len(filtered)={len(filtered)}")
            else:
                logger.info(f"  No match for '{query}' in '{fname}' or stocklist code. len(filtered)={len(filtered)}")
        return filtered


    @time_and_log
    def _perform_scraping_sync(self) -> List[Dict]:
        """
        Synchronous helper to scrape the external file index and extract dates.
        This function runs in a separate thread and does NOT apply date filters;
        date filters are applied in the async fetch_external_files method.
        """
        logger.info(f"_perform_scraping_sync called. Fetching all files from remote.")
        base_url = "https://imacx.in/PulsePharmaLive/modules/SecondarySales/upload/"
        
        files = []

        with log_step("Fetching external file index page") as fetch_log:
            logger.info(f"Outgoing URL: {base_url}")
            try:
                response = requests.get(base_url, timeout=20) # Small timeout for initial request
                response.raise_for_status()
                logger.info(f"Response Status Code: {response.status_code}")
                logger.info(f"Response Body Length: {len(response.content)} bytes")
            except requests.exceptions.Timeout as e:
                raise LoggableError(failed_step="Fetching external file index page", original_exception=e)
            except requests.exceptions.RequestException as e:
                raise LoggableError(failed_step="Fetching external file index page", original_exception=e)
            logger.info(f"Finished fetching external file index page in {fetch_log.duration:.2f} seconds.")

        with log_step("Parsing HTML response with BeautifulSoup") as parse_log:
            soup = BeautifulSoup(response.content, "lxml")
            
            # Find the correct table directly. Assuming it's the first or only table.
            tables = soup.find_all('table')
            if not tables:
                logger.warning("No tables found in the HTML. Skipping file parsing.")
                return []
            
            # Log properties of each table
            for i, table in enumerate(tables):
                table_id = table.get('id', 'N/A')
                table_class = table.get('class', 'N/A')
                row_count = len(table.find_all('tr'))
                logger.info(f"Table {i}: id={table_id}, class={table_class}, rows={row_count}")

            # Assuming the file listing is in the first table based on previous analysis
            file_table = tables[0]
            selected_table_info = f"id={file_table.get('id', 'N/A')}, class={file_table.get('class', 'N/A')}, rows={len(file_table.find_all('tr'))}"
            logger.info(f"Selected table for parsing: {selected_table_info}")
            logger.info(f"Finished parsing HTML in {parse_log.duration:.2f} seconds.")

        with log_step("Iterating through rows and extracting file data") as extract_log:
            rows_processed = 0
            files_extracted = 0
            first_20_filenames = []
            first_20_extracted_upload_dates = []
            first_20_extracted_sales_dates = []

            # Skip the first two rows (table headers and "Parent Directory" link)
            for i, row in enumerate(file_table.find_all('tr')):
                if i < 2:
                    rows_processed += 1
                    continue
                
                rows_processed += 1
                link = row.find('a')
                if not link:
                    continue

                href = link.get("href")
                if not href:
                    continue
                
                # Clean up href to get a proper filename
                decoded_href = urllib.parse.unquote(href)
                ext = Path(decoded_href).suffix.lower()
                
                if ext not in SUPPORTED_EXTENSIONS:
                    continue
                
                filename = Path(decoded_href).name
                
                # Skip special links like parent directory or query parameters
                if href.startswith("/") or href.startswith("?") or "../" in href:
                    continue
                
                # Extract upload date based on priority (timestamp first)
                upload_date = self._extract_upload_date_from_filename(filename)
                
                # Extract sales date (month abbreviation)
                sales_date = self._extract_sales_date_from_filename(filename)

                logger.debug(f"File: {filename}, Detected Upload Date: {upload_date}, Detected Sales Date: {sales_date}")

                # Date filtering is now handled in fetch_external_files after scraping all files
                # So, remove the previous date filtering logic here.
                
                files_extracted += 1
                full_url = base_url + href if not href.startswith("http") else href
                
                is_processed = False # This should probably be determined by checking the database

                files.append({
                    "name": filename,
                    "url": full_url,
                    "date": upload_date.isoformat() if upload_date else None, # This is the upload date for display
                    "sales_date": sales_date.isoformat() if sales_date else None, # New field for sales date
                    "is_processed": is_processed,
                    "upload_date_obj": upload_date # Store the actual date object for later filtering
                })
                
                if len(first_20_filenames) < 20:
                    first_20_filenames.append(filename)
                    first_20_extracted_upload_dates.append(upload_date.isoformat() if upload_date else "N/A")
                    first_20_extracted_sales_dates.append(sales_date.isoformat() if sales_date else "N/A")


            logger.info(f"Processed {rows_processed} rows. Total files extracted from remote (before date filter): {len(files)}.")
            logger.info(f"First 20 filenames: {first_20_filenames}")
            logger.info(f"First 20 extracted upload dates: {first_20_extracted_upload_dates}")
            logger.info(f"First 20 extracted sales dates: {first_20_extracted_sales_dates}")
            logger.info(f"File extraction from HTML completed in {extract_log.duration:.2f} seconds.")

        # Sort files (always sort to ensure consistent order, regardless of source sorting)
        with log_step("Sorting files by upload date (newest first)") as sort_log:
            files.sort(key=lambda x: (x["date"] or "", x["name"]), reverse=True)
            logger.info(f"Sorting completed in {sort_log.duration:.2f} seconds.")
        
        return files

    def _extract_upload_date_from_filename(self, filename: str) -> Optional[date]:
        """
        Extracts an upload date object from a filename using timestamp patterns, in order of priority.
        Priority: YYYY_MM_DD_HH_MM_SS, then YYYY_MM_DD, then YYYYMMDD.
        """
        # 1. Try YYYY_MM_DD_HH_MM_SS pattern (e.g., 2026_06_01_23_30_42)
        date_match = re.search(r'\d{4}_\d{2}_\d{2}_\d{2}_\d{2}_\d{2}', filename)
        if date_match:
            try:
                date_str = date_match.group(0)
                return datetime.strptime(date_str, '%Y_%m_%d_%H_%M_%S').date()
            except ValueError:
                pass

        # 2. Try YYYY_MM_DD pattern
        date_match = re.search(r'\d{4}_\d{2}_\d{2}', filename)
        if date_match:
            try:
                date_parts = date_match.group(0).split('_')
                return date(int(date_parts[0]), int(date_parts[1]), int(date_parts[2]))
            except ValueError:
                pass
        
        # 3. Try YYYYMMDD pattern
        date_match = re.search(r'\d{8}', filename)
        if date_match:
            try:
                date_str = date_match.group(0)
                return date(int(date_str[0:4]), int(date_str[4:6]), int(date_str[6:8]))
            except ValueError:
                pass
        
        logger.debug(f"No upload date timestamp found in filename: {filename}")
        return None

    def _extract_sales_date_from_filename(self, filename: str) -> Optional[date]:
        """
        Extracts a sales date object from a filename using month abbreviation patterns.
        This is typically for the descriptive "sales month" rather than upload timestamp.
        Assumes the current year from the system if year is not explicitly present.
        """
        # Use current year as a fallback for sales date if not explicitly in filename
        current_year = datetime.now().year

        # Try Month Abbreviation Day (e.g., Mar 26, Apr 15). Optionally followed by year.
        month_day_year_match = re.search(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[ ._-]*(\d{1,2})(?:[ ._-]*(\d{4}))?', filename, re.IGNORECASE)
        if month_day_year_match:
            try:
                month_abbr = month_day_year_match.group(1).lower()
                month_num = MONTH_ABBREVIATIONS[month_abbr]
                day = int(month_day_year_match.group(2))
                
                extracted_year = None
                if month_day_year_match.group(3): # Year is explicitly in the filename
                    extracted_year = int(month_day_year_match.group(3))
                
                year_to_use = extracted_year if extracted_year else current_year # Use current_year as fallback

                if 1 <= month_num <= 12 and 1 <= day <= monthrange(year_to_use, month_num)[1]:
                    return date(year_to_use, month_num, day)
            except (ValueError, KeyError):
                pass
        
        logger.debug(f"No sales date (month abbreviation) found in filename: {filename}")
        return None


# Global instance to be used by FastAPI
_external_file_scraper = ExternalFileScraper()

async def get_external_file_scraper() -> ExternalFileScraper:
    return _external_file_scraper
