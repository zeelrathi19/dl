# Testing Concurrent Processing Implementation

## Overview

This guide shows you how to **verify** that the extractor pool is working and handling multiple users simultaneously.

---

## 🧪 Quick Test Methods

### Method 1: Monitor Logs (Easiest) ✅

**Step 1: Start Streamlit with log monitoring**

```bash
# Terminal 1: Start Streamlit
streamlit run app_streamlit.py

# Terminal 2: Monitor logs in real-time
tail -f logs/streamlit.log | grep -E "pool|extractor|Processing"
```

**Step 2: Open 3 browser tabs and upload images simultaneously**

```
Tab 1: http://localhost:8501 → Upload dl1.jpg
Tab 2: http://localhost:8501 → Upload dl2.jpg
Tab 3: http://localhost:8501 → Upload dl3.jpg
```

**Step 3: Check the logs**

**What you should see (Concurrent):**
```
2025-12-03 15:30:45 - [req1] Waiting for available extractor...
2025-12-03 15:30:45 - [req2] Waiting for available extractor...
2025-12-03 15:30:45 - [req3] Waiting for available extractor...
2025-12-03 15:30:45 - [req1] Got extractor from pool
2025-12-03 15:30:45 - [req2] Got extractor from pool
2025-12-03 15:30:45 - [req3] Got extractor from pool
2025-12-03 15:30:48 - [req1] Processing completed (2.8s)
2025-12-03 15:30:48 - [req2] Processing completed (2.9s)
2025-12-03 15:30:48 - [req3] Processing completed (3.0s)
```

**Key Indicators:**
- ✅ All 3 requests get extractors at ~same timestamp (15:30:45)
- ✅ All 3 complete at ~same time (15:30:48)
- ✅ Total time: ~3 seconds (not 9 seconds!)

**What you'd see if NOT concurrent (Sequential):**
```
2025-12-03 15:30:45 - [req1] Got extractor from pool
2025-12-03 15:30:48 - [req1] Processing completed (3.0s)
2025-12-03 15:30:48 - [req2] Got extractor from pool
2025-12-03 15:30:51 - [req2] Processing completed (3.0s)
2025-12-03 15:30:51 - [req3] Got extractor from pool
2025-12-03 15:30:54 - [req3] Processing completed (3.0s)
```

❌ Each request waits for previous one (total: 9 seconds)

---

### Method 2: Browser Developer Tools (Chrome/Firefox)

**Step 1: Open 3 tabs with DevTools**

```
Chrome: Press F12 or Cmd+Opt+I (Mac) / Ctrl+Shift+I (Windows)
Go to: Network tab
```

**Step 2: Upload images in all 3 tabs quickly**

**Step 3: Check Network timings**

**Concurrent (Good):**
```
Tab 1: Request started at 15:30:45, completed at 15:30:48 (3s)
Tab 2: Request started at 15:30:45, completed at 15:30:48 (3s)
Tab 3: Request started at 15:30:45, completed at 15:30:48 (3s)
```

All 3 finish at ~same time! ✅

**Sequential (Bad):**
```
Tab 1: Request started at 15:30:45, completed at 15:30:48 (3s)
Tab 2: Request started at 15:30:45, completed at 15:30:51 (6s wait!)
Tab 3: Request started at 15:30:45, completed at 15:30:54 (9s wait!)
```

Later tabs wait longer ❌

---

### Method 3: Automated Load Test Script 🚀

Create a test script to verify concurrent processing:

**Create `test_concurrent.py`:**

