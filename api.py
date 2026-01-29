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
from src.core.rc_extractor import RCExtractor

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

# Global extractor instances (initialized once on startup)
dl_extractor: Optional[DrivingLicenseExtractor] = None
rc_extractor: Optional[RCExtractor] = None


class ExtractionResult(BaseModel):
    """Response model for extraction results (supports both DL and RC)"""
    request_id: str
    worker_id: Optional[str] = None
    doc_type: str = "DL"
    # DL fields
    name: Optional[str] = None
    dob: Optional[str] = None
    driving_license_number: Optional[str] = None
    # RC Back Side fields
    registration_number: Optional[str] = None
    date_of_registration: Optional[str] = None
    registration_validity: Optional[str] = None
    chassis_number: Optional[str] = None
    engine_motor_number: Optional[str] = None
    owner_name: Optional[str] = None
    guardian_name: Optional[str] = None
    address: Optional[str] = None
    vehicle_class: Optional[str] = None
    fuel_type: Optional[str] = None
    ownership: Optional[str] = None
    emission_norms: Optional[str] = None
    owner_serial: Optional[str] = None
    # RC Front Side fields (Form 23A)
    makers_name: Optional[str] = None
    model_name: Optional[str] = None
    colour: Optional[str] = None
    body_type: Optional[str] = None
    seating_capacity: Optional[str] = None
    manufacturing_date: Optional[str] = None
    financier_name: Optional[str] = None
    unladen_weight: Optional[str] = None
    cubic_capacity: Optional[str] = None
    horse_power: Optional[str] = None
    wheel_base: Optional[str] = None
    number_of_cylinders: Optional[str] = None
    number_of_axles: Optional[str] = None
    # Common fields
    total_text_regions: int = 0
    preprocessing_method: Optional[str] = None
    processing_time: float = 0.0
    success: bool = True
    error: Optional[str] = None


class HealthResponse(BaseModel):
    """Response model for health check"""
    status: str
    extractor_ready: bool
    dl_extractor_ready: bool = False
    rc_extractor_ready: bool = False
    version: str = "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize extractors on startup, cleanup on shutdown"""
    global dl_extractor, rc_extractor

    logger.info("Initializing DrivingLicenseExtractor...")
    logger.info("This may take a moment as EasyOCR loads models...")

    try:
        dl_extractor = DrivingLicenseExtractor(
            enable_visualization=False,
            save_preprocessing_steps=False
        )
        logger.info("DL Extractor initialized successfully!")
    except Exception as e:
        logger.error(f"Failed to initialize DL extractor: {e}")
        raise

    logger.info("Initializing RCExtractor...")
    try:
        rc_extractor = RCExtractor(
            enable_visualization=False,
            save_preprocessing_steps=False
        )
        logger.info("RC Extractor initialized successfully!")
    except Exception as e:
        logger.error(f"Failed to initialize RC extractor: {e}")
        raise

    yield

    # Cleanup on shutdown
    logger.info("Shutting down API...")
    dl_extractor = None
    rc_extractor = None


