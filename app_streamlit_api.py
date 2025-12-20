#!/usr/bin/env python3
"""
Streamlit Frontend for Driving License OCR

This is a lightweight UI that sends images to the FastAPI backend for processing.
"""

import os
import csv
from datetime import datetime
import streamlit as st
import requests
from PIL import Image
from pathlib import Path
import threading

# CSV file for storing results
CSV_FILE = "extraction_results.csv"
CSV_LOCK = threading.Lock()

# API Configuration
API_URL = os.getenv("API_URL", "http://localhost:8000")

# Page configuration
st.set_page_config(
    page_title="Driving License OCR",
    page_icon="🪪",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# Custom CSS
st.markdown("""
    <style>
    .main { padding-top: 2rem; }
    h1 { color: #1f77b4; text-align: center; }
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
    .api-status {
        font-size: 0.8em;
        padding: 5px 10px;
        border-radius: 5px;
    }
    .api-online { background-color: #d4edda; color: #155724; }
    .api-offline { background-color: #f8d7da; color: #721c24; }
    </style>
""", unsafe_allow_html=True)


def check_api_health():
    """Check if the API is available"""
    try:
        response = requests.get(f"{API_URL}/health", timeout=60)
        if response.status_code == 200:
            data = response.json()
            return data.get("extractor_ready", False)
    except:
        pass
    return False


def save_to_csv(filename: str, name: str, dob: str, dl_number: str, processing_time: float, request_id: str, worker_id: str):
    """Save extraction result to CSV file"""
    with CSV_LOCK:
        file_exists = os.path.exists(CSV_FILE)

        with open(CSV_FILE, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)

            # Write header if file is new
            if not file_exists:
                writer.writerow(['Timestamp', 'Request_ID', 'Worker_ID', 'Filename', 'Name', 'DOB', 'DL_Number', 'Processing_Time_Sec'])

            # Write data row
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            writer.writerow([
                timestamp,
                request_id or 'N/A',
                worker_id or 'N/A',
                filename,
                name or 'Not found',
                dob or 'Not found',
                dl_number or 'Not found',
                f"{processing_time:.2f}"
            ])


def extract_from_api(uploaded_file, filename: str = None) -> dict:
    """Send image to API for extraction"""
    # Determine filename - camera input uses a generated name
    if filename is None:
        filename = getattr(uploaded_file, 'name', f"camera_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")

    # Determine content type
    content_type = getattr(uploaded_file, 'type', 'image/jpeg')

    files = {
        "file": (filename, uploaded_file.getvalue(), content_type)
    }

    response = requests.post(
        f"{API_URL}/extract",
        files=files,
        timeout=120  # OCR can take time
    )

    if response.status_code != 200:
        raise Exception(f"API Error: {response.text}")

    return response.json()


def main():
    # Title
    st.title("🪪 Driving License OCR")
    st.markdown("<p style='text-align: center; color: #666;'>Upload a driving license to extract information</p>", unsafe_allow_html=True)

    # API Status indicator
    api_online = check_api_health()
    status_class = "api-online" if api_online else "api-offline"
    status_text = "API Online" if api_online else "API Offline"
    st.markdown(f"<div style='text-align: right;'><span class='api-status {status_class}'>{status_text}</span></div>", unsafe_allow_html=True)

    if not api_online:
        st.error("⚠️ Backend API is not available. Please start the API server:\n\n```bash\npython api.py\n```")
        return

    st.markdown("---")

    # Input method selection
    input_method = st.radio(
        "Choose input method:",
        ["📁 Upload File", "📷 Camera"],
        horizontal=True
    )

    uploaded_file = None
    camera_image = None

    if input_method == "📁 Upload File":
        # File uploader
        uploaded_file = st.file_uploader(
            "Choose a driving license image",
            type=['png', 'jpg', 'jpeg', 'bmp', 'tiff', 'tif'],
            help="Supported formats: PNG, JPG, JPEG, BMP, TIFF"
        )
    else:
        # Camera input
        camera_image = st.camera_input(
            "Take a photo of the driving license",
            help="Position the driving license clearly in the frame"
        )
        if camera_image:
            uploaded_file = camera_image  # Use same variable for processing

    if uploaded_file is not None:
        # Determine display filename for camera vs upload
        display_filename = getattr(uploaded_file, 'name', None)
        if display_filename is None or input_method == "📷 Camera":
            display_filename = f"camera_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"

        col1, col2 = st.columns([1, 1])

        with col1:
            st.subheader("📸 Captured Image" if input_method == "📷 Camera" else "📸 Uploaded Image")
            image = Image.open(uploaded_file)
            st.image(image, use_container_width=True)

            file_size_kb = uploaded_file.size / 1024
            st.caption(f"📄 {display_filename} ({file_size_kb:.1f} KB)")

        with col2:
            st.subheader("📋 Extraction Results")

            if st.button("🔍 Extract Information", type="primary"):
                with st.spinner("Processing... Sending to API..."):
                    try:
                        # Reset file pointer
                        uploaded_file.seek(0)

                        # Call API
                        result = extract_from_api(uploaded_file)

                        if result.get("success"):
                            st.success("✅ Extraction Complete!")

                            # Display results
                            name = result.get("name", "Not found")
                            dob = result.get("dob", "Not found")
                            dl_number = result.get("driving_license_number", "Not found")
                            processing_time = result.get("processing_time", 0.0)

                            # Save to CSV
                            request_id = result.get("request_id", "N/A")
                            worker_id = result.get("worker_id", "N/A")
                            save_to_csv(
                                filename=display_filename,
                                name=name,
                                dob=dob,
                                dl_number=dl_number,
                                processing_time=processing_time,
                                request_id=request_id,
                                worker_id=worker_id
                            )
                            st.caption(f"📁 Result saved to {CSV_FILE}")

                            st.markdown(f"""
                            <div class="result-box">
                                <div class="result-label">👤 Name</div>
                                <div class="result-value">{name or 'Not found'}</div>
                            </div>
                            """, unsafe_allow_html=True)

                            st.markdown(f"""
                            <div class="result-box">
                                <div class="result-label">🎂 Date of Birth</div>
                                <div class="result-value">{dob or 'Not found'}</div>
                            </div>
                            """, unsafe_allow_html=True)

                            st.markdown(f"""
                            <div class="result-box">
                                <div class="result-label">🆔 DL Number</div>
                                <div class="result-value">{dl_number or 'Not found'}</div>
                            </div>
                            """, unsafe_allow_html=True)

                            # Additional info
                            with st.expander("ℹ️ Additional Information"):
                                st.write(f"**Request ID:** {result.get('request_id', 'N/A')}")
                                st.write(f"**Text regions detected:** {result.get('total_text_regions', 0)}")
                                st.write(f"**Preprocessing method:** {result.get('preprocessing_method', 'N/A')}")
                                st.write(f"**Processing time:** {result.get('processing_time', 0):.2f}s")

                        else:
                            st.error(f"❌ Extraction failed: {result.get('error', 'Unknown error')}")

                    except requests.exceptions.ConnectionError:
                        st.error("❌ Cannot connect to API. Is the server running?")
                    except requests.exceptions.Timeout:
                        st.error("❌ Request timed out. The image may be too complex.")
                    except Exception as e:
                        st.error(f"❌ Error: {str(e)}")

    else:
        st.info("""
        👆 Upload a driving license image to get started.

        **Supported formats:** PNG, JPG, JPEG, BMP, TIFF

        **What this app does:**
        - Sends image to backend API for OCR processing
        - Extracts Name, Date of Birth, and DL Number
        - Works with various Indian driving license formats
        """)

    # Footer
    st.markdown("---")
    st.markdown(f"""
    <p style='text-align: center; color: #888; font-size: 0.9em;'>
    API: {API_URL} | Powered by EasyOCR & Tesseract
    </p>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()
