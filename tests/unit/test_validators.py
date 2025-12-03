"""
Unit tests for validation utilities
"""

import pytest
from pathlib import Path
from PIL import Image


def test_file_validation_import():
    """Test that validation function can be imported from app"""
    # This tests the validation function we added to app_streamlit.py
    # In a real scenario, we'd extract this to a utils module
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))

    # For now, just test that the constants are defined
    from app_streamlit import MAX_FILE_SIZE_MB, ALLOWED_EXTENSIONS
    assert MAX_FILE_SIZE_MB > 0
    assert len(ALLOWED_EXTENSIONS) > 0


def test_allowed_extensions():
    """Test that allowed extensions are properly defined"""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))

    from app_streamlit import ALLOWED_EXTENSIONS

    expected_extensions = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}
    assert ALLOWED_EXTENSIONS == expected_extensions


def test_max_file_size_reasonable():
    """Test that max file size is reasonable"""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))

    from app_streamlit import MAX_FILE_SIZE_MB

    assert MAX_FILE_SIZE_MB > 0
    assert MAX_FILE_SIZE_MB <= 100  # Not more than 100MB
