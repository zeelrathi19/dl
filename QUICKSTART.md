# Quick Start Guide

## Running the Streamlit Web Application

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Start the Web App

```bash
streamlit run app_streamlit.py
```

The app will automatically open in your browser at `http://localhost:8501`

### 3. Using the App

1. **Upload Image**: Click "Browse files" or drag & drop a driving license image
2. **Extract**: Click the "🔍 Extract Information" button
3. **View Results**: See the extracted Name, DOB, and DL Number displayed

### 4. Features

- **Real-time Processing**: Instant OCR extraction from uploaded images
- **Visual Feedback**: See bounding boxes around detected text regions
- **Multiple Format Support**: JPG, JPEG, PNG, BMP, TIFF
- **Detailed Metadata**: View preprocessing method, PSM mode, and text regions count

### 5. Tips for Best Results

- Use clear, well-lit images
- Ensure the driving license is flat and not folded
- Higher resolution images work better
- Avoid blurry or damaged licenses

## Alternative: Command Line Usage

### Single Image

```bash
python3 run_easyocr.py input/dl1.jpg
```

### Batch Processing

```bash
python3 batch_process_to_csv.py input/ output_results.csv
```

## Troubleshooting

### Port Already in Use

If port 8501 is already in use, specify a different port:

```bash
streamlit run app_streamlit.py --server.port 8502
```

### First Run is Slow

EasyOCR downloads language models (~100MB) on first run. Subsequent runs will be much faster.

### Memory Issues

If you encounter memory errors:
- Close other applications
- Use smaller images
- Restart the Streamlit app

## Configuration

The app uses default settings from `extractor.py`. To customize:

1. Edit preprocessing parameters in `extractor.py`
2. Adjust confidence thresholds
3. Enable/disable debug output

## Need Help?

- Check the main [README.md](README.md) for detailed documentation
- View logs in `logs/streamlit_app.log`
- Review debug output in `output/debug/` directory
