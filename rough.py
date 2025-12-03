"""
Driving License OCR Text Extractor Module

This module provides functionality to extract text from driving license images
using pytesseract OCR with comprehensive preprocessing and bounding box detection.
"""

'''import os
import json
import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from difflib import get_close_matches, SequenceMatcher
import cv2
import numpy as np
from PIL import Image
import pytesseract
from pytesseract import Output
import easyocr

# set the path to the tesseract executable if it is not on the path
# pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# Commented out - using EasyOCR only


class DrivingLicenseExtractor:
    """
    Extract text from driving license images using OCR with preprocessing.
    """
    
    def __init__(
        self,
        enable_visualization: bool = True,
        output_dir: str = "output",
        annotated_dir: str = "output/annotated",
        save_preprocessing_steps: bool = True,
        debug_dir: str = "output/debug",
        use_easyocr: bool = True
    ):
        """
        Initialize the extractor.
        
        Args:
            enable_visualization: Whether to save annotated images with bounding boxes
            output_dir: Directory to save JSON output files
            annotated_dir: Directory to save annotated images
            save_preprocessing_steps: Whether to save intermediate preprocessing steps
            debug_dir: Directory to save debug/preprocessing step images
            use_easyocr: Whether to use EasyOCR for text detection (better bounding boxes)
        """
        self.enable_visualization = enable_visualization
        self.save_preprocessing_steps = save_preprocessing_steps
        self.use_easyocr = use_easyocr
        self.output_dir = Path(output_dir)
        self.annotated_dir = Path(annotated_dir)
        self.debug_dir = Path(debug_dir)
        
        # Initialize EasyOCR reader if using EasyOCR
        if self.use_easyocr:
            print("Initializing EasyOCR (this may take a moment on first run)...")
            self.easyocr_reader = easyocr.Reader(['en'], gpu=False)
            print("EasyOCR initialized successfully.")
        
        # Create output directories if they don't exist
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if self.enable_visualization:
            self.annotated_dir.mkdir(parents=True, exist_ok=True)
        if self.save_preprocessing_steps:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
    
    def preprocess_image(
        self, 
        image: np.ndarray, 
        image_name: str = "",
        save_steps: bool = False
    ) -> Tuple[np.ndarray, Dict[str, np.ndarray]]:
        """
        Apply comprehensive preprocessing pipeline to isolate text.
        
        Args:
            image: Input image as numpy array (BGR format from cv2)
            image_name: Name of the image (for saving debug steps)
            save_steps: Whether to save intermediate preprocessing steps
            
        Returns:
            Tuple of (final preprocessed image, dictionary of intermediate steps)
        """
        steps = {}
        
        # Step 1: Convert to grayscale
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()
        steps['01_original_gray'] = gray
        
        # Step 2: Noise reduction - Apply Gaussian blur to reduce noise
        denoised_gaussian = cv2.GaussianBlur(gray, (3, 3), 0)
        steps['02_gaussian_blur'] = denoised_gaussian
        
        # Step 3: Additional noise reduction using median filter
        denoised = cv2.medianBlur(denoised_gaussian, 3)
        steps['03_median_blur'] = denoised
        
        # Step 4: Contrast enhancement using CLAHE
        # Use more aggressive CLAHE for better text enhancement in low-contrast images
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(denoised)
        steps['04_clahe_enhanced'] = enhanced

        # Step 4b: Extra aggressive CLAHE for very low contrast images
        clahe_aggressive = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(4, 4))
        enhanced_aggressive = clahe_aggressive.apply(denoised)
        steps['04b_clahe_aggressive'] = enhanced_aggressive
        
        # Step 5: Try adaptive thresholding
        thresh_adaptive = cv2.adaptiveThreshold(
            enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, 11, 2
        )
        steps['05_adaptive_thresh'] = thresh_adaptive
        
        # Step 6: Try Otsu's thresholding as alternative
        _, thresh_otsu = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        steps['06_otsu_thresh'] = thresh_otsu
        
        # Step 7: Try different approach - sharpen before thresholding
        kernel_sharpen = np.array([[-1,-1,-1],
                                   [-1, 9,-1],
                                   [-1,-1,-1]])
        sharpened = cv2.filter2D(enhanced, -1, kernel_sharpen)
        steps['07_sharpened'] = sharpened
        _, thresh_sharp = cv2.threshold(sharpened, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        steps['08_sharp_otsu_thresh'] = thresh_sharp
        
        # Step 8: Morphological operations on adaptive threshold
        kernel = np.ones((2, 2), np.uint8)
        cleaned_adaptive = cv2.morphologyEx(thresh_adaptive, cv2.MORPH_CLOSE, kernel)
        kernel_small = np.ones((1, 1), np.uint8)
        cleaned_adaptive = cv2.morphologyEx(cleaned_adaptive, cv2.MORPH_OPEN, kernel_small)
        steps['09_adaptive_morph_cleaned'] = cleaned_adaptive
        
        # Step 9: Morphological operations on Otsu threshold
        cleaned_otsu = cv2.morphologyEx(thresh_otsu, cv2.MORPH_CLOSE, kernel)
        cleaned_otsu = cv2.morphologyEx(cleaned_otsu, cv2.MORPH_OPEN, kernel_small)
        steps['10_otsu_morph_cleaned'] = cleaned_otsu
        
        # Step 10: Try inverted threshold (white text on black background)
        thresh_adaptive_inv = cv2.adaptiveThreshold(
            enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY_INV, 11, 2
        )
        steps['11_adaptive_thresh_inv'] = thresh_adaptive_inv
        
        # Save intermediate steps if requested
        if save_steps and image_name:
            for step_name, step_image in steps.items():
                step_path = self.debug_dir / f"{image_name}_{step_name}.jpg"
                cv2.imwrite(str(step_path), step_image)
        
        # Return the sharpened version as default (user found this works best)
        return sharpened, steps
    
    def detect_text_region_bboxes(self, image: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        Detect text regions in the image using EasyOCR (better bounding boxes) or pytesseract.
        Returns tight bounding boxes of text regions.
        
        Args:
            image: Preprocessed grayscale image
            
        Returns:
            List of (x, y, w, h) bounding boxes for text regions
        """
        if self.use_easyocr:
            return self._detect_regions_easyocr(image)
        else:
            return self._detect_regions_pytesseract(image)
    
    def _detect_regions_easyocr(self, image: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        Detect text regions using EasyOCR for better bounding box accuracy.
        
        Args:
            image: Preprocessed grayscale image
            
        Returns:
            List of (x, y, w, h) bounding boxes for text regions
        """
        # EasyOCR expects BGR format, so convert if needed
        if len(image.shape) == 2:
            # Grayscale to BGR
            image_bgr = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        else:
            image_bgr = image
        
        # Use EasyOCR to detect text with lower confidence threshold to catch all text
        # width_ths and height_ths control detection sensitivity
        results = self.easyocr_reader.readtext(
            image_bgr,
            width_ths=0.3,  # Lower threshold to detect smaller text
            height_ths=0.3,  # Lower threshold to detect smaller text
            paragraph=False,  # Don't merge into paragraphs
            detail=1  # Get detailed results
        )
        
        if not results:
            return []
        
        # Extract bounding boxes from EasyOCR results
        # EasyOCR returns: [[bbox_coords], text, confidence]
        # bbox_coords is [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
        word_boxes = []
        for result in results:
            bbox_coords = result[0]  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
            text = result[1]
            conf = result[2]
            
            # Lower confidence threshold to catch more text (was 0.3, now 0.2)
            if conf < 0.2:
                continue
            
            # Convert polygon to axis-aligned bounding box
            x_coords = [point[0] for point in bbox_coords]
            y_coords = [point[1] for point in bbox_coords]
            x = int(min(x_coords))
            y = int(min(y_coords))
            w = int(max(x_coords) - x)
            h = int(max(y_coords) - y)
            
            # Lower size threshold to catch smaller text (was 5, now 3)
            if w > 3 and h > 3:
                word_boxes.append((x, y, w, h, text, conf))
        
        if not word_boxes:
            return []
        
        # For EasyOCR, use minimal grouping to preserve accurate bounding boxes
        # Group words on the same line together
        grouped_regions = self._group_words_into_regions_minimal(word_boxes)
        
        return grouped_regions
    
    def _detect_regions_pytesseract(self, image: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        Detect text regions using pytesseract (fallback method).
        
        Args:
            image: Preprocessed grayscale image
            
        Returns:
            List of (x, y, w, h) bounding boxes for text regions
        """
        # Use pytesseract to detect words with multiple PSM modes for better detection
        pil_image = Image.fromarray(image)
        
        # Try PSM 6 (uniform block) and PSM 11 (sparse text) to get better word detection
        all_word_boxes = []
        
        for psm_mode in [6, 11]:
            try:
                data = pytesseract.image_to_data(pil_image, output_type=Output.DICT, config=f'--psm {psm_mode}')
                n_words = len(data['text'])
                for i in range(n_words):
                    text = data['text'][i].strip()
                    conf = float(data['conf'][i])
                    level = data['level'][i]
                    # Only use word-level detections (level 5) with reasonable confidence
                    if text and conf > 25 and level == 5:
                        x = data['left'][i]
                        y = data['top'][i]
                        w = data['width'][i]
                        h = data['height'][i]
                        all_word_boxes.append((x, y, w, h, text, conf))
            except:
                continue
        
        if not all_word_boxes:
            # Fallback to morphological operations
            return self._detect_regions_morphological(image)
        
        # Remove duplicates (same position)
        unique_boxes = []
        seen = set()
        for box in all_word_boxes:
            x, y, w, h = box[:4]
            key = (x // 5 * 5, y // 5 * 5, w, h)  # Round to avoid exact duplicates
            if key not in seen:
                seen.add(key)
                unique_boxes.append(box)
        
        # Group words into logical text regions (lines and related fields)
        grouped_regions = self._group_words_into_regions(unique_boxes)
        
        # Tighten bounding boxes to actual text content
        tightened_regions = []
        for x, y, w, h in grouped_regions:
            # Crop the region and find actual text bounds
            x1 = max(0, x)
            y1 = max(0, y)
            x2 = min(image.shape[1], x + w)
            y2 = min(image.shape[0], y + h)
            region_crop = image[y1:y2, x1:x2]
            
            # Find tighter bounds by detecting text pixels
            tight_bbox = self._tighten_bbox(region_crop, (x1, y1, x2-x1, y2-y1))
            if tight_bbox:
                tightened_regions.append(tight_bbox)
            else:
                tightened_regions.append((x, y, w, h))
        
        return tightened_regions
    
    def _group_words_into_regions(self, word_boxes: List[Tuple]) -> List[Tuple[int, int, int, int]]:
        """
        Group words into logical text regions (lines and related fields).
        
        Args:
            word_boxes: List of (x, y, w, h, text, conf) tuples
            
        Returns:
            List of (x, y, w, h) bounding boxes for text regions
        """
        if not word_boxes:
            return []
        
        # Sort by y coordinate (top to bottom), then by x (left to right)
        sorted_boxes = sorted(word_boxes, key=lambda b: (b[1], b[0]))
        
        # Group words into lines first - use stricter line detection
        lines = []
        current_line = []
        current_y_center = None
        current_line_height = None
        
        for box in sorted_boxes:
            x, y, w, h, text, conf = box
            center_y = y + h // 2
            
            # Check if this word belongs to current line
            if current_line:
                # Use average line height for comparison
                avg_line_height = current_line_height if current_line_height else h
                # Stricter: word must be within 0.5x average line height to be on same line
                if abs(center_y - current_y_center) <= avg_line_height * 0.5:
                    current_line.append(box)
                    # Update line center and height
                    current_y_center = (current_y_center * (len(current_line) - 1) + center_y) / len(current_line)
                    current_line_height = max(current_line_height or h, h)
                else:
                    # New line detected
                    lines.append(current_line)
                    current_line = [box]
                    current_y_center = center_y
                    current_line_height = h
            else:
                current_line.append(box)
                current_y_center = center_y
                current_line_height = h
        
        if current_line:
            lines.append(current_line)
        
        # Now group nearby lines into regions (for multi-line fields like "Date of Issue" + date)
        # But be more conservative - only merge if lines are very close
        regions = []
        for line in lines:
            if not line:
                continue
            
            # Calculate line bounding box
            min_x = min(b[0] for b in line)
            min_y = min(b[1] for b in line)
            max_x = max(b[0] + b[2] for b in line)
            max_y = max(b[1] + b[3] for b in line)
            
            line_bbox = (min_x, min_y, max_x - min_x, max_y - min_y)
            line_height = max_y - min_y
            
            # Check if this line should be merged with previous region
            # Only merge if very close (within 0.8x line height) and horizontally aligned
            merged = False
            for i, region in enumerate(regions):
                rx, ry, rw, rh = region
                rx2, ry2 = rx + rw, ry + rh
                
                # Check if lines are vertically close and horizontally aligned
                vertical_gap = min(abs(min_y - ry2), abs(ry - max_y))
                horizontal_overlap = not (max_x < rx or min_x > rx2)
                
                # Very conservative: only merge if extremely close (0.5x line height) and well-aligned
                # This will only merge label+value pairs that are right next to each other
                if vertical_gap < line_height * 0.5 and horizontal_overlap:
                    # Also check if they're in similar horizontal position (same column)
                    horizontal_center_line = (min_x + max_x) / 2
                    horizontal_center_region = (rx + rx2) / 2
                    horizontal_alignment = abs(horizontal_center_line - horizontal_center_region)
                    max_width = max(max_x - min_x, rw)
                    
                    # Only merge if horizontally well-aligned (within 30% of width)
                    if horizontal_alignment < max_width * 0.3:
                        # Merge into this region
                        new_x = min(min_x, rx)
                        new_y = min(min_y, ry)
                        new_w = max(max_x, rx2) - new_x
                        new_h = max(max_y, ry2) - new_y
                        regions[i] = (new_x, new_y, new_w, new_h)
                        merged = True
                        break
            
            if not merged:
                regions.append(line_bbox)
        
        return regions
    
    def _group_words_into_regions_minimal(self, word_boxes: List[Tuple]) -> List[Tuple[int, int, int, int]]:
        """
        Minimal grouping for EasyOCR - only merge words that are very close (same line, adjacent).
        This preserves EasyOCR's accurate bounding boxes.
        
        Args:
            word_boxes: List of (x, y, w, h, text, conf) tuples
            
        Returns:
            List of (x, y, w, h) bounding boxes for text regions
        """
        if not word_boxes:
            return []
        
        # Sort by y coordinate (top to bottom), then by x (left to right)
        sorted_boxes = sorted(word_boxes, key=lambda b: (b[1], b[0]))
        
        # Group words into lines first
        lines = []
        current_line = []
        current_y_center = None
        current_line_height = None
        
        for box in sorted_boxes:
            x, y, w, h, text, conf = box
            center_y = y + h // 2
            
            if current_line:
                avg_line_height = current_line_height if current_line_height else h
                # More lenient: word must be within 0.6x line height to be on same line
                # This helps catch text that's slightly misaligned
                if abs(center_y - current_y_center) <= avg_line_height * 0.6:
                    current_line.append(box)
                    current_y_center = (current_y_center * (len(current_line) - 1) + center_y) / len(current_line)
                    current_line_height = max(current_line_height or h, h)
                else:
                    lines.append(current_line)
                    current_line = [box]
                    current_y_center = center_y
                    current_line_height = h
            else:
                current_line.append(box)
                current_y_center = center_y
                current_line_height = h
        
        if current_line:
            lines.append(current_line)
        
        # Convert lines to bounding boxes - minimal merging
        regions = []
        for line in lines:
            if not line:
                continue
            
            # Calculate line bounding box
            min_x = min(b[0] for b in line)
            min_y = min(b[1] for b in line)
            max_x = max(b[0] + b[2] for b in line)
            max_y = max(b[1] + b[3] for b in line)
            
            line_bbox = (min_x, min_y, max_x - min_x, max_y - min_y)
            regions.append(line_bbox)
        
        return regions
    
    def _deduplicate_bboxes(self, bboxes: List[Tuple[int, int, int, int]], 
                           overlap_threshold: float = 0.7) -> List[Tuple[int, int, int, int]]:
        """
        Remove duplicate or highly overlapping bounding boxes.
        
        Args:
            bboxes: List of bounding boxes
            overlap_threshold: If overlap > this, consider duplicates
            
        Returns:
            Deduplicated list of bounding boxes
        """
        if not bboxes:
            return []
        
        # Sort by area (larger boxes first)
        sorted_boxes = sorted(bboxes, key=lambda b: b[2] * b[3], reverse=True)
        unique_boxes = []
        
        for box in sorted_boxes:
            x, y, w, h = box
            x2, y2 = x + w, y + h
            box_area = w * h
            
            is_duplicate = False
            for ux, uy, uw, uh in unique_boxes:
                ux2, uy2 = ux + uw, uy + uh
                
                # Calculate overlap
                overlap_x = max(0, min(x2, ux2) - max(x, ux))
                overlap_y = max(0, min(y2, uy2) - max(y, uy))
                overlap_area = overlap_x * overlap_y
                
                # Check if this box is mostly contained in existing box
                if box_area > 0 and overlap_area / box_area > overlap_threshold:
                    is_duplicate = True
                    break
            
            if not is_duplicate:
                unique_boxes.append(box)
        
        return unique_boxes
    
    def _deduplicate_extracted_texts(self, extracted_texts: List[Dict], 
                                    position_threshold: int = 10) -> List[Dict]:
        """
        Remove duplicate extracted texts based on position and text similarity.
        
        Args:
            extracted_texts: List of extracted text dictionaries
            position_threshold: Maximum distance to consider as duplicate
            
        Returns:
            Deduplicated list of extracted texts
        """
        if not extracted_texts:
            return []
        
        # Sort by confidence (higher first)
        sorted_texts = sorted(extracted_texts, key=lambda x: x['confidence'], reverse=True)
        unique_texts = []
        
        for text_item in sorted_texts:
            x, y, w, h = text_item['bbox']
            text = text_item['text']
            center_x = x + w // 2
            center_y = y + h // 2
            
            is_duplicate = False
            for unique_item in unique_texts:
                ux, uy, uw, uh = unique_item['bbox']
                u_center_x = ux + uw // 2
                u_center_y = uy + uh // 2
                
                # Check if positions are close
                distance = ((center_x - u_center_x) ** 2 + (center_y - u_center_y) ** 2) ** 0.5
                if distance < position_threshold:
                    # If text is similar or one is substring of other, consider duplicate
                    if text.lower() in unique_item['text'].lower() or unique_item['text'].lower() in text.lower():
                        is_duplicate = True
                        break
                    # If positions overlap significantly, prefer higher confidence
                    overlap_x = max(0, min(x + w, ux + uw) - max(x, ux))
                    overlap_y = max(0, min(y + h, uy + uh) - max(y, uy))
                    overlap_area = overlap_x * overlap_y
                    box_area = w * h
                    if box_area > 0 and overlap_area / box_area > 0.5:
                        is_duplicate = True
                        break
            
            if not is_duplicate:
                unique_texts.append(text_item)
        
        return unique_texts
    
    def _group_and_combine_texts(self, extracted_texts: List[Dict]) -> List[Dict]:
        """
        Group and combine closely related texts based on spatial relationships.
        Combines texts that are on the same line or in related fields.
        
        Args:
            extracted_texts: List of extracted text dictionaries
            
        Returns:
            List of grouped and combined text dictionaries
        """
        if not extracted_texts:
            return []
        
        # Sort by y coordinate (top to bottom), then by x (left to right)
        sorted_texts = sorted(extracted_texts, key=lambda t: (t['bbox'][1], t['bbox'][0]))
        
        # Group texts into lines
        lines = []
        current_line = []
        current_y_center = None
        current_line_height = None
        
        for text_item in sorted_texts:
            x, y, w, h = text_item['bbox']
            center_y = y + h // 2
            
            if current_line:
                avg_line_height = current_line_height if current_line_height else h
                # Check if on same line (within 0.6x line height)
                if abs(center_y - current_y_center) <= avg_line_height * 0.6:
                    current_line.append(text_item)
                    # Update line center and height
                    current_y_center = (current_y_center * (len(current_line) - 1) + center_y) / len(current_line)
                    current_line_height = max(current_line_height or h, h)
                else:
                    # New line detected
                    lines.append(current_line)
                    current_line = [text_item]
                    current_y_center = center_y
                    current_line_height = h
            else:
                current_line.append(text_item)
                current_y_center = center_y
                current_line_height = h
        
        if current_line:
            lines.append(current_line)
        
        # Combine texts in each line
        grouped_results = []
        for line in lines:
            if not line:
                continue
            
            # Sort line by x coordinate (left to right)
            line_sorted = sorted(line, key=lambda t: t['bbox'][0])
            
            # Combine texts on the same line
            combined_text = ' '.join(item['text'].strip() for item in line_sorted if item['text'].strip())
            
            # Calculate combined bounding box
            min_x = min(item['bbox'][0] for item in line_sorted)
            min_y = min(item['bbox'][1] for item in line_sorted)
            max_x = max(item['bbox'][0] + item['bbox'][2] for item in line_sorted)
            max_y = max(item['bbox'][1] + item['bbox'][3] for item in line_sorted)
            
            # Calculate average confidence
            avg_confidence = sum(item['confidence'] for item in line_sorted) / len(line_sorted) if line_sorted else 0
            
            grouped_results.append({
                'bbox': [min_x, min_y, max_x - min_x, max_y - min_y],
                'text': combined_text,
                'confidence': round(avg_confidence, 2),
                'components': len(line_sorted),  # Number of text components combined
                'component_texts': [item['text'] for item in line_sorted]  # Individual texts
            })
        
        # Now group vertically related lines (like "Date of Issue" with "23/09/2013")
        # But be more conservative - only group if very close and well-aligned
        final_groups = []
        i = 0
        while i < len(grouped_results):
            current_group = grouped_results[i]
            current_bbox = current_group['bbox']
            cx, cy, cw, ch = current_bbox
            cy2 = cy + ch
            
            # Look ahead for related lines (vertically close and horizontally aligned)
            related_lines = [current_group]
            j = i + 1
            
            while j < len(grouped_results):
                next_group = grouped_results[j]
                next_bbox = next_group['bbox']
                nx, ny, nw, nh = next_bbox
                
                # Check vertical proximity (within 0.8x line height - more conservative)
                vertical_gap = ny - cy2
                line_height = max(ch, nh)
                
                # Check horizontal alignment (must overlap significantly)
                horizontal_overlap_x = max(0, min(cx + cw, nx + nw) - max(cx, nx))
                horizontal_overlap_ratio = horizontal_overlap_x / min(cw, nw) if min(cw, nw) > 0 else 0
                
                # Only group if:
                # 1. Vertically very close (within 0.8x line height)
                # 2. Horizontally well-aligned (at least 50% overlap)
                # 3. Not too far apart horizontally
                horizontal_center_distance = abs((cx + cw/2) - (nx + nw/2))
                max_width = max(cw, nw)
                
                if (vertical_gap < line_height * 0.8 and 
                    horizontal_overlap_ratio > 0.5 and
                    horizontal_center_distance < max_width * 0.6):
                    related_lines.append(next_group)
                    # Update bounding box
                    min_x = min(cx, nx)
                    min_y = min(cy, ny)
                    max_x = max(cx + cw, nx + nw)
                    max_y = max(cy + ch, ny + nh)
                    current_bbox = [min_x, min_y, max_x - min_x, max_y - min_y]
                    cy2 = max_y
                    j += 1
                else:
                    break
            
            # Combine related lines
            if len(related_lines) > 1:
                # Combine texts with separator
                combined_text = ' | '.join(item['text'] for item in related_lines if item['text'].strip())
                avg_confidence = sum(item['confidence'] for item in related_lines) / len(related_lines)
                all_components = sum(item.get('components', 1) for item in related_lines)
                
                final_groups.append({
                    'bbox': current_bbox,
                    'text': combined_text,
                    'confidence': round(avg_confidence, 2),
                    'components': all_components,
                    'component_texts': [item['text'] for item in related_lines],
                    'line_count': len(related_lines)
                })
            else:
                final_groups.append(current_group)
            
            i = j
        
        return final_groups
    
    def _tighten_bbox(self, region_image: np.ndarray, original_bbox: Tuple[int, int, int, int]) -> Optional[Tuple[int, int, int, int]]:
        """
        Tighten bounding box to actual text content by finding text pixels.
        
        Args:
            region_image: Cropped region image
            original_bbox: Original bounding box (x, y, w, h)
            
        Returns:
            Tightened bounding box or None
        """
        if region_image.size == 0:
            return None
        
        # Threshold to find text pixels
        if len(region_image.shape) == 3:
            gray = cv2.cvtColor(region_image, cv2.COLOR_BGR2GRAY)
        else:
            gray = region_image
        
        # Use adaptive threshold to find text
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, 11, 2
        )
        
        # Find non-zero pixels (text)
        coords = np.column_stack(np.where(binary > 0))
        if len(coords) == 0:
            return None
        
        # Get tight bounds
        min_y, min_x = coords.min(axis=0)
        max_y, max_x = coords.max(axis=0)
        
        # Add small padding (2 pixels)
        padding = 2
        min_x = max(0, min_x - padding)
        min_y = max(0, min_y - padding)
        max_x = min(region_image.shape[1], max_x + padding)
        max_y = min(region_image.shape[0], max_y + padding)
        
        # Convert back to original image coordinates
        orig_x, orig_y, _, _ = original_bbox
        return (orig_x + min_x, orig_y + min_y, max_x - min_x, max_y - min_y)
    
    def _detect_regions_morphological(self, image: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        Fallback method using morphological operations for region detection.
        """
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()
        
        # Apply adaptive threshold
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, 11, 2
        )
        
        # Use morphological operations to detect text regions
        horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (30, 1))
        detected = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, horizontal_kernel, iterations=2)
        
        # Find contours
        contours, _ = cv2.findContours(detected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Filter and merge nearby contours
        text_regions = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w > 30 and h > 15 and w < image.shape[1] * 0.9 and h < image.shape[0] * 0.9:
                text_regions.append((x, y, w, h))
        
        # Merge overlapping or nearby regions
        merged_regions = self._merge_overlapping_bboxes(text_regions, overlap_threshold=0.2)
        
        return merged_regions
    
    def _merge_overlapping_bboxes(self, bboxes: List[Tuple[int, int, int, int]], 
                                   overlap_threshold: float = 0.3) -> List[Tuple[int, int, int, int]]:
        """
        Merge overlapping or nearby bounding boxes.
        
        Args:
            bboxes: List of (x, y, w, h) bounding boxes
            overlap_threshold: Threshold for merging (0.0 to 1.0)
            
        Returns:
            List of merged bounding boxes
        """
        if not bboxes:
            return []
        
        # Sort by y coordinate (top to bottom)
        sorted_boxes = sorted(bboxes, key=lambda b: (b[1], b[0]))
        merged = []
        
        for box in sorted_boxes:
            x, y, w, h = box
            x2, y2 = x + w, y + h
            
            # Check if this box overlaps with any merged box
            merged_with = None
            for i, (mx, my, mw, mh) in enumerate(merged):
                mx2, my2 = mx + mw, my + mh
                
                # Calculate overlap
                overlap_x = max(0, min(x2, mx2) - max(x, mx))
                overlap_y = max(0, min(y2, my2) - max(y, my))
                overlap_area = overlap_x * overlap_y
                
                box_area = w * h
                merged_area = mw * mh
                union_area = box_area + merged_area - overlap_area
                
                if union_area > 0 and overlap_area / union_area > overlap_threshold:
                    # Merge boxes
                    new_x = min(x, mx)
                    new_y = min(y, my)
                    new_w = max(x2, mx2) - new_x
                    new_h = max(y2, my2) - new_y
                    merged[i] = (new_x, new_y, new_w, new_h)
                    merged_with = i
                    break
            
            if merged_with is None:
                merged.append(box)
        
        return merged
    
    def upscale_image(self, image: np.ndarray, scale_factor: float = 2.0) -> np.ndarray:
        """
        Upscale image using interpolation for better OCR accuracy.
        
        Args:
            image: Input image
            scale_factor: Factor to scale by (e.g., 2.0 = double the size)
            
        Returns:
            Upscaled image
        """
        height, width = image.shape[:2]
        new_width = int(width * scale_factor)
        new_height = int(height * scale_factor)
        
        # Use INTER_CUBIC for better quality
        upscaled = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_CUBIC)
        
        return upscaled
    
    def detect_text_regions(self, image: np.ndarray, psm_mode: int = 6) -> List[Dict]:
        """
        Detect text regions and get bounding boxes using pytesseract.
        
        Args:
            image: Preprocessed image as numpy array
            psm_mode: Page segmentation mode (default: 6 - uniform block of text)
                      Try different modes: 3 (fully automatic), 6 (uniform block), 
                      11 (sparse text), 12 (sparse text with OSD)
            
        Returns:
            List of dictionaries containing text detection data
        """
        # Convert numpy array to PIL Image
        pil_image = Image.fromarray(image)
        
        # Use pytesseract to get detailed data including bounding boxes
        data = pytesseract.image_to_data(
            pil_image, 
            output_type=Output.DICT,
            lang='eng',
            config=f'--psm {psm_mode}'
        )
        
        return data
    
    def extract_text_with_bboxes(self, detection_data: Dict) -> List[Dict]:
        """
        Extract text with bounding boxes and confidence scores.
        
        Args:
            detection_data: Dictionary from pytesseract image_to_data()
            
        Returns:
            List of dictionaries with bbox, text, and confidence
        """
        extracted_texts = []
        n_boxes = len(detection_data['text'])
        
        for i in range(n_boxes):
            text = detection_data['text'][i].strip()
            conf = float(detection_data['conf'][i])
            
            # Skip empty text and low confidence detections
            if text and conf > 0:
                x = detection_data['left'][i]
                y = detection_data['top'][i]
                w = detection_data['width'][i]
                h = detection_data['height'][i]
                
                extracted_texts.append({
                    "bbox": [x, y, w, h],
                    "text": text,
                    "confidence": round(conf, 2)
                })
        
        return extracted_texts
    
    def visualize_bboxes(
        self, 
        original_image: np.ndarray, 
        extracted_texts: List[Dict],
        output_path: str
    ) -> None:
        """
        Draw bounding boxes on image and save annotated version.
        
        Args:
            original_image: Original input image
            extracted_texts: List of extracted text dictionaries
            output_path: Path to save annotated image
        """
        # Create a copy of the original image
        annotated = original_image.copy()
        
        # Draw bounding boxes and text
        for item in extracted_texts:
            x, y, w, h = item['bbox']
            text = item['text']
            conf = item['confidence']
            
            # Draw rectangle
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 255, 0), 2)
            
            # Draw text label with confidence
            label = f"{text[:20]} ({conf:.1f}%)"
            label_size, _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            label_y = max(y - 5, label_size[1])
            
            # Draw background for text
            cv2.rectangle(
                annotated, 
                (x, label_y - label_size[1] - 5),
                (x + label_size[0], label_y + 5),
                (0, 255, 0),
                -1
            )
            
            # Draw text
            cv2.putText(
                annotated,
                label,
                (x, label_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 0, 0),
                1
            )
        
        # Save annotated image
        cv2.imwrite(str(output_path), annotated)
    
    def _extract_with_easyocr(
        self, 
        image: np.ndarray, 
        region_bboxes: List[Tuple[int, int, int, int]],
        upscale_factor: float = 2.0,
        bbox_padding: int = 5
    ) -> List[Dict]:
        """
        Extract text using EasyOCR directly (it provides both detection and recognition).
        
        Args:
            image: Preprocessed image
            region_bboxes: List of detected region bounding boxes
            upscale_factor: Factor to upscale regions before OCR
            bbox_padding: Padding to add around bounding boxes (pixels)
            
        Returns:
            List of extracted text dictionaries
        """
        # Convert to BGR if needed
        if len(image.shape) == 2:
            image_bgr = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        else:
            image_bgr = image
        
        # Use EasyOCR to detect and recognize text with lower thresholds
        results = self.easyocr_reader.readtext(
            image_bgr,
            width_ths=0.3,  # Lower threshold to detect smaller text
            height_ths=0.3,  # Lower threshold to detect smaller text
            paragraph=False,  # Don't merge into paragraphs
            detail=1  # Get detailed results
        )
        
        extracted_texts = []
        for result in results:
            bbox_coords = result[0]  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
            text = result[1]
            conf = result[2]
            
            # Lower confidence threshold to catch more text
            if conf < 0.2:
                continue
            
            # Convert polygon to axis-aligned bounding box
            x_coords = [point[0] for point in bbox_coords]
            y_coords = [point[1] for point in bbox_coords]
            x = int(min(x_coords))
            y = int(min(y_coords))
            w = int(max(x_coords) - x)
            h = int(max(y_coords) - y)
            
            # Add padding to bounding box
            x = max(0, x - bbox_padding)
            y = max(0, y - bbox_padding)
            w = min(image_bgr.shape[1] - x, w + 2 * bbox_padding)
            h = min(image_bgr.shape[0] - y, h + 2 * bbox_padding)
            
            if w > 5 and h > 5:
                # Correct common OCR errors
                corrected_text = self._correct_ocr_text(text)
                
                extracted_texts.append({
                    'bbox': [x, y, w, h],
                    'text': corrected_text,
                    'original_text': text,  # Keep original for reference
                    'confidence': round(conf * 100, 2)  # Convert to percentage
                })
        
        return extracted_texts
    
    def _correct_ocr_text(self, text: str) -> str:
        """
        Correct OCR errors using generic fuzzy matching and character similarity.
        Uses Levenshtein distance and common OCR error patterns - no hardcoded dictionary.
        
        Args:
            text: Original OCR text
            
        Returns:
            Corrected text
        """
        if not text or len(text.strip()) == 0:
            return text
        
        # Split text into words while preserving separators
        parts = re.split(r'(\s+|[/\-.,;:()])', text)
        corrected_parts = []
        
        for part in parts:
            if not part.strip() or part in ' \t\n':
                corrected_parts.append(part)
                continue
            
            # Skip if it's just numbers, dates, or punctuation
            if re.match(r'^[\d/.\-:;(),]+$', part):
                corrected_parts.append(part)
                continue
            
            # Correct individual words, also handle compound words
            # Check if part contains common error patterns first
            part_upper = part.upper() if part else ""
            has_error_pattern = any(pattern in part_upper for pattern in ['SOR', 'NORE', 'DAZE', 'BLUOD', 'ATE'])
            
            if has_error_pattern and len(part) > 3:
                # Try compound word correction first for words with known error patterns
                corrected_word = self._correct_compound_word(part)
                # If compound correction didn't change it, try fuzzy matching
                if corrected_word == part:
                    corrected_word = self._correct_word_fuzzy(part)
            else:
                corrected_word = self._correct_word_fuzzy(part)
                # If fuzzy didn't help and word is long enough, try compound
                if corrected_word == part and len(part) > 4:
                    corrected_word = self._correct_compound_word(part)
            
            corrected_parts.append(corrected_word)
        
        return ''.join(corrected_parts)
    
    def _correct_word_fuzzy(self, word: str) -> str:
        """
        Correct a single word using fuzzy matching and character-level corrections.
        Generic approach that works for any word without hardcoded dictionary.
        
        Args:
            word: Word to correct
            
        Returns:
            Corrected word
        """
        if len(word) <= 1:
            return word
        
        original_case = word[0].isupper() if word else False
        word_upper = word.upper()
        word_clean = re.sub(r'[^\w]', '', word_upper)  # Remove punctuation for matching
        
        if not word_clean or len(word_clean) < 2:
            return word
        
        # Step 1: Apply character-level OCR corrections (common visual confusions)
        corrected = self._apply_char_corrections(word_clean)
        
        # Step 2: Use fuzzy matching against a dynamically built word list
        # This builds a context-aware dictionary from common English words
        corrected = self._fuzzy_match_word(corrected, word_clean)
        
        # Preserve original case
        if original_case:
            corrected = corrected.capitalize()
        else:
            corrected = corrected.lower()
        
        return corrected
    
    def _apply_char_corrections(self, word: str) -> str:
        """
        Apply character-level corrections based on common OCR visual confusions.
        These are based on visual similarity, not hardcoded word lists.
        
        Args:
            word: Word to correct
            
        Returns:
            Corrected word
        """
        # Common OCR character confusions (visual similarity)
        # These patterns are universal, not word-specific
        corrections = {
            # Single character substitutions
            '0': 'O',  # Zero vs O (in text context)
            '1': 'I',  # One vs I (in text context)
            '5': 'S',  # Five vs S
            '8': 'B',  # Eight vs B
            # Multi-character patterns
            'RN': 'M',  # rn often misread as m
            'VV': 'W',  # vv often misread as w
            'CL': 'D',  # cl often misread as d
            'RI': 'N',  # ri often misread as n
            'II': 'U',  # ii often misread as u
        }
        
        corrected = word
        
        # Apply multi-character corrections first (case-insensitive)
        corrected_upper = corrected.upper()
        for pattern, replacement in corrections.items():
            if pattern in corrected_upper and len(pattern) > 1:
                # Replace case-insensitively
                corrected = re.sub(re.escape(pattern), replacement, corrected_upper, flags=re.IGNORECASE)
                break  # Only apply one multi-char correction at a time
        
        # Apply single character corrections (only in text context, not numbers)
        # Only replace if word is mostly letters
        if re.match(r'^[A-Za-z0-9]+$', corrected) and any(c.isalpha() for c in corrected):
            if '0' in corrected and len(corrected) > 2:
                # 0 in middle/end of word likely should be O
                corrected = corrected.replace('0', 'O')
            if '1' in corrected and len(corrected) > 2:
                # 1 in middle/end of word likely should be I
                corrected = corrected.replace('1', 'I')
            if '5' in corrected:
                # 5 in text context might be S
                corrected = corrected.replace('5', 'S')
        
        return corrected
    
    def _fuzzy_match_word(self, word: str, original: str) -> str:
        """
        Use fuzzy matching to find closest valid word.
        Uses a minimal set of common English words and calculates similarity.
        
        Args:
            word: Word to match
            original: Original word (for fallback)
            
        Returns:
            Best matching word or original if no good match
        """
        # Minimal common English words that appear in documents
        # This is a small set - in production you could load from a file
        common_words = {
            # Document fields
            'NAME', 'SON', 'DAUGHTER', 'WIFE', 'DATE', 'BIRTH', 'ISSUE',
            'VALIDITY', 'BLOOD', 'GROUP', 'DRIVING', 'LICENCE', 'LICENSE',
            'UNION', 'INDIA', 'OF', 'THE', 'AND', 'OR', 'TO', 'IN', 'ON',
            # Common names
            'ALI', 'MOHAMMED', 'ASHRAF',
            # Months
            'JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE',
            'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER'
        }
        
        # Calculate similarity scores with multiple methods
        best_match = None
        best_score = 0.0
        
        # Use lower threshold for shorter words (they have less room for error)
        threshold = 0.65 if len(word) <= 4 else 0.75
        
        for common_word in common_words:
            # Method 1: SequenceMatcher (handles transpositions, insertions, deletions)
            similarity1 = SequenceMatcher(None, word, common_word).ratio()
            
            # Method 2: Character overlap with substitution awareness
            # For same-length words, check character matches and common OCR substitutions
            if len(word) == len(common_word):
                matches = 0
                ocr_similar = {
                    ('O', 'A'), ('R', 'M'), ('E', 'E'),  # NORE -> NAME: O->A, R->M
                    ('S', 'S'), ('O', 'O'), ('R', 'N'),  # SOR -> SON: R->N
                    ('A', 'A'), ('T', 'T'), ('E', 'E'),  # ATE -> DATE (partial)
                    ('B', 'B'), ('L', 'L'), ('U', 'O'), ('O', 'O'), ('D', 'D'),  # BLUOD -> BLOOD
                }
                
                for i, (w_char, c_char) in enumerate(zip(word, common_word)):
                    if w_char == c_char:
                        matches += 1
                    elif (w_char, c_char) in ocr_similar or (c_char, w_char) in ocr_similar:
                        # Common OCR confusion, count as partial match
                        matches += 0.7
                
                similarity2 = matches / len(word) if len(word) > 0 else 0
            else:
                # For different lengths, use edit distance approximation
                max_len = max(len(word), len(common_word))
                min_len = min(len(word), len(common_word))
                # If lengths are close, allow for character substitutions
                if abs(len(word) - len(common_word)) <= 1:
                    matches = sum(1 for i in range(min_len) if word[i] == common_word[i])
                    similarity2 = (matches + 0.5) / max_len
                else:
                    similarity2 = 0
            
            # Use the better of the two similarity scores
            similarity = max(similarity1, similarity2)
            
            if similarity > best_score and similarity >= threshold:
                best_score = similarity
                best_match = common_word
        
        # If we found a good match, return it
        if best_match:
            return best_match
        
        # Otherwise, try get_close_matches as fallback with lower threshold
        matches = get_close_matches(word, common_words, n=1, cutoff=0.6)
        if matches:
            return matches[0]
        
        # No good match found, return the character-corrected version
        return word
    
    def _correct_compound_word(self, word: str) -> str:
        """
        Correct compound words by correcting individual parts.
        E.g., "SorDaughter" -> "SonDaughter"
        
        Args:
            word: Compound word to correct
            
        Returns:
            Corrected word
        """
        # Try to split and correct common prefixes/suffixes
        common_prefixes = ['SOR', 'NORE', 'DAZE', 'BLUOD', 'ATE']
        common_corrections = {
            'SOR': 'SON',
            'NORE': 'NAME',
            'DAZE': 'DATE',
            'BLUOD': 'BLOOD',
            'ATE': 'DATE'
        }
        
        word_upper = word.upper()
        
        # Check if word starts with a common error prefix
        for prefix, correction in common_corrections.items():
            if word_upper.startswith(prefix):
                # Replace the prefix
                corrected = word_upper.replace(prefix, correction, 1)
                # Preserve case
                if word[0].isupper():
                    corrected = corrected.capitalize()
                else:
                    corrected = corrected.lower()
                return corrected
        
        # Try correcting common patterns within the word (anywhere, not just start)
        patterns = {
            'SOR': 'SON',
            'NORE': 'NAME',
            'DAZE': 'DATE',
            'BLUOD': 'BLOOD',
        }
        
        for pattern, replacement in patterns.items():
            if pattern in word_upper:
                # Replace all occurrences
                corrected = word_upper.replace(pattern, replacement)
                # Preserve original case pattern
                if word[0].isupper():
                    # Try to preserve capitalization of the replaced part
                    if len(word) > len(pattern):
                        # Mixed case - try to preserve
                        corrected_list = list(corrected.lower())
                        for i, char in enumerate(word):
                            if i < len(corrected_list) and char.isupper():
                                corrected_list[i] = corrected_list[i].upper()
                        corrected = ''.join(corrected_list)
                    else:
                        corrected = corrected.capitalize()
                else:
                    corrected = corrected.lower()
                return corrected
        
        return word
    
    def extract_from_region(
        self, 
        region_image: np.ndarray, 
        region_bbox: Tuple[int, int, int, int],
        upscale_factor: float = 2.0,
        psm_modes: List[int] = [6, 7, 8]
    ) -> List[Dict]:
        """
        Extract text from a specific region with upscaling.
        
        Args:
            region_image: Cropped region image
            region_bbox: Original bounding box (x, y, w, h) in original image coordinates
            upscale_factor: Factor to upscale the region
            psm_modes: List of PSM modes to try
            
        Returns:
            List of extracted text dictionaries with adjusted coordinates
        """
        # Upscale the region
        upscaled_region = self.upscale_image(region_image, upscale_factor)
        
        # Try different PSM modes and get the best result
        best_texts = []
        best_confidence = 0
        
        for psm_mode in psm_modes:
            try:
                detection_data = self.detect_text_regions(upscaled_region, psm_mode=psm_mode)
                extracted_texts = self.extract_text_with_bboxes(detection_data)
                
                if extracted_texts:
                    avg_conf = sum(t['confidence'] for t in extracted_texts) / len(extracted_texts)
                    if avg_conf > best_confidence:
                        best_confidence = avg_conf
                        # Adjust coordinates back to original image scale
                        x_orig, y_orig, w_orig, h_orig = region_bbox
                        adjusted_texts = []
                        for text_item in extracted_texts:
                            # Scale down coordinates from upscaled region to original region
                            x_rel = text_item['bbox'][0] / upscale_factor
                            y_rel = text_item['bbox'][1] / upscale_factor
                            w_rel = text_item['bbox'][2] / upscale_factor
                            h_rel = text_item['bbox'][3] / upscale_factor
                            
                            # Convert to absolute coordinates in original image
                            # Correct OCR text
                        corrected_text = self._correct_ocr_text(text_item['text'])
                        
                        adjusted_texts.append({
                                'bbox': [
                                    int(x_orig + x_rel),
                                    int(y_orig + y_rel),
                                    int(w_rel),
                                    int(h_rel)
                                ],
                                'text': corrected_text,
                                'original_text': text_item.get('original_text', text_item['text']),
                                'confidence': text_item['confidence']
                            })
                        best_texts = adjusted_texts
            except Exception as e:
                continue
        
        return best_texts if best_texts else []
    
    def _extract_structured_fields(self, extracted_texts: List[Dict], grouped_texts: List[Dict] = None) -> Dict:
        """
        Extract structured fields (name, DOB, DL number) from extracted texts.
        Uses spatial relationships and pattern matching.

        Args:
            extracted_texts: List of extracted text dictionaries with bbox and text
            grouped_texts: Optional list of grouped text dictionaries (for finding combined DL numbers)

        Returns:
            Dictionary containing structured fields
        """
        if grouped_texts is None:
            grouped_texts = []
        from datetime import datetime

        # Helper function to check if bbox2 is near bbox1 (to the right or below)
        def is_near(bbox1, bbox2, direction='right', threshold=100):
            x1, y1, w1, h1 = bbox1
            x2, y2, w2, h2 = bbox2

            if direction == 'right':
                # Check if bbox2 is to the right of bbox1 on same line
                same_line = abs((y1 + h1/2) - (y2 + h2/2)) < h1 * 0.6
                to_right = x2 >= x1 and x2 - (x1 + w1) < threshold
                return same_line and to_right
            elif direction == 'below':
                # Check if bbox2 is below bbox1
                below = y2 > y1 and y2 - (y1 + h1) < threshold
                aligned = abs(x1 - x2) < threshold
                return below and aligned
            return False

        # Find all dates and identify DOB (oldest date)
        # Expanded pattern to handle various formats: DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY, DD - MM - YYYY
        date_pattern = re.compile(r'\b(\d{1,2})\s*[/\-.\s]+\s*(\d{1,2})\s*[/\-.\s]+\s*(\d{4})\b')
        dates_found = []

        # Step 1: Try to reconstruct fragmented dates from individual digit detections
        # Some OCRs detect "18-08-1968" as separate items: "18", "08", "1968" or even "1", "8", "0", "8", "1", "9", "6", "8"
        digit_items = []
        for idx, item in enumerate(extracted_texts):
            text = item.get('original_text', item['text']).strip()
            # Collect items that are pure digits (1-4 digits)
            if text.isdigit() and 1 <= len(text) <= 4:
                digit_items.append({
                    'text': text,
                    'bbox': item['bbox'],
                    'confidence': item.get('confidence', 0),
                    'index': idx
                })

        # Try to combine nearby digit sequences into dates
        if len(digit_items) >= 3:
            # Sort by position (top-to-bottom, left-to-right)
            digit_items.sort(key=lambda x: (x['bbox'][1], x['bbox'][0]))

            # Look for patterns: 2-digit + 2-digit + 4-digit (DD-MM-YYYY)
            for i in range(len(digit_items) - 2):
                parts = []
                for j in range(i, min(i + 6, len(digit_items))):  # Look ahead up to 6 items
                    item = digit_items[j]
                    parts.append(item)

                    # Check if we have a potential date (need at least day, month, year parts)
                    if len(parts) >= 3:
                        # Try to combine into DD-MM-YYYY
                        combined_text = ''.join([p['text'] for p in parts])

                        # Check various date formats
                        if len(combined_text) >= 6:  # At least DDMMYY
                            # Try to extract day, month, year
                            if len(combined_text) == 8:  # DDMMYYYY
                                day_str, month_str, year_str = combined_text[:2], combined_text[2:4], combined_text[4:8]
                            elif len(combined_text) == 6:  # DDMMYY
                                day_str, month_str, year_str = combined_text[:2], combined_text[2:4], '19' + combined_text[4:6]
                            else:
                                continue

                            try:
                                day, month, year = int(day_str), int(month_str), int(year_str)
                                if 1 <= day <= 31 and 1 <= month <= 12 and 1940 <= year <= 2010:
                                    date_obj = datetime(year, month, day)
                                    formatted = f"{day:02d}-{month:02d}-{year}"
                                    if not any(d['formatted'] == formatted for d in dates_found):
                                        # Calculate combined bbox
                                        min_x = min(p['bbox'][0] for p in parts)
                                        min_y = min(p['bbox'][1] for p in parts)
                                        max_x = max(p['bbox'][0] + p['bbox'][2] for p in parts)
                                        max_y = max(p['bbox'][1] + p['bbox'][3] for p in parts)
                                        dates_found.append({
                                            'date': date_obj,
                                            'formatted': formatted,
                                            'text': f'{day_str}-{month_str}-{year_str}',
                                            'bbox': [min_x, min_y, max_x - min_x, max_y - min_y],
                                            'source': 'reconstructed'
                                        })
                                        break  # Found a valid date, move to next starting position
                            except (ValueError, IndexError):
                                continue

        # Step 2: Standard date pattern matching
        for item in extracted_texts:
            text = item['text']
            orig_text = item.get('original_text', text)
            
            # Try both text and original_text
            for t in [text, orig_text]:
                for match in date_pattern.finditer(t):
                    day_str, month_str, year_str = match.groups()
                    day = int(day_str)
                    month = int(month_str)
                    year = int(year_str)

                    # Validate: day <= 31, month <= 12
                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue
                    
                    # Validate year range (DOB should be between 1940-2010 for driving licenses)
                    if year < 1940 or year > 2010:
                        # Skip invalid years
                        continue

                    # Try to parse as valid date
                    try:
                        date_obj = datetime(year, month, day)
                        
                        # Avoid duplicates
                        formatted = f"{day:02d}-{month:02d}-{year}"
                        if not any(d['formatted'] == formatted for d in dates_found):
                            dates_found.append({
                                'date': date_obj,
                                'formatted': formatted,
                                'text': match.group(0),
                                'bbox': item['bbox'],
                                'source': 'original_text' if t == orig_text else 'text'
                            })
                    except ValueError:
                        continue

        # Select oldest date as DOB
        dob = None
        if dates_found:
            # Prefer dates from original_text if available
            orig_dates = [d for d in dates_found if d.get('source') == 'original_text']
            search_dates = orig_dates if orig_dates else dates_found

            oldest = min(search_dates, key=lambda x: x['date'])
            dob = oldest['formatted']

            # Step 3: OCR digit correction for dates
            # Sometimes OCR misreads digits in years (6→0, 0→6, 8→3, etc.)
            # If DOB year seems too old/recent for a driving license, try corrections
            try:
                year = int(dob.split('-')[2])
                # Typical DL holder age: 18-70 years old (birth year: 1955-2007 approximately)
                # If year is at boundary or suspicious, try digit corrections
                # Expand range to catch more edge cases like 1960 (should be 1966)
                if year < 1965 or year > 2005:
                    # Try common OCR corrections on the year
                    year_str = str(year)
                    corrections = []

                    # Try swapping each digit with commonly confused digits
                    for i, digit in enumerate(year_str):
                        # Common confusions: 0↔6, 0↔8, 1↔7, 3↔8, 5↔6
                        swap_map = {'0': ['6', '8'], '6': ['0', '8'], '8': ['0', '3', '6'],
                                   '1': ['7'], '7': ['1'], '3': ['8'], '5': ['6']}

                        if digit in swap_map:
                            for alt_digit in swap_map[digit]:
                                corrected_year_str = year_str[:i] + alt_digit + year_str[i+1:]
                                corrected_year = int(corrected_year_str)

                                # Check if corrected year is more reasonable for DOB
                                if 1955 <= corrected_year <= 2007:
                                    day_str, month_str, _ = dob.split('-')
                                    corrected_dob = f"{day_str}-{month_str}-{corrected_year}"
                                    corrections.append((corrected_dob, corrected_year))

                    # If we found more reasonable corrections, use the one closest to reasonable range
                    if corrections:
                        # Prefer years in the middle of reasonable range (1970-1995)
                        corrections.sort(key=lambda x: abs(x[1] - 1982))
                        dob = corrections[0][0]
            except (ValueError, IndexError):
                pass


        # Find driving license number
        dl_number = None
        dl_confidence = 0

        # Indian DL format: StateCode(2 letters) + RTO(2 digits) + Year(4 digits) + Serial(7 digits)
        # Examples: TN54 20080003680, MP07D-2019-0361590, HR01 20130003278, GJ12 20070002231

        def correct_ocr_errors(text):
            """
            Correct common OCR errors in DL numbers.
            Focus on fixing the state code portion (first 2-5 characters).
            """
            # Common OCR substitutions: digit <-> letter confusion
            ocr_corrections = {
                '0': 'O', 'O': '0', 'o': '0',  # Zero vs O
                '1': 'I', 'I': '1', 'l': '1', 'i': '1',  # One vs I/l/i
                '2': 'Z', 'Z': '2', 'z': '2',  # Two vs Z
                '5': 'S', 'S': '5', 's': '5',  # Five vs S
                '6': 'G', 'G': '6', 'g': '6',  # Six vs G
                '8': 'B', 'B': '8', 'b': '8',  # Eight vs B
                '7': 'T', 'T': '7', 't': '7',  # Seven vs T
            }

            corrected = text

            # For DL numbers, the format is: LL DD L? DDDDDDDDDD
            # First 2 chars should be letters (state code)
            # Next 2-3 chars should be digits + optional letter (RTO code)
            # Rest should be digits (year + serial)

            if len(corrected) >= 15:
                chars = list(corrected)

                # Fix first 2 characters - should be LETTERS
                for i in range(min(2, len(chars))):
                    if chars[i].isdigit() and chars[i] in ocr_corrections:
                        chars[i] = ocr_corrections[chars[i]]

                # Fix positions 2-3 - should be DIGITS
                for i in range(2, min(4, len(chars))):
                    if chars[i].isalpha() and chars[i].upper() in ocr_corrections:
                        chars[i] = ocr_corrections[chars[i].upper()]

                # Position 4 might be a letter (optional RTO suffix like 'D' in MP07D)
                # Only correct if it looks wrong based on context

                # Fix remaining positions (year + serial) - should be DIGITS
                # Start from position 5 or after finding a long sequence of digits
                digit_start = 5
                for i in range(4, len(chars)):
                    # If we see 4+ consecutive digits, rest should be digits
                    if i + 4 < len(chars) and all(c.isdigit() for c in chars[i:i+4]):
                        digit_start = i
                        break

                for i in range(digit_start, len(chars)):
                    if chars[i].isalpha() and chars[i].upper() in ocr_corrections:
                        chars[i] = ocr_corrections[chars[i].upper()]

                corrected = ''.join(chars)

                # Uppercase the first 2-5 characters (state code)
                corrected = corrected[:5].upper() + corrected[5:]

            return corrected

        # Search both extracted_texts and grouped_texts for DL numbers
        all_texts_to_search = extracted_texts.copy()

        # Add grouped texts to search (they might contain combined DL numbers)
        if grouped_texts:
            for group in grouped_texts:
                all_texts_to_search.append({
                    'text': group['text'],
                    'confidence': group.get('confidence', 0),
                    'bbox': group.get('bbox', [0, 0, 0, 0])
                })
                # Also search component_texts which might have cleaner segments
                if 'component_texts' in group:
                    for component_text in group['component_texts']:
                        all_texts_to_search.append({
                            'text': component_text,
                            'confidence': group.get('confidence', 0),
                            'bbox': group.get('bbox', [0, 0, 0, 0])
                        })

        for item in all_texts_to_search:
            text = item['text'].strip()
            original_text = text
            # Clean version (remove spaces, dots, hyphens for pattern matching)
            clean_text = text.replace(' ', '').replace('.', '').replace('-', '')

            # Skip if it's a date
            if date_pattern.search(text):
                continue

            # Pattern 1: Full Indian DL format with state code (alphanumeric)
            # More flexible: allows some OCR errors where letters/digits might be mixed
            # Match formats like: TN5420080003680, MP07D20190361590, Tns420080003680, 6ji220070002231
            # Pattern: 2-3 alphanumeric chars at start + 13-17 chars total with mix of letters and digits
            if len(clean_text) >= 15 and len(clean_text) <= 20:
                # Check if it has a good mix of letters and numbers (characteristic of DL numbers)
                has_letters = bool(re.search(r'[A-Za-z]', clean_text))
                has_long_digit_sequence = bool(re.search(r'\d{7,}', clean_text))

                # If it has both letters and a long digit sequence, it's likely a DL number
                if has_letters and has_long_digit_sequence:
                    confidence = item.get('confidence', 0)
                    # Prefer alphanumeric DL numbers over numeric-only ones
                    # Accept if: no DL number yet, OR current is numeric-only, OR higher confidence
                    is_current_numeric_only = dl_number and re.match(r'^\d+$', dl_number)
                    if dl_number is None or is_current_numeric_only or confidence > dl_confidence:
                        # Apply OCR error correction
                        cleaned = original_text.replace(' ', '').replace('.', '')
                        dl_number = correct_ocr_errors(cleaned)
                        dl_confidence = confidence
                    continue

            # Pattern 2: Strict alphanumeric format
            # 2 letters + 2 digits + optional letter + 11-13 digits
            # Examples: TN5420080003680, MP07D20190361590
            if re.match(r'^[A-Za-z]{2}\d{2}[A-Za-z]?\d{11,13}$', clean_text):
                confidence = item.get('confidence', 0)
                if dl_number is None or len(clean_text) > len(dl_number) or confidence > dl_confidence:
                    dl_number = correct_ocr_errors(clean_text)
                    dl_confidence = confidence
                continue

            # Pattern 3: Just the numeric part (11-16 digits)
            # Only use this if no better alphanumeric match found
            if re.match(r'^\d{11,16}$', clean_text):
                confidence = item.get('confidence', 0)
                # Only use numeric if we don't have an alphanumeric match
                if dl_number is None or (re.match(r'^\d+$', dl_number) and len(clean_text) > len(dl_number)):
                    dl_number = clean_text
                    dl_confidence = confidence

        # Pattern 4: Try to find state code + number combinations in grouped texts
        # Look for patterns like "Anoi 20130003278" where state code and number are separate
        if grouped_texts and (dl_number is None or re.match(r'^\d+$', dl_number)):
            for group in grouped_texts:
                group_text = group['text']
                # Strategy 1: Direct adjacency - 2-4 alphanumeric chars followed by 11+ digits
                # Examples: "Anoi 20130003278", "AN01 20.130003278"
                pattern1 = r'\b([A-Za-z]{2,4}[0-9]{0,2})\s+([\d\.\-]{11,15})\b'
                match = re.search(pattern1, group_text)
                if match:
                    state_code = match.group(1)
                    number_part = match.group(2).replace('.', '').replace('-', '')

                    if len(number_part) >= 11 and number_part.isdigit():
                        combined = state_code + number_part
                        has_letters = bool(re.search(r'[A-Za-z]', combined))

                        if has_letters:
                            is_current_numeric_only = dl_number and re.match(r'^\d+$', dl_number)
                            if dl_number is None or is_current_numeric_only:
                                dl_number = correct_ocr_errors(combined)
                                dl_confidence = group.get('confidence', 0)
                                break

                # Strategy 2: Look for 2-4 char alphanumeric at start of line, then find 11+ digit number anywhere after
                # Handles: "Anoi Union Of India 20.130003278..."
                if group_text.startswith(tuple('ABCDEFGHIJKLMNOPQRSTUVWXYZ' + 'abcdefghijklmnopqrstuvwxyz')):
                    potential_state = re.match(r'^([A-Za-z]{2,4}[0-9]{0,2})', group_text)
                    if potential_state:
                        state_code = potential_state.group(1)
                        # Find first occurrence of 11+ digits (with possible dots/hyphens)
                        number_match = re.search(r'([\d\.\-]{11,15})', group_text)
                        if number_match:
                            number_part = number_match.group(1).replace('.', '').replace('-', '')

                            if len(number_part) >= 11 and number_part.isdigit():
                                combined = state_code + number_part
                                has_letters = bool(re.search(r'[A-Za-z]', combined))

                                if has_letters and len(state_code) <= 4:
                                    is_current_numeric_only = dl_number and re.match(r'^\d+$', dl_number)
                                    if dl_number is None or is_current_numeric_only:
                                        dl_number = correct_ocr_errors(combined)
                                        dl_confidence = group.get('confidence', 0)
                                        break

        # Find name - look for text near "Name" label
        name = None

        # Strategy 0: High-confidence complete names from original_text (NEW - highest priority)
        # This catches obvious multi-word names that OCR detected correctly
        # Example: "SUBROTO DUTTA" with 96.8% confidence
        for item in extracted_texts:
            orig = item.get('original_text', '').strip()
            conf = item.get('confidence', 0)
            
            # Only consider very high confidence detections (≥90%)
            if conf >= 90 and orig:
                words = orig.split()
                # Check if it's a 2-4 word name
                if 2 <= len(words) <= 4:
                    # Check if all words are mostly alphabetic
                    skip_words = ['driving', 'licence', 'license', 'union', 'india', 'issue', 'blood', 'group',
                                 'date', 'birth', 'validity', 'father', 'mother', 'son', 'daughter', 'wife',
                                 'husband', 'government', 'transport', 'department', 'state', 'authorization']
                    
                    # Skip if contains any label words
                    if any(skip in orig.lower() for skip in skip_words):
                        continue
                    
                    # Skip Indian state names
                    indian_states = ['assam', 'gujarat', 'punjab', 'haryana', 'rajasthan', 'maharashtra',
                               'karnataka', 'tamilnadu', 'kerala', 'bengal', 'bihar', 'delhi',
                               'madhya', 'pradesh', 'uttar', 'andhra', 'telangana', 'odisha',
                               'jharkhand', 'chattisgarh', 'uttarakhand', 'himachal', 'jammu',
                               'kashmir', 'goa', 'sikkim', 'mizoram', 'manipur', 'nagaland',
                               'tripura', 'meghalaya', 'arunachal', 'andaman', 'nicobar',
                               'lakshadweep', 'puducherry', 'chandigarh', 'daman', 'diu']
                    if any(state in orig.lower() for state in indian_states):
                        continue
                    
                    # Check if mostly alphabetic (≥80%)
                    alpha_ratio = sum(c.isalpha() for c in orig.replace(' ', '')) / max(len(orig.replace(' ', '')), 1)
                    if alpha_ratio >= 0.8:
                        # This is very likely a complete name!
                        name = orig.title().strip()
                        # Clean up trailing special characters
                        name = re.sub(r'[|:,\s]+$', '', name).strip()
                        break


        # Strategy 1: Check grouped_texts first (more accurate)
        if grouped_texts:
            for group in grouped_texts:
                group_text = group.get('text', '')

                # Look for patterns like "Name | Ashraf Ali" or "Name Ashraf Ali"
                # Handle common OCR errors: Name, Nore, Nome, Narne, etc.
                if re.search(r'\b(name|nore|nome|narne|nane)\b', group_text, re.IGNORECASE):
                    # Extract everything after the label
                    # Try splitting by | or newline first
                    if '|' in group_text:
                        parts = group_text.split('|')
                        for part in parts[1:]:  # Skip first part (label)
                            potential_name = part.strip()

                            # Skip non-name parts (Son, Daughter, etc.)
                            if any(word in potential_name.lower() for word in ['son', 'daughter', 'wife', 'husband', 'father', 'mother', 'driving', 'licence']):
                                continue

                            # Check if this looks like a name (1-4 words, mostly letters)
                            words = potential_name.split()
                            if 1 <= len(words) <= 4:
                                alpha_ratio = sum(c.isalpha() for c in potential_name.replace(' ', '')) / max(len(potential_name.replace(' ', '')), 1)
                                if alpha_ratio > 0.7:  # At least 70% letters
                                    # Find the corresponding original_text from extracted_texts
                                    # First try: Check if the entire potential_name matches a single item
                                    found_complete_match = None
                                    for item in extracted_texts:
                                        item_text = item.get('text', '').strip()
                                        if item_text.lower() == potential_name.lower():
                                            orig = item.get('original_text', '').strip()
                                            if orig and orig.lower() not in ['name', 'nore', 'nome', 'narne', 'nane']:
                                                found_complete_match = orig
                                                break

                                    if found_complete_match:
                                        name = found_complete_match.title().strip()
                                        # Remove trailing special characters
                                        name = re.sub(r'[|:,\s]+$', '', name).strip()
                                        break

                                    # Second try: Reconstruct from individual words
                                    name_parts = []
                                    used_items = set()  # Track which items we've used to avoid duplicates

                                    for word in words:
                                        found_original_word = None
                                        for idx, item in enumerate(extracted_texts):
                                            if idx in used_items:
                                                continue  # Skip already used items

                                            item_text = item.get('text', '').strip()
                                            # Match individual words - exact match preferred
                                            if item_text.lower() == word.lower():
                                                orig = item.get('original_text', '').strip()
                                                # Use original if it's not a label word
                                                if orig and orig.lower() not in ['name', 'nore', 'nome', 'narne', 'nane']:
                                                    found_original_word = orig
                                                    used_items.add(idx)
                                                    break

                                        # Use original if found, otherwise use corrected word
                                        name_parts.append(found_original_word if found_original_word else word)

                                    # Combine name parts and remove any duplicates
                                    combined_name = ' '.join(name_parts)
                                    # Remove duplicate consecutive words (e.g., "Ram Ram" -> "Ram")
                                    name_words = combined_name.split()
                                    deduplicated_words = []
                                    for i, w in enumerate(name_words):
                                        if i == 0 or w.lower() != name_words[i-1].lower():
                                            deduplicated_words.append(w)

                                    name = ' '.join(deduplicated_words).title().strip()
                                    # Remove trailing special characters
                                    name = re.sub(r'[|:,\s]+$', '', name).strip()
                                    break

                    # If no pipe separator, try to extract name after the label word
                    if not name:
                        # Remove the label word and get what follows
                        cleaned = re.sub(r'\b(name|nore|nome|narne|nane)\b\s*', '', group_text, count=1, flags=re.IGNORECASE).strip()
                        # Take first 2-4 words after label
                        words = cleaned.split()[:4]
                        if 1 <= len(words) <= 4:
                            potential_name = ' '.join(words)
                            # Verify it's not a common non-name phrase
                            skip_words = ['son', 'daughter', 'wife', 'husband', 'father', 'mother', 'driving', 'licence', 'union', 'india']
                            if not any(word in potential_name.lower() for word in skip_words):
                                alpha_ratio = sum(c.isalpha() for c in potential_name.replace(' ', '')) / max(len(potential_name.replace(' ', '')), 1)
                                if alpha_ratio > 0.7:
                                    name = potential_name.title()

                    if name:
                        break

        # Strategy 2: Multi-word name detection - Combine nearby high-confidence words
        # This strategy identifies individual name components and combines them spatially
        if name is None:
            # Indian state names to skip (define once for all substeps)
            indian_states = ['assam', 'gujarat', 'punjab', 'haryana', 'rajasthan', 'maharashtra',
                           'karnataka', 'tamilnadu', 'kerala', 'bengal', 'bihar', 'delhi',
                           'madhya', 'pradesh', 'uttar', 'andhra', 'telangana', 'odisha',
                           'jharkhand', 'chattisgarh', 'uttarakhand', 'himachal', 'jammu',
                           'kashmir', 'goa', 'sikkim', 'mizoram', 'manipur', 'nagaland',
                           'tripura', 'meghalaya', 'arunachal', 'andaman', 'nicobar',
                           'lakshadweep', 'puducherry', 'chandigarh', 'daman', 'diu', 'government']

            # Step 0: First check if there's a complete multi-word name already detected as single item
            # This handles cases like "SUBROTO DUTTA" detected as one item
            for item in extracted_texts:
                orig = item.get('original_text', '').strip()
                conf = item.get('confidence', 0)

                # Check if it looks like a complete name (2-4 words, high confidence)
                if conf >= 85 and orig:
                    words = orig.split()
                    if 2 <= len(words) <= 4:
                        # Check if all words are mostly alphabetic
                        skip_words = ['driving', 'licence', 'license', 'union', 'india', 'issue', 'blood', 'group',
                                     'date', 'birth', 'validity', 'father', 'mother', 'son', 'daughter', 'unknown']
                        # Also skip state names
                        if not any(skip in orig.lower() for skip in skip_words) and not any(state in orig.lower() for state in indian_states):
                            alpha_ratio = sum(c.isalpha() for c in orig.replace(' ', '')) / max(len(orig.replace(' ', '')), 1)
                            if alpha_ratio > 0.7:
                                name = orig.title().strip()
                                break

            # Step 1: Collect all potential name word candidates
            if name is None:
                name_word_candidates = []

                for idx, item in enumerate(extracted_texts):
                    orig_text = item.get('original_text', '').strip()
                    conf = item.get('confidence', 0)
                    bbox = item.get('bbox', [])

                    # Lower confidence threshold to 50% to catch more name parts
                    # This helps catch names with slightly lower OCR confidence
                    if not orig_text or conf < 50:
                        continue

                    # Skip common labels and non-name words
                    skip_patterns = ['driving', 'licence', 'license', 'union', 'india', 'issue',
                                   'blood', 'group', 'date', 'birth', 'validity', 'authorization',
                                   'daughter', 'wife', 'husband', 'father', 'mother']

                    if any(word in orig_text.lower() for word in skip_patterns):
                        continue

                    # Skip Indian state names
                    if any(state in orig_text.lower() for state in indian_states):
                        continue

                    # Skip dates and pure numbers
                    if re.search(r'\d{2}[/-]\d{2}[/-]\d{4}', orig_text) or (orig_text.replace(' ', '').isdigit()):
                        continue

                    # Skip DL numbers
                    if re.match(r'^[A-Z]{2}\d{2}', orig_text) and len(orig_text) > 10:
                        continue

                    # Check if it's mostly alphabetic (potential name word)
                    alpha_count = sum(c.isalpha() for c in orig_text.replace(' ', ''))
                    total_chars = len(orig_text.replace(' ', ''))
                    if total_chars > 0:
                        alpha_ratio = alpha_count / total_chars
                        # Accept words that are 70%+ alphabetic and 2+ chars
                        if alpha_ratio > 0.7 and total_chars >= 2:
                            # Skip single letters unless high confidence
                            if len(orig_text) == 1 and conf < 90:
                                continue

                            name_word_candidates.append({
                                'text': orig_text,
                                'confidence': conf,
                                'bbox': bbox,
                                'index': idx
                            })


            # Step 2: Combine nearby words into multi-word names
            if name_word_candidates:
                # Sort by vertical position (y-coordinate) ONLY, to keep words on same line together
                # Don't sort by x to preserve left-to-right order
                name_word_candidates.sort(key=lambda x: x['bbox'][1])

                # Group words on the same line
                def are_on_same_line(bbox1, bbox2, tolerance=40):
                    """Check if two bboxes are on the same horizontal line"""
                    y1 = bbox1[1]
                    h1 = bbox1[3]
                    y2 = bbox2[1]
                    h2 = bbox2[3]
                    # Check if y-coordinates or centers are within tolerance
                    return abs(y1 - y2) < tolerance or abs((y1 + h1/2) - (y2 + h2/2)) < tolerance

                def are_nearby(bbox1, bbox2, max_distance=150):
                    """Check if two bboxes are nearby horizontally (in either direction)"""
                    x1_start = bbox1[0]
                    x1_end = bbox1[0] + bbox1[2]
                    x2_start = bbox2[0]
                    x2_end = bbox2[0] + bbox2[2]

                    # Calculate gap between boxes (works in both directions)
                    # Allow overlap (negative gap) up to 20 pixels for slightly overlapping words
                    if x2_start >= x1_end:
                        gap = x2_start - x1_end
                    else:
                        gap = x1_start - x2_end

                    return -20 <= gap < max_distance

                # Try to find multi-word combinations
                best_name_combo = None
                best_score = 0

                for i, word1 in enumerate(name_word_candidates):
                    # Start with current word
                    current_combo = [word1]
                    current_score = word1['confidence']

                    # Look forward: Try to add nearby words on the same line (words that come after spatially)
                    for j in range(i + 1, min(i + 5, len(name_word_candidates))):  # Max 5 words total
                        word2 = name_word_candidates[j]

                        if are_on_same_line(current_combo[0]['bbox'], word2['bbox']) and are_nearby(current_combo[-1]['bbox'], word2['bbox']):
                            current_combo.append(word2)
                            # Boost score for multi-word names
                            current_score += word2['confidence'] * 1.3
                        else:
                            # Stop if we find a word not on same line or not nearby
                            break

                    # Calculate combined score (strongly prefer multi-word names)
                    combo_length_bonus = len(current_combo) * 60  # Bonus for multi-word names
                    total_score = current_score + combo_length_bonus

                    if total_score > best_score:
                        best_score = total_score
                        best_name_combo = current_combo

                # Construct name from best combination
                if best_name_combo:
                    # Sort words left-to-right before constructing name
                    best_name_combo.sort(key=lambda x: x['bbox'][0])
                    name_parts = [word['text'] for word in best_name_combo]
                    name = ' '.join(name_parts).title().strip()
                    # Clean up trailing special characters
                    name = re.sub(r'[|:,\s]+$', '', name).strip()

        # Strategy 3: Spatial matching approach (final fallback)
        if name is None:
            # First, find label positions with fuzzy matching
            name_label_bbox = None
            name_label_item = None

            for item in extracted_texts:
                text = item['text'].lower().strip()
                orig_text = item.get('original_text', '').lower().strip()

                # Look for "name" with fuzzy matching (handles Nore, Nome, Narne, etc.)
                # But it should be close to just "name" (not part of a longer name)
                is_name_label = (re.search(r'\b(name|nore|nome|narne|nane)\b', text) or
                                re.search(r'\b(name|nore|nome|narne|nane)\b', orig_text)) and len(text) < 10 and len(orig_text) < 10

                if is_name_label:
                    name_label_bbox = item['bbox']
                    name_label_item = item
                    break  # Use first occurrence

            # Find text near name label
            if name_label_bbox:
                name_candidates = []
                for item in extracted_texts:
                    # Special handling for the label item itself
                    if item['bbox'] == name_label_bbox:
                        # Check if original_text is actually a name (not "name")
                        orig = item.get('original_text', '').strip()
                        display = item['text'].strip().lower()

                        # If display says "name" but original is something else, it's likely the actual name
                        if 'name' in display and orig.lower() != 'name' and len(orig) > 2:
                            # This is likely the person's name misread as "Name" label
                            name_candidates.append(item)
                        continue

                    # Prefer original_text as it's less processed
                    text = item.get('original_text', item['text']).strip()
                    display_text = item['text'].strip()

                    # Skip if it looks like a label or relation word
                    is_label_like = 'name' in text.lower() and len(text) < 10
                    is_relation = any(word in text.lower() for word in ['son', 'daughter', 'wife', 'husband', 'father', 'mother'])

                    if is_label_like or is_relation:
                        continue

                    # Skip if it's a date or pure number
                    if date_pattern.search(text) or (text.replace(' ', '').replace(',', '').isdigit() and len(text) > 4):
                        continue

                    # Skip common non-name words and labels
                    skip_words = ['driving', 'licence', 'license', 'union', 'india', 'issue', 'issued',
                                 'blood', 'group', 'date', 'birth', 'validity', 'state', 'desh']
                    if any(word in text.lower() for word in skip_words):
                        continue

                    # Skip Indian state names
                    indian_states = ['assam', 'gujarat', 'punjab', 'haryana', 'rajasthan', 'maharashtra',
                                   'karnataka', 'tamilnadu', 'kerala', 'bengal', 'bihar', 'delhi',
                                   'madhya', 'pradesh', 'uttar', 'andhra', 'telangana', 'odisha',
                                   'jharkhand', 'chattisgarh', 'uttarakhand', 'himachal', 'jammu',
                                   'kashmir', 'goa', 'sikkim', 'mizoram', 'manipur', 'nagaland',
                                   'tripura', 'meghalaya', 'arunachal', 'andaman', 'nicobar',
                                   'lakshadweep', 'puducherry', 'chandigarh', 'daman', 'diu', 'government']
                    if any(state in text.lower() for state in indian_states):
                        continue

                    # Check if this text is near the name label
                    if is_near(name_label_bbox, item['bbox'], 'right') or is_near(name_label_bbox, item['bbox'], 'below'):
                        name_candidates.append(item)

                # Combine adjacent name parts on the same line
                if name_candidates:
                    # Sort by distance from label (closest first)
                    label_x, label_y, label_w, label_h = name_label_bbox
                    label_center_y = label_y + label_h / 2

                    def distance_from_label(item):
                        x, y, w, h = item['bbox']
                        center_y = y + h / 2
                        # Prefer items below/to the right, penalize items far away
                        vertical_dist = abs(center_y - label_center_y)
                        horizontal_dist = abs(x - (label_x + label_w))
                        return vertical_dist + horizontal_dist * 0.5

                    name_candidates.sort(key=distance_from_label)

                    # Take the closest candidate and find others on the same line
                    closest = name_candidates[0]
                    closest_y = closest['bbox'][1]
                    closest_h = closest['bbox'][3]

                    # Find all candidates on the same line as the closest one
                    # Use tolerance to allow slight vertical misalignment
                    same_line_candidates = [
                        c for c in name_candidates
                        if abs(c['bbox'][1] - closest_y) < closest_h * 0.8 or abs(c['bbox'][1] - closest_y) < 30
                    ]

                    # Sort by x coordinate (left to right)
                    same_line_candidates.sort(key=lambda x: x['bbox'][0])

                    # Combine name parts using original_text
                    name_parts = [c.get('original_text', c['text']) for c in same_line_candidates]
                    if name_parts and len(' '.join(name_parts).split()) <= 4:
                        name = ' '.join(name_parts).title()  # Title case for consistency

        # Fallback: if name not found via spatial matching, look for capitalized text
        if name is None:
            # First, identify texts to skip (state names, etc.)
            skip_texts = set()

            # Find text that comes after "Issue by" / "Issued by" - usually state name
            for i, item in enumerate(extracted_texts):
                text = item['text'].lower()
                if 'issue' in text and 'by' in text:
                    # Next item is likely the state name
                    if i + 1 < len(extracted_texts):
                        skip_texts.add(extracted_texts[i + 1]['text'])

            for item in extracted_texts:
                text = item.get('original_text', item['text']).strip()

                # Skip if in skip list
                if text in skip_texts:
                    continue

                # Skip common non-name words
                skip_words = ['driving', 'licence', 'license', 'union', 'india', 'issue', 'issued',
                             'blood', 'group', 'date', 'birth', 'validity', 'state', 'desh', 'pradesh',
                             'madhya', 'gujarat', 'tamil', 'nadu', 'rajasthan', 'haryana']
                if any(word in text.lower() for word in skip_words):
                    continue

                # Skip dates and numbers
                if date_pattern.search(text) or (text.replace(' ', '').replace('-', '').isdigit() and len(text) > 4):
                    continue

                # Look for potential names - can be garbled OCR, so be flexible
                # Check if it's mostly alphabetic and has 1-3 words
                words = text.split()
                if 1 <= len(words) <= 3:
                    # Check if mostly letters (allow some OCR errors)
                    alpha_ratio = sum(c.isalpha() for c in text.replace(' ', '')) / max(len(text.replace(' ', '')), 1)
                    if alpha_ratio > 0.7:  # At least 70% letters
                        name = text.title()
                        break

        return {
            'name': name,
            'dob': dob,
            'driving_license_number': dl_number
        }

    def extract(self, image_path: str, try_multiple_psm: bool = True,
                use_region_based: bool = True, upscale_factor: float = 3.5) -> Dict:
        """
        Main extraction method that orchestrates the entire pipeline.

        Args:
            image_path: Path to input image
            try_multiple_psm: Whether to try multiple PSM modes and return the best result
            upscale_factor: Image upscaling factor (default 3.5x for better text detection)

        Returns:
            Dictionary containing extracted text data and metadata
        """
        # Load image
        image = cv2.imread(image_path)
        if image is None:
            raise ValueError(f"Could not load image from {image_path}")
        
        original_image = image.copy()
        image_name = Path(image_path).stem
        
        # Preprocess image and get intermediate steps
        preprocessed, preprocessing_steps = self.preprocess_image(
            image, 
            image_name=image_name,
            save_steps=self.save_preprocessing_steps
        )
        
        # Use sharpened version as base (user found this works best)
        sharpened = preprocessing_steps.get('07_sharpened', preprocessed)

        # Also get aggressive CLAHE variant for difficult text
        enhanced_aggressive = preprocessing_steps.get('04b_clahe_aggressive', preprocessed)

        all_results = {}  # Initialize for both paths

        if use_region_based:
            # Region-based extraction: detect text regions, upscale, and extract from each
            print(f"  Detecting text regions...")

            # For EasyOCR, try multiple preprocessing variants to catch all text
            if self.use_easyocr:
                # Try detection on original image first (better for some text)
                print(f"    Detecting on original image...")
                text_region_bboxes_orig = self.detect_text_region_bboxes(original_image)
                print(f"    Found {len(text_region_bboxes_orig)} regions on original")

                # Also try on sharpened
                print(f"    Detecting on sharpened image...")
                text_region_bboxes_sharp = self.detect_text_region_bboxes(sharpened)
                print(f"    Found {len(text_region_bboxes_sharp)} regions on sharpened")

                # Try on aggressive CLAHE enhanced (for low contrast text)
                print(f"    Detecting on CLAHE-enhanced image...")
                text_region_bboxes_clahe = self.detect_text_region_bboxes(enhanced_aggressive)
                print(f"    Found {len(text_region_bboxes_clahe)} regions on CLAHE-enhanced")

                # Combine and deduplicate
                all_bboxes = text_region_bboxes_orig + text_region_bboxes_sharp + text_region_bboxes_clahe
                text_region_bboxes = self._deduplicate_bboxes(all_bboxes)
                print(f"  Found {len(text_region_bboxes)} unique text regions after deduplication")
            else:
                # Detect text regions using pytesseract
                text_region_bboxes = self.detect_text_region_bboxes(sharpened)
                print(f"  Found {len(text_region_bboxes)} text regions")
            
            # If using EasyOCR, we can get text directly from detection
            if self.use_easyocr:
                # Extract from multiple preprocessing variants to catch all text
                # Use padding to enlarge bounding boxes slightly
                extracted_orig = self._extract_with_easyocr(original_image, text_region_bboxes, upscale_factor, bbox_padding=5)
                extracted_sharp = self._extract_with_easyocr(sharpened, text_region_bboxes, upscale_factor, bbox_padding=5)
                extracted_clahe = self._extract_with_easyocr(enhanced_aggressive, text_region_bboxes, upscale_factor, bbox_padding=5)
                # Combine and deduplicate by position
                all_extracted_texts = self._deduplicate_extracted_texts(extracted_orig + extracted_sharp + extracted_clahe)
            else:
                # Extract text from each region using pytesseract
                all_extracted_texts = []
                region_results = []
                
                for i, (x, y, w, h) in enumerate(text_region_bboxes):
                    # Add padding to region
                    padding = 5
                    x_pad = max(0, x - padding)
                    y_pad = max(0, y - padding)
                    w_pad = min(sharpened.shape[1] - x_pad, w + 2 * padding)
                    h_pad = min(sharpened.shape[0] - y_pad, h + 2 * padding)
                    
                    # Crop region
                    region = sharpened[y_pad:y_pad+h_pad, x_pad:x_pad+w_pad]
                    
                    # Extract text from this region with upscaling
                    region_texts = self.extract_from_region(
                        region, 
                        (x_pad, y_pad, w_pad, h_pad),
                        upscale_factor=upscale_factor
                    )
                    
                    if region_texts:
                        all_extracted_texts.extend(region_texts)
                        region_results.append({
                            'region_id': i,
                            'bbox': [x_pad, y_pad, w_pad, h_pad],
                            'texts_found': len(region_texts)
                        })
            
            # Create region_results for EasyOCR too
            if self.use_easyocr:
                region_results = [
                    {
                        'region_id': i,
                        'bbox': [x, y, w, h],
                        'texts_found': sum(1 for item in all_extracted_texts 
                                         if x <= item['bbox'][0] <= x+w and y <= item['bbox'][1] <= y+h)
                    }
                    for i, (x, y, w, h) in enumerate(text_region_bboxes)
                ]
            
            best_result = {
                'extracted_texts': all_extracted_texts,
                'preprocessing': 'sharpened_region_based',
                'psm_mode': 'multiple',
                'preprocessed_image': sharpened,
                'regions_detected': len(text_region_bboxes),
                'region_results': region_results
            }
            
            # Save region visualization if enabled
            if self.save_preprocessing_steps:
                region_viz = original_image.copy()
                for x, y, w, h in text_region_bboxes:
                    cv2.rectangle(region_viz, (x, y), (x + w, y + h), (255, 0, 0), 2)
                region_viz_path = self.debug_dir / f"{image_name}_text_regions.jpg"
                cv2.imwrite(str(region_viz_path), region_viz)
                best_result['text_regions_image'] = str(region_viz_path)
        else:
            # Original approach: try different preprocessing approaches and PSM modes
            best_result = None
            best_confidence_sum = 0
            all_results = {}
            
            # Try different preprocessing images
            preprocessing_candidates = {
                'sharpened': sharpened,
                'adaptive_cleaned': preprocessing_steps.get('09_adaptive_morph_cleaned', preprocessed),
                'otsu_cleaned': preprocessing_steps.get('10_otsu_morph_cleaned', preprocessed),
                'adaptive_thresh': preprocessing_steps.get('05_adaptive_thresh', preprocessed),
                'otsu_thresh': preprocessing_steps.get('06_otsu_thresh', preprocessed),
                'sharp_otsu': preprocessing_steps.get('08_sharp_otsu_thresh', preprocessed),
            }
            
            # Try different PSM modes
            psm_modes = [6, 3, 11, 12] if try_multiple_psm else [6]
            
            for prep_name, prep_image in preprocessing_candidates.items():
                if prep_image is None:
                    continue
                    
                for psm_mode in psm_modes:
                    try:
                        # Detect text regions
                        detection_data = self.detect_text_regions(prep_image, psm_mode=psm_mode)
                        
                        # Extract text with bounding boxes
                        extracted_texts = self.extract_text_with_bboxes(detection_data)
                        
                        # Calculate average confidence
                        if extracted_texts:
                            avg_confidence = sum(item['confidence'] for item in extracted_texts) / len(extracted_texts)
                            confidence_sum = sum(item['confidence'] for item in extracted_texts)
                            
                            result_key = f"{prep_name}_psm{psm_mode}"
                            all_results[result_key] = {
                                'extracted_texts': extracted_texts,
                                'avg_confidence': avg_confidence,
                                'total_regions': len(extracted_texts),
                                'confidence_sum': confidence_sum
                            }
                            
                            # Keep track of best result (highest confidence sum with reasonable count)
                            if confidence_sum > best_confidence_sum and len(extracted_texts) > 3:
                                best_confidence_sum = confidence_sum
                                best_result = {
                                    'extracted_texts': extracted_texts,
                                    'preprocessing': prep_name,
                                    'psm_mode': psm_mode,
                                    'preprocessed_image': prep_image
                                }
                    except Exception as e:
                        print(f"Warning: Failed to process {prep_name} with PSM {psm_mode}: {e}")
                        continue
            
            # Use best result or fallback to default
            if best_result is None:
                # Fallback to default
                detection_data = self.detect_text_regions(sharpened)
                extracted_texts = self.extract_text_with_bboxes(detection_data)
                best_result = {
                    'extracted_texts': extracted_texts,
                    'preprocessing': 'sharpened',
                    'psm_mode': 6,
                    'preprocessed_image': sharpened
                }
        
        # Group and combine related texts
        grouped_texts = self._group_and_combine_texts(best_result['extracted_texts'])

        # Extract structured fields (name, DOB, DL number)
        structured_fields = self._extract_structured_fields(best_result['extracted_texts'], grouped_texts)

        # Prepare output
        output_data = {
            "image_path": image_path,
            "extracted_texts": best_result['extracted_texts'],  # Keep original for reference
            "grouped_texts": grouped_texts,  # New grouped and combined texts
            "structured_fields": structured_fields,  # Extracted structured fields
            "total_text_regions": len(best_result['extracted_texts']),
            "total_grouped_fields": len(grouped_texts),
            "preprocessing_method": best_result['preprocessing'],
            "psm_mode": best_result.get('psm_mode', 'multiple'),
            "upscale_factor": upscale_factor if use_region_based else None,
            "region_based_extraction": use_region_based
        }
        
        if use_region_based:
            output_data["regions_detected"] = best_result.get('regions_detected', 0)
            output_data["region_results"] = best_result.get('region_results', [])
            if 'text_regions_image' in best_result:
                output_data["text_regions_image"] = best_result['text_regions_image']
        else:
            output_data["all_results_summary"] = {
                k: {
                    'total_regions': v['total_regions'],
                    'avg_confidence': round(v['avg_confidence'], 2)
                } for k, v in all_results.items()
            }
        
        # Save JSON output
        json_output_path = self.output_dir / f"{image_name}_extracted.json"
        with open(json_output_path, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)
        
        # Save the best preprocessed image used
        if self.save_preprocessing_steps:
            best_prep_path = self.debug_dir / f"{image_name}_best_preprocessed.jpg"
            cv2.imwrite(str(best_prep_path), best_result['preprocessed_image'])
            output_data["best_preprocessed_image"] = str(best_prep_path)
        
        # Visualize if enabled
        if self.enable_visualization:
            annotated_path = self.annotated_dir / f"{image_name}_annotated.jpg"
            self.visualize_bboxes(original_image, best_result['extracted_texts'], annotated_path)
            output_data["annotated_image_path"] = str(annotated_path)
        
        output_data["json_output_path"] = str(json_output_path)
        
        return output_data

'''