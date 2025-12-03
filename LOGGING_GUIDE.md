# Logging Guide

Complete guide to production-ready logging in the DL OCR Extractor.

## 📚 Table of Contents

- [Overview](#overview)
- [Quick Start](#quick-start)
- [Logging Levels](#logging-levels)
- [Structured Logging](#structured-logging)
- [Performance Logging](#performance-logging)
- [Request Tracking](#request-tracking)
- [JSON Logging](#json-logging)
- [Log Rotation](#log-rotation)
- [Best Practices](#best-practices)
- [Examples](#examples)

## Overview

The application uses a multi-layered logging approach:

1. **Structured Logging**: Context-rich logs with request IDs and metadata
2. **Performance Logging**: Automatic duration tracking for operations
3. **JSON Logging**: Machine-readable logs for analysis tools
4. **Log Rotation**: Automatic file rotation to prevent disk space issues
5. **Request Tracking**: UUID-based tracking across operations

## Quick Start

### Basic Setup

```python
from logging_config import setup_logging, get_logger

# Setup logging (do this once at application startup)
setup_logging(
    log_level="INFO",
    log_file="logs/app.log",
    use_json=False,  # Set to True for JSON logs
    console_output=True
)

# Get logger for your module
logger = get_logger(__name__)

# Use it
logger.info("Application started")
logger.error("Something went wrong", exc_info=True)
```

### With Request ID

```python
from logging_config import get_request_logger, get_logger
import uuid

logger = get_logger(__name__)

# Create request ID
request_id = str(uuid.uuid4())[:8]

# Get request-aware logger
req_logger = get_request_logger(logger, request_id)

# All logs will include request_id automatically
req_logger.info("Processing image")
req_logger.error("Failed to process")
```

## Logging Levels

Use appropriate log levels:

| Level | When to Use | Example |
|-------|-------------|---------|
| **DEBUG** | Detailed diagnostic info | `logger.debug("Image dimensions: 800x600")` |
| **INFO** | General informational messages | `logger.info("Processing started")` |
| **WARNING** | Warning about potential issues | `logger.warning("Image quality low")` |
| **ERROR** | Error messages | `logger.error("Failed to read file")` |
| **CRITICAL** | Critical failures | `logger.critical("System out of memory")` |

```python
# Debug - detailed info for developers
logger.debug(f"Raw OCR output: {raw_text}")

# Info - normal operations
logger.info(f"[{request_id}] Processing image: {filename}")

# Warning - potential issues
logger.warning(f"[{request_id}] Low confidence score: {confidence}")

# Error - something failed
logger.error(f"[{request_id}] OCR extraction failed", exc_info=True)

# Critical - severe failures
logger.critical(f"[{request_id}] System cannot continue")
```

## Structured Logging

Add context to your logs using `extra` parameter:

```python
logger.info(
    f"[{request_id}] Image processed successfully",
    extra={
        'request_id': request_id,
        'filename': 'dl1.jpg',
        'processing_time_ms': 2534.5,
        'text_regions': 18,
        'confidence': 0.95
    }
)
```

**Output:**
```
2025-12-03 14:30:45 - extractor - INFO - [abc123] - Image processed successfully [2534.5ms]
```

### Helper Functions

```python
from logging_config import log_operation_start, log_operation_success, log_operation_error

# Start
log_operation_start(logger, "image_preprocessing", request_id,
                    filename="dl1.jpg", method="adaptive_threshold")

# Success
log_operation_success(logger, "image_preprocessing", request_id,
                      duration_ms=234.5, text_regions=18)

# Error
try:
    # ... operation ...
except Exception as e:
    log_operation_error(logger, "image_preprocessing", request_id, e,
                       duration_ms=123.4)
```

## Performance Logging

### Using Context Manager

```python
from logging_config import PerformanceLogger

with PerformanceLogger(logger, "image_preprocessing", request_id):
    # Your code here
    preprocess_image(img)
    # Automatically logs start and completion with duration
```

**Output:**
```
INFO - [abc123] Starting: image_preprocessing
INFO - [abc123] Completed: image_preprocessing (234.5ms)
```

### Using Decorator

```python
from logging_config import log_performance

@log_performance("extract_text")
def extract_text(image, request_id=None):
    # Your code here
    return result

# Automatically logs:
# - Function start
# - Function completion with duration
# - Errors if they occur
```

### Manual Performance Tracking

```python
import time

start_time = time.time()
logger.info(f"[{request_id}] Starting OCR extraction")

try:
    result = extractor.extract(image_path)
    duration_ms = (time.time() - start_time) * 1000

    logger.info(
        f"[{request_id}] OCR extraction completed",
        extra={
            'request_id': request_id,
            'duration_ms': duration_ms,
            'text_regions': len(result['extracted_texts'])
        }
    )
except Exception as e:
    duration_ms = (time.time() - start_time) * 1000
    logger.error(
        f"[{request_id}] OCR extraction failed",
        extra={'request_id': request_id, 'duration_ms': duration_ms},
        exc_info=True
    )
```

## Request Tracking

### Generate Request ID

```python
import uuid

# Short UUID (8 characters)
request_id = str(uuid.uuid4())[:8]

# Full UUID
request_id = str(uuid.uuid4())

# Timestamp-based
import time
request_id = f"{int(time.time() * 1000)}"
```

### Pass Request ID Through Call Stack

```python
def process_image(image_path, request_id):
    logger.info(f"[{request_id}] Starting processing")

    # Pass to sub-functions
    preprocessed = preprocess_image(image_path, request_id)
    result = extract_text(preprocessed, request_id)

    return result

def preprocess_image(image_path, request_id):
    logger.info(f"[{request_id}] Preprocessing image")
    # ... code ...

def extract_text(image, request_id):
    logger.info(f"[{request_id}] Extracting text")
    # ... code ...
```

### Use LoggerAdapter for Automatic Request ID

```python
from logging_config import get_request_logger

# Create request-aware logger once
req_logger = get_request_logger(logger, request_id)

# Use throughout your code - request_id added automatically
req_logger.info("Starting processing")
req_logger.info("Preprocessing complete")
req_logger.info("Extraction complete")
```

## JSON Logging

Enable JSON logging for production environments:

```python
from logging_config import setup_logging

setup_logging(
    log_level="INFO",
    log_file="logs/app.json",
    use_json=True,  # Enable JSON output
    console_output=False
)
```

**Output (logs/app.json):**
```json
{
  "timestamp": "2025-12-03T14:30:45.123456",
  "level": "INFO",
  "logger": "extractor",
  "message": "Image processed successfully",
  "module": "extractor",
  "function": "extract",
  "line": 456,
  "request_id": "abc12345",
  "duration_ms": 2534.5,
  "filename": "dl1.jpg",
  "text_regions": 18
}
```

### Benefits of JSON Logging

- Easy parsing with tools (jq, ELK stack, Splunk)
- Structured data for analysis
- Machine-readable
- Query-friendly

### Querying JSON Logs

```bash
# Filter by request_id
cat logs/app.json | jq 'select(.request_id == "abc12345")'

# Get all errors
cat logs/app.json | jq 'select(.level == "ERROR")'

# Calculate average processing time
cat logs/app.json | jq 'select(.duration_ms != null) | .duration_ms' | awk '{sum+=$1; count++} END {print sum/count}'

# Find slow operations (>5000ms)
cat logs/app.json | jq 'select(.duration_ms > 5000)'
```

## Log Rotation

### Automatic Rotation

Logs automatically rotate based on size:

```python
setup_logging(
    log_file="logs/app.log",
    max_bytes=10 * 1024 * 1024,  # 10MB
    backup_count=5               # Keep 5 backup files
)

# Creates:
# logs/app.log        (current)
# logs/app.log.1      (most recent backup)
# logs/app.log.2
# logs/app.log.3
# logs/app.log.4
# logs/app.log.5      (oldest)
```

### Time-Based Rotation

For production, consider time-based rotation:

```python
from logging.handlers import TimedRotatingFileHandler

handler = TimedRotatingFileHandler(
    "logs/app.log",
    when="midnight",    # Rotate at midnight
    interval=1,         # Every 1 day
    backupCount=30      # Keep 30 days
)
```

### Logrotate Configuration (Linux)

Create `/etc/logrotate.d/dl-ocr`:

```
/opt/dl-ocr/logs/*.log {
    daily
    rotate 30
    compress
    delaycompress
    notifempty
    create 0644 dluser dluser
    sharedscripts
    postrotate
        systemctl reload dl-ocr
    endscript
}
```

## Best Practices

### 1. Use Request IDs Everywhere

✅ **Good:**
```python
logger.info(f"[{request_id}] Processing image: {filename}")
logger.info(f"[{request_id}] Extraction completed in {duration}ms")
```

❌ **Bad:**
```python
logger.info(f"Processing image: {filename}")
logger.info("Extraction completed")
```

### 2. Include Context

✅ **Good:**
```python
logger.info(
    f"[{request_id}] Processing completed",
    extra={
        'request_id': request_id,
        'filename': filename,
        'duration_ms': 2534.5,
        'success': True
    }
)
```

❌ **Bad:**
```python
logger.info("Done")
```

### 3. Log Errors with exc_info

✅ **Good:**
```python
try:
    result = process_image(path)
except Exception as e:
    logger.error(
        f"[{request_id}] Processing failed: {e}",
        extra={'request_id': request_id},
        exc_info=True  # Includes full stack trace
    )
```

❌ **Bad:**
```python
except Exception as e:
    logger.error(f"Error: {e}")  # No stack trace
```

### 4. Use Appropriate Levels

✅ **Good:**
```python
logger.debug(f"Intermediate value: {x}")
logger.info(f"Processing started")
logger.warning(f"Unusual condition: {msg}")
logger.error(f"Operation failed: {e}")
```

❌ **Bad:**
```python
logger.info(f"DEBUG: value={x}")  # Use debug level
logger.error("Processing started")  # Not an error
```

### 5. Don't Log Sensitive Data

✅ **Good:**
```python
logger.info(f"User processed DL number: ***{dl_number[-4:]}")
```

❌ **Bad:**
```python
logger.info(f"Full DL number: {dl_number}")  # PII exposure
```

### 6. Log at Boundaries

Log at major boundaries in your code:

```python
def extract(image_path, request_id):
    logger.info(f"[{request_id}] === Starting extraction ===")

    logger.info(f"[{request_id}] 1. Loading image")
    img = load_image(image_path)

    logger.info(f"[{request_id}] 2. Preprocessing")
    preprocessed = preprocess(img)

    logger.info(f"[{request_id}] 3. OCR extraction")
    result = ocr_extract(preprocessed)

    logger.info(f"[{request_id}] === Extraction complete ===")
    return result
```

## Examples

### Complete Example: Streamlit App

```python
from logging_config import setup_logging, get_logger, PerformanceLogger
import uuid

# Setup (once at app startup)
setup_logging(
    log_level="INFO",
    log_file="logs/streamlit_app.log",
    use_json=False,
    console_output=True
)

logger = get_logger(__name__)

def process_upload(uploaded_file):
    # Generate request ID
    request_id = str(uuid.uuid4())[:8]

    logger.info(f"[{request_id}] New upload: {uploaded_file.name}")

    try:
        # Validate
        with PerformanceLogger(logger, "validation", request_id):
            validate_file(uploaded_file)

        # Process
        with PerformanceLogger(logger, "extraction", request_id):
            result = extract_text(uploaded_file, request_id)

        logger.info(
            f"[{request_id}] Upload processed successfully",
            extra={
                'request_id': request_id,
                'filename': uploaded_file.name,
                'text_regions': len(result['texts']),
                'total_time_ms': result['processing_time'] * 1000
            }
        )

        return result

    except Exception as e:
        logger.error(
            f"[{request_id}] Upload processing failed",
            extra={'request_id': request_id, 'filename': uploaded_file.name},
            exc_info=True
        )
        raise
```

### Complete Example: Batch Processing

```python
from logging_config import setup_logging, get_logger, log_performance
import uuid

setup_logging(log_level="INFO", log_file="logs/batch.log")
logger = get_logger(__name__)

@log_performance("process_batch")
def process_batch(image_paths):
    batch_id = str(uuid.uuid4())[:8]
    logger.info(f"[{batch_id}] Starting batch: {len(image_paths)} images")

    results = []
    for idx, path in enumerate(image_paths, 1):
        request_id = f"{batch_id}-{idx}"

        logger.info(f"[{request_id}] Processing {idx}/{len(image_paths)}: {path}")

        try:
            result = process_single_image(path, request_id)
            results.append(result)

            logger.info(
                f"[{request_id}] Success",
                extra={'request_id': request_id, 'image_index': idx}
            )
        except Exception as e:
            logger.error(
                f"[{request_id}] Failed: {e}",
                extra={'request_id': request_id, 'image_index': idx},
                exc_info=True
            )

    logger.info(f"[{batch_id}] Batch complete: {len(results)}/{len(image_paths)} succeeded")
    return results
```

## Environment-Specific Configuration

### Development

```python
from logging_config import setup_development_logging

setup_development_logging(log_dir="logs")
# - DEBUG level
# - Console output enabled
# - Human-readable format
# - Smaller log files
```

### Production

```python
from logging_config import setup_production_logging

setup_production_logging(log_dir="/var/log/dl-ocr")
# - INFO level
# - JSON format
# - No console output
# - Larger log files (50MB)
# - More backups (10 files)
```

### Using Environment Variables

```python
import os
from logging_config import setup_logging

setup_logging(
    log_level=os.getenv('LOG_LEVEL', 'INFO'),
    log_file=os.getenv('LOG_FILE', 'logs/app.log'),
    use_json=os.getenv('LOG_FORMAT', 'text') == 'json',
    console_output=os.getenv('LOG_CONSOLE', 'true').lower() == 'true'
)
```

## Monitoring and Alerting

### Log Analysis Commands

```bash
# Count log levels
cat logs/app.log | grep -oP '(DEBUG|INFO|WARNING|ERROR|CRITICAL)' | sort | uniq -c

# Find errors in last hour
find logs -name "*.log" -mmin -60 -exec grep ERROR {} \;

# Get processing times
grep "duration_ms" logs/app.log | grep -oP 'duration_ms":\K[0-9.]+'

# Find slow requests (>5000ms)
grep "duration_ms" logs/app.log | awk '$NF > 5000'
```

### Integration with Monitoring Tools

**ELK Stack:**
```yaml
filebeat.inputs:
  - type: log
    enabled: true
    paths:
      - /opt/dl-ocr/logs/*.json
    json.keys_under_root: true
```

**Grafana Loki:**
```yaml
scrape_configs:
  - job_name: dl-ocr
    static_configs:
      - targets:
          - localhost
        labels:
          job: dl-ocr
          __path__: /opt/dl-ocr/logs/*.log
```

## Summary

**Key Takeaways:**

1. ✅ Always use request IDs for tracking
2. ✅ Include context with `extra` parameter
3. ✅ Log at appropriate levels
4. ✅ Use performance logging for operations
5. ✅ Enable JSON logging in production
6. ✅ Configure log rotation
7. ✅ Never log sensitive data
8. ✅ Log errors with `exc_info=True`

**Files:**
- [logging_config.py](logging_config.py) - Main logging configuration
- [app_streamlit.py](app_streamlit.py) - Streamlit app with logging
- [config.py](config.py) - Configuration management

For more information, see [PRODUCTION_IMPROVEMENTS.md](PRODUCTION_IMPROVEMENTS.md).