```python
#!/usr/bin/env python3
"""Test concurrent processing by simulating multiple users."""

import requests
import time
import threading
from pathlib import Path

# Configuration
STREAMLIT_URL = "http://localhost:8501"
NUM_CONCURRENT_REQUESTS = 5
TEST_IMAGE = "input/dl1.jpg"  # Change to your test image

results = []

def upload_image(user_id):
    """Simulate a single user uploading an image."""
    start_time = time.time()

    try:
        # Note: This is a simplified version
        # Actual Streamlit upload requires more complex request handling
        with open(TEST_IMAGE, 'rb') as f:
            files = {'file': f}
            response = requests.post(f"{STREAMLIT_URL}/upload", files=files, timeout=30)

        end_time = time.time()
        duration = end_time - start_time

        result = {
            'user_id': user_id,
            'start_time': start_time,
            'end_time': end_time,
            'duration': duration,
            'status': 'success'
        }
        results.append(result)
        print(f"User {user_id}: Completed in {duration:.2f}s")

    except Exception as e:
        end_time = time.time()
        duration = end_time - start_time
        result = {
            'user_id': user_id,
            'start_time': start_time,
            'end_time': end_time,
            'duration': duration,
            'status': 'error',
            'error': str(e)
        }
        results.append(result)
        print(f"User {user_id}: Error after {duration:.2f}s - {e}")

def main():
    print(f"Starting concurrent test with {NUM_CONCURRENT_REQUESTS} users...")
    print(f"Target URL: {STREAMLIT_URL}")
    print(f"Test image: {TEST_IMAGE}")
    print("-" * 60)

    # Create threads
    threads = []
    test_start_time = time.time()

    for i in range(NUM_CONCURRENT_REQUESTS):
        thread = threading.Thread(target=upload_image, args=(i+1,))
        threads.append(thread)

    # Start all threads at once
    for thread in threads:
        thread.start()

    # Wait for all to complete
    for thread in threads:
        thread.join()

    test_end_time = time.time()
    total_duration = test_end_time - test_start_time

    # Analyze results
    print("\n" + "=" * 60)
    print("RESULTS:")
    print("=" * 60)

    successful = [r for r in results if r['status'] == 'success']
    failed = [r for r in results if r['status'] == 'error']

    print(f"Total requests: {NUM_CONCURRENT_REQUESTS}")
    print(f"Successful: {len(successful)}")
    print(f"Failed: {len(failed)}")
    print(f"Total time: {total_duration:.2f}s")

    if successful:
        avg_duration = sum(r['duration'] for r in successful) / len(successful)
        min_duration = min(r['duration'] for r in successful)
        max_duration = max(r['duration'] for r in successful)

        print(f"\nProcessing times:")
        print(f"  Average: {avg_duration:.2f}s")
        print(f"  Minimum: {min_duration:.2f}s")
        print(f"  Maximum: {max_duration:.2f}s")

        # Check if concurrent
        # If concurrent (pool of 3): max should be ~3s for first 3, ~6s for last 2
        # If sequential: max should be ~15s (5 requests × 3s each)

        print("\n" + "=" * 60)
        if max_duration < 6:
            print("✅ CONCURRENT PROCESSING WORKING!")
            print("   All requests completed quickly (within 6s)")
            print(f"   Pool size appears to be: {NUM_CONCURRENT_REQUESTS} or more")
        elif max_duration < 10:
            print("⚠️  PARTIALLY CONCURRENT")
            print("   Some waiting detected, but faster than sequential")
            print(f"   Pool size appears to be: 3 (some requests waited)")
        else:
            print("❌ SEQUENTIAL PROCESSING DETECTED")
            print("   Requests are waiting for each other")
            print("   Pool may not be configured correctly")
        print("=" * 60)

if __name__ == "__main__":
    main()
```

**Note:** This script is simplified. Streamlit's actual upload mechanism is more complex. Use **Method 1 (Log Monitoring)** or **Method 4 (Manual Browser Test)** for accurate testing.

---

### Method 4: Manual Browser Test with Stopwatch ⏱️

**Step 1: Prepare 3 browser windows/tabs**

```
Window 1: http://localhost:8501
Window 2: http://localhost:8501
Window 3: http://localhost:8501
```

**Step 2: Start timer and upload in all 3 quickly**

```
1. Start stopwatch
2. Upload image in Window 1 (click upload, select file)
3. Immediately upload in Window 2
4. Immediately upload in Window 3
5. Watch all 3 progress bars
6. Stop timer when all 3 complete
```

**Expected Results:**

**Concurrent (Pool of 3):**
- All 3 progress bars move together
- All 3 complete in ~3-4 seconds
- Total time: **~3-4 seconds** ✅

**Sequential (No pool):**
- Only 1 progress bar moves at a time
- Others wait
- Total time: **~9-12 seconds** ❌

---

## 🔍 Detailed Verification Steps

### Step 1: Check Pool Initialization

```bash
# Start Streamlit
streamlit run app_streamlit.py

# Check extractor.log for initialization
tail -f logs/extractor.log
```

**Expected output:**
```
2025-12-03 15:25:00 - extractor - INFO - Initializing EasyOCR...
2025-12-03 15:25:01 - extractor - INFO - EasyOCR initialized successfully.
2025-12-03 15:25:02 - extractor - INFO - Initializing EasyOCR...
2025-12-03 15:25:03 - extractor - INFO - EasyOCR initialized successfully.
2025-12-03 15:25:04 - extractor - INFO - Initializing EasyOCR...
2025-12-03 15:25:05 - extractor - INFO - EasyOCR initialized successfully.
```

