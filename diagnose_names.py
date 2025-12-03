#!/usr/bin/env python3
"""
Diagnostic script to analyze why names are not being extracted
"""

import json
from pathlib import Path
import sys

# Expected names from user
EXPECTED_NAMES = {
    'dl7.jpeg': 'Kheta Ram',
    'dl_andamanandnicobar.jpeg': 'Ashique Ali',
    'dl_arunachalpradesh.jpeg': 'Subroto Dutta',
    'dl_assam.jpeg': 'Tapan Borah',
    'dl_chandigarh.jpeg': 'Kulwinder Singh',
    'dl_chattisgarh.jpeg': 'Hardik Patel',
    'dl_damananddiu.jpeg': 'Utpal N Mehta',
    'dl_delhi.jpeg': 'T vijaya Bharathi',
    'dl_gujarat.jpeg': 'Panchabhai Joghava',
    'dl_haryana.jpeg': 'Apurva Manchanda',
    'dl_himachalpradesh.jpeg': 'chunnilal',
    'dl_madhyapradesh.jpeg': 'Pramod',
    'dl_maharashtra.jpeg': 'Sagar Chaudhari',
    'dl_manipur.jpeg': 'Maibam Shitaljit Singh',
    'dl_meghalaya.jpeg': 'Rikynti Pyngrope',
    'dl_mizoram.jpeg': 'Vanlalghaka',
    'dl_odhissa.jpeg': 'Madhusmita Pradhan',
    'dl_punjab.jpeg': 'Lovedeep Singh',
    'dl_rajasthan.jpeg': 'Vinita Mathur',
    'dl_sikkim.jpeg': 'Nirmal Moktan',
    'dl_tamilnadu.jpeg': 'VR Kathirselvam',
    'dl_tripura.jpeg': 'Bitan Dhar',
    'dl_uttarakhand.jpeg': 'Ajay Kumar',
    'dl_westbengal.jpeg': 'Umanga Chaudhary',
}


def find_name_in_extracted_texts(extracted_texts, expected_name):
    """
    Search for expected name components in extracted texts
    """
    name_parts = expected_name.lower().split()
    found_parts = []
    missing_parts = []

    for part in name_parts:
        found = False
        for item in extracted_texts:
            orig_text = item.get('original_text', '').lower()
            text = item.get('text', '').lower()

            # Check if name part is in either text or original_text
            if part in orig_text or part in text or orig_text in part or text in part:
                found_parts.append({
                    'expected': part,
                    'found_text': item.get('text'),
                    'original_text': item.get('original_text'),
                    'confidence': item.get('confidence')
                })
                found = True
                break

        if not found:
            missing_parts.append(part)

    return found_parts, missing_parts


def analyze_dl(image_name):
    """
    Analyze a single DL image
    """
    output_file = Path('output') / f"{Path(image_name).stem}_extracted.json"

    if not output_file.exists():
        return {
            'status': 'NOT_PROCESSED',
            'reason': f'Output file not found: {output_file}'
        }

    with open(output_file, 'r') as f:
        data = json.load(f)

    extracted_texts = data.get('extracted_texts', [])
    structured = data.get('structured_fields', {})
    extracted_name = structured.get('name', 'None')
    expected_name = EXPECTED_NAMES.get(image_name, 'Unknown')

    # Find name components
    found_parts, missing_parts = find_name_in_extracted_texts(extracted_texts, expected_name)

    # Count high confidence detections
    high_conf_count = len([t for t in extracted_texts if t.get('confidence', 0) > 80])
    total_count = len(extracted_texts)

    return {
        'status': 'ANALYZED',
        'image': image_name,
        'expected_name': expected_name,
        'extracted_name': extracted_name,
        'match': extracted_name.lower() == expected_name.lower(),
        'found_parts': found_parts,
        'missing_parts': missing_parts,
        'total_detections': total_count,
        'high_confidence_detections': high_conf_count,
        'detection_quality': 'GOOD' if high_conf_count > 10 else 'POOR'
    }


def main():
    print("=" * 80)
    print("DRIVING LICENSE NAME EXTRACTION DIAGNOSTIC REPORT")
    print("=" * 80)
    print()

    results = []

    for image_name, expected_name in EXPECTED_NAMES.items():
        result = analyze_dl(image_name)
        results.append(result)

        if result['status'] == 'NOT_PROCESSED':
            print(f"❌ {image_name}")
            print(f"   Status: {result['reason']}")
            print()
            continue

        match_symbol = "✅" if result['match'] else "❌"
        print(f"{match_symbol} {image_name}")
        print(f"   Expected: {result['expected_name']}")
        print(f"   Extracted: {result['extracted_name']}")
        print(f"   Detections: {result['total_detections']} total, {result['high_confidence_detections']} high-confidence")
        print(f"   Quality: {result['detection_quality']}")

        if result['found_parts']:
            print(f"   ✓ Found parts:")
            for part in result['found_parts']:
                print(f"      - '{part['expected']}' → '{part['original_text']}' (conf: {part['confidence']:.1f}%)")

        if result['missing_parts']:
            print(f"   ✗ Missing parts: {', '.join(result['missing_parts'])}")

        print()

    # Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)

    processed = [r for r in results if r['status'] == 'ANALYZED']
    matched = [r for r in processed if r['match']]
    partially_found = [r for r in processed if r['found_parts'] and not r['match']]
    completely_missing = [r for r in processed if not r['found_parts']]
    poor_quality = [r for r in processed if r['detection_quality'] == 'POOR']

    print(f"Total images: {len(EXPECTED_NAMES)}")
    print(f"Processed: {len(processed)}")
    print(f"Perfect matches: {len(matched)} ({len(matched)/len(processed)*100:.1f}%)")
    print(f"Partially found: {len(partially_found)}")
    print(f"Completely missing: {len(completely_missing)}")
    print(f"Poor OCR quality: {len(poor_quality)}")
    print()

    # Root causes
    print("ROOT CAUSES:")
    print("-" * 80)

    if poor_quality:
        print(f"1. Poor OCR Quality ({len(poor_quality)} images):")
        for r in poor_quality[:5]:
            print(f"   - {r['image']}: Only {r['high_confidence_detections']} high-conf detections")

    if completely_missing:
        print(f"\n2. Names Not Detected ({len(completely_missing)} images):")
        for r in completely_missing[:5]:
            print(f"   - {r['image']}: '{r['expected_name']}' not found in OCR output")

    if partially_found:
        print(f"\n3. Partial Detection ({len(partially_found)} images):")
        for r in partially_found[:5]:
            missing = ', '.join(r['missing_parts'])
            print(f"   - {r['image']}: Missing '{missing}'")

    print()
    print("=" * 80)


if __name__ == "__main__":
    main()
