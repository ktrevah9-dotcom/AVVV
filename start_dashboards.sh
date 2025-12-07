#!/bin/bash
# Start both Ichimoku and Order Block dashboards on separate ports

set -e

cd /workspaces/AVVV

echo "Starting separate Flask dashboards for Ichimoku and Order Block..."
echo ""

# Activate virtual environment
source .venv/bin/activate

# Start Ichimoku dashboard on port 5001
echo "🚀 Starting ☁️ Ichimoku Dashboard on http://127.0.0.1:5001"
python ichimoku_ui.py --host 0.0.0.0 --port 5001 > /tmp/ichimoku.log 2>&1 &
ICHIMOKU_PID=$!
echo "   Process ID: $ICHIMOKU_PID"

# Start Order Block dashboard on port 5002
echo "🚀 Starting 🧩 Order Block Dashboard on http://127.0.0.1:5002"
python ob_ui.py --host 0.0.0.0 --port 5002 > /tmp/ob.log 2>&1 &
OB_PID=$!
echo "   Process ID: $OB_PID"

echo ""
echo "✅ Both dashboards are now running!"
echo ""
echo "📊 Access the dashboards at:"
echo "   ☁️  Ichimoku:   http://127.0.0.1:5001"
echo "   🧩 Order Block: http://127.0.0.1:5002"
echo ""
echo "💡 Tip: Each dashboard has links to the other one!"
echo ""
echo "To stop the servers:"
echo "   kill $ICHIMOKU_PID $OB_PID"
echo "   # Or: pkill -f ichimoku_ui; pkill -f ob_ui"
echo ""

# Keep script running
wait
