#!/usr/bin/env python3
"""
Simple script to extract name, DOB, and driving license number using EasyOCR only
"""

import json
from pathlib import Path
from src.core.extractor import DrivingLicenseExtractor


def extract_dl_info(image_path: str):
    """
    Extract name, DOB, and driving license number from a driving license image.

    Args:
        image_path: Path to the driving license image

    Returns:
        Dictionary with name, dob, and driving_license_number
    """
    print(f"Processing: {image_path}")
    print("-" * 60)

    # Initialize extractor with EasyOCR enabled
    extractor = DrivingLicenseExtractor(
        enable_visualization=True,
        output_dir="output",
        annotated_dir="output/annotated",
        save_preprocessing_steps=True,
        debug_dir="output/debug",
        use_easyocr=True  # Use EasyOCR instead of Tesseract
    )

    # Extract data from image
    result = extractor.extract(
        image_path,
        try_multiple_psm=False,  # Not needed for EasyOCR
        use_region_based=True,   # Use region-based extraction for better results
        upscale_factor=2.0
    )

    # Get structured fields
    structured = result.get('structured_fields', {})

    print("\n" + "=" * 60)
    print("EXTRACTED INFORMATION")
    print("=" * 60)
    print(f"Name:                   {structured.get('name', 'Not found')}")
    print(f"Date of Birth:          {structured.get('dob', 'Not found')}")
    print(f"Driving License Number: {structured.get('driving_license_number', 'Not found')}")
    print("=" * 60)

    print(f"\n✓ Full JSON output saved to: {result['json_output_path']}")
    if 'annotated_image_path' in result:
        print(f"✓ Annotated image saved to: {result['annotated_image_path']}")

    return structured


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python run_easyocr.py <image_path>")
        print("\nExample:")
        print("  python run_easyocr.py dl1.jpg")
        sys.exit(1)

    image_path = sys.argv[1]

    if not Path(image_path).exists():
        print(f"Error: Image file not found: {image_path}")
        sys.exit(1)

    try:
        result = extract_dl_info(image_path)

        # Save simplified output
        simplified_output = {
            "name": result.get('name'),
            "dob": result.get('dob'),
            "driving_license_number": result.get('driving_license_number')
        }

        output_file = "output.json"
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(simplified_output, f, indent=2, ensure_ascii=False)

        print(f"✓ Simplified output saved to: {output_file}")

    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
