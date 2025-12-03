# Testing Concurrent Processing from Another Computer

## 🎯 Quick Start Guide

Your Streamlit app is **already running** and ready for testing!

---

## 📡 Connection Information

- **Your Computer's IP**: `192.168.0.122`
- **Streamlit Port**: `8501`
- **Network URL**: **`http://192.168.0.122:8501`**

---

## 🚀 Step-by-Step Testing Instructions

### **Step 1: Monitor Logs on This Computer**

Open a **new terminal** on this computer and run:

```bash
cd /Users/himanshuthacker/Projects/dl
tail -f logs/streamlit.log logs/extractor.log | grep -E "pool|extractor|Got|completed|Waiting|Processing"
```

This will show real-time concurrent processing activity.

---

### **Step 2: Access from Other Computer(s)**

On **any other computer** on the same WiFi network:

1. Open a web browser (Chrome, Firefox, Safari, Edge)
2. Go to: **`http://192.168.0.122:8501`**
3. You should see the **DL OCR Extractor** app!

**Repeat on multiple computers/devices:**
- Computer 2: `http://192.168.0.122:8501`
- Computer 3: `http://192.168.0.122:8501`
- Phone/Tablet: `http://192.168.0.122:8501`

---

### **Step 3: Test Concurrent Processing**

#### **Option A: With 3 Different Computers/Devices**

Coordinate with others (or use your phone + laptop + tablet):

```
Computer 1: Open http://192.168.0.122:8501 → Prepare to upload image
Computer 2: Open http://192.168.0.122:8501 → Prepare to upload image
Computer 3: Open http://192.168.0.122:8501 → Prepare to upload image

Countdown: "3... 2... 1... UPLOAD!"
Everyone clicks "Extract Information" at the same time!
```

#### **Option B: With Multiple Browser Windows (Same Computer)**

Don't have multiple computers? Open 3 browser windows:

```
Window 1: http://192.168.0.122:8501 (Regular window)
Window 2: http://192.168.0.122:8501 (Incognito/Private window)
Window 3: http://192.168.0.122:8501 (Another Incognito window)

Upload images in all 3 windows quickly!
```

---

### **Step 4: Watch the Logs**

In your log monitoring terminal, you should see:

#### **✅ CONCURRENT (Working Correctly)**

```
2025-12-03 16:50:00 - streamlit_app - INFO - [abc12345] Waiting for available extractor...
2025-12-03 16:50:00 - streamlit_app - INFO - [def67890] Waiting for available extractor...
2025-12-03 16:50:00 - streamlit_app - INFO - [ghi11111] Waiting for available extractor...
2025-12-03 16:50:00 - streamlit_app - INFO - [abc12345] Got extractor from pool, starting processing
2025-12-03 16:50:00 - streamlit_app - INFO - [def67890] Got extractor from pool, starting processing
2025-12-03 16:50:00 - streamlit_app - INFO - [ghi11111] Got extractor from pool, starting processing
2025-12-03 16:50:03 - streamlit_app - INFO - [abc12345] Processing completed successfully
2025-12-03 16:50:03 - streamlit_app - INFO - [def67890] Processing completed successfully
2025-12-03 16:50:03 - streamlit_app - INFO - [ghi11111] Processing completed successfully
```

**Key Indicators:**
- ✅ All 3 "Got extractor" at **same timestamp** (16:50:00)
- ✅ All 3 "completed" at **same time** (16:50:03)
- ✅ **Total time: ~3 seconds** (not 9!)

#### **❌ SEQUENTIAL (Not Working)**

```
2025-12-03 16:50:00 - [abc] Got extractor from pool
2025-12-03 16:50:03 - [abc] Processing completed (3.0s)
2025-12-03 16:50:03 - [def] Got extractor from pool  ← Waited 3 seconds
2025-12-03 16:50:06 - [def] Processing completed (3.0s)
2025-12-03 16:50:06 - [ghi] Got extractor from pool  ← Waited 6 seconds
2025-12-03 16:50:09 - [ghi] Processing completed (3.0s)
```

**Problem:** Each request waits for previous one (total: 9 seconds)

---

## 📊 Test Scenarios

### **Scenario 1: 3 Users (Within Pool Size)**

- **Setup**: 3 computers/devices upload simultaneously
- **Expected**: All complete in ~3 seconds
- **Result**: ✅ Concurrent processing working!

### **Scenario 2: 5 Users (Exceeding Pool Size)**

- **Setup**: 5 computers/devices upload simultaneously
- **Expected**:
  - First 3: Complete in ~3 seconds (batch 1)
  - Last 2: Complete in ~6 seconds (batch 2, reuse freed extractors)
  - Total time: ~6 seconds (not 15!)
