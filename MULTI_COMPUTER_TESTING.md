# Multi-Computer Concurrent Testing Guide

## Overview

Testing concurrent processing from **different computers** is the **most realistic** way to verify your implementation works in production scenarios.

---

## 🌐 Setup Options

### Option 1: Local Network Testing (Easiest) ✅

Test with multiple computers/devices on the same local network (WiFi/LAN).

### Option 2: Cloud Deployment Testing

Deploy to a cloud server and test from multiple locations.

### Option 3: ngrok Tunnel Testing

Expose your local Streamlit app to the internet temporarily for testing.

---

## 🚀 Option 1: Local Network Testing (RECOMMENDED)

### Step 1: Find Your Computer's IP Address

**On the Streamlit host machine:**

```bash
# macOS/Linux
ifconfig | grep "inet " | grep -v 127.0.0.1

# Or
hostname -I

# Windows
ipconfig | findstr "IPv4"
```

**Example output:**
```
inet 192.168.1.100
```

Your local IP is: **192.168.1.100**

---

### Step 2: Configure Streamlit for Network Access

**Edit `.streamlit/config.toml` (create if doesn't exist):**

```bash
# Create directory
mkdir -p .streamlit

# Create config file
cat > .streamlit/config.toml <<EOF
[server]
headless = true
address = "0.0.0.0"
port = 8501
enableCORS = false
enableXsrfProtection = false

[browser]
gatherUsageStats = false
EOF
```

**Or update `.env` file:**

```bash
# .env
STREAMLIT_SERVER_ADDRESS=0.0.0.0  # Listen on all interfaces
STREAMLIT_SERVER_PORT=8501
```

---

### Step 3: Start Streamlit

```bash
# Start with explicit host binding
streamlit run app_streamlit.py --server.address 0.0.0.0 --server.port 8501

# Or if using .env/.streamlit/config.toml
streamlit run app_streamlit.py
```

**You should see:**
```
  You can now view your Streamlit app in your browser.

  Local URL: http://localhost:8501
  Network URL: http://192.168.1.100:8501
```

✅ **Use the Network URL** for other computers!

---

### Step 4: Open Firewall Port (If Needed)

**macOS:**
```bash
# Allow incoming connections on port 8501
# System Preferences → Security & Privacy → Firewall → Firewall Options
# Add Python/Streamlit
```

**Linux (Ubuntu/Debian):**
```bash
sudo ufw allow 8501/tcp
sudo ufw reload
```

**Windows:**
```powershell
# Run as Administrator
New-NetFirewallRule -DisplayName "Streamlit" -Direction Inbound -LocalPort 8501 -Protocol TCP -Action Allow
```

---

### Step 5: Test from Other Computers

**On Computer 2, 3, 4, etc.:**

Open browser and go to:
```
http://192.168.1.100:8501
```

(Replace with your host computer's IP)

---

### Step 6: Monitor Logs on Host Computer

**On the Streamlit host:**

```bash
# Terminal 1: Run Streamlit
streamlit run app_streamlit.py --server.address 0.0.0.0

# Terminal 2: Monitor logs
tail -f logs/streamlit.log | grep -E "Got extractor|completed|Waiting"
```

---

### Step 7: Simultaneous Upload Test

**Coordinate with friends/colleagues:**

```
Computer 1: Open http://192.168.1.100:8501
Computer 2: Open http://192.168.1.100:8501
Computer 3: Open http://192.168.1.100:8501

Countdown: 3... 2... 1... UPLOAD!
(All upload images at the same time)
```

**Watch the logs on host:**

✅ **If concurrent:**
```
15:30:45 - [abc] Got extractor from pool
15:30:45 - [def] Got extractor from pool
15:30:45 - [ghi] Got extractor from pool
15:30:48 - [abc] Processing completed (2.8s)
15:30:48 - [def] Processing completed (2.9s)
15:30:48 - [ghi] Processing completed (3.0s)
```

All 3 users get extractors at **same timestamp**! ✅

---

## 🌍 Option 2: Cloud Deployment Testing

Deploy to a cloud server accessible from anywhere.

### Deployment Platforms

#### A. Deploy to DigitalOcean/AWS/GCP

**1. Create a VM/Droplet:**
```bash
# Specs needed:
CPU: 2-4 cores
RAM: 8GB minimum (for pool of 3)
OS: Ubuntu 22.04
```

**2. SSH and setup:**
```bash
ssh user@your-server-ip

# Install dependencies
sudo apt update
sudo apt install -y python3-pip git

# Clone your repo
git clone https://github.com/yourusername/dl.git
cd dl

# Install requirements
pip3 install -r requirements.txt

# Create .env
cp .env.example .env
nano .env  # Set EXTRACTOR_POOL_SIZE=3

# Run Streamlit
streamlit run app_streamlit.py --server.address 0.0.0.0 --server.port 8501
```

**3. Test from multiple computers:**
```
Computer 1: http://your-server-ip:8501
Computer 2: http://your-server-ip:8501
Computer 3: http://your-server-ip:8501
```

**4. Monitor on server:**
```bash
ssh user@your-server-ip
tail -f logs/streamlit.log | grep -E "Got extractor|completed"
```

---

#### B. Deploy with Docker

**On the cloud server:**

```bash
# Build and run with Docker Compose
docker-compose up -d

# Monitor logs
docker-compose logs -f dl-ocr-web | grep -E "Got extractor|completed"
```

**Access from anywhere:**
```
http://your-server-ip:8501
```

---

#### C. Deploy to Streamlit Cloud (Free)

**1. Push to GitHub:**
```bash
git add .
git commit -m "Production-ready DL OCR"
git push origin main
```

**2. Deploy to Streamlit Cloud:**
- Go to https://share.streamlit.io
- Connect GitHub repo
- Deploy `app_streamlit.py`
- Set secrets (environment variables)

**3. Share the URL:**
```
https://your-app.streamlit.app
```

**4. Test from multiple computers:**

Anyone can access the URL and test simultaneously!

**Note:** Streamlit Cloud has resource limits - may need to reduce pool size to 1 or 2.

---

## 🔗 Option 3: ngrok Tunnel Testing (Quick & Easy)

Expose your local app to the internet temporarily.

### Step 1: Install ngrok

```bash
# macOS
brew install ngrok

# Linux
wget https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz
tar xvzf ngrok-v3-stable-linux-amd64.tgz
sudo mv ngrok /usr/local/bin

# Windows
# Download from https://ngrok.com/download
```

### Step 2: Create ngrok Account

- Go to https://ngrok.com
- Sign up (free)
- Get your authtoken

### Step 3: Configure ngrok

```bash
# Add your authtoken
ngrok config add-authtoken YOUR_TOKEN_HERE
```

### Step 4: Start Streamlit

```bash
# Terminal 1: Start Streamlit
streamlit run app_streamlit.py
```

### Step 5: Start ngrok Tunnel

```bash
# Terminal 2: Start ngrok tunnel
ngrok http 8501
```

**You'll see:**
```
Session Status                online
Account                       your@email.com
Forwarding                    https://abcd-1234-5678.ngrok-free.app -> http://localhost:8501
```

### Step 6: Share the URL

Copy the **Forwarding URL**: `https://abcd-1234-5678.ngrok-free.app`

Share with testers on other computers!

### Step 7: Test from Multiple Computers

```
Computer 1: https://abcd-1234-5678.ngrok-free.app
Computer 2: https://abcd-1234-5678.ngrok-free.app
Computer 3: https://abcd-1234-5678.ngrok-free.app
```

All upload simultaneously!

### Step 8: Monitor Logs Locally

```bash
# Terminal 3: Monitor logs
tail -f logs/streamlit.log | grep -E "Got extractor|completed"
```

**Advantages:**
- ✅ No cloud deployment needed
- ✅ Test from anywhere (internet-wide)
- ✅ Free tier available
- ✅ Logs stay on your local machine

**Disadvantages:**
- ⏱️ Temporary URL (session expires)
- 🐌 Slightly slower (tunneling overhead)
- 🔒 Security concern (exposing local app)

---

## 📊 Test Scenarios

### Scenario 1: 3 Users (Within Pool Size)

**Setup:**
- Computer 1, 2, 3 open the app
- Coordinate via chat: "Upload on 3... 2... 1... GO!"

**Expected Result:**
- All 3 process simultaneously
- All complete in ~3 seconds
- Log timestamps all match

**Host logs should show:**
```
15:30:45.123 - [req1] Got extractor from pool
15:30:45.125 - [req2] Got extractor from pool
15:30:45.127 - [req3] Got extractor from pool
15:30:48.234 - [req1] Processing completed (3.1s)
15:30:48.267 - [req2] Processing completed (3.1s)
15:30:48.289 - [req3] Processing completed (3.2s)
```

✅ **All timestamps within ~100ms of each other!**

---

### Scenario 2: 5 Users (Exceeding Pool Size)

**Setup:**
- Computer 1, 2, 3, 4, 5 open the app
- All upload on countdown

**Expected Result:**
- First 3 process immediately (batch 1)
- Last 2 wait ~3s, then process (batch 2)
- Total time: ~6 seconds

**Host logs should show:**
```
# Batch 1 (uses all 3 extractors)
15:30:45 - [req1] Got extractor from pool
15:30:45 - [req2] Got extractor from pool
15:30:45 - [req3] Got extractor from pool
15:30:45 - [req4] Waiting for available extractor...
15:30:45 - [req5] Waiting for available extractor...

# Batch 1 completes, extractors freed
15:30:48 - [req1] Processing completed (3.0s)
15:30:48 - [req1] Extractor returned to pool
15:30:48 - [req4] Got extractor from pool

15:30:48 - [req2] Processing completed (3.1s)
15:30:48 - [req2] Extractor returned to pool
15:30:48 - [req5] Got extractor from pool

15:30:48 - [req3] Processing completed (3.0s)

# Batch 2 completes
15:30:51 - [req4] Processing completed (3.0s)
15:30:51 - [req5] Processing completed (3.1s)
```

✅ **Total: ~6 seconds (not 15 seconds!)**

---

### Scenario 3: Stress Test (10 Users)

**Setup:**
- 10 computers/friends
- All upload simultaneously

**Expected Result (Pool of 3):**
- Batch 1 (users 1-3): 0-3s
- Batch 2 (users 4-6): 3-6s
- Batch 3 (users 7-9): 6-9s
- Batch 4 (user 10): 9-12s

**Total:** ~12 seconds (vs 30 seconds sequential)

**Speedup:** 2.5x faster! ✅

---

## 🎯 Coordinated Testing Tips

### Use a Video Call

```
Zoom/Teams/Google Meet:
- Share screen showing countdown
- "Upload in 3... 2... 1... NOW!"
- Everyone clicks upload button simultaneously
```

### Use a Shared Timer

```
https://www.timeanddate.com/timer/
- Set 10-second countdown
- Share URL with testers
- All start upload when timer hits 0
```

### Use Chat Commands

```
Slack/Discord:
Host: "Ready? Type YES when ready"
User1: YES
User2: YES
User3: YES
Host: "Upload in 3... 2... 1... GO!"
```

---

## 📈 Collecting Test Results

### On Each Computer (Testers)

**Record:**
1. Time when upload button clicked
2. Time when results displayed
3. Total duration

**Example:**
```
Computer 1:
- Upload start: 15:30:45
- Results shown: 15:30:48
- Duration: 3 seconds ✅

Computer 2:
- Upload start: 15:30:45
- Results shown: 15:30:48
- Duration: 3 seconds ✅

Computer 3:
- Upload start: 15:30:45
- Results shown: 15:30:48
- Duration: 3 seconds ✅
```

All finish at **same time** = concurrent! ✅

---

### On Host Computer (Server)

**Analyze logs:**

```bash
# Extract all "Got extractor" timestamps
grep "Got extractor from pool" logs/streamlit.log | tail -10

# Extract all "completed" timestamps
grep "Processing completed" logs/streamlit.log | tail -10

# Calculate time differences
```

**Python script to analyze:**

```python
#!/usr/bin/env python3
"""Analyze concurrent processing from logs."""

import re
from datetime import datetime
from collections import defaultdict

# Parse log file
with open('logs/streamlit.log', 'r') as f:
    lines = f.readlines()

# Extract timestamps
got_extractor = []
completed = []

for line in lines:
    if 'Got extractor from pool' in line:
        # Extract timestamp
        match = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d+)', line)
        if match:
            timestamp = datetime.strptime(match.group(1), '%Y-%m-%d %H:%M:%S')
            got_extractor.append(timestamp)

    elif 'Processing completed' in line:
        match = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d+)', line)
        if match:
            timestamp = datetime.strptime(match.group(1), '%Y-%m-%d %H:%M:%S')
            completed.append(timestamp)

# Analyze concurrency
if len(got_extractor) >= 3:
    last_3 = got_extractor[-3:]
    time_diff = (last_3[-1] - last_3[0]).total_seconds()

    print(f"Last 3 requests:")
    print(f"  First:  {last_3[0]}")
    print(f"  Second: {last_3[1]}")
    print(f"  Third:  {last_3[2]}")
    print(f"  Time spread: {time_diff:.2f} seconds")

    if time_diff < 1:
        print("\n✅ CONCURRENT! All 3 got extractors within 1 second")
    else:
        print("\n❌ SEQUENTIAL! Requests are waiting for each other")
```

**Run:**
```bash
python3 analyze_logs.py
```

---

## 🐛 Troubleshooting Multi-Computer Testing

### Issue 1: Can't Access from Other Computers

**Check 1: Firewall**
```bash
# Test if port is accessible
# On another computer:
telnet 192.168.1.100 8501

# Or
nc -zv 192.168.1.100 8501
```

**Check 2: Streamlit binding**
```bash
# Make sure Streamlit is listening on 0.0.0.0, not 127.0.0.1
netstat -an | grep 8501

# Should show:
# 0.0.0.0:8501    (good - accessible from network)
# NOT
# 127.0.0.1:8501  (bad - only localhost)
```

**Fix:**
```bash
# Explicitly bind to all interfaces
streamlit run app_streamlit.py --server.address 0.0.0.0
```

---

### Issue 2: Slow Performance from Remote Computers

**Possible causes:**
- Network latency
- Large images being uploaded
- Server overloaded

**Test network speed:**
```bash
# On remote computer, ping the server
ping 192.168.1.100

# Check latency (should be <50ms on local network)
```

**Check server resources:**
```bash
# On host computer
top
# Check CPU and RAM usage

# Memory usage
free -h
```

---

### Issue 3: Some Computers Work, Others Don't

**Check network connectivity:**
```bash
# On the computer that doesn't work
ping 192.168.1.100

# Check if same network/VLAN
```

**Check browser:**
- Try different browser (Chrome, Firefox, Safari)
- Clear cache
- Disable extensions
- Check browser console (F12) for errors

---

## 📋 Test Checklist

### Pre-Test Setup
- [ ] Streamlit running on host computer
- [ ] Server address set to `0.0.0.0`
- [ ] Firewall port 8501 opened
- [ ] Network URL accessible from other computers
- [ ] Log monitoring running: `tail -f logs/streamlit.log`
- [ ] Pool size configured (check `.env`)

### During Test
- [ ] 3+ computers ready with app loaded
- [ ] Coordinated countdown for simultaneous upload
- [ ] All users upload within 1-2 seconds of each other
- [ ] Monitor logs in real-time
- [ ] Record user-facing durations

### Post-Test Analysis
- [ ] Check log timestamps (all ~same time = concurrent)
- [ ] Calculate total duration (3s for 3 users = good)
- [ ] Verify speedup (3 users in 3s vs 9s = 3x faster)
- [ ] Check "Waiting for extractor" messages (indicates pool full)
- [ ] Verify all requests completed successfully

---

## 🎉 Success Criteria

Your concurrent processing is working correctly if:

1. ✅ **Multiple computers can access the app**
   - Network URL works from all computers

2. ✅ **Simultaneous uploads process concurrently**
   - 3 users complete in ~3 seconds (not 9)

3. ✅ **Log timestamps match**
   - All "Got extractor" within 1 second of each other

4. ✅ **Pool reuse works**
   - 5 users complete in ~6 seconds (2 batches)

5. ✅ **User experience is fast**
   - Each user sees results in ~3 seconds
   - No long waits (unless pool is full)

---

## 📊 Real-World Example

### Test Setup:
- **Host**: MacBook Pro, 16GB RAM, pool size = 3
- **Network**: Home WiFi (192.168.1.0/24)
- **Testers**:
  - Computer 1: Desktop PC (192.168.1.101)
  - Computer 2: Laptop (192.168.1.102)
  - Computer 3: iPad (192.168.1.103)

### Test Execution:
```
15:30:40 - All computers load: http://192.168.1.100:8501
15:30:44 - Countdown: "3... 2... 1... UPLOAD!"
15:30:45 - All 3 click upload button
15:30:48 - All 3 see results!
```

### Host Logs:
```
15:30:45,123 - [a1b2c3] Waiting for available extractor...
15:30:45,125 - [d4e5f6] Waiting for available extractor...
15:30:45,127 - [g7h8i9] Waiting for available extractor...
15:30:45,130 - [a1b2c3] Got extractor from pool
15:30:45,132 - [d4e5f6] Got extractor from pool
15:30:45,134 - [g7h8i9] Got extractor from pool
15:30:48,234 - [a1b2c3] Processing completed (3.1s)
15:30:48,267 - [d4e5f6] Processing completed (3.1s)
15:30:48,289 - [g7h8i9] Processing completed (3.2s)
```

### Result:
✅ **All 3 users processed simultaneously in ~3 seconds!**
✅ **Time spread: 0.011 seconds** (all got extractors within 11ms)
✅ **Concurrent processing VERIFIED!**

---

## 📚 Related Documentation

- [CONCURRENT_TESTING_GUIDE.md](CONCURRENT_TESTING_GUIDE.md) - Single computer testing
- [CONCURRENT_PROCESSING.md](CONCURRENT_PROCESSING.md) - Implementation details
- [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) - Production deployment

---

**Last Updated:** 2025-12-03
**Best Method:** Local network testing (Option 1)
**Quick Method:** ngrok tunnel (Option 3)
**Production Method:** Cloud deployment (Option 2)
