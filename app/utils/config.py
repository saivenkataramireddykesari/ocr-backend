"""
Application configuration management.
Loads configuration from environment variables using pydantic-settings v2.
"""

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


def get_backend_path() -> Path:
    """
    Get the absolute path to the backend directory.
    This function is defined at module level so it can be used to configure
    the .env file path before Settings class is instantiated.
    
    Returns:
        Path: Backend directory path (absolute)
    """
    # Get the directory containing this file (config.py)
    current_file = Path(__file__).resolve()
    # Navigate up: utils -> app -> backend
    backend_path = current_file.parent.parent.parent
    return backend_path


# Compute the absolute path to the .env file at module load time
# This ensures the path is correct regardless of the current working directory
BACKEND_PATH = get_backend_path()
ENV_FILE_PATH = BACKEND_PATH / ".env"


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    Uses pydantic-settings v2 with SettingsConfigDict.
    """
    # Application
    APP_NAME: str = "AI Document Extractor"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    
    # Google Generative AI (Gemini) API - will be deprecated soon
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-2.5-flash-preview-05-20"
    GEMINI_MAX_OUTPUT_TOKENS: int = 8192
    GEMINI_TEMPERATURE: float = 0.1

    # MySQL Database Configuration
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = "password"
    MYSQL_DB: str = "mydatabase"

    # Google Vertex AI (Gemini) API
    USE_VERTEX_AI: bool = False
    VERTEX_PROJECT_ID: Optional[str] = None
    VERTEX_LOCATION: str = "us-central1"
    SERVICE_ACCOUNT_KEY_PATH: Optional[str] = None
    
    # Mock/Demo Mode - Set to true to simulate API responses without calling Gemini
    # Useful for testing when API billing/permissions are not available
    MOCK_MODE: bool = False
    
    # Folder Paths (relative to backend directory)
    INPUT_FOLDER: str = "input"
    OUTPUT_FOLDER: str = "output"
    PROCESSED_FOLDER: str = "processed"
    FAILED_FOLDER: str = "failed"
    LOGS_FOLDER: str = "logs"
    
    # Pydantic Settings v2: Use SettingsConfigDict instead of deprecated Config class
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),  # Use absolute path to .env file
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"  # Ignore extra env vars not defined in this class
    )


# Global settings instance
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """
    Get or create the global settings instance.
    Uses singleton pattern to avoid reloading.
    
    Returns:
        Settings: Application settings instance
    """
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def get_folder_path(folder_name: str) -> Path:
    """
    Get the absolute path to a specific folder.
    Creates the folder if it doesn't exist.
    
    Args:
        folder_name: Name of the folder
        
    Returns:
        Path: Absolute folder path
    """
    backend_path = get_backend_path()
    folder_path = backend_path / folder_name
    folder_path.mkdir(parents=True, exist_ok=True)
    return folder_path


def get_input_folder() -> Path:
    """Get the input folder path (absolute)."""
    return get_folder_path(get_settings().INPUT_FOLDER)


def get_output_folder() -> Path:
    """Get the output folder path (absolute)."""
    return get_folder_path(get_settings().OUTPUT_FOLDER)


def get_processed_folder() -> Path:
    """Get the processed folder path (absolute)."""
    return get_folder_path(get_settings().PROCESSED_FOLDER)


def get_failed_folder() -> Path:
    """Get the failed folder path (absolute)."""
    return get_folder_path(get_settings().FAILED_FOLDER)


def get_logs_folder() -> Path:
    """Get the logs folder path (absolute)."""
    return get_folder_path(get_settings().LOGS_FOLDER)


def print_startup_diagnostics() -> dict:
    """
    Print comprehensive startup diagnostics.
    Returns a dictionary with diagnostic information.
    
    Returns:
        dict: Diagnostic information
    """
    import sys
    
    backend_path = get_backend_path()
    cwd = Path.cwd()
    env_exists = ENV_FILE_PATH.exists()
    settings = get_settings()
    gemini_api_key_loaded = bool(settings.GEMINI_API_KEY)
    vertex_ai_configured = settings.USE_VERTEX_AI and settings.VERTEX_PROJECT_ID and settings.SERVICE_ACCOUNT_KEY_PATH
    
    input_folder = get_input_folder()
    output_folder = get_output_folder()
    
    # Scan for files
    supported_files = []
    ignored_files = []
    
    if input_folder.exists():
        from ..utils.file_utils import is_supported_file, ALL_SUPPORTED_EXTENSIONS
        for file_path in input_folder.iterdir():
            if file_path.is_file():
                if is_supported_file(file_path):
                    supported_files.append(file_path.name)
                else:
                    ignored_files.append(file_path.name)
    
    diagnostics = {
        "backend_directory": str(backend_path),
        "current_working_directory": str(cwd),
        "resolved_env_path": str(ENV_FILE_PATH),
        "env_exists": env_exists,
        "gemini_api_configured": gemini_api_key_loaded,
        "vertex_ai_configured": vertex_ai_configured,
        "input_folder": str(input_folder),
        "output_folder": str(output_folder),
        "files_found": len(supported_files) + len(ignored_files),
        "supported_files": len(supported_files),
        "ignored_files": len(ignored_files),
        "supported_extensions": list(ALL_SUPPORTED_EXTENSIONS),
        "python_version": sys.version,
    }
    
    # Print formatted diagnostics
    print("=" * 60)
    print("STARTUP DIAGNOSTICS")
    print("=" * 60)
    print(f"Backend Directory:        {diagnostics['backend_directory']}")
    print(f"Current Working Directory:  {diagnostics['current_working_directory']}")
    print(f"Resolved .env Path:         {diagnostics['resolved_env_path']}")
    print(f".env Exists:                {diagnostics['env_exists']}")
    print(f"Gemini API Configured:      {diagnostics['gemini_api_configured']}")
    print(f"Vertex AI Configured:       {diagnostics['vertex_ai_configured']}")
    print(f"Input Folder:               {diagnostics['input_folder']}")
    print(f"Output Folder:              {diagnostics['output_folder']}")
    print(f"Files Found:                {diagnostics['files_found']}")
    print(f"Supported Files:            {diagnostics['supported_files']}")
    print(f"Ignored Files:              {diagnostics['ignored_files']}")
    
    if supported_files:
        print(f"\nSupported Files List:")
        for f in supported_files:
            print(f"  - {f}")
    
    if ignored_files:
        print(f"\nIgnored Files List:")
        for f in ignored_files:
            print(f"  - {f}")
    
    print("=" * 60)
    
    # Validate API key
    # Validate API key / Vertex AI config
    if not (gemini_api_key_loaded or vertex_ai_configured):
        raise ValueError(
            f"Neither GEMINI_API_KEY nor Vertex AI is configured!\n"
            f"  Expected .env file at: {ENV_FILE_PATH}\n"
            f"  File exists: {env_exists}\n"
            f"  Please ensure either GEMINI_API_KEY is set in .env, OR USE_VERTEX_AI is True and VERTEX_PROJECT_ID and SERVICE_ACCOUNT_KEY_PATH are set."
        )
    
    return diagnostics
