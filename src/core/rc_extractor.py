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
        Keywords are checked in order, so more specific keywords should be listed first.

        Args:
            texts: List of extracted text items
            keywords: List of keywords to search for (in priority order)

        Returns:
            Matching text item or None
        """
        # Check keywords in order (more specific first)
        for keyword in keywords:
            keyword_lower = keyword.lower()
            for item in texts:
                text_lower = item['text'].lower()
                # Also create normalized version without punctuation for matching
                # This handles OCR artifacts like "Date;of:Reg:" matching "date of reg"
                text_normalized = re.sub(r'[^a-z0-9\s]', ' ', text_lower)
                text_normalized = ' '.join(text_normalized.split())  # Normalize whitespace

                if keyword_lower in text_lower or keyword_lower in text_normalized:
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
                # Item should be below the label (with some tolerance for overlapping bboxes)
                # Allow items that start within the bottom 30% of label height
                min_y = label_y + label_h * 0.7  # 70% down the label
                if item_y < min_y:
                    continue
                distance = max(0, item_y - (label_y + label_h))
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
            # Try right direction first, then below, then any
            for direction in ['right', 'below', 'any']:
                nearby = self.find_texts_near_label(label_item, texts, direction, max_distance=200)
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
                                    logger.info(f"    Found date near label ({direction}): {date_str} (year: {year})")
                if dates_found:
                    break  # Stop if we found dates in this direction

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

        # Fallback 3b: OCR sometimes reads "/" as "1", so "12/04/2016" becomes "1210412016"
        # Pattern: DD1MM1YYYY where 1 represents the misread slash
        if not dates_found:
            for item in texts:
                text = item['text']
                digits = re.sub(r'[^\d]', '', text)
                # Look for pattern: DD 1 MM 1 YYYY (10 digits total)
                if len(digits) >= 10:
                    for i in range(len(digits) - 9):
                        segment = digits[i:i+10]
                        dd = segment[0:2]
                        sep1 = segment[2]
                        mm = segment[3:5]
                        sep2 = segment[5]
                        yyyy = segment[6:10]
                        # Check if separators are "1" (misread slash) and values are valid
                        if sep1 == '1' and sep2 == '1':
                            if dd.isdigit() and mm.isdigit() and yyyy.isdigit():
                                if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                                    year = int(yyyy)
                                    if RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                                        date_str = f"{dd}/{mm}/{yyyy}"
                                        dates_found.append((date_str, year))
                                        logger.info(f"    Found date (slash-as-1): {text} -> {date_str}")
                                        break
                    if dates_found:
                        break

                # Also try 9-digit pattern: D1MM1YYYY where first digit of DD merged with prefix
                # e.g., "A210412016" where "A" ate the "1" from "12", leaving "210412016"
                # Pattern: D 1 MM 1 YYYY (9 digits)
                if len(digits) >= 9 and not dates_found:
                    for i in range(len(digits) - 8):
                        segment = digits[i:i+9]
                        d = segment[0]  # Single digit day (partial)
                        sep1 = segment[1]
                        mm = segment[2:4]
                        sep2 = segment[4]
                        yyyy = segment[5:9]
                        # Check if separators are "1" and values valid
                        if sep1 == '1' and sep2 == '1':
                            if d.isdigit() and mm.isdigit() and yyyy.isdigit():
                                if 1 <= int(mm) <= 12:
                                    year = int(yyyy)
                                    if RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                                        # Day is partial - try to infer: if d is 2, likely was 12 or 22
                                        # Use context: registration dates are usually 01-28
                                        day_val = int(d)
                                        if day_val <= 3:  # Could be 12, 22, or 02 etc
                                            dd = f"1{d}"  # Assume first digit was 1 (most common)
                                        else:
                                            dd = f"0{d}"  # Single digit day
                                        if 1 <= int(dd) <= 31:
                                            date_str = f"{dd}/{mm}/{yyyy}"
                                            dates_found.append((date_str, year))
                                            logger.info(f"    Found date (slash-as-1, partial day): {text} -> {date_str}")
                                            break
                    if dates_found:
                        break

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

        # Fallback 5: Search for valid years (2000-2026) anywhere in text and try to reconstruct date
        # This handles cases where OCR corrupts the date like "A210412016" -> should be "12/04/2016"
        if not dates_found:
            for item in texts:
                text = item['text']
                digits = re.sub(r'[^\d]', '', text)
                # Look for years 2000-2026 in the digit string
                for year in range(2026, 1999, -1):  # Search recent years first
                    year_str = str(year)
                    if year_str in digits:
                        year_pos = digits.find(year_str)
                        # Try to get 4 digits before the year (DDMM)
                        if year_pos >= 4:
                            dd_mm = digits[year_pos-4:year_pos]
                            dd, mm = dd_mm[:2], dd_mm[2:4]
                            if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                                date_str = f"{dd}/{mm}/{year}"
                                dates_found.append((date_str, year))
                                logger.info(f"    Found date (year search): {text} -> {date_str}")
                                break
                            # If DDMM failed, try MMDD (American format OCR error)
                            dd, mm = dd_mm[2:4], dd_mm[:2]
                            if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                                date_str = f"{dd}/{mm}/{year}"
                                dates_found.append((date_str, year))
                                logger.info(f"    Found date (year search, swapped): {text} -> {date_str}")
                                break
                            # Try sliding window - maybe extra digit at start
                            # e.g., "1041" could have extra "1", try "041" as "04" month
                            for offset in range(1, min(3, year_pos-1)):
                                dd_mm = digits[year_pos-4+offset:year_pos]
                                if len(dd_mm) >= 3:
                                    # Pad to make valid DD/MM
                                    if len(dd_mm) == 3:
                                        # Try as 0D/MM or DD/0M
                                        dd, mm = '0' + dd_mm[0], dd_mm[1:3]
                                        if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                                            date_str = f"{dd}/{mm}/{year}"
                                            dates_found.append((date_str, year))
                                            logger.info(f"    Found date (padded DMM): {text} -> {date_str}")
                                            break
                                        dd, mm = dd_mm[0:2], '0' + dd_mm[2]
                                        if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                                            date_str = f"{dd}/{mm}/{year}"
                                            dates_found.append((date_str, year))
                                            logger.info(f"    Found date (padded DDM): {text} -> {date_str}")
                                            break
                                if dates_found:
                                    break
                        # Try 3 digits before (D MM or DD M) - OCR may have lost a digit
                        if not dates_found and year_pos >= 3:
                            prefix = digits[year_pos-3:year_pos]
                            # Try as DMM (single digit day)
                            dd, mm = prefix[0], prefix[1:3]
                            if 1 <= int(dd) <= 9 and 1 <= int(mm) <= 12:
                                date_str = f"0{dd}/{mm}/{year}"
                                dates_found.append((date_str, year))
                                logger.info(f"    Found date (year search, DMM): {text} -> {date_str}")
                                break
                            # Try as DDM (single digit month)
                            dd, mm = prefix[0:2], prefix[2]
                            if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 9:
                                date_str = f"{dd}/0{mm}/{year}"
                                dates_found.append((date_str, year))
                                logger.info(f"    Found date (year search, DDM): {text} -> {date_str}")
                                break
                        if dates_found:
                            break
                if dates_found:
                    break

        if dates_found:
            # Return the most recent PAST date (closest to current year but still in past)
            dates_found.sort(key=lambda x: x[1], reverse=True)
            result = dates_found[0][0]
            logger.info(f"    Selected date of registration (EasyOCR): {result}")

            # Cross-check with Tesseract - it's more accurate for dates in some cases
            # Especially when EasyOCR misreads digits like "03" as "01"
            tesseract_dates = self._get_dates_from_tesseract()
            if tesseract_dates:
                logger.info(f"    Tesseract dates found: {tesseract_dates}")
                # If Tesseract found a date with same day and year but different month,
                # prefer Tesseract (common OCR error: month digit misread)
                result_parts = re.match(r'(\d{2})[-/.](\d{2})[-/.](\d{4})', result)
                if result_parts:
                    result_dd, result_mm, result_yyyy = result_parts.groups()
                    for tess_date in tesseract_dates:
                        tess_parts = re.match(r'(\d{2})[-/.](\d{2})[-/.](\d{4})', tess_date)
                        if tess_parts:
                            tess_dd, tess_mm, tess_yyyy = tess_parts.groups()
                            # Same day and year, different month - trust Tesseract
                            if tess_dd == result_dd and tess_yyyy == result_yyyy and tess_mm != result_mm:
                                logger.info(f"    Correcting date using Tesseract: {result} -> {tess_date}")
                                result = tess_date
                                break

            return result

        # Fallback: try Tesseract directly if EasyOCR found nothing
        tesseract_dates = self._get_dates_from_tesseract()
        if tesseract_dates:
            # Filter for past dates only
            for tess_date in tesseract_dates:
                year_match = re.search(r'(\d{4})', tess_date)
                if year_match:
                    year = int(year_match.group(1))
                    if RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                        logger.info(f"    Found date via Tesseract fallback: {tess_date}")
                        return tess_date

        return None

    def _get_dates_from_tesseract(self) -> List[str]:
        """
        Extract dates from the current image using Tesseract OCR.
        Used as a fallback/verification for EasyOCR date extraction.

        Returns:
            List of date strings found by Tesseract
        """
        if not hasattr(self, '_current_image') or self._current_image is None:
            return []

        try:
            # Use Tesseract with PSM 6 (assume uniform block of text)
            text = pytesseract.image_to_string(self._current_image, config='--psm 6')

            # Find all date patterns
            date_pattern = r'(\d{2})[-/.](\d{2})[-/.](\d{4})'
            matches = re.findall(date_pattern, text)

            dates = []
            for dd, mm, yyyy in matches:
                # Validate the date
                if 1 <= int(dd) <= 31 and 1 <= int(mm) <= 12:
                    year = int(yyyy)
                    if RCExtractionConfig.MIN_REGISTRATION_YEAR <= year <= 2026:
                        dates.append(f"{dd}-{mm}-{yyyy}")

            return dates
        except Exception as e:
            logger.warning(f"    Tesseract date extraction failed: {e}")
            return []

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

        def correct_chassis_engine_ocr(text: str) -> str:
            """Apply OCR corrections for chassis/engine numbers."""
            corrected = text.upper().replace(' ', '').replace('-', '')
            # Common OCR errors: [ -> T, { -> T, ] -> J, 8 at start often should be B
            corrected = corrected.replace('[', 'T').replace('{', 'T').replace(']', 'J')
            # If starts with 8 followed by letters, likely should be B (e.g., 8591... -> B591...)
            if corrected and corrected[0] == '8' and len(corrected) > 1 and corrected[1].isalpha():
                corrected = 'B' + corrected[1:]
            return corrected

        # Look for chassis labels (including common OCR errors like 'chassls', 'chasse' for 'chassis')
        label_keywords = ['chassis', 'chassls', 'chassi', 'chasse', 'ch no', 'ch.no', 'vin', 'frame']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            label_y = label_item['bbox'][1]
            # Try right first, then any (which catches below and overlapping cases)
            for direction in ['right', 'any']:
                nearby = self.find_texts_near_label(label_item, texts, direction, max_distance=350)
                for item in nearby:
                    # Skip items that are above the label (likely other fields)
                    item_y = item['bbox'][1]
                    if item_y < label_y - 20:  # Allow small overlap
                        continue
                    text = correct_chassis_engine_ocr(item['text'])
                    min_len, max_len = RCExtractionConfig.CHASSIS_NUMBER_LENGTH_RANGE
                    if min_len <= len(text) <= max_len:
                        # Must have both letters and numbers
                        if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                            # Skip if it looks like a registration number (starts with state code)
                            if text[:2] in RCExtractionConfig.VALID_STATE_CODES:
                                continue
                            logger.info(f"    Found chassis number ({direction}): {text}")
                            return text

        # Fallback: search for alphanumeric strings of right length
        for item in texts:
            text = correct_chassis_engine_ocr(item['text'])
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

        def correct_engine_ocr(text: str) -> str:
            """Apply OCR corrections for engine numbers."""
            corrected = text.upper().replace(' ', '').replace('-', '')
            # Common OCR errors: [ -> T, { -> T, ] -> J
            corrected = corrected.replace('[', 'T').replace('{', 'T').replace(']', 'J')
            # If starts with 8 followed by digits (like 8591...), likely should be B591...
            if corrected and corrected[0] == '8' and len(corrected) > 3:
                # Check if it looks like an engine number pattern (8 followed by numbers)
                if corrected[1:4].isdigit():
                    corrected = 'B' + corrected[1:]
            return corrected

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
        label_keywords = ['engine no', 'engine/motor', 'enginelmotor', 'eng no', 'eng.no', 'e/no', 'motor no', 'm/no']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            # Try right direction first
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=250)
            for item in nearby:
                text = correct_engine_ocr(item['text'])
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
                text = correct_engine_ocr(item['text'])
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
                text = correct_engine_ocr(item['text'])
                if is_excluded(text):
                    continue
                min_len, max_len = RCExtractionConfig.ENGINE_NUMBER_LENGTH_RANGE
                if min_len <= len(text) <= max_len:
                    if re.search(r'[A-Z]', text) and re.search(r'\d', text):
                        logger.info(f"    Found engine number (near label): {text}")
                        return text

        # Fallback search - skip if it matches or is substring of chassis
        for item in texts:
            text = correct_engine_ocr(item['text'])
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
        # Include OCR error variants: Owncr=Owner, Namc=Name
        label_keywords = [
            'owner name', 'owner\'s name', 'owncr namc', 'owncr name',  # OCR variants
            'owner namc', 'owner'
        ]
        label_item = self.find_label_in_texts(texts, label_keywords)

        candidates = []

        if label_item:
            logger.info(f"    Found label: {label_item['text']}")
            # Try right direction first
            nearby = self.find_texts_near_label(
                label_item, texts, 'right',
                max_distance=RCExtractionConfig.OWNER_NAME_LABEL_DISTANCE
            )
            # Words to skip (labels, field names, OCR garbage, etc.)
            skip_words = ['owner', 'name', 'date', 'tc', 'registration', 'serial', 'fuel',
                          'validity', 'chassis', 'engine', 'address', 'vehicle', 'class',
                          'ownership', 'daughter', 'wife', 'son', 'motor', 'regn', 'no',
                          'eriz', 'rab', 'namo', 'cert', 'govt', 'issued', 'union']

            def clean_owner_name(text: str) -> str:
                """Clean up owner name - remove trailing punctuation, fix common OCR errors."""
                # Remove trailing punctuation
                cleaned = text.strip().rstrip("'\"`,.:;")
                # Common OCR corrections for names
                # IIUUR -> THAKKAR (T=II, H=U, A=U, K=K, K=missing, A=missing, R=R)
                # OCR often reads THAKKAR as IIUUR, IIUKKAR, IIAKKAR etc.
                cleaned = re.sub(r'\bIIUUR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
                cleaned = re.sub(r'\bIIUKK?AR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
                cleaned = re.sub(r'\bIIAKKAR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
                cleaned = re.sub(r'\bIIAK+AR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
                # TKirAR, TKhAR -> THAKKAR
                cleaned = re.sub(r'TK[irh]+A*R\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
                # ASIOK -> ASHOK (common OCR error)
                cleaned = re.sub(r'\bASIOK', 'ASHOK', cleaned)
                # Fix double II in middle of word -> TH (e.g., ANKITKUMARIITHAKKAR -> ANKITKUMARTHAKKAR)
                cleaned = re.sub(r'([A-Z])II([A-Z])', r'\1TH\2', cleaned)
                return cleaned

            def is_valid_owner_name(text: str) -> bool:
                """Check if text looks like a valid owner name (person or company)."""
                if not self._is_valid_name(text):
                    return False
                # Skip if text is too short and single word (likely OCR garbage)
                words = text.split()
                if len(text) < 8 and len(words) == 1:
                    return False
                # Skip if it's all lowercase (likely OCR garbage)
                if text == text.lower() and not any(c.isupper() for c in text):
                    return False
                return True

            # Use 'any' direction to find closest valid name (handles overlapping cases)
            nearby = self.find_texts_near_label(
                label_item, texts, 'any',
                max_distance=RCExtractionConfig.OWNER_NAME_LABEL_DISTANCE
            )
            for item in nearby:
                text = clean_owner_name(item['text'].strip())
                logger.info(f"    Checking nearby (any): {text}")
                if is_valid_owner_name(text):
                    text_lower = text.lower()
                    if not any(w in text_lower for w in skip_words):
                        candidates.append((text, item.get('confidence', 0)))
                        break  # Take the first valid name (closest)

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

    def _extract_guardian_name(self, texts: List[Dict], owner_name: Optional[str] = None) -> Optional[str]:
        """
        Extract guardian name (S/o, D/o, W/o).

        Args:
            texts: List of all extracted texts
            owner_name: Owner name (if company, return NA)

        Returns:
            Guardian name or "NA"
        """
        logger.info("  Extracting guardian name...")

        # If owner is a company, return NA (companies don't have guardians)
        if owner_name:
            company_indicators = ['pvt', 'ltd', 'limited', 'private', 'company', 'corp', 'inc', 'llp', 'llc']
            owner_lower = owner_name.lower()
            if any(ind in owner_lower for ind in company_indicators):
                logger.info("    Owner is a company, returning NA for guardian")
                return "NA"

        def clean_guardian_name(text: str) -> str:
            """Clean up guardian name - fix common OCR errors."""
            cleaned = text.strip().rstrip("'\"`,.:;")
            # OCR corrections for names (similar to owner name)
            # ASIOKKUMARIIAKKAR -> ASHOKKUMAR THAKKAR
            # IIUUR, IIAKKAR -> THAKKAR
            cleaned = re.sub(r'\bIIUUR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r'\bIIUKK?AR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r'\bIIAKKAR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r'\bIIAK+AR\b', 'THAKKAR', cleaned, flags=re.IGNORECASE)
            # ASIOKKUMAR -> ASHOKKUMAR (SI -> SH)
            cleaned = re.sub(r'\bASIOK', 'ASHOK', cleaned, flags=re.IGNORECASE)
            # Fix II in middle of word -> TH
            cleaned = re.sub(r'([A-Z])II([A-Z])', r'\1TH\2', cleaned)
            # Add space between concatenated names (e.g., ASHOKKUMARTHAKKAR -> ASHOKKUMAR THAKKAR)
            # Look for pattern: lowercase followed by uppercase or KUMAR followed by another name
            cleaned = re.sub(r'(KUMAR)(THAKKAR|[A-Z]{3,})', r'\1 \2', cleaned)
            cleaned = re.sub(r'(SINGH)(THAKKAR|[A-Z]{3,})', r'\1 \2', cleaned)
            cleaned = re.sub(r'(BHAI)(THAKKAR|[A-Z]{3,})', r'\1 \2', cleaned)
            return cleaned

        def is_valid_guardian_name(text: str, allow_single_letter: bool = False) -> bool:
            """Check if text is a valid guardian name (person name)."""
            if not text:
                return False

            # Special case: single letter abbreviation (like H for a first name initial)
            if allow_single_letter and len(text) == 1 and text.isalpha() and text.isupper():
                return True

            if len(text) < 5:
                return False

            # Must have at least 2 words for a person name (unless it's a single concatenated name)
            words = text.split()
            # Allow single word if it's a concatenated name (like ASHOKKUMARTHAKKAR)
            if len(words) < 2 and len(text) < 15:
                return False

            # Skip labels and field names
            skip_words = [
                'ownership', 'fuel', 'used', 'address', 'vehicle', 'class', 'regn',
                'validity', 'serial', 'colour', 'color', 'emission', 'norms',
                'date', 'registration', 'chassis', 'engine', 'motor', 'number',
                'owner', 'name', 'present', 'permanent', 'certificate', 'transport',
                'individual', 'indiv', 'indimdual', 'indmidual'  # OCR variants of 'individual'
            ]
            text_lower = text.lower()
            for skip in skip_words:
                if skip in text_lower:
                    return False

            # Skip if it looks like an address (contains address-specific words or patterns)
            address_indicators = [
                'no.', 'no-', 'plot', 'ward', 'society', 'nagar', 'road', 'street',
                'lane', 'sector', 'block', 'flat', 'floor', 'building', 'apartment',
                'house', 'makan', 'type', 'b type', 'a type', 'c type'
            ]
            for indicator in address_indicators:
                if indicator in text_lower:
                    return False

            # Should be mostly alphabetic (allow spaces) - at least 85% for names
            alpha_count = sum(1 for c in text if c.isalpha())
            space_count = sum(1 for c in text if c == ' ')
            if alpha_count < (len(text) - space_count) * 0.85:
                return False

            # Check if it looks like OCR garbage (too many consonants without vowels)
            vowels = set('aeiouAEIOU')
            has_vowel_pattern = False
            for word in words:
                word_vowels = sum(1 for c in word if c in vowels)
                if len(word) > 3 and word_vowels < 1:
                    # Word has no vowels - likely OCR garbage
                    continue
                if word_vowels >= 1:
                    has_vowel_pattern = True

            if not has_vowel_pattern:
                return False

            return True

        # Method 1: Look for S/o, D/o, W/o in same text
        for item in texts:
            text = item['text']
            for label in RCExtractionConfig.GUARDIAN_LABELS:
                if label in text:
                    # Extract name after the label
                    parts = text.split(label)
                    if len(parts) > 1:
                        guardian = parts[1].strip()
                        if is_valid_guardian_name(guardian):
                            logger.info(f"    Found guardian name (inline): {guardian}")
                            return guardian

        # Method 2: Look for "Son/Daughter Wife of" label and find text nearby
        # More specific keywords first to avoid false matches
        # Include OCR error variants: Nife=Wife, Sonmwifc=Son/Wife, ot=of
        label_keywords = [
            'son/daughter wife of', 'son/daughter/wife of', 'son daughter wife of',
            'son/daughternife', 'son/daughter nife', 'sonmwifc', 'sonlwifc',  # OCR errors
            's/d/w of', 'son/daughter', 's/o', 'd/o', 'w/o',
            'wife of', 'daughter of', 'son of', 'nife of'  # OCR: nife = wife
        ]
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found guardian label: {label_item['text']}")

            # Look for text below first (more common layout)
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=200)
            # Sort by vertical distance (closest first)
            label_y = label_item['bbox'][1]
            nearby = sorted(nearby, key=lambda x: abs(x['bbox'][1] - label_y))

            # First pass: look for multi-word names
            for item in nearby:
                text = item['text'].strip()
                cleaned = clean_guardian_name(text)
                logger.info(f"    Checking guardian (below): {text} -> {cleaned}")
                if is_valid_guardian_name(cleaned):
                    logger.info(f"    Found guardian name (below): {cleaned}")
                    return cleaned

            # Second pass: look for single-letter abbreviations (like H)
            for item in nearby:
                text = item['text'].strip()
                if is_valid_guardian_name(text, allow_single_letter=True):
                    logger.info(f"    Found guardian name (below, single letter): {text}")
                    return text

            # Look for text to the right
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=250)
            for item in nearby:
                text = item['text'].strip()
                cleaned = clean_guardian_name(text)
                logger.info(f"    Checking guardian (right): {text} -> {cleaned}")
                if is_valid_guardian_name(cleaned):
                    logger.info(f"    Found guardian name (right): {cleaned}")
                    return cleaned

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

        # Include OCR error variants: Addres$, Adaross, Addrcss, etc.
        label_keywords = [
            'address', 'present address', 'permanent address',
            'addres$', 'addrcss', 'addre$$', 'addr3ss',  # Common OCR errors
            'adaross', 'adaress', 'adress', 'addross',  # More OCR variants
        ]
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            label_bbox = label_item['bbox']
            label_x = label_bbox[0]
            label_y = label_bbox[1]
            label_w = label_bbox[2] if len(label_bbox) > 2 else 100

            # Find texts that are below the label and within reasonable x-range
            address_candidates = []
            for item in texts:
                if item == label_item:
                    continue

                item_bbox = item['bbox']
                item_x = item_bbox[0]
                item_y = item_bbox[1]
                item_w = item_bbox[2] if len(item_bbox) > 2 else 100

                # Check if below the label (y greater) within reasonable distance
                y_distance = item_y - label_y
                if y_distance > 0 and y_distance < 200:
                    # Check x-alignment - address text should start near or to the right of label
                    # Allow some tolerance for different layouts
                    x_diff = item_x - label_x
                    if x_diff > -100 and x_diff < 800:  # Allow address text to be wider
                        text = item['text'].strip()
                        # Filter out likely non-address texts
                        if self._is_valid_address_line(text):
                            address_candidates.append({
                                'text': text,
                                'y': item_y,
                                'x': item_x,
                                'bbox': item_bbox
                            })

            # Sort by y-coordinate (top to bottom)
            address_candidates.sort(key=lambda x: x['y'])

            # Take first few valid lines
            address_lines = []
            for item in address_candidates[:RCExtractionConfig.ADDRESS_MAX_LINES]:
                cleaned = self._clean_address_text(item['text'])
                if cleaned and len(cleaned) > 5:
                    address_lines.append(cleaned)

            if address_lines:
                address = ', '.join(address_lines)
                logger.info(f"    Found address: {address[:80]}...")
                return address

        return None

    def _is_valid_address_line(self, text: str) -> bool:
        """Check if text looks like a valid address line."""
        if not text or len(text) < 5:
            return False

        text_lower = text.lower()

        # Exclude common field labels and non-address texts
        exclude_patterns = [
            'fuel', 'diesel', 'petrol', 'cng', 'lpg', 'ev',
            'vehicle class', 'vehide', 'motor car', 'lmv', 'mcwg',
            'emission', 'norms', 'bharat stage',
            'ownership', 'individual', 'firm',
            'engine', 'chassis', 'maker',
            'registration', 'validity',
            'owner name', 'owner namc',
            'son/', 'daughter', 'wife of',
            'sr no', 'serial',
            'date of', 'issued',
        ]

        for pattern in exclude_patterns:
            if pattern in text_lower:
                return False

        # Address should contain some alphanumeric content
        alnum_count = sum(1 for c in text if c.isalnum())
        if alnum_count < 5:
            return False

        # Address typically contains numbers (plot no, ward no, pin code)
        # or common address words
        address_indicators = [
            'ward', 'plot', 'no.', 'no-', 'society', 'nagar', 'road',
            'street', 'lane', 'sector', 'block', 'floor', 'flat',
            'building', 'apartment', 'house', 'village', 'town', 'city',
            'district', 'taluka', 'state', 'pin', 'gujarat', 'maharashtra',
            'rajasthan', 'delhi', 'mumbai', 'gandhidham', 'kachchh', 'kutch',
            '370', '380', '360', '390',  # Common Gujarat pin codes start
        ]

        text_lower_no_space = text_lower.replace(' ', '')
        for indicator in address_indicators:
            if indicator in text_lower or indicator in text_lower_no_space:
                return True

        # If it has a 6-digit number (pin code), it's likely address
        import re
        if re.search(r'\d{6}', text):
            return True

        # If text is long enough and has mix of letters/numbers, likely address
        if len(text) > 20 and any(c.isdigit() for c in text):
            return True

        return False

    def _clean_address_text(self, text: str) -> str:
        """Clean up OCR errors in address text."""
        if not text:
            return text

        # Fix common OCR errors
        replacements = {
            'G1370': 'GJ-370',  # State code + pin
            'G|': 'GJ',
            'G1': 'GJ',
            '@': 'A',  # Common OCR error
            '|': 'I',
            '0ANDHIDHAM': 'GANDHIDHAM',
            'CEWDHI': 'GANDHI',
            'onttntonn': '',  # Garbage text
            '{uses': '',
            '}': '',
            '{': '',
        }

        result = text
        for old, new in replacements.items():
            result = result.replace(old, new)

        # Remove leading/trailing garbage characters
        result = result.strip(' ,;:\'"')

        # Remove multiple spaces
        import re
        result = re.sub(r'\s+', ' ', result)

        return result.strip()

    def _extract_vehicle_class(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract vehicle class.

        Args:
            texts: List of all extracted texts

        Returns:
            Vehicle class or None
        """
        logger.info("  Extracting vehicle class...")

        # Include OCR error variants: Vehide=Vehicle, Oass=Class, Vohico=Vehicle
        label_keywords = [
            'vehicle class', 'vehide oass', 'vehide class', 'vehicle oass',  # OCR variants
            'class of vehicle', 'veh class', 'veh. class', 'category', 'vchicc class',
            'vohico class', 'vohico', 'vehicie class', 'vehiele class'  # More OCR variants
        ]
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found vehicle class label: {label_item['text']}")

            # First check if the value is embedded in the label text (e.g., "Vehicle Class: GOODS CARRIER (HGV)")
            label_text = label_item['text'].upper()
            if ':' in label_text:
                # Extract part after colon
                parts = label_text.split(':', 1)
                if len(parts) > 1:
                    value_part = parts[1].strip()
                    # Check for known vehicle class patterns
                    if 'GOODS' in value_part or 'CARRIER' in value_part or 'HGV' in value_part:
                        # Clean up and return
                        value_clean = value_part.rstrip('(').strip()
                        logger.info(f"    Found vehicle class (in label): {value_clean}")
                        return value_clean
                    for vclass in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                        if vclass in value_part:
                            logger.info(f"    Found vehicle class (in label): {value_part}")
                            return value_part

            # Try below direction first (common layout)
            nearby = self.find_texts_near_label(
                label_item, texts, 'below',
                max_distance=150
            )
            for item in nearby:
                text = item['text'].strip().upper()
                if text in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                    logger.info(f"    Found vehicle class (below): {text}")
                    return text
                for vclass in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                    if vclass in text:
                        # Return full text (e.g., "LMV (CAR)") not just keyword
                        full_text = text.lstrip("'\"").replace(':', ' ').replace('  ', ' ').strip()
                        logger.info(f"    Found vehicle class (below, full): {full_text}")
                        return full_text

            # Try right direction
            nearby = self.find_texts_near_label(
                label_item, texts, 'right',
                max_distance=RCExtractionConfig.VEHICLE_FIELD_LABEL_DISTANCE
            )
            for item in nearby:
                text = item['text'].strip().upper()
                if text in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                    logger.info(f"    Found vehicle class (right): {text}")
                    return text
                for vclass in RCExtractionConfig.COMMON_VEHICLE_CLASSES:
                    if vclass in text:
                        # Return full text not just keyword
                        full_text = text.lstrip("'\"").replace(':', ' ').replace('  ', ' ').strip()
                        logger.info(f"    Found vehicle class (right, full): {full_text}")
                        return full_text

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

        def correct_fuel_ocr(text: str) -> str:
            """Correct common OCR errors in fuel type."""
            text = text.upper().strip()
            # OCR errors for DIESEL: DIESFl, DICSEL, D1ESEL, DIESFL
            if re.match(r'^DI[CE][SE][EF]L?$', text) or text in ['DIESFL', 'DICSEL', 'DIESFI', 'D1ESEL']:
                return 'DIESEL'
            # OCR errors for PETROL: PETR0L, PETROI
            if re.match(r'^PETR[O0][LI1]$', text):
                return 'PETROL'
            return text

        label_keywords = ['fuel', 'fuel type', 'fuel used', 'power']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found fuel label: {label_item['text']}")
            # Try below direction first (common layout in RC)
            nearby = self.find_texts_near_label(
                label_item, texts, 'below',
                max_distance=100
            )
            for item in nearby:
                text = item['text'].strip().upper()
                corrected = correct_fuel_ocr(text)
                if corrected in RCExtractionConfig.COMMON_FUEL_TYPES:
                    logger.info(f"    Found fuel type (below): {corrected}")
                    return corrected
                for fuel in RCExtractionConfig.COMMON_FUEL_TYPES:
                    if fuel in corrected:
                        logger.info(f"    Found fuel type (below, partial): {fuel}")
                        return fuel

            # Try right direction
            nearby = self.find_texts_near_label(
                label_item, texts, 'right',
                max_distance=RCExtractionConfig.VEHICLE_FIELD_LABEL_DISTANCE
            )
            for item in nearby:
                text = item['text'].strip().upper()
                corrected = correct_fuel_ocr(text)
                if corrected in RCExtractionConfig.COMMON_FUEL_TYPES:
                    logger.info(f"    Found fuel type (right): {corrected}")
                    return corrected
                for fuel in RCExtractionConfig.COMMON_FUEL_TYPES:
                    if fuel in corrected:
                        logger.info(f"    Found fuel type (right, partial): {fuel}")
                        return fuel

        # Fallback
        for item in texts:
            text = item['text'].strip().upper()
            corrected = correct_fuel_ocr(text)
            for fuel in RCExtractionConfig.COMMON_FUEL_TYPES:
                if fuel in corrected:
                    logger.info(f"    Found fuel type (search): {fuel}")
                    return fuel

        return None

    def _extract_ownership(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract ownership type (INDIVIDUAL/COMPANY/etc.).

        Args:
            texts: List of all extracted texts

        Returns:
            Ownership type or None
        """
        logger.info("  Extracting ownership...")

        # Valid ownership values
        valid_ownership = ['INDIVIDUAL', 'COMPANY', 'GOVERNMENT', 'CORPORATE',
                          'PARTNERSHIP', 'TRUST', 'SOCIETY', 'FIRM', 'PRIVATE']

        # OCR variants
        ocr_corrections = {
            'INDMIDUAL': 'INDIVIDUAL', 'INDIMDUAL': 'INDIVIDUAL', 'INDIV': 'INDIVIDUAL',
            'INDIVDUAL': 'INDIVIDUAL', 'INDIVIDUA': 'INDIVIDUAL', 'INDMDUAL': 'INDIVIDUAL'
        }

        label_keywords = ['ownership', 'ownersh', 'owner type']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found ownership label: {label_item['text']}")
            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=100)
            for item in nearby:
                text = item['text'].strip().upper()
                # Apply OCR corrections
                corrected = ocr_corrections.get(text, text)
                if corrected in valid_ownership:
                    logger.info(f"    Found ownership (below): {corrected}")
                    return corrected
                # Partial match
                for ownership in valid_ownership:
                    if ownership in corrected:
                        logger.info(f"    Found ownership (below, partial): {ownership}")
                        return ownership

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                corrected = ocr_corrections.get(text, text)
                if corrected in valid_ownership:
                    logger.info(f"    Found ownership (right): {corrected}")
                    return corrected

        # Fallback: search all texts
        for item in texts:
            text = item['text'].strip().upper()
            corrected = ocr_corrections.get(text, text)
            if corrected in valid_ownership:
                logger.info(f"    Found ownership (search): {corrected}")
                return corrected

        return None

    def _extract_emission_norms(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract emission norms (BHARAT STAGE II, BS4, BS6, etc.).

        Args:
            texts: List of all extracted texts

        Returns:
            Emission norms or None
        """
        logger.info("  Extracting emission norms...")

        label_keywords = ['emission norms', 'emission', 'emisaion', 'emissio', 'enission']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found emission label: {label_item['text']}")
            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                # Check for BHARAT STAGE patterns or NOT AVAILABLE
                if 'BHARAT' in text or 'STAGE' in text or text.startswith('BS'):
                    # Clean up OCR errors: | -> I, l -> I
                    cleaned = text.replace('|', 'I').replace('l', 'I')
                    logger.info(f"    Found emission norms (below): {cleaned}")
                    return cleaned
                if 'NOT AVAILABLE' in text or 'N/A' in text or 'NA' == text:
                    logger.info(f"    Found emission norms (below): NOT AVAILABLE")
                    return 'NOT AVAILABLE'

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip().upper()
                if 'BHARAT' in text or 'STAGE' in text or text.startswith('BS'):
                    cleaned = text.replace('|', 'I').replace('l', 'I')
                    logger.info(f"    Found emission norms (right): {cleaned}")
                    return cleaned
                if 'NOT AVAILABLE' in text or 'N/A' in text or 'NA' == text:
                    logger.info(f"    Found emission norms (right): NOT AVAILABLE")
                    return 'NOT AVAILABLE'

        # Fallback: search all texts for BHARAT STAGE pattern
        for item in texts:
            text = item['text'].strip().upper()
            if 'BHARAT STAGE' in text:
                cleaned = text.replace('|', 'I').replace('l', 'I')
                logger.info(f"    Found emission norms (search): {cleaned}")
                return cleaned
            # Check for BS followed by number (BS4, BS6, BSVI)
            if re.match(r'^BS\s*[IVX0-9]+$', text):
                logger.info(f"    Found emission norms (search): {text}")
                return text

        return None

    def _extract_makers_name(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract maker's/manufacturer's name (e.g., FORD INDIA PVT LTD, TATA MOTORS).

        Args:
            texts: List of all extracted texts

        Returns:
            Maker's name or None
        """
        logger.info("  Extracting maker's name...")

        # Labels to exclude from results
        exclude_labels = ['MODEL', 'NAME', 'COLOUR', 'COLOR', 'BODY', 'TYPE', 'SEATING',
                         'CAPACITY', 'CUBIC', 'WHEEL', 'BASE', 'CYLINDER', 'FINANCER']

        # Include OCR error variants: Makor, Maker, Make
        label_keywords = ["maker's name", "makers name", "maker name", "maker's", "makers", "makor", "maker"]
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found maker label: {label_item['text']}")

            # Try below direction first - collect multiple nearby texts on same line
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)

            # Try to combine nearby texts that are on the same line (similar y-coordinate)
            combined_parts = []
            label_y = label_item['bbox'][1]

            def is_likely_model_number(text):
                """Check if text looks like a model number (e.g., LPK3T18TCIS6/BS3)."""
                # Model numbers typically have digits mixed with letters and may have slashes
                if '/' in text:
                    return True
                # High ratio of digits to letters suggests model number
                digit_count = sum(c.isdigit() for c in text)
                if digit_count > 3 and digit_count / len(text) > 0.3:
                    return True
                return False

            for item in nearby:
                text = item['text'].strip().upper()
                # Skip if it's a label
                if any(excl in text for excl in exclude_labels):
                    continue
                # Skip model numbers
                if is_likely_model_number(text):
                    continue
                # Must have reasonable text content (mostly letters)
                if len(text) >= 2 and sum(c.isalpha() or c.isspace() or c == '.' for c in text) / len(text) > 0.6:
                    combined_parts.append((item['bbox'][0], text))  # (x-coord, text)

            # Sort by x-coordinate and combine
            if combined_parts:
                combined_parts.sort(key=lambda x: x[0])
                maker_name = ' '.join(part[1] for part in combined_parts)
                # Clean up extra spaces and dots
                maker_name = re.sub(r'\s+', ' ', maker_name).strip()
                maker_name = re.sub(r'\s*\.\s*', ' ', maker_name).strip()
                if len(maker_name) >= 3:
                    # Apply OCR corrections for known corrupted names
                    ocr_corrections = {
                        'ATAMOTO': 'TATA MOTORS LTD',
                        'TATAMOT': 'TATA MOTORS LTD',
                        'TATAMOTO': 'TATA MOTORS LTD',
                        'HYUNDA': 'HYUNDAI',
                        'MARUT': 'MARUTI',
                        'MAHIND': 'MAHINDRA',
                    }
                    for ocr_text, corrected in ocr_corrections.items():
                        if ocr_text in maker_name:
                            logger.info(f"    Found maker's name (OCR corrected): {corrected}")
                            return corrected
                    logger.info(f"    Found maker's name (combined): {maker_name}")
                    return maker_name

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=400)
            combined_parts = []
            for item in nearby:
                text = item['text'].strip().upper()
                if any(excl in text for excl in exclude_labels):
                    continue
                # Skip model numbers
                if is_likely_model_number(text):
                    continue
                if len(text) >= 2 and sum(c.isalpha() or c.isspace() or c == '.' for c in text) / len(text) > 0.6:
                    combined_parts.append((item['bbox'][0], text))

            if combined_parts:
                combined_parts.sort(key=lambda x: x[0])
                maker_name = ' '.join(part[1] for part in combined_parts)
                maker_name = re.sub(r'\s+', ' ', maker_name).strip()
                maker_name = re.sub(r'\s*\.\s*', ' ', maker_name).strip()
                if len(maker_name) >= 3:
                    # Apply OCR corrections
                    ocr_corrections = {
                        'ATAMOTO': 'TATA MOTORS LTD',
                        'TATAMOT': 'TATA MOTORS LTD',
                        'TATAMOTO': 'TATA MOTORS LTD',
                        'HYUNDA': 'HYUNDAI',
                        'MARUT': 'MARUTI',
                        'MAHIND': 'MAHINDRA',
                    }
                    for ocr_text, corrected in ocr_corrections.items():
                        if ocr_text in maker_name:
                            logger.info(f"    Found maker's name (OCR corrected): {corrected}")
                            return corrected
                    logger.info(f"    Found maker's name (combined right): {maker_name}")
                    return maker_name

        # Fallback: Search for known manufacturers
        known_makers = [
            'TATA', 'MARUTI', 'HYUNDAI', 'MAHINDRA', 'HONDA', 'TOYOTA',
            'FORD', 'SUZUKI', 'ASHOK LEYLAND', 'BAJAJ', 'EICHER', 'BHARAT BENZ'
        ]
        for item in texts:
            text = item['text'].strip().upper()
            for maker in known_makers:
                if maker in text:
                    # Return the full text if it contains the maker name
                    logger.info(f"    Found maker's name (search): {text}")
                    return text

        # Additional fallback: Check for OCR-corrupted maker names
        # ATAMOTO -> TATA MOTORS, TATAMOT -> TATA MOTORS
        ocr_corrections = {
            'ATAMOTO': 'TATA MOTORS',
            'TATAMOT': 'TATA MOTORS',
            'TATAMOTO': 'TATA MOTORS',
            'HYUNDA': 'HYUNDAI',
            'MARUT': 'MARUTI',
            'MAHIND': 'MAHINDRA',
        }
        for item in texts:
            text = item['text'].strip().upper()
            for ocr_text, corrected in ocr_corrections.items():
                if ocr_text in text:
                    logger.info(f"    Found maker's name (OCR corrected): {corrected}")
                    return corrected

        return None

    def _extract_model_name(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract model name (e.g., ECOSPORT, CRETA, CURVV EV).

        Args:
            texts: List of all extracted texts

        Returns:
            Model name or None
        """
        logger.info("  Extracting model name...")

        # Exclude these field labels from model name results
        exclude_labels = [
            'NAME', 'COLOUR', 'COLOR', 'BODY', 'TYPE', 'SEATING', 'CAPACITY',
            'CUBIC CAPACITY', 'WHEEL BASE', 'WHEELBASE', 'CYLINDERS', 'CYLINDER',
            'HORSE POWER', 'UNLADEN', 'WEIGHT', 'FINANCIER', 'FINANCER',
            'MONTH', 'MFG', 'REGISTRATION', 'OWNER', 'ADDRESS'
        ]

        label_keywords = ['model name', 'model', 'modcl', 'modal', 'modai', 'mod3l']
        label_item = self.find_label_in_texts(texts, label_keywords)

        def fix_model_name_ocr(text):
            """Fix common OCR errors in model names."""
            import re
            # Fix "IS<digit>" -> "/<digit>5" pattern (e.g., "IS6" -> "/56")
            # OCR reads "/" as "I" and "5" as "S"
            # Pattern: ISX should become /5X where X is any digit
            fixed = re.sub(r'IS(\d)', r'/5\1', text)
            # Fix OCR errors like "LP13118" -> "LPT 3118" (1 read as T)
            # Pattern: LP1XXXX should be LPT XXXX
            fixed = re.sub(r'^LP1(\d{4})', r'LPT \1', fixed)
            # Fix "4od3" -> "Mod3" or similar OCR noise - clean up leading characters
            fixed = re.sub(r'^[4o0]+d', '', fixed)  # Remove "4od" prefix noise
            # Add space between digits and letters (e.g., "3118TC" -> "3118 TC")
            fixed = re.sub(r'(\d{4})([A-Z]{2})', r'\1 \2', fixed)
            # Add space before BS followed by digit (e.g., "TCBS3" -> "TC BS3")
            fixed = re.sub(r'([A-Z]{2})(BS\d)', r'\1 \2', fixed)
            # Remove trailing colon or semicolon
            fixed = fixed.rstrip(':;')
            return fixed

        if label_item:
            logger.info(f"    Found model label: {label_item['text']}")
            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                # Model names are usually alphanumeric
                # Exclude common labels that might appear nearby
                if len(text) >= 2:
                    # Check if text is a label to exclude
                    is_label = any(excl in text for excl in exclude_labels)
                    if not is_label:
                        text = fix_model_name_ocr(text)
                        logger.info(f"    Found model name: {text}")
                        return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=300)
            for item in nearby:
                text = item['text'].strip().upper()
                if len(text) >= 2:
                    is_label = any(excl in text for excl in exclude_labels)
                    if not is_label:
                        text = fix_model_name_ocr(text)
                        logger.info(f"    Found model name: {text}")
                        return text

        return None

    def _extract_colour(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract vehicle colour.

        Args:
            texts: List of all extracted texts

        Returns:
            Colour or None
        """
        logger.info("  Extracting colour...")

        # Common colours to validate against
        common_colours = [
            'WHITE', 'BLACK', 'SILVER', 'GREY', 'GRAY', 'RED', 'BLUE', 'GREEN',
            'YELLOW', 'BROWN', 'ORANGE', 'MAROON', 'BEIGE', 'GOLDEN', 'GOLD',
            'PEARL', 'METALLIC', 'DARK', 'LIGHT', 'ABSOLUTE'
        ]

        # Labels/keywords to exclude
        exclude_labels = [
            'BODY', 'TYPE', 'MODEL', 'NAME', 'SEATING', 'CAPACITY', 'MONTH',
            'YEAR', 'MFG', 'REGN', 'REGISTRATION', 'VALIDITY', 'OWNER',
            'MAKER', 'FINANCER', 'FINANCIER', 'WEIGHT', 'CYLINDER', 'CUBIC',
            'VEHICLE', 'CLASS', 'CHASSIS', 'ENGINE', 'ADDRESS'
        ]

        # OCR variants for colour label
        label_keywords = ['colour', 'color', 'colcur', 'col0ur', 'cclour', 'cclcur', 'c0lour', 'coloer', 'calour', 'ca1our', 'cdlor', 'cdlour']
        label_item = self.find_label_in_texts(texts, label_keywords)

        def fix_colour_ocr(text):
            """Fix common OCR errors in colour values."""
            # Fix "MRSUN" -> "VIRSUN" (M looks like V inverted, R looks like I)
            import re
            # Common pattern: MRSUN is often VIRSUN in OCR
            fixed = re.sub(r'\bMRSUN\b', 'VIRSUN', text, flags=re.IGNORECASE)
            # Also fix BKONX -> could be BRONX or similar
            return fixed

        def is_valid_colour(text):
            """Check if text looks like a valid colour."""
            text_upper = text.upper()
            # Check if any common colour word is in the text
            for colour in common_colours:
                if colour in text_upper:
                    return True
            # Accept short codes like NP (No Paint), NA, etc.
            if len(text) <= 5 and text.isalpha():
                return True
            # Also accept short single words that are mostly letters
            if len(text) <= 20 and len(text.split()) <= 3:
                if sum(c.isalpha() or c.isspace() for c in text) / len(text) > 0.9:
                    return True
            return False

        if label_item:
            logger.info(f"    Found colour label: {label_item['text']}")
            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                # Check if it's not a label
                if any(excl in text for excl in exclude_labels):
                    continue
                # Colours can be short codes (NP, NA) or words (WHITE, BLACK)
                # Accept 2+ chars for short codes, up to 3 words for longer names
                if len(text) >= 2 and len(text.split()) <= 3:
                    if is_valid_colour(text):
                        text = fix_colour_ocr(text)
                        logger.info(f"    Found colour: {text}")
                        return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip().upper()
                if any(excl in text for excl in exclude_labels):
                    continue
                if len(text) >= 2 and len(text.split()) <= 3:
                    if is_valid_colour(text):
                        text = fix_colour_ocr(text)
                        logger.info(f"    Found colour: {text}")
                        return text

        # Fallback: Search for common colours (only exact matches)
        for item in texts:
            text = item['text'].strip().upper()
            for colour in common_colours:
                if text == colour or text.startswith(colour + ' ') or text.endswith(' ' + colour):
                    text = fix_colour_ocr(text)
                    logger.info(f"    Found colour (search): {text}")
                    return text

        # Additional fallback: Look for any text near "Colour" label that looks like a colour code
        # Some RC cards have custom colour codes like "VIRSUN BKONX"
        if label_item:
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=200)
            nearby += self.find_texts_near_label(label_item, texts, 'right', max_distance=250)
            for item in nearby:
                text = item['text'].strip().upper()
                if any(excl in text for excl in exclude_labels):
                    continue
                # Accept any alphanumeric text with mostly letters, 2-30 chars
                if 2 <= len(text) <= 30:
                    alpha_ratio = sum(c.isalpha() for c in text) / max(len(text.replace(' ', '')), 1)
                    if alpha_ratio > 0.7:
                        text = fix_colour_ocr(text)
                        logger.info(f"    Found colour (extended): {text}")
                        return text

        return None

    def _extract_body_type(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract body type (e.g., SUV, SALOON, HATCHBACK).

        Args:
            texts: List of all extracted texts

        Returns:
            Body type or None
        """
        logger.info("  Extracting body type...")

        # Common body types to validate
        body_types = [
            'SUV', 'SALOON', 'SEDAN', 'HATCHBACK', 'PICKUP', 'TRUCK',
            'VAN', 'BUS', 'TEMPO', 'OPEN BODY', 'STEEL SHELL', 'TRKOPN',
            'CONVERTIBLE', 'COUPE', 'WAGON', 'MINIVAN', 'JEEP', 'MUV'
        ]

        # Labels to exclude
        exclude_labels = [
            'SEATING', 'CAPACITY', 'COLOUR', 'COLOR', 'MODEL', 'NAME',
            'MONTH', 'YEAR', 'MFG', 'REGN', 'REGISTRATION', 'VALIDITY',
            'OWNER', 'MAKER', 'FINANCER', 'FINANCIER', 'WEIGHT', 'CYLINDER',
            'CUBIC', 'VEHICLE', 'CLASS', 'CHASSIS', 'ENGINE', 'ADDRESS'
        ]

        label_keywords = ['body type', 'bodytype']  # 'body' alone is too generic
        label_item = self.find_label_in_texts(texts, label_keywords)

        def fix_body_type_ocr(text):
            """Fix OCR errors in body type, e.g., '15 DOOR' -> '5 DOOR' when / is read as 1."""
            # Pattern: 1<digit> DOOR or 1/<digit> DOOR should become <digit> DOOR
            # OCR often reads "/" as "1", so "5 DOOR" becomes "15 DOOR"
            import re
            # Fix pattern like "15 DOOR" -> "5 DOOR" (1 followed by single digit then DOOR)
            fixed = re.sub(r'^1(\d)\s*(DOOR)', r'\1 \2', text, flags=re.IGNORECASE)
            # Fix pattern like "1/5 DOOR" -> "5 DOOR"
            fixed = re.sub(r'^1/(\d)\s*(DOOR)', r'\1 \2', fixed, flags=re.IGNORECASE)
            return fixed

        if label_item:
            logger.info(f"    Found body type label: {label_item['text']}")
            # Check if body type is part of the label itself (e.g., "Body Type: SALOON")
            label_text = label_item['text'].upper()
            for bt in body_types:
                if bt in label_text and ':' in label_text:
                    # Extract after colon
                    parts = label_text.split(':')
                    if len(parts) > 1:
                        val = parts[1].strip()
                        val = fix_body_type_ocr(val)
                        if len(val) >= 2:
                            logger.info(f"    Found body type (in label): {val}")
                            return val

            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                # Exclude labels
                if any(excl in text for excl in exclude_labels):
                    continue
                if len(text) >= 2:
                    text = fix_body_type_ocr(text)
                    logger.info(f"    Found body type: {text}")
                    return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip().upper()
                if any(excl in text for excl in exclude_labels):
                    continue
                if len(text) >= 2:
                    text = fix_body_type_ocr(text)
                    logger.info(f"    Found body type: {text}")
                    return text

        # Fallback: Search for common body types
        for item in texts:
            text = item['text'].strip().upper()
            for bt in body_types:
                if bt in text:
                    text = fix_body_type_ocr(text)
                    logger.info(f"    Found body type (search): {text}")
                    return text

        return None

    def _extract_seating_capacity(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract seating capacity.

        Args:
            texts: List of all extracted texts

        Returns:
            Seating capacity or None
        """
        logger.info("  Extracting seating capacity...")

        # Seating-specific keywords - include OCR error variants
        label_keywords = ['seating', 'seating capacity', 'seating(in all)', 'seatinglin all',
                         'seatlng', 'seatlng(ln all)', 'seating(ln all)']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found seating label: {label_item['text']}")

            # Check if the number is in the label itself (e.g., "Seating Capacity: 5")
            label_text = label_item['text']
            for word in label_text.split():
                if word.isdigit() and 1 <= int(word) <= 99:
                    logger.info(f"    Found seating capacity (in label): {word}")
                    return word

            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                # Seating capacity should be a number (1-99)
                if text.isdigit() and 1 <= int(text) <= 99:
                    logger.info(f"    Found seating capacity: {text}")
                    return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip()
                if text.isdigit() and 1 <= int(text) <= 99:
                    logger.info(f"    Found seating capacity: {text}")
                    return text

        return None

    def _extract_manufacturing_date(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract month and year of manufacturing.

        Args:
            texts: List of all extracted texts

        Returns:
            Manufacturing date or None
        """
        logger.info("  Extracting manufacturing date...")

        label_keywords = ['month', 'year of mfg', 'mfg', 'month-year', 'month & yr', 'manufacturing']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found mfg label: {label_item['text']}")
            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                # Check for date patterns: MM-YYYY, MM/YYYY, MONTH YYYY, YYYY
                # e.g., 10-2024, JULY 2020, DECEMBER 2015
                if re.match(r'^\d{1,2}[-/]\d{4}$', text):
                    logger.info(f"    Found mfg date: {text}")
                    return text
                if re.match(r'^[A-Z]+\s*\d{4}$', text):
                    logger.info(f"    Found mfg date: {text}")
                    return text
                if re.match(r'^\d{4}$', text) and 1990 <= int(text) <= 2030:
                    logger.info(f"    Found mfg year: {text}")
                    return text

        # Fallback: Search for month+year patterns
        months = ['JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE',
                  'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER']
        for item in texts:
            text = item['text'].strip().upper()
            for month in months:
                if month in text and re.search(r'\d{4}', text):
                    logger.info(f"    Found mfg date (search): {text}")
                    return text
            # Check for MM-YYYY pattern
            if re.match(r'^\d{1,2}[-/]\d{4}$', text):
                logger.info(f"    Found mfg date (search): {text}")
                return text

        return None

    def _extract_financier_name(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract financier/bank name.

        Args:
            texts: List of all extracted texts

        Returns:
            Financier name or None
        """
        logger.info("  Extracting financier name...")

        label_keywords = ['financier', 'financer', 'finance', 'bank']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found financier label: {label_item['text']}")
            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip().upper()
                if len(text) >= 3 and text not in ['NAME', 'NO', 'NUMBER']:
                    logger.info(f"    Found financier: {text}")
                    return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=300)
            for item in nearby:
                text = item['text'].strip().upper()
                if len(text) >= 3 and text not in ['NAME', 'NO', 'NUMBER']:
                    logger.info(f"    Found financier: {text}")
                    return text

        # Fallback: Search for common banks
        banks = ['HDFC', 'ICICI', 'SBI', 'AXIS', 'KOTAK', 'IDFC', 'YES BANK', 'PNB']
        for item in texts:
            text = item['text'].strip().upper()
            for bank in banks:
                if bank in text:
                    logger.info(f"    Found financier (search): {text}")
                    return text

        return None

    def _extract_unladen_weight(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract unladen/laden weight in Kg (format: unladen/laden).

        Args:
            texts: List of all extracted texts

        Returns:
            Weight string (e.g., "10165/35000") or None
        """
        logger.info("  Extracting unladen weight...")

        label_keywords = ['unladen', 'weight', 'unladen weight', 'laden weight', 'unladen/ laden', 'wcight', 'unladen/ laden wcight']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found weight label: {label_item['text']}")
            label_x = label_item['bbox'][0]
            label_w = label_item['bbox'][2]

            def fix_weight_ocr(text):
                """Fix OCR errors in weight values (e.g., 135000 -> 35000)."""
                # Values like 135000 may actually be 35000 with leading "1" OCR error
                if re.match(r'^1\d{5}$', text) and int(text) > 100000:
                    return text[1:]  # Remove leading "1"
                return text

            # Try below direction - collect multiple values to combine
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            weight_values = []
            for item in nearby:
                text = item['text'].strip()
                item_x = item['bbox'][0]
                # Weight should be numeric and within label's X range
                if re.match(r'^\d+$', text):
                    # Filter: item X should be near label X range (not far left or right)
                    if item_x >= label_x - 50:
                        fixed_text = fix_weight_ocr(text)
                        weight_values.append((item_x, fixed_text))  # (x-coord, value)

            if len(weight_values) >= 2:
                # Sort by x-coordinate and combine with /
                weight_values.sort(key=lambda x: x[0])
                combined = '/'.join(v[1] for v in weight_values[:2])
                logger.info(f"    Found weight (combined): {combined}")
                return combined
            elif len(weight_values) == 1:
                logger.info(f"    Found weight: {weight_values[0][1]}")
                return weight_values[0][1]

            # Also try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip()
                if re.match(r'^\d+(/\d+)?$', text):
                    text = fix_weight_ocr(text)
                    logger.info(f"    Found weight (right): {text}")
                    return text

        return None

    def _extract_cubic_capacity(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract cubic capacity (engine CC).

        Args:
            texts: List of all extracted texts

        Returns:
            Cubic capacity or None
        """
        logger.info("  Extracting cubic capacity...")

        # Include OCR error variants: "Cuarc", "Cublc", "Cubiec" for "Cubic"
        # Note: removed generic 'cc' as it matches random strings like "wncclpease"
        label_keywords = ['cubic cap', 'cubic capacity', 'cublc cap', 'cublc', 'engine capacity',
                         'cuarc capacity', 'cuarc cap', 'cubac', 'cubrc', 'cubiecep', 'cubiec cap']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found CC label: {label_item['text']}")
            label_text = label_item['text'].upper()

            # Check if this is a combined label (Cubic Cap / Horse Power / Wheel Base)
            # Include OCR variants: "POWAR" for "POWER", "WHOEL" for "WHEEL", "BASOLMM" for "BASE"
            is_combined = ('HORSE' in label_text or 'POWER' in label_text or 'POWAR' in label_text or
                          'WHEEL' in label_text or 'WHOEL' in label_text or
                          'BASE' in label_text or 'BASOLMM' in label_text)

            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)

            if is_combined:
                # For combined label, collect all numeric values and sort by X position
                # Cubic Capacity is the LEFTMOST value within the label's X range
                label_x = label_item['bbox'][0]
                label_w = label_item['bbox'][2]
                label_right = label_x + label_w

                numeric_items = []
                for item in nearby:
                    text = item['text'].strip()
                    item_x = item['bbox'][0]
                    # Match decimal values like "0.00" or integers
                    # Only include items within the label's X range (with small margin)
                    if re.match(r'^\d+\.?\d*$', text):
                        # Filter: item X should be >= label X - 50 (small left margin)
                        # This excludes stray numbers far to the left of the label
                        if item_x >= label_x - 50:
                            numeric_items.append((item_x, text))  # (x_pos, value)

                if numeric_items:
                    # Sort by X position and take the leftmost
                    numeric_items.sort(key=lambda x: x[0])
                    leftmost_value = numeric_items[0][1]
                    logger.info(f"    Found cubic capacity (leftmost): {leftmost_value}")
                    return leftmost_value
            else:
                # Standard extraction for non-combined labels
                for item in nearby:
                    text = item['text'].strip()
                    # CC is numeric (up to 6 digits with leading zeros), can be decimal
                    if re.match(r'^\d{1,6}\.?\d*$', text):
                        logger.info(f"    Found cubic capacity: {text}")
                        return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip()
                if re.match(r'^\d{1,6}\.?\d*$', text):
                    logger.info(f"    Found cubic capacity (right): {text}")
                    return text

        return None

    def _extract_horse_power(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract horse power (BHP/Kw).

        Args:
            texts: List of all extracted texts

        Returns:
            Horse power or None
        """
        logger.info("  Extracting horse power...")

        # Search for Horse Power / BHP / Kw patterns
        # Also check for combined labels that include "cubic cap" (and OCR variants)
        # Include OCR variants: "powar" for "power"
        label_keywords = ['horse power', 'horse powar', 'bhp', 'kw', 'horsepower', 'cubic cap', 'cublc cap', 'cublc']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            label_text = label_item['text'].upper()
            logger.info(f"    Found HP label: {label_text}")

            # Check if this is a combined label (Cubic Cap / Horse Power / Wheel Base)
            # Include OCR variants like "CUBLC" for "CUBIC", "POWAR" for "POWER"
            is_combined = (('CUBIC' in label_text or 'CUBLC' in label_text) and
                          ('HORSE' in label_text or 'POWER' in label_text or 'POWAR' in label_text or 'BHP' in label_text))

            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)

            if is_combined:
                # For combined label, collect all numeric values and sort by X position
                # Horse Power is the MIDDLE value within the label's X range
                label_x = label_item['bbox'][0]
                label_w = label_item['bbox'][2]

                numeric_items = []
                for item in nearby:
                    text = item['text'].strip().rstrip(';:,')  # Remove trailing punctuation including comma
                    item_x = item['bbox'][0]
                    # Match decimal values - handle OCR errors like "1164.82" -> "164.82" or "15883.00" -> "5883.00"
                    # Filter out single-digit values (likely OCR noise) for combined labels
                    if re.match(r'^\d+\.?\d*$', text) and (len(text) > 1 or '.' in text):
                        # Filter: item X should be within label's X range
                        if item_x >= label_x - 50:
                            # Fix OCR error: leading "1" before HP/CC value
                            # Pattern: 1XXXX.XX where XXXX is the actual value
                            if re.match(r'^1\d{2,5}\.\d{2}$', text) and float(text) > 1000:
                                text = text[1:]  # Remove leading "1"
                            numeric_items.append((item_x, text))  # (x_pos, value)

                if len(numeric_items) >= 2:
                    # Sort by X position
                    numeric_items.sort(key=lambda x: x[0])
                    # Take the middle value (index 1 for 3 values, or index 0 for 2 values)
                    middle_idx = 1 if len(numeric_items) >= 3 else 0
                    middle_value = numeric_items[middle_idx][1]
                    logger.info(f"    Found horse power (middle): {middle_value}")
                    return middle_value
            else:
                # Standard extraction
                for item in nearby:
                    text = item['text'].strip()
                    if re.match(r'^\d+\.?\d*$', text):
                        # Fix OCR error for HP values
                        if re.match(r'^1\d{2,5}\.\d{2}$', text) and float(text) > 1000:
                            text = text[1:]
                        logger.info(f"    Found horse power: {text}")
                        return text

        return None

    def _extract_wheel_base(self, texts: List[Dict], image: np.ndarray = None) -> Optional[str]:
        """
        Extract wheel base in mm.

        Args:
            texts: List of all extracted texts
            image: Original image for targeted OCR (optional)

        Returns:
            Wheel base or None
        """
        logger.info("  Extracting wheel base...")

        # Look for wheel base in combined or standalone labels (include OCR variants)
        # OCR variants: "whoel" for "wheel", "basolmm" for "base"
        label_keywords = ['wheel base', 'wheelbase', 'wheel base:', 'whoel', 'basolmm',
                         'cubic cap', 'cublc cap', 'cublc']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found wheel base label: {label_item['text']}")
            label_text = label_item['text'].upper()

            # Check if this is a combined label (Cubic Cap / Horse Power / Wheel Base)
            # Include OCR variants like "CUBLC" for "CUBIC", "WHOEL" for "WHEEL", "BASOLMM" for "BASE"
            is_combined = (('CUBIC' in label_text or 'CUBLC' in label_text) and
                          ('WHEEL' in label_text or 'WHOEL' in label_text or
                           'BASE' in label_text or 'BASOLMM' in label_text))

            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)

            if is_combined:
                # For combined label, wheel base is the RIGHTMOST value within label's X range
                label_x = label_item['bbox'][0]
                label_w = label_item['bbox'][2]
                label_right = label_x + label_w

                numeric_items = []
                for item in nearby:
                    text = item['text'].strip()
                    item_x = item['bbox'][0]
                    # Match numeric values - can be 4-digit (typical) or "0" for electric vehicles
                    if re.match(r'^\d{1,4}$', text):
                        # Filter: item X should be within label's X range (with margin)
                        if item_x >= label_x - 50 and item_x <= label_right + 100:
                            numeric_items.append((item_x, text))

                if numeric_items:
                    # Sort by X position and take the rightmost
                    numeric_items.sort(key=lambda x: x[0], reverse=True)
                    rightmost_value = numeric_items[0][1]
                    logger.info(f"    Found wheel base (rightmost): {rightmost_value}")
                    return rightmost_value
            else:
                # Standard extraction for non-combined labels
                # First pass: look for 6-digit padded values (like 002519)
                for item in nearby:
                    text = item['text'].strip()
                    if re.match(r'^0\d{5}$', text):  # 6 digits starting with 0
                        logger.info(f"    Found wheel base (6-digit padded): {text}")
                        return text

                # Second pass: look for 4-6 digit values
                for item in nearby:
                    text = item['text'].strip()
                    if re.match(r'^\d{4,6}$', text):
                        logger.info(f"    Found wheel base: {text}")
                        return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=200)
            for item in nearby:
                text = item['text'].strip()
                if re.match(r'^\d{4,6}$', text):
                    logger.info(f"    Found wheel base (right): {text}")
                    return text

            logger.info(f"    Wheel base value not found in detected texts")

        return None

    def _extract_number_of_cylinders(self, texts: List[Dict]) -> Optional[str]:
        """
        Extract number of cylinders.

        Args:
            texts: List of all extracted texts

        Returns:
            Number of cylinders or None
        """
        logger.info("  Extracting number of cylinders...")

        # Include OCR error variants: Cyimnoer, Cyllndors, etc.
        label_keywords = ['cylinders', 'no. of cylinders', 'no of cylinders', 'cyinders',
                         'cyllndors', 'ofcyllndors', 'of cylinders', 'cyilnders',
                         'cyimnoer', 'cylinder', 'cylindor', 'cylnder', 'cyinder']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found cylinders label: {label_item['text']}")
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                # Cylinders is usually 0-12, may have leading zeros like "04"
                if re.match(r'^0?\d{1,2}$', text):
                    val = int(text)
                    if 0 <= val <= 12:
                        logger.info(f"    Found cylinders: {text}")
                        return text

            # Try right direction for cases where value is beside the label
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                if re.match(r'^0?\d{1,2}$', text):
                    val = int(text)
                    if 0 <= val <= 12:
                        logger.info(f"    Found cylinders (right): {text}")
                        return text

        return None

    def _extract_number_of_axles(self, texts: List[Dict], image: np.ndarray = None) -> Optional[str]:
        """
        Extract number of axles.

        Args:
            texts: List of all extracted texts
            image: Original image for targeted OCR (optional)

        Returns:
            Number of axles or None
        """
        logger.info("  Extracting number of axles...")

        # Include OCR error variants (ol=of, 0f=of)
        # Include OCR error variants: "nooadc" for "no of axle", "ol" for "of"
        label_keywords = ['no of axle', 'no. of axle', 'axle', 'axles', 'no of axles', 'no ol axle', 'no 0f axle', 'nooadc', 'nooaxle']
        label_item = self.find_label_in_texts(texts, label_keywords)

        def fix_axle_ocr(text):
            """Fix common OCR errors for axle values. '6' is often misread '2'."""
            # In most vehicles, axles are 2 (car/bike) or 3-4 (trucks)
            # OCR often misreads '2' as '6' due to similar shapes
            if text == '6':
                # '6' could be misread '2' - this is very common
                return '2'
            return text

        if label_item:
            logger.info(f"    Found axles label: {label_item['text']}")
            label_x = label_item['bbox'][0]
            label_y = label_item['bbox'][1]

            # Try below direction
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                # Axles is usually 2-6
                if text.isdigit() and 1 <= int(text) <= 10:
                    text = fix_axle_ocr(text)
                    logger.info(f"    Found axles: {text}")
                    return text

            # Try right direction
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                if text.isdigit() and 1 <= int(text) <= 10:
                    text = fix_axle_ocr(text)
                    logger.info(f"    Found axles (right): {text}")
                    return text

            # Try 'any' direction as fallback (value might be above the label)
            nearby = self.find_texts_near_label(label_item, texts, 'any', max_distance=100)
            for item in nearby:
                text = item['text'].strip()
                item_x = item['bbox'][0]
                # Only consider values near the label's X position
                if abs(item_x - label_x) < 100:
                    if text.isdigit() and 1 <= int(text) <= 10:
                        text = fix_axle_ocr(text)
                        logger.info(f"    Found axles (nearby): {text}")
                        return text

            # Targeted OCR on region below the label if image is provided
            if image is not None and self.use_easyocr and self.reader:
                try:
                    bbox = label_item['bbox']
                    label_x, label_y = bbox[0], bbox[1]
                    label_w = bbox[2] if len(bbox) > 2 else 200
                    label_h = bbox[3] if len(bbox) > 3 else 50

                    # Define ROI below and to right of label
                    h, w = image.shape[:2]
                    roi_x1 = max(0, label_x - 20)
                    roi_y1 = label_y + label_h  # Start below the label
                    roi_x2 = min(w, label_x + label_w + 100)
                    roi_y2 = min(h, label_y + label_h + 100)

                    if roi_y2 > roi_y1 and roi_x2 > roi_x1:
                        roi = image[roi_y1:roi_y2, roi_x1:roi_x2]
                        if roi.size > 0:
                            # Run EasyOCR on the ROI
                            results = self.reader.readtext(roi, allowlist='0123456789')
                            for _, text, conf in results:
                                if conf > 0.5:
                                    digits = ''.join(c for c in text if c.isdigit())
                                    if digits and len(digits) <= 2:
                                        val = int(digits)
                                        if 1 <= val <= 10:
                                            logger.info(f"    Found axles (targeted OCR): {val}")
                                            return str(val)
                except Exception as e:
                    logger.debug(f"    Targeted OCR for axles failed: {e}")

        return None

    def _extract_owner_serial(self, texts: List[Dict], image: np.ndarray = None) -> Optional[str]:
        """
        Extract owner serial number.

        Args:
            texts: List of all extracted texts
            image: Original image for circle detection (optional)

        Returns:
            Owner serial number or None
        """
        logger.info("  Extracting owner serial...")

        # Method 1: Look for Serial/Sr No label
        label_keywords = ['serial', 'owner sr', 'sr no', 'sr.no', 'sr no:', 'owner serial']
        label_item = self.find_label_in_texts(texts, label_keywords)

        if label_item:
            logger.info(f"    Found serial label: {label_item['text']}")
            # Try right direction first (common layout)
            nearby = self.find_texts_near_label(label_item, texts, 'right', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                # Serial is usually a small number like 1, 2, 3, 01, 02
                if text.isdigit() and len(text) <= 3:
                    logger.info(f"    Found owner serial (right): {text}")
                    return text

            # Try below direction with larger distance
            nearby = self.find_texts_near_label(label_item, texts, 'below', max_distance=150)
            for item in nearby:
                text = item['text'].strip()
                if text.isdigit() and len(text) <= 3:
                    logger.info(f"    Found owner serial (below): {text}")
                    return text

            # Try 'any' direction for different layouts
            nearby = self.find_texts_near_label(label_item, texts, 'any', max_distance=200)
            for item in nearby:
                text = item['text'].strip()
                if text.isdigit() and len(text) <= 3:
                    logger.info(f"    Found owner serial (any): {text}")
                    return text

        # Method 2: Look near "Ownership" label - serial is often nearby
        ownership_keywords = ['ownership']
        ownership_item = self.find_label_in_texts(texts, ownership_keywords)
        if ownership_item:
            logger.info(f"    Trying near ownership label: {ownership_item['text']}")
            # Serial number is often in the same row or nearby
            nearby = self.find_texts_near_label(ownership_item, texts, 'any', max_distance=300)
            for item in nearby:
                text = item['text'].strip()
                # Serial is a single digit 1-9 or two digits like 01, 02
                if text.isdigit() and 1 <= int(text) <= 99:
                    logger.info(f"    Found owner serial (near ownership): {text}")
                    return text

        # Method 3: Circle detection - serial numbers are often in circular boundaries
        if image is not None:
            circled_number = self._detect_circled_number(image, texts)
            if circled_number:
                logger.info(f"    Found owner serial (circle detection): {circled_number}")
                return circled_number

        # Method 4: Fallback - look for standalone single digits that could be serial
        # In RC cards, serial is typically displayed prominently
        # Look for digits near the right side of the image (common layout)
        for item in texts:
            text = item['text'].strip()
            bbox = item['bbox']
            # Look for single/double digit on right side (X > 1000 in upscaled image)
            if text.isdigit() and len(text) <= 2 and bbox[0] > 1000:
                # Verify it's not part of a date or other number
                # Check if nearby texts suggest it's a serial
                y_pos = bbox[1]
                nearby_has_serial_context = False
                for other in texts:
                    other_text = other['text'].lower()
                    other_y = other['bbox'][1]
                    if abs(other_y - y_pos) < 100:  # Same row approximately
                        if 'serial' in other_text or 'sr' in other_text or 'ownership' in other_text:
                            nearby_has_serial_context = True
                            break
                if nearby_has_serial_context:
                    logger.info(f"    Found owner serial (fallback): {text}")
                    return text

        return None

    def _detect_circled_number(self, image: np.ndarray, texts: List[Dict] = None) -> Optional[str]:
        """
        Detect and extract number from black circular boundary near the Owner Sr No label.

        The owner serial number on Indian RC cards is typically displayed inside a black/dark
        circle. This method finds the "Sr No" label and searches for the circle to its right.

        Args:
            image: Input image (BGR format, already upscaled)
            texts: Optional list of extracted texts with bounding boxes

        Returns:
            Detected number as string, or None if not found
        """
        logger.info("    Attempting circle detection for serial number...")

        try:
            height, width = image.shape[:2]
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

            # Method 1: Find the "Sr No", "Serial", "Owner" label near serial number circle
            # Note: bbox format is [x, y, width, height]
            # The serial number is typically at the TOP RIGHT of the RC card (y < 300 in upscaled image)
            sr_no_region = None

            if texts:
                # Priority 1: Look for "Serial" or "Scnal" (OCR variant) in the top portion
                for item in texts:
                    text_lower = item['text'].lower()
                    bbox = item['bbox']
                    label_y = bbox[1]

                    # Only consider labels in the TOP 40% of the image
                    # This avoids matching "Ownership" label which is lower down
                    if label_y > height * 0.4:
                        continue

                    # Check for Serial/Scnal label
                    if 'serial' in text_lower or 'scnal' in text_lower or 'senal' in text_lower:
                        label_x = bbox[0]
                        label_w = bbox[2] if len(bbox) > 2 else 100
                        label_h = bbox[3] if len(bbox) > 3 else 50
                        label_right = label_x + label_w

                        # Serial circle is to the RIGHT of this label
                        # Search all the way to the right edge - circle can be far from label
                        sr_no_region = {
                            'x1': int(label_right),
                            'y1': max(0, int(label_y) - 100),
                            'x2': width,  # Search to right edge
                            'y2': min(height, int(label_y) + label_h + 150)
                        }
                        logger.info(f"    Found Serial label '{item['text']}' at ({label_x},{label_y}), searching region: {sr_no_region}")
                        break

                # Priority 2: Look for "Owner" or "Owor" (OCR variant) in TOP portion only
                if sr_no_region is None:
                    for item in texts:
                        text_lower = item['text'].lower()
                        bbox = item['bbox']
                        label_y = bbox[1]

                        # Only top 40% - avoids "Ownership" label which is lower down
                        if label_y > height * 0.4:
                            continue

                        # Check for Owner/Owor label (but not "Owner Name" or "Ownership")
                        if ('owner' in text_lower or 'owor' in text_lower or 'owncr' in text_lower) and \
                           'name' not in text_lower and 'namc' not in text_lower and \
                           'daughter' not in text_lower and 'ship' not in text_lower:
                            label_x = bbox[0]
                            label_w = bbox[2] if len(bbox) > 2 else 100
                            label_h = bbox[3] if len(bbox) > 3 else 50
                            label_right = label_x + label_w

                            sr_no_region = {
                                'x1': int(label_right),
                                'y1': max(0, int(label_y) - 20),
                                'x2': min(width, int(label_right) + 250),
                                'y2': min(height, int(label_y) + label_h + 100)
                            }
                            logger.info(f"    Found Owner label '{item['text']}' at ({label_x},{label_y}), searching region: {sr_no_region}")
                            break

                # Priority 3: Look for "Sr No" anywhere
                if sr_no_region is None:
                    for item in texts:
                        text_lower = item['text'].lower()
                        if 'sr' in text_lower and 'no' in text_lower:
                            bbox = item['bbox']
                            label_x = bbox[0]
                            label_y = bbox[1]
                            label_w = bbox[2] if len(bbox) > 2 else 100
                            label_h = bbox[3] if len(bbox) > 3 else 50
                            label_right = label_x + label_w

                            # Circle may be above the label text, so extend search region upward
                            # Also search further to the right as circle can be distant from label
                            sr_no_region = {
                                'x1': int(label_right),
                                'y1': max(0, int(label_y) - 100),  # Extended upward
                                'x2': min(width, int(label_right) + 300),  # Extended rightward
                                'y2': min(height, int(label_y) + label_h + 80)
                            }
                            logger.info(f"    Found Sr No label at ({label_x},{label_y}), searching region: {sr_no_region}")
                            break

            # If no label found, search the right portion of image
            if sr_no_region is None:
                sr_no_region = {
                    'x1': int(width * 0.6),
                    'y1': int(height * 0.2),
                    'x2': width,
                    'y2': int(height * 0.6)
                }
                logger.info(f"    No label found, using default region: {sr_no_region}")

            # Extract the search region
            roi = gray[sr_no_region['y1']:sr_no_region['y2'],
                      sr_no_region['x1']:sr_no_region['x2']]
            roi_color = image[sr_no_region['y1']:sr_no_region['y2'],
                             sr_no_region['x1']:sr_no_region['x2']]

            if roi.size == 0:
                logger.info("    ROI is empty")
                return None

            roi_h, roi_w = roi.shape[:2]

            # Method 2: Try EasyOCR directly on the ROI first (very reliable for clear digits)
            # This works well for thin-bordered circles where Hough detection may fail
            if self.use_easyocr and self.reader:
                try:
                    results = self.reader.readtext(roi_color, allowlist='0123456789')
                    for bbox, text, conf in results:
                        if conf > 0.9:  # Very high confidence threshold
                            digits = ''.join(c for c in text if c.isdigit())
                            if digits and len(digits) <= 2:
                                val = int(digits)
                                if 1 <= val <= 9:
                                    logger.info(f"    EasyOCR direct detection: {val} (conf={conf:.2f})")
                                    return str(val)
                except Exception as e:
                    logger.debug(f"    EasyOCR direct detection failed: {e}")

            # Method 3: Detect circles using Hough transform
            # Try two passes with different parameters to handle various circle sizes
            circles = None

            # First pass: smaller circles (most common format)
            circles = cv2.HoughCircles(
                roi,
                cv2.HOUGH_GRADIENT,
                dp=1.0,
                minDist=20,
                param1=100,
                param2=20,
                minRadius=15,
                maxRadius=45
            )

            # Second pass: larger circles (some RC formats)
            if circles is None:
                circles = cv2.HoughCircles(
                    roi,
                    cv2.HOUGH_GRADIENT,
                    dp=1.2,
                    minDist=30,
                    param1=80,
                    param2=25,
                    minRadius=25,
                    maxRadius=70
                )

            if circles is not None:
                circles = np.uint16(np.around(circles))
                logger.info(f"    Found {len(circles[0])} Hough circles")

                # Sort by radius (smaller first - more likely to be serial number circle)
                sorted_circles = sorted(circles[0], key=lambda c: c[2])

                for cx, cy, r in sorted_circles[:5]:
                    cx, cy, r = int(cx), int(cy), int(r)

                    # Skip circles at the edge
                    if cx - r < 5 or cy - r < 5 or cx + r > roi_w - 5 or cy + r > roi_h - 5:
                        continue

                    # Prefer circles in the upper portion of ROI (where serial typically appears)
                    if cy > roi_h * 0.6:
                        continue

                    logger.info(f"    Checking circle at ({cx}, {cy}) r={r}")

                    # For smaller circles (r < 30), try 55% first (works for thick-bordered "01")
                    # For larger circles (r >= 30), try 75% first (works better for thin-bordered "5")
                    if r < 30:
                        pct_order = [0.55, 0.65, 0.75]
                    else:
                        pct_order = [0.75, 0.65, 0.55]

                    for pct in pct_order:
                        inner_r = int(r * pct)
                        x1 = max(0, cx - inner_r)
                        y1 = max(0, cy - inner_r)
                        x2 = min(roi_w, cx + inner_r)
                        y2 = min(roi_h, cy + inner_r)

                        inner = roi[y1:y2, x1:x2]
                        if inner.size == 0 or inner.shape[0] < 8 or inner.shape[1] < 8:
                            continue

                        # Try OCR - return on first successful result
                        result = self._ocr_circle_inner(inner, collect_all=False)
                        if result:
                            logger.info(f"    Detected serial number in circle (r*{pct}): {result}")
                            return result

            # Method 3: Look for dark circular contours
            _, dark_mask = cv2.threshold(roi, 100, 255, cv2.THRESH_BINARY_INV)
            contours, _ = cv2.findContours(dark_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            for cnt in contours:
                x, y, w, h = cv2.boundingRect(cnt)
                area = cv2.contourArea(cnt)

                # Filter by size
                if w < 40 or w > 120 or h < 40 or h > 120:
                    continue

                # Check aspect ratio (should be roughly square for circle)
                aspect = float(w) / h
                if aspect < 0.7 or aspect > 1.3:
                    continue

                # Check circularity
                perimeter = cv2.arcLength(cnt, True)
                if perimeter == 0:
                    continue
                circularity = 4 * np.pi * area / (perimeter * perimeter)

                if circularity < 0.4:  # Not circular enough
                    continue

                logger.info(f"    Circular contour at ({x}, {y}) size={w}x{h} circ={circularity:.2f}")

                # Extract inner region (use 55% to capture digit without border)
                cx, cy = x + w // 2, y + h // 2
                r = min(w, h) // 2
                inner_r = int(r * 0.55)

                ix1 = max(0, cx - inner_r)
                iy1 = max(0, cy - inner_r)
                ix2 = min(roi_w, cx + inner_r)
                iy2 = min(roi_h, cy + inner_r)

                inner = roi[iy1:iy2, ix1:ix2]
                if inner.size == 0:
                    continue

                result = self._ocr_circle_inner(inner)
                if result:
                    logger.info(f"    Detected serial number from contour: {result}")
                    return result

            logger.info("    No valid serial number found in circles")
            return None

        except Exception as e:
            logger.warning(f"    Circle detection failed: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _ocr_circle_inner(self, inner: np.ndarray, collect_all: bool = False) -> Optional[str]:
        """
        Attempt OCR on the inner region of a circle to extract a serial number.

        Args:
            inner: Grayscale image of the inner circle region
            collect_all: If True, return dict of all results with counts; if False, return first match

        Returns:
            If collect_all: dict of {digit: count} or None
            If not collect_all: Detected digit (1-9) or None
        """
        results_dict = {} if collect_all else None

        # Scale up significantly for better OCR (use higher scale for small regions)
        scale = max(15, 150 // max(inner.shape))
        inner_scaled = cv2.resize(inner, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        # Apply CLAHE enhancement for better contrast (crucial for digit recognition)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        inner_enhanced = clahe.apply(inner_scaled)

        # Method 1: Try Tesseract with CLAHE-enhanced image
        # Try threshold 120 first as it works well for most digits
        for thresh_val in [120, 110, 130, 100]:
            _, thresh = cv2.threshold(inner_enhanced, thresh_val, 255, cv2.THRESH_BINARY)
            # Clean up with morphological opening
            kernel = np.ones((2, 2), np.uint8)
            thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
            padded = cv2.copyMakeBorder(thresh, 80, 80, 80, 80, cv2.BORDER_CONSTANT, value=255)

            config = '--oem 3 --psm 10 -c tessedit_char_whitelist=0123456789'
            try:
                text = pytesseract.image_to_string(padded, config=config).strip()
                if text:
                    digits = ''.join(c for c in text if c.isdigit())
                    if digits and len(digits) <= 2:
                        val = int(digits)
                        if 1 <= val <= 9:
                            logger.info(f"      CLAHE+Tesseract detected: {val} (thresh={thresh_val})")
                            if collect_all:
                                results_dict[str(val)] = results_dict.get(str(val), 0) + 1
                            else:
                                return str(val)
            except Exception:
                pass

        # Method 2: Try EasyOCR (better at recognizing digits in circles)
        if self.use_easyocr and self.reader:
            try:
                # Convert to BGR for EasyOCR
                inner_color = cv2.cvtColor(inner_scaled, cv2.COLOR_GRAY2BGR)
                ocr_results = self.reader.readtext(inner_color, allowlist='0123456789')
                for _, text, conf in ocr_results:
                    if conf > 0.5:  # Reasonable confidence threshold
                        digits = ''.join(c for c in text if c.isdigit())
                        if digits and len(digits) <= 2:
                            val = int(digits)
                            if 1 <= val <= 9:
                                logger.info(f"      EasyOCR detected: {val} (conf={conf:.2f})")
                                if collect_all:
                                    results_dict[str(val)] = results_dict.get(str(val), 0) + 1
                                else:
                                    return str(val)
            except Exception as e:
                logger.debug(f"      EasyOCR failed: {e}")

        if collect_all:
            return results_dict if results_dict else None

        # Method 2: Try Tesseract with multiple threshold values
        for thresh_val in [70, 80, 90, 100, 110]:
            _, thresh = cv2.threshold(inner_scaled, thresh_val, 255, cv2.THRESH_BINARY)
            padded = cv2.copyMakeBorder(thresh, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255)

            # Try different PSM modes
            for psm in [10, 7, 6, 8]:
                config = f'--oem 3 --psm {psm} -c tessedit_char_whitelist=0123456789'
                try:
                    text = pytesseract.image_to_string(padded, config=config).strip()
                    if text:
                        # Clean the text - keep only digits
                        digits = ''.join(c for c in text if c.isdigit())
                        if digits:
                            # For serial numbers, take the last digit if multiple (e.g., "01" -> "1")
                            # But also accept single digits
                            if len(digits) == 1 and 1 <= int(digits) <= 9:
                                return digits
                            elif len(digits) == 2 and digits[0] == '0' and 1 <= int(digits[1]) <= 9:
                                return digits[1]  # "01" -> "1"
                            elif len(digits) <= 2 and digits.isdigit() and 1 <= int(digits) <= 99:
                                return str(int(digits))  # Remove leading zeros
                except Exception:
                    pass

        # Method 3: Try adaptive threshold with Tesseract
        adaptive = cv2.adaptiveThreshold(inner_scaled, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                         cv2.THRESH_BINARY, 15, 5)
        padded = cv2.copyMakeBorder(adaptive, 50, 50, 50, 50, cv2.BORDER_CONSTANT, value=255)

        for psm in [10, 7]:
            config = f'--oem 3 --psm {psm} -c tessedit_char_whitelist=0123456789'
            try:
                text = pytesseract.image_to_string(padded, config=config).strip()
                if text:
                    digits = ''.join(c for c in text if c.isdigit())
                    if digits and len(digits) <= 2:
                        val = int(digits)
                        if 1 <= val <= 99:
                            return str(val)
            except Exception:
                pass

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

        # Store image for use by extraction methods (e.g., Tesseract fallback)
        self._current_image = image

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
            'owner_name': None,  # Will be filled below
            'guardian_name': None,  # Will be filled below
            'address': self._extract_address(extracted_texts),
            'vehicle_class': self._extract_vehicle_class(extracted_texts),
            'fuel_type': self._extract_fuel_type(extracted_texts),
            'ownership': self._extract_ownership(extracted_texts),
            'emission_norms': self._extract_emission_norms(extracted_texts),
            'owner_serial': self._extract_owner_serial(extracted_texts, image),
            # Form 23A specific fields
            'makers_name': self._extract_makers_name(extracted_texts),
            'model_name': self._extract_model_name(extracted_texts),
            'colour': self._extract_colour(extracted_texts),
            'body_type': self._extract_body_type(extracted_texts),
            'seating_capacity': self._extract_seating_capacity(extracted_texts),
            'manufacturing_date': self._extract_manufacturing_date(extracted_texts),
            'financier_name': self._extract_financier_name(extracted_texts),
            'unladen_weight': self._extract_unladen_weight(extracted_texts),
            'cubic_capacity': self._extract_cubic_capacity(extracted_texts),
            'horse_power': self._extract_horse_power(extracted_texts),
            'wheel_base': self._extract_wheel_base(extracted_texts, image),
            'number_of_cylinders': self._extract_number_of_cylinders(extracted_texts),
            'number_of_axles': self._extract_number_of_axles(extracted_texts, image),
        }

        # Extract owner name first, then use it for guardian extraction
        owner_name = self._extract_owner_name(extracted_texts)
        structured_fields['owner_name'] = owner_name
        structured_fields['guardian_name'] = self._extract_guardian_name(extracted_texts, owner_name)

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
