"""
Logging configuration for the application.
Provides structured logging with file and console handlers.
"""

import logging
import logging.handlers
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional

from .config import get_logs_folder


class ColoredFormatter(logging.Formatter):
    """
    Custom formatter that adds colors to console output.
    Makes logs easier to read during development.
    """
    # ANSI color codes
    COLORS = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[35m', # Magenta
    }
    RESET = '\033[0m'
    
    def format(self, record: logging.LogRecord) -> str:
        """Format log record with colors."""
        # Add color to level name
        levelname = record.levelname
        if levelname in self.COLORS:
            record.levelname = f"{self.COLORS[levelname]}{levelname}{self.RESET}"
        
        # Format the message
        formatted = super().format(record)
        
        # Reset levelname to avoid side effects
        record.levelname = levelname
        
        return formatted


def setup_logging(
    log_level: int = logging.INFO,
    log_to_file: bool = True,
    log_to_console: bool = True
) -> logging.Logger:
    """
    Set up application logging with file and console handlers.
    
    Args:
        log_level: Minimum logging level (default: INFO)
        log_to_file: Whether to log to file
        log_to_console: Whether to log to console
        
    Returns:
        logging.Logger: Configured logger instance
    """
    # Create logger
    logger = logging.getLogger("ai_document_extractor")
    logger.setLevel(log_level)
    
    # Remove existing handlers
    logger.handlers = []
    
    # Formatters
    file_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    console_formatter = ColoredFormatter(
        '%(asctime)s | %(levelname)-8s | %(message)s',
        datefmt='%H:%M:%S'
    )
    
    # File handler
    if log_to_file:
        logs_folder = get_logs_folder()
        log_file = logs_folder / "application.log"
        
        # Rotating file handler (10 MB max, keep 5 backups)
        file_handler = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,  # 10 MB
            backupCount=5,
            encoding='utf-8'
        )
        file_handler.setLevel(log_level)
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)
    
    # Console handler
    if log_to_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(log_level)
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)
    
    return logger


# Global logger instance
_logger: Optional[logging.Logger] = None


def get_logger() -> logging.Logger:
    """
    Get the global logger instance.
    Initializes logging on first call.
    
    Returns:
        logging.Logger: Application logger
    """
    global _logger
    if _logger is None:
        _logger = setup_logging()
    return _logger


def log_processing_start(file_name: str) -> None:
    """Log the start of file processing."""
    logger = get_logger()
    logger.info(f"Starting processing: {file_name}")


def log_processing_complete(file_name: str, duration_ms: int) -> None:
    """Log successful file processing completion."""
    logger = get_logger()
    logger.info(f"Completed processing: {file_name} (took {duration_ms}ms)")


def log_processing_error(file_name: str, error: str) -> None:
    """Log file processing error."""
    logger = get_logger()
    logger.error(f"Failed to process {file_name}: {error}")


def log_extraction_summary(
    total_files: int,
    successful: int,
    failed: int,
    total_duration_ms: int
) -> None:
    """Log extraction batch summary."""
    logger = get_logger()
    logger.info(
        f"Extraction batch complete: {successful}/{total_files} successful, "
        f"{failed} failed, total time: {total_duration_ms}ms"
    )