# Create FastAPI app
app = FastAPI(
    title="Document OCR API - DL & RC",
    description="Extract information from Driving License and Registration Certificate images",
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
    dl_ready = dl_extractor is not None
    rc_ready = rc_extractor is not None
    return HealthResponse(
        status="healthy" if (dl_ready and rc_ready) else "unhealthy",
        extractor_ready=dl_ready and rc_ready,
        dl_extractor_ready=dl_ready,
        rc_extractor_ready=rc_ready
    )


@app.post("/extract", response_model=ExtractionResult)
async def extract_doc_info(file: UploadFile = File(...), doc_type: str = "DL"):
    """
    Extract information from a document image.

    - **file**: Image file (JPG, PNG, BMP, TIFF)
    - **doc_type**: Document type - "DL" for Driving License, "RC" for Registration Certificate

    Returns extracted fields based on document type.
    """
    request_id = str(uuid.uuid4())[:8]
    worker_id = str(os.getpid())
    logger.info(f"[{request_id}] [Worker {worker_id}] Received {doc_type} extraction request: {file.filename}")

    # Check if extractor is ready
    if doc_type == "RC":
        if rc_extractor is None:
            raise HTTPException(status_code=503, detail="RC Extractor not initialized")
    else:
        if dl_extractor is None:
            raise HTTPException(status_code=503, detail="DL Extractor not initialized")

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

        logger.info(f"[{request_id}] Processing {doc_type} image...")

        # Extract information based on document type
        if doc_type == "RC":
            result = rc_extractor.extract(tmp_path)
            structured = result.get('structured_fields', {})

            logger.info(f"[{request_id}] RC Extraction complete: "
                       f"regn={structured.get('registration_number')}, "
                       f"owner={structured.get('owner_name')}")

            return ExtractionResult(
                request_id=request_id,
                worker_id=worker_id,
                doc_type="RC",
                # Back Side fields
                registration_number=structured.get('registration_number'),
                date_of_registration=structured.get('date_of_registration'),
                registration_validity=structured.get('registration_validity'),
                chassis_number=structured.get('chassis_number'),
                engine_motor_number=structured.get('engine_motor_number'),
                owner_name=structured.get('owner_name'),
                guardian_name=structured.get('guardian_name'),
                address=structured.get('address'),
                vehicle_class=structured.get('vehicle_class'),
                fuel_type=structured.get('fuel_type'),
                ownership=structured.get('ownership'),
                emission_norms=structured.get('emission_norms'),
                owner_serial=structured.get('owner_serial'),
                # Front Side fields (Form 23A)
                makers_name=structured.get('makers_name'),
                model_name=structured.get('model_name'),
                colour=structured.get('colour'),
                body_type=structured.get('body_type'),
                seating_capacity=structured.get('seating_capacity'),
                manufacturing_date=structured.get('manufacturing_date'),
                financier_name=structured.get('financier_name'),
                unladen_weight=structured.get('unladen_weight'),
                cubic_capacity=structured.get('cubic_capacity'),
                horse_power=structured.get('horse_power'),
                wheel_base=structured.get('wheel_base'),
                number_of_cylinders=structured.get('number_of_cylinders'),
                number_of_axles=structured.get('number_of_axles'),
                total_text_regions=result.get('total_text_regions', 0),
                preprocessing_method=result.get('preprocessing_method'),
                processing_time=result.get('processing_time', 0.0),
                success=True
            )
        else:
            # DL extraction
            result = dl_extractor.extract(tmp_path, try_multiple_psm=False)
            structured = result.get('structured_fields', {})

            logger.info(f"[{request_id}] DL Extraction complete: "
                       f"name={structured.get('name')}, "
                       f"dob={structured.get('dob')}, "
                       f"dl={structured.get('driving_license_number')}")

            return ExtractionResult(
                request_id=request_id,
                worker_id=worker_id,
                doc_type="DL",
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
            doc_type=doc_type,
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
async def extract_batch(files: list[UploadFile] = File(...), doc_type: str = "DL"):
    """
    Extract information from multiple document images.

    - **files**: List of image files
    - **doc_type**: Document type - "DL" or "RC"

    Returns list of extraction results.
    """
    results = []

    for file in files:
        try:
            result = await extract_doc_info(file, doc_type=doc_type)
            results.append(result)
        except HTTPException as e:
            results.append(ExtractionResult(
                request_id=str(uuid.uuid4())[:8],
                doc_type=doc_type,
                success=False,
                error=e.detail
            ))

    return {"results": results, "total": len(results)}


@app.post("/extract/rc-multi", response_model=ExtractionResult)
async def extract_rc_multi_images(files: list[UploadFile] = File(...)):
    """
    Extract information from multiple RC images (front and back side).

    - **files**: List of RC image files (front and back side)

    Returns combined extraction results from all images.
    """
    request_id = str(uuid.uuid4())[:8]
    worker_id = str(os.getpid())
    logger.info(f"[{request_id}] [Worker {worker_id}] Received multi-image RC extraction request: {len(files)} files")

    if rc_extractor is None:
        raise HTTPException(status_code=503, detail="RC Extractor not initialized")

    if len(files) == 0:
        raise HTTPException(status_code=400, detail="No files provided")

    # Combined structured fields from all images
    combined_fields = {}
    total_text_regions = 0
    total_processing_time = 0.0
    preprocessing_methods = []

    for idx, file in enumerate(files):
        # Validate file
        is_valid, error_msg = validate_file(file)
        if not is_valid:
            logger.warning(f"[{request_id}] File {idx+1} validation failed: {error_msg}")
            continue

        # Read file content
        try:
            content = await file.read()

            # Check file size
            file_size_mb = len(content) / (1024 * 1024)
            if file_size_mb > MAX_FILE_SIZE_MB:
                logger.warning(f"[{request_id}] File {idx+1} too large: {file_size_mb:.1f}MB")
                continue

            if len(content) == 0:
                logger.warning(f"[{request_id}] File {idx+1} is empty")
                continue

        except Exception as e:
            logger.error(f"[{request_id}] Error reading file {idx+1}: {e}")
            continue

        # Save to temp file and process
        tmp_path = None
        try:
            suffix = Path(file.filename).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                tmp_file.write(content)
                tmp_path = tmp_file.name

            logger.info(f"[{request_id}] Processing RC image {idx+1}: {file.filename}")

            # Extract from this image
            result = rc_extractor.extract(tmp_path)
            structured = result.get('structured_fields', {})

            # Merge fields - only update if value is not None/empty
            for key, value in structured.items():
                if value and (key not in combined_fields or not combined_fields[key]):
                    combined_fields[key] = value

            total_text_regions += result.get('total_text_regions', 0)
            total_processing_time += result.get('processing_time', 0.0)
            if result.get('preprocessing_method'):
                preprocessing_methods.append(result.get('preprocessing_method'))

        except Exception as e:
            logger.error(f"[{request_id}] Error processing file {idx+1}: {e}")

        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except:
                    pass

    logger.info(f"[{request_id}] Multi-image RC extraction complete: "
               f"regn={combined_fields.get('registration_number')}, "
               f"owner={combined_fields.get('owner_name')}, "
               f"maker={combined_fields.get('makers_name')}")

    return ExtractionResult(
        request_id=request_id,
        worker_id=worker_id,
        doc_type="RC",
        # Back Side fields
        registration_number=combined_fields.get('registration_number'),
        date_of_registration=combined_fields.get('date_of_registration'),
        registration_validity=combined_fields.get('registration_validity'),
        chassis_number=combined_fields.get('chassis_number'),
        engine_motor_number=combined_fields.get('engine_motor_number'),
        owner_name=combined_fields.get('owner_name'),
        guardian_name=combined_fields.get('guardian_name'),
        address=combined_fields.get('address'),
        vehicle_class=combined_fields.get('vehicle_class'),
        fuel_type=combined_fields.get('fuel_type'),
        ownership=combined_fields.get('ownership'),
        emission_norms=combined_fields.get('emission_norms'),
        owner_serial=combined_fields.get('owner_serial'),
        # Front Side fields (Form 23A)
        makers_name=combined_fields.get('makers_name'),
        model_name=combined_fields.get('model_name'),
        colour=combined_fields.get('colour'),
        body_type=combined_fields.get('body_type'),
        seating_capacity=combined_fields.get('seating_capacity'),
        manufacturing_date=combined_fields.get('manufacturing_date'),
        financier_name=combined_fields.get('financier_name'),
        unladen_weight=combined_fields.get('unladen_weight'),
        cubic_capacity=combined_fields.get('cubic_capacity'),
        horse_power=combined_fields.get('horse_power'),
        wheel_base=combined_fields.get('wheel_base'),
        number_of_cylinders=combined_fields.get('number_of_cylinders'),
        number_of_axles=combined_fields.get('number_of_axles'),
        total_text_regions=total_text_regions,
        preprocessing_method=', '.join(preprocessing_methods) if preprocessing_methods else None,
        processing_time=total_processing_time,
        success=True
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("API_PORT", "8000"))
    host = os.getenv("API_HOST", "0.0.0.0")

    print(f"Starting API server on {host}:{port}")
    uvicorn.run(app, host=host, port=port)
