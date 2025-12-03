#!/usr/bin/env python3
"""
Diagnostic script to analyze Date of Birth extraction
"""

import json
from pathlib import Path
from datetime import datetime

# Expected DOBs from user
EXPECTED_DOBS = {
    'dl7.jpeg': '25-11-1978',
    'dl_andamanandnicobar.jpeg': '24-07-1960',
    'dl_arunachalpradesh.jpeg': '12-01-2002',
    'dl_assam.jpeg': '01-03-1973',
    'dl_chandigarh.jpeg': '31-05-1973',
    'dl_chattisgarh.jpeg': '01-01-2002',
    'dl_damananddiu.jpeg': '18-08-1968',
    'dl_delhi.jpeg': '15-06-1966',
    'dl_gujarat.jpeg': '01-06-1972',
    'dl_haryana.jpeg': '10-08-2000',
    'dl_himachalpradesh.jpeg': '12-08-1990',
    'dl_madhyapradesh.jpeg': '03-02-1978',
    'dl_maharashtra.jpeg': '19-08-1969',
    'dl_manipur.jpeg': '01-01-1980',
    'dl_meghalaya.jpeg': '29-06-1985',
    'dl_mizoram.jpeg': '28-05-1982',
    'dl_punjab.jpeg': '25-05-1998',
    'dl_rajasthan.jpeg': '10-02-1971',
    'dl_sikkim.jpeg': '07-09-1987',
    'dl_tamilnadu.jpeg': '23-07-1961',
    'dl_tripura.jpeg': '04-09-1989',
    'dl_uttarakhand.jpeg': '09-08-1991',
    'dl_westbengal.jpeg': '03-08-2000',
}


def normalize_date(date_str):
    """Normalize date to DD-MM-YYYY format"""
    if not date_str:
        return None
    
    # Remove spaces
    date_str = date_str.replace(' ', '')
    
    # Try to parse various formats
    for fmt in ['%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y']:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime('%d-%m-%Y')
        except ValueError:
            continue
    
    return date_str


def find_dob_in_extracted_texts(extracted_texts, expected_dob):
    """Search for expected DOB in extracted texts"""
    expected_normalized = normalize_date(expected_dob)
    
    # Parse expected date
    try:
        exp_dt = datetime.strptime(expected_normalized, '%d-%m-%Y')
    except:
        return None, []
    
    found_dates = []
    
    for item in extracted_texts:
        text = item.get('text', '')
        orig_text = item.get('original_text', '')
        
        # Check both text and original_text for date patterns
        for t in [text, orig_text]:
            # Look for date pattern
            import re
            date_pattern = r'\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b'
            matches = re.findall(date_pattern, t)
            
            for match in matches:
                day, month, year = match
                try:
                    found_dt = datetime(int(year), int(month), int(day))
                    found_normalized = found_dt.strftime('%d-%m-%Y')
                    
                    found_dates.append({
                        'date': found_normalized,
                        'text': t,
                        'confidence': item.get('confidence', 0),
                        'matches_expected': found_normalized == expected_normalized
                    })
                except:
                    pass
    
    return expected_normalized, found_dates


def analyze_dl(image_name):
    """Analyze a single DL image for DOB"""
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
    extracted_dob = structured.get('dob', 'None')
    expected_dob = EXPECTED_DOBS.get(image_name, 'Unknown')
    
    # Normalize both dates for comparison
    extracted_normalized = normalize_date(extracted_dob) if extracted_dob != 'None' else None
    expected_normalized = normalize_date(expected_dob)
    
    # Find DOB in extracted texts
    _, found_dates = find_dob_in_extracted_texts(extracted_texts, expected_dob)
    
    # Check if extracted DOB matches expected
    match = extracted_normalized == expected_normalized if extracted_normalized else False
    
    return {
        'status': 'ANALYZED',
        'image': image_name,
        'expected_dob': expected_normalized,
        'extracted_dob': extracted_normalized,
        'match': match,
        'found_dates': found_dates,
        'total_dates_found': len(found_dates)
    }


def main():
    print("=" * 80)
    print("DRIVING LICENSE DOB EXTRACTION DIAGNOSTIC REPORT")
    print("=" * 80)
    print()
    
    results = []
    
    for image_name, expected_dob in EXPECTED_DOBS.items():
        result = analyze_dl(image_name)
        results.append(result)
        
        if result['status'] == 'NOT_PROCESSED':
            print(f"❌ {image_name}")
            print(f"   Status: {result['reason']}")
            print()
            continue
        
        match_symbol = "✅" if result['match'] else "❌"
        print(f"{match_symbol} {image_name}")
        print(f"   Expected DOB: {result['expected_dob']}")
        print(f"   Extracted DOB: {result['extracted_dob']}")
        
        if result['found_dates']:
            print(f"   Dates found in OCR ({len(result['found_dates'])} total):")
            for date_info in result['found_dates']:
                match_marker = "✓" if date_info['matches_expected'] else " "
                print(f"      {match_marker} {date_info['date']} (conf: {date_info['confidence']:.1f}%) - {date_info['text'][:40]}")
        else:
            print(f"   ⚠️  No dates found in OCR output")
        
        print()
    
    # Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)
    
    processed = [r for r in results if r['status'] == 'ANALYZED']
    matched = [r for r in processed if r['match']]
    has_dates = [r for r in processed if r['found_dates']]
    no_dates = [r for r in processed if not r['found_dates']]
    wrong_dob = [r for r in processed if r['extracted_dob'] and not r['match']]
    
    print(f"Total images: {len(EXPECTED_DOBS)}")
    print(f"Processed: {len(processed)}")
    print(f"Perfect DOB matches: {len(matched)} ({len(matched)/len(processed)*100:.1f}%)")
    print(f"Images with dates found: {len(has_dates)}")
    print(f"Images with NO dates found: {len(no_dates)}")
    print(f"Images with WRONG DOB extracted: {len(wrong_dob)}")
    print()
    
    if no_dates:
        print("IMAGES WITH NO DATES DETECTED:")
        print("-" * 80)
        for r in no_dates:
            print(f"  - {r['image']}: Expected {r['expected_dob']}")
        print()
    
    if wrong_dob:
        print("IMAGES WITH INCORRECT DOB:")
        print("-" * 80)
        for r in wrong_dob:
            print(f"  - {r['image']}: Expected {r['expected_dob']}, Got {r['extracted_dob']}")
        print()


if __name__ == "__main__":
    main()
