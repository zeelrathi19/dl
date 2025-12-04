#!/usr/bin/env python3
"""
Summarize batch processing results.
Displays a table of extracted Name, DOB, DL Number, and Processing Time from all processed images.
"""

import json
from pathlib import Path


def main():
    output_dir = Path('output')
    json_files = sorted(output_dir.glob('*_extracted.json'))

    if not json_files:
        print("No output files found. Run batch processing first:")
        print("  python main.py --batch input/")
        return

    # Print header
    print("=" * 115)
    print(f"{'Image':<30} {'Name':<25} {'DOB':<15} {'DL Number':<25} {'Time (s)':<10}")
    print("=" * 115)

    results = []
    total_time = 0.0

    for json_file in json_files:
        with open(json_file, 'r') as f:
            data = json.load(f)

        image_name = Path(data.get('image_path', json_file.stem)).name
        fields = data.get('structured_fields', {})
        processing_time = data.get('processing_time', 0.0)

        name = fields.get('name') or '-'
        dob = fields.get('dob') or '-'
        dl_number = fields.get('driving_license_number') or '-'

        results.append({
            'image': image_name,
            'name': name,
            'dob': dob,
            'dl_number': dl_number,
            'processing_time': processing_time
        })

        total_time += processing_time

        # Truncate long values for display
        image_display = (image_name[:27] + '...') if len(image_name) > 30 else image_name
        name_display = (name[:22] + '...') if len(name) > 25 else name
        dl_display = (dl_number[:22] + '...') if len(dl_number) > 25 else dl_number

        print(f"{image_display:<30} {name_display:<25} {dob:<15} {dl_display:<25} {processing_time:<10.2f}")

    print("=" * 115)
    print(f"Total images processed: {len(results)}")
    print(f"Total processing time: {total_time:.2f}s")
    if results:
        print(f"Average time per image: {total_time/len(results):.2f}s")

    # Count successful extractions
    names_found = sum(1 for r in results if r['name'] and r['name'] != '-')
    dobs_found = sum(1 for r in results if r['dob'] and r['dob'] != '-')
    dls_found = sum(1 for r in results if r['dl_number'] and r['dl_number'] != '-')

    print(f"\nExtraction Summary:")
    print(f"  Names extracted: {names_found}/{len(results)}")
    print(f"  DOBs extracted: {dobs_found}/{len(results)}")
    print(f"  DL Numbers extracted: {dls_found}/{len(results)}")


if __name__ == "__main__":
    main()
