"""
Registration Certificate (RC) OCR Text Extractor Module

This module provides functionality to extract text from RC (vehicle registration certificate) images
using pytesseract and EasyOCR with comprehensive preprocessing and field extraction.
"""

import os
import re
import logging
import time
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from datetime import datetime
import cv2
import numpy as np
from PIL import Image
import pytesseract
from pytesseract import Output
import easyocr

# Import RC extraction config and EasyOCR cache from DL extractor
from src.config import RCExtractionConfig
from src.core.extractor import EasyOCRCache, check_gpu_available

# Setup logging for RC extractor module
Path('logs').mkdir(exist_ok=True)

# Create RC extractor logger
rc_logger = logging.getLogger('rc_extractor')
rc_logger.setLevel(logging.INFO)
rc_logger.propagate = False

# Only add handler if not already present
if not rc_logger.handlers:
    file_handler = logging.FileHandler('logs/rc_extractor.log', mode='a')
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    )
    rc_logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter('%(levelname)s: %(message)s')
    )
    rc_logger.addHandler(console_handler)

logger = rc_logger


class RCExtractor:
    """
    Registration Certificate (RC) text extractor using OCR.

    Extracts 10 fields from RC images:
    1. Registration Number
    2. Date of Registration
    3. Registration Validity
    4. Chassis Number
    5. Engine/Motor Number
    6. Owner Name
    7. Guardian Name (S/o, D/o, W/o)
    8. Address
    9. Vehicle Class
    10. Fuel Type
    """

    def __init__(self, enable_visualization: bool = True, use_easyocr: bool = True,
                 use_gpu: Optional[bool] = None, save_preprocessing_steps: bool = False):
        """
        Initialize RCExtractor.

        Args:
            enable_visualization: Whether to save annotated images
            use_easyocr: Whether to use EasyOCR (True) or only Pytesseract (False)
            use_gpu: Whether to use GPU for EasyOCR. None = auto-detect
            save_preprocessing_steps: Whether to save intermediate preprocessing images
        """
        self.enable_visualization = enable_visualization
        self.use_easyocr = use_easyocr
        self.save_preprocessing_steps = save_preprocessing_steps

        # GPU detection
        if use_gpu is None:
            self.use_gpu = check_gpu_available()
        else:
            self.use_gpu = use_gpu

        # Initialize EasyOCR reader using singleton cache
        if self.use_easyocr:
            self.reader = EasyOCRCache.get_reader(use_gpu=self.use_gpu)
            logger.info(f"RCExtractor initialized with EasyOCR (GPU: {self.use_gpu})")
        else:
            self.reader = None
            logger.info("RCExtractor initialized with Pytesseract only")

        # Create output directories
        Path('output/annotated').mkdir(parents=True, exist_ok=True)
        Path('output/debug').mkdir(parents=True, exist_ok=True)

    def preprocess_image(self, image: np.ndarray, image_name: str = "image",
                        save_steps: bool = False) -> np.ndarray:
        """
        Preprocess image for better OCR accuracy.

        Args:
            image: Input image as numpy array
            image_name: Name for saving debug images
            save_steps: Whether to save intermediate steps

        Returns:
            Preprocessed image
        """
        debug_dir = Path('output/debug')

        # Step 1: Convert to grayscale if needed
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()

        if save_steps:
            cv2.imwrite(str(debug_dir / f"{image_name}_01_gray.jpg"), gray)

        # Step 2: Noise reduction with Gaussian blur
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        if save_steps:
            cv2.imwrite(str(debug_dir / f"{image_name}_02_blurred.jpg"), blurred)

        # Step 3: CLAHE (Contrast Limited Adaptive Histogram Equalization)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(blurred)
        if save_steps:
            cv2.imwrite(str(debug_dir / f"{image_name}_03_clahe.jpg"), enhanced)

        # Step 4: Adaptive thresholding
        thresh = cv2.adaptiveThreshold(
            enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 11, 2
        )
        if save_steps:
            cv2.imwrite(str(debug_dir / f"{image_name}_04_thresh.jpg"), thresh)

        # Step 5: Morphological operations to clean up
        kernel = np.ones((2, 2), np.uint8)
        cleaned = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
        if save_steps:
            cv2.imwrite(str(debug_dir / f"{image_name}_05_cleaned.jpg"), cleaned)

        return cleaned

    def upscale_image(self, image: np.ndarray, scale_factor: float = 2.0) -> np.ndarray:
        """
        Upscale image for better OCR on small text.

        Args:
            image: Input image
            scale_factor: Scale multiplier

        Returns:
            Upscaled image
        """
        height, width = image.shape[:2]
        new_width = int(width * scale_factor)
        new_height = int(height * scale_factor)
        return cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_CUBIC)

    def _extract_with_easyocr(self, image: np.ndarray) -> List[Dict]:
        """
        Extract text using EasyOCR.

        Args:
            image: Input image

        Returns:
            List of extracted text items with bbox and confidence
        """
        if self.reader is None:
            return []

        results = self.reader.readtext(image)
        extracted = []

        for (bbox, text, confidence) in results:
            # Convert bbox to [x, y, w, h] format
            x_coords = [p[0] for p in bbox]
            y_coords = [p[1] for p in bbox]
            x = int(min(x_coords))
            y = int(min(y_coords))
            w = int(max(x_coords) - x)
            h = int(max(y_coords) - y)

            extracted.append({
                'bbox': [x, y, w, h],
                'text': text.strip(),
                'confidence': confidence * 100  # Convert to percentage
            })

        return extracted

    def _extract_with_pytesseract(self, image: np.ndarray) -> List[Dict]:
        """
        Extract text using Pytesseract.

        Args:
            image: Input image

        Returns:
            List of extracted text items with bbox and confidence
        """
        data = pytesseract.image_to_data(image, output_type=Output.DICT)
        extracted = []

        n_boxes = len(data['text'])
        for i in range(n_boxes):
            text = data['text'][i].strip()
            conf = int(data['conf'][i])

            if text and conf > 0:
                extracted.append({
                    'bbox': [data['left'][i], data['top'][i],
                            data['width'][i], data['height'][i]],
                    'text': text,
                    'confidence': conf
                })

        return extracted

    def _correct_ocr_text(self, text: str) -> str:
        """
        Apply common OCR corrections.

        Args:
            text: Raw OCR text

        Returns:
            Corrected text
        """
        # Common OCR misreads for alphanumeric strings
        corrections = {
            'O': '0', 'o': '0',
            'I': '1', 'l': '1',
            'S': '5', 's': '5',
            'B': '8',
            'Z': '2', 'z': '2',
            'G': '6',
        }

        # Only apply to alphanumeric sequences that look like IDs
        if re.match(r'^[A-Z0-9\-\s]+$', text, re.IGNORECASE):
            result = []
            for char in text:
                if char.upper() in corrections and char.isalpha():
                    # Check context - only correct if surrounded by numbers
                    result.append(char)  # Keep original for now
                else:
                    result.append(char)
            return ''.join(result)

        return text

    def _deduplicate_extracted_texts(self, texts: List[Dict]) -> List[Dict]:
        """
        Remove duplicate text entries based on overlap.

        Args:
            texts: List of extracted text items

        Returns:
            Deduplicated list
        """
        if not texts:
            return []

        # Sort by confidence descending
        sorted_texts = sorted(texts, key=lambda x: x.get('confidence', 0), reverse=True)
        unique = []

        for item in sorted_texts:
            is_duplicate = False
            item_text = item['text'].lower().strip()

            for existing in unique:
                existing_text = existing['text'].lower().strip()
                # Check text similarity
                if item_text == existing_text:
                    is_duplicate = True
                    break
                # Check bbox overlap
                if self._bbox_overlap(item['bbox'], existing['bbox']) > 0.5:
                    is_duplicate = True
                    break

            if not is_duplicate:
                unique.append(item)

        return unique

    def _bbox_overlap(self, bbox1: List[int], bbox2: List[int]) -> float:
        """
        Calculate IoU overlap between two bboxes.

        Args:
            bbox1, bbox2: Bounding boxes as [x, y, w, h]

        Returns:
            IoU value between 0 and 1
        """
        x1, y1, w1, h1 = bbox1
        x2, y2, w2, h2 = bbox2

        # Calculate intersection
        xi1 = max(x1, x2)
        yi1 = max(y1, y2)
        xi2 = min(x1 + w1, x2 + w2)
        yi2 = min(y1 + h1, y2 + h2)

        if xi2 <= xi1 or yi2 <= yi1:
            return 0.0

        inter_area = (xi2 - xi1) * (yi2 - yi1)
        bbox1_area = w1 * h1
        bbox2_area = w2 * h2
        union_area = bbox1_area + bbox2_area - inter_area

        if union_area == 0:
            return 0.0

        return inter_area / union_area

    def _group_and_combine_texts(self, texts: List[Dict]) -> List[Dict]:
        """
        Group nearby texts that likely belong together.

        Args:
            texts: List of extracted text items

        Returns:
            Grouped text items
        """
        if not texts:
            return []

        # Sort by y-coordinate, then x-coordinate
        sorted_texts = sorted(texts, key=lambda x: (x['bbox'][1], x['bbox'][0]))

        grouped = []
        current_group = [sorted_texts[0]]

        for item in sorted_texts[1:]:
            last_item = current_group[-1]
            last_bbox = last_item['bbox']
            curr_bbox = item['bbox']

            # Check if items are on same line (y-coordinates close)
            y_diff = abs(curr_bbox[1] - last_bbox[1])
            line_height = max(last_bbox[3], curr_bbox[3])

            # Check horizontal distance
            x_gap = curr_bbox[0] - (last_bbox[0] + last_bbox[2])

            if y_diff < line_height * 0.5 and x_gap < line_height * 2:
                current_group.append(item)
            else:
                # Save current group and start new one
                if current_group:
                    grouped.append(self._merge_group(current_group))
                current_group = [item]

        # Don't forget last group
        if current_group:
            grouped.append(self._merge_group(current_group))

        return grouped

    def _merge_group(self, group: List[Dict]) -> Dict:
        """
        Merge a group of text items into one.

        Args:
            group: List of text items to merge

        Returns:
            Merged text item
        """
        if len(group) == 1:
            return group[0]

        # Combine texts
        combined_text = ' '.join(item['text'] for item in group)

        # Calculate merged bbox
        x_min = min(item['bbox'][0] for item in group)
        y_min = min(item['bbox'][1] for item in group)
        x_max = max(item['bbox'][0] + item['bbox'][2] for item in group)
        y_max = max(item['bbox'][1] + item['bbox'][3] for item in group)

        # Average confidence
        avg_conf = sum(item.get('confidence', 0) for item in group) / len(group)

        return {
            'bbox': [x_min, y_min, x_max - x_min, y_max - y_min],
            'text': combined_text,
            'confidence': avg_conf
        }

    def draw_bounding_boxes(self, image: np.ndarray, texts: List[Dict],
                           output_path: str) -> None:
        """
        Draw bounding boxes and text labels on image.

        Args:
            image: Input image
            texts: List of text items with bboxes
            output_path: Path to save annotated image
        """
        annotated = image.copy()
        if len(annotated.shape) == 2:
            annotated = cv2.cvtColor(annotated, cv2.COLOR_GRAY2BGR)

        for item in texts:
            x, y, w, h = item['bbox']
            text = item['text'][:30]  # Truncate long text
            conf = item.get('confidence', 0)

            # Draw rectangle
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 255, 0), 2)

            # Draw text label
            label = f"{text} ({conf:.0f}%)"
            cv2.putText(annotated, label, (x, y - 5),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)

        cv2.imwrite(output_path, annotated)

    # ==================== Field Extraction Methods ====================

    def find_label_in_texts(self, texts: List[Dict], keywords: List[str]) -> Optional[Dict]:
        """
        Find a label item in texts matching any of the keywords.

        Args:
            texts: List of extracted text items
            keywords: List of keywords to search for

        Returns:
            Matching text item or None
        """
        for item in texts:
            text_lower = item['text'].lower()
            for keyword in keywords:
                if keyword.lower() in text_lower:
                    return item
        return None

    def find_texts_near_label(self, label_item: Dict, texts: List[Dict],
                             direction: str = 'right',
                             max_distance: int = 200) -> List[Dict]:
        """
        Find text items near a label in specified direction.

        Args:
            label_item: The label text item
            texts: All text items
            direction: 'right', 'below', or 'any'
            max_distance: Maximum pixel distance

        Returns:
            List of nearby text items sorted by distance
        """
        label_bbox = label_item['bbox']
        label_x, label_y, label_w, label_h = label_bbox
        label_center_x = label_x + label_w // 2
        label_center_y = label_y + label_h // 2

        nearby = []

        for item in texts:
            if item['text'] == label_item['text']:
                continue

            item_bbox = item['bbox']
            item_x, item_y, item_w, item_h = item_bbox
            item_center_x = item_x + item_w // 2
            item_center_y = item_y + item_h // 2

            if direction == 'right':
                # Item should be to the right of label
                if item_x < label_x + label_w:
                    continue
                distance = item_x - (label_x + label_w)
                # Check vertical alignment
                if abs(item_center_y - label_center_y) > label_h * 1.5:
                    continue
            elif direction == 'below':
                # Item should be below the label
                if item_y < label_y + label_h:
                    continue
                distance = item_y - (label_y + label_h)
                # Check horizontal alignment
                if abs(item_center_x - label_center_x) > label_w * 2:
                    continue
            else:  # 'any'
                distance = ((item_center_x - label_center_x) ** 2 +
                           (item_center_y - label_center_y) ** 2) ** 0.5

            if distance <= max_distance:
                nearby.append((item, distance))

        # Sort by distance
        nearby.sort(key=lambda x: x[1])
        return [item for item, _ in nearby]

    def _extract_registration_number(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract registration number using 5-priority extraction strategy.

        Args:
            texts: List of all extracted texts

        Returns:
            Registration number or None
        """
        logger.info("  Extracting registration number...")

        candidates = []

        # Priority 1: Look for text with valid state code at start
        for item in texts:
            text = item['text'].upper().replace(' ', '').replace('-', '').replace('.', '')
            # Also try with comprehensive OCR corrections
            # Common misreads: 6->G, 0->O, 1->I/L, 5->S, 8->B, 2->Z
            corrections_to_letters = {'6': 'G', '0': 'O', '1': 'I', '5': 'S', '8': 'B', '2': 'Z'}
            corrections_to_digits = {'G': '6', 'O': '0', 'I': '1', 'L': '1', 'S': '5', 'B': '8', 'Z': '2'}

            # Try fixing first two chars (state code) - they should be letters
            corrected = text
            if len(text) >= 2:
                first_two = text[:2]
                corrected_first_two = ''
                for c in first_two:
                    if c in corrections_to_letters:
                        corrected_first_two += corrections_to_letters[c]
                    else:
                        corrected_first_two += c
                corrected = corrected_first_two + text[2:]

            for t in [text, corrected]:
                if len(t) >= RCExtractionConfig.MIN_REGN_NUMBER_LENGTH:
                    # Check if starts with valid state code
                    if len(t) >= 2 and t[:2] in RCExtractionConfig.VALID_STATE_CODES:
                        # Validate format: 2 letters + 2 digits + 1-3 letters + 1-4 digits
                        pattern = r'^([A-Z]{2})(\d{2})([A-Z]{1,3})(\d{1,4})$'
                        if re.match(pattern, t):
                            candidates.append((t, 100, item.get('confidence', 0)))
                            logger.info(f"    Priority 1 candidate: {t}")
                        # Try with more flexible pattern
                        else:
                            # Try correcting the middle part (digits should be digits, letters should be letters)
                            if len(t) >= 8:
                                # Format: XX00XXX0000 - fix positions 2-3 to digits, 4-6 to letters, rest to digits
                                fixed = t[:2]  # State code (already letters)
                                for i, c in enumerate(t[2:]):
                                    pos = i + 2
                                    if pos in [2, 3]:  # District code - should be digits
                                        if c in corrections_to_digits:
                                            fixed += corrections_to_digits[c]
                                        else:
                                            fixed += c
                                    elif pos in [4, 5, 6] and not t[pos:pos+1].isdigit():  # Series - letters
                                        if c in corrections_to_letters:
                                            fixed += corrections_to_letters[c]
                                        else:
                                            fixed += c
                                    else:  # Number - digits
                                        if c in corrections_to_digits:
                                            fixed += corrections_to_digits[c]
                                        else:
                                            fixed += c
                                if re.match(pattern, fixed) and fixed[:2] in RCExtractionConfig.VALID_STATE_CODES:
                                    candidates.append((fixed, 95, item.get('confidence', 0)))
                                    logger.info(f"    Priority 1 candidate (corrected): {fixed}")

        # Priority 2: Label proximity search
        if not candidates:
            label_keywords = ['regn', 'registration', 'reg no', 'reg.no', 'vehicle no']
            label_item = self.find_label_in_texts(texts, label_keywords)

            if label_item:
                nearby = self.find_texts_near_label(
                    label_item, texts, 'right',
                    max_distance=RCExtractionConfig.REGN_NO_LABEL_DISTANCE
                )
                for item in nearby:
                    text = item['text'].upper().replace(' ', '').replace('-', '')
                    if len(text) >= RCExtractionConfig.MIN_REGN_NUMBER_LENGTH:
                        if text[:2] in RCExtractionConfig.VALID_STATE_CODES:
                            candidates.append((text, 90, item.get('confidence', 0)))
                            logger.info(f"    Priority 2 candidate: {text}")

        # Priority 3: Pattern matching across all texts
        if not candidates:
            pattern = r'([A-Z]{2})\s*-?\s*(\d{2})\s*-?\s*([A-Z]{1,3})\s*-?\s*(\d{1,4})'
            for item in texts:
                text = item['text'].upper()
                match = re.search(pattern, text)
                if match:
                    regn = ''.join(match.groups())
                    if regn[:2] in RCExtractionConfig.VALID_STATE_CODES:
                        candidates.append((regn, 80, item.get('confidence', 0)))
                        logger.info(f"    Priority 3 candidate: {regn}")

        # Return best candidate
        if candidates:
            # Sort by priority then confidence
            candidates.sort(key=lambda x: (x[1], x[2]), reverse=True)
            best = candidates[0][0]
            logger.info(f"    Selected registration number: {best}")
            return best

        return None

    def _extract_date_of_registration(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract date of registration.

        Args:
            texts: List of all extracted texts

        Returns:
            Date string or None
        """
        logger.info("  Extracting date of registration...")

        # Date patterns
        date_patterns = [
            r'(\d{2})[-/.](\d{2})[-/.](\d{4})',  # DD-MM-YYYY
            r'(\d{4})[-/.](\d{2})[-/.](\d{2})',  # YYYY-MM-DD
            r'(\d{2})[-/.](\d{2})[-/.](\d{2})',  # DD-MM-YY
        ]

        # Look for "Date of Reg", "Regn Date" labels
        label_keywords = ['date of reg', 'regn date', 'registration date', 'dt of reg']
        label_item = self.find_label_in_texts(texts, label_keywords)

        dates_found = []

        if label_item:
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text']
                for pattern in date_patterns:
                    match = re.search(pattern, text)
                    if match:
                        date_str = match.group(0)
                        # Only consider past dates for registration date (not validity dates)
                        year_match = re.search(r'(\d{4})', date_str)
                        if year_match:
                            year = int(year_match.group(1))
                            # Registration date should be in the past (before 2027)
                            if year <= 2026:
                                dates_found.append((date_str, year))
                                logger.info(f"    Found date near label: {date_str} (year: {year})")

        # Fallback: search all texts for PAST dates
        if not dates_found:
            for item in texts:
                text = item['text']
                for pattern in date_patterns:
                    match = re.search(pattern, text)
                    if match:
                        date_str = match.group(0)
                        year_match = re.search(r'(\d{4})', date_str)
                        if year_match:
                            year = int(year_match.group(1))
                            # Registration date is in the past (1950-2026)
                            if RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                                dates_found.append((date_str, year))
                                logger.info(f"    Found past date: {date_str} (year: {year})")

        # Fallback 2: Try to extract mangled dates (OCR sometimes merges date digits)
        # Pattern: Look for 8 consecutive digits that could be DDMMYYYY
        if not dates_found:
            for item in texts:
                text = item['text']
                # Extract all digit sequences
                digits_only = re.sub(r'[^\d]', '', text)
                # Look for 8-digit sequences that could be DDMMYYYY
                if len(digits_only) >= 8:
                    # Try to find valid DDMMYYYY pattern in the digits
                    for i in range(len(digits_only) - 7):
                        potential_date = digits_only[i:i+8]
                        dd = int(potential_date[0:2])
                        mm = int(potential_date[2:4])
                        yyyy = int(potential_date[4:8])
                        # Validate date components
                        if 1 <= dd <= 31 and 1 <= mm <= 12 and RCExtractionConfig.MIN_REGISTRATION_YEAR <= yyyy <= 2026:
                            date_str = f"{potential_date[0:2]}/{potential_date[2:4]}/{potential_date[4:8]}"
                            dates_found.append((date_str, yyyy))
                            logger.info(f"    Found mangled date: {text} -> {date_str} (year: {yyyy})")
                            break

        # Fallback 3: Look for text containing patterns like "12042016" or "12:04:2016"
        # OCR sometimes reads dates with colons or other separators
        if not dates_found:
            for item in texts:
                text = item['text']
                # Try pattern with colons (OCR sometimes reads / as : or ;)
                colon_pattern = r'(\d{2})[:;](\d{2})[:;](\d{4})'
                match = re.search(colon_pattern, text)
                if match:
                    dd, mm, yyyy = match.group(1), match.group(2), match.group(3)
                    year = int(yyyy)
                    if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12 and RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                        date_str = f"{dd}/{mm}/{yyyy}"
                        dates_found.append((date_str, year))
                        logger.info(f"    Found date with colons: {text} -> {date_str}")

        # Fallback 4: If there's a text item near "Date of Reg" label that contains any digits,
        # try harder to extract the date by looking for 4-digit year
        if not dates_found and label_item:
            nearby = self.find_texts_near_label(label_item, texts, 'any', max_distance=300)
            for item in nearby:
                text = item['text']
                # Look for 4-digit year between 1950-2026
                year_match = re.search(r'(\d{4})', text)
                if year_match:
                    year = int(year_match.group(1))
                    if RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                        # Try to extract DD and MM before the year
                        digits = re.sub(r'[^\d]', '', text)
                        year_pos = digits.find(str(year))
                        if year_pos >= 4:
                            # DD and MM should be before the year
                            dd_mm = digits[year_pos-4:year_pos]
                            dd, mm = dd_mm[:2], dd_mm[2:4]
                            if dd.isdigit() and mm.isdigit():
                                if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                                    date_str = f"{dd}/{mm}/{year}"
                                    dates_found.append((date_str, year))
                                    logger.info(f"    Found date from year extraction: {text} -> {date_str}")

        if dates_found:
            # Return the most recent PAST date (closest to current year but still in past)
            dates_found.sort(key=lambda x: x[1], reverse=True)
            result = dates_found[0][0]
            logger.info(f"    Selected date of registration: {result}")
            return result

        return None

    def _extract_registration_validity(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract registration validity date.

        Args:
            texts: List of all extracted texts

        Returns:
            Date string or None
        """
        logger.info("  Extracting registration validity...")

        date_patterns = [
            r'(\d{2})[-/.](\d{2})[-/.](\d{4})',
            r'(\d{4})[-/.](\d{2})[-/.](\d{2})',
        ]

        # Look for validity labels
        label_keywords = ['valid', 'validity', 'valid upto', 'valid till', 'expiry']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text']
                for pattern in date_patterns:
                    match = re.search(pattern, text)
                    if match:
                        date_str = match.group(0)
                        logger.info(f"    Found validity date: {date_str}")
                        return date_str

        # Fallback: find future dates (validity dates are usually far in future)
        future_dates = []
        for item in texts:
            text = item['text']
            for pattern in date_patterns:
                match = re.search(pattern, text)
                if match:
                    date_str = match.group(0)
                    year_match = re.search(r'(\d{4})', date_str)
                    if year_match:
                        year = int(year_match.group(1))
                        if year >= 2030:  # Validity dates are usually far future
                            future_dates.append((date_str, year))

        if future_dates:
            # Return furthest future date
            future_dates.sort(key=lambda x: x[1], reverse=True)
            result = future_dates[0][0]
            logger.info(f"    Selected validity date: {result}")
            return result

        return None

    def _extract_chassis_number(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract chassis number.

        Args:
            texts: List of all extracted texts

        Returns:
            Chassis number or None
        """
        logger.info("  Extracting chassis number...")

        # Look for chassis labels
        label_keywords = ['chassis', 'ch no', 'ch.no', 'vin', 'frame']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=250)
            for item in nearby:
                text = item['text'].upper().replace(' ', '').replace('-', '')
                min_len, max_len = RCExtractionConfig.CHASSIS_NUMBER_LENGTH_RANGE
                if min_len <= len(text) <= max_len:
                    # Must have both letters and numbers
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        logger.info(f"    Found chassis number: {text}")
                        return text

        # Fallback: search for alphanumeric strings of right length
        for item in texts:
            text = item['text'].upper().replace(' ', '').replace('-', '')
            min_len, max_len = RCExtractionConfig.CHASSIS_NUMBER_LENGTH_RANGE
            if min_len <= len(text) <= max_len:
                if re.match(r'^[A-Z0-9]+$', text):
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        # Avoid registration numbers
                        if text[:2] not in RCExtractionConfig.VALID_STATE_CODES:
                            logger.info(f"    Found chassis number (fallback): {text}")
                            return text

        return None

    def _extract_engine_motor_number(self, texts: List[Dict], exclude_values: List[str] = None) -> Optional[str]:
        """
        Extract engine or motor number.

        Args:
            texts: List of all extracted texts
            exclude_values: List of values to exclude (e.g., already found chassis number)

        Returns:
            Engine/motor number or None
        """
        logger.info("  Extracting engine/motor number...")

        exclude_set = set(v.upper().replace(' ', '').replace('-', '') for v in (exclude_values or []) if v)

        def is_excluded(text: str) -> bool:
            """Check if text should be excluded (exact match or contains chassis number)"""
            normalized = text.upper().replace(' ', '').replace('-', '')
            if normalized in exclude_set:
                return True
            # Exclude if this text CONTAINS the chassis number (it's likely a longer version)
            # But DON'T exclude if the chassis contains this text (could be a valid shorter engine number)
            for excluded in exclude_set:
                if excluded in normalized:  # This text contains chassis - exclude it
                    return True
            return False

        # Look for engine labels - be more specific to avoid "Motor Car" matching
        label_keywords = ['engine no', 'engine/motor', 'eng no', 'eng.no', 'e/no', 'motor no', 'm/no']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            # Try right direction first
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=250)
            for item in nearby:
                text = item['text'].upper().replace(' ', '').replace('-', '')
                if is_excluded(text):
                    logger.info(f"    Skipping (excluded): {text}")
                    continue
                min_len, max_len = RCExtractionConfig.ENGINE_NUMBER_LENGTH_RANGE
                if min_len <= len(text) <= max_len:
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        logger.info(f"    Found engine number (right of label): {text}")
                        return text

            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].upper().replace(' ', '').replace('-', '')
                if is_excluded(text):
                    continue
                min_len, max_len = RCExtractionConfig.ENGINE_NUMBER_LENGTH_RANGE
                if min_len <= len(text) <= max_len:
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        logger.info(f"    Found engine number (below label): {text}")
                        return text

            # Try "any" direction (for cases where label and value overlap slightly)
            nearby = self.find_texts_near_label(label_item, texts, 'any', max_distance=150)
            for item in nearby:
                text = item['text'].upper().replace(' ', '').replace('-', '')
                if is_excluded(text):
                    continue
                min_len, max_len = RCExtractionConfig.ENGINE_NUMBER_LENGTH_RANGE
                if min_len <= len(text) <= max_len:
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        logger.info(f"    Found engine number (near label): {text}")
                        return text

        # Fallback search - skip if it matches or is substring of chassis
        for item in texts:
            text = item['text'].upper().replace(' ', '').replace('-', '')
            if is_excluded(text):
                continue
            min_len, max_len = RCExtractionConfig.ENGINE_NUMBER_LENGTH_RANGE
            if min_len <= len(text) <= max_len:
                if re.match(r'^[A-Z0-9]+$', text):
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        if text[:2] not in RCExtractionConfig.VALID_STATE_CODES:
                            logger.info(f"    Found engine number (fallback): {text}")
                            return text

        return None

    def _extract_owner_name(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract owner name (person or company).

        Args:
            texts: List of all extracted texts

        Returns:
            Owner name or None
        """
        logger.info("  Extracting owner name...")

        # Look for owner labels - be more specific to avoid "Owner" matching unrelated text
        label_keywords = ['owner name', 'owner\'s name', 'owner']
        label_item = self.find_label_in_texts(texts, label_keywords)

        candidates = []

        if label_item:
            logger.info(f"    Found label: {label_item['text']}")
            # Try right direction first
            nearby = self.find_texts_near_label(
                label_item, texts, 'right',
                max_distance=RCExtractionConfig.OWNER_NAME_LABEL_DISTANCE
            )
            for item in nearby:
                text = item['text'].strip()
                logger.info(f"    Checking nearby (right): {text}")
                if self._is_valid_name(text):
                    # Skip if text is a label itself
                    text_lower = text.lower()
                    if not any(w in text_lower for w in ['owner', 'name', 'date', 'tc', 'registration']):
                        candidates.append((text, item.get('confidence', 0)))

            # Also try below direction
            if not candidates:
                nearby = self.find_texts_near_label(
                    label_item, texts, 'below',
                    max_distance=RCExtractionConfig.OWNER_NAME_LABEL_DISTANCE
                )
                for item in nearby:
                    text = item['text'].strip()
                    logger.info(f"    Checking nearby (below): {text}")
                    if self._is_valid_name(text):
                        text_lower = text.lower()
                        if not any(w in text_lower for w in ['owner', 'name', 'date', 'tc', 'registration']):
                            candidates.append((text, item.get('confidence', 0)))

        # Check for company names
        if not candidates:
            for item in texts:
                text = item['text'].strip()
                text_upper = text.upper()
                for suffix in RCExtractionConfig.COMPANY_SUFFIXES:
                    if suffix in text_upper:
                        if len(text) >= RCExtractionConfig.MIN_OWNER_NAME_LENGTH:
                            candidates.append((text, item.get('confidence', 0)))
                            break

        # Fallback: Look for text that looks like a name (mostly alphabetic, proper length)
        if not candidates:
            for item in texts:
                text = item['text'].strip()
                # Check if it looks like a name
                if 5 <= len(text) <= 50:
                    words = text.split()
                    if 2 <= len(words) <= 5:  # Names typically have 2-5 words
                        alpha_ratio = sum(1 for c in text if c.isalpha()) / max(len(text.replace(' ', '')), 1)
                        if alpha_ratio > 0.9:  # Mostly alphabetic
                            # Skip if it looks like a label or field value
                            text_upper = text.upper()
                            skip_words = ['REGISTRATION', 'CERTIFICATE', 'INDIA', 'GOVERNMENT',
                                        'VEHICLE', 'MOTOR', 'TRANSPORT', 'ADDRESS', 'CLASS']
                            if not any(w in text_upper for w in skip_words):
                                candidates.append((text, item.get('confidence', 0)))
                                logger.info(f"    Potential name (fallback): {text}")

        if candidates:
            best = max(candidates, key=lambda x: x[1])[0]
            logger.info(f"    Found owner name: {best}")
            return best

        return None

    def _is_valid_name(self, text: str) -> bool:
        """
        Check if text is a valid name.

        Args:
            text: Text to validate

        Returns:
            True if valid name
        """
        if not text:
            return False
        if len(text) < RCExtractionConfig.MIN_OWNER_NAME_LENGTH:
            return False
        if len(text) > RCExtractionConfig.MAX_OWNER_NAME_LENGTH:
            return False

        # Check alphabetic ratio
        alpha_chars = sum(1 for c in text if c.isalpha())
        total_chars = len(text.replace(' ', ''))
        if total_chars > 0:
            alpha_ratio = alpha_chars / total_chars
            if alpha_ratio < RCExtractionConfig.MIN_ALPHABETIC_RATIO:
                return False

        return True

    def _extract_guardian_name(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract guardian name (S/o, D/o, W/o).

        Args:
            texts: List of all extracted texts

        Returns:
            Guardian name or "NA"
        """
        logger.info("  Extracting guardian name...")

        # Method 1: Look for S/o, D/o, W/o in same text
        for item in texts:
            text = item['text']
            for label in RCExtractionConfig.GUARDIAN_LABELS:
                if label in text:
                    # Extract name after the label
                    parts = text.split(label)
                    if len(parts) > 1:
                        guardian = parts[1].strip()
                        if guardian and len(guardian) > 3:
                            logger.info(f"    Found guardian name: {guardian}")
                            return guardian

        # Method 2: Look for "Son/Daughter Wife of" label and find text nearby
        label_keywords = ['son/daughter', 's/o', 'd/o', 'w/o', 'wife of', 'daughter of', 'son of']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            # Look for text to the right or below
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip()
                if self._is_valid_name(text):
                    logger.info(f"    Found guardian name (nearby): {text}")
                    return text

            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                if self._is_valid_name(text):
                    logger.info(f"    Found guardian name (below): {text}")
                    return text

        return "NA"

    def _extract_address(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract owner address.

        Args:
            texts: List of all extracted texts

        Returns:
            Address or None
        """
        logger.info("  Extracting address...")

        label_keywords = ['address', 'present address', 'permanent address']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            nearby = self.find_texts_near_label(
                label_item, texts, 'below',
                max_distance=RCExtractionConfig.ADDRESS_LABEL_DISTANCE
            )

            # Sort by y-coordinate
            nearby = sorted(nearby, key=lambda x: x['bbox'][1])

            # Take first few lines
            address_lines = []
            for item in nearby[:RCExtractionConfig.ADDRESS_MAX_LINES]:
                text = item['text'].strip()
                if text and len(text) > 3:
                    address_lines.append(text)

            if address_lines:
                address = ', '.join(address_lines)
                logger.info(f"    Found address: {address[:50]}...")
                return address

        return None

    def _extract_vehicle_class(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract vehicle class.

        Args:
            texts: List of all extracted texts

        Returns:
            Vehicle class or None
        """
        logger.info("  Extracting vehicle class...")

        label_keywords = ['vehicle class', 'class', 'category', 'veh class']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            nearby = self.find_texts_near_label(
                label_item, texts, 'right',
                max_distance=RCExtractionConfig.VEHICLE_FIELD_LABEL_DISTANCE
            )
            for item in nearby:
                text = item['text'].strip().upper()
                if text in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                    logger.info(f"    Found vehicle class: {text}")
                    return text
                for vclass in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                    if vclass in text:
                        logger.info(f"    Found vehicle class (partial): {vclass}")
                        return vclass

        # Fallback: search all texts
        for item in texts:
            text = item['text'].strip().upper()
            if text in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                logger.info(f"    Found vehicle class (search): {text}")
                return text

        return None

    def _extract_fuel_type(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract fuel type.

        Args:
            texts: List of all extracted texts

        Returns:
            Fuel type or None
        """
        logger.info("  Extracting fuel type...")

        label_keywords = ['fuel', 'fuel type', 'power']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            nearby = self.find_texts_near_label(
                label_item, texts, 'right',
                max_distance=RCExtractionConfig.VEHICLE_FIELD_LABEL_DISTANCE
            )
            for item in nearby:
                text = item['text'].strip().upper()
                if text in RCExtractionConfig.COMMON_FUEL_TYPES:
                    logger.info(f"    Found fuel type: {text}")
                    return text
                for fuel in RCExtractionConfig.COMMON_FUEL_TYPES:
                    if fuel in text:
                        logger.info(f"    Found fuel type (partial): {fuel}")
                        return fuel

        # Fallback
        for item in texts:
            text = item['text'].strip().upper()
            for fuel in RCExtractionConfig.COMMON_FUEL_TYPES:
                if fuel in text:
                    logger.info(f"    Found fuel type (search): {fuel}")
                    return fuel

        return None

    def extract(self, image_path: str, **kwargs) -> Dict:
        """
        Main extraction pipeline for RC images.

        Args:
            image_path: Path to RC image
            **kwargs: Additional options

        Returns:
            Dictionary with extraction results
        """
        start_time = time.time()
        logger.info(f"Starting RC extraction for: {image_path}")

        # Read image
        image = cv2.imread(image_path)
        if image is None:
            raise ValueError(f"Could not read image: {image_path}")

        # Upscale for better OCR
        scale_factor = kwargs.get('scale_factor', 2.0)
        if scale_factor > 1:
            image = self.upscale_image(image, scale_factor)
            logger.info(f"  Upscaled image by {scale_factor}x")

        # Preprocess
        image_name = Path(image_path).stem
        preprocessed = self.preprocess_image(
            image, image_name,
            save_steps=self.save_preprocessing_steps
        )

        # Extract text
        logger.info("  Extracting text with OCR...")
        if self.use_easyocr:
            extracted_texts = self._extract_with_easyocr(image)
            # Also try on preprocessed image
            extracted_texts_prep = self._extract_with_easyocr(preprocessed)
            extracted_texts.extend(extracted_texts_prep)
        else:
            extracted_texts = self._extract_with_pytesseract(preprocessed)

        logger.info(f"  Raw extraction: {len(extracted_texts)} text items")

        # Deduplicate
        extracted_texts = self._deduplicate_extracted_texts(extracted_texts)
        logger.info(f"  After deduplication: {len(extracted_texts)} text items")

        # Group nearby texts
        grouped_texts = self._group_and_combine_texts(extracted_texts)

        # Extract structured fields
        logger.info("  Extracting structured fields...")

        # Extract chassis first so we can exclude it from engine search
        chassis_number = self._extract_chassis_number(extracted_texts)

        structured_fields = {
            'registration_number': self._extract_registration_number(extracted_texts),
            'date_of_registration': self._extract_date_of_registration(extracted_texts),
            'registration_validity': self._extract_registration_validity(extracted_texts),
            'chassis_number': chassis_number,
            'engine_motor_number': self._extract_engine_motor_number(extracted_texts, exclude_values=[chassis_number]),
            'owner_name': self._extract_owner_name(extracted_texts),
            'guardian_name': self._extract_guardian_name(extracted_texts),
            'address': self._extract_address(extracted_texts),
            'vehicle_class': self._extract_vehicle_class(extracted_texts),
            'fuel_type': self._extract_fuel_type(extracted_texts)
        }

        # Draw annotated image
        annotated_path = None
        if self.enable_visualization:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            annotated_path = f"output/annotated/rc_{image_name}_{timestamp}.jpg"
            self.draw_bounding_boxes(image, extracted_texts, annotated_path)
            logger.info(f"  Saved annotated image: {annotated_path}")

        processing_time = time.time() - start_time

        result = {
            'image_path': image_path,
            'extracted_texts': extracted_texts,
            'grouped_texts': grouped_texts,
            'structured_fields': structured_fields,
            'total_text_regions': len(extracted_texts),
            'processing_time': round(processing_time, 2),
            'annotated_image_path': annotated_path,
            'preprocessing_method': 'clahe_adaptive_threshold'
        }

        logger.info(f"RC extraction complete in {processing_time:.2f}s")
        logger.info(f"  Registration: {structured_fields['registration_number']}")
        logger.info(f"  Owner: {structured_fields['owner_name']}")

        return result


def main():
    """Example usage of RCExtractor."""
    import sys

    if len(sys.argv) < 2:
        print("Usage: python rc_extractor.py <rc_image_path>")
        return

    image_path = sys.argv[1]

    extractor = RCExtractor(
        enable_visualization=True,
        use_easyocr=True,
        use_gpu=None
    )

    result = extractor.extract(image_path)

    print("\n" + "=" * 80)
    print("RC EXTRACTION RESULTS")
    print("=" * 80)
    print(f"\nImage: {result['image_path']}")
    print(f"Processing time: {result['processing_time']}s")
    print(f"\nExtracted {len(result['extracted_texts'])} text items")

    print("\n" + "-" * 80)
    print("STRUCTURED FIELDS")
    print("-" * 80)
    for field, value in result['structured_fields'].items():
        print(f"{field:25s}: {value}")

    print("\n" + "-" * 80)
    print(f"Annotated image saved to: {result['annotated_image_path']}")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    main()
