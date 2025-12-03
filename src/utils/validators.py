"""
Input validation utilities
"""

from pathlib import Path
from typing import Union

from ..config import ProcessingConfig


class ValidationError(Exception):
    """Custom validation error"""
    pass


def validate_image_path(image_path: Union[str, Path]) -> Path:
    """
    Validate image file path.

    Args:
        image_path: Path to image file

    Returns:
        Validated Path object

    Raises:
        ValidationError: If path is invalid
    """
    path = Path(image_path)

    if not path.exists():
        raise ValidationError(f"Image file not found: {image_path}")

    if not path.is_file():
        raise ValidationError(f"Path is not a file: {image_path}")

    if path.suffix.lower() not in ProcessingConfig.SUPPORTED_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file format: {path.suffix}. "
            f"Supported formats: {ProcessingConfig.SUPPORTED_EXTENSIONS}"
        )

    return path


def validate_directory(dir_path: Union[str, Path]) -> Path:
    """
    Validate directory path.

    Args:
        dir_path: Path to directory

    Returns:
        Validated Path object

    Raises:
        ValidationError: If directory is invalid
    """
    path = Path(dir_path)

    if not path.exists():
        raise ValidationError(f"Directory not found: {dir_path}")

    if not path.is_dir():
        raise ValidationError(f"Path is not a directory: {dir_path}")

    return path
