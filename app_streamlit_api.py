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
    page_title="Document OCR - DL & RC",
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


def save_to_csv(filename: str, doc_type: str, extracted_fields: dict, processing_time: float, request_id: str, worker_id: str):
    """Save extraction result to CSV file (supports both DL and RC)"""
    with CSV_LOCK:
        file_exists = os.path.exists(CSV_FILE)

        with open(CSV_FILE, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)

            # Write header if file is new
            if not file_exists:
                writer.writerow([
                    'Timestamp', 'Request_ID', 'Worker_ID', 'Doc_Type', 'Filename',
                    'Name/Owner', 'DOB', 'DL_Number', 'Reg_Number', 'Date_of_Reg',
                    'Chassis_Number', 'Engine_Number', 'Vehicle_Class', 'Fuel_Type',
                    'Processing_Time_Sec'
                ])

            # Write data row
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            # Extract fields based on document type
            if doc_type == 'DL':
                row = [
                    timestamp,
                    request_id or 'N/A',
                    worker_id or 'N/A',
                    doc_type,
                    filename,
                    extracted_fields.get('name', 'Not found'),
                    extracted_fields.get('dob', 'Not found'),
                    extracted_fields.get('driving_license_number', 'Not found'),
                    '', '', '', '', '', '',  # RC fields empty
                    f"{processing_time:.2f}"
                ]
            else:  # RC
                row = [
                    timestamp,
                    request_id or 'N/A',
                    worker_id or 'N/A',
                    doc_type,
                    filename,
                    extracted_fields.get('owner_name', 'Not found'),
                    '',  # DOB not in RC
                    '',  # DL Number not in RC
                    extracted_fields.get('registration_number', 'Not found'),
                    extracted_fields.get('date_of_registration', 'Not found'),
                    extracted_fields.get('chassis_number', 'Not found'),
                    extracted_fields.get('engine_motor_number', 'Not found'),
                    extracted_fields.get('vehicle_class', 'Not found'),
                    extracted_fields.get('fuel_type', 'Not found'),
                    f"{processing_time:.2f}"
                ]

            writer.writerow(row)


def extract_from_api(uploaded_file, doc_type: str = 'DL', filename: str = None) -> dict:
    """Send image to API for extraction"""
    # Determine filename - camera input uses a generated name
    if filename is None:
        filename = getattr(uploaded_file, 'name', f"camera_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")

    # Determine content type
    content_type = getattr(uploaded_file, 'type', 'image/jpeg')

    files = {
        "file": (filename, uploaded_file.getvalue(), content_type)
    }

    # Add document type as query parameter
    params = {
        "doc_type": doc_type
    }

    response = requests.post(
        f"{API_URL}/extract",
        files=files,
        params=params,
        timeout=120  # OCR can take time
    )

    if response.status_code != 200:
        raise Exception(f"API Error: {response.text}")

    return response.json()


