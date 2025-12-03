# Driving License OCR Extractor

Production-ready OCR system for extracting structured data from Indian driving license images using EasyOCR.

## Features

- ✅ **Web Interface**: User-friendly Streamlit app for easy image upload and extraction
- ✅ **High Accuracy**: Extracts name, date of birth, and driving license number
- ✅ **No Tesseract Required**: Uses EasyOCR for better cross-platform compatibility
- ✅ **Batch Processing**: Process multiple images efficiently via CLI
- ✅ **CSV Export**: Export results to CSV for easy analysis
- ✅ **Production Ready**: Comprehensive logging, error handling, and validation
- ✅ **Modular Architecture**: Clean, maintainable codebase

## Installation

### Prerequisites

- Python 3.8+
- 2GB+ RAM recommended
- ~100MB disk space for EasyOCR models (downloaded on first run)

### Setup

```bash
# Clone the repository
git clone <repo-url>
cd dl

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## Quick Start

### Web Interface (Streamlit)

The easiest way to use the OCR extractor is through the web interface:

```bash
streamlit run app_streamlit.py
```

Then open your browser to `http://localhost:8501` and upload a driving license image!

**Features:**
- 🎨 User-friendly web interface
- 📤 Drag & drop image upload
- 📊 Real-time extraction results
- 🖼️ Bounding box visualization
- 📱 Mobile-friendly responsive design

### Single Image Processing (CLI)

```bash
python3 run_easyocr.py input/dl1.jpg
```

**Output:**
```
Name:                   Ashraf Ali
Date of Birth:          20-12-1987
Driving License Number: AN0120130003278
```

### Batch Processing with CSV Export

```bash
python3 process_and_save_csv.py input/ results.csv
```

**Output CSV:**
```csv
image_name,name,dob,driving_license_number,processing_time_sec
dl1.jpg,Ashraf Ali,20-12-1987,AN0120130003278,2.69
dl2.jpeg,Ramachandhiran,03-10-1983,TN3420080003680,11.24
```

## Project Structure

```
dl/
├── src/                          # Source code
│   ├── core/                     # Core extraction logic
│   ├── utils/                    # Utility functions
│   │   ├── logger.py            # Logging utilities
│   │   └── validators.py        # Input validation
│   └── config.py                # Configuration settings
├── input/                        # Input images
├── output/                       # Extracted data
│   ├── annotated/               # Images with bounding boxes
│   └── debug/                   # Debug/preprocessing images
├── logs/                         # Application logs
├── tests/                        # Unit tests
├── extractor.py                 # Main extractor class
├── app_streamlit.py             # Streamlit web interface
├── main.py                      # CLI interface
├── run_easyocr.py              # Simple extraction script
├── batch_process_to_csv.py     # Batch processor
└── requirements.txt             # Python dependencies
```

## Configuration

Edit `src/config.py` to customize:

```python
# OCR Settings
OCRConfig.UPSCALE_FACTOR = 2.0          # Image upscaling
OCRConfig.MIN_CONFIDENCE = 70            # Confidence threshold
OCRConfig.ENABLE_VISUALIZATION = True    # Save annotated images

# Processing
ProcessingConfig.MAX_WORKERS = 4         # Parallel workers
ProcessingConfig.TIMEOUT_SECONDS = 300   # Per-image timeout

# Logging
LogConfig.LEVEL = 'INFO'                 # Log level
```

## API Usage

```python
from extractor import DrivingLicenseExtractor

# Initialize extractor
extractor = DrivingLicenseExtractor(
    enable_visualization=True,
    output_dir="output",
    use_easyocr=True
)

# Extract from single image
result = extractor.extract("input/dl1.jpg")

# Access structured fields
name = result['structured_fields']['name']
dob = result['structured_fields']['dob']
dl_number = result['structured_fields']['driving_license_number']

print(f"Name: {name}")
print(f"DOB: {dob}")
print(f"DL Number: {dl_number}")
```

## Output Format

### JSON Output
```json
{
  "image_path": "input/dl1.jpg",
  "structured_fields": {
    "name": "Ashraf Ali",
    "dob": "20-12-1987",
    "driving_license_number": "AN0120130003278"
  },
  "total_text_regions": 18,
  "preprocessing_method": "sharpened_region_based",
  "processing_time": 2.69
}
```

### CSV Output
```csv
image_name,name,dob,driving_license_number,processing_time_sec,status,error_message
dl1.jpg,Ashraf Ali,20-12-1987,AN0120130003278,2.69,success,
```

## Performance

- **Average Processing Time**: 2-25 seconds per image (CPU)
- **Accuracy**: ~85-95% on good quality images
- **Supported Formats**: JPG, JPEG, PNG, BMP, TIFF

## Troubleshooting

### Issue: "No module named 'easyocr'"
```bash
pip install easyocr
```

### Issue: First run is slow
EasyOCR downloads language models (~100MB) on first run. Subsequent runs are faster.

### Issue: Low accuracy
- Ensure images are clear and well-lit
- Try higher resolution images
- Check `output/debug/` for preprocessing results

### Issue: Memory errors
- Reduce `UPSCALE_FACTOR` in config
- Process fewer images at once
- Close other applications

## Logging

Logs are saved to `logs/dl_extractor.log` with automatic rotation:
- Max size: 10MB per log file
- Backup count: 5 files
- Format: `timestamp - logger - level - message`

View logs:
```bash
tail -f logs/dl_extractor.log
```

## Testing

```bash
# Run tests
pytest tests/

# With coverage
pytest --cov=src tests/
```

## Optimization Tips

1. **GPU Acceleration**: Set `EASYOCR_GPU = True` in config if GPU available
2. **Batch Processing**: Use `process_and_save_csv.py` for multiple images
3. **Disable Visualization**: Set `ENABLE_VISUALIZATION = False` for faster processing
4. **Adjust Confidence**: Lower `MIN_CONFIDENCE` for difficult images

## Known Limitations

- Works best with Indian driving licenses
- Requires clear, well-lit images
- May struggle with damaged or low-quality images
- Name extraction accuracy depends on OCR quality

## Contributing

1. Fork the repository
2. Create feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open Pull Request

## License

MIT License - see LICENSE file for details

## Support

For issues and questions:
- GitHub Issues: [Link]
- Email: support@example.com
- Documentation: [Link]

## Changelog

### v1.0.0 (2025-12-02)
- Initial release
- EasyOCR integration
- Improved name extraction with original_text prioritization
- Batch processing with CSV export
- Production-ready logging and error handling