✅ You should see **3 initializations** (for pool size of 3)

If you only see 1 initialization, pool is not created properly.

---

### Step 2: Test with 3 Simultaneous Uploads (Within Pool Size)

```bash
# Monitor logs
tail -f logs/streamlit.log | grep -E "request_id|pool|Processing"
```

**Upload 3 images simultaneously (different tabs)**

**Expected log pattern:**
```
[abc123] Waiting for available extractor...
[def456] Waiting for available extractor...
[ghi789] Waiting for available extractor...
[abc123] Got extractor from pool
[def456] Got extractor from pool
[ghi789] Got extractor from pool
[abc123] Processing completed (2.8s)
[def456] Processing completed (2.9s)
[ghi789] Processing completed (3.0s)
[abc123] Extractor returned to pool
[def456] Extractor returned to pool
[ghi789] Extractor returned to pool
```

✅ **Concurrent indicators:**
- All 3 get extractors at ~same time
- All 3 complete at ~same time (~3s total)
- Extractors returned to pool after completion

---

### Step 3: Test with 5 Uploads (Exceeding Pool Size)

**Upload 5 images simultaneously**

**Expected log pattern:**
```
[req1] Got extractor from pool    # 15:30:00
[req2] Got extractor from pool    # 15:30:00
[req3] Got extractor from pool    # 15:30:00
[req4] Waiting for available extractor...
[req5] Waiting for available extractor...

[req1] Processing completed (3.0s) # 15:30:03
[req1] Extractor returned to pool
[req4] Got extractor from pool    # 15:30:03 (reuses freed extractor)

[req2] Processing completed (3.1s) # 15:30:03
[req2] Extractor returned to pool
[req5] Got extractor from pool    # 15:30:03

[req3] Processing completed (3.0s) # 15:30:03
[req4] Processing completed (3.0s) # 15:30:06
[req5] Processing completed (3.1s) # 15:30:06
```

✅ **Pool working correctly:**
- First 3 process immediately (batch 1)
- Last 2 wait ~3s, then process (batch 2)
- Total time: **~6 seconds** (not 15 seconds!)

---

## 📊 Performance Benchmarks

### Expected Timings (Pool Size = 3)

| Concurrent Users | Expected Total Time | Sequential Time | Speedup |
|------------------|---------------------|-----------------|---------|
| 1 user | 3 seconds | 3 seconds | 1x |
| 2 users | 3 seconds | 6 seconds | **2x faster** ✅ |
| 3 users | 3 seconds | 9 seconds | **3x faster** ✅ |
| 4 users | 6 seconds | 12 seconds | **2x faster** ✅ |
| 5 users | 6 seconds | 15 seconds | **2.5x faster** ✅ |
| 6 users | 6 seconds | 18 seconds | **3x faster** ✅ |
| 9 users | 9 seconds | 27 seconds | **3x faster** ✅ |

**Formula:**
```
Concurrent time = ceil(users / pool_size) × 3 seconds
Sequential time = users × 3 seconds
```

---

## 🐛 Troubleshooting

### Issue 1: Pool Not Created

**Symptoms:**
- Only 1 "Initializing EasyOCR" message in logs
- All requests are sequential (each waits for previous)

**Check:**
```bash
# Verify environment variable
echo $EXTRACTOR_POOL_SIZE

# Or check .env file
cat .env | grep EXTRACTOR_POOL_SIZE
```

**Fix:**
```bash
# Create .env if missing
cp .env.example .env

# Set pool size
echo "EXTRACTOR_POOL_SIZE=3" >> .env

# Restart Streamlit
streamlit run app_streamlit.py
```

---

### Issue 2: Pool Created But Not Used

**Symptoms:**
- See 3 initializations in logs
- But requests still sequential

**Check app_streamlit.py:**
```python
# Make sure you're using process_with_extractor_pool()
result = process_with_extractor_pool(temp_path, request_id)

# NOT the old method:
# extractor = load_extractor()  # ❌ Wrong!
# result = extractor.extract(temp_path)
```

**Fix:**
```bash
# Search for old usage
grep -n "load_extractor" app_streamlit.py

# Should return nothing (or only the function definition)
```

---

### Issue 3: Logs Don't Show Pool Messages

**Check logging configuration:**

```python
# In app_streamlit.py, verify these lines exist:
logger.info(f"[{request_id}] Waiting for available extractor...")
logger.info(f"[{request_id}] Got extractor from pool, starting processing")
logger.info(f"[{request_id}] Processing completed successfully")
logger.info(f"[{request_id}] Extractor returned to pool")
```

