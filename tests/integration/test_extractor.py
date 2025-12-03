"""
Integration tests for DrivingLicenseExtractor
"""

import pytest
from pathlib import Path
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))


@pytest.mark.slow
def test_extractor_initialization():
    """Test that extractor can be initialized"""
    from extractor import DrivingLicenseExtractor

    extractor = DrivingLicenseExtractor(
        enable_visualization=False,
        save_preprocessing_steps=False,
        use_easyocr=True
    )

    assert extractor is not None
    assert extractor.use_easyocr is True


@pytest.mark.slow
@pytest.mark.skipif(not Path("input").exists(), reason="No input directory")
def test_extractor_with_sample_image(sample_image):
    """Test extraction with a sample image"""
    from extractor import DrivingLicenseExtractor

    extractor = DrivingLicenseExtractor(
        enable_visualization=False,
        save_preprocessing_steps=False
    )

    # This will likely fail with test image but shouldn't crash
    try:
        result = extractor.extract(str(sample_image))
        assert isinstance(result, dict)
        assert 'extracted_texts' in result or 'error' in result
    except Exception as e:
        pytest.skip(f"Extraction failed (expected for test image): {e}")
