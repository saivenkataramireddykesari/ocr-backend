"""
Main entry point for the AI Document Extractor backend.
Initializes FastAPI application and starts the server.
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.routes.api import router as api_router
from app.utils.config import (
    get_settings,
    get_input_folder,
    get_output_folder,
    print_startup_diagnostics,
    get_backend_path,
    ENV_FILE_PATH
)
from app.utils.logger import get_logger, setup_logging
from app.utils.file_utils import is_supported_file, ALL_SUPPORTED_EXTENSIONS
from app.utils.database import init_db # Import init_db

# Setup logging
logger = setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.
    Handles startup and shutdown events with comprehensive diagnostics.
    """
    # Startup
    logger.info("=" * 60)
    logger.info("AI Document Extractor - Starting up")
    logger.info("=" * 60)

    # Print comprehensive startup diagnostics
    # This validates the .env file, API key, and folder structure
    try:
        diagnostics = print_startup_diagnostics()

        # Initialize the database
        init_db()

        # Log key diagnostics via logger as well
        logger.info(f"Backend Directory: {diagnostics['backend_directory']}")
        logger.info(f"Current Working Directory: {diagnostics['current_working_directory']}")
        logger.info(f"Resolved .env Path: {diagnostics['resolved_env_path']}")
        logger.info(f".env Exists: {diagnostics['env_exists']}")
        logger.info(f"Gemini API Configured: {diagnostics['gemini_api_configured']}")

    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        raise

    settings = get_settings()

    # Log configuration
    logger.info(f"App Name: {settings.APP_NAME}")
    logger.info(f"Debug Mode: {settings.DEBUG}")
    logger.info(f"Host: {settings.HOST}")
    logger.info(f"Port: {settings.PORT}")

    # Ensure folders exist (using absolute paths)
    input_folder = get_input_folder()
    output_folder = get_output_folder()

    logger.info(f"Input Folder: {input_folder}")
    logger.info(f"Output Folder: {output_folder}")

    # Check for files in input folder with proper detection
    # Use absolute path to ensure we're scanning the correct folder
    supported_files = []
    ignored_files = []

    if input_folder.exists():
        logger.info(f"Scanning input folder: {input_folder}")
        for file_path in input_folder.iterdir():
            if file_path.is_file():
                if is_supported_file(file_path):
                    supported_files.append(file_path)
                    logger.info(f"  Supported file found: {file_path.name}")
                else:
                    ignored_files.append(file_path)
                    logger.info(f"  Ignored file (unsupported): {file_path.name}")
    else:
        logger.warning(f"Input folder does not exist: {input_folder}")

    logger.info(f"Files in input folder: {len(supported_files) + len(ignored_files)}")
    logger.info(f"Supported files: {len(supported_files)}")
    logger.info(f"Ignored files: {len(ignored_files)}")
    logger.info(f"Supported extensions: {', '.join(sorted(ALL_SUPPORTED_EXTENSIONS))}")

    logger.info("Server ready - Waiting for requests")
    logger.info("=" * 60)

    yield

    # Shutdown
    logger.info("=" * 60)
    logger.info("AI Document Extractor - Shutting down")
    logger.info("=" * 60)


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application
    """
    settings = get_settings()

    app = FastAPI(
        title=settings.APP_NAME,
        description="AI-powered document extraction using Google Gemini Vision",
        version="1.0.0",
        lifespan=lifespan
    )

    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Configure for production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include API routes
    app.include_router(api_router)

    # Root endpoint 
    @app.get("/")
    async def root():
        """Root endpoint with API information."""
        return {
            "name": settings.APP_NAME,
            "version": "1.0.0",
            "description": "AI Document Extraction API",
            "docs": "/docs",
            "health": "/api/v1/health"
        }

    return app


# Create the application instance
app = create_app()


if __name__ == "__main__":
    """Entry point for running the server directly."""
    import uvicorn

    settings = get_settings()

    logger.info(f"Starting server on {settings.HOST}:{settings.PORT}")

    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="info"
    )