- **Result**: ✅ Pool reuse working!

---

## 🔍 What to Look For

### **On Each User's Computer:**

**✅ Good (Concurrent):**
- Upload → Results in ~3 seconds
- Smooth experience
- No long waiting

**❌ Bad (Sequential):**
- Upload → Long wait (6-9+ seconds)
- Progress bar stuck
- Feels slow

### **On Your Computer (Logs):**

**✅ Success Indicators:**
1. All "Got extractor" within 1 second of each other
2. All complete in ~3 seconds total (not 9)
3. Extractors returned to pool
4. No errors

---

## 🐛 Troubleshooting

### **Issue: Other computers can't connect**

**Check 1: Are you on the same WiFi network?**

```bash
# On this computer
ifconfig | grep "inet " | grep -v 127.0.0.1
# Should show: 192.168.0.122

# On other computer
# Windows: ipconfig
# macOS/Linux: ifconfig | grep "inet "
# Should show: 192.168.0.xxx (same network)
```

**Check 2: Is Streamlit running?**

```bash
# Check if Streamlit is running
ps aux | grep streamlit

# Check if listening on port 8501
lsof -i :8501
```

**Check 3: Firewall blocking?**

On macOS, allow Python through firewall:

```bash
# Check firewall status
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate

# Add Python to allowed apps
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --add $(which python3)
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --unblockapp $(which python3)
```

**Check 4: Test connectivity**

From another computer:

```bash
# macOS/Linux
nc -zv 192.168.0.122 8501

# Windows PowerShell
Test-NetConnection -ComputerName 192.168.0.122 -Port 8501
```

Expected: `Connection succeeded!`

---

### **Issue: Connection works but processing is sequential**

**Check pool initialization:**

```bash
# Check if pool was created (should see 3 initializations)
grep "Initializing extractor" logs/streamlit.log

# Check pool size setting
cat .env | grep EXTRACTOR_POOL_SIZE
# Should show: EXTRACTOR_POOL_SIZE=3
```

**If pool not created:**

```bash
# Create .env file
cp .env.example .env

# Restart Streamlit
# Press Ctrl+C in the Streamlit terminal, then:
streamlit run app_streamlit.py
```

---

## 📱 Testing with Mobile Devices

You can also test with phones/tablets:

1. Connect phone/tablet to **same WiFi network**
2. Open browser on phone
3. Go to: **`http://192.168.0.122:8501`**
4. Upload an image!

This counts as another concurrent user!

---

## 💡 Pro Tips

### **Tip 1: Use Video Call for Coordination**

Use Zoom/Teams to coordinate simultaneous uploads:
- Share your screen showing the log terminal
- Everyone can see real-time results!
- Countdown together: "3... 2... 1... UPLOAD!"

### **Tip 2: Use Multiple Incognito Windows**

Each incognito window = separate session:
- Regular window
- Incognito window 1 (Cmd+Shift+N / Ctrl+Shift+N)
- Incognito window 2 (open another incognito)

### **Tip 3: Prepare Images in Advance**

Have test images ready on each computer before starting:
- `dl1.jpg`, `dl2.jpg`, `dl3.jpg`
- Pre-select the file
- Click upload button simultaneously

---

## ✅ Success Checklist

- [ ] Streamlit running on this computer
- [ ] Logs monitoring: `tail -f logs/streamlit.log logs/extractor.log`
- [ ] Other computers can access: `http://192.168.0.122:8501`
- [ ] 3 simultaneous uploads complete in ~3 seconds
- [ ] Logs show concurrent timestamps (all at same time)
- [ ] All users get results quickly

**When all checked: Concurrent processing is verified!** 🎉

---

## 📋 Quick Command Reference

```bash
# 1. Monitor logs (run this now!)
tail -f logs/streamlit.log logs/extractor.log | grep -E "pool|extractor|Got|completed"

# 2. Check your IP
ifconfig | grep "inet " | grep -v 127.0.0.1

# 3. Check if Streamlit is running
ps aux | grep streamlit

# 4. Check if port is accessible
lsof -i :8501

# 5. View all recent logs
tail -50 logs/streamlit.log
tail -50 logs/extractor.log
```

---

## 🎯 Current Status

- ✅ **Streamlit**: Running
- ✅ **Network URL**: `http://192.168.0.122:8501`
- ✅ **Logs**: Being created
- ⏳ **Pool**: Will initialize on first upload
- ⏳ **Testing**: Ready to start!

---

## 🚀 Ready to Test!

**Share this URL with anyone on your WiFi network:**

## **`http://192.168.0.122:8501`**

Then coordinate simultaneous uploads and watch the logs! 📊

---

**Last Updated:** 2025-12-03 16:48
**Status:** Ready for testing ✅