def extract_rc_multi_from_api(uploaded_files: list) -> dict:
    """Send multiple RC images to API for combined extraction"""
    files = []
    for uploaded_file in uploaded_files:
        filename = getattr(uploaded_file, 'name', f"rc_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        content_type = getattr(uploaded_file, 'type', 'image/jpeg')
        uploaded_file.seek(0)
        files.append(("files", (filename, uploaded_file.getvalue(), content_type)))

    response = requests.post(
        f"{API_URL}/extract/rc-multi",
        files=files,
        timeout=180  # Multiple images may take longer
    )

    if response.status_code != 200:
        raise Exception(f"API Error: {response.text}")

    return response.json()


def main():
    # Title
    st.title("🪪 Document OCR Extractor")
    st.markdown("<p style='text-align: center; color: #666;'>Extract information from Driving License or Registration Certificate</p>", unsafe_allow_html=True)

    # API Status indicator
    api_online = check_api_health()
    status_class = "api-online" if api_online else "api-offline"
    status_text = "API Online" if api_online else "API Offline"
    st.markdown(f"<div style='text-align: right;'><span class='api-status {status_class}'>{status_text}</span></div>", unsafe_allow_html=True)

    if not api_online:
        st.error("⚠️ Backend API is not available. Please start the API server:\n\n```bash\npython api.py\n```")
        return

    st.markdown("---")

    # Document type selector
    st.markdown("### 📄 Select Document Type")
    doc_type_display = st.radio(
        "Choose document type:",
        options=["Driving License (DL)", "Registration Certificate (RC)"],
        horizontal=True
    )
    doc_type = 'DL' if 'DL' in doc_type_display else 'RC'

    st.markdown("---")

    # Input method selection
    input_method = st.radio(
        "Choose input method:",
        ["📁 Upload File", "📷 Camera"],
        horizontal=True
    )

    uploaded_file = None
    camera_image = None

    # Track uploaded files
    uploaded_files = []

    if input_method == "📁 Upload File":
        # File uploader - multiple for RC, single for DL
        doc_label = "driving license" if doc_type == 'DL' else "registration certificate"
        if doc_type == 'RC':
            uploaded_files = st.file_uploader(
                f"Choose RC images (front & back side)",
                type=['png', 'jpg', 'jpeg', 'bmp', 'tiff', 'tif'],
                help="Upload both front and back side of RC for complete extraction",
                accept_multiple_files=True
            )
        else:
            single_file = st.file_uploader(
                f"Choose a {doc_label} image",
                type=['png', 'jpg', 'jpeg', 'bmp', 'tiff', 'tif'],
                help="Supported formats: PNG, JPG, JPEG, BMP, TIFF"
            )
            if single_file:
                uploaded_files = [single_file]
    else:
        # Camera input
        doc_label = "driving license" if doc_type == 'DL' else "registration certificate"
        camera_image = st.camera_input(
            f"Take a photo of the {doc_label}",
            help=f"Position the {doc_label} clearly in the frame"
        )
        if camera_image:
            uploaded_files = [camera_image]

    if uploaded_files:
        # Handle single or multiple files
        is_multi = len(uploaded_files) > 1

        # Determine display filename
        if is_multi:
            display_filename = f"{len(uploaded_files)} RC images"
        else:
            uploaded_file = uploaded_files[0]
            display_filename = getattr(uploaded_file, 'name', None)
            if display_filename is None or input_method == "📷 Camera":
                display_filename = f"camera_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"

        col1, col2 = st.columns([1, 1])

        with col1:
            if is_multi:
                st.subheader("📸 Uploaded Images")
                for idx, uf in enumerate(uploaded_files):
                    image = Image.open(uf)
                    st.image(image, caption=f"Image {idx+1}: {uf.name}", use_container_width=True)
                    uf.seek(0)  # Reset for later use
            else:
                st.subheader("📸 Captured Image" if input_method == "📷 Camera" else "📸 Uploaded Image")
                image = Image.open(uploaded_files[0])
                st.image(image, use_container_width=True)
                file_size_kb = uploaded_files[0].size / 1024
                st.caption(f"📄 {display_filename} ({file_size_kb:.1f} KB)")

        with col2:
            st.subheader("📋 Extraction Results")

            if st.button("🔍 Extract Information", type="primary"):
                with st.spinner("Processing... Sending to API..."):
                    try:
                        # Call appropriate API based on single/multi file
                        if is_multi and doc_type == 'RC':
                            # Multi-image RC extraction
                            result = extract_rc_multi_from_api(uploaded_files)
                        else:
                            # Single image extraction
                            uploaded_file = uploaded_files[0]
                            uploaded_file.seek(0)
                            result = extract_from_api(uploaded_file, doc_type=doc_type)

                        if result.get("success"):
                            st.success("✅ Extraction Complete!")

                            # Extract processing metadata
                            processing_time = result.get("processing_time", 0.0)
                            request_id = result.get("request_id", "N/A")
                            worker_id = result.get("worker_id", "N/A")

                            # Get extracted fields
                            extracted_fields = {}
                            if doc_type == 'DL':
                                extracted_fields = {
                                    'name': result.get("name", "Not found"),
                                    'dob': result.get("dob", "Not found"),
                                    'driving_license_number': result.get("driving_license_number", "Not found")
                                }
                            else:  # RC
                                extracted_fields = {
                                    # Back Side fields
                                    'registration_number': result.get("registration_number", "Not found"),
                                    'date_of_registration': result.get("date_of_registration", "Not found"),
                                    'registration_validity': result.get("registration_validity", "Not found"),
                                    'chassis_number': result.get("chassis_number", "Not found"),
                                    'engine_motor_number': result.get("engine_motor_number", "Not found"),
                                    'owner_name': result.get("owner_name", "Not found"),
                                    'guardian_name': result.get("guardian_name", "Not found"),
                                    'address': result.get("address", "Not found"),
                                    'vehicle_class': result.get("vehicle_class", "Not found"),
                                    'fuel_type': result.get("fuel_type", "Not found"),
                                    'ownership': result.get("ownership", "Not found"),
                                    'emission_norms': result.get("emission_norms", "Not found"),
                                    'owner_serial': result.get("owner_serial", "Not found"),
                                    # Front Side fields (Form 23A)
                                    'makers_name': result.get("makers_name", "Not found"),
                                    'model_name': result.get("model_name", "Not found"),
                                    'colour': result.get("colour", "Not found"),
                                    'body_type': result.get("body_type", "Not found"),
                                    'seating_capacity': result.get("seating_capacity", "Not found"),
                                    'manufacturing_date': result.get("manufacturing_date", "Not found"),
                                    'financier_name': result.get("financier_name", "Not found"),
                                    'unladen_weight': result.get("unladen_weight", "Not found"),
                                    'cubic_capacity': result.get("cubic_capacity", "Not found"),
                                    'horse_power': result.get("horse_power", "Not found"),
                                    'wheel_base': result.get("wheel_base", "Not found"),
                                    'number_of_cylinders': result.get("number_of_cylinders", "Not found"),
                                    'number_of_axles': result.get("number_of_axles", "Not found"),
                                }

                            # Save to CSV
                            save_to_csv(
                                filename=display_filename,
                                doc_type=doc_type,
                                extracted_fields=extracted_fields,
                                processing_time=processing_time,
                                request_id=request_id,
                                worker_id=worker_id
                            )
                            st.caption(f"📁 Result saved to {CSV_FILE}")

                            # Display results based on document type
                            if doc_type == 'DL':
                                # DL Fields: Name, DOB, DL Number
                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">👤 Name</div>
                                    <div class="result-value">{extracted_fields.get('name', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🎂 Date of Birth</div>
                                    <div class="result-value">{extracted_fields.get('dob', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🆔 DL Number</div>
                                    <div class="result-value">{extracted_fields.get('driving_license_number', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                            else:  # RC
                                # Section 1: Vehicle Information
                                st.markdown("#### 🚗 Vehicle Information")

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🆔 Registration Number</div>
                                    <div class="result-value">{extracted_fields.get('registration_number', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">📅 Date of Registration</div>
                                    <div class="result-value">{extracted_fields.get('date_of_registration', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">⏰ Registration Validity</div>
                                    <div class="result-value">{extracted_fields.get('registration_validity', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🔧 Chassis Number</div>
                                    <div class="result-value">{extracted_fields.get('chassis_number', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">⚙️ Engine/Motor Number</div>
                                    <div class="result-value">{extracted_fields.get('engine_motor_number', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                # Section 2: Owner Information
                                st.markdown("#### 👤 Owner Information")

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">👤 Owner Name</div>
                                    <div class="result-value">{extracted_fields.get('owner_name', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">👨‍👦 Son/Daughter/Wife of</div>
                                    <div class="result-value">{extracted_fields.get('guardian_name', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🏠 Address</div>
                                    <div class="result-value">{extracted_fields.get('address', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                # Section 3: Vehicle Details (Front Side - Form 23A)
                                st.markdown("#### 🚗 Vehicle Details (Front Side)")

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🏭 Maker's Name</div>
                                    <div class="result-value">{extracted_fields.get('makers_name', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🚗 Model Name</div>
                                    <div class="result-value">{extracted_fields.get('model_name', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🚙 Vehicle Class</div>
                                    <div class="result-value">{extracted_fields.get('vehicle_class', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🎨 Colour</div>
                                    <div class="result-value">{extracted_fields.get('colour', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🚐 Body Type</div>
                                    <div class="result-value">{extracted_fields.get('body_type', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">⛽ Fuel Type</div>
                                    <div class="result-value">{extracted_fields.get('fuel_type', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">💺 Seating Capacity</div>
                                    <div class="result-value">{extracted_fields.get('seating_capacity', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">📅 Manufacturing Date</div>
                                    <div class="result-value">{extracted_fields.get('manufacturing_date', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                # Section 4: Technical Specifications
                                st.markdown("#### 🔧 Technical Specifications")

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">⚖️ Unladen/Laden Weight (Kg)</div>
                                    <div class="result-value">{extracted_fields.get('unladen_weight', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🔩 Cubic Capacity (CC)</div>
                                    <div class="result-value">{extracted_fields.get('cubic_capacity', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">⚡ Horse Power</div>
                                    <div class="result-value">{extracted_fields.get('horse_power', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">📏 Wheel Base (mm)</div>
                                    <div class="result-value">{extracted_fields.get('wheel_base', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🔢 No. of Cylinders</div>
                                    <div class="result-value">{extracted_fields.get('number_of_cylinders', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🛞 No. of Axles</div>
                                    <div class="result-value">{extracted_fields.get('number_of_axles', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                # Section 5: Additional Details
                                st.markdown("#### 📋 Additional Details")

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🏦 Financier Name</div>
                                    <div class="result-value">{extracted_fields.get('financier_name', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🏢 Ownership</div>
                                    <div class="result-value">{extracted_fields.get('ownership', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">🌿 Emission Norms</div>
                                    <div class="result-value">{extracted_fields.get('emission_norms', 'Not found')}</div>
                                </div>
                                """, unsafe_allow_html=True)

                                st.markdown(f"""
                                <div class="result-box">
                                    <div class="result-label">#️⃣ Owner Serial</div>
                                    <div class="result-value">{extracted_fields.get('owner_serial', 'Not found')}</div>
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
        if doc_type == 'DL':
            st.info("""
            👆 Upload a driving license image to get started.

            **Supported formats:** PNG, JPG, JPEG, BMP, TIFF

            **What this app does:**
            - Sends image to backend API for OCR processing
            - Extracts Name, Date of Birth, and DL Number
            - Works with various Indian driving license formats
            """)
        else:  # RC
            st.info("""
            👆 Upload RC images (front & back side) to get started.

            **Supported formats:** PNG, JPG, JPEG, BMP, TIFF

            **Multi-image support:** Upload both front and back side of RC for complete extraction!

            **What this app extracts:**
            - **Back Side:** Registration Number, Dates, Chassis/Engine Numbers, Owner Info, Address, Vehicle Class, Fuel Type
            - **Front Side:** Maker's Name, Model, Colour, Body Type, Seating Capacity, Weight, Cubic Capacity, Financier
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
