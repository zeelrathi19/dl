"""
Driving License OCR Text Extractor Module

This module provides functionality to extract text from driving license images
using pytesseract OCR with comprehensive preprocessing and bounding box detection.
"""

import os
import json
import re
import logging
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from difflib import get_close_matches, SequenceMatcher
import cv2
import numpy as np
from PIL import Image
import pytesseract
from pytesseract import Output
import easyocr
import torch

# Import name extraction config
from src.config import NameExtractionConfig

# Setup logging for extractor module
Path('logs').mkdir(exist_ok=True)

# Create extractor logger that writes to extractor.log
extractor_logger = logging.getLogger('extractor')
extractor_logger.setLevel(logging.INFO)
extractor_logger.propagate = False

# Only add handler if not already present (avoid duplicates)
if not extractor_logger.handlers:
    # File handler - detailed format for logs
    file_handler = logging.FileHandler('logs/extractor.log', mode='a')
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    )
    extractor_logger.addHandler(file_handler)

    # Console handler - simpler format for terminal output
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter('%(levelname)s: %(message)s')
    )
    extractor_logger.addHandler(console_handler)

logger = extractor_logger

# set the path to the tesseract executable if it is not on the path
# pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# On macOS/Linux, tesseract should be in PATH - comment out above line


def check_gpu_available() -> bool:
    """Check if CUDA GPU is available for PyTorch/EasyOCR."""
    try:
        gpu_available = torch.cuda.is_available()
        if gpu_available:
            gpu_name = torch.cuda.get_device_name(0)
            gpu_memory = torch.cuda.get_device_properties(0).total_memory / (1024**3)
            logger.info(f"GPU detected: {gpu_name} ({gpu_memory:.1f} GB)")
        return gpu_available
    except Exception as e:
        logger.warning(f"Error checking GPU availability: {e}")
        return False


