# Terminal Logging Configuration

## Summary

The extractor module logs to **both terminal and file** with different formats for readability.

---

## 📝 Logging Destinations

### 1. **File Logging** (`logs/extractor.log`)

**Format:** Detailed with timestamp
```
2025-12-03 15:27:40 - extractor - INFO - Initializing EasyOCR...
2025-12-03 15:27:42 - extractor - INFO - EasyOCR initialized successfully.
```

**Use for:**
- Debugging
- Audit trail
- Long-term storage
- Detailed analysis

### 2. **Terminal Logging** (Console/stdout)

**Format:** Simple and clean
```
INFO: Initializing EasyOCR...
INFO: EasyOCR initialized successfully.
```

**Use for:**
- Real-time monitoring
- Quick feedback
- Development
- CI/CD pipelines

---

## 🔧 How It Works

### In `extractor.py`:

```python
import logging
from pathlib import Path

# Setup logging for extractor module
Path('logs').mkdir(exist_ok=True)

extractor_logger = logging.getLogger('extractor')
extractor_logger.setLevel(logging.INFO)
extractor_logger.propagate = False

if not extractor_logger.handlers:
    # File handler - detailed format
    file_handler = logging.FileHandler('logs/extractor.log', mode='a')
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    )
    extractor_logger.addHandler(file_handler)

    # Console handler - simple format
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter('%(levelname)s: %(message)s')
    )
    extractor_logger.addHandler(console_handler)

logger = extractor_logger
```

---

## 💻 Terminal Output Examples

### Running Batch Processing

```bash
$ python3 batch_process_to_csv.py input/ results.csv

# You'll see:
INFO: Initializing EasyOCR (this may take a moment on first run)...
INFO: EasyOCR initialized successfully.

# Plus the script's print() statements:
Found 5 image(s) in input
==========================================
Processing 1/5: dl1.jpg
✓ Name: John Doe
✓ DOB: 01-01-1990
✓ DL: DL1234567890
...
```

### Running Main Script

```bash
$ python3 main.py input/dl1.jpg

# You'll see:
Processing: input/dl1.jpg
------------------------------------------------------------
INFO: Initializing EasyOCR...
INFO: EasyOCR initialized successfully.
✓ Successfully extracted 18 text regions
✓ Best preprocessing method: adaptive_threshold
✓ JSON output saved to: output/dl1_extracted.json
```

### Running Streamlit App

```bash
$ streamlit run app_streamlit.py

# Terminal shows:
  You can now view your Streamlit app in your browser.
  Local URL: http://localhost:8501

# Extractor logs go to logs/extractor.log
# Streamlit logs go to logs/streamlit.log
```

---

## 📊 Log Comparison

### Same Event, Different Outputs:

**Terminal (Console):**
```
INFO: EasyOCR initialized successfully.
```

**File (extractor.log):**
```
2025-12-03 15:27:42,837 - extractor - INFO - EasyOCR initialized successfully.
```

### Why Different Formats?

| Aspect | Terminal | File |
|--------|----------|------|
| **Purpose** | Quick feedback | Detailed records |
| **Format** | Simple | Full details |
| **Timestamp** | Not needed | Essential |
| **Logger name** | Not needed | Important |
| **Use case** | Real-time viewing | Debugging, audit |

---

## 🎯 Log Levels

### What You'll See in Terminal:

```bash
# INFO level (default)
INFO: Processing image...
INFO: Extracted 18 text regions
INFO: Found name: John Doe

# WARNING level
WARNING: PaddleOCR not available

# ERROR level (if something fails)
ERROR: Failed to read image: file not found
```

### Changing Log Level:

```python
# In extractor.py (line 27)
extractor_logger.setLevel(logging.DEBUG)  # Show DEBUG messages

# Or
extractor_logger.setLevel(logging.WARNING)  # Only WARNING and above
```

---

## 🔍 Troubleshooting

### Issue: Not seeing logs in terminal

**Check 1: Is the logger initialized?**
```python
from extractor import logger
print(logger.handlers)  # Should show [FileHandler, StreamHandler]
```

**Check 2: Is the log level correct?**
```python
print(logger.level)  # Should be 20 (INFO)
```

