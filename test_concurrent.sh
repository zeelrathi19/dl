#!/bin/bash
# Test concurrent processing with multiple requests

API_URL="http://localhost:8000/extract"

echo "Testing concurrent processing with 3 requests..."
echo "Make sure API is running: ./run.sh concurrent"
echo ""

# Check if API is running
if ! curl -s http://localhost:8000/health > /dev/null; then
    echo "ERROR: API is not running. Start it with: ./run.sh concurrent"
    exit 1
fi

echo "API is healthy. Sending 3 concurrent requests..."
echo ""

# Create temp directory for results
mkdir -p /tmp/dl_test

# Record start time
START=$(date +%s.%N)

# Send 3 requests concurrently
curl -s -X POST -F "file=@input/dl1.jpg" $API_URL > /tmp/dl_test/r1.json &
PID1=$!
curl -s -X POST -F "file=@input/dl2.jpeg" $API_URL > /tmp/dl_test/r2.json &
PID2=$!
curl -s -X POST -F "file=@input/dl_him.jpeg" $API_URL > /tmp/dl_test/r3.json &
PID3=$!

# Wait for all to complete
wait $PID1 $PID2 $PID3

# Record end time
END=$(date +%s.%N)
ELAPSED=$(echo "$END - $START" | bc)

echo "=========================================="
echo "RESULTS"
echo "=========================================="
echo ""

echo "Request 1 (dl1.jpg):"
cat /tmp/dl_test/r1.json | python3 -c "import sys,json; d=json.load(sys.stdin); print(f'  Name: {d.get(\"name\", \"N/A\")}'); print(f'  DOB: {d.get(\"dob\", \"N/A\")}'); print(f'  DL: {d.get(\"driving_license_number\", \"N/A\")}'); print(f'  Time: {d.get(\"processing_time\", 0):.2f}s')"
echo ""

echo "Request 2 (dl2.jpeg):"
cat /tmp/dl_test/r2.json | python3 -c "import sys,json; d=json.load(sys.stdin); print(f'  Name: {d.get(\"name\", \"N/A\")}'); print(f'  DOB: {d.get(\"dob\", \"N/A\")}'); print(f'  DL: {d.get(\"driving_license_number\", \"N/A\")}'); print(f'  Time: {d.get(\"processing_time\", 0):.2f}s')"
echo ""

echo "Request 3 (dl_him.jpeg):"
cat /tmp/dl_test/r3.json | python3 -c "import sys,json; d=json.load(sys.stdin); print(f'  Name: {d.get(\"name\", \"N/A\")}'); print(f'  DOB: {d.get(\"dob\", \"N/A\")}'); print(f'  DL: {d.get(\"driving_license_number\", \"N/A\")}'); print(f'  Time: {d.get(\"processing_time\", 0):.2f}s')"
echo ""

echo "=========================================="
printf "Total wall-clock time: %.2f seconds\n" $ELAPSED
echo "=========================================="
echo ""
echo "If concurrent processing is working, total time should be"
echo "roughly equal to the LONGEST single request, not the sum of all three."

# Cleanup
rm -rf /tmp/dl_test