**Test logging:**
```bash
# Upload one image and check logs
tail -20 logs/streamlit.log | grep -E "pool|extractor"
```

---

### Issue 4: All Requests Still Wait 9+ Seconds

**Possible causes:**
1. Pool size = 1 (check `.env`)
2. Not using pool-based processing (check code)
3. GIL limitation (Python threading) - unlikely for I/O-bound OCR

**Verify:**
```bash
# Check active pool size
grep "EXTRACTOR_POOL_SIZE" .env

# Check app is using pool
grep "process_with_extractor_pool" app_streamlit.py

# Check for errors in logs
grep "ERROR" logs/*.log
```

---

## 🎯 Simple 5-Minute Test

**Quick test to verify it's working:**

```bash
# 1. Start Streamlit
streamlit run app_streamlit.py

# 2. In another terminal, monitor logs
tail -f logs/streamlit.log | grep -E "Got extractor|completed"

# 3. Open 3 browser tabs:
#    - http://localhost:8501
#    - http://localhost:8501 (new tab)
#    - http://localhost:8501 (new tab)

# 4. Upload an image in all 3 tabs quickly (within 2 seconds)

# 5. Watch the logs - you should see:
#    - All 3 "Got extractor from pool" at ~same timestamp
#    - All 3 "completed" at ~same timestamp
#    - Total time: ~3 seconds (not 9!)

# 6. If you see timestamps like this - IT'S WORKING! ✅
#    15:30:45 - [abc] Got extractor from pool
#    15:30:45 - [def] Got extractor from pool
#    15:30:45 - [ghi] Got extractor from pool
#    15:30:48 - [abc] Processing completed (2.8s)
#    15:30:48 - [def] Processing completed (2.9s)
#    15:30:48 - [ghi] Processing completed (3.0s)
```

---

## 📈 Monitoring in Production

### Real-Time Monitoring

```bash
# Monitor concurrent requests
watch -n 1 'grep "Got extractor" logs/streamlit.log | tail -10'

# Count requests per second
tail -f logs/streamlit.log | grep --line-buffered "Got extractor" | \
  while read line; do echo "$(date +%T) - Request started"; done

# Check wait times
grep "Waiting for available extractor" logs/streamlit.log | wc -l
```

### Performance Metrics

```bash
# Average processing time
grep "Processing completed" logs/streamlit.log | \
  grep -oP '\(\K[0-9.]+' | \
  awk '{sum+=$1; count++} END {print "Average:", sum/count "s"}'

# Max wait time (from request to "Got extractor")
# Parse timestamps and calculate differences
```

### Pool Utilization

```bash
# How often all extractors are busy
grep "Waiting for available extractor" logs/streamlit.log | wc -l

# If many waits → increase pool size
# If few waits → pool size is adequate
```

---

## ✅ Success Indicators

Your concurrent processing is working if:

1. ✅ **Pool initialized**: See 3× "EasyOCR initialized successfully" in logs
2. ✅ **Concurrent execution**: 3 requests complete in ~3 seconds (not 9)
3. ✅ **Log timestamps match**: All "Got extractor" at ~same time
4. ✅ **Browser UI**: All 3 progress bars move together
5. ✅ **Pool reuse**: 5 requests complete in ~6 seconds (2 batches)

---

## 🎉 Quick Verification Checklist

- [ ] Start Streamlit: `streamlit run app_streamlit.py`
- [ ] Monitor logs: `tail -f logs/streamlit.log | grep -E "pool|extractor"`
- [ ] Open 3 browser tabs: `http://localhost:8501`
- [ ] Upload images in all 3 tabs simultaneously
- [ ] Check logs show concurrent timestamps (all ~same time)
- [ ] Verify total time is ~3 seconds (not 9 seconds)
- [ ] Test with 5 uploads → should take ~6 seconds (not 15)

**If all checks pass: Concurrent processing is working! ✅**

---

## 📚 Related Documentation

- [CONCURRENT_PROCESSING.md](CONCURRENT_PROCESSING.md) - Complete implementation guide
- [CONCURRENT_IMPLEMENTATION_COMPLETE.md](CONCURRENT_IMPLEMENTATION_COMPLETE.md) - Summary
- [LOGGING_TERMINAL_OUTPUT.md](LOGGING_TERMINAL_OUTPUT.md) - Log format details
- [app_streamlit.py](app_streamlit.py) - Implementation code

---

**Last Updated:** 2025-12-03
**Pool Size (Default):** 3 extractors
**Expected Performance:** 3 concurrent users at same time
