# Local Network Testing Setup - Quick Start

## ✅ Setup Complete!

Your Streamlit app is now configured for local network access.

---

## 📡 Your Network Information

- **Your Computer's IP Address**: `192.168.0.122`
- **Streamlit Port**: `8501`
- **Network URL**: `http://192.168.0.122:8501`

---

## 🚀 How to Start Testing

### Step 1: Start Streamlit (This Computer)

Open a terminal and run:

```bash
cd /Users/himanshuthacker/Projects/dl
streamlit run app_streamlit.py
```

**You should see:**
```
  You can now view your Streamlit app in your browser.

  Local URL: http://localhost:8501
  Network URL: http://192.168.0.122:8501
```

✅ The **Network URL** is what other computers will use!

---

### Step 2: Monitor Logs (This Computer)

Open a **second terminal** and run:

```bash
cd /Users/himanshuthacker/Projects/dl
tail -f logs/streamlit.log | grep -E "Got extractor|completed|Waiting"
```

This will show you real-time concurrent processing activity.

---

### Step 3: Access from Other Computers

On **any other computer** on the same WiFi network:

1. Open a web browser (Chrome, Firefox, Safari, etc.)
2. Go to: **http://192.168.0.122:8501**
3. You should see the DL OCR Extractor app!

**Repeat on multiple computers** (Computer 2, 3, 4, etc.)

---

### Step 4: Test Concurrent Processing

**Coordinate with others** (or open multiple browsers):

```
Computer 1: http://192.168.0.122:8501 → Prepare to upload dl1.jpg
Computer 2: http://192.168.0.122:8501 → Prepare to upload dl2.jpg
Computer 3: http://192.168.0.122:8501 → Prepare to upload dl3.jpg

Countdown: "3... 2... 1... UPLOAD!"
Everyone clicks upload button at the same time!
```

---

### Step 5: Watch the Logs (This Computer)

In your log monitoring terminal, you should see:

**✅ If Concurrent (Working):**
```
15:30:45,123 - [abc123] Waiting for available extractor...
15:30:45,125 - [def456] Waiting for available extractor...
15:30:45,127 - [ghi789] Waiting for available extractor...
15:30:45,130 - [abc123] Got extractor from pool
15:30:45,132 - [def456] Got extractor from pool
15:30:45,134 - [ghi789] Got extractor from pool
15:30:48,234 - [abc123] Processing completed (3.1s)
15:30:48,267 - [def456] Processing completed (3.1s)
15:30:48,289 - [ghi789] Processing completed (3.2s)
```

**Key Indicators:**
- ✅ All "Got extractor" timestamps are within 1 second
- ✅ All complete in ~3 seconds total
- ✅ **Concurrent processing is working!**

**❌ If Sequential (Not Working):**
```
15:30:45 - [abc123] Got extractor from pool
15:30:48 - [abc123] Processing completed (3.0s)
15:30:48 - [def456] Got extractor from pool  ← Waits 3 seconds
15:30:51 - [def456] Processing completed (3.0s)
15:30:51 - [ghi789] Got extractor from pool  ← Waits 6 seconds
15:30:54 - [ghi789] Processing completed (3.0s)
```

---

## 🔥 Firewall Configuration (If Needed)

If other computers **can't connect**, you may need to allow connections:

### macOS (Your Computer):

**Option 1: System Preferences**
1. Open **System Preferences** → **Security & Privacy**
2. Click **Firewall** tab
3. Click **Firewall Options**
4. Click **+** to add Python or Streamlit
5. Set to **Allow incoming connections**

**Option 2: Command Line (Easier)**
```bash
# Check if firewall is enabled
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate

# If enabled, add Python to allowed apps
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --add /usr/local/bin/python3
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --unblockapp /usr/local/bin/python3
```

---

## 🧪 Quick Connectivity Test

**From another computer**, test if the port is accessible:

### Using Browser (Easiest):
```
http://192.168.0.122:8501
```

If you see the Streamlit app → ✅ **Working!**

### Using Command Line:
```bash
# macOS/Linux
nc -zv 192.168.0.122 8501

# Windows PowerShell
Test-NetConnection -ComputerName 192.168.0.122 -Port 8501
```

**Expected output:**
```
Connection to 192.168.0.122 port 8501 [tcp/*] succeeded!
```

✅ Port is accessible!

---

## 📱 Testing with Mobile Devices

You can also test with phones/tablets on the same WiFi:

1. Connect phone/tablet to **same WiFi network**
2. Open browser on phone
3. Go to: **http://192.168.0.122:8501**
4. Upload an image!

This counts as another concurrent user!

---

## 🎯 Test Scenarios

### Scenario 1: 3 Users (Within Pool Size)

