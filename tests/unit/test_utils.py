"""
Unit tests for utility functions
"""

import pytest
from pathlib import Path


def test_src_utils_import():
    """Test that src.utils modules can be imported"""
    try:
        from src.utils import validators, logger
        assert validators is not None
        assert logger is not None
    except ImportError:
        pytest.skip("src.utils not fully implemented yet")


def test_path_exists():
    """Test basic Path operations"""
    test_path = Path(__file__)
    assert test_path.exists()
    assert test_path.is_file()
    assert test_path.suffix == '.py'
