#!/usr/bin/env python3
"""
Streamlit Web Application for Driving License OCR
Upload an image and extract Name, DOB, and DL Number
"""

import streamlit as st
from pathlib import Path
import tempfile
import os
from PIL import Image
import logging
import uuid
from typing import Optional
from queue import Queue
import threading

# Import extractors from modular structure
from src.core.extractor import DrivingLicenseExtractor
# RC extractor will be imported when available
try:
    from src.core.rc_extractor import RCExtractor
    RC_EXTRACTOR_AVAILABLE = True
except ImportError:
    RC_EXTRACTOR_AVAILABLE = False
    print("INFO: RC extractor not yet available. Only DL extraction supported.")


# Setup logging - Separate log files for Streamlit and Extractor
Path('logs').mkdir(exist_ok=True)

# Configure root logger to not propagate to avoid duplicates
logging.basicConfig(level=logging.INFO)

# Streamlit app logger - logs to streamlit.log
streamlit_logger = logging.getLogger('streamlit_app')
streamlit_logger.setLevel(logging.INFO)
streamlit_logger.propagate = False

streamlit_handler = logging.FileHandler('logs/streamlit.log', mode='a')
streamlit_handler.setFormatter(
    logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
)
streamlit_logger.addHandler(streamlit_handler)

# Also add console handler for debugging (always on)
console_handler = logging.StreamHandler()
console_handler.setFormatter(
    logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
)
streamlit_logger.addHandler(console_handler)

# Duplicate console handler removed (already added above)

# Extractor logger - logs to extractor.log
extractor_logger = logging.getLogger('extractor')
extractor_logger.setLevel(logging.INFO)
extractor_logger.propagate = False

extractor_handler = logging.FileHandler('logs/extractor.log', mode='a')
extractor_handler.setFormatter(
    logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
)
extractor_logger.addHandler(extractor_handler)

logger = streamlit_logger

# Security Configuration
MAX_FILE_SIZE_MB = 10
ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}
MIN_IMAGE_SIZE = (50, 50)  # Minimum image dimensions
MAX_IMAGE_SIZE = (10000, 10000)  # Maximum image dimensions


def validate_uploaded_file(uploaded_file) -> tuple[bool, Optional[str]]:
    """
    Validate uploaded file for security and format compliance.

    Args:
        uploaded_file: Streamlit UploadedFile object

    Returns:
        Tuple of (is_valid, error_message)
    """
    try:
        # Check file size
        file_size_mb = uploaded_file.size / (1024 * 1024)
        if file_size_mb > MAX_FILE_SIZE_MB:
            return False, f"File too large ({file_size_mb:.1f}MB). Maximum size is {MAX_FILE_SIZE_MB}MB."

        if uploaded_file.size == 0:
            return False, "File is empty."

        # Check file extension
        file_ext = Path(uploaded_file.name).suffix.lower()
        if file_ext not in ALLOWED_EXTENSIONS:
            return False, f"Invalid file type '{file_ext}'. Allowed types: {', '.join(ALLOWED_EXTENSIONS)}"

        # Validate it's actually an image by trying to open it
        try:
            img = Image.open(uploaded_file)
            img.verify()  # Verify that it's actually an image

            # Re-open after verify (verify() closes the file)
            uploaded_file.seek(0)
            img = Image.open(uploaded_file)

            # Check image dimensions
            width, height = img.size
            if width < MIN_IMAGE_SIZE[0] or height < MIN_IMAGE_SIZE[1]:
                return False, f"Image too small ({width}x{height}). Minimum size is {MIN_IMAGE_SIZE[0]}x{MIN_IMAGE_SIZE[1]}."

            if width > MAX_IMAGE_SIZE[0] or height > MAX_IMAGE_SIZE[1]:
                return False, f"Image too large ({width}x{height}). Maximum size is {MAX_IMAGE_SIZE[0]}x{MAX_IMAGE_SIZE[1]}."

            # Check image mode (format)
            if img.mode not in ['RGB', 'RGBA', 'L', 'P']:
                return False, f"Unsupported image mode '{img.mode}'. Please use RGB images."

            # Reset file pointer for later use
            uploaded_file.seek(0)

            return True, None

        except Exception as e:
            return False, f"Invalid or corrupted image file: {str(e)}"

    except Exception as e:
        return False, f"File validation error: {str(e)}"

