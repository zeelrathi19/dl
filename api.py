#!/usr/bin/env python3
"""
FastAPI Backend for Driving License OCR

This API handles the heavy OCR processing, keeping Streamlit lightweight.
"""

import os
import uuid
import tempfile
import logging
from pathlib import Path
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.core.extractor import DrivingLicenseExtractor

# Setup logging
Path('logs').mkdir(exist_ok=True)

# API logger
logger = logging.getLogger('api')
logger.setLevel(logging.INFO)
logger.propagate = False

# File handler - detailed logs
file_handler = logging.FileHandler('logs/api.log', mode='a')
file_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(file_handler)

# Console handler - for terminal output
console_handler = logging.StreamHandler()
console_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
logger.addHandler(console_handler)

# Configuration
MAX_FILE_SIZE_MB = 10
ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}

# Global extractor instance (initialized once on startup)
extractor: Optional[DrivingLicenseExtractor] = None


class ExtractionResult(BaseModel):
    """Response model for extraction results"""
    request_id: str
    worker_id: Optional[str] = None
    name: Optional[str] = None
    dob: Optional[str] = None
    driving_license_number: Optional[str] = None
    total_text_regions: int = 0
    preprocessing_method: Optional[str] = None
    processing_time: float = 0.0
    success: bool = True
    error: Optional[str] = None


class HealthResponse(BaseModel):
    """Response model for health check"""
    status: str
    extractor_ready: bool
    version: str = "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize extractor on startup, cleanup on shutdown"""
    global extractor

    logger.info("Initializing DrivingLicenseExtractor...")
    logger.info("This may take a moment as EasyOCR loads models...")

    try:
        extractor = DrivingLicenseExtractor(
            enable_visualization=False,
            save_preprocessing_steps=False
        )
        logger.info("Extractor initialized successfully!")
    except Exception as e:
        logger.error(f"Failed to initialize extractor: {e}")
        raise

    yield

    # Cleanup on shutdown
    logger.info("Shutting down API...")
    extractor = None


# Create FastAPI app
app = FastAPI(
    title="Driving License OCR API",
    description="Extract Name, DOB, and DL Number from driving license images",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware for Streamlit to access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify your Streamlit URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def validate_file(file: UploadFile) -> tuple[bool, Optional[str]]:
    """Validate uploaded file"""
    # Check extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in ALLOWED_EXTENSIONS:
        return False, f"Invalid file type '{file_ext}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"

    return True, None


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    return HealthResponse(
        status="healthy" if extractor else "unhealthy",
        extractor_ready=extractor is not None
    )


@app.post("/extract", response_model=ExtractionResult)
async def extract_dl_info(file: UploadFile = File(...)):
    """
    Extract information from a driving license image.

    - **file**: Image file (JPG, PNG, BMP, TIFF)

    Returns extracted Name, DOB, and DL Number.
    """
    request_id = str(uuid.uuid4())[:8]
    worker_id = str(os.getpid())
    logger.info(f"[{request_id}] [Worker {worker_id}] Received extraction request: {file.filename}")

    # Check if extractor is ready
    if extractor is None:
        raise HTTPException(status_code=503, detail="Extractor not initialized")

    # Validate file
    is_valid, error_msg = validate_file(file)
    if not is_valid:
        logger.warning(f"[{request_id}] Validation failed: {error_msg}")
        raise HTTPException(status_code=400, detail=error_msg)

    # Read file content
    try:
        content = await file.read()

        # Check file size
        file_size_mb = len(content) / (1024 * 1024)
        if file_size_mb > MAX_FILE_SIZE_MB:
            raise HTTPException(
                status_code=400,
                detail=f"File too large ({file_size_mb:.1f}MB). Max: {MAX_FILE_SIZE_MB}MB"
            )

        if len(content) == 0:
            raise HTTPException(status_code=400, detail="File is empty")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[{request_id}] Error reading file: {e}")
        raise HTTPException(status_code=400, detail=f"Error reading file: {str(e)}")

    # Save to temp file and process
    tmp_path = None
    try:
        # Create temp file
        suffix = Path(file.filename).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
            tmp_file.write(content)
            tmp_path = tmp_file.name

        logger.info(f"[{request_id}] Processing image...")

        # Extract information
        result = extractor.extract(tmp_path, try_multiple_psm=False)

        # Get structured fields
        structured = result.get('structured_fields', {})

        logger.info(f"[{request_id}] Extraction complete: "
                   f"name={structured.get('name')}, "
                   f"dob={structured.get('dob')}, "
                   f"dl={structured.get('driving_license_number')}")

        return ExtractionResult(
            request_id=request_id,
            worker_id=worker_id,
            name=structured.get('name'),
            dob=structured.get('dob'),
            driving_license_number=structured.get('driving_license_number'),
            total_text_regions=result.get('total_text_regions', 0),
            preprocessing_method=result.get('preprocessing_method'),
            processing_time=result.get('processing_time', 0.0),
            success=True
        )

    except Exception as e:
        logger.error(f"[{request_id}] Extraction failed: {e}", exc_info=True)
        return ExtractionResult(
            request_id=request_id,
            worker_id=worker_id,
            success=False,
            error=str(e)
        )

    finally:
        # Cleanup temp file
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except:
                pass


@app.post("/extract/batch")
async def extract_batch(files: list[UploadFile] = File(...)):
    """
    Extract information from multiple driving license images.

    - **files**: List of image files

    Returns list of extraction results.
    """
    results = []

    for file in files:
        try:
            result = await extract_dl_info(file)
            results.append(result)
        except HTTPException as e:
            results.append(ExtractionResult(
                request_id=str(uuid.uuid4())[:8],
                success=False,
                error=e.detail
            ))

    return {"results": results, "total": len(results)}


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("API_PORT", "8000"))
    host = os.getenv("API_HOST", "0.0.0.0")

    print(f"Starting API server on {host}:{port}")
    uvicorn.run(app, host=host, port=port)
