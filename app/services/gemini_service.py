"""
Google Gemini AI service for document extraction.
Handles all interactions with the Gemini Vision API using the latest google-genai SDK.
"""

import json
import base64
import time
import asyncio
from pathlib import Path
from typing import Optional, Dict, Any, List, Callable, TypeVar, Union
from PIL import Image
import io
import traceback

# Google Generative AI (Gemini) SDK
from google import genai
from google.genai import types

# Google Cloud Vertex AI SDK
import vertexai
from vertexai.preview.generative_models import GenerativeModel, Part, Image as VertexImage
from google.oauth2 import service_account

from ..utils.config import get_settings
from ..utils.logger import get_logger
from ..models.document import ExtractionResult, ExtractedTable, DocumentMetadata


T = TypeVar('T')


class GeminiServiceError(Exception):
    """Custom exception for Gemini service errors with retry information."""
    
    def __init__(self, message: str, is_transient: bool = False, original_error: Optional[Exception] = None):
        super().__init__(message)
        self.is_transient = is_transient
        self.original_error = original_error


class GeminiService:
    """
    Service for interacting with Google Gemini API.
    Provides document extraction capabilities using Gemini Vision.
    Uses the latest google-genai SDK (v1.0+).
    """

    # Extraction prompt for Gemini Vision
    EXTRACTION_PROMPT = """Extract ALL information from this document.

Requirements:
1. Read every piece of text visible in the document
2. Preserve table structure exactly as shown
3. Preserve all rows and columns
4. Detect merged cells and mark them appropriately
5. Detect headers and mark them
6. Return structured JSON only

Do NOT:
- Summarize the content
- Omit any rows or columns
- Change the order of data
- Add commentary outside the JSON

Return this exact JSON structure:
{
    "file_name": "",
    "document_type": "",
    "company_name": "",
    "date": "",
    "tables": [
        {
            "table_name": "",
            "columns": ["column1", "column2", ...],
            "rows": [
                ["cell1", "cell2", ...],
                ["cell1", "cell2", ...]
            ]
        }
    ],
    "plain_text": "All plain text content from the document"
}"""

    # Retry configuration
    MAX_RETRIES = 5
    RETRY_DELAY_SECONDS = [2, 4, 8, 16, 32]  # Exponential backoff delays

    def __init__(self):
        """Initialize the Gemini service with API configuration."""
        self.settings = get_settings()
        self.logger = get_logger()
        self._gemini_client: Optional[genai.Client] = None
        self._vertex_model: Optional[GenerativeModel] = None
        self._mock_mode = self.settings.MOCK_MODE
        self.use_vertex_ai = self.settings.USE_VERTEX_AI
        
        if self._mock_mode:
            self.logger.info("MOCK MODE ENABLED: API calls will be simulated")
        else:
            self._configure_api()

    def _configure_api(self) -> None:
        """Configure the API either with Gemini API Key or Vertex AI."""
        if self.use_vertex_ai:
            if not self.settings.VERTEX_PROJECT_ID or not self.settings.SERVICE_ACCOUNT_KEY_PATH:
                self.logger.error("Vertex AI not fully configured. Missing PROJECT_ID or SERVICE_ACCOUNT_KEY_PATH.")
                raise ValueError("Vertex AI PROJECT_ID and SERVICE_ACCOUNT_KEY_PATH are required when USE_VERTEX_AI is True.")
            
            # Initialize Vertex AI
            try:
                # Load service account credentials
                credentials = service_account.Credentials.from_service_account_file(
                    self.settings.SERVICE_ACCOUNT_KEY_PATH,
                    scopes=["https://www.googleapis.com/auth/cloud-platform"]
                )
                vertexai.init(
                    project=self.settings.VERTEX_PROJECT_ID,
                    location=self.settings.VERTEX_LOCATION,
                    credentials=credentials
                )
                self._vertex_model = GenerativeModel(self.settings.GEMINI_MODEL)
                self.logger.info(f"Vertex AI configured successfully for project {self.settings.VERTEX_PROJECT_ID} in {self.settings.VERTEX_LOCATION} with model {self.settings.GEMINI_MODEL}")
            except Exception as e:
                self.logger.error(f"Failed to initialize Vertex AI: {e}")
                raise ValueError(f"Failed to initialize Vertex AI: {e}")
        else:
            if not self.settings.GEMINI_API_KEY:
                self.logger.error("GEMINI_API_KEY not configured")
                raise ValueError("GEMINI_API_KEY is required. Set MOCK_MODE=true to test without API.")

            self._gemini_client = genai.Client(api_key=self.settings.GEMINI_API_KEY)
            self.logger.info("Gemini API configured successfully with new SDK")

    def _is_permission_error(self, error_msg: str) -> bool:
        """Check if error is a Google Cloud permission/billing error."""
        permission_indicators = [
            "PERMISSION_DENIED",
            "dunning",
            "billing",
            "quota",
            "403"
        ]
        error_lower = error_msg.lower()
        return any(indicator.lower() in error_lower for indicator in permission_indicators)

    def _get_permission_error_message(self) -> str:
        """Get detailed troubleshooting message for permission errors."""
        if self.use_vertex_ai:
            return (
                "Google Cloud Vertex AI Permission Denied.\n\n"
                "TROUBLESHOOTING STEPS:\n"
                "1. Ensure your service account has the 'Vertex AI User' role for your project.\n"
                "   - Go to https://console.cloud.google.com/iam-admin/iam\n"
                "   - Find your service account (e.g., pulse-pharma@pulse-pharma-501307.iam.gserviceaccount.com) and verify its roles.\n\n"
                "2. Ensure Vertex AI API is enabled for your project:\n"
                "   - Go to https://console.cloud.google.com/apis/library/aiplatform.googleapis.com\n"
                "   - Click 'Enable'\n\n"
                "3. Verify your SERVICE_ACCOUNT_KEY_PATH and VERTEX_PROJECT_ID are correct in .env.\n\n"
                "4. Alternative: Set MOCK_MODE=true in your .env file to test without API calls or USE_VERTEX_AI=false to use Gemini API key."
            )
        else:
            return (
                "Google Cloud API Permission Denied."
                "\n\nTROUBLESHOOTING STEPS:\n"
                "1. Verify GEMINI_API_KEY is valid.\n"
                "2. Verify the key belongs to the correct Google project.\n"
                "3. Verify the Gemini API is enabled for that project.\n"
                "4. Verify billing is enabled if required.\n"
                "5. Test the API key using a standalone Python script.\n"
                "6. Include the original Google error in the logs."
            )

    def _classify_error(self, error: Exception) -> tuple[bool, str]:
        """
        Classify an error as transient (retryable) or permanent.
        
        Args:
            error: The exception that occurred
            
        Returns:
            Tuple of (is_transient, error_message)
        """
        error_msg = str(error)
        error_type = type(error).__name__
        
        # Check for transient errors (retryable)
        transient_indicators = [
            ("503", "Service temporarily unavailable"),
            ("unavailable", "Service temporarily unavailable"),
            ("429", "Rate limit exceeded"),
            ("rate limit", "Rate limit exceeded"),
            ("too many requests", "Rate limit exceeded"),
            ("500", "Internal server error"),
            ("502", "Bad gateway"),
            ("504", "Gateway timeout"),
            ("timeout", "Request timeout"),
            ("connection", "Connection error"),
            ("network", "Network error"),
        ]
        
        error_lower = error_msg.lower()
        
        for indicator, description in transient_indicators:
            if indicator in error_lower:
                return True, f"{description}. Will retry automatically..."
        
        # Check for invalid or corrupted image error (do not retry)
        invalid_image_indicators = [
            "cannot identify image file",
            "invalid image file",
            "corrupted image file",
            "unidentifiedimageerror",
            "empty (0 bytes)",
        ]
        if any(ind in error_lower for ind in invalid_image_indicators):
            return False, error_msg

        # Check for permanent errors (do not retry)
        permanent_indicators = [
            ("400", "Bad request - invalid input"),
            ("bad request", "Bad request - invalid input"),
            ("401", "Unauthorized - invalid API key"),
            ("unauthorized", "Unauthorized - invalid API key"),
            ("403", "Permission denied"),
            ("permission denied", "Permission denied"),
            ("404", "Model not found"),
            ("not found", "Resource not found"),
            ("invalid api key", "Invalid API key"),
            ("api key not valid", "Invalid API key"),
        ]
        
        for indicator, description in permanent_indicators:
            if indicator in error_lower:
                return False, description
        
        # Default: treat unknown errors as transient for safety
        return True, f"Unexpected error ({error_type}): {error_msg}"

    async def _execute_with_retry(
        self,
        operation: Callable[[], T],
        file_name: str,
        operation_name: str
    ) -> T:
        """
        Execute an operation with automatic retry logic and exponential backoff.
        
        Args:
            operation: The async operation to execute
            file_name: Name of the file being processed (for logging)
            operation_name: Description of the operation (for logging)
            
        Returns:
            Result of the operation
            
        Raises:
            GeminiServiceError: If all retries are exhausted or a permanent error occurs
        """
        last_error: Optional[Exception] = None
        
        for attempt in range(1, self.MAX_RETRIES + 1):
            self.logger.info(f"Attempt {attempt}/{self.MAX_RETRIES} for {file_name} - {operation_name}")
            
            try:
                # Execute the operation
                result = operation()
                
                # Handle both sync and async operations
                if asyncio.iscoroutine(result):
                    result = await result
                
                # Success!
                if attempt > 1:
                    self.logger.info(f"SUCCESS: Request completed after {attempt} attempts for {file_name}")
                else:
                    self.logger.info(f"SUCCESS: Request completed for {file_name}")
                return result
                
            except Exception as e:
                last_error = e
                self.logger.error("=" * 80)
                self.logger.error("ORIGINAL GOOGLE API ERROR")
                self.logger.error(f"Exception Type: {type(e).__name__}")
                self.logger.error(f"Exception Repr: {repr(e)}")
                self.logger.error(f"Exception String: {str(e)}")
                self.logger.exception(e)
                import traceback
                traceback.print_exc()
                self.logger.error("=" * 80)
                is_transient, error_description = self._classify_error(e)
                
                # Check for permission errors (special handling)
                if self._is_permission_error(str(e)):
                    self.logger.error(f"PERMISSION ERROR on {file_name}: {self._get_permission_error_message()}")
                    raise GeminiServiceError(
                        self._get_permission_error_message(),
                        is_transient=False,
                        original_error=e
                    )
                
                # If it's a permanent error, don't retry
                if not is_transient:
                    self.logger.error(f"PERMANENT ERROR on {file_name}: {error_description}")
                    raise GeminiServiceError(
                        f"{error_description}: {str(e)}",
                        is_transient=False,
                        original_error=e
                    )
                
                # If we've exhausted all retries, give up
                if attempt >= self.MAX_RETRIES:
                    self.logger.error(
                        f"FAILED: All {self.MAX_RETRIES} attempts exhausted for {file_name}. "
                        f"Last error: {str(e)}"
                    )
                    raise GeminiServiceError(
                        f"Gemini API is temporarily busy. Tried {self.MAX_RETRIES} times but still failing. "
                        f"Please try again later. Error: {error_description}",
                        is_transient=True,
                        original_error=e
                    )
                
                # Calculate delay for next retry
                delay = self.RETRY_DELAY_SECONDS[attempt - 1]
                self.logger.warning(
                    f"Gemini unavailable for {file_name}, retrying in {delay} seconds... "
                    f"(Error: {error_description})"
                )
                
                # Wait before retrying
                await asyncio.sleep(delay)
        
        # This should never be reached, but just in case
        raise GeminiServiceError(
            f"Unexpected error in retry logic for {file_name}",
            is_transient=False,
            original_error=last_error
        )

    def _generate_mock_response(self, file_path: Path) -> Dict[str, Any]:
        """Generate a mock extraction response for testing without API calls."""
        import datetime
        
        self.logger.info(f"Generating mock extraction for: {file_path.name}")
        
        # Create a realistic mock response based on file type
        mock_data = {
            "file_name": file_path.name,
            "document_type": "MOCK - Sample Document",
            "company_name": "Demo Company (Mock Mode)",
            "date": datetime.datetime.now().strftime("%Y-%m-%d"),
            "tables": [
                {
                    "table_name": "Sample Data Table",
                    "columns": ["Column 1", "Column 2", "Column 3", "Column 4"],
                    "rows": [
                        ["Sample data 1", "Value A", "100", "Active"],
                        ["Sample data 2", "Value B", "200", "Pending"],
                        ["Sample data 3", "Value C", "300", "Completed"],
                    ]
                }
            ],
            "plain_text": (
                f"This is a MOCK extraction result for {file_path.name}.\n\n"
                "MOCK MODE is enabled - no actual API calls were made to Gemini.\n\n"
                "To use real extraction:\n"
                "1. Set MOCK_MODE=false in your .env file\n"
                "2. Ensure your GEMINI_API_KEY is valid\n"
                "3. Enable billing on your Google Cloud project\n"
                "4. Enable the Gemini API in Google Cloud Console"
            )
        }
        
        return mock_data

    def _get_gemini_client(self) -> genai.Client:
        """Get the Gemini client instance."""
        if self._gemini_client is None:
            self._configure_api()
        return self._gemini_client

    def _get_vertex_model(self) -> GenerativeModel:
        """Get the Vertex AI generative model instance."""
        if self._vertex_model is None:
            self._configure_api()
        return self._vertex_model

    def _prepare_vertex_image_part(self, image: Image.Image) -> Part:
        """Convert PIL Image to Vertex AI Part object."""
        img_byte_arr = io.BytesIO()
        image.save(img_byte_arr, format=image.format or 'PNG')  # Default to PNG if format is not set
        img_byte_arr = img_byte_arr.getvalue()
        return Part.from_data(data=img_byte_arr, mime_type='image/png')



    def _prepare_image(self, image_path: Path) -> Image.Image:
        """
        Prepare an image for Gemini API.
        Validates existence, non-empty size, and image format integrity.
        Resizes if necessary to meet API requirements.

        Args:
            image_path: Path to the image file

        Returns:
            PIL Image object
        """
        from ..utils.file_utils import validate_image_file
        validate_image_file(image_path)

        with Image.open(image_path) as img:
            # Convert to RGB if necessary
            if img.mode in ('RGBA', 'P'):
                img = img.convert('RGB')

            # Resize if image is too large (max 4096x4096 for Gemini)
            max_size = 4096
            if img.width > max_size or img.height > max_size:
                ratio = min(max_size / img.width, max_size / img.height)
                new_size = (int(img.width * ratio), int(img.height * ratio))
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                self.logger.debug(f"Resized image to {new_size}")

            # Copy image to memory before returning (file handle will be closed)
            return img.copy()

    def _prepare_pdf(self, pdf_path: Path) -> List[Image.Image]:
        """
        Convert PDF pages to images for Gemini processing.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            List of PIL Image objects (one per page)
        """
        import fitz  # PyMuPDF

        images = []
        doc = fitz.open(pdf_path)

        for page_num in range(len(doc)):
            page = doc[page_num]
            # Render page at 150 DPI for good quality
            mat = fitz.Matrix(150/72, 150/72)
            pix = page.get_pixmap(matrix=mat)

            # Convert to PIL Image
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            images.append(img)

            self.logger.debug(f"Converted PDF page {page_num + 1} to image")

        doc.close()
        return images

    @staticmethod
    def _repair_truncated_json(s: str) -> Optional[str]:
        """Helper to repair incomplete/truncated JSON strings by balancing open brackets and quotes."""
        stack = []
        in_string = False
        escaped = False

        for char in s:
            if escaped:
                escaped = False
                continue
            if char == '\\':
                escaped = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if not in_string:
                if char in '{[':
                    stack.append(char)
                elif char == '}':
                    if stack and stack[-1] == '{':
                        stack.pop()
                elif char == ']':
                    if stack and stack[-1] == '[':
                        stack.pop()

        repaired = s
        if in_string:
            repaired += '"'

        closing_map = {'{': '}', '[': ']'}
        for char in reversed(stack):
            repaired += closing_map[char]

        return repaired

    def _parse_gemini_response(self, response_text: str) -> Dict[str, Any]:
        """
        Parse the Gemini response to extract JSON with multi-layered fallback and repair logic.

        Args:
            response_text: Raw response from Gemini

        Returns:
            Parsed JSON as dictionary
        """
        import re
        import ast

        try:
            import json_repair
        except ImportError:
            json_repair = None

        if not response_text or not response_text.strip():
            raise ValueError("Gemini returned an empty response")

        text = response_text.strip()

        # Step 1: Extract content from markdown code fences if present
        fence_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', text, re.IGNORECASE)
        if fence_match:
            text = fence_match.group(1).strip()
        else:
            if text.startswith("```json"):
                text = text[7:].strip()
            elif text.startswith("```"):
                text = text[3:].strip()
            if text.endswith("```"):
                text = text[:-3].strip()

        # Helper function to try parsing candidate JSON string
        def try_parse(candidate: str) -> Optional[Dict[str, Any]]:
            if not candidate or not candidate.strip():
                return None
            c = candidate.strip()

            # Direct parse with strict=False to allow unescaped control chars (like raw newlines/tabs inside strings)
            try:
                res = json.loads(c, strict=False)
                if isinstance(res, dict):
                    return res
                elif isinstance(res, list):
                    return {"tables": res, "plain_text": ""}
            except Exception:
                pass

            # Try json_repair if available
            if json_repair is not None:
                try:
                    res = json_repair.loads(c)
                    if isinstance(res, dict):
                        return res
                    elif isinstance(res, list):
                        return {"tables": res, "plain_text": ""}
                except Exception:
                    pass

            # Fix trailing commas before } or ]
            cleaned = re.sub(r',\s*([\}\]])', r'\1', c)
            try:
                res = json.loads(cleaned, strict=False)
                if isinstance(res, dict):
                    return res
                elif isinstance(res, list):
                    return {"tables": res, "plain_text": ""}
            except Exception:
                pass

            # Fix unescaped backslashes (except valid escapes)
            cleaned_bs = re.sub(r'\\(?!["\\/bfnrtu]|u[0-9a-fA-F]{4})', r'\\\\', cleaned)
            try:
                res = json.loads(cleaned_bs, strict=False)
                if isinstance(res, dict):
                    return res
                elif isinstance(res, list):
                    return {"tables": res, "plain_text": ""}
            except Exception:
                pass

            # Try ast.literal_eval for single-quoted Python dict representations
            try:
                res = ast.literal_eval(c)
                if isinstance(res, dict):
                    return res
                elif isinstance(res, list):
                    return {"tables": res, "plain_text": ""}
            except Exception:
                pass

            return None

        # Step 2: Try parsing extracted/cleaned string directly
        result = try_parse(text)
        if result is not None:
            return result

        # Step 3: Extract JSON object bounded by outermost { ... }
        start_idx = text.find('{')
        end_idx = text.rfind('}')
        if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
            substring = text[start_idx:end_idx+1]
            result = try_parse(substring)
            if result is not None:
                return result

        # Step 4: Handle truncated JSON (if response was cut off before closing })
        if start_idx != -1:
            truncated = text[start_idx:]
            repaired = self._repair_truncated_json(truncated)
            if repaired:
                result = try_parse(repaired)
                if result is not None:
                    return result

        # Step 5: Final emergency attempt with json_repair on full raw response_text
        if json_repair is not None:
            try:
                res = json_repair.loads(response_text)
                if isinstance(res, dict):
                    return res
                elif isinstance(res, list):
                    return {"tables": res, "plain_text": ""}
            except Exception:
                pass

        self.logger.warning(f"Could not parse Gemini response as JSON. Falling back to plain text payload. Snippet: {response_text[:300]}")
        return {
            "file_name": "",
            "document_type": "Unstructured Text",
            "company_name": "",
            "date": "",
            "tables": [],
            "plain_text": response_text
        }


    def _convert_to_extraction_result(
        self,
        parsed_data: Dict[str, Any],
        file_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Convert parsed Gemini response to ExtractionResult model.

        Args:
            parsed_data: Parsed JSON data from Gemini
            file_path: Original file path
            metadata: Document metadata

        Returns:
            ExtractionResult object
        """
        # Parse tables
        tables = []
        for table_data in parsed_data.get("tables", []):
            table = ExtractedTable(
                table_name=table_data.get("table_name", ""),
                columns=table_data.get("columns", []),
                rows=table_data.get("rows", []),
                row_count=len(table_data.get("rows", [])),
                col_count=len(table_data.get("columns", [])),
                has_merged_cells=table_data.get("has_merged_cells", False)
            )
            tables.append(table)

        return ExtractionResult(
            file_name=parsed_data.get("file_name") or file_path.name,
            document_type=parsed_data.get("document_type") or "",
            company_name=parsed_data.get("company_name"),
            date=parsed_data.get("date"),
            tables=tables,
            plain_text=parsed_data.get("plain_text") or "",
            metadata=metadata
        )

    async def extract_from_image(
        self,
        image_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from an image using Gemini Vision.
        Uses automatic retry logic for transient failures.

        Args:
            image_path: Path to the image file
            metadata: Document metadata

        Returns:
            ExtractionResult with extracted data
        """
        self.logger.info(f"Extracting from image: {image_path.name}")

        # Check if mock mode is enabled
        if self._mock_mode:
            parsed_data = self._generate_mock_response(image_path)
            result = self._convert_to_extraction_result(parsed_data, image_path, metadata)
            self.logger.info(f"MOCK: Successfully simulated extraction for image: {image_path.name}")
            return result

        # Prepare image (synchronous operation)
        image = self._prepare_image(image_path)

        async def _make_api_call() -> ExtractionResult:
            """Inner function to make the actual API call."""
            
            if self.use_vertex_ai:
                model = self._get_vertex_model()
                vertex_image_part = self._prepare_vertex_image_part(image)
                
                # Vertex AI expects contents as a list of Parts
                contents = [vertex_image_part, self.EXTRACTION_PROMPT]
                
                response = await model.generate_content(contents, 
                    generation_config=vertexai.preview.generative_models.GenerationConfig(
                        temperature=self.settings.GEMINI_TEMPERATURE,
                        max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                        response_mime_type="application/json",
                    ),
                    safety_settings=[]
                )
                response_text = response.text
            else:
                client = self._get_gemini_client()
                response = client.models.generate_content(
                    model=self.settings.GEMINI_MODEL,
                    contents=[self.EXTRACTION_PROMPT, image],
                    config=types.GenerateContentConfig(
                        temperature=self.settings.GEMINI_TEMPERATURE,
                        max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                        response_mime_type="application/json",
                    )
                )
                response_text = response.text

            # Parse response
            parsed_data = self._parse_gemini_response(response_text)

            # Convert to result model
            result = self._convert_to_extraction_result(parsed_data, image_path, metadata)
            
            self.logger.info(f"Successfully extracted from image: {image_path.name}")
            return result

        # Execute with retry logic
        return await self._execute_with_retry(
            operation=_make_api_call,
            file_name=image_path.name,
            operation_name="image extraction"
        )

    async def extract_from_pdf(
        self,
        pdf_path: Path,
        metadata: DocumentMetadata
    ) -> ExtractionResult:
        """
        Extract information from a PDF using Gemini Vision.
        Processes all pages and combines results.
        Uses automatic retry logic for transient failures.

        Args:
            pdf_path: Path to the PDF file
            metadata: Document metadata

        Returns:
            ExtractionResult with extracted data
        """
        self.logger.info(f"Extracting from PDF: {pdf_path.name}")

        # Check if mock mode is enabled
        if self._mock_mode:
            parsed_data = self._generate_mock_response(pdf_path)
            # Add page count info for PDFs in mock mode
            parsed_data["plain_text"] += f"\n\n[Mock PDF: Simulated {pdf_path.name}]"
            result = self._convert_to_extraction_result(parsed_data, pdf_path, metadata)
            self.logger.info(f"MOCK: Successfully simulated extraction for PDF: {pdf_path.name}")
            return result

        # Convert PDF to images (synchronous operation)
        images = self._prepare_pdf(pdf_path)

        if not images:
            raise ValueError("PDF has no pages")

        async def _make_api_call() -> ExtractionResult:
            """Inner function to make the actual API call."""

            if self.use_vertex_ai:
                model = self._get_vertex_model()
                
                # For single-page PDFs, process directly
                if len(images) == 1:
                    vertex_image_part = self._prepare_vertex_image_part(images[0])
                    contents = [self.EXTRACTION_PROMPT, vertex_image_part]
                    response = model.generate_content(contents, 
                        generation_config=vertexai.preview.generative_models.GenerationConfig(
                            temperature=self.settings.GEMINI_TEMPERATURE,
                            max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                            response_mime_type="application/json",
                        ),
                        safety_settings=[]
                    )
                    parsed_data = self._parse_gemini_response(response.text)
                else:
                    # For multi-page PDFs, process first page for structure
                    # and combine with text from all pages
                    
                    # Process first page
                    vertex_image_part = self._prepare_vertex_image_part(images[0])
                    contents = [self.EXTRACTION_PROMPT + "\n\nThis is page 1 of a multi-page document.", vertex_image_part]
                    response = model.generate_content(contents,
                        generation_config=vertexai.preview.generative_models.GenerationConfig(
                            temperature=self.settings.GEMINI_TEMPERATURE,
                            max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                            response_mime_type="application/json",
                        ),
                        safety_settings=[]
                    )
                    parsed_data = self._parse_gemini_response(response.text)

                    # For additional pages, extract plain text
                    additional_text = []
                    for i, img in enumerate(images[1:], start=2):
                        page_prompt = "Extract all text from this page. Return as plain text only."
                        vertex_image_part = self._prepare_vertex_image_part(img)
                        page_response = model.generate_content([page_prompt, vertex_image_part],
                            generation_config=vertexai.preview.generative_models.GenerationConfig(
                                temperature=self.settings.GEMINI_TEMPERATURE,
                                max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                            ),
                            safety_settings=[]
                        )
                        additional_text.append(f"\n--- Page {i} ---\n{page_response.text}")

                    # Append additional text
                    parsed_data["plain_text"] = parsed_data.get("plain_text", "") + "\n".join(additional_text)
            else:
                client = self._get_gemini_client()

                # For single-page PDFs, process directly
                if len(images) == 1:
                    response = client.models.generate_content(
                        model=self.settings.GEMINI_MODEL,
                        contents=[self.EXTRACTION_PROMPT, images[0]],
                        config=types.GenerateContentConfig(
                            temperature=self.settings.GEMINI_TEMPERATURE,
                            max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                            response_mime_type="application/json",
                        )
                    )
                    parsed_data = self._parse_gemini_response(response.text)
                else:
                    # For multi-page PDFs, process first page for structure
                    # and combine with text from all pages
                    # Process first page
                    response = client.models.generate_content(
                        model=self.settings.GEMINI_MODEL,
                        contents=[self.EXTRACTION_PROMPT + "\n\nThis is page 1 of a multi-page document.", images[0]],
                        config=types.GenerateContentConfig(
                            temperature=self.settings.GEMINI_TEMPERATURE,
                            max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                            response_mime_type="application/json",
                        )
                    )
                    parsed_data = self._parse_gemini_response(response.text)

                    # For additional pages, extract plain text
                    additional_text = []
                    for i, img in enumerate(images[1:], start=2):
                        page_prompt = "Extract all text from this page. Return as plain text only."
                        page_response = client.models.generate_content(
                            model=self.settings.GEMINI_MODEL,
                            contents=[page_prompt, img],
                            config=types.GenerateContentConfig(
                                temperature=self.settings.GEMINI_TEMPERATURE,
                                max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
                            )
                        )
                        additional_text.append(f"\n--- Page {i} ---\n{page_response.text}")

                    # Append additional text
                    parsed_data["plain_text"] = parsed_data.get("plain_text", "") + "\n".join(additional_text)

            # Convert to result model
            result = self._convert_to_extraction_result(parsed_data, pdf_path, metadata)
            
            self.logger.info(f"Successfully extracted from PDF: {pdf_path.name} ({len(images)} pages)")
            return result

        # Execute with retry logic
        return await self._execute_with_retry(
            operation=_make_api_call,
            file_name=pdf_path.name,
            operation_name="PDF extraction"
        )


# Singleton instance
_gemini_service: Optional[GeminiService] = None


def get_gemini_service() -> GeminiService:
    """
    Get the singleton Gemini service instance.

    Returns:
        GeminiService instance
    """
    global _gemini_service
    if _gemini_service is None:
        _gemini_service = GeminiService()
    return _gemini_service