# Page configuration
st.set_page_config(
    page_title="Driving License OCR",
    page_icon="🪪",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# Custom CSS for better styling
st.markdown("""
    <style>
    .main {
        padding-top: 2rem;
    }
    .stAlert {
        margin-top: 1rem;
    }
    h1 {
        color: #1f77b4;
        text-align: center;
    }
    .result-box {
        background-color: #f0f2f6;
        padding: 20px;
        border-radius: 10px;
        margin: 10px 0;
    }
    .result-label {
        font-weight: bold;
        color: #1f77b4;
        font-size: 1.1em;
    }
    .result-value {
        font-size: 1.2em;
        color: #262730;
        margin-top: 5px;
    }
    </style>
""", unsafe_allow_html=True)


def get_extractor_pool(doc_type='DL'):
    """
    Get or create the extractor pool using session state singleton pattern.
    This ensures the pool is created only ONCE per Streamlit session per document type,
    preventing recreation on every script rerun.

    Pool size is configurable via environment variable EXTRACTOR_POOL_SIZE.
    Default: 3 extractors (supports 3 concurrent users)

    Args:
        doc_type: Document type ('DL' for Driving License, 'RC' for Registration Certificate)

    Returns:
        Queue: Thread-safe queue containing initialized extractors
    """
    # Use session state to store pool - separate pool for each document type
    pool_key = f'extractor_pool_{doc_type}'

    if pool_key not in st.session_state:
        pool_size = int(os.getenv('EXTRACTOR_POOL_SIZE', '3'))

        print(f"\n{'='*60}")
        print(f"DEBUG: Creating NEW extractor pool (first time only)!")
        print(f"DEBUG: Pool size: {pool_size}")
        print(f"{'='*60}\n")
        
        logger.info(f"Creating extractor pool with {pool_size} instances...")
        logger.info("This may take a moment on first run as each extractor initializes EasyOCR")

        pool = Queue(maxsize=pool_size)

        for i in range(pool_size):
            try:
                print(f"DEBUG: Initializing extractor {i+1}/{pool_size}...")
                logger.info(f"Initializing extractor {i+1}/{pool_size}...")
                extractor = DrivingLicenseExtractor(
                    enable_visualization=True,
                    save_preprocessing_steps=False
                )
                pool.put(extractor)
                print(f"DEBUG: Extractor {i+1}/{pool_size} initialized and added to pool")
                logger.info(f"Extractor {i+1}/{pool_size} initialized successfully")
            except Exception as e:
                logger.error(f"Failed to initialize extractor {i+1}/{pool_size}", exc_info=True)
                raise

        print(f"\nDEBUG: Pool ready! Queue size: {pool.qsize()}/{pool_size}\n")
        logger.info(f"Extractor pool ready! Can handle {pool_size} concurrent requests")
        
        # Store in session state
        st.session_state.extractor_pool = pool
        st.session_state.pool_created = True
    else:
        print(f"DEBUG: Reusing existing pool from session state (no recreation!)")
    
    return st.session_state.extractor_pool


def process_with_extractor_pool(image_path: str, request_id: str) -> dict:
    """
    Process image using an extractor from the pool.
    Thread-safe: Multiple users can call this simultaneously.

    Args:
        image_path: Path to the image file
        request_id: Unique request ID for tracking

    Returns:
        dict: Extraction results
    """
    print(f"\nDEBUG: [{request_id}] process_with_extractor_pool() called")
    pool = get_extractor_pool()
    print(f"DEBUG: [{request_id}] Pool retrieved, current size: {pool.qsize()}")

    # Get an extractor from pool (blocks if all extractors are busy)
    print(f"DEBUG: [{request_id}] Waiting for available extractor...")
    logger.info(f"[{request_id}] Waiting for available extractor...")
    
    extractor = pool.get()  # Blocks until an extractor is available
    print(f"DEBUG: [{request_id}] Got extractor! Pool now has {pool.qsize()} available")

    try:
        logger.info(f"[{request_id}] Got extractor from pool, starting processing")
        print(f"DEBUG: [{request_id}] Starting extraction...")
        
        result = extractor.extract(image_path, try_multiple_psm=False)
        
        print(f"DEBUG: [{request_id}] Extraction completed successfully")
        logger.info(f"[{request_id}] Processing completed successfully")
        return result
    except Exception as e:
        print(f"DEBUG: [{request_id}] ERROR: {e}")
        logger.error(f"[{request_id}] Processing failed: {e}", exc_info=True)
        raise
    finally:
        # Always return extractor to pool, even if processing failed
        pool.put(extractor)
        print(f"DEBUG: [{request_id}] Extractor returned to pool. Pool size now: {pool.qsize()}")
        logger.info(f"[{request_id}] Extractor returned to pool")


def main():
    # Title and description
    st.title("🪪 Driving License OCR Extractor")
    st.markdown("""
    <p style='text-align: center; color: #666;'>
    Upload a driving license image to extract Name, Date of Birth, and DL Number
    </p>
    """, unsafe_allow_html=True)

    st.markdown("---")

    # File uploader
    uploaded_file = st.file_uploader(
        "Choose a driving license image",
        type=['png', 'jpg', 'jpeg', 'bmp', 'tiff', 'tif'],
        help="Supported formats: PNG, JPG, JPEG, BMP, TIFF"
    )

    if uploaded_file is not None:
        # Generate request ID for tracking
        request_id = str(uuid.uuid4())[:8]

        # Validate uploaded file first
        is_valid, error_msg = validate_uploaded_file(uploaded_file)

        if not is_valid:
            st.error(f"❌ {error_msg}")
            logger.warning(f"[{request_id}] File validation failed: {error_msg}")
            return

        # Create two columns for image and results
        col1, col2 = st.columns([1, 1])

        with col1:
            st.subheader("📸 Uploaded Image")
            # Display the uploaded image
            image = Image.open(uploaded_file)
            st.image(image, use_container_width=True)

            # Show file info
            file_size_kb = uploaded_file.size / 1024
            st.caption(f"📄 {uploaded_file.name} ({file_size_kb:.1f} KB)")

        with col2:
            st.subheader("📋 Extraction Results")

            # Add an extract button
            if st.button("🔍 Extract Information", type="primary", use_container_width=True):
                with st.spinner("Processing image... This may take a few seconds..."):
                    tmp_path = None
                    try:
                        logger.info(f"[{request_id}] Processing uploaded file: {uploaded_file.name}")

                        # Save uploaded file temporarily
                        with tempfile.NamedTemporaryFile(
                            delete=False,
                            suffix=os.path.splitext(uploaded_file.name)[1]
                        ) as tmp_file:
                            tmp_file.write(uploaded_file.getvalue())
                            tmp_path = tmp_file.name

                        logger.info(f"[{request_id}] Temporary file saved: {tmp_path}")

                        # Process the image using extractor pool (supports concurrent users)
                        result = process_with_extractor_pool(tmp_path, request_id)

                        # Get structured fields
                        structured_fields = result.get('structured_fields', {})

                        # Extract the required fields
                        name = structured_fields.get('name', 'Not found')
                        dob = structured_fields.get('dob', 'Not found')
                        dl_number = structured_fields.get('driving_license_number', 'Not found')

                        processing_time = result.get('processing_time', 0)

                        logger.info(
                            f"[{request_id}] Extraction successful: name={name}, dob={dob}, dl_number={dl_number}, time={processing_time:.2f}s"
                        )

                        # Clean up temp file
                        if tmp_path and os.path.exists(tmp_path):
                            os.unlink(tmp_path)
                            tmp_path = None

                        # Display results in a nice format
                        st.success("✅ Extraction Complete!")

                        # Name
                        st.markdown(f"""
                        <div class="result-box">
                            <div class="result-label">👤 Name</div>
                            <div class="result-value">{name}</div>
                        </div>
                        """, unsafe_allow_html=True)

                        # Date of Birth
                        st.markdown(f"""
                        <div class="result-box">
                            <div class="result-label">🎂 Date of Birth</div>
                            <div class="result-value">{dob}</div>
                        </div>
                        """, unsafe_allow_html=True)

                        # DL Number
                        st.markdown(f"""
                        <div class="result-box">
                            <div class="result-label">🆔 DL Number</div>
                            <div class="result-value">{dl_number}</div>
                        </div>
                        """, unsafe_allow_html=True)

                        # Additional metadata in expander
                        with st.expander("ℹ️ Additional Information"):
                            st.write(f"**Total text regions detected:** {result.get('total_text_regions', 0)}")
                            st.write(f"**Preprocessing method:** {result.get('preprocessing_method', 'unknown')}")
                            st.write(f"**PSM mode:** {result.get('psm_mode', 'unknown')}")

                            # Show annotated image if available
                            annotated_path = result.get('annotated_image_path')
                            if annotated_path and os.path.exists(annotated_path):
                                st.write("**Annotated Image with Bounding Boxes:**")
                                st.image(annotated_path, use_container_width=True)

                    except ValueError as e:
                        logger.warning(f"[{request_id}] Invalid image uploaded: {e}")
                        st.error(f"❌ Invalid image: {str(e)}")

                    except RuntimeError as e:
                        logger.error(f"[{request_id}] OCR extraction failed: {e}", exc_info=True)
                        st.error("❌ Failed to extract text from image. Please try a clearer image.")

                    except Exception as e:
                        logger.critical(f"[{request_id}] Unexpected error: {e}", exc_info=True)
                        st.error(f"❌ Unexpected error: {str(e)}\n\nRequest ID: {request_id}")
                        
                    finally:
                        # Clean up temp file if it still exists
                        if tmp_path and os.path.exists(tmp_path):
                            try:
                                os.unlink(tmp_path)
                            except:
                                pass

    else:
        # Show instructions when no file is uploaded
        st.info("""
        👆 Please upload a driving license image to get started.

        **Supported formats:** PNG, JPG, JPEG, BMP, TIFF

        **What this app does:**
        - Extracts text from driving license images using OCR
        - Identifies and displays Name, Date of Birth, and DL Number
        - Works with various Indian driving license formats

        **Features:**
        - Dual OCR engines (EasyOCR + Tesseract)
        - Advanced image preprocessing
        - Bounding box visualization
        - High accuracy extraction
        """)

    # Footer
    st.markdown("---")
    st.markdown("""
    <p style='text-align: center; color: #888; font-size: 0.9em;'>
    Powered by EasyOCR, Tesseract OCR, and OpenCV
    </p>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    logger.info("Starting Streamlit app")
    main()
