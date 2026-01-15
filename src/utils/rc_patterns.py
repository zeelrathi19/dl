"""
RC (Registration Certificate) Patterns and Validation Utilities

This module provides regex patterns and validation functions specific to
RC (Registration Certificate) field extraction.
"""

import re
from typing import Optional, List, Tuple
from src.config import RCExtractionConfig


# Registration Number Patterns
# Format: StateCode(2 letters) + RTO(2 digits) + Series(1-2 letters) + Serial(4 digits)
# Examples: GJ39CB7570, MH12AB1234, DL3CAF1234

REGN_NUMBER_PATTERNS = [
    # Pattern 1: GJ39CB7570 (State+RTO+Letters+Digits, no separators)
    re.compile(r'\b([A-Z]{2})(\d{2})([A-Z]{1,2})(\d{4})\b'),

    # Pattern 2: MH-12-AB-1234 or MH 12 AB 1234 (with separators)
    re.compile(r'\b([A-Z]{2})[-\s]?(\d{2})[-\s]?([A-Z]{1,2})[-\s]?(\d{4})\b'),

    # Pattern 3: DL3CAF1234 (Some states have single digit RTO)
    re.compile(r'\b([A-Z]{2})(\d{1,2})([A-Z]{2,3})(\d{4})\b'),

    # Pattern 4: With spaces/hyphens anywhere
    re.compile(r'\b([A-Z]{2})\s*(\d{2})\s*([A-Z]{1,2})\s*(\d{4})\b'),

    # Pattern 5: Loose pattern for badly spaced text
    re.compile(r'([A-Z]{2})[\s\-]*(\d{1,2})[\s\-]*([A-Z]{1,3})[\s\-]*(\d{4,5})'),
]


def validate_registration_number(regn_no: str) -> bool:
    """
    Validate RC registration number format.

    Args:
        regn_no: Registration number to validate

    Returns:
        True if valid, False otherwise
    """
    if not regn_no:
        return False

    # Clean the number
    clean = regn_no.replace('-', '').replace(' ', '').replace('.', '').upper()

    # Length check
    if len(clean) < RCExtractionConfig.MIN_REGN_NUMBER_LENGTH or \
       len(clean) > RCExtractionConfig.MAX_REGN_NUMBER_LENGTH:
        return False

    # Must start with valid state code (2 letters)
    if not re.match(r'^[A-Z]{2}', clean):
        return False

    # Extract state code
    state_code = clean[:2]
    if state_code not in RCExtractionConfig.VALID_STATE_CODES:
        return False

    # Must contain digits (at least 4 digits for serial number)
    if not re.search(r'\d{4,}', clean):
        return False

    # Must have letters after state code
    if not re.search(r'^[A-Z]{2}\d+[A-Z]', clean):
        return False

    return True


def extract_state_code_from_regn(regn_no: str) -> Optional[str]:
    """
    Extract state code from registration number.

    Args:
        regn_no: Registration number

    Returns:
        State code (2 letters) or None
    """
    if not regn_no:
        return None

    clean = regn_no.upper().strip()
    match = re.match(r'^([A-Z]{2})', clean)

    if match:
        state_code = match.group(1)
        if state_code in RCExtractionConfig.VALID_STATE_CODES:
            return state_code

    return None


def format_registration_number(groups: Tuple[str, ...]) -> str:
    """
    Format registration number with hyphens.

    Args:
        groups: Tuple of (StateCode, RTO, Letters, Digits) from regex match

    Returns:
        Formatted registration number (e.g., GJ-39-CB-7570)
    """
    if len(groups) >= 4:
        return f"{groups[0]}-{groups[1]}-{groups[2]}-{groups[3]}"
    return ''.join(groups)


