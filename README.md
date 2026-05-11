# Driving License OCR Extractor

An end-to-end document intelligence system that extracts structured information from Indian Driving License (DL) and Vehicle Registration Certificate (RC) images using a dual-OCR pipeline with advanced image preprocessing.

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![EasyOCR](https://img.shields.io/badge/EasyOCR-1.7%2B-green)
![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688)
![Streamlit](https://img.shields.io/badge/Streamlit-Web%20App-FF4B4B)
![OpenCV](https://img.shields.io/badge/OpenCV-4.8%2B-red)

---

## Overview

This project solves a real-world document digitization problem: automatically reading and extracting key fields from photos of Indian government-issued documents. It handles varying image quality, lighting conditions, and document formats across all Indian states.

**Extracted Fields:**

| Document | Fields |
|----------|--------|
| Driving License | Name, Date of Birth, DL Number |
| RC (Back Side) | Registration Number, Owner Name, Chassis No., Engine No., Address, Vehicle Class, Fuel Type |
| RC (Front Side) | Maker, Model, Colour, Body Type, Seating Capacity, Manufacturing Date |

---

## Architecture

```
Input Image (DL / RC photo)
         │
         ▼
┌─────────────────────┐
│  Image Preprocessing │  ← OpenCV: grayscale, denoise, upscale (2x),
│      (OpenCV)        │    adaptive thresholding, deskew
└─────────┬───────────┘
          │
    ┌─────┴──────┐
    ▼            ▼
┌────────┐  ┌──────────┐
│EasyOCR │  │Tesseract │  ← Dual-engine OCR for higher recall
│  (DL)  │  │  (PSM)   │
└────────┘  └──────────┘
    │            │
    └─────┬──────┘
          ▼
┌──────────────────────┐
│  Text Parsing &       │  ← Regex + heuristics to extract structured
│  Field Extraction     │    fields from raw OCR output
└──────────┬───────────┘
           ▼
   Structured JSON Output
```

---

## Features

- **Dual OCR engines** — EasyOCR (deep learning) + Tesseract running in parallel for maximum accuracy
- **Multi-state support** — tested on DL images from 20+ Indian states (Gujarat, Maharashtra, Delhi, Rajasthan, Punjab, Tamil Nadu, etc.)
- **Three usage modes** — CLI for scripting, Streamlit web UI for demos, FastAPI backend for production
- **Concurrent processing** — thread-safe extractor pool handles multiple simultaneous users (configurable pool size)
- **Batch processing** — process entire directories of images in one command
- **Annotated output** — saves bounding box visualizations for debugging and validation
- **Configurable pipeline** — all settings (confidence threshold, GPU, pool size, upscale factor) via environment variables

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| OCR Engines | EasyOCR, Tesseract (pytesseract) |
| Image Processing | OpenCV, Pillow |
| Web App | Streamlit |
| REST API | FastAPI, Uvicorn |
| Data Validation | Pydantic |
| Packaging | Hatchling (pyproject.toml) |

---

## Project Structure

```
dl/
├── main.py                  # CLI entry point
├── api.py                   # FastAPI REST API (DL + RC endpoints)
├── app_streamlit.py         # Streamlit web application
├── app_streamlit_api.py     # Streamlit app (API-backed variant)
├── batch_process_to_csv.py  # Batch processing with CSV export
├── config.py                # Centralized config (env-based)
├── extractor.py             # Backward-compat shim
├── logging_config.py        # Logging setup
├── pyproject.toml           # Project metadata and dependencies
├── .env.example             # Environment variable reference
├── input/                   # Sample DL/RC images (20+ states)
└── .streamlit/
    └── config.toml          # Streamlit theme config
```

---

## Installation

**Prerequisites:** Python 3.8+, [Tesseract OCR](https://github.com/tesseract-ocr/tesseract)

```bash
# Clone the repository
git clone https://github.com/zeelrathi19/dl.git
cd dl

# Install dependencies
pip install easyocr pytesseract opencv-python Pillow numpy fastapi uvicorn streamlit python-dotenv

# Copy environment config
cp .env.example .env
```

> On Windows, install Tesseract from [UB Mannheim builds](https://github.com/UB-Mannheim/tesseract/wiki) and add it to PATH.

---

## Usage

### 1. Command Line

```bash
# Single image
python main.py input/dl_gujarat.jpeg

# Single image without visualization
python main.py input/dl_maharashtra.jpeg --no-viz

# Batch process an entire directory
python main.py --batch input/
```

### 2. Streamlit Web App

```bash
streamlit run app_streamlit.py
```

Opens at `http://localhost:8501` — upload any DL or RC image and click **Extract Information**.

### 3. FastAPI REST API

```bash
python api.py
# API running at http://localhost:8000
# Interactive docs at http://localhost:8000/docs
```

**Extract from a DL:**
```bash
curl -X POST "http://localhost:8000/extract" \
  -F "file=@input/dl_gujarat.jpeg" \
  -F "doc_type=DL"
```

**Response:**
```json
{
  "request_id": "a1b2c3d4",
  "doc_type": "DL",
  "name": "RAHUL SHARMA",
  "dob": "15/08/1995",
  "driving_license_number": "GJ01 20150012345",
  "processing_time": 2.3,
  "success": true
}
```

**Batch endpoint:**
```bash
curl -X POST "http://localhost:8000/extract/batch" \
  -F "files=@dl1.jpg" -F "files=@dl2.jpg" \
  -F "doc_type=DL"
```

---

## Configuration

All settings are controlled via environment variables (copy `.env.example` to `.env`):

| Variable | Default | Description |
|----------|---------|-------------|
| `USE_EASYOCR` | `true` | Enable EasyOCR engine |
| `EASYOCR_GPU` | `false` | Use GPU for EasyOCR (set `true` if CUDA available) |
| `MIN_CONFIDENCE` | `70` | Minimum OCR confidence threshold (%) |
| `UPSCALE_FACTOR` | `2.0` | Image upscaling before OCR |
| `EXTRACTOR_POOL_SIZE` | `3` | Concurrent users (each ~1.5GB RAM) |
| `MAX_FILE_SIZE_MB` | `10` | Max upload size |
| `SAVE_PREPROCESSING_STEPS` | `false` | Save debug images of each preprocessing step |

---

## Sample Results

The `input/` directory contains test images covering:

- 20+ Indian state DL formats (Gujarat, Maharashtra, Delhi, Rajasthan, Punjab, Tamil Nadu, Himachal Pradesh, Uttarakhand, West Bengal, and more)
- Various image qualities and orientations
- Both DL and RC document types

Processed outputs (JSON + annotated images) are saved to `output/`.

---

## License

MIT License
