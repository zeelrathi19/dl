"""
Configuration settings for DL OCR Extractor
"""

import os
from pathlib import Path
from typing import List

# Base paths
BASE_DIR = Path(__file__).parent.parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
ANNOTATED_DIR = OUTPUT_DIR / "annotated"
DEBUG_DIR = OUTPUT_DIR / "debug"
LOGS_DIR = BASE_DIR / "logs"

# Create directories
for dir_path in [INPUT_DIR, OUTPUT_DIR, ANNOTATED_DIR, DEBUG_DIR, LOGS_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)

# OCR Configuration
class OCRConfig:
    """OCR processing configuration"""
    USE_EASYOCR: bool = True
    ENABLE_VISUALIZATION: bool = True
    SAVE_PREPROCESSING_STEPS: bool = False
    UPSCALE_FACTOR: float = 2.0
    TRY_MULTIPLE_PSM: bool = False
    USE_REGION_BASED: bool = True
    MIN_CONFIDENCE: int = 70

    # EasyOCR Settings
    EASYOCR_LANGUAGES: List[str] = ['en']
    EASYOCR_GPU: bool = False

# CSV Export Configuration
class CSVConfig:
    """CSV export configuration"""
    FIELDNAMES: List[str] = [
        'image_name',
        'name',
        'dob',
        'driving_license_number',
        'processing_time_sec',
        'status',
        'error_message'
    ]

# Logging Configuration
class LogConfig:
    """Logging configuration"""
    LEVEL: str = os.getenv('LOG_LEVEL', 'INFO')
    FORMAT: str = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    FILE: Path = LOGS_DIR / 'dl_extractor.log'
    MAX_BYTES: int = 10 * 1024 * 1024  # 10MB
    BACKUP_COUNT: int = 5

# File Processing Configuration
class ProcessingConfig:
    """File processing configuration"""
    SUPPORTED_EXTENSIONS: set = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}
    MAX_WORKERS: int = 4
    TIMEOUT_SECONDS: int = 300  # 5 minutes per image


# Name Extraction Configuration
class NameExtractionConfig:
    """Configuration for name extraction from driving licenses"""

    # Distance thresholds (in pixels) for name label proximity
    # These values work with upscaled images (typically 3x)
    NAME_LABEL_MAX_DISTANCE: int = 150  # Max distance from "Name" label for multi-word names
    NAME_COMBINE_MAX_DISTANCE: int = 120  # Max distance for combining split name parts

    # Confidence thresholds
    MIN_NAME_CONFIDENCE: int = 50  # Minimum OCR confidence for name candidates
    MIN_SINGLE_WORD_CONFIDENCE: int = 60  # Minimum confidence for single-word name parts

    # Name validation
    MIN_NAME_LENGTH: int = 4  # Minimum total characters for a valid name
    MIN_SINGLE_WORD_NAME_LENGTH: int = 5  # Minimum chars for single-word names
    MIN_ALPHABETIC_RATIO: float = 0.85  # Minimum ratio of alphabetic chars (excluding spaces)
    MAX_CONSECUTIVE_CONSONANTS: int = 5  # Max consecutive consonants allowed

    # Spatial grouping
    SAME_LINE_Y_THRESHOLD: int = 50  # Max vertical distance to consider words on same line
