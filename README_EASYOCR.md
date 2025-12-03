# Driving License OCR Extractor (EasyOCR Only)

Extract **Name**, **Date of Birth**, and **Driving License Number** from Indian driving license images using EasyOCR.

## Setup

### 1. Install Dependencies

```bash
# Install required packages
pip install numpy opencv-python Pillow easyocr
```

**Note:** EasyOCR will download language models on first run (~100MB). This happens automatically.

## Usage

### Simple Extraction (EasyOCR Only)

```bash
python3 run_easyocr.py input/dl1.jpg
```

### Output

The script extracts three key fields:

```json
{
  "name": "Ashraf Ali",
  "dob": "20-12-1987",
  "driving_license_number": "AN0120130003278"
}
```

**Output Files:**
- `output.json` - Simplified output with name, DOB, and DL number
- `output/<filename>_extracted.json` - Full detailed extraction data
- `output/annotated/<filename>_annotated.jpg` - Image with bounding boxes

## Example

```bash
# Process a driving license image
python3 run_easyocr.py input/dl1.jpg

# Output:
# Name:                   Ashraf Ali
# Date of Birth:          20-12-1987
# Driving License Number: AN0120130003278
```

## Features

- ✅ No Tesseract installation required
- ✅ Uses EasyOCR for text detection and recognition
- ✅ Extracts structured fields (name, DOB, DL number)
- ✅ Saves annotated images with bounding boxes
- ✅ Works on macOS, Linux, and Windows

## Troubleshooting

**Issue:** "No module named 'easyocr'"
```bash
pip install easyocr
```

**Issue:** First run is slow
- EasyOCR downloads language models on first run (~100MB)
- Subsequent runs will be faster

**Issue:** Memory error
- EasyOCR requires ~2GB RAM
- Try reducing image size or closing other applications
