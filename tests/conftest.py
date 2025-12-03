"""
Pytest configuration and shared fixtures
"""

import pytest
from pathlib import Path
import tempfile
import shutil
from PIL import Image
import numpy as np


@pytest.fixture(scope="session")
def test_data_dir():
    """Get the test data directory"""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def temp_dir():
    """Create a temporary directory for test outputs"""
    temp_path = tempfile.mkdtemp()
    yield Path(temp_path)
    shutil.rmtree(temp_path, ignore_errors=True)


@pytest.fixture
def sample_image(temp_dir):
    """Create a sample test image"""
    # Create a simple test image (white background with black text)
    img = Image.new('RGB', (800, 600), color='white')
    img_path = temp_dir / "test_image.jpg"
    img.save(img_path)
    return img_path


@pytest.fixture
def invalid_image(temp_dir):
    """Create an invalid/corrupted image file"""
    img_path = temp_dir / "invalid.jpg"
    with open(img_path, 'w') as f:
        f.write("This is not an image")
    return img_path


@pytest.fixture
def small_image(temp_dir):
    """Create an image that's too small"""
    img = Image.new('RGB', (10, 10), color='white')
    img_path = temp_dir / "small.jpg"
    img.save(img_path)
    return img_path


@pytest.fixture
def large_image(temp_dir):
    """Create an image that's too large"""
    img = Image.new('RGB', (15000, 15000), color='white')
    img_path = temp_dir / "large.jpg"
    img.save(img_path)
    return img_path
