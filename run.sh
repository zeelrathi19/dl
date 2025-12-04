#!/bin/bash
# Run the Driving License OCR application

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

cleanup_ports() {
    # Kill any existing processes on ports 8000 and 8501
    if lsof -ti:8000 > /dev/null 2>&1; then
        echo -e "${YELLOW}Stopping existing API on port 8000...${NC}"
        lsof -ti:8000 | xargs kill -9 2>/dev/null
        sleep 1
    fi
    if lsof -ti:8501 > /dev/null 2>&1; then
        echo -e "${YELLOW}Stopping existing Streamlit on port 8501...${NC}"
        lsof -ti:8501 | xargs kill -9 2>/dev/null
        sleep 1
    fi
}

show_help() {
    echo "Driving License OCR - Run Script"
    echo ""
    echo "Usage: ./run.sh [command] [options]"
    echo ""
    echo "Commands:"
    echo "  api            Start the FastAPI backend (single worker)"
    echo "  concurrent N   Start API with N workers for parallel processing (default: 3)"
    echo "  streamlit      Start Streamlit frontend only (requires API running separately)"
    echo "  standalone     Start Streamlit standalone (no API needed, dev mode)"
    echo "  both           Start API (3 workers) + Streamlit"
    echo "  help           Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./run.sh api              # Start API on port 8000 (single worker)"
    echo "  ./run.sh concurrent       # Start API with 3 workers"
    echo "  ./run.sh concurrent 4     # Start API with 4 workers"
    echo "  ./run.sh both             # Start API (3 workers) + Streamlit"
    echo "  ./run.sh streamlit        # Start Streamlit on port 8501"
    echo ""
    echo "Note: Each worker uses ~2GB RAM for EasyOCR. 4 workers = ~8GB RAM."
}

start_api() {
    cleanup_ports
    echo -e "${GREEN}Starting FastAPI backend...${NC}"
    echo "API will be available at http://localhost:8000"
    echo "API docs at http://localhost:8000/docs"
    python api.py
}

start_api_concurrent() {
    cleanup_ports
    WORKERS=${1:-3}
    echo -e "${GREEN}Starting FastAPI backend with $WORKERS workers...${NC}"
    echo "API will be available at http://localhost:8000"
    echo "API docs at http://localhost:8000/docs"
    echo ""
    echo -e "${YELLOW}Memory usage: ~${WORKERS}x2GB = ~$((WORKERS * 2))GB RAM${NC}"
    echo "Each worker can process 1 request simultaneously."
    echo "$WORKERS workers = $WORKERS concurrent requests"
    echo ""
    uvicorn api:app --host 0.0.0.0 --port 8000 --workers $WORKERS
}

start_streamlit() {
    cleanup_ports
    echo -e "${GREEN}Starting Streamlit frontend...${NC}"
    echo "App will be available at http://localhost:8501"
    streamlit run app_streamlit_api.py
}

start_standalone() {
    cleanup_ports
    echo -e "${YELLOW}Starting Streamlit in standalone mode...${NC}"
    echo "This mode doesn't require the API but loads OCR in Streamlit (slower)"
    streamlit run app_streamlit.py
}

start_both() {
    cleanup_ports
    echo -e "${GREEN}Starting API (3 workers) + Streamlit...${NC}"
    echo ""
    echo -e "${YELLOW}Memory usage: ~6GB RAM (3 workers x 2GB each)${NC}"
    echo "3 concurrent requests supported"
    echo ""

    # Start API with 3 workers in background
    echo "Starting API with 3 workers..."
    uvicorn api:app --host 0.0.0.0 --port 8000 --workers 3 &
    API_PID=$!

    # Wait for API to be ready (workers need to load EasyOCR models)
    echo "Waiting for API to initialize (loading EasyOCR models)..."
    sleep 15

    # Start Streamlit
    echo "Starting Streamlit..."
    streamlit run app_streamlit_api.py &
    STREAMLIT_PID=$!

    echo ""
    echo -e "${GREEN}Both services started!${NC}"
    echo "API: http://localhost:8000 (3 workers)"
    echo "Streamlit: http://localhost:8501"
    echo ""
    echo "Press Ctrl+C to stop both services"

    # Wait for interrupt
    trap "kill $API_PID $STREAMLIT_PID 2>/dev/null" EXIT
    wait
}

# Parse command
case "$1" in
    api)
        start_api
        ;;
    concurrent)
        start_api_concurrent "$2"
        ;;
    streamlit)
        start_streamlit
        ;;
    standalone)
        start_standalone
        ;;
    both)
        start_both
        ;;
    help|--help|-h)
        show_help
        ;;
    *)
        echo -e "${RED}Unknown command: $1${NC}"
        echo ""
        show_help
        exit 1
        ;;
esac