**Test with 3 computers/devices:**
- All upload simultaneously
- Expected: All complete in ~3 seconds
- Logs show concurrent processing

### Scenario 2: 5 Users (Exceeding Pool Size)

**Test with 5 computers/devices:**
- All upload simultaneously
- Expected:
  - First 3: Complete in ~3 seconds (batch 1)
  - Last 2: Complete in ~6 seconds (batch 2, reuse freed extractors)
- Total time: ~6 seconds (not 15!)

### Scenario 3: Stress Test

**Test with as many devices as you can:**
- See how the pool handles load
- Verify requests queue properly
- Check performance under stress

---

## 📊 What to Look For

### On Each Computer (User Side):

**Good (Concurrent):**
- Click upload → See results in ~3 seconds
- No long waiting (unless pool is full)
- Smooth experience

**Bad (Sequential):**
- Click upload → Long wait (6-9+ seconds)
- Progress bar stuck
- Other users waiting

### On Host Computer (Your Side):

**Monitor these metrics:**
1. **Timestamp spread**: All "Got extractor" within 1 second = ✅
2. **Total duration**: 3 users in ~3s (not 9s) = ✅
3. **Pool reuse**: Extractors returned and reused = ✅
4. **No errors**: All requests complete successfully = ✅

---

## 🐛 Troubleshooting

### Issue: Other computers can't connect

**Check 1: Same network?**
```bash
# On this computer
ifconfig | grep "inet " | grep -v 127.0.0.1

# On other computer
# Windows: ipconfig
# macOS/Linux: ifconfig | grep "inet "

# Both should have 192.168.0.x addresses
```

**Check 2: Firewall blocking?**
- See "Firewall Configuration" section above
- Temporarily disable firewall to test

**Check 3: Streamlit running?**
```bash
# On this computer, check if Streamlit is running
ps aux | grep streamlit

# Check if listening on correct port
lsof -i :8501
```

### Issue: Connection works but processing is sequential

**Check pool configuration:**
```bash
# Verify .env has pool size set
cat .env | grep EXTRACTOR_POOL_SIZE

# Should show:
# EXTRACTOR_POOL_SIZE=3
```

**Check logs for pool creation:**
```bash
grep "Initializing EasyOCR" logs/extractor.log | tail -5

# Should see 3 initializations (for pool of 3)
```

---

## 📋 Quick Reference

### Commands You'll Need:

```bash
# 1. Start Streamlit
streamlit run app_streamlit.py

# 2. Monitor logs (separate terminal)
tail -f logs/streamlit.log | grep -E "Got extractor|completed|Waiting"

# 3. Check your IP
ifconfig | grep "inet " | grep -v 127.0.0.1

# 4. Check if port is accessible (from other computer)
nc -zv 192.168.0.122 8501

# 5. View all logs
tail -f logs/*.log
```

### URLs to Share:

- **Network URL**: http://192.168.0.122:8501
- **Local URL** (only on this computer): http://localhost:8501

---

## 🎉 Success Checklist

- [x] `.streamlit/config.toml` created (✅ Done automatically)
- [ ] Streamlit running: `streamlit run app_streamlit.py`
- [ ] Logs monitoring: `tail -f logs/streamlit.log`
- [ ] Other computers can access: `http://192.168.0.122:8501`
- [ ] 3 simultaneous uploads complete in ~3 seconds
- [ ] Logs show concurrent timestamps
- [ ] Pool size configured in `.env`: `EXTRACTOR_POOL_SIZE=3`

**When all checked:** Concurrent processing is verified! ✅

---

## 📚 Next Steps

After successful testing:

1. **Document results** (screenshot logs, note timings)
2. **Adjust pool size** if needed (based on load)
3. **Deploy to production** (see [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md))
4. **Set up monitoring** (log aggregation, alerts)

---

## 💡 Tips

### Tip 1: Use Multiple Browser Windows
Don't have multiple computers? Open multiple browser windows on the same computer:
- Window 1: http://192.168.0.122:8501
- Window 2: http://192.168.0.122:8501
- Window 3: http://192.168.0.122:8501

(Network URL works even on the same computer!)

### Tip 2: Use Private/Incognito Windows
Each incognito window = separate session:
- Regular window
- Incognito window 1
- Incognito window 2

### Tip 3: Video Call for Coordination
Use Zoom/Teams to coordinate simultaneous uploads with remote testers.

### Tip 4: Share Screen
Share your log monitoring terminal on video call so everyone can see results in real-time!

---

**Your local network testing is ready to go!**

**Network URL**: `http://192.168.0.122:8501`

Share this URL with anyone on your WiFi network and start testing! 🚀

---

**Last Updated:** 2025-12-03
**Your IP**: 192.168.0.122
**Port**: 8501
**Status**: Ready for testing ✅
