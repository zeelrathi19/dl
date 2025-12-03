# Logging Setup - Separate Log Files

## Overview

The application now uses **separate log files** for different components, making it easier to debug and monitor specific parts of the system.

## Log Files

### 📄 `logs/streamlit.log`
**What:** Streamlit web application logs
**Contains:**
- User upload requests
- Request IDs for tracking
- File validation events
- Processing status (start, success, failure)
- User-facing errors
- Web UI interactions

**Example:**
```
2025-12-03 15:30:45 - streamlit_app - INFO - [abc12345] - New upload: dl1.jpg
2025-12-03 15:30:45 - streamlit_app - INFO - [abc12345] - File validation passed (2.3MB, 1200x800)
2025-12-03 15:30:45 - streamlit_app - INFO - [abc12345] - Starting OCR extraction
2025-12-03 15:30:48 - streamlit_app - INFO - [abc12345] - Extraction successful: time=2534.5ms
```

### 📄 `logs/extractor.log`
**What:** Core OCR extractor logs (including terminal output)
**Contains:**
- EasyOCR initialization
- Image preprocessing steps
- OCR engine operations
- Text extraction results
- All print statements from extractor.py
- Processing performance metrics
- Debug information

**Example:**
```
2025-12-03 15:30:45 - extractor - INFO - Initializing EasyOCR (this may take a moment on first run)...
2025-12-03 15:30:46 - extractor - INFO - EasyOCR initialized successfully.
2025-12-03 15:30:47 - extractor - INFO - Processing image: input/dl1.jpg
2025-12-03 15:30:48 - extractor - INFO - Extracted 18 text regions
```

## File Locations

```
dl/
└── logs/
    ├── streamlit.log    # Web app logs
    └── extractor.log    # Extractor + terminal output
```

## How It Works

### Streamlit App ([app_streamlit.py](app_streamlit.py))

```python
# Separate logger for Streamlit
streamlit_logger = logging.getLogger('streamlit_app')
streamlit_logger.propagate = False  # Don't propagate to root

# File handler -> logs/streamlit.log
streamlit_handler = logging.FileHandler('logs/streamlit.log', mode='a')
streamlit_logger.addHandler(streamlit_handler)

# Use it
logger = streamlit_logger
logger.info(f"[{request_id}] Processing uploaded file")
```

### Extractor ([extractor.py](extractor.py))

```python
# Separate logger for extractor
extractor_logger = logging.getLogger('extractor')
extractor_logger.propagate = False  # Don't propagate to root

# File handler -> logs/extractor.log
file_handler = logging.FileHandler('logs/extractor.log', mode='a')
extractor_logger.addHandler(file_handler)

# Console handler -> terminal output
console_handler = logging.StreamHandler()
extractor_logger.addHandler(console_handler)

# Use it
logger = extractor_logger
logger.info("EasyOCR initialized successfully")
```

## Configuration

### Environment Variable

In `.env` file:

```bash
# Enable console output for Streamlit logs (optional)
LOG_CONSOLE=false  # Set to true for debugging
```

**When `LOG_CONSOLE=true`:**
- Streamlit logs go to BOTH `logs/streamlit.log` AND console
- Useful for development/debugging

**When `LOG_CONSOLE=false` (default):**
- Streamlit logs go ONLY to `logs/streamlit.log`
- Cleaner output, recommended for production

### Extractor Logs

The extractor always outputs to:
1. **File:** `logs/extractor.log`
2. **Console:** Terminal (stdout)

This is intentional because:
- Terminal output shows real-time progress
- File log provides persistent record
- Useful for both interactive and batch processing

## Usage Examples

### View Streamlit Logs

```bash
# Real-time monitoring
tail -f logs/streamlit.log

# View recent logs
tail -100 logs/streamlit.log

# Search for specific request
grep "abc12345" logs/streamlit.log

# Count uploads today
grep "$(date +%Y-%m-%d)" logs/streamlit.log | grep "New upload" | wc -l
```

### View Extractor Logs

```bash
# Real-time monitoring
tail -f logs/extractor.log

# View initialization logs
head -20 logs/extractor.log

# Search for errors
grep "ERROR" logs/extractor.log

# Check processing times
grep "Extraction completed" logs/extractor.log
```

### View Both Logs

```bash
# Monitor both in parallel (split terminal)
tail -f logs/streamlit.log &
tail -f logs/extractor.log

# Or use multitail (if installed)
multitail logs/streamlit.log logs/extractor.log
```

### Track a Single Request

```bash
# User uploads a file and gets request_id: abc12345

# See Streamlit handling
grep "abc12345" logs/streamlit.log

# See extraction processing
# (Extractor doesn't have request_id yet, but you can correlate by time)
grep "2025-12-03 15:30" logs/extractor.log
```

