"""
Backward compatibility shim for extractor.py

This module maintains backward compatibility by re-exporting the DrivingLicenseExtractor
from its new location in src.core.extractor.

For new code, please import directly from: from src.core.extractor import DrivingLicenseExtractor
"""

import warnings
from src.core.extractor import DrivingLicenseExtractor

# Issue deprecation warning
warnings.warn(
    "Importing from 'extractor.py' is deprecated. "
    "Please use 'from src.core.extractor import DrivingLicenseExtractor' instead.",
    DeprecationWarning,
    stacklevel=2
)

__all__ = ['DrivingLicenseExtractor']