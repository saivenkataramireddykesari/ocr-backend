"""
File utility functions for handling file operations.
Provides safe file reading, moving, and validation.
"""

import shutil
import aiofiles
from pathlib import Path
from typing import List, Optional, Set
import os


# Supported file extensions
SUPPORTED_IMAGE_EXTENSIONS: Set[str] = {
    '.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff'
}

SUPPORTED_DOCUMENT_EXTENSIONS: Set[str] = {
    '.pdf', '.docx', '.txt'
}

SUPPORTED_SPREADSHEET_EXTENSIONS: Set[str] = {
    '.xlsx', '.xls', '.csv'
}

SUPPORTED_PRESENTATION_EXTENSIONS: Set[str] = {
    '.pptx'
}

ALL_SUPPORTED_EXTENSIONS: Set[str] = (
    SUPPORTED_IMAGE_EXTENSIONS |
    SUPPORTED_DOCUMENT_EXTENSIONS |
    SUPPORTED_SPREADSHEET_EXTENSIONS |
    SUPPORTED_PRESENTATION_EXTENSIONS
)


def is_supported_file(file_path: Path) -> bool:
    """
    Check if a file has a supported extension.
    
    Args:
        file_path: Path to the file
        
    Returns:
        bool: True if file extension is supported
    """
    return file_path.suffix.lower() in ALL_SUPPORTED_EXTENSIONS


def get_file_category(file_path: Path) -> str:
    """
    Get the category of a file based on its extension.
    
    Args:
        file_path: Path to the file
        
    Returns:
        str: Category name (image, document, spreadsheet, presentation, unknown)
    """
    ext = file_path.suffix.lower()
    
    if ext in SUPPORTED_IMAGE_EXTENSIONS:
        return "image"
    elif ext in SUPPORTED_DOCUMENT_EXTENSIONS:
        return "document"
    elif ext in SUPPORTED_SPREADSHEET_EXTENSIONS:
        return "spreadsheet"
    elif ext in SUPPORTED_PRESENTATION_EXTENSIONS:
        return "presentation"
    else:
        return "unknown"


def scan_input_folder(input_folder: Path, filter_ext: Optional[str] = None) -> List[Path]:
    """
    Scan the input folder for supported files.
    
    Args:
        input_folder: Path to input folder
        filter_ext: Optional extension filter (e.g., '.pdf')
        
    Returns:
        List[Path]: List of file paths
    """
    if not input_folder.exists():
        return []
    
    files = []
    for file_path in input_folder.iterdir():
        if file_path.is_file():
            if filter_ext and not file_path.suffix.lower() == filter_ext.lower():
                continue
            if is_supported_file(file_path):
                files.append(file_path)
    
    # Sort by name for consistent processing order
    return sorted(files)


def move_file(source: Path, destination_folder: Path) -> Path:
    """
    Move a file to a destination folder.
    Handles filename conflicts by appending a number.
    
    Args:
        source: Source file path
        destination_folder: Destination folder path
        
    Returns:
        Path: Final destination path
    """
    destination_folder.mkdir(parents=True, exist_ok=True)
    
    destination = destination_folder / source.name
    
    # Handle filename conflicts
    counter = 1
    original_destination = destination
    while destination.exists():
        stem = original_destination.stem
        suffix = original_destination.suffix
        destination = destination_folder / f"{stem}_{counter}{suffix}"
        counter += 1
    
    shutil.move(str(source), str(destination))
    return destination


def copy_file(source: Path, destination_folder: Path) -> Path:
    """
    Copy a file to a destination folder.
    Handles filename conflicts by appending a number.
    
    Args:
        source: Source file path
        destination_folder: Destination folder path
        
    Returns:
        Path: Final destination path
    """
    destination_folder.mkdir(parents=True, exist_ok=True)
    
    destination = destination_folder / source.name
    
    # Handle filename conflicts
    counter = 1
    original_destination = destination
    while destination.exists():
        stem = original_destination.stem
        suffix = original_destination.suffix
        destination = destination_folder / f"{stem}_{counter}{suffix}"
        counter += 1
    
    shutil.copy2(str(source), str(destination))
    return destination


async def read_file_async(file_path: Path) -> bytes:
    """
    Asynchronously read a file as bytes.
    
    Args:
        file_path: Path to the file
        
    Returns:
        bytes: File contents
    """
    async with aiofiles.open(file_path, 'rb') as f:
        return await f.read()


