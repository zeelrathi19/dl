#!/usr/bin/env python3
"""
Batch process driving license images and save results to CSV.
Appends to existing CSV and skips already processed images.
"""

import csv
import time
from pathlib import Path
from src.core.extractor import DrivingLicenseExtractor


def batch_process_to_csv(input_folder: str = "input", csv_file: str = "results.csv"):
    """
    Process all images in input folder and append results to CSV.
    Skips images that have already been processed.

    Args:
        input_folder: Path to folder containing driving license images
        csv_file: Output CSV file path (will be created or appended to)
    """
    input_path = Path(input_folder)

    if not input_path.exists() or not input_path.is_dir():
        print(f"Error: Directory not found: {input_folder}")
        return

    # Find all image files
    image_extensions = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}
    all_image_files = sorted([
        f for f in input_path.iterdir()
        if f.is_file() and f.suffix.lower() in image_extensions
    ])

    if not all_image_files:
        print(f"Error: No image files found in {input_folder}")
        return

    print(f"Found {len(all_image_files)} image(s) in {input_folder}")
    print("=" * 80)

    # Initialize CSV file with headers (only if it doesn't exist)
    fieldnames = ['image_name', 'name', 'dob', 'driving_license_number', 'processing_time_sec']

    csv_path = Path(csv_file)
    csv_exists = csv_path.exists()

    if csv_exists:
        print(f"✓ CSV file exists, will append to: {csv_file}")
    else:
        # Create new CSV with headers
        with open(csv_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            f.flush()
        print(f"✓ CSV file created: {csv_file}")

    # Process all images (no filtering)
    image_files = all_image_files
    print(f"✓ {len(image_files)} images to process")
    print("=" * 80)

    # Initialize extractor once
    extractor = DrivingLicenseExtractor(
        enable_visualization=True,
        output_dir="output",
        annotated_dir="output/annotated",
        save_preprocessing_steps=True,  # Enable to debug OCR issues
        use_easyocr=True
    )

    # Process each new image
    for i, image_path in enumerate(image_files, 1):
        print(f"\n[{i}/{len(image_files)}] Processing: {image_path.name}")
        print("-" * 80)

        start_time = time.time()

        try:
            # Extract data from image with optimized parameters
            result = extractor.extract(
                str(image_path),
                try_multiple_psm=True,  # Try multiple PSM modes for better accuracy
                use_region_based=True,
                upscale_factor=3.5  # Higher upscaling for better OCR (default in extractor)
            )

            # Calculate processing time
            processing_time = time.time() - start_time

            # Get structured fields
            structured = result.get('structured_fields', {})

            # Prepare row data
            row = {
                'image_name': image_path.name,
                'name': structured.get('name', ''),
                'dob': structured.get('dob', ''),
                'driving_license_number': structured.get('driving_license_number', ''),
                'processing_time_sec': f"{processing_time:.2f}"
            }

            # Append to CSV immediately
            with open(csv_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writerow(row)

            # Print results
            print(f"✓ Name:                   {row['name']}")
            print(f"✓ Date of Birth:          {row['dob']}")
            print(f"✓ Driving License Number: {row['driving_license_number']}")
            print(f"✓ Processing Time:        {row['processing_time_sec']} seconds")
            print(f"✓ Saved to CSV")

        except Exception as e:
            processing_time = time.time() - start_time

            # Save error row
            error_row = {
                'image_name': image_path.name,
                'name': 'ERROR',
                'dob': '',
                'driving_license_number': '',
                'processing_time_sec': f"{processing_time:.2f}"
            }

            with open(csv_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writerow(error_row)

            print(f"✗ Error: {e}")
            print(f"✗ Processing Time: {processing_time:.2f} seconds")

    print("\n" + "=" * 80)
    print("BATCH PROCESSING COMPLETE")
    print("=" * 80)
    print(f"✓ Processed {len(image_files)} images")
    print(f"✓ Results saved to: {csv_file}")
    print("=" * 80)


if __name__ == "__main__":
    import sys

    # Get input folder from command line or use default
    input_folder = sys.argv[1] if len(sys.argv) > 1 else "input"

    # Get CSV filename from command line or use default
    csv_file = sys.argv[2] if len(sys.argv) > 2 else "results.csv"

    print("\n" + "=" * 80)
    print("DRIVING LICENSE BATCH PROCESSOR - CSV OUTPUT")
    print("=" * 80)
    print(f"Input folder:  {input_folder}")
    print(f"CSV output:    {csv_file}")
    print("=" * 80)

    batch_process_to_csv(input_folder, csv_file)
