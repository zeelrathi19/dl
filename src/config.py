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


# RC Extraction Configuration
class RCExtractionConfig:
    """Configuration for RC (Registration Certificate) extraction"""

    # Valid state codes (35 Indian states/UTs)
    VALID_STATE_CODES: set = {
        'AN', 'AP', 'AR', 'AS', 'BR', 'CH', 'CG', 'DD', 'DL', 'DN', 'GA',
        'GJ', 'HP', 'HR', 'JH', 'JK', 'KA', 'KL', 'LA', 'LD', 'MH', 'ML',
        'MN', 'MP', 'MZ', 'NL', 'OD', 'OR', 'PB', 'PY', 'RJ', 'SK', 'TN',
        'TR', 'TS', 'UK', 'UP', 'WB'
    }

    # Registration number validation
    MIN_REGN_NUMBER_LENGTH: int = 8
    MAX_REGN_NUMBER_LENGTH: int = 12
    REGN_NO_LABEL_DISTANCE: int = 200  # pixels (upscaled image)

    # Owner name extraction
    OWNER_NAME_LABEL_DISTANCE: int = 250  # Increased to handle larger distance between label and value
    MIN_OWNER_NAME_LENGTH: int = 3
    MAX_OWNER_NAME_LENGTH: int = 100
    MIN_NAME_CONFIDENCE: int = 50
    NAME_COMBINE_MAX_DISTANCE: int = 120
    MIN_ALPHABETIC_RATIO: float = 0.85

    # Vehicle field extraction
    VEHICLE_FIELD_LABEL_DISTANCE: int = 100

    # Chassis/Engine number
    CHASSIS_NUMBER_LENGTH_RANGE: tuple = (10, 20)  # Min/max characters
    ENGINE_NUMBER_LENGTH_RANGE: tuple = (6, 25)  # Engine numbers can be as short as 6-7 chars

    # Common vehicle makes
    COMMON_VEHICLE_MAKES: set = {
        'MARUTI', 'SUZUKI', 'MARUTI SUZUKI', 'HYUNDAI', 'TATA', 'MAHINDRA',
        'HONDA', 'TOYOTA', 'FORD', 'CHEVROLET', 'VOLKSWAGEN', 'RENAULT',
        'NISSAN', 'SKODA', 'KIA', 'MG', 'JEEP', 'FIAT', 'DATSUN',
        'BAJAJ', 'TVS', 'HERO', 'ROYAL ENFIELD', 'YAMAHA', 'KAWASAKI',
        'HONDA MOTORCYCLES', 'ATHER', 'REVOLT', 'OLA', 'ELECTRIC'
    }

    # Vehicle class values
    COMMON_VEHICLE_CLASSES: set = {
        'MCWG', 'MCWOG', 'LMV', 'HMV', 'MGV', 'LGV',
        '2W', '4W', 'M-CYCLE', 'MOTORCYCLE', 'CAR',
        'SCOOTER', 'MOPED', 'TRANS', 'COMB', 'OMNI BUS',
        'MOTOR CAR', 'MOTORCAR', 'M CAR', 'MOTOR CYCLE',
        'THREE WHEELER', '3W', 'AUTO', 'AUTO RICKSHAW',
        'GOODS', 'PASSENGER', 'TAXI', 'TRUCK', 'BUS'
    }

    # Fuel types
    COMMON_FUEL_TYPES: set = {
        'PETROL', 'DIESEL', 'CNG', 'LPG', 'ELECTRIC',
        'PURE EV', 'BATTERY', 'HYBRID', 'BIO-DIESEL',
        'E-RICKSHAW', 'BATTERY OPERATED'
    }

    # Company name patterns
    COMPANY_SUFFIXES: set = {
        'PVT LTD', 'PRIVATE LIMITED', 'LIMITED', 'LTD', 'PVT',
        'COMPANY', 'CO', 'CORPORATION', 'CORP', 'INC', 'LLC',
        'ENTERPRISES', 'MOTORS', 'INDUSTRIES', 'TRADING', 'SERVICES'
    }

    # Guardian label patterns
    GUARDIAN_LABELS: list = ['S/o', 'D/o', 'W/o', 's/o', 'd/o', 'w/o', 'S/O', 'D/O', 'W/O']

    # Address field
    ADDRESS_MAX_LINES: int = 4  # Maximum lines to combine for address
    ADDRESS_LABEL_DISTANCE: int = 200  # pixels

    # Date validation
    MIN_REGISTRATION_YEAR: int = 1950  # Earliest vehicle registration
    MAX_REGISTRATION_YEAR: int = 2026  # Current year

    # Spatial grouping
    SAME_LINE_Y_THRESHOLD: int = 50  # Max vertical distance to consider words on same line