async def read_text_file_async(file_path: Path, encoding: str = 'utf-8') -> str:
    """
    Asynchronously read a text file.
    
    Args:
        file_path: Path to the file
        encoding: File encoding
        
    Returns:
        str: File contents as string
    """
    async with aiofiles.open(file_path, 'r', encoding=encoding, errors='ignore') as f:
        return await f.read()


def write_json_file(file_path: Path, data: str) -> None:
    """
    Write JSON data to a file.
    
    Args:
        file_path: Path to the output file
        data: JSON string to write
    """
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(data)


def get_safe_filename(filename: str) -> str:
    """
    Create a safe filename by removing/replacing invalid characters.
    
    Args:
        filename: Original filename
        
    Returns:
        str: Safe filename
    """
    # Replace invalid characters
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    
    # Limit length
    if len(filename) > 200:
        name, ext = os.path.splitext(filename)
        filename = name[:200 - len(ext)] + ext
    
    return filename


def get_output_json_path(file_path: Path, output_folder: Path) -> Path:
    """
    Get the output JSON path for a processed file.
    
    Args:
        file_path: Original file path
        output_folder: Output folder path
        
    Returns:
        Path: JSON output file path
    """
    output_folder.mkdir(parents=True, exist_ok=True)
    json_name = file_path.stem + ".json"
    return output_folder / get_safe_filename(json_name)

from fastapi import UploadFile

async def save_upload_file(upload_file: UploadFile, destination_folder: Path) -> Path:
    """
    Save an uploaded file to a destination folder.
    """
    destination_folder.mkdir(parents=True, exist_ok=True)
    file_path = destination_folder / upload_file.filename
    async with aiofiles.open(file_path, "wb") as out_file:
        while content := await upload_file.read(1024):
            await out_file.write(content)
    return file_path

async def get_file_content(file_path: Path) -> str:
    """
    Extracts content from various file types.
    This is a simplified version; real extraction would involve external libraries or services.
    """
    suffix = file_path.suffix.lower()
    if suffix in SUPPORTED_DOCUMENT_EXTENSIONS or suffix == '.txt':
        return await read_text_file_async(file_path)
    elif suffix in SUPPORTED_IMAGE_EXTENSIONS:
        return f"[Content from image file: {file_path.name} - actual extraction not implemented here]"
    elif suffix in SUPPORTED_SPREADSHEET_EXTENSIONS:
        return f"[Content from spreadsheet file: {file_path.name} - actual extraction not implemented here]"
    elif suffix in SUPPORTED_PRESENTATION_EXTENSIONS:
        return f"[Content from presentation file: {file_path.name} - actual extraction not implemented here]"
    else:
        return f"[Unsupported file type: {file_path.name}]"


def validate_image_file(file_path: Path) -> None:
    """
    Check that an image file exists, is non-empty (>0 bytes), and is a valid image format.
    Raises ValueError with a clear, user-friendly error message if invalid or corrupted.
    """
    from PIL import Image, UnidentifiedImageError

    path = Path(file_path)

    # 1. Check existence
    if not path.exists() or not path.is_file():
        raise ValueError(f"Image file does not exist: '{path.name}'")

    # 2. Check file size is not 0 bytes
    file_size = path.stat().st_size
    if file_size == 0:
        raise ValueError(f"Invalid image file '{path.name}': The file is empty (0 bytes).")

    # 3. Check valid image format and integrity using Pillow
    try:
        with Image.open(path) as img:
            img.verify()  # Verify header integrity

        # Re-open to verify image decoding / pixel loading
        with Image.open(path) as img:
            img.load()  # Decodes pixel data
    except UnidentifiedImageError as e:
        raise ValueError(
            f"Invalid image file '{path.name}': Cannot identify image file format. "
            "Please ensure the file is a valid JPG, JPEG, PNG, WEBP, or BMP image."
        ) from e
    except (OSError, SyntaxError, ValueError) as e:
        raise ValueError(
            f"Corrupted image file '{path.name}': Image data is corrupted or unreadable. ({str(e)})"
        ) from e
    except Exception as e:
        raise ValueError(
            f"Invalid image file '{path.name}': {str(e)}"
        ) from e
