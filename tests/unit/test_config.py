"""
Unit tests for configuration module
"""

import pytest
import os
from pathlib import Path


def test_config_import():
    """Test that config module can be imported"""
    from config import config
    assert config is not None


def test_config_has_required_attributes():
    """Test that config has all required attributes"""
    from config import config

    required_attrs = [
        'APP_NAME', 'ENVIRONMENT', 'DEBUG', 'LOG_LEVEL',
        'MAX_FILE_SIZE_MB', 'ALLOWED_EXTENSIONS',
        'USE_EASYOCR', 'EASYOCR_GPU', 'OCR_TIMEOUT_SECONDS',
        'OUTPUT_DIR', 'LOGS_DIR'
    ]

    for attr in required_attrs:
        assert hasattr(config, attr), f"Config missing attribute: {attr}"


def test_config_types():
    """Test that config attributes have correct types"""
    from config import config

    assert isinstance(config.APP_NAME, str)
    assert isinstance(config.DEBUG, bool)
    assert isinstance(config.MAX_FILE_SIZE_MB, int)
    assert isinstance(config.MAX_WORKERS, int)
    assert isinstance(config.ALLOWED_EXTENSIONS, set)
    assert isinstance(config.OUTPUT_DIR, Path)


def test_config_values_are_reasonable():
    """Test that config values are within reasonable ranges"""
    from config import config

    assert config.MAX_FILE_SIZE_MB > 0
    assert config.MAX_FILE_SIZE_MB <= 100  # No more than 100MB
    assert config.MAX_WORKERS > 0
    assert config.MAX_WORKERS <= 32  # Reasonable worker limit
    assert config.OCR_TIMEOUT_SECONDS > 0
    assert len(config.ALLOWED_EXTENSIONS) > 0


def test_create_directories(temp_dir, monkeypatch):
    """Test that create_directories creates all required directories"""
    from config import Config

    # Create a test config with temp directories
    test_output = temp_dir / "output"
    test_logs = temp_dir / "logs"

    monkeypatch.setattr(Config, 'OUTPUT_DIR', test_output)
    monkeypatch.setattr(Config, 'LOGS_DIR', test_logs)

    Config.create_directories()

    assert test_output.exists()
    assert test_logs.exists()


def test_config_summary():
    """Test that get_config_summary returns a dictionary"""
    from config import Config

    summary = Config.get_config_summary()

    assert isinstance(summary, dict)
    assert 'environment' in summary
    assert 'debug' in summary
    assert 'log_level' in summary
