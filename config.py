"""
Centralized Configuration Management
Loads configuration from environment variables with sensible defaults.
"""

import os
from pathlib import Path
from typing import List
from dotenv import load_dotenv

# Load environment variables from .env file if it exists
load_dotenv()


class Config:
    """Base configuration class"""

    # Base paths
    BASE_DIR = Path(__file__).parent
    INPUT_DIR = BASE_DIR / os.getenv('INPUT_DIR', 'input')
    OUTPUT_DIR = BASE_DIR / os.getenv('OUTPUT_DIR', 'output')
    ANNOTATED_DIR = BASE_DIR / os.getenv('ANNOTATED_DIR', 'output/annotated')
    DEBUG_DIR = BASE_DIR / os.getenv('DEBUG_DIR', 'output/debug')
    LOGS_DIR = BASE_DIR / os.getenv('LOGS_DIR', 'logs')

    # Application
    APP_NAME = os.getenv('APP_NAME', 'DL OCR Extractor')
    ENVIRONMENT = os.getenv('ENVIRONMENT', 'development')
    DEBUG = os.getenv('DEBUG', 'false').lower() in ('true', '1', 'yes')
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')

    # Security
    MAX_FILE_SIZE_MB = int(os.getenv('MAX_FILE_SIZE_MB', '10'))
    ALLOWED_EXTENSIONS = set(
        ext.strip() for ext in os.getenv('ALLOWED_EXTENSIONS', '.jpg,.jpeg,.png,.bmp,.tiff,.tif').split(',')
    )

    # OCR Configuration
    USE_EASYOCR = os.getenv('USE_EASYOCR', 'true').lower() in ('true', '1', 'yes')
    EASYOCR_GPU = os.getenv('EASYOCR_GPU', 'false').lower() in ('true', '1', 'yes')
    OCR_TIMEOUT_SECONDS = int(os.getenv('OCR_TIMEOUT_SECONDS', '60'))
    MIN_CONFIDENCE = int(os.getenv('MIN_CONFIDENCE', '70'))
    UPSCALE_FACTOR = float(os.getenv('UPSCALE_FACTOR', '2.0'))

    # Processing
    ENABLE_VISUALIZATION = os.getenv('ENABLE_VISUALIZATION', 'true').lower() in ('true', '1', 'yes')
    SAVE_PREPROCESSING_STEPS = os.getenv('SAVE_PREPROCESSING_STEPS', 'false').lower() in ('true', '1', 'yes')
    TRY_MULTIPLE_PSM = os.getenv('TRY_MULTIPLE_PSM', 'false').lower() in ('true', '1', 'yes')
    MAX_WORKERS = int(os.getenv('MAX_WORKERS', '4'))

    # Streamlit
    STREAMLIT_SERVER_PORT = int(os.getenv('STREAMLIT_SERVER_PORT', '8501'))
    STREAMLIT_SERVER_ADDRESS = os.getenv('STREAMLIT_SERVER_ADDRESS', 'localhost')

    @classmethod
    def create_directories(cls):
        """Create necessary directories if they don't exist"""
        for dir_path in [cls.INPUT_DIR, cls.OUTPUT_DIR, cls.ANNOTATED_DIR, cls.DEBUG_DIR, cls.LOGS_DIR]:
            Path(dir_path).mkdir(parents=True, exist_ok=True)

    @classmethod
    def get_config_summary(cls) -> dict:
        """Get a summary of current configuration (for debugging)"""
        return {
            'environment': cls.ENVIRONMENT,
            'debug': cls.DEBUG,
            'log_level': cls.LOG_LEVEL,
            'use_easyocr': cls.USE_EASYOCR,
            'easyocr_gpu': cls.EASYOCR_GPU,
            'max_file_size_mb': cls.MAX_FILE_SIZE_MB,
            'ocr_timeout': cls.OCR_TIMEOUT_SECONDS,
            'max_workers': cls.MAX_WORKERS,
        }


class DevelopmentConfig(Config):
    """Development configuration"""
    DEBUG = True
    LOG_LEVEL = 'DEBUG'
    SAVE_PREPROCESSING_STEPS = True


class ProductionConfig(Config):
    """Production configuration"""
    DEBUG = False
    LOG_LEVEL = 'INFO'
    SAVE_PREPROCESSING_STEPS = False


class TestingConfig(Config):
    """Testing configuration"""
    DEBUG = True
    LOG_LEVEL = 'DEBUG'
    ENABLE_VISUALIZATION = False


# Select configuration based on environment
config_map = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
}

# Get configuration based on ENVIRONMENT variable
config = config_map.get(os.getenv('ENVIRONMENT', 'development').lower(), Config)

# Create directories on import
config.create_directories()