## Log Rotation

Logs are automatically managed to prevent disk space issues:

### Current Behavior

- **Mode:** Append (`mode='a'`)
- **No automatic rotation** (logs keep growing)

### Recommended: Add Log Rotation

Update the logging setup to use rotating file handlers:

```python
from logging.handlers import RotatingFileHandler

# Streamlit logs (max 10MB, 5 backups)
streamlit_handler = RotatingFileHandler(
    'logs/streamlit.log',
    maxBytes=10 * 1024 * 1024,  # 10MB
    backupCount=5
)

# Extractor logs (max 50MB, 10 backups)
file_handler = RotatingFileHandler(
    'logs/extractor.log',
    maxBytes=50 * 1024 * 1024,  # 50MB
    backupCount=10
)
```

This creates:
```
logs/
├── streamlit.log       # Current
├── streamlit.log.1     # Most recent backup
├── streamlit.log.2
...
├── extractor.log       # Current
├── extractor.log.1
...
```

## Benefits of Separate Log Files

### ✅ Easier Debugging

**Problem:** "Web app is slow"
**Solution:** Check `streamlit.log` for upload issues, check `extractor.log` for OCR slowness

### ✅ Focused Monitoring

**Web team:** Monitor `streamlit.log` for user issues
**ML team:** Monitor `extractor.log` for OCR accuracy

### ✅ Reduced Noise

**Streamlit logs:** User-focused, clean
**Extractor logs:** Technical details, verbose

### ✅ Better Performance Analysis

```bash
# Web app performance
grep "Extraction successful" logs/streamlit.log | grep -oP "time=\K[0-9.]+"

# OCR performance
grep "text regions" logs/extractor.log
```

### ✅ Independent Scaling

- Rotate `streamlit.log` daily (user activity logs)
- Rotate `extractor.log` by size (verbose processing logs)

## Integration with Monitoring Tools

### Filebeat (ELK Stack)

```yaml
filebeat.inputs:
  - type: log
    enabled: true
    paths:
      - /opt/dl-ocr/logs/streamlit.log
    fields:
      app_component: streamlit

  - type: log
    enabled: true
    paths:
      - /opt/dl-ocr/logs/extractor.log
    fields:
      app_component: extractor
```

### Grafana Loki

```yaml
scrape_configs:
  - job_name: streamlit
    static_configs:
      - targets:
          - localhost
        labels:
          app: dl-ocr
          component: streamlit
          __path__: /opt/dl-ocr/logs/streamlit.log

  - job_name: extractor
    static_configs:
      - targets:
          - localhost
        labels:
          app: dl-ocr
          component: extractor
          __path__: /opt/dl-ocr/logs/extractor.log
```

## Troubleshooting

### Issue: Logs not being created

**Solution:**
```bash
# Check logs directory exists
ls -la logs/

# Create if missing
mkdir -p logs

# Check permissions
chmod 755 logs
```

### Issue: Duplicate log entries

**Cause:** Logger propagation enabled
**Solution:** Already fixed with `logger.propagate = False`

### Issue: Console too verbose

**Solution:**
```bash
# Disable console output for Streamlit
export LOG_CONSOLE=false

# Or in .env
LOG_CONSOLE=false
```

### Issue: Can't find specific request

**Streamlit has request_id, extractor doesn't yet:**

Short-term: Correlate by timestamp
```bash
# Find request time in streamlit.log
grep "abc12345" logs/streamlit.log | head -1
# Shows: 2025-12-03 15:30:45

# Check extractor at same time
grep "2025-12-03 15:30" logs/extractor.log
```

Long-term: Add request_id to extractor
```python
# Pass request_id from Streamlit to extractor
result = extractor.extract(image_path, request_id=request_id)
```

## Summary

✅ **Two separate log files:**
- `logs/streamlit.log` - Web app logs with request tracking
- `logs/extractor.log` - OCR processing logs + terminal output

✅ **Benefits:**
- Easier debugging
- Focused monitoring
- Reduced noise
- Better performance analysis

✅ **Configuration:**
- Set `LOG_CONSOLE=true` in `.env` for console output (Streamlit only)
- Extractor always outputs to both file and console

✅ **Next steps:**
- Add log rotation (RotatingFileHandler)
- Pass request_id to extractor for better correlation
- Integrate with monitoring tools (Grafana, ELK)

---

**Files modified:**
- [app_streamlit.py](app_streamlit.py) - Separate Streamlit logger
- [extractor.py](extractor.py) - Separate extractor logger + console output
- [.env.example](.env.example) - Documented log file locations

**See also:**
- [LOGGING_GUIDE.md](LOGGING_GUIDE.md) - Comprehensive logging guide
- [PRODUCTION_COMPLETE.md](PRODUCTION_COMPLETE.md) - Production readiness summary