def correct_regn_number_ocr(text: str) -> str:
    """
    Apply RC-specific OCR corrections to registration number.

    Corrections are applied intelligently:
    - First 2 chars (state code): Keep as letters
    - Next 2 chars (RTO): Only digits
    - Next 1-2 chars: Letters (series)
    - Last 4 chars: Only digits (serial)

    Args:
        text: Text to correct

    Returns:
        Corrected text
    """
    if not text or len(text) < 8:
        return text

    corrected = text.upper()

    # Common OCR confusions
    letter_to_digit = {
        'O': '0', 'o': '0',
        'I': '1', 'i': '1', 'l': '1', 'L': '1',
        'S': '5', 's': '5',
        'B': '8', 'b': '8',
        'Z': '2', 'z': '2',
        'G': '6', 'g': '6'
    }

    digit_to_letter = {
        '0': 'O',
        '1': 'I',
        '5': 'S',
        '8': 'B',
        '2': 'Z'
    }

    # Convert to list for easier manipulation
    chars = list(corrected)

    # Try to identify sections
    # State code (first 2): should be letters
    for i in range(min(2, len(chars))):
        if chars[i] in digit_to_letter:
            chars[i] = digit_to_letter[chars[i]]

    # RTO (next 2): should be digits
    if len(chars) >= 4:
        for i in range(2, 4):
            if chars[i] in letter_to_digit:
                chars[i] = letter_to_digit[chars[i]]

    # Series (next 1-2): should be letters - leave as is

    # Serial (last 4): should be digits
    if len(chars) >= 4:
        for i in range(len(chars) - 4, len(chars)):
            if i >= 0 and chars[i] in letter_to_digit:
                chars[i] = letter_to_digit[chars[i]]

    return ''.join(chars)


def is_valid_chassis_number(chassis_no: str) -> bool:
    """
    Validate chassis/VIN number.

    Args:
        chassis_no: Chassis number to validate

    Returns:
        True if valid, False otherwise
    """
    if not chassis_no:
        return False

    clean = chassis_no.replace(' ', '').replace('-', '').upper()

    # Length check (VIN standard is 17 chars, but can vary)
    min_len, max_len = RCExtractionConfig.CHASSIS_NUMBER_LENGTH_RANGE
    if len(clean) < min_len or len(clean) > max_len:
        return False

    # Must be alphanumeric
    if not re.match(r'^[A-Z0-9]+$', clean):
        return False

    # Must contain both letters and digits
    has_letters = bool(re.search(r'[A-Z]', clean))
    has_digits = bool(re.search(r'\d', clean))

    if not (has_letters and has_digits):
        return False

    return True


def is_valid_engine_number(engine_no: str) -> bool:
    """
    Validate engine/motor number.

    Args:
        engine_no: Engine number to validate

    Returns:
        True if valid, False otherwise
    """
    if not engine_no:
        return False

    clean = engine_no.replace(' ', '').replace('-', '').upper()

    # Length check
    min_len, max_len = RCExtractionConfig.ENGINE_NUMBER_LENGTH_RANGE
    if len(clean) < min_len or len(clean) > max_len:
        return False

    # Must be alphanumeric
    if not re.match(r'^[A-Z0-9]+$', clean):
        return False

    # Must contain both letters and digits
    has_letters = bool(re.search(r'[A-Z]', clean))
    has_digits = bool(re.search(r'\d', clean))

    if not (has_letters and has_digits):
        return False

    return True


def normalize_vehicle_class(vehicle_class: str) -> str:
    """
    Normalize vehicle class value.

    Args:
        vehicle_class: Vehicle class text

    Returns:
        Normalized vehicle class
    """
    if not vehicle_class:
        return vehicle_class

    normalized = vehicle_class.upper().strip()

    # Common variations
    replacements = {
        'MOTOR CYCLE': 'M-CYCLE',
        'MOTORCYCLE': 'M-CYCLE',
        'M CYCLE': 'M-CYCLE',
        'TWO WHEELER': '2W',
        '2 WHEELER': '2W',
        'FOUR WHEELER': '4W',
        '4 WHEELER': '4W',
        'LIGHT MOTOR VEHICLE': 'LMV',
        'HEAVY MOTOR VEHICLE': 'HMV',
    }

    for old, new in replacements.items():
        if old in normalized:
            normalized = normalized.replace(old, new)

    return normalized.strip()


def normalize_fuel_type(fuel_type: str) -> str:
    """
    Normalize fuel type value.

    Args:
        fuel_type: Fuel type text

    Returns:
        Normalized fuel type
    """
    if not fuel_type:
        return fuel_type

    normalized = fuel_type.upper().strip()

    # Common variations
    replacements = {
        'PURE E V': 'PURE EV',
        'PURE-EV': 'PURE EV',
        'BATTERY OPERATED': 'ELECTRIC',
        'E-RICKSHAW': 'ELECTRIC',
    }

    for old, new in replacements.items():
        if old in normalized:
            normalized = normalized.replace(old, new)

    return normalized.strip()


def extract_pin_code_from_address(address: str) -> Optional[str]:
    """
    Extract PIN code from address.

    Args:
        address: Address text

    Returns:
        6-digit PIN code or None
    """
    if not address:
        return None

    # Look for 6-digit PIN code
    match = re.search(r'\b(\d{6})\b', address)
    if match:
        return match.group(1)

    return None