**Check 3: Are logs going to file instead?**
```bash
tail -f logs/extractor.log
```

### Issue: Too much output in terminal

**Solution 1: Suppress console output**
```python
# In extractor.py, remove console handler
# Comment out lines 40-44
```

**Solution 2: Increase log level**
```python
# Only show warnings and errors
extractor_logger.setLevel(logging.WARNING)
```

### Issue: Logs showing duplicate entries

**Cause:** Logger initialized multiple times

**Solution:** Already handled with `if not extractor_logger.handlers:`

---

## 📁 Where Logs Go

### Batch Processing

```bash
python3 batch_process_to_csv.py input/ results.csv
```

**Terminal:**
- Script's `print()` statements
- Logger's INFO/WARNING/ERROR messages

**File (`logs/extractor.log`):**
- All logger messages with full details

### Streamlit App

```bash
streamlit run app_streamlit.py
```

**Terminal:**
- Streamlit's startup messages
- NO extractor logs (by design)

**Files:**
- `logs/streamlit.log` - Web app logs
- `logs/extractor.log` - OCR processing logs

### Why Separate for Streamlit?

To avoid clutter in the Streamlit UI:
- Web logs: User actions, requests → `streamlit.log`
- OCR logs: Processing details → `extractor.log`
- Terminal: Streamlit UI messages only

---

## 🎨 Customization

### Change Terminal Format

```python
# In extractor.py, line 42
console_handler.setFormatter(
    # From:
    logging.Formatter('%(levelname)s: %(message)s')

    # To (with timestamp):
    logging.Formatter('%(asctime)s - %(levelname)s: %(message)s')

    # To (minimal):
    logging.Formatter('%(message)s')
)
```

### Add Color (Optional)

Install colorlog:
```bash
pip install colorlog
```

Update extractor.py:
```python
import colorlog

console_handler = logging.StreamHandler()
console_handler.setFormatter(colorlog.ColoredFormatter(
    '%(log_color)s%(levelname)s: %(message)s',
    log_colors={
        'DEBUG': 'cyan',
        'INFO': 'green',
        'WARNING': 'yellow',
        'ERROR': 'red',
        'CRITICAL': 'red,bg_white',
    }
))
```

Result:
```bash
INFO: Initializing EasyOCR...  # Green
WARNING: PaddleOCR not available  # Yellow
ERROR: Failed to process  # Red
```

---

## 📋 Summary

### Current Behavior ✅

| Script | Terminal Output | File Output |
|--------|-----------------|-------------|
| **batch_process_to_csv.py** | `print()` + logger messages | `logs/extractor.log` |
| **main.py** | `print()` + logger messages | `logs/extractor.log` |
| **app_streamlit.py** | Streamlit UI only | `logs/streamlit.log` + `logs/extractor.log` |

### Log Formats

**Terminal:**
```
INFO: Message here
WARNING: Warning here
ERROR: Error here
```

**File:**
```
2025-12-03 15:27:42 - extractor - INFO - Message here
2025-12-03 15:27:43 - extractor - WARNING - Warning here
2025-12-03 15:27:44 - extractor - ERROR - Error here
```

### Key Points

✅ **Logging works in both terminal and file**
✅ **Terminal format is simple and clean**
✅ **File format is detailed with timestamps**
✅ **No duplicate log entries**
✅ **Thread-safe**
✅ **Production-ready**

---

## 🚀 Quick Test

Test that logging works:

```bash
# Test 1: Direct import
python3 -c "from extractor import logger; logger.info('Test message')"
# Expected output: INFO: Test message

# Test 2: Check log file
tail -1 logs/extractor.log
# Expected: 2025-12-03 ... - extractor - INFO - Test message

# Test 3: Run batch script
python3 batch_process_to_csv.py input/ test.csv
# Expected: See INFO messages in terminal + logs/extractor.log
```

---

**Your logging is now working in both terminal and file!** ✅

**Terminal:** Simple format for quick viewing
**File:** Detailed format for debugging and audit

---

**Last Updated:** 2025-12-03
**Logging Destinations:** Terminal + `logs/extractor.log`
**Format:** Simple (terminal), Detailed (file)