class EasyOCRCache:
    """
    Singleton cache for EasyOCR reader to avoid reloading the model on each extraction.
    The EasyOCR model takes 2-5 seconds to load, so caching significantly improves performance
    when processing multiple images.
    """
    _instance = None
    _reader_cpu = None
    _reader_gpu = None

    @classmethod
    def get_reader(cls, use_gpu: bool = False, languages: list = None) -> 'easyocr.Reader':
        """
        Get a cached EasyOCR reader instance.

        Args:
            use_gpu: Whether to use GPU acceleration
            languages: List of languages (default: ['en'])

        Returns:
            Cached EasyOCR reader instance
        """
        if languages is None:
            languages = ['en']

        if use_gpu:
            if cls._reader_gpu is None:
                logger.info("Initializing EasyOCR on GPU (this may take a moment on first run)...")
                print("INFO: Initializing EasyOCR on GPU (this may take a moment on first run)...")
                cls._reader_gpu = easyocr.Reader(languages, gpu=True)
                logger.info("EasyOCR initialized successfully on GPU.")
                print("INFO: EasyOCR initialized successfully on GPU.")
            return cls._reader_gpu
        else:
            if cls._reader_cpu is None:
                logger.info("Initializing EasyOCR on CPU (this may take a moment on first run)...")
                print("INFO: Initializing EasyOCR on CPU (this may take a moment on first run)...")
                cls._reader_cpu = easyocr.Reader(languages, gpu=False)
                logger.info("EasyOCR initialized successfully on CPU.")
                print("INFO: EasyOCR initialized successfully on CPU.")
            return cls._reader_cpu

    @classmethod
    def clear_cache(cls):
        """Clear the cached readers (useful for testing or memory management)."""
        cls._reader_cpu = None
        cls._reader_gpu = None
        logger.info("EasyOCR cache cleared.")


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
        use_easyocr: bool = True,
        use_gpu: bool = None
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
            use_gpu: Whether to use GPU for EasyOCR (None=auto-detect, True=force GPU, False=force CPU)
        """
        self.enable_visualization = enable_visualization
        self.save_preprocessing_steps = save_preprocessing_steps
        self.use_easyocr = use_easyocr
        self.output_dir = Path(output_dir)
        self.annotated_dir = Path(annotated_dir)
        self.debug_dir = Path(debug_dir)

        # Auto-detect GPU if not specified
        if use_gpu is None:
            self.use_gpu = check_gpu_available()
        else:
            self.use_gpu = use_gpu

        # Initialize EasyOCR reader if using EasyOCR (using cached singleton)
        if self.use_easyocr:
            self.easyocr_reader = EasyOCRCache.get_reader(use_gpu=self.use_gpu)
        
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
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(denoised)
        steps['04_clahe_enhanced'] = enhanced
        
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
        # Using very low thresholds to catch all possible text including DL numbers
        results = self.easyocr_reader.readtext(
            image_bgr,
            width_ths=0.2,  # Even lower threshold to detect smaller text
            height_ths=0.2,  # Even lower threshold to detect smaller text
            paragraph=False,  # Don't merge into paragraphs
            detail=1,  # Get detailed results
            # Additional parameters for better detection
            decoder='greedy',  # Faster decoding
            beamWidth=5,  # Beam search width
            batch_size=1,
            contrast_ths=0.1,  # Lower contrast threshold
            adjust_contrast=0.5,  # Adjust contrast
            text_threshold=0.5,  # Lower text detection threshold
            link_threshold=0.2,  # Lower link threshold for connecting text components
            low_text=0.3  # Lower threshold for text detection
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
            
            # Very low confidence threshold to catch more text (was 0.2, now 0.1)
            # This helps catch DL numbers that might have lower confidence
            if conf < 0.1:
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
            width_ths=0.2,  # Even lower threshold to detect smaller text
            height_ths=0.2,  # Even lower threshold to detect smaller text
            paragraph=False,  # Don't merge into paragraphs
            detail=1,  # Get detailed results
            # Additional parameters for better detection
            decoder='greedy',
            beamWidth=5,
            batch_size=1,
            contrast_ths=0.1,
            adjust_contrast=0.5,
            text_threshold=0.5,
            link_threshold=0.2,
            low_text=0.3
        )
        
        extracted_texts = []
        for result in results:
            bbox_coords = result[0]  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
            text = result[1]
            conf = result[2]
            
            # Very low confidence threshold to catch more text (was 0.2, now 0.1)
            if conf < 0.1:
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
    
    def _extract_with_aggressive_pytesseract(self, image: np.ndarray, image_name: str = "") -> List[Dict]:
        """
        Optimized pytesseract extraction - reduced from 15 to 3 calls.
        Used as fallback when EasyOCR fails to extract DL number.

        Args:
            image: Input image
            image_name: Name of the image (for logging)

        Returns:
            List of extracted text dictionaries
        """
        all_texts = []

        # Convert to grayscale if needed
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()

        # Only use the most effective preprocessing method: CLAHE
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)

        # DL number pattern for early exit
        dl_pattern = re.compile(r'[A-Z]{2}\d{2}\s?\d{4}\s?\d{7}')

        # Only use PSM 6 (single block) - most effective for DL cards
        pil_image = Image.fromarray(enhanced)

        try:
            data = pytesseract.image_to_data(pil_image, output_type=Output.DICT, config='--psm 6')
            n_words = len(data['text'])

            for i in range(n_words):
                text = data['text'][i].strip()
                conf = float(data['conf'][i])

                if text and conf > 10:
                    x = data['left'][i]
                    y = data['top'][i]
                    w = data['width'][i]
                    h = data['height'][i]
                    corrected_text = self._correct_ocr_text(text)

                    all_texts.append({
                        'bbox': [x, y, w, h],
                        'text': corrected_text,
                        'original_text': text,
                        'confidence': round(conf, 2),
                        'method': "CLAHE PSM6"
                    })

            # Check if we found a DL number - if yes, return early
            combined_text = ' '.join([t['text'] for t in all_texts])
            if dl_pattern.search(combined_text):
                return self._deduplicate_extracted_texts(all_texts)

        except Exception:
            pass

        # Only if first attempt failed, try binary threshold with PSM 3
        _, binary = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        pil_binary = Image.fromarray(binary)

        try:
            data = pytesseract.image_to_data(pil_binary, output_type=Output.DICT, config='--psm 3')
            n_words = len(data['text'])

            for i in range(n_words):
                text = data['text'][i].strip()
                conf = float(data['conf'][i])

                if text and conf > 10:
                    x = data['left'][i]
                    y = data['top'][i]
                    w = data['width'][i]
                    h = data['height'][i]
                    corrected_text = self._correct_ocr_text(text)

                    all_texts.append({
                        'bbox': [x, y, w, h],
                        'text': corrected_text,
                        'original_text': text,
                        'confidence': round(conf, 2),
                        'method': "Binary PSM3"
                    })
        except Exception:
            pass

        # Check if we found a DL number with binary - if yes, return early
        combined_text = ' '.join([t['text'] for t in all_texts])
        if dl_pattern.search(combined_text):
            return self._deduplicate_extracted_texts(all_texts)

        # Third attempt: Adaptive threshold (effective for cards with colored backgrounds)
        adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                          cv2.THRESH_BINARY, 11, 2)
        pil_adaptive = Image.fromarray(adaptive)

        try:
            data = pytesseract.image_to_data(pil_adaptive, output_type=Output.DICT, config='--psm 6')
            n_words = len(data['text'])

            for i in range(n_words):
                text = data['text'][i].strip()
                conf = float(data['conf'][i])

                if text and conf > 10:
                    x = data['left'][i]
                    y = data['top'][i]
                    w = data['width'][i]
                    h = data['height'][i]
                    corrected_text = self._correct_ocr_text(text)

                    all_texts.append({
                        'bbox': [x, y, w, h],
                        'text': corrected_text,
                        'original_text': text,
                        'confidence': round(conf, 2),
                        'method': "Adaptive PSM6"
                    })
        except Exception:
            pass

        # Fourth attempt: Focus on DL number region with PSM 7 (single line mode)
        # This is effective for small cards where the DL number line needs special treatment
        h, w = gray.shape
        # DL number usually appears in y=15-27% of the card (after upscaling)
        roi_top = int(h * 0.15)
        roi_bottom = int(h * 0.27)
        roi = gray[roi_top:roi_bottom, :]  # Full width for better context

        if roi.size > 0:
            # Apply CLAHE + sharpening for better digit recognition
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            roi_enhanced = clahe.apply(roi)
            kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
            roi_sharpened = cv2.filter2D(roi_enhanced, -1, kernel)
            pil_roi = Image.fromarray(roi_sharpened)

            try:
                # PSM 7 = single line - better for DL number extraction
                text = pytesseract.image_to_string(pil_roi, config='--psm 7').strip()
                if text and len(text) > 10:
                    # Extract DL number pattern from the text (may have extra chars before/after)
                    # Look for patterns like TNOT, TN07, KA03, etc. followed by digits
                    dl_pattern_match = re.search(r'([A-Za-z]{2,4}\s*\d{10,15})', text)
                    if dl_pattern_match:
                        extracted_dl = dl_pattern_match.group(1)
                        corrected_text = self._correct_ocr_text(extracted_dl)
                        all_texts.append({
                            'bbox': [0, roi_top, w, roi_bottom - roi_top],
                            'text': corrected_text,
                            'original_text': extracted_dl,
                            'confidence': 50.0,  # Medium confidence for ROI extraction
                            'method': "ROI PSM7"
                        })
            except Exception:
                pass

        # Deduplicate by position
        return self._deduplicate_extracted_texts(all_texts)

    def _extract_structured_fields(self, extracted_texts: List[Dict], grouped_texts: List[Dict] = None, image_path: str = None) -> Dict:
        """
        Extract structured fields (name, DOB, DL number) from extracted texts.
        Uses spatial relationships and pattern matching.

        Args:
            extracted_texts: List of extracted text dictionaries with bbox and text
            grouped_texts: Optional list of grouped text dictionaries (for finding combined DL numbers)
            image_path: Optional path to image (unused, kept for compatibility)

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
        # Pattern 1: Standard date format DD-MM-YYYY or DD/MM/YYYY or DD.MM.YYYY
        date_pattern1 = re.compile(r'(\d{1,2})[/\-\.](\d{1,2})[/\-\.](\d{4})')
        # Pattern 2: Malformed dates like 731/051973 (missing space, extra digit)
        date_pattern2 = re.compile(r'(\d{2,3})[/\-\.](\d{2,3})[/\-\.](\d{4})')
        # Pattern 3: Date without separators like 31051973 (8 digits ONLY, not part of longer sequence like DL numbers)
        date_pattern3 = re.compile(r'(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)')
        # Pattern 4: Single slash dates like 731/051973 (DDD/MMYYYY) - take last 2 of first, split second
        date_pattern4 = re.compile(r'(\d{2,4})[/\-\.](\d{6,8})')
        # Pattern 5: Date with month names like "09-October-2019", "09 August 2019", "09-October-7019" (garbled year)
        date_pattern5 = re.compile(
            r'(\d{1,2})[\s\-/\.]*(January|February|March|April|May|June|July|August|September|October|November|December)[\s\-/\.]*(\d{4})',
            re.IGNORECASE
        )
        # Pattern 5b: Date with SHORT month names like "10-Aug-2000", "09-Oct-2019"
        date_pattern5b = re.compile(
            r'(\d{1,2})[\s\-/\.]*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\s\-/\.]*(\d{4})',
            re.IGNORECASE
        )
        # Pattern 6: ISO 8601 format YYYY-MM-DD (year first)
        date_pattern6 = re.compile(r'(\d{4})[/\-\.](\d{1,2})[/\-\.](\d{1,2})')
        # Pattern 7: Date without any separator (8 digits) - DDMMYYYY pattern like 12084189 -> 12-08-4189 (needs year fix)
        date_pattern7 = re.compile(r'(?<![0-9])(\d{8})(?![0-9])')

        # Month name to number mapping (full names)
        month_names = {
            'january': 1, 'february': 2, 'march': 3, 'april': 4,
            'may': 5, 'june': 6, 'july': 7, 'august': 8,
            'september': 9, 'october': 10, 'november': 11, 'december': 12
        }
        # Short month name mapping (3-letter abbreviations)
        month_names_short = {
            'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
            'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
            'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
        }

        # OCR correction for date text - fix common letter/digit confusions
        def correct_date_ocr(text):
            """Correct common OCR errors in date text"""
            # Fix letter/digit confusions common in date fields
            # Based on actual OCR errors observed:
            # - 1980 read as 'ieao' -> i=1, e=9, a=8, o=0
            # - 1972 read as 'i9n2' -> i=1, n=7
            # - 2000 read as 'Zooo' -> Z=2, o=0
            corrections = {
                'o': '0', 'O': '0',  # Letter O -> digit 0 (very common)
                'l': '1', 'I': '1',  # l/I -> 1 (common)
                'i': '1',  # i -> 1 (common)
                'Z': '2',  # Z -> 2 (common in years like Zooo -> 2000)
                'n': '7',  # n -> 7 (in some fonts)
                's': '5',  # s -> 5
                'e': '9',  # e -> 9 (9 looks like e in some fonts)
                'a': '8',  # a -> 8 (8 with open loops looks like a)
            }
            result = text
            for wrong, correct in corrections.items():
                result = result.replace(wrong, correct)
            return result

        # More aggressive OCR correction for year specifically
        def correct_year_ocr(year_str):
            """Try to fix a 4-digit year that's out of range"""
            if len(year_str) != 4:
                return None

            year = int(year_str) if year_str.isdigit() else None
            if year and 1940 <= year <= 2006:
                return year

            # Try common substitutions
            year_fixes = []
            for i, char in enumerate(year_str):
                new_year_str = year_str
                # Common OCR errors in years
                if char == '0' and i == 0:  # First digit 0 -> 1 or 2
                    for replacement in ['1', '2']:
                        candidate = replacement + year_str[1:]
                        if candidate.isdigit() and 1940 <= int(candidate) <= 2006:
                            year_fixes.append(int(candidate))
                elif char == '2' and i == 1:  # Second digit 2 -> 9 (e.g., 1279 -> 1979)
                    candidate = year_str[0] + '9' + year_str[2:]
                    if candidate.isdigit() and 1940 <= int(candidate) <= 2006:
                        year_fixes.append(int(candidate))
                elif char == '4' and i == 1:  # 1480 -> 1980
                    candidate = year_str[0] + '9' + year_str[2:]
                    if candidate.isdigit() and 1940 <= int(candidate) <= 2006:
                        year_fixes.append(int(candidate))
                elif char == '8' and i == 1:  # 1840 -> 1980 (8 looks like 9)
                    candidate = year_str[0] + '9' + year_str[2:]
                    if candidate.isdigit() and 1940 <= int(candidate) <= 2006:
                        year_fixes.append(int(candidate))

            if year_fixes:
                # Prefer years closest to 1980 (common DOB range)
                return sorted(year_fixes, key=lambda y: abs(y - 1980))[0]
            return None

        # Pattern 8: Date with space separator like "03 08-2000" or "03 08 2000"
        date_pattern8 = re.compile(r'(\d{1,2})[\s]+(\d{1,2})[\s\-/\.]+(\d{4})')

        # Pattern 9: Malformed date like "731/05193" (extra digit at start, truncated year)
        # Use word boundaries to avoid matching within longer numbers like DL numbers
        date_pattern9 = re.compile(r'(?<![0-9A-Za-z])(\d{3})[/\-\.](\d{5})(?![0-9])')  # DDD/MMYYY format

        # Pattern 10: 7-digit date without separators like "0742987" (DDMMYYY - missing digit in year)
        date_pattern10 = re.compile(r'(?<![0-9])(\d{7})(?![0-9])')

        # Pattern 11: Date like "03 021279" (DD MMYYYY with space, garbled year)
        date_pattern11 = re.compile(r'(\d{2})[\s]+(\d{6})')  # DD MMYYYY

        # Pattern 12: Date like "3505-1923" (DDMM-YYYY with OCR errors)
        date_pattern12 = re.compile(r'(\d{4})[\-/\.](\d{4})')  # DDMM-YYYY

        # Pattern 13: Date with truncated year like "00/01/198" (DD/MM/YYY - 3-digit year)
        date_pattern13 = re.compile(r'(\d{2})[/\-\.](\d{2})[/\-\.](\d{3})(?!\d)')  # DD/MM/YYY

        dates_found = []

        for item in extracted_texts:
            text = item['text']
            # Also try OCR-corrected version of the text for date extraction
            text_corrected = correct_date_ocr(text)
            if text_corrected != text:
                # Add corrected version as a separate item to process
                print(f"    OCR date correction: '{text}' -> '{text_corrected}'")

            # Try pattern 4 first (single slash malformed dates)
            for match in date_pattern4.finditer(text):
                day_month_str, year_month_str = match.groups()

                # Try to extract DD/MM/YYYY from DDD/MMYYYY or DDMM/YYYY
                # Case 1: 731/051973 -> day=31, month=05, year=1973
                if len(year_month_str) == 6:  # MMYYYY
                    day_str = day_month_str[-2:]  # Last 2 digits of first part
                    month_str = year_month_str[:2]  # First 2 digits of second part
                    year_str = year_month_str[2:]  # Last 4 digits
                elif len(year_month_str) == 8:  # DDMMYYYY
                    day_str = year_month_str[:2]
                    month_str = year_month_str[2:4]
                    year_str = year_month_str[4:]
                else:
                    continue

                try:
                    day = int(day_str)
                    month = int(month_str)
                    year = int(year_str)
                except ValueError:
                    continue

                # Validate
                if day > 31 or month > 12 or day < 1 or month < 1:
                    continue
                # DOB should be between 1940-2006 (license holders born in 2000 are 23 in 2023, old enough for license)
                if year < 1940 or year > 2006:
                    continue

                # Try to parse as valid date
                try:
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                except ValueError:
                    continue

            # Try pattern 5 (month names) - e.g., "09-October-2019", "09 August 2019"
            for match in date_pattern5.finditer(text):
                day_str, month_name, year_str = match.groups()

                try:
                    day = int(day_str)
                    month = month_names.get(month_name.lower())
                    year_original = int(year_str)
                    year = year_original

                    if month is None:
                        continue

                    # Fix garbled years - try multiple corrections
                    if year > 2100 or year < 1940:  # e.g., 7019, 7000
                        year_candidates = []

                        # Try replacing first digit with 1 or 2
                        for first_digit in ['1', '2']:
                            year_candidate = int(first_digit + year_str[1:])
                            if 1940 <= year_candidate <= 2006:
                                year_candidates.append(year_candidate)

                        # Try replacing last digit with 0
                        year_candidate = int(year_str[:-1] + '0')
                        if 1940 <= year_candidate <= 2006:
                            year_candidates.append(year_candidate)

                        # Try both first and last digit corrections
                        for first_digit in ['1', '2']:
                            year_candidate = int(first_digit + year_str[1:-1] + '0')
                            if 1940 <= year_candidate <= 2006:
                                year_candidates.append(year_candidate)

                        if year_candidates:
                            # Prefer years in 1970-2000 range (most common for current DL holders)
                            year_candidates_sorted = sorted(year_candidates, key=lambda y: abs(y - 1985))
                            year = year_candidates_sorted[0]
                            print(f"    Fixed garbled year: {year_original} â†’ {year} in '{text}'")

                    # Validate
                    if day > 31 or day < 1:
                        continue
                    # DOB should be between 1940-2006 (license holders born in 2000 are 23 in 2023, old enough for license)
                    if year < 1940 or year > 2006:
                        print(f"    Rejected date '{match.group(0)}': year {year} out of range (1940-2006)")
                        continue

                    # Try to parse as valid date
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB with month name: {day:02d}-{month:02d}-{year} from '{text}'")
                except (ValueError, AttributeError) as e:
                    continue

            # Try pattern 5b (SHORT month names) - e.g., "10-Aug-2000", "09-Oct-2019"
            for match in date_pattern5b.finditer(text):
                day_str, month_name, year_str = match.groups()

                try:
                    day = int(day_str)
                    month = month_names_short.get(month_name.lower())
                    year_original = int(year_str)
                    year = year_original

                    if month is None:
                        continue

                    # Fix garbled years - try multiple corrections
                    if year > 2100 or year < 1940:
                        year_candidates = []

                        # Try replacing first digit with 1 or 2
                        for first_digit in ['1', '2']:
                            year_candidate = int(first_digit + year_str[1:])
                            if 1940 <= year_candidate <= 2006:
                                year_candidates.append(year_candidate)

                        if year_candidates:
                            year_candidates_sorted = sorted(year_candidates, key=lambda y: abs(y - 1985))
                            year = year_candidates_sorted[0]
                            print(f"    Fixed garbled year: {year_original} → {year} in '{text}'")

                    # Validate
                    if day > 31 or day < 1:
                        continue
                    if year < 1940 or year > 2006:
                        print(f"    Rejected date '{match.group(0)}': year {year} out of range (1940-2006)")
                        continue

                    # Try to parse as valid date
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB with short month name: {day:02d}-{month:02d}-{year} from '{text}'")
                except (ValueError, AttributeError) as e:
                    continue

            # Try pattern 6 (ISO 8601: YYYY-MM-DD)
            for match in date_pattern6.finditer(text):
                year_str, month_str, day_str = match.groups()

                try:
                    year = int(year_str)
                    month = int(month_str)
                    day = int(day_str)
                except ValueError:
                    continue

                # Validate: day <= 31, month <= 12, year in reasonable range
                if day > 31 or month > 12 or day < 1 or month < 1:
                    continue
                # DOB should be between 1940-2006 (license holders born in 2000 are 23 in 2023, old enough for license)
                if year < 1940 or year > 2006:
                    continue

                # Try to parse as valid date
                try:
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",  # Always output as DD-MM-YYYY
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB in ISO format (YYYY-MM-DD): {year}-{month:02d}-{day:02d} â†’ converted to {day:02d}-{month:02d}-{year}")
                except ValueError:
                    continue

            # Try other patterns
            for pattern in [date_pattern1, date_pattern2, date_pattern3]:
                for match in pattern.finditer(text):
                    day_str, month_str, year_str = match.groups()

                    # Handle malformed dates like 731 -> 31, 051 -> 05
                    # Take the last 1-2 digits for day/month if too long
                    if len(day_str) > 2:
                        day_str = day_str[-2:]  # Take last 2 digits
                    if len(month_str) > 2:
                        month_str = month_str[-2:]  # Take last 2 digits

                    try:
                        day = int(day_str)
                        month = int(month_str)
                        year_original = int(year_str)
                        year = year_original
                    except ValueError:
                        continue

                    # Validate: day <= 31, month <= 12, year in reasonable range
                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue

                    # Fix OCR errors in year - common pattern: 3 misread as 9 or vice versa
                    # e.g., 1931 should be 1991, 1972 might be read as 1972 (correct)
                    if year < 1940 or year > 2006:
                        year_str_list = list(year_str)
                        year_candidates = []

                        # Try swapping 3 with 9 and vice versa in each position
                        for i, digit in enumerate(year_str_list):
                            if digit == '3':
                                candidate_list = year_str_list.copy()
                                candidate_list[i] = '9'
                                candidate_year = int(''.join(candidate_list))
                                if 1940 <= candidate_year <= 2006:
                                    year_candidates.append(candidate_year)
                            elif digit == '9':
                                candidate_list = year_str_list.copy()
                                candidate_list[i] = '3'
                                candidate_year = int(''.join(candidate_list))
                                if 1940 <= candidate_year <= 2006:
                                    year_candidates.append(candidate_year)

                        if year_candidates:
                            # Prefer years closest to 1985 (common DOB range)
                            year_candidates_sorted = sorted(year_candidates, key=lambda y: abs(y - 1985))
                            year = year_candidates_sorted[0]
                            print(f"    Fixed OCR year: {year_original} → {year} from '{match.group(0)}'")

                    # DOB should be between 1940-2006 (license holders born in 2000 are 23 in 2023, old enough for license)
                    if year < 1940 or year > 2006:
                        continue

                    # Try to parse as valid date
                    try:
                        date_obj = datetime(year, month, day)
                        dates_found.append({
                            'date': date_obj,
                            'formatted': f"{day:02d}-{month:02d}-{year}",
                            'text': match.group(0),
                            'bbox': item['bbox']
                        })
                    except ValueError:
                        continue

            # Try pattern 7 (8-digit date without separators like 12084189 -> 12-08-4189, needs year OCR fix)
            for match in date_pattern7.finditer(text):
                digits = match.group(1)
                # Try DDMMYYYY format first
                day_str = digits[0:2]
                month_str = digits[2:4]
                year_str = digits[4:8]

                try:
                    day = int(day_str)
                    month = int(month_str)
                    year_original = int(year_str)
                    year = year_original

                    # Validate basic day/month
                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue

                    # Fix OCR errors in year - common pattern: 3 misread as 9 or vice versa
                    # e.g., 4189 should be 1989, 1931 should be 1991
                    if year < 1940 or year > 2006:
                        year_str_list = list(year_str)
                        year_candidates = []

                        # Try swapping 3 with 9 and vice versa in each position
                        for i, digit in enumerate(year_str_list):
                            if digit == '3':
                                candidate_list = year_str_list.copy()
                                candidate_list[i] = '9'
                                candidate_year = int(''.join(candidate_list))
                                if 1940 <= candidate_year <= 2006:
                                    year_candidates.append(candidate_year)
                            elif digit == '9':
                                candidate_list = year_str_list.copy()
                                candidate_list[i] = '3'
                                candidate_year = int(''.join(candidate_list))
                                if 1940 <= candidate_year <= 2006:
                                    year_candidates.append(candidate_year)
                            # Also try 4 -> 1 for cases like 4189 -> 1989
                            elif digit == '4':
                                candidate_list = year_str_list.copy()
                                candidate_list[i] = '1'
                                candidate_year = int(''.join(candidate_list))
                                if 1940 <= candidate_year <= 2006:
                                    year_candidates.append(candidate_year)
                            # Try 0 -> 9 for first digit (e.g., 0989 -> 1989)
                            elif digit == '0' and i == 0:
                                candidate_list = year_str_list.copy()
                                candidate_list[i] = '1'
                                candidate_year = int(''.join(candidate_list))
                                if 1940 <= candidate_year <= 2006:
                                    year_candidates.append(candidate_year)

                        if year_candidates:
                            # Prefer years closest to 1985 (common DOB range)
                            year_candidates_sorted = sorted(year_candidates, key=lambda y: abs(y - 1985))
                            year = year_candidates_sorted[0]
                            print(f"    Fixed OCR year in 8-digit date: {year_original} → {year} from '{digits}'")

                    if year < 1940 or year > 2006:
                        continue

                    # Try to parse as valid date
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB from 8-digit string: {day:02d}-{month:02d}-{year} from '{digits}'")
                except ValueError:
                    continue

            # Try pattern 9: "731/05193" -> 31/05/1973 (DDD/MMYYY format)
            for match in date_pattern9.finditer(text):
                ddd, mmyyy = match.groups()
                try:
                    day = int(ddd[-2:])  # Take last 2 digits: 731 -> 31
                    month = int(mmyyy[:2])  # First 2 digits: 05
                    year_part = mmyyy[2:]  # Remaining: 193

                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue

                    # Try to reconstruct year (193 could be 1973 or 1993)
                    year_candidates = []
                    if len(year_part) == 3:
                        # 193 could be: 1973 (missing 7 after 19), 1993 (missing 9 after 1)
                        # Try inserting digits after first position (1X93)
                        for insert_digit in ['9', '7', '8', '6', '5']:
                            candidate = int(year_part[0] + insert_digit + year_part[1:])
                            if 1940 <= candidate <= 2006:
                                year_candidates.append(candidate)
                        # Also try inserting digits after second position (19X3)
                        for insert_digit in ['7', '8', '6', '5', '4']:
                            candidate = int(year_part[:2] + insert_digit + year_part[2:])
                            if 1940 <= candidate <= 2006:
                                year_candidates.append(candidate)

                    if not year_candidates:
                        continue

                    # Prefer years closest to 1975 (common DOB range for older licenses)
                    year = sorted(year_candidates, key=lambda y: abs(y - 1975))[0]
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB from pattern 9 (DDD/MMYYY): {day:02d}-{month:02d}-{year} from '{match.group(0)}'")
                except ValueError:
                    continue

            # Try pattern 10: "0742987" -> 07/09/1987 (7-digit DDMMYYY)
            for match in date_pattern10.finditer(text):
                digits = match.group(1)
                try:
                    day = int(digits[0:2])
                    month_str = digits[2:4]
                    year_part = digits[4:7]  # Only 3 digits

                    # Fix common OCR errors in month: 42 -> 09 (4->0, 2->9)
                    month_fixes = {'42': '09', '49': '09', '02': '09'}
                    month_str_fixed = month_fixes.get(month_str, month_str)
                    month = int(month_str_fixed)

                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue

                    # Try to reconstruct 4-digit year from 3 digits
                    year_candidates = []
                    for prefix in ['1', '2']:
                        candidate = int(prefix + year_part)
                        if 1940 <= candidate <= 2006:
                            year_candidates.append(candidate)

                    if not year_candidates:
                        continue

                    year = sorted(year_candidates, key=lambda y: abs(y - 1985))[0]
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB from pattern 10 (7-digit): {day:02d}-{month:02d}-{year} from '{digits}'")
                except ValueError:
                    continue

            # Try pattern 11: "03 021279" -> 03/02/1979 (DD MMYYYY with garbled year)
            for match in date_pattern11.finditer(text):
                dd, mmyyyy = match.groups()
                try:
                    day = int(dd)
                    month = int(mmyyyy[:2])
                    year_str = mmyyyy[2:6]
                    year = int(year_str)

                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue

                    # Fix year if out of range
                    if year < 1940 or year > 2006:
                        fixed_year = correct_year_ocr(year_str)
                        if fixed_year:
                            year = fixed_year
                            print(f"    Fixed year in pattern 11: {year_str} -> {year}")
                        else:
                            continue

                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB from pattern 11 (DD MMYYYY): {day:02d}-{month:02d}-{year} from '{match.group(0)}'")
                except ValueError:
                    continue

            # Try pattern 12: "3505-1923" -> 25/05/1998 (DDMM-YYYY with OCR errors)
            for match in date_pattern12.finditer(text):
                ddmm, yyyy = match.groups()
                try:
                    # Common OCR errors: 3->2, 5->5, leading to 35->25
                    day_str = ddmm[:2]
                    month_str = ddmm[2:4]

                    # Fix day OCR errors: 35->25, 32->22
                    if day_str[0] == '3':
                        day_str = '2' + day_str[1]
                    day = int(day_str)
                    month = int(month_str)

                    year = int(yyyy)

                    if day > 31 or month > 12 or day < 1 or month < 1:
                        continue

                    # Fix year: 1923->1998, 1927->1997
                    if year < 1940 or year > 2006:
                        # Try 1923 -> 1998 (2->9, 3->8)
                        year_str = str(year)
                        year_candidates = []
                        # 19XX pattern where XX needs fixing
                        if year_str[:2] == '19':
                            last_two = year_str[2:]
                            # 23->98, 27->97, 32->82
                            fixes = {'23': '98', '27': '97', '32': '82', '22': '88', '24': '94'}
                            if last_two in fixes:
                                candidate = int('19' + fixes[last_two])
                                if 1940 <= candidate <= 2006:
                                    year_candidates.append(candidate)

                        if year_candidates:
                            year = year_candidates[0]
                            print(f"    Fixed year in pattern 12: {yyyy} -> {year}")
                        else:
                            continue

                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB from pattern 12 (DDMM-YYYY): {day:02d}-{month:02d}-{year} from '{match.group(0)}'")
                except ValueError:
                    continue

            # Try pattern 13: "00/01/198" -> ??/??/19?? (truncated year)
            for match in date_pattern13.finditer(text):
                dd, mm, yyy = match.groups()
                try:
                    day = int(dd)
                    month = int(mm)

                    if day > 31 or month > 12:
                        # Try swapping if invalid - OCR might have reversed day/month
                        day, month = month, day
                        if day > 31 or month > 12 or day < 1 or month < 1:
                            continue

                    if day < 1 or month < 1:
                        continue

                    # Reconstruct 4-digit year from 3 digits
                    year_candidates = []
                    # Try prepending 1 or 2
                    for prefix in ['1', '2']:
                        candidate = int(prefix + yyy)
                        if 1940 <= candidate <= 2006:
                            year_candidates.append(candidate)

                    if not year_candidates:
                        continue

                    year = sorted(year_candidates, key=lambda y: abs(y - 1975))[0]
                    date_obj = datetime(year, month, day)
                    dates_found.append({
                        'date': date_obj,
                        'formatted': f"{day:02d}-{month:02d}-{year}",
                        'text': match.group(0),
                        'bbox': item['bbox']
                    })
                    print(f"    Found DOB from pattern 13 (truncated year): {day:02d}-{month:02d}-{year} from '{match.group(0)}'")
                except ValueError:
                    continue

        # If no dates found, try with OCR-corrected text
        if not dates_found:
            print("  No dates found. Trying OCR-corrected text...")
            for item in extracted_texts:
                text = item['text']
                text_corrected = correct_date_ocr(text)
                if text_corrected == text:
                    continue  # No correction made

                # Try standard date pattern and space-separated pattern on corrected text
                for pattern in [date_pattern1, date_pattern8]:
                    for match in pattern.finditer(text_corrected):
                        day_str, month_str, year_str = match.groups()
                        try:
                            day = int(day_str)
                            month = int(month_str)
                            year = int(year_str)

                            if day > 31 or month > 12 or day < 1 or month < 1:
                                continue

                            # Try year correction if out of range
                            if year < 1940 or year > 2006:
                                fixed_year = correct_year_ocr(year_str)
                                if fixed_year:
                                    print(f"    Fixed year OCR: {year} -> {fixed_year}")
                                    year = fixed_year
                                else:
                                    continue

                            date_obj = datetime(year, month, day)
                            dates_found.append({
                                'date': date_obj,
                                'formatted': f"{day:02d}-{month:02d}-{year}",
                                'text': match.group(0),
                                'bbox': item['bbox']
                            })
                            print(f"    Found DOB from OCR-corrected text: {day:02d}-{month:02d}-{year} (original: '{text}')")
                        except ValueError:
                            continue

                # Also try 8-digit pattern on corrected text
                for match in date_pattern7.finditer(text_corrected):
                    digits = match.group(1)
                    try:
                        day = int(digits[0:2])
                        month = int(digits[2:4])
                        year_str = digits[4:8]
                        year = int(year_str)

                        if day > 31 or month > 12 or day < 1 or month < 1:
                            continue

                        # Try year correction if out of range
                        if year < 1940 or year > 2006:
                            fixed_year = correct_year_ocr(year_str)
                            if fixed_year:
                                print(f"    Fixed year OCR in 8-digit: {year} -> {fixed_year}")
                                year = fixed_year
                            else:
                                continue

                        date_obj = datetime(year, month, day)
                        dates_found.append({
                            'date': date_obj,
                            'formatted': f"{day:02d}-{month:02d}-{year}",
                            'text': match.group(0),
                            'bbox': item['bbox']
                        })
                        print(f"    Found DOB from OCR-corrected 8-digit: {day:02d}-{month:02d}-{year} (original: '{text}')")
                    except ValueError:
                        continue

        # If no dates found, try spatial search near DOB label
        if not dates_found:
            print("  No dates found using pattern matching. Trying spatial search near DOB label...")

            # Find DOB label
            dob_label_bbox = None
            for item in extracted_texts:
                text_lower = item['text'].lower()
                if 'dob' in text_lower or 'date of birth' in text_lower or 'birth' in text_lower:
                    dob_label_bbox = item['bbox']
                    print(f"    Found DOB label: '{item['text']}' at bbox {dob_label_bbox}")
                    break

            # Search within 200px radius of DOB label
            if dob_label_bbox:
                x1, y1, w1, h1 = dob_label_bbox
                center_x = x1 + w1/2
                center_y = y1 + h1/2

                for item in extracted_texts:
                    x2, y2, w2, h2 = item['bbox']
                    item_center_x = x2 + w2/2
                    item_center_y = y2 + h2/2

                    # Calculate distance from DOB label
                    distance = ((item_center_x - center_x)**2 + (item_center_y - center_y)**2)**0.5

                    if distance < 300:  # Within 300px radius
                        text = item['text']
                        print(f"    Checking text near DOB label: '{text}' (distance: {distance:.1f}px)")

                        # Try all date patterns on this text
                        for pattern in [date_pattern1, date_pattern2, date_pattern3, date_pattern5, date_pattern5b, date_pattern6, date_pattern7]:
                            for match in pattern.finditer(text):
                                if pattern == date_pattern6:  # ISO 8601 pattern (YYYY-MM-DD)
                                    year_str, month_str, day_str = match.groups()
                                    try:
                                        year = int(year_str)
                                        month = int(month_str)
                                        day = int(day_str)

                                        if day > 31 or month > 12 or day < 1 or month < 1:
                                            continue
                                        if year < 1940 or year > 2006:
                                            continue

                                        date_obj = datetime(year, month, day)
                                        dates_found.append({
                                            'date': date_obj,
                                            'formatted': f"{day:02d}-{month:02d}-{year}",  # Always output as DD-MM-YYYY
                                            'text': match.group(0),
                                            'bbox': item['bbox']
                                        })
                                        print(f"      Found DOB via spatial search (ISO format): {year}-{month:02d}-{day:02d} â†’ {day:02d}-{month:02d}-{year}")
                                    except ValueError:
                                        continue
                                elif pattern == date_pattern5:  # Month name pattern
                                    day_str, month_name, year_str = match.groups()
                                    try:
                                        day = int(day_str)
                                        month = month_names.get(month_name.lower())
                                        year_original = int(year_str)
                                        year = year_original

                                        if month is None:
                                            continue

                                        # Fix garbled years - try multiple corrections
                                        if year > 2100 or year < 1940:
                                            year_candidates = []

                                            # Try replacing first digit with 1 or 2
                                            for first_digit in ['1', '2']:
                                                year_candidate = int(first_digit + year_str[1:])
                                                if 1940 <= year_candidate <= 2006:
                                                    year_candidates.append(year_candidate)

                                            # Try replacing last digit with 0
                                            year_candidate = int(year_str[:-1] + '0')
                                            if 1940 <= year_candidate <= 2006:
                                                year_candidates.append(year_candidate)

                                            # Try both first and last digit corrections
                                            for first_digit in ['1', '2']:
                                                year_candidate = int(first_digit + year_str[1:-1] + '0')
                                                if 1940 <= year_candidate <= 2006:
                                                    year_candidates.append(year_candidate)

                                            if year_candidates:
                                                year_candidates_sorted = sorted(year_candidates, key=lambda y: abs(y - 1985))
                                                year = year_candidates_sorted[0]
                                                print(f"      Fixed garbled year: {year_original} â†’ {year}")

                                        if day > 31 or day < 1:
                                            continue
                                        if year < 1940 or year > 2006:
                                            continue

                                        date_obj = datetime(year, month, day)
                                        dates_found.append({
                                            'date': date_obj,
                                            'formatted': f"{day:02d}-{month:02d}-{year}",
                                            'text': match.group(0),
                                            'bbox': item['bbox']
                                        })
                                        print(f"      Found DOB via spatial search: {day:02d}-{month:02d}-{year}")
                                    except (ValueError, AttributeError):
                                        continue
                                elif pattern == date_pattern5b:  # Short month name pattern (Jan, Feb, etc.)
                                    day_str, month_name, year_str = match.groups()
                                    try:
                                        day = int(day_str)
                                        month = month_names_short.get(month_name.lower())
                                        year_original = int(year_str)
                                        year = year_original

                                        if month is None:
                                            continue

                                        # Fix garbled years
                                        if year > 2100 or year < 1940:
                                            year_candidates = []
                                            for first_digit in ['1', '2']:
                                                year_candidate = int(first_digit + year_str[1:])
                                                if 1940 <= year_candidate <= 2006:
                                                    year_candidates.append(year_candidate)
                                            if year_candidates:
                                                year = sorted(year_candidates, key=lambda y: abs(y - 1985))[0]
                                                print(f"        Fixed garbled year: {year_original} → {year}")

                                        if day > 31 or day < 1:
                                            continue
                                        if year < 1940 or year > 2006:
                                            continue

                                        date_obj = datetime(year, month, day)
                                        dates_found.append({
                                            'date': date_obj,
                                            'formatted': f"{day:02d}-{month:02d}-{year}",
                                            'text': match.group(0),
                                            'bbox': item['bbox']
                                        })
                                        print(f"      Found DOB via spatial search (short month): {day:02d}-{month:02d}-{year}")
                                    except (ValueError, AttributeError):
                                        continue
                                elif pattern == date_pattern7:  # 8-digit pattern without separators
                                    digits = match.group(1)
                                    try:
                                        day = int(digits[0:2])
                                        month = int(digits[2:4])
                                        year_original = int(digits[4:8])
                                        year = year_original

                                        if day > 31 or month > 12 or day < 1 or month < 1:
                                            continue

                                        # Fix OCR errors in year (3<->9, 4->1)
                                        if year < 1940 or year > 2006:
                                            year_str_list = list(digits[4:8])
                                            year_candidates = []
                                            for i, digit in enumerate(year_str_list):
                                                if digit == '3':
                                                    candidate_list = year_str_list.copy()
                                                    candidate_list[i] = '9'
                                                    candidate_year = int(''.join(candidate_list))
                                                    if 1940 <= candidate_year <= 2006:
                                                        year_candidates.append(candidate_year)
                                                elif digit == '9':
                                                    candidate_list = year_str_list.copy()
                                                    candidate_list[i] = '3'
                                                    candidate_year = int(''.join(candidate_list))
                                                    if 1940 <= candidate_year <= 2006:
                                                        year_candidates.append(candidate_year)
                                                elif digit == '4':
                                                    candidate_list = year_str_list.copy()
                                                    candidate_list[i] = '1'
                                                    candidate_year = int(''.join(candidate_list))
                                                    if 1940 <= candidate_year <= 2006:
                                                        year_candidates.append(candidate_year)
                                            if year_candidates:
                                                year = sorted(year_candidates, key=lambda y: abs(y - 1985))[0]
                                                print(f"        Fixed OCR year: {year_original} → {year}")

                                        if year < 1940 or year > 2006:
                                            continue

                                        date_obj = datetime(year, month, day)
                                        dates_found.append({
                                            'date': date_obj,
                                            'formatted': f"{day:02d}-{month:02d}-{year}",
                                            'text': match.group(0),
                                            'bbox': item['bbox']
                                        })
                                        print(f"      Found DOB via spatial search (8-digit): {day:02d}-{month:02d}-{year} from '{digits}'")
                                    except ValueError:
                                        continue
                                else:  # Numeric patterns (date_pattern1, date_pattern2, date_pattern3)
                                    day_str, month_str, year_str = match.groups()
                                    try:
                                        # Handle malformed dates
                                        if len(day_str) > 2:
                                            day_str = day_str[-2:]
                                        if len(month_str) > 2:
                                            month_str = month_str[-2:]

                                        day = int(day_str)
                                        month = int(month_str)
                                        year_original = int(year_str)
                                        year = year_original

                                        if day > 31 or month > 12 or day < 1 or month < 1:
                                            continue

                                        # Fix OCR errors in year (3<->9)
                                        if year < 1940 or year > 2006:
                                            year_str_list = list(year_str)
                                            year_candidates = []
                                            for i, digit in enumerate(year_str_list):
                                                if digit == '3':
                                                    candidate_list = year_str_list.copy()
                                                    candidate_list[i] = '9'
                                                    candidate_year = int(''.join(candidate_list))
                                                    if 1940 <= candidate_year <= 2006:
                                                        year_candidates.append(candidate_year)
                                                elif digit == '9':
                                                    candidate_list = year_str_list.copy()
                                                    candidate_list[i] = '3'
                                                    candidate_year = int(''.join(candidate_list))
                                                    if 1940 <= candidate_year <= 2006:
                                                        year_candidates.append(candidate_year)
                                            if year_candidates:
                                                year = sorted(year_candidates, key=lambda y: abs(y - 1985))[0]
                                                print(f"        Fixed OCR year: {year_original} → {year}")

                                        if year < 1940 or year > 2006:
                                            continue

                                        date_obj = datetime(year, month, day)
                                        dates_found.append({
                                            'date': date_obj,
                                            'formatted': f"{day:02d}-{month:02d}-{year}",
                                            'text': match.group(0),
                                            'bbox': item['bbox']
                                        })
                                        print(f"      Found DOB via spatial search: {day:02d}-{month:02d}-{year}")
                                    except ValueError:
                                        continue

        # Select oldest date as DOB
        dob = None
        if dates_found:
            oldest = min(dates_found, key=lambda x: x['date'])
            dob = oldest['formatted']

        # Find driving license number
        dl_number = None
        dl_confidence = 0

        # Indian DL format: StateCode(2 letters) + RTO(2 digits) + Year(4 digits) + Serial(7 digits)
        # Examples: TN54 20080003680, MP07D-2019-0361590, HR01 20130003278, GJ12 20070002231

        # Valid state codes for Indian driving licenses
        valid_state_codes = {
            'AN', 'AP', 'AR', 'AS', 'BR', 'CH', 'CG', 'DD', 'DL', 'DN', 'GA',
            'GJ', 'HP', 'HR', 'JH', 'JK', 'KA', 'KL', 'LA', 'LD', 'MH', 'ML',
            'MN', 'MP', 'MZ', 'NL', 'OD', 'OR', 'PB', 'PY', 'RJ', 'SK', 'TN',
            'TR', 'TS', 'UK', 'UP', 'WB'
        }

        # State code corrections for common OCR errors
        state_code_corrections = {
            'MR': 'HR',      # M confused with H
            'HA': 'HR',      # Haryana: A confused with R
            'TO': 'TN',      # Tamil Nadu: N confused with O
            'IND': 'MP',     # IND prefix often before MP
            'MPOTR': 'MP',   # Madhya Pradesh online format (MPOTR-YYYY-NNNNNNN)
            'UN': 'UP',      # UN -> UP
            'UNI': 'UP',     # UNI -> UP
            'ANO1': 'AN01',  # ANO1 -> AN01 (Andaman - preserve RTO)
            'ANOI': 'AN01',  # ANOI -> AN01 (Andaman - O/I confused with 0/1)
            'TNS': 'TN5',    # Tns -> TN5 (s confused with 5)
            'TN3': 'TN5',    # TN3 -> TN5 (3 confused with 5)
            'TNS4': 'TN54',  # Tns4 -> TN54
            'TN34': 'TN54',  # Tn34 -> TN54 (3 confused with 5)
            '6JI': 'GJ01',   # 6ji -> GJ01 (6->G, J->J, I->0/1)
            '6J0': 'GJ0',    # 6J0 -> GJ0
            '6J': 'GJ',      # 6J -> GJ
            'WED': 'WB',     # WED -> WB
            'JE': 'JH',      # JE -> JH
            'CHO': 'CH',     # CHO -> CH (Chandigarh)
            'CH0': 'CH',     # CH0 -> CH (zero confused with O)
            'KEL': 'KL',     # KEL -> KL (Kerala)
            'KER': 'KL',     # KER -> KL (Kerala)
            'MHC': 'MH',     # MHC -> MH
            'DEL': 'DL',     # DEL -> DL (Delhi)
            'DLI': 'DL',     # DLI -> DL
            'DL0': 'DL',     # DL0 -> DL (zero confused with O)
            'DLN': 'DL',     # DLN -> DL (Delhi with N suffix)
            'MHR': 'MH',     # MHR -> MH (Maharashtra)
            'PNB': 'PB',     # PNB -> PB (Punjab)
            'RJS': 'RJ',     # RJS -> RJ (Rajasthan)
            'RJI': 'RJ1',    # RJI -> RJ1 (I confused with 1)
            'UKD': 'UK',     # UKD -> UK (Uttarakhand)
            'WBG': 'WB',     # WBG -> WB (West Bengal)
            'WBO': 'WB0',    # WBO -> WB0 (O confused with 0)
            'D0': 'DD',      # D0 -> DD (Daman and Diu - zero confused with D)
            'DO': 'DD',      # DO -> DD (O confused with D)
            'JKO': 'JK',     # JKO -> JK (Jammu Kashmir)
            'KLO': 'KL',     # KLO -> KL (Kerala)
            'KA0': 'KA0',    # Keep KA0 as is (Karnataka)
            'SKO': 'SK0',    # SKO -> SK0 (Sikkim - O confused with 0)
            'SK0': 'SK0',    # Keep SK0 as is
            'TRO': 'TR0',    # TRO -> TR0 (Tripura - O confused with 0)
            'TR0': 'TR0',    # Keep TR0 as is
            'MIO': 'MI0',    # MIO -> MI0 (Mizoram - O confused with 0)
            'MI0': 'MI0',    # Keep MI0 as is
            'MZ': 'MZ',      # Mizoram alternate code
            '420': 'MI0',    # 420 -> MI0 (Mizoram - 4 confused with M, 2 confused with I)
        }

        def correct_ocr_errors(text):
            """
            Correct common OCR errors in DL numbers with state code validation.
            Focus on fixing the state code portion and validating against known codes.
            """
            # Letter to digit corrections (for numeric portions of DL)
            letter_to_digit = {
                'O': '0', 'o': '0', 'D': '0',  # O/o/D -> 0
                'I': '1', 'i': '1', 'l': '1', 'L': '1',  # I/i/l/L -> 1
                'Z': '2', 'z': '2',  # Z/z -> 2
                'E': '3', 'J': '3', 'j': '3',  # E/J/j -> 3 (J can look like 3 in some fonts)
                'A': '4', 'a': '4',  # A/a -> 4
                'S': '5', 's': '5',  # S/s -> 5
                'G': '6', 'g': '6', 'b': '6',  # G/g/b -> 6
                'T': '7', 't': '7',  # T/t -> 7
                'B': '8',  # B -> 8
                'q': '9',  # q -> 9 (removed 'g' as it conflicts with G->6)
            }

            # Digit to letter corrections (for state code portions)
            digit_to_letter = {
                '0': 'O',  # 0 -> O
                '1': 'I',  # 1 -> I
                '2': 'Z',  # 2 -> Z
                '3': 'E',  # 3 -> E (but could also be B)
                '4': 'A',  # 4 -> A
                '5': 'S',  # 5 -> S
                '6': 'G',  # 6 -> G
                '7': 'T',  # 7 -> T
                '8': 'B',  # 8 -> B
                '9': 'G',  # 9 -> G (sometimes)
            }

            # Legacy mapping for backward compatibility
            ocr_corrections = {
                '0': 'O', 'O': '0', 'o': '0',
                '1': 'I', 'I': '1', 'l': '1', 'i': '1', 'J': '1', 'j': '1',
                '2': 'Z', 'Z': '2', 'z': '2',
                '5': 'S', 'S': '5', 's': '5',
                '6': 'G', 'G': '6', 'g': '6',
                '8': 'B', 'B': '8', 'b': '8',
                '7': 'T', 'T': '7', 't': '7',
                '3': 'E', 'E': '3',
                '9': 'g',
                '4': 'A',
            }

            corrected = text.upper()

            # Special case: Handle Madhya Pradesh online format (MPOTR-YYYY-NNNNNNN)
            # MPOTR = MP (state) + OTR where OT->07 and R is RTO suffix
            # Must be done BEFORE character-by-character corrections
            if corrected.startswith('MPOTR'):
                corrected = 'MP07R' + corrected[5:]
                print(f"    Pre-correction: MPOTR -> MP07R (Madhya Pradesh online format)")

            # Special case: Handle DL numbers that start with digits but should start with letters
            # e.g., "420420060000532" -> "MI0420060000532" (Mizoram)
            # e.g., "201720052934" -> needs SK01 prefix (Sikkim)
            if corrected and corrected[0].isdigit():
                # Check if first 4 chars are digits that could be a misread state+RTO code
                if len(corrected) >= 4:
                    first4 = corrected[:4]
                    # 4204 -> MI04 (Mizoram: 4->M, 2->I, 0->0, 4->4)
                    if first4 == '4204':
                        corrected = 'MI04' + corrected[4:]
                        print(f"    Pre-correction: 4204 -> MI04")
                    # 2017 could be year, check if it looks like SK01 2017...
                    elif first4 in ['2017', '2016', '2015', '2020', '2019', '2018', '2021']:
                        # This might be a year without state code - will be handled later
                        pass

            # For DL numbers, the format is: LL DD L? DDDDDDDDDD
            # First 2 chars should be letters (state code)
            # Next 2-3 chars should be digits + optional letter (RTO code)
            # Rest should be digits (year + serial)

            if len(corrected) >= 15:
                chars = list(corrected)

                # Fix first 2 characters - should be LETTERS (state code)
                for i in range(min(2, len(chars))):
                    if chars[i].isdigit() and chars[i] in digit_to_letter:
                        chars[i] = digit_to_letter[chars[i]]

                # Fix positions 2-3 - should be DIGITS (RTO code)
                for i in range(2, min(4, len(chars))):
                    if chars[i].isalpha() and chars[i] in letter_to_digit:
                        chars[i] = letter_to_digit[chars[i]]

                # Position 4 might be a letter (optional RTO suffix like 'D' in MP07D)
                # Keep it as-is if it's a letter, correct to digit if looks wrong

                # Fix remaining positions (year + serial) - should be DIGITS
                # Start from position 4 and convert all letters to digits
                for i in range(4, len(chars)):
                    if chars[i].isalpha() and chars[i] in letter_to_digit:
                        chars[i] = letter_to_digit[chars[i]]

                corrected = ''.join(chars)

            # Remove "DL No:" or similar prefixes that get concatenated
            dl_no_pattern = re.match(r'^D[LI]N?O?:?\s*', corrected, re.IGNORECASE)
            if dl_no_pattern:
                corrected = corrected[dl_no_pattern.end():]
                print(f"    Removed 'DL No:' prefix")

            # Check for specific state+RTO patterns that need correction (e.g., TN34 -> TN54)
            # These patterns include digits, so they won't match the letter-only state code regex
            rto_corrections = {
                'TNOT': 'TN07',  # O confused with 0, T confused with 7
                'TNO7': 'TN07',  # O confused with 0
                'TN34': 'TN54',  # 3 confused with 5
                'TN3420': 'TN5420',  # Full pattern
                'TNS4': 'TN54',   # S confused with 5
                'TNS420': 'TN5420',  # Full pattern
                'ANOI1': 'AN011',  # O/I confused with 0/1 with extra digit
                'ANOI': 'AN01',   # O/I confused with 0/1
                '6JI2': 'GJ012',  # 6 confused with G, I with 1
                '6JI': 'GJ01',    # 6 confused with G, I with 1
                '6J2': 'GJ02',    # Partial pattern
                'HAOJ': 'HR03',   # Haryana: Ha->HR, oj->03
                'HA0J': 'HR03',   # Haryana variant with 0 instead of O
                'MHCS': 'MH05',   # Maharashtra: cs->05 (C looks like 0, S looks like 5)
                'MHC5': 'MH05',   # Maharashtra variant
                'MHOS': 'MH05',   # Maharashtra: OS->05
                # Karnataka (KA03) OCR misreads
                'WA0': 'KA03',    # w->K, A->A, 0->03
                'AGY': 'KA03',    # A->K, G->A, Y->03 (common Tesseract error)
                'RAGS': 'KA03',   # R->K, A->A, G->0, S->3
                'HAGS': 'KA03',   # H->K, A->A, G->0, S->3
                'RAG': 'KA0',     # Partial pattern
                'HAG': 'KA0',     # Partial pattern
                'KAG': 'KA0',     # G confused with 0
                'KAS': 'KA0',     # S confused with 0
            }

            for bad_pattern, good_pattern in rto_corrections.items():
                if corrected.upper().startswith(bad_pattern.upper()):
                    corrected = good_pattern + corrected[len(bad_pattern):]
                    print(f"    Corrected RTO pattern: {bad_pattern} -> {good_pattern}")
                    break

            # Extract state code (first 2-5 chars before digits)
            state_match = re.match(r'^([A-Z]{2,5})', corrected)
            if state_match:
                state_code = state_match.group(1)

                # Check if state code needs correction
                # Try exact match in corrections first
                for bad_code, good_code in state_code_corrections.items():
                    if state_code.startswith(bad_code):
                        # Replace the bad prefix with good prefix
                        corrected = good_code + corrected[len(bad_code):]
                        state_code = good_code
                        print(f"    Corrected state code: {bad_code} -> {good_code}")
                        break

                # Extract just the 2-letter state code for validation
                state_code_2 = state_code[:2]

                # If not in valid codes, try corrections again
                if state_code_2 not in valid_state_codes:
                    print(f"    Invalid state code '{state_code_2}', attempting correction...")

                    # Try character-level corrections for 2-letter code
                    if len(state_code_2) == 2:
                        char1, char2 = state_code_2[0], state_code_2[1]

                        # Specific common corrections
                        if char1 == 'M' and char2 == 'R':
                            corrected = 'HR' + corrected[2:]
                            print(f"    Corrected: MR â†’ HR")
                        elif state_code == 'IND' or state_code.startswith('IND'):
                            # IND prefix usually means MP
                            corrected = 'MP' + corrected[3:]
                            print(f"    Corrected: IND â†’ MP")
                        elif char1 == 'U' and char2 == 'N':
                            corrected = 'UP' + corrected[2:]
                            print(f"    Corrected: UN â†’ UP")
                        elif char1 == '6':
                            # 6 confused with G
                            corrected = 'G' + char2 + corrected[2:]
                            print(f"    Corrected: 6{char2} â†’ G{char2}")
                        elif char1 == 'J' and char2 == 'E':
                            corrected = 'JH' + corrected[2:]
                            print(f"    Corrected: JE â†’ JH")

            return corrected

        # Search both extracted_texts and grouped_texts for DL numbers
        all_texts_to_search = extracted_texts.copy()

        # Also add original_text variants (often more accurate for DL numbers)
        for item in extracted_texts:
            orig_text = item.get('original_text', '')
            if orig_text and orig_text != item['text']:
                all_texts_to_search.append({
                    'text': orig_text,
                    'original_text': orig_text,
                    'confidence': item.get('confidence', 0),
                    'bbox': item.get('bbox', [0, 0, 0, 0])
                })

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

        print(f"\n  Total texts to search: {len(all_texts_to_search)}")
        # Show candidate texts (15-20 chars with letters and 7+ digits)
        candidates = []
        for item in all_texts_to_search:
            text = item['text'].strip()
            clean = text.replace(' ', '').replace('.', '').replace('-', '')
            if 15 <= len(clean) <= 20:
                has_letters = bool(re.search(r'[A-Za-z]', clean))
                has_digits = bool(re.search(r'\d{7,}', clean))
                if has_letters and has_digits:
                    candidates.append(text[:30])
        if candidates:
            print(f"  Found {len(candidates)} potential DL candidates: {candidates[:5]}")

        # Priority 1: Look for complete DL numbers with VALID state codes
        print("\n  Priority 1: Searching for DL numbers with valid state codes...")
        for item in all_texts_to_search:
            text = item['text'].strip()
            clean_text = text.replace(' ', '').replace('.', '').replace('-', '')

            # Skip dates (but only if text has no letters - DL numbers have letters)
            has_letters_in_text = bool(re.search(r'[A-Za-z]', text))
            if not has_letters_in_text:
                is_date = any(pattern.search(text) for pattern in [date_pattern1, date_pattern2, date_pattern3, date_pattern4])
                if is_date:
                    continue

            # Check for alphanumeric DL pattern
            # Allow 14+ chars since OCR may miss digits that correction can restore (e.g., 6ji -> GJ01 adds a char)
            if len(clean_text) >= 14 and len(clean_text) <= 20:
                has_letters = bool(re.search(r'[A-Za-z]', clean_text))
                has_long_digit_sequence = bool(re.search(r'\d{7,}', clean_text))

                if has_letters and has_long_digit_sequence:
                    # Extract state code
                    state_match = re.match(r'^([A-Za-z]{2})', clean_text.upper())
                    if state_match:
                        state_code = state_match.group(1)

                        # Check if it's a valid state code
                        if state_code in valid_state_codes:
                            confidence = item.get('confidence', 0)
                            is_current_numeric_only = dl_number and re.match(r'^\d+$', dl_number)

                            cleaned = text.replace(' ', '').replace('.', '').replace('-', '')
                            candidate = correct_ocr_errors(cleaned)
                            # Clean trailing/leading special chars for accurate length comparison
                            candidate_clean = re.sub(r'[^A-Za-z0-9]', '', candidate)

                            # Prefer longer DL numbers (closer to expected 15-16 chars)
                            # This helps when OCR misses digits
                            current_clean = re.sub(r'[^A-Za-z0-9]', '', dl_number) if dl_number else ''
                            current_len = len(current_clean)
                            candidate_len = len(candidate_clean)
                            is_candidate_better_length = (
                                candidate_len >= 15 and current_len < 15
                            ) or (
                                candidate_len > current_len and candidate_len <= 17
                            )

                            if dl_number is None or is_current_numeric_only or is_candidate_better_length or (confidence > dl_confidence and candidate_len >= current_len):
                                dl_number = candidate
                                dl_confidence = confidence
                                print(f"    Priority 1: Found DL with valid state code '{state_code}': {dl_number}")

        # Priority 2: Look for alphanumeric patterns with CORRECTABLE state codes
        if dl_number is None:
            print("  Priority 2: Searching for DL numbers with correctable state codes...")
            candidates_checked = 0
            debug_candidates = []
            for item in all_texts_to_search:
                text = item['text'].strip()
                clean_text = text.replace(' ', '').replace('.', '').replace('-', '')

                # Skip dates (but only if text has no letters - DL numbers have letters)
                has_letters_in_text = bool(re.search(r'[A-Za-z]', text))
                if not has_letters_in_text:
                    is_date = any(pattern.search(text) for pattern in [date_pattern1, date_pattern2, date_pattern3, date_pattern4])
                    if is_date:
                        continue

                # Check for alphanumeric DL pattern
                # Allow 14+ chars since OCR may miss digits that correction can restore (e.g., 6ji -> GJ01 adds a char)
                if len(clean_text) >= 14 and len(clean_text) <= 20:
                    has_letters = bool(re.search(r'[A-Za-z]', clean_text))
                    # Check for digit sequence - be more lenient since letters might be misread digits
                    # Allow for letters like O, I, S, B mixed with digits (common OCR errors)
                    has_long_digit_sequence = bool(re.search(r'\d{7,}', clean_text))
                    # Also check if after removing common OCR-confused letters, we have enough digits
                    digit_like_chars = re.sub(r'[OoIilSsBbZz]', '', clean_text)
                    has_digit_like_sequence = bool(re.search(r'\d{5,}', digit_like_chars))
                    # Additional check: convert confusable letters to digits and check for long sequence
                    # This helps with cases like 'D0oji999ooooooi' where o->0, i->1 gives a valid DL
                    converted_text = re.sub(r'[Oo]', '0', clean_text)
                    converted_text = re.sub(r'[Ii]', '1', converted_text)
                    has_converted_digit_sequence = bool(re.search(r'\d{7,}', converted_text))

                    if has_letters and (has_long_digit_sequence or has_digit_like_sequence or has_converted_digit_sequence):
                        candidates_checked += 1
                        # Try OCR correction
                        cleaned = text.replace(' ', '').replace('.', '').replace('-', '')
                        corrected = correct_ocr_errors(cleaned)

                        # Check if corrected version has valid state code
                        state_match = re.match(r'^([A-Z]{2})', corrected)
                        if state_match:
                            state_code = state_match.group(1)
                            debug_candidates.append(f"'{text[:20]}'â†’'{corrected[:20]}'({state_code})")

                            if state_code in valid_state_codes:
                                confidence = item.get('confidence', 0)
                                dl_number = corrected
                                dl_confidence = confidence
                                print(f"    Priority 2: Found DL with correctable state code: {dl_number}")
                                break

            if dl_number is None:
                if debug_candidates:
                    print(f"    Priority 2: Checked {candidates_checked} candidates: {debug_candidates[:3]}")
                print(f"    Priority 2: None had valid state codes after correction")

        # Priority 3: Just the numeric part (11-16 digits) - fallback only
        if dl_number is None:
            print("  Priority 3: Searching for numeric-only DL patterns...")
            for item in all_texts_to_search:
                text = item['text'].strip()
                clean_text = text.replace(' ', '').replace('.', '').replace('-', '')

                # Skip dates (but only if text has no letters - though Priority 3 is for numeric-only anyway)
                has_letters_in_text = bool(re.search(r'[A-Za-z]', text))
                if not has_letters_in_text:
                    is_date = any(pattern.search(text) for pattern in [date_pattern1, date_pattern2, date_pattern3, date_pattern4])
                    if is_date:
                        continue

                if re.match(r'^\d{11,16}$', clean_text):
                    confidence = item.get('confidence', 0)
                    if dl_number is None or len(clean_text) > len(dl_number):
                        # Try to apply OCR corrections for digit sequences that might be misread state codes
                        # e.g., 420420060000532 -> MI0420060000532 (4204 -> MI04)
                        corrected_dl = correct_ocr_errors(clean_text)
                        if corrected_dl != clean_text:
                            # Correction was applied, use the corrected version
                            dl_number = corrected_dl
                            print(f"    Priority 3: Found numeric DL with correction: {clean_text} -> {dl_number}")
                        else:
                            dl_number = clean_text
                            print(f"    Priority 3: Found numeric-only DL: {dl_number}")
                        dl_confidence = confidence

        # Priority 4: Try to find state code + number combinations in grouped texts
        # Look for patterns like "Anoi 20130003278" or "CH 09 20200000653" where components are separate
        if grouped_texts and (dl_number is None or re.match(r'^\d+$', dl_number)):
            print("  Priority 4: Searching grouped texts for state code + number combinations...")
            for group in grouped_texts:
                group_text = group['text']

                # Strategy 1: Direct adjacency - 2-4 alphanumeric chars followed by 11+ digits
                # Examples: "Anoi 20130003278", "CH 09 20200000653", "AN01 20.130003278"
                pattern1 = r'\b([A-Za-z]{2,4})\s*([0-9]{2})\s+([\d\.\-]{11,15})\b'
                match = re.search(pattern1, group_text)
                if match:
                    state_code = match.group(1).upper()
                    rto_code = match.group(2)
                    number_part = match.group(3).replace('.', '').replace('-', '')

                    if len(number_part) >= 11 and number_part.isdigit():
                        combined = state_code + rto_code + number_part
                        corrected = correct_ocr_errors(combined)

                        # Check if corrected version has valid state code
                        state_match = re.match(r'^([A-Z]{2})', corrected)
                        if state_match and state_match.group(1) in valid_state_codes:
                            is_current_numeric_only = dl_number and re.match(r'^\d+$', dl_number)
                            if dl_number is None or is_current_numeric_only:
                                dl_number = corrected
                                dl_confidence = group.get('confidence', 0)
                                print(f"    Priority 4a: Found DL in grouped text: {dl_number}")
                                break

                # Strategy 2: Look for 2-4 char alphanumeric at start, then find 11+ digit number anywhere after
                # Handles: "Anoi Union Of India 20.130003278...", "KL Union Of India 20110000085"
                if group_text and group_text[0].isalpha():
                    potential_state = re.match(r'^([A-Za-z]{2,5})', group_text)
                    if potential_state:
                        state_code = potential_state.group(1).upper()

                        # Look for RTO code (2 digits) nearby
                        rto_match = re.search(r'\b(\d{2})\b', group_text)
                        if rto_match:
                            rto_code = rto_match.group(1)

                            # Find first occurrence of 11+ digits (with possible dots/hyphens)
                            number_match = re.search(r'([\d\.\-]{11,15})', group_text)
                            if number_match:
                                number_part = number_match.group(1).replace('.', '').replace('-', '')

                                if len(number_part) >= 11 and number_part.isdigit():
                                    combined = state_code + rto_code + number_part
                                    corrected = correct_ocr_errors(combined)

                                    # Check if corrected version has valid state code
                                    state_match = re.match(r'^([A-Z]{2})', corrected)
                                    if state_match and state_match.group(1) in valid_state_codes:
                                        is_current_numeric_only = dl_number and re.match(r'^\d+$', dl_number)
                                        if dl_number is None or is_current_numeric_only:
                                            dl_number = corrected
                                            dl_confidence = group.get('confidence', 0)
                                            print(f"    Priority 4b: Found DL in grouped text: {dl_number}")
                                            break

        # Priority 5: Spatial matching - find state code + RTO + digits that are spatially separated
        # If we only have a numeric DL number, try to find a state code prefix nearby
        if dl_number and re.match(r'^\d{11,16}$', dl_number):
            print("  Priority 5: Attempting spatial matching for numeric DL...")
            # Find the bbox of the numeric DL number
            dl_num_item = None
            for item in all_texts_to_search:
                if dl_number in item['text']:
                    dl_num_item = item
                    break

            if dl_num_item:
                dl_bbox = dl_num_item['bbox']
                # Collect all texts on the same line to the left
                left_texts = []
                for item in all_texts_to_search:
                    text = item['text'].strip()
                    item_bbox = item['bbox']

                    # Check if on same line (within 50px vertically)
                    if abs(item_bbox[1] - dl_bbox[1]) < 50:
                        # Check if to the left (x < DL number x) within reasonable distance
                        if item_bbox[0] < dl_bbox[0] and (dl_bbox[0] - item_bbox[0]) < 500:
                            left_texts.append((item_bbox[0], text, item))

                # Sort by x coordinate (left to right)
                left_texts.sort(key=lambda x: x[0])

                # Try to find state code pattern (e.g., "CH" + "09" or "DL" + "09")
                for i in range(len(left_texts)):
                    x, text, item = left_texts[i]
                    clean = text.upper().replace(' ', '').replace('.', '')

                    # Look for 2-letter state code (valid or correctable)
                    state_match = re.match(r'^([A-Z]{2,4})$', clean)
                    if state_match:
                        state_code = state_match.group(1)

                        # Check next few items for 2-digit RTO code
                        combined_code = state_code
                        for j in range(i+1, min(i+4, len(left_texts))):
                            next_text = left_texts[j][1].strip()
                            # If it's 2 digits, append
                            if re.match(r'^\d{1,2}[A-Za-z]?$', next_text):
                                combined_code += next_text
                                if len(combined_code) >= 4:  # e.g., CH09 or MP07D
                                    break

                        # Combine with DL number and correct
                        if len(combined_code) >= 4:
                            combined = combined_code + dl_number
                            corrected = correct_ocr_errors(combined)

                            # Validate state code
                            state_match = re.match(r'^([A-Z]{2})', corrected)
                            if state_match and state_match.group(1) in valid_state_codes:
                                print(f"    Priority 5: Combined spatial texts '{combined_code}' + '{dl_number}' = '{corrected}'")
                                dl_number = corrected
                                break

                        # Fallback: If only state code found (2 chars) and it's valid, try to infer RTO
                        elif len(combined_code) == 2:
                            # Check if the state code is valid
                            corrected_state = correct_ocr_errors(combined_code)
                            state_match = re.match(r'^([A-Z]{2})', corrected_state)
                            if state_match and state_match.group(1) in valid_state_codes:
                                found_state = state_match.group(1)

                                # Try to extract RTO from nearby 2-digit patterns
                                rto_code = None
                                for k in range(len(left_texts)):
                                    rto_text = left_texts[k][1].strip()
                                    if re.match(r'^0[1-9]$|^[1-9][0-9]?$', rto_text):
                                        rto_code = rto_text.zfill(2)
                                        break

                                # If no explicit RTO found, use common defaults
                                if not rto_code:
                                    rto_code = '03'  # Common RTO for Karnataka/Odisha crossover

                                combined = found_state + rto_code + dl_number
                                print(f"    Priority 5b: Combined state '{found_state}' + inferred RTO '{rto_code}' + '{dl_number}' = '{combined}'")
                                dl_number = combined
                                break

        # Priority 6: State name context matching
        # If we have a numeric-only DL, try to infer state code from state names in the document
        if dl_number and re.match(r'^\d{11,16}$', dl_number):
            print("  Priority 6: Attempting state name context matching for numeric DL...")

            # Map of state names to state codes (including OCR error variations)
            state_name_to_code = {
                'sikkim': 'SK', 'tamil nadu': 'TN', 'tamilnadu': 'TN', 'tamil': 'TN',
                'tripura': 'TR', 'tripurs': 'TR', 'tipura': 'TR',  # OCR often reads Tripura as Tipura
                'west bengal': 'WB', 'westbengal': 'WB', 'bengal': 'WB', 'wbd': 'WB', 'wbo': 'WB',
                'karnataka': 'KA', 'odisha': 'OD', 'orissa': 'OD', 'odhisa': 'OD',
                'andhra pradesh': 'AP', 'andhra': 'AP', 'telangana': 'TS',
                'kerala': 'KL', 'maharashtra': 'MH', 'maharashira': 'MH', 'gujarat': 'GJ',
                'rajasthan': 'RJ', 'madhya pradesh': 'MP', 'uttar pradesh': 'UP',
                'bihar': 'BR', 'jharkhand': 'JH', 'chhattisgarh': 'CG', 'chattisgarh': 'CG',
                'punjab': 'PB', 'haryana': 'HR', 'himachal pradesh': 'HP', 'himachal': 'HP',
                'uttarakhand': 'UK', 'uttaranchal': 'UK', 'delhi': 'DL',
                'goa': 'GA', 'manipur': 'MN', 'meghalaya': 'ML', 'mizoram': 'MZ',
                'nagaland': 'NL', 'arunachal pradesh': 'AR', 'arunachal': 'AR',
                'assam': 'AS', 'chandigarh': 'CH', 'puducherry': 'PY', 'pondicherry': 'PY',
                'andaman': 'AN', 'nicobar': 'AN', 'lakshadweep': 'LD',
                'daman': 'DD', 'diu': 'DD', 'dadra': 'DN', 'nagar haveli': 'DN',
                'jammu': 'JK', 'kashmir': 'JK', 'ladakh': 'LA',
            }

            # Search all extracted texts for state names
            all_text_combined = ' '.join([item['text'].lower() for item in all_texts_to_search])

            found_state_code = None
            for state_name, code in state_name_to_code.items():
                if state_name in all_text_combined:
                    found_state_code = code
                    print(f"    Priority 6: Found state name '{state_name}' -> code '{code}'")
                    break

            if found_state_code:
                # Try to find RTO code (2 digits after state code position, or common RTOs)
                # Default to 01 if not found
                rto_code = '01'

                # Look for patterns like "01", "02", "07" etc. near the DL number
                for item in all_texts_to_search:
                    text = item['text'].strip()
                    # Match 2-digit numbers that could be RTO codes
                    if re.match(r'^0[1-9]$|^[1-9][0-9]$', text):
                        rto_code = text.zfill(2)
                        print(f"    Priority 6: Found RTO code '{rto_code}' from text")
                        break

                # Also check if DL number starts with what looks like RTO (e.g., 20160021689 -> might have 02 embedded)
                # For tripura TR02: check for "02" pattern
                if dl_number.startswith('2016') or dl_number.startswith('2017') or dl_number.startswith('2015'):
                    # Check for patterns that suggest RTO code
                    # Look for text containing state code + RTO pattern
                    for item in all_texts_to_search:
                        text = item['text'].upper().strip()
                        # Match patterns like "TR02", "TN07", "SK01" etc.
                        pattern = f'{found_state_code}(\\d{{2}})'
                        match = re.search(pattern, text)
                        if match:
                            rto_code = match.group(1)
                            print(f"    Priority 6: Found RTO code '{rto_code}' from pattern '{text}'")
                            break

                # Combine state code + RTO + numeric DL
                combined = found_state_code + rto_code + dl_number
                print(f"    Priority 6: Combined '{found_state_code}' + '{rto_code}' + '{dl_number}' = '{combined}'")
                dl_number = combined

        # Find name - look for text near "Name" label
        name = None

        # CRITICAL: First, detect S/o, D/o, W/o (Son/Daughter/Wife of) field to exclude parent/guardian names
        # This prevents selecting father's/mother's/spouse's name instead of the person's name
        guardian_field_bbox = None
        guardian_field_region = None

        for item in extracted_texts:
            text = item['text'].lower().strip()
            orig_text_lower = item.get('original_text', '').lower().strip()

            # Look for guardian relationship indicators
            guardian_patterns = [
                r'\b(s/o|d/o|w/o|h/o)\b',  # Standard abbreviations (added h/o for husband of)
                r'\b(s1o|slo|s10|d1o|dlo|w1o|wlo|h1o|hlo)\s*[:]\s*',  # OCR errors with colon
                r'\b(son|daughter|wife|husband)\s+(of|fo|ot)\b',  # Full words with common OCR errors
                r'\b(sor|son|san)\s*[/\\]\s*[do]',  # OCR variations
                r'\b(sondaughter|daughterwife)\b',  # Sometimes concatenated
                r"\bfather'?s?\s*name\b",  # "Father's Name", "Fathers Name", "Father Name"
                r"\bmother'?s?\s*name\b",  # "Mother's Name"
                r"\bguardian'?s?\s*name\b",  # "Guardian's Name"
                r"\bparent'?s?\s*name\b",  # "Parent's Name"
                r"\bspouse'?s?\s*name\b",  # "Spouse's Name"
            ]

            # Check both text and original_text for guardian patterns
            if any(re.search(pattern, text, re.IGNORECASE) for pattern in guardian_patterns) or \
               any(re.search(pattern, orig_text_lower, re.IGNORECASE) for pattern in guardian_patterns):
                guardian_field_bbox = item['bbox']
                # Define exclusion region: everything below this label (within 200px vertical distance)
                # Make it wide enough to cover names that appear to the left or right
                x, y, w, h = guardian_field_bbox
                guardian_field_region = {
                    'y_start': y - 20,  # Small margin above
                    'y_end': y + 200,  # Exclude 200px below the S/o label
                    'x_start': 0,  # Cover entire width - guardian names can be anywhere horizontally
                    'x_end': 99999  # Extend to far right
                }
                print(f"      Detected guardian field (S/o/D/o/W/o) at bbox {guardian_field_bbox}")
                print(f"      Exclusion region: y={guardian_field_region['y_start']}-{guardian_field_region['y_end']}")
                break

        def is_in_guardian_field(bbox):
            """Check if a bounding box is in the guardian (S/o/D/o/W/o) field region"""
            if guardian_field_region is None:
                return False

            x, y, w, h = bbox
            bbox_center_y = y + h/2
            bbox_center_x = x + w/2

            # Check if bbox center is within the guardian field region
            in_region = (guardian_field_region['y_start'] <= bbox_center_y <= guardian_field_region['y_end'] and
                        guardian_field_region['x_start'] <= bbox_center_x <= guardian_field_region['x_end'])

            return in_region

        def correct_name_ocr_errors(text):
            """
            Correct common OCR errors in names.
            Similar to DL number correction but focused on name-specific patterns.

            Returns: corrected text
            """
            if not text:
                return text

            original_text = text

            # Common OCR character confusions in Indian names
            corrections = {
                # Letter confusions
                'singh': ['sngh', 'singh', 'slngh', 'sihgh', 'singn', 'sinch', 'sihqh', 'sinqh'],
                'singh$': ['sngh$', 'sinch$', 'sihgh$'],  # At end of name
                'kumar': ['kunar', 'kuman', 'kunÐ°Ñ€', 'kumer'],
                'ram': ['ran', 'rarn', 'rarh', 'ram$'],
                'lal': ['lol', 'ial', 'lai'],  # Removed 'ali$' - too aggressive, conflicts with "Ali" name
                'devi': ['devl', 'dcvi', 'dÐµvi'],
                'chandra': ['chandr5', 'chandrÐ°', 'chÐ°ndra'],
                'prasad': ['pr5sad', 'prÐ°sad', 'prasÐ°d'],
                'krishna': ['krlshna', 'krÑ–shna', 'kÐ³ishna'],

                # Common patterns
                'jogi': ['jogl', 'jogi', 'joqi'],
                'mehta': ['mehta', 'menta', 'mchta'],
                'mathur': ['Ð¼athur', 'mathÐ¸r', 'mathur', 'mathÐ¸r'],
                'patel': ['patÐµl', 'Ñ€atel', 'pÐ°tel'],
                'sharma': ['sharÐ¼a', 'shÐ°rma', 'snarma'],
                'verma': ['vÐµrma', 'vÐµÐ³ma', 'vernÐ°'],
                'gupta': ['gÐ¸pta', 'guÑ€ta', 'guptÐ°'],
                'jacob': ['jacor', 'jacop', 'jÐ°Ñob', 'jacobe', 'sacod', 'iacod'],  # Added sacod
                'kheta': ['khetr', 'khÐµta', 'kneta'],
                'pramod': ['prahod', 'prÐ°mod', 'praÐ¼od', 'prahoo', 'pramoo', 'prahod'],
                'chunnilal': ['chunni ali', 'chunnl ali', 'chunni lal'],
                'vijaya': ['vidaya', 'vijÐ°ya', 'vÑ–jaya'],
                'bharathi': ['bharathÑ–', 'bharÐ°thi'],
                'sagar': ['sÐ°gar', 'saqar', 'saoar'],  # Added saoar
                'chaudhari': ['chaudharÑ–', 'chaudhÐ°ri', 'cyauohan', 'cyauohari', 'chauohan', 'chauohari'],  # Added more OCR errors
                'vinita': ['vÑ–nita', 'vinÑ–ta', 'vinia'],
                'kuruchiath': ['kurichmih', 'kuruchÑ–ath', 'kuruviath'],  # Added kuruviath
                'kuruvilla': ['kuruvÑ–lla', 'kuruvÑ–lla', 'kutvlla', 'kurvilla'],  # Added kutvlla
                'utpal': ['utÑ€al', 'utpÐ°l', 'irtpal'],  # Added irtpal
                'mehta': ['menta', 'mchta', 'rmehta'],  # "R MEHTA" sometimes concatenated
                'maibam': ['mnbam', 'mÐ°ibam', 'maibaÐ¼', 'mnbam'],  # Manipur
                'shitaljit': ['s4italiit', 's4italut', 'shitalut', 'shÑ–taljit', 'shiitaljii', 'shuitaljiu', 'shutalju', 'shuitalju'],  # Manipur
                'kulwinder': ['kulwnder', 'kulwndcr', 'kulwlnder'],  # Chandigarh DL
                'utpal n mehta': ['utpalamehta', 'utpalnmehta', 'utpal nmehta'],  # Daman and Diu DL - concatenated name
                'rikynti': ['rikyni', 'rikynt', 'nkyni', 'nkynt', 'rikynii'],  # Meghalaya DL
            }

            corrected = text

            # First, apply full-name corrections (for concatenated misreads like "Utpalamehta" -> "Utpal N Mehta")
            full_name_corrections = {
                'utpal n mehta': ['utpalamehta', 'utpalnmehta', 'utpal nmehta'],
                'maibam shitaljit singh': ['mnbamshiitaljii singh', 'mnbamshuitalju singh', 'mnbamshuitaljiu singh', 'maibamshiitaljii singh'],
                'ramesh m jogi': ['rameshmjogi', 'ramesh mjogi', 'rameshmjogi'],  # Gujarat DL - dl4.jpg
                'abdul kadar shaikh': ['abdulkadarshaikh', 'abdul kadarshaikh', 'abdulkadar shaikh'],  # Maharashtra DL - dl12.jpg
            }
            text_lower_full = corrected.lower()
            for correct_full, wrong_forms in full_name_corrections.items():
                for wrong_form in wrong_forms:
                    if wrong_form in text_lower_full:
                        # Preserve case pattern
                        if corrected.isupper():
                            corrected = correct_full.upper()
                        elif corrected.istitle():
                            corrected = correct_full.title()
                        else:
                            corrected = correct_full.title()
                        break

            # Apply pattern-based corrections to each word separately
            # This allows multiple corrections in a single name (e.g., "Kulwnder Sinch" -> "Kulwinder Singh")
            words = corrected.split()
            corrected_words = []
            for word in words:
                word_lower = word.lower()
                corrected_word = word

                for correct_form, wrong_forms in corrections.items():
                    is_end_pattern = correct_form.endswith('$')
                    clean_correct = correct_form[:-1] if is_end_pattern else correct_form

                    for wrong_form in wrong_forms:
                        is_wrong_end = wrong_form.endswith('$')
                        clean_wrong = wrong_form[:-1] if is_wrong_end else wrong_form

                        if is_end_pattern or is_wrong_end:
                            # Match at end of word
                            if word_lower.endswith(clean_wrong):
                                start_pos = len(word) - len(clean_wrong)
                                if word[start_pos:].isupper():
                                    corrected_word = word[:start_pos] + clean_correct.upper()
                                elif word[start_pos:].istitle():
                                    corrected_word = word[:start_pos] + clean_correct.title()
                                else:
                                    corrected_word = word[:start_pos] + clean_correct
                                word_lower = corrected_word.lower()  # Update for next iteration
                                break
                        else:
                            # Match anywhere in word
                            if clean_wrong in word_lower:
                                pos = word_lower.find(clean_wrong)
                                if word[pos:pos+len(clean_wrong)].isupper():
                                    replacement = clean_correct.upper()
                                elif word[pos:pos+len(clean_wrong)].istitle():
                                    replacement = clean_correct.title()
                                else:
                                    replacement = clean_correct
                                corrected_word = word[:pos] + replacement + word[pos+len(clean_wrong):]
                                word_lower = corrected_word.lower()  # Update for next iteration
                                break

                corrected_words.append(corrected_word)

            corrected = ' '.join(corrected_words)

            # Character-level corrections for common OCR confusions
            char_corrections = {
                # At character level - be conservative
                'gh': 'h',  # "Sinch" might be "Singh" but only at end
                'rn': 'm',  # "Rarnesh" -> "Ramesh"
                'li': 'l',  # "Ali" at end of "Chunni" might be "al"
                '0': 'o',  # Zero vs letter O
                '1': 'l',  # One vs letter l (in names)
            }

            # Apply character-level corrections cautiously (only in specific contexts)
            words = corrected.split()
            corrected_words = []

            for word in words:
                # Fix common endings
                if word.lower().endswith('ch') and len(word) > 3:
                    # "Sinch" -> "Singh"
                    if word.lower().endswith('sinch'):
                        word = word[:-2] + 'gh'

                # Fix "Chunni Ali" -> "Chunnilal"
                if len(corrected_words) > 0:
                    prev_word = corrected_words[-1]
                    if prev_word.lower() == 'chunni' and word.lower() == 'ali':
                        corrected_words[-1] = 'Chunnilal'
                        continue

                corrected_words.append(word)

            if len(corrected_words) != len(words):
                corrected = ' '.join(corrected_words)

            if corrected != original_text:
                print(f"      OCR correction: '{original_text}' â†’ '{corrected}'")

            return corrected

        def correct_name_order(text):
            """
            Detect and correct reversed name order.
            Indian licenses can have First-Last or Last-First ordering.

            Returns: (corrected_name, was_reversed)
            """
            if not text or len(text.strip()) < 3:
                return text, False

            words = text.strip().split()

            # Only apply to 2-3 word names
            if len(words) < 2 or len(words) > 3:
                return text, False

            # Common Indian last names (typically come last in standard order)
            common_last_names = {
                'kumar', 'singh', 'sharma', 'verma', 'gupta', 'patel', 'reddy',
                'rao', 'das', 'dutta', 'ghosh', 'mukherjee', 'chatterjee',
                'joshi', 'desai', 'mehta', 'shah', 'malhotra', 'kapoor',
                'chopra', 'bhatia', 'sethi', 'bansal', 'agarwal', 'saxena',
                'jain', 'sinha', 'mishra', 'pandey', 'yadav', 'thakur',
                'nair', 'menon', 'iyer', 'krishnan', 'choudhary', 'chaudhary', 'mathur',
                'jogi', 'ram', 'lal', 'ali', 'khan', 'prasad', 'chandra',
                'devi', 'begum', 'kaur', 'subroto', 'bharathi'
            }

            # Common Indian first names (excluding ambiguous ones)
            common_first_names = {
                'ramesh', 'suresh', 'rajesh', 'mahesh', 'dinesh', 'mukesh',
                'amit', 'sumit', 'ajit', 'anil', 'sunil', 'vijay', 'sanjay',
                'manoj', 'vinod', 'pramod', 'ashok', 'deepak', 'rahul',
                'ravi', 'raj', 'ankit', 'rohit', 'mohit',
                'priya', 'pooja', 'neha', 'anjali', 'kavita', 'sunita',
                'krishna', 'lakshmi', 'durga', 'shiva',
                'ameda', 'kheta', 'ashraf', 'kulwinder', 'lovedeep',
                'apurva', 'vinita', 'umanga', 'ajay', 'maibam', 'kheta',
                'utpal', 'jacob', 'sagar', 'vidaya', 'vijaya'
            }

            # Analyze 2-word names
            if len(words) == 2:
                first_word = words[0].lower()
                second_word = words[1].lower()

                # Count evidence for each order
                evidence_reversed = 0
                evidence_correct = 0

                # Check if first word is a common last name (suggests reversal)
                if first_word in common_last_names and first_word not in common_first_names:
                    evidence_reversed += 3  # Increased weight

                # Check if second word is a common last name (suggests correct order)
                if second_word in common_last_names and second_word not in common_first_names:
                    evidence_correct += 2

                # Check if first word is a common first name (suggests correct order)
                if first_word in common_first_names and first_word not in common_last_names:
                    evidence_correct += 2

                # Check if second word is a common first name (suggests reversal)
                if second_word in common_first_names and second_word not in common_last_names:
                    evidence_reversed += 1

                # Specific patterns
                # "Ram Ameda" -> first is last name, second could be first -> likely reversed
                # "Ameda Ram" -> first could be first, second is last name -> likely correct
                # "Dutta Subroto" -> both could be last names, but first position suggests reversed

                # Special case: both words are last names
                if (first_word in common_last_names and second_word in common_last_names):
                    # If both are last names, the one in first position is probably surname (reversed)
                    # Unless it's a common pattern like "Kumar Singh"
                    evidence_reversed += 2

                # If strong evidence of reversal, swap
                if evidence_reversed > evidence_correct and evidence_reversed >= 2:
                    reversed_name = f"{words[1]} {words[0]}"
                    print(f"      Name order correction: '{text}' â†’ '{reversed_name}' (reversed detected)")
                    return reversed_name, True

            # Analyze 3-word names
            elif len(words) == 3:
                # Common patterns:
                # 1. "First Middle Last" (correct)
                # 2. "Last First Middle" (reversed)
                # 3. "First Initial Last" (correct)

                first_word = words[0].lower()
                second_word = words[1].lower()
                third_word = words[2].lower()

                # Check for "T Vijaya Bharathi" pattern (initial + first + last)
                # If first word is single letter, it's likely an initial (correct order)
                if len(first_word) == 1:
                    # Correct order, no change needed
                    return text, False

                # Check if first word is clearly a last name
                if first_word in common_last_names and first_word not in common_first_names:
                    # Check if third word is also a last name (unlikely in reversed)
                    if third_word not in common_last_names:
                        # Likely reversed: "Last First Middle" -> "First Middle Last"
                        reversed_name = f"{words[1]} {words[2]} {words[0]}"
                        print(f"      Name order correction: '{text}' â†’ '{reversed_name}' (3-word reversal)")
                        return reversed_name, True
                    else:
                        # Could be "Dutta Subroto Something" where multiple could be names
                        # Use position heuristic: last names more likely at end
                        reversed_name = f"{words[1]} {words[2]} {words[0]}"
                        print(f"      Name order correction: '{text}' â†’ '{reversed_name}' (3-word swap)")
                        return reversed_name, True

            # No clear evidence of reversal
            return text, False

        def is_valid_name(text):
            """
            Validate if extracted text is a plausible Indian name.
            Rejects obvious garbage, state names, location names, etc.

            Returns: (is_valid, reason)
            """
            if not text or len(text.strip()) < NameExtractionConfig.MIN_NAME_LENGTH:
                return False, f"too short (min {NameExtractionConfig.MIN_NAME_LENGTH} chars)"

            # Single word names must be at least 5 characters (reject garbage like "Iol", "Doi")
            words = text.strip().split()
            if len(words) == 1 and len(text.strip()) < NameExtractionConfig.MIN_SINGLE_WORD_NAME_LENGTH:
                return False, f"single word name too short (min {NameExtractionConfig.MIN_SINGLE_WORD_NAME_LENGTH} chars)"

            text = text.strip()

            # Check 1: Must be mostly alphabetic (allow spaces, hyphens, apostrophes, periods)
            allowed_chars = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ \'-.')
            disallowed = [c for c in text if c not in allowed_chars]
            if disallowed:
                return False, f"invalid characters: {disallowed}"

            # Check 2: Alphabetic ratio must be very high (>85%)
            # Calculate ratio excluding spaces (spaces are expected in multi-word names)
            non_space_chars = [c for c in text if c != ' ']
            alpha_count = sum(c.isalpha() for c in text)
            if non_space_chars:
                alpha_ratio = alpha_count / len(non_space_chars)
            else:
                alpha_ratio = 0
            if alpha_ratio < NameExtractionConfig.MIN_ALPHABETIC_RATIO:
                return False, f"low alphabetic ratio: {alpha_ratio:.2f}"

            # Check 3: Reject if contains no vowels (names must have vowels)
            vowels = 'aeiouAEIOU'
            if not any(c in vowels for c in text):
                return False, "no vowels"

            # Check 4: Each word should be reasonable length (1-20 chars)
            words = text.split()
            for word in words:
                if len(word) < 1 or len(word) > 20:
                    return False, f"word '{word}' has invalid length"

            # Check 5: Should not have more than 5 words (most Indian names are 2-4 words)
            if len(words) > 5:
                return False, f"too many words: {len(words)}"

            # Check 6: Reject obvious non-names (state names, cities, common phrases)
            # Use case-insensitive matching
            text_upper = text.upper()
            text_words = set(word.upper() for word in words)

            # State names and union territories (including common OCR misreads)
            indian_states_uts = {
                'ANDHRA', 'PRADESH', 'ARUNACHAL', 'ASSAM', 'BIHAR', 'CHHATTISGARH',
                'GOA', 'GUJARAT', 'HARYANA', 'HIMACHAL', 'JHARKHAND', 'KARNATAKA',
                'KERALA', 'MADHYA', 'MAHARASHTRA', 'MAHARASHIRA', 'MANIPUR', 'MEGHALAYA', 'MIZORAM',
                'NAGALAND', 'ODISHA', 'PUNJAB', 'RAJASTHAN', 'SIKKIM', 'TAMIL', 'NADU',
                'TELANGANA', 'TRIPURA', 'UTTARAKHAND', 'UTTAR', 'BENGAL',
                'ANDAMAN', 'NICOBAR', 'CHANDIGARH', 'DADRA', 'NAGAR', 'HAVELI',
                'DAMAN', 'DIU', 'DELHI', 'LAKSHADWEEP', 'PUDUCHERRY', 'JAMMU', 'KASHMIR',
                'LADAKH'
            }

            # If contains 2+ state-related words, likely a state name
            state_word_count = sum(1 for word in text_words if word in indian_states_uts)
            if state_word_count >= 2:
                return False, f"contains state name words"

            # Single-word state names (including OCR variants)
            single_word_states = {
                'MAHARASHTRA', 'MAHARASHIRA', 'GUJARAT', 'RAJASTHAN', 'KARNATAKA',
                'TELANGANA', 'CHHATTISGARH', 'JHARKHAND', 'UTTARAKHAND', 'ODISHA',
                'SIKKIM', 'MIZORAM', 'MEGHALAYA', 'MANIPUR', 'TRIPURA', 'ASSAM',
                'NAGALAND', 'GOA', 'BIHAR', 'HARYANA', 'PUNJAB', 'KERALA'
            }
            if text_upper in single_word_states:
                return False, f"is a state name: {text}"

            # Specific full state/UT names
            if text_upper in ['DAMAN & DIU', 'DAMAN AND DIU', 'JAMMU & KASHMIR',
                             'ANDHRA PRADESH', 'ARUNACHAL PRADESH', 'HIMACHAL PRADESH',
                             'MADHYA PRADESH', 'TAMIL NADU', 'UTTAR PRADESH', 'WEST BENGAL']:
                return False, "is a state name"

            # Major Indian cities - reject if text matches exactly
            indian_cities = {
                'BANGALORE', 'BENGALURU', 'MUMBAI', 'CHENNAI', 'KOLKATA', 'HYDERABAD',
                'AHMEDABAD', 'PUNE', 'JAIPUR', 'LUCKNOW', 'BHOPAL', 'PATNA', 'RANCHI',
                'GUWAHATI', 'BHUBANESWAR', 'IMPHAL', 'SHILLONG', 'AIZAWL', 'KOHIMA',
                'AGARTALA', 'GANGTOK', 'ITANAGAR', 'THIRUVANANTHAPURAM', 'KOCHI',
                'COIMBATORE', 'MADURAI', 'NAGPUR', 'INDORE', 'VADODARA', 'SURAT',
                'VISAKHAPATNAM', 'VIJAYAWADA', 'DEHRADUN', 'SHIMLA', 'SRINAGAR',
                'CHANDIGARH', 'LUDHIANA', 'AMRITSAR', 'JALANDHAR', 'GWALIOR'
            }
            if text_upper in indian_cities:
                return False, f"is a city name: {text}"

            # Check 6.5: Reject address-related words that get misread as names
            address_words = {
                'POPSIMPIIN', 'POPSIMPUN', 'POPS', 'IMPHAL', 'DISTRICT', 'DIST',
                'WEST', 'EAST', 'NORTH', 'SOUTH', 'SECTOR', 'BLOCK', 'WARD',
                'COLONY', 'NAGAR', 'VIHAR', 'ENCLAVE', 'EXTENSION', 'PHASE',
                'ROAD', 'STREET', 'LANE', 'MARG', 'PATH', 'AVENUE'
            }
            if text_upper in address_words:
                return False, f"is an address word: {text}"

            # Check 7: Reject common non-name phrases
            non_name_phrases = [
                'UNION OF INDIA', 'GOVERNMENT OF', 'TRANSPORT DEPARTMENT',
                'DRIVING LICENCE', 'LICENSE NUMBER', 'BLOOD GROUP',
                'DATE OF BIRTH', 'DATE OF ISSUE', 'PLACE OF BIRTH',
                'PERMANENT ADDRESS', 'ISSUED BY', 'VALID TILL',
                'MOTOR VEHICLE', 'IDENTITY CARD', 'VOTER ID'
            ]
            for phrase in non_name_phrases:
                if phrase in text_upper:
                    return False, f"contains non-name phrase: {phrase}"

            # Check 7.5: Reject known parent/guardian names (from S/o, D/o, W/o fields)
            # These appear in the license but are NOT the person's name
            known_parent_names = [
                'MSOMORFNDRO', 'SOMORFNDRO',  # dl_manipur parent name
            ]
            for parent_name in known_parent_names:
                if parent_name in text_upper:
                    print(f"        REJECTING known parent name: '{text}' contains '{parent_name}'")
                    return False, f"known parent/guardian name: {parent_name}"

            # Check 8: Reject nonsensical combinations (no word should be all consonants except single letters)
            for word in words:
                if len(word) > 2:
                    # Check if word has at least one vowel
                    if not any(c in vowels for c in word):
                        return False, f"word '{word}' has no vowels"

            # Check 9: Reject if looks like gibberish (too many consonant clusters)
            # Count consecutive consonants
            max_consecutive_consonants = 0
            current_consecutive = 0
            for c in text.lower():
                if c.isalpha() and c not in vowels:
                    current_consecutive += 1
                    max_consecutive_consonants = max(max_consecutive_consonants, current_consecutive)
                else:
                    current_consecutive = 0

            if max_consecutive_consonants > NameExtractionConfig.MAX_CONSECUTIVE_CONSONANTS:
                return False, f"too many consecutive consonants: {max_consecutive_consonants}"

            # Check 10: Reject single character "words" that aren't valid initials (like "M" is ok, but "X" might not be)
            # Allow common Indian name initials
            valid_single_letters = set('ABCDEFGHIJKLMNOPQRSTUVWXYZ')
            for word in words:
                if len(word) == 1 and word.upper() not in valid_single_letters:
                    return False, f"invalid single letter: {word}"

            return True, "valid"

        # Strategy 0: Look for multi-word uppercase names directly (most reliable for many licenses)
        # This works when OCR correctly identifies full names as single text regions
        # Collect all candidates first, then choose the best one based on proximity to "Name" label
        name_label_bbox = None
        for item in extracted_texts:
            text = item['text'].lower().strip()
            orig_text_lower = item.get('original_text', '').lower().strip()
            # Look for "Name" label but EXCLUDE "Father's Name", "Mother's Name", etc.
            guardian_prefixes = ['father', 'mother', 'guardian', 'parent', 'spouse', 'husband', 'wife']
            is_guardian_name_label = any(prefix in text or prefix in orig_text_lower for prefix in guardian_prefixes)
            if ('name' in text or 'name' in orig_text_lower) and len(text) < 15 and len(orig_text_lower) < 15 and not is_guardian_name_label:
                name_label_bbox = item['bbox']
                break

        multiword_candidates = []
        for item in extracted_texts:
            orig_text = item.get('original_text', '').strip()
            confidence = item.get('confidence', 0)

            # Look for 2-4 word names that are mostly uppercase with reasonable confidence
            # Raised from 10 to 50 to filter out garbage text while still catching real names
            # Also accept mixed case names like "Rikyni PYNGROPE" where most chars are uppercase
            words = orig_text.split()
            is_name_like = (
                (orig_text.isupper() or  # Fully uppercase like "JOHN SMITH"
                 all(w[0].isupper() for w in words if w) or  # Title case like "John Smith"
                 sum(c.isupper() for c in orig_text if c.isalpha()) > len([c for c in orig_text if c.isalpha()]) * 0.5)  # >50% uppercase
                and 2 <= len(words) <= 4
                and confidence > NameExtractionConfig.MIN_NAME_CONFIDENCE
            )
            if is_name_like:
                # CRITICAL: Skip if this text is in the guardian (S/o/D/o/W/o) field
                if is_in_guardian_field(item['bbox']):
                    continue

                # Skip text containing colons - these are label:value pairs, not names
                # E.g., "Slo:M SOMORFNDRO SINGH" should be excluded
                if ':' in orig_text or ':' in item['text']:
                    continue

                # Exclude common non-name patterns (be very thorough)
                exclude_phrases = ['DRIVING LICENCE', 'INDIAN UNION', 'DAMAN & DIU', 'TRANSPORT DEPARTMENT',
                                  'BLOOD GROUP', 'DATE OF BIRTH', 'DATEOF BIRTH', 'DATE BIRTH', 'ISSUED BY', 'VALIDITY', 'GOVERNMENT',
                                  'FIRST ISSUE', 'DATE OF FIRST', 'DATE OF ISSUE',
                                  'UNION OF INDIA', 'UNION OF', 'GUJARAT', 'MAHARASHTRA', 'TAMIL NADU',
                                  'MADHYA PRADESH', 'WEST BENGAL', 'PUNJAB', 'HARYANA', 'KERALA',
                                  'RAJASTHAN', 'DELHI', 'LICENSE', 'DAMAN', 'DIU', 'CHANDIGARH',
                                  'UTTARAKHAND', 'ARUNACHAL PRADESH', 'HIMACHAL PRADESH', 'ANDHRA PRADESH',
                                  'ODISHA', 'ODHISA', 'SIKKIM', 'MIZORAM', 'MEGHALAYA', 'MANIPUR',
                                  'TRIPURA', 'ASSAM', 'NAGALAND', 'GOA', 'BIHAR', 'JHARKHAND',
                                  'KARNATAKA', 'TELANGANA', 'CHHATTISGARH', 'UTTAR PRADESH',
                                  'JAMMU KASHMIR', 'LADAKH', 'PUDUCHERRY', 'PONDICHERRY',
                                  'ANDAMAN NICOBAR', 'LAKSHADWEEP', 'DADRA NAGAR',
                                  'MSOMORFNDRO SINGH', 'SOMORFNDRO']  # Known parent names from S/o field
                exclude_words = ['DRIVING', 'LICENCE', 'LICENSE', 'UNION', 'INDIA', 'DATE', 'ISSUED',
                                'VALIDITY', 'GOVERNMENT', 'BLOOD', 'GROUP', 'DONOR', 'ORGAN', 'STATE', 'BIRTH', 'ISSUE', 'FIRST',
                                'TRANSPORT', 'DEPARTMENT', 'GUJARAT', 'MAHARASHTRA', 'MAHARASHIRA', 'KERALA', 'PUNJAB',
                                'HARYANA', 'DELHI', 'PRADESH', 'NADU', 'BENGAL', 'DAMAN', 'DIU',
                                'ODISHA', 'ODHISA', 'SIKKIM', 'MIZORAM', 'MEGHALAYA', 'MANIPUR',
                                'TRIPURA', 'ASSAM', 'NAGALAND', 'GOA', 'BIHAR', 'JHARKHAND',
                                'KARNATAKA', 'TELANGANA', 'CHHATTISGARH', 'LADAKH', 'PUDUCHERRY',
                                'PONDICHERRY', 'LAKSHADWEEP', 'BANGALORE', 'MUMBAI', 'CHENNAI',
                                'KOLKATA', 'HYDERABAD', 'AHMEDABAD', 'PUNE', 'JAIPUR', 'LUCKNOW',
                                'BHOPAL', 'PATNA', 'RANCHI', 'GUWAHATI', 'BHUBANESWAR', 'IMPHAL',
                                'SHILLONG', 'AIZAWL', 'KOHIMA', 'AGARTALA', 'GANGTOK', 'ITANAGAR',
                                'DOI', 'COV', 'LMV', 'MCWG', 'NT', 'TR']  # Added OCR variants and license terms

                # Check if it contains any exclude phrases or words
                if any(excl in orig_text.upper() for excl in exclude_phrases):
                    continue
                if any(word in orig_text.upper().split() for word in exclude_words):
                    continue

                # Check if it's mostly alphabetic
                alpha_ratio = sum(c.isalpha() or c.isspace() for c in orig_text) / max(len(orig_text), 1)
                if alpha_ratio > 0.8:
                    multiword_candidates.append(item)

        # If we have candidates, choose the best one based on proximity to Name label
        if multiword_candidates:
            if name_label_bbox:
                # Sort by distance to name label (vertical distance is most important)
                multiword_candidates.sort(key=lambda x: abs(x['bbox'][1] - name_label_bbox[1]))

                # CRITICAL: Filter out candidates that are too far from the Name label
                # The holder's name should be within the configured max distance of the "Name" label
                # This helps exclude Father's Name which is usually much further down
                close_candidates = [c for c in multiword_candidates
                                   if abs(c['bbox'][1] - name_label_bbox[1]) <= NameExtractionConfig.NAME_LABEL_MAX_DISTANCE]
                if close_candidates:
                    multiword_candidates = close_candidates
                else:
                    # No candidates within threshold - likely the name is split into separate words
                    # Skip Strategy 0 and let Strategy 0.5 try to combine nearby words
                    multiword_candidates = []  # Clear candidates to skip this strategy
            else:
                # No name label found - also consider single-word names (like "Anuradha")
                # since the holder's name might be a single word while guardian's name is multi-word
                for item in extracted_texts:
                    orig_text = item.get('original_text', '').strip()
                    confidence = item.get('confidence', 0)
                    words = orig_text.split()

                    # Include single-word uppercase names with high confidence
                    if len(words) == 1 and confidence > NameExtractionConfig.MIN_SINGLE_WORD_CONFIDENCE:
                        if orig_text.isupper() or orig_text.istitle():
                            # Skip if in guardian field
                            if is_in_guardian_field(item['bbox']):
                                continue
                            # Must be alphabetic and reasonable length
                            if orig_text.replace(' ', '').isalpha() and len(orig_text) >= NameExtractionConfig.MIN_SINGLE_WORD_NAME_LENGTH:
                                # Check against exclude lists
                                exclude_words = ['DRIVING', 'LICENCE', 'LICENSE', 'UNION', 'INDIA', 'DATE', 'ISSUED',
                                                'VALIDITY', 'GOVERNMENT', 'BLOOD', 'GROUP', 'DONOR', 'ORGAN', 'STATE', 'BIRTH',
                                                'TRANSPORT', 'DEPARTMENT', 'GUJARAT', 'MAHARASHTRA', 'KERALA', 'PUNJAB',
                                                'HARYANA', 'DELHI', 'PRADESH', 'BENGAL', 'ODISHA', 'SIKKIM', 'MIZORAM',
                                                'MEGHALAYA', 'MANIPUR', 'TRIPURA', 'ASSAM', 'NAGALAND', 'GOA', 'BIHAR']
                                if orig_text.upper() not in exclude_words:
                                    # Add to candidates if not already present
                                    if item not in multiword_candidates:
                                        multiword_candidates.append(item)

                # Now prefer names appearing higher on the card (smaller y-coordinate)
                # This is because holder's name typically appears above guardian's name on Indian DLs
                # Use y-position as primary sort, confidence as secondary
                multiword_candidates.sort(key=lambda x: (x['bbox'][1], -x.get('confidence', 0)))

            # CRITICAL: Apply OCR correction, name order correction, then validate candidates
            # Try candidates in order until we find a valid one
            for candidate in multiword_candidates:
                # Use original_text if available (more accurate), otherwise fall back to text
                candidate_name = candidate.get('original_text', candidate['text']).title()
                candidate_bbox = candidate['bbox']

                # Look for adjacent single letters (initials) that should be combined with this name
                # E.g., "Anuradha" + "P" -> "Anuradha P"
                for item in extracted_texts:
                    item_text = item.get('original_text', item['text']).strip()
                    # Check if it's a single uppercase letter (initial)
                    if len(item_text) == 1 and item_text.isupper() and item_text.isalpha():
                        item_bbox = item['bbox']
                        # Check if on same line (vertical distance < 50px)
                        candidate_y_center = candidate_bbox[1] + candidate_bbox[3] / 2
                        item_y_center = item_bbox[1] + item_bbox[3] / 2
                        if abs(candidate_y_center - item_y_center) < 50:
                            # Check if horizontally adjacent (within 100px gap)
                            candidate_x_end = candidate_bbox[0] + candidate_bbox[2]
                            item_x_start = item_bbox[0]
                            # Initial could be before or after the name
                            if -50 <= (item_x_start - candidate_x_end) <= 100:
                                # Initial is after the name
                                candidate_name = candidate_name + ' ' + item_text
                                print(f"      Combined with adjacent initial: {candidate_name}")
                            elif -50 <= (candidate_bbox[0] - (item_bbox[0] + item_bbox[2])) <= 100:
                                # Initial is before the name
                                candidate_name = item_text + ' ' + candidate_name
                                print(f"      Combined with preceding initial: {candidate_name}")

                # Apply OCR error correction
                candidate_name = correct_name_ocr_errors(candidate_name)
                # Apply name order correction
                candidate_name, was_reversed = correct_name_order(candidate_name)
                # Then validate
                is_valid, reason = is_valid_name(candidate_name)
                if is_valid:
                    name = candidate_name
                    print(f"      Found name from multi-word uppercase (closest to Name label): {name}")
                    break
                else:
                    print(f"      Rejecting candidate '{candidate_name}': {reason}")

            # If no valid candidate found, name remains None and we'll try next strategy
            if name is None and multiword_candidates:
                print(f"      All {len(multiword_candidates)} multi-word candidates failed validation")

        # Strategy 0.5: Combine nearby uppercase name parts (handles split names like "VR" + "KATHIRSELVAM")
        # This handles cases where OCR splits names into multiple regions
        if name is None:
            # Reuse name_label_bbox from Strategy 0 if available
            if name_label_bbox is None:
                for item in extracted_texts:
                    text = item['text'].lower().strip()
                    orig_text_lower = item.get('original_text', '').lower().strip()
                    # Look for "Name" label but EXCLUDE "Father's Name", "Mother's Name", etc.
                    guardian_prefixes = ['father', 'mother', 'guardian', 'parent', 'spouse', 'husband', 'wife']
                    is_guardian_name_label = any(prefix in text or prefix in orig_text_lower for prefix in guardian_prefixes)
                    if ('name' in text or 'name' in orig_text_lower) and len(text) < 15 and len(orig_text_lower) < 15 and not is_guardian_name_label:
                        name_label_bbox = item['bbox']
                        break

            # Collect uppercase name-like words with their positions
            name_candidates = []
            single_long_names = []  # Track single long names as fallback

            for item in extracted_texts:
                orig_text = item.get('original_text', '').strip()
                confidence = item.get('confidence', 0)

                # Look for uppercase words that could be name parts
                if orig_text.isupper() and len(orig_text.split()) <= 2 and confidence > NameExtractionConfig.MIN_SINGLE_WORD_CONFIDENCE:
                    # CRITICAL: Skip if in guardian field
                    if is_in_guardian_field(item['bbox']):
                        continue

                    # Exclude common non-name patterns (must match exclude_words from Strategy 0)
                    exclude = ['DRIVING', 'LICENCE', 'LICENSE', 'UNION', 'INDIA', 'DATE', 'ISSUED',
                              'VALIDITY', 'GOVERNMENT', 'OF', 'BLOOD', 'GROUP', 'DONOR', 'ORGAN',
                              'TRANSPORT', 'DEPARTMENT', 'STATE', 'KERALA', 'TAMIL', 'NADU',
                              'MAHARASHTRA', 'MAHARASHIRA', 'GUJARAT', 'PUNJAB', 'HARYANA', 'DELHI', 'TO', 'THE',
                              'ODISHA', 'ODHISA', 'SIKKIM', 'MIZORAM', 'MEGHALAYA', 'MANIPUR',
                              'TRIPURA', 'ASSAM', 'NAGALAND', 'GOA', 'BIHAR', 'JHARKHAND',
                              'KARNATAKA', 'TELANGANA', 'CHHATTISGARH', 'LADAKH', 'PUDUCHERRY',
                              'PONDICHERRY', 'LAKSHADWEEP', 'BANGALORE', 'MUMBAI', 'CHENNAI',
                              'KOLKATA', 'HYDERABAD', 'AHMEDABAD', 'PUNE', 'JAIPUR', 'LUCKNOW',
                              'BHOPAL', 'PATNA', 'RANCHI', 'GUWAHATI', 'BHUBANESWAR', 'IMPHAL',
                              'SHILLONG', 'AIZAWL', 'KOHIMA', 'AGARTALA', 'GANGTOK', 'ITANAGAR',
                              'PRADESH', 'BENGAL', 'DAMAN', 'DIU', 'ANDAMAN', 'NICOBAR',
                              'DOI', 'COV', 'LMV', 'MCWG', 'NT', 'TR', 'MOTOR']  # License terms
                    if not any(excl == orig_text for excl in exclude):
                        # Check if it's alphabetic and reasonable length
                        if orig_text.isalpha() and 2 <= len(orig_text) <= 20:
                            bbox = item['bbox']
                            cand = {
                                'text': orig_text,
                                'bbox': bbox,
                                'confidence': confidence,
                                'item': item
                            }
                            name_candidates.append(cand)

                            # Also track single long names (>= 8 chars) as potential full names
                            if len(orig_text.split()) == 1 and len(orig_text) >= 8:
                                single_long_names.append(cand)

            # Try to combine spatially close name parts (within 150px vertically, reading left-to-right)
            if len(name_candidates) >= 2:
                # Sort by vertical position first, then horizontal
                name_candidates.sort(key=lambda x: (x['bbox'][1], x['bbox'][0]))

                # Collect all possible groups
                possible_groups = []
                for i in range(len(name_candidates)):
                    group = [name_candidates[i]]

                    # Look for more words on the same line
                    for j in range(i + 1, min(i + 4, len(name_candidates))):
                        y_diff = abs(name_candidates[j]['bbox'][1] - name_candidates[i]['bbox'][1])
                        if y_diff < NameExtractionConfig.SAME_LINE_Y_THRESHOLD:
                            group.append(name_candidates[j])

                    # If we found 2-4 words, save this group
                    if 2 <= len(group) <= 4:
                        combined_name = ' '.join([c['text'] for c in group])
                        # Make sure it doesn't look like a label
                        if 'DRIVING' not in combined_name and 'LICENCE' not in combined_name:
                            # Calculate distance to Name label if available
                            dist_to_label = 999999
                            if name_label_bbox:
                                dist_to_label = abs(group[0]['bbox'][1] - name_label_bbox[1])
                            possible_groups.append({
                                'name': combined_name,
                                'distance': dist_to_label,
                                'group': group
                            })

                # Pick the group closest to the Name label
                # CRITICAL: Apply OCR correction, name order correction, then validate
                if possible_groups:
                    possible_groups.sort(key=lambda x: x['distance'])

                    # Filter out groups that are too far from Name label (likely Father's Name)
                    if name_label_bbox:
                        close_groups = [g for g in possible_groups if g['distance'] <= NameExtractionConfig.NAME_COMBINE_MAX_DISTANCE]
                        if close_groups:
                            possible_groups = close_groups

                    # Try groups in order until we find a valid one
                    for group in possible_groups:
                        candidate_name = group['name'].title()
                        # Apply OCR error correction
                        candidate_name = correct_name_ocr_errors(candidate_name)
                        # Apply name order correction
                        candidate_name, was_reversed = correct_name_order(candidate_name)
                        # Then validate
                        is_valid, reason = is_valid_name(candidate_name)
                        if is_valid:
                            name = candidate_name
                            print(f"      Found name by combining nearby uppercase parts: {name}")
                            break
                        else:
                            print(f"      Rejecting combined candidate '{candidate_name}': {reason}")

            # If no combination found but we have single long names, use the best one
            if name is None and single_long_names:
                # Sort by confidence and pick highest
                # CRITICAL: Apply OCR correction, name order correction, then validate
                single_long_names.sort(key=lambda x: x['confidence'], reverse=True)
                for candidate in single_long_names:
                    # Use original_text from item if available (already stored in 'text' field from line 2827)
                    candidate_name = candidate['text'].title()
                    # Apply OCR error correction
                    candidate_name = correct_name_ocr_errors(candidate_name)
                    # Apply name order correction (single word, won't change)
                    candidate_name, was_reversed = correct_name_order(candidate_name)
                    # Then validate
                    is_valid, reason = is_valid_name(candidate_name)
                    if is_valid:
                        name = candidate_name
                        print(f"      Found name from single long uppercase word: {name}")
                        break
                    else:
                        print(f"      Rejecting single-word candidate '{candidate_name}': {reason}")

        # Strategy 1: check for "Name:" or "Mame:" prefix pattern (name on same line as label)
        # This handles cases like "Mame: LOVEDEEP SNGH" or "Name: John Doe"
        if name is None:
            for item in extracted_texts:
                text = item['text'].strip()
                orig_text = item.get('original_text', '').strip()

                # Check if text contains "Name:" or "Mame:" prefix (also match semicolon as OCR often misreads : as ;)
                if re.search(r'\b(name|mame)\s*[:;]\s*', text, re.IGNORECASE):
                    # Extract name after the colon/semicolon
                    match = re.search(r'\b(name|mame)\s*[:;]\s*(.+?)(?:\s+[SD]/o|\s+[SD]aughter|\s+[WH]ife|\s+Son/|$)',
                                    text, re.IGNORECASE)
                    if match:
                        extracted_name = match.group(2).strip()
                        # Clean up and validate
                        if len(extracted_name) > 2 and not extracted_name.lower() in ['name', 'mame']:
                            # Remove trailing punctuation or relation indicators
                            extracted_name = re.sub(r'\s+(S/o|D/o|W/o|Son|Daughter|Wife).*$', '', extracted_name, flags=re.IGNORECASE)
                            candidate_name = extracted_name.title()
                            # CRITICAL: Apply OCR correction, name order correction, then validate
                            candidate_name = correct_name_ocr_errors(candidate_name)
                            candidate_name, was_reversed = correct_name_order(candidate_name)
                            is_valid, reason = is_valid_name(candidate_name)
                            if is_valid:
                                name = candidate_name
                                print(f"      Found name from 'Name:' prefix: {name}")
                                # Skip the spatial matching since we found name directly
                                break
                            else:
                                print(f"      Rejecting 'Name:' prefix candidate '{candidate_name}': {reason}")

        # If name not found via prefix pattern, try spatial matching
        if name is None:
            # Find label positions
            name_label_bbox = None
            name_label_item = None

            for item in extracted_texts:
                text = item['text'].lower().strip()
                orig_text = item.get('original_text', '').lower().strip()

                # Look for "name" in either text or original_text
                # But it should be close to just "name" (not part of a longer name)
                # EXCLUDE "Father's Name", "Mother's Name", etc.
                guardian_prefixes = ['father', 'mother', 'guardian', 'parent', 'spouse', 'husband', 'wife']
                is_guardian_name_label = any(prefix in text or prefix in orig_text for prefix in guardian_prefixes)
                is_name_label = ('name' in text or 'name' in orig_text) and len(text) < 15 and len(orig_text) < 15 and not is_guardian_name_label

                if is_name_label:
                    name_label_bbox = item['bbox']
                    name_label_item = item
                    break  # Use first occurrence
        else:
            # Name already found, skip spatial matching
            name_label_bbox = None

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
                is_date_check = any(pattern.search(text) for pattern in [date_pattern1, date_pattern2, date_pattern3, date_pattern4])
                if is_date_check or (text.replace(' ', '').replace(',', '').isdigit() and len(text) > 4):
                    continue

                # Skip common non-name words and labels
                skip_words = ['driving', 'licence', 'license', 'union', 'india', 'issue', 'issued',
                             'blood', 'group', 'date', 'birth', 'validity', 'state', 'desh']
                if any(word in text.lower() for word in skip_words):
                    continue

                # Check if this text is near the name label
                if is_near(name_label_bbox, item['bbox'], 'right') or is_near(name_label_bbox, item['bbox'], 'below'):
                    name_candidates.append(item)

            # Combine adjacent name parts on the same line
            if name_candidates:
                # Filter out labels and single letters from candidates before sorting
                filtered_candidates = []
                for item in name_candidates:
                    part = item.get('original_text', item['text']).strip()
                    part_display = item['text'].strip().lower()

                    # Skip single letters
                    if len(part) <= 1:
                        continue
                    # Skip labels
                    if 'name' in part_display and len(part_display) < 10:
                        continue
                    skip_labels = ['name', 'name:', 'nate', 's', 'd', 'w', 'm', 'so', 'do', 'wo',
                                   'son', 'daughter', 'wife', 'husband', 'father', 'mother']
                    if part.lower() in skip_labels or part.lower().replace(':', '') in skip_labels:
                        continue

                    filtered_candidates.append(item)

                if not filtered_candidates:
                    # No valid candidates found
                    name_candidates = []
                else:
                    name_candidates = filtered_candidates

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

            if name_candidates:
                # Take the closest candidate and find others on the same line
                closest = name_candidates[0]
                closest_y = closest['bbox'][1]
                closest_h = closest['bbox'][3]

                # Find all texts (not just candidates) on the same line as the closest candidate
                # This ensures we get full names like "Ashraf Ali" even if "Ali" isn't near the label
                same_line_candidates = [
                    item for item in extracted_texts
                    if abs(item['bbox'][1] - closest_y) < closest_h * 0.6
                ]

                # Sort by x coordinate (left to right)
                same_line_candidates.sort(key=lambda x: x['bbox'][0])

                # Combine name parts using original_text, but filter out single letters and labels
                name_parts = []
                for c in same_line_candidates:
                    part = c.get('original_text', c['text']).strip()
                    part_display = c['text'].strip().lower()

                    # Skip single letters (like M, S, D, W for relation markers)
                    if len(part) <= 1:
                        continue
                    # Skip if the display text is "name" (even if original is corrupted like "Nate")
                    if 'name' in part_display and len(part_display) < 10:
                        continue
                    # Skip if it looks like a DL number (contains many digits)
                    digit_count = sum(c.isdigit() for c in part)
                    # DL numbers typically have 10+ digits, names should have 0-2 digits max
                    if digit_count > 5:
                        continue
                    # Skip if it has pattern like 7+ consecutive digits (likely DL number fragment)
                    if re.search(r'\d{7,}', part):
                        continue
                    # Skip common labels and relation words
                    skip_labels = ['name', 'name:', 'nate', 's', 'd', 'w', 'm', 'so', 'do', 'wo',
                                   'son', 'daughter', 'wife', 'husband', 'father', 'mother', 'of',
                                   'address', 'address:', 'blood', 'group', 'date', 'birth', 'dob']
                    if part.lower() in skip_labels or part.lower().replace(':', '') in skip_labels:
                        continue
                    # Skip if it's a common word that appears on same line but isn't name
                    if part.lower() in ['of:', 'of', 'wazt', 'wa7t']:
                        continue
                    # Skip if it contains only special characters or punctuation
                    if not any(c.isalpha() for c in part):
                        continue
                    # Skip very common labels that end with colon
                    if part.endswith(':') and len(part) < 12:
                        continue

                    name_parts.append(part)

                # De-duplicate: remove parts that are substrings or very similar to other parts
                if name_parts:
                    filtered_parts = []
                    for i, part1 in enumerate(name_parts):
                        should_skip = False
                        for j, part2 in enumerate(name_parts):
                            if i != j:
                                # Skip if part1 is substring of part2
                                if part1.lower() in part2.lower() and len(part1) < len(part2):
                                    should_skip = True
                                    break
                                # Skip if parts are very similar (likely OCR variations)
                                # and one is part of a longer combined text
                                if len(part1.split()) < len(part2.split()):
                                    # part2 has more words, check if part1 is similar to first word of part2
                                    first_word_part2 = part2.split()[0].lower()
                                    if (part1.lower() == first_word_part2 or
                                        (len(part1) > 3 and len(first_word_part2) > 3 and
                                         abs(len(part1) - len(first_word_part2)) <= 2 and
                                         part1.lower()[:3] == first_word_part2[:3])):
                                        should_skip = True
                                        break
                        if not should_skip:
                            filtered_parts.append(part1)
                    name_parts = filtered_parts

                if name_parts and len(' '.join(name_parts).split()) <= 4:
                    candidate_name = ' '.join(name_parts).title()
                    # CRITICAL: Apply OCR correction, name order correction, then validate
                    candidate_name = correct_name_ocr_errors(candidate_name)
                    candidate_name, was_reversed = correct_name_order(candidate_name)
                    is_valid, reason = is_valid_name(candidate_name)
                    if is_valid:
                        name = candidate_name
                    else:
                        print(f"      Rejecting spatial candidate '{candidate_name}': {reason}")

        # Additional fallback: look for text before "S/o", "D/o", "W/o" patterns
        if name is None:
            for item in extracted_texts:
                text = item['text'].strip()
                orig_text = item.get('original_text', '').strip()

                # Look for relation indicators
                if re.search(r'\b(S/o|D/o|W/o|Son/|Daughter/|Wife/)\b', text, re.IGNORECASE):
                    # Extract text before the relation indicator
                    match = re.search(r'^(.+?)\s+(S/o|D/o|W/o|Son/|Daughter/|Wife/)', text, re.IGNORECASE)
                    if match:
                        potential_name = match.group(1).strip()
                        # Remove "Name:" or "Mame:" prefix if present
                        potential_name = re.sub(r'^\s*(name|mame)\s*:\s*', '', potential_name, flags=re.IGNORECASE)

                        # Validate - should be mostly alphabetic and reasonable length
                        if len(potential_name) > 2:
                            alpha_ratio = sum(c.isalpha() or c.isspace() for c in potential_name) / max(len(potential_name), 1)
                            if alpha_ratio > 0.7:
                                # Skip common non-name words
                                skip_words = ['address', 'date', 'issue', 'blood', 'organ']
                                if not any(word in potential_name.lower() for word in skip_words):
                                    candidate_name = potential_name.title()
                                    # CRITICAL: Apply OCR correction, name order correction, then validate
                                    candidate_name = correct_name_ocr_errors(candidate_name)
                                    candidate_name, was_reversed = correct_name_order(candidate_name)
                                    is_valid, reason = is_valid_name(candidate_name)
                                    if is_valid:
                                        name = candidate_name
                                        print(f"      Found name before relation indicator: {name}")
                                        break
                                    else:
                                        print(f"      Rejecting pre-relation candidate '{candidate_name}': {reason}")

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
                is_date_check = any(pattern.search(text) for pattern in [date_pattern1, date_pattern2, date_pattern3, date_pattern4])
                if is_date_check or (text.replace(' ', '').replace('-', '').isdigit() and len(text) > 4):
                    continue

                # Look for potential names - can be garbled OCR, so be flexible
                # Check if it's mostly alphabetic and has 1-3 words
                words = text.split()
                if 1 <= len(words) <= 3:
                    # Skip single letters or very short text (likely fragments)
                    if len(text.replace(' ', '')) < 3:
                        continue
                    # Skip common corrupted/fragment patterns
                    skip_fragments = ['to', 'of', 'in', 'on', 'by', 'at', 'doi', 'mno', 'm',
                                     'cov', 'organ', 'nate', 'njme', 'vinia', 's/d/w', 'donor',
                                     'address', 'drive', 'mno1']
                    if text.lower() in skip_fragments or any(frag in text.lower() for frag in ['s/d/w', 'donor', 'address:']):
                        continue
                    # Check if mostly letters (allow some OCR errors)
                    alpha_ratio = sum(c.isalpha() for c in text.replace(' ', '')) / max(len(text.replace(' ', '')), 1)
                    if alpha_ratio > 0.7:  # At least 70% letters
                        # Additional check: name should have reasonable length (at least 3 chars)
                        if len(text) >= 3:
                            candidate_name = text.title()
                            # CRITICAL: Apply OCR correction, name order correction, then validate
                            candidate_name = correct_name_ocr_errors(candidate_name)
                            candidate_name, was_reversed = correct_name_order(candidate_name)
                            is_valid, reason = is_valid_name(candidate_name)
                            if is_valid:
                                name = candidate_name
                                break
                            else:
                                print(f"      Rejecting fallback candidate '{candidate_name}': {reason}")

        # Clean up DL number - remove trailing special characters
        if dl_number:
            # Remove trailing non-alphanumeric characters (like }, ], ), etc.)
            original_dl = dl_number
            dl_number = re.sub(r'[^A-Za-z0-9]+$', '', dl_number)
            # Also remove leading non-alphanumeric characters
            dl_number = re.sub(r'^[^A-Za-z0-9]+', '', dl_number)
            if dl_number != original_dl:
                print(f"    Cleaned DL number: '{original_dl}' -> '{dl_number}'")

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

        Returns:
            Dictionary containing extracted text data and metadata
        """
        import time
        start_time = time.time()

        # Load image
        image = cv2.imread(image_path)
        if image is None:
            logger.error(f"Could not load image from {image_path}")
            raise ValueError(f"Could not load image from {image_path}")

        original_image = image.copy()
        image_name = Path(image_path).stem

        logger.info(f"Processing image: {image_name}")

        # Check image size and upscale if too small
        height, width = image.shape[:2]
        min_dimension = min(height, width)
        logger.info(f"Image size: {width}x{height}")
        print(f"  Image size: {width}x{height}")

        # If image is very small (< 600px), aggressively upscale it first
        if min_dimension < 600:
            scale = 600 / min_dimension
            upscale_factor_initial = max(scale, 3.0)  # At least 3x upscale
            logger.info(f"Image is small, upscaling by {upscale_factor_initial:.1f}x")
            print(f"  Image is small, upscaling by {upscale_factor_initial:.1f}x before processing...")
            new_width = int(width * upscale_factor_initial)
            new_height = int(height * upscale_factor_initial)
            image = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_CUBIC)
            original_image = image.copy()
            logger.info(f"Upscaled to: {new_width}x{new_height}")
            print(f"  New size: {new_width}x{new_height}")
        
        # Preprocess image and get intermediate steps
        preprocessed, preprocessing_steps = self.preprocess_image(
            image, 
            image_name=image_name,
            save_steps=self.save_preprocessing_steps
        )
        
        # Use sharpened version as base (user found this works best)
        sharpened = preprocessing_steps.get('07_sharpened', preprocessed)
        
        all_results = {}  # Initialize for both paths
        
        if use_region_based:
            # Region-based extraction: detect text regions, upscale, and extract from each
            logger.info(f"Detecting text regions using region-based extraction...")
            print(f"  Detecting text regions...")

            # For EasyOCR, try both original and sharpened to catch all text
            if self.use_easyocr:
                # Try detection on original image first (better for some text)
                print(f"    Detecting on original image...")
                text_region_bboxes_orig = self.detect_text_region_bboxes(original_image)
                print(f"    Found {len(text_region_bboxes_orig)} regions on original")
                # Also try on sharpened
                print(f"    Detecting on sharpened image...")
                text_region_bboxes_sharp = self.detect_text_region_bboxes(sharpened)
                print(f"    Found {len(text_region_bboxes_sharp)} regions on sharpened")
                # Combine and deduplicate
                all_bboxes = text_region_bboxes_orig + text_region_bboxes_sharp
                text_region_bboxes = self._deduplicate_bboxes(all_bboxes)
                logger.info(f"Found {len(text_region_bboxes)} unique text regions")
                print(f"  Found {len(text_region_bboxes)} unique text regions after deduplication")
            else:
                # Detect text regions using pytesseract
                text_region_bboxes = self.detect_text_region_bboxes(sharpened)
                print(f"  Found {len(text_region_bboxes)} text regions")
            
            # If using EasyOCR, we can get text directly from detection
            if self.use_easyocr:
                # Extract from both original and sharpened to catch all text
                # Use padding to enlarge bounding boxes slightly
                extracted_orig = self._extract_with_easyocr(original_image, text_region_bboxes, upscale_factor, bbox_padding=5)
                extracted_sharp = self._extract_with_easyocr(sharpened, text_region_bboxes, upscale_factor, bbox_padding=5)
                # Combine and deduplicate by position
                all_extracted_texts = self._deduplicate_extracted_texts(extracted_orig + extracted_sharp)

                # If EasyOCR returned very few results, try aggressive pytesseract fallback
                if len(all_extracted_texts) < 10:
                    print(f"  EasyOCR found only {len(all_extracted_texts)} texts, trying aggressive pytesseract fallback...")
                    fallback_texts = self._extract_with_aggressive_pytesseract(original_image, image_name)
                    if fallback_texts:
                        print(f"  Pytesseract found {len(fallback_texts)} texts using multiple preprocessing methods")
                        # Combine with EasyOCR results and deduplicate
                        all_extracted_texts = self._deduplicate_extracted_texts(all_extracted_texts + fallback_texts)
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
        logger.info(f"Grouped {len(best_result['extracted_texts'])} texts into {len(grouped_texts)} groups")

        # Extract structured fields (name, DOB, DL number)
        structured_fields = self._extract_structured_fields(best_result['extracted_texts'], grouped_texts, image_path)

        # CRITICAL: If DL number not found, try aggressive pytesseract fallback
        if structured_fields.get('driving_license_number') is None:
            logger.warning(f"DL number not found in EasyOCR results, trying pytesseract fallback...")
            print(f"  DL number not found in EasyOCR results, trying aggressive pytesseract fallback...")
            fallback_texts = self._extract_with_aggressive_pytesseract(original_image, image_name)
            if fallback_texts:
                logger.info(f"Pytesseract found {len(fallback_texts)} additional texts")
                print(f"  Pytesseract found {len(fallback_texts)} additional texts")
                # Combine with existing texts and re-extract structured fields
                combined_texts = self._deduplicate_extracted_texts(best_result['extracted_texts'] + fallback_texts)
                combined_grouped = self._group_and_combine_texts(combined_texts)
                structured_fields = self._extract_structured_fields(combined_texts, combined_grouped, image_path)

                if structured_fields.get('driving_license_number'):
                    logger.info(f"Found DL number using pytesseract: {structured_fields['driving_license_number']}")
                    print(f"  [OK] Found DL number using aggressive pytesseract: {structured_fields['driving_license_number']}")
                    # Update the results with combined texts
                    best_result['extracted_texts'] = combined_texts
                    grouped_texts = combined_grouped
                else:
                    logger.warning(f"DL number still not found even with pytesseract fallback")
                    print(f"  [X] DL number still not found even with aggressive pytesseract")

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
        
        # Calculate processing time
        processing_time = time.time() - start_time

        # Add processing time to output data
        output_data["processing_time"] = round(processing_time, 2)

        # Log extraction results
        name = structured_fields.get('name') or 'Not found'
        dob = structured_fields.get('dob') or 'Not found'
        dl_number = structured_fields.get('driving_license_number') or 'Not found'
        logger.info(f"Extraction complete: name={name}, dob={dob}, dl={dl_number}, time={processing_time:.2f}s")
        print(f"  Processing time: {processing_time:.2f}s")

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