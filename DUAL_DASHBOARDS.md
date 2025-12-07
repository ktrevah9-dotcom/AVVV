# Dual Strategy Dashboards

## Overview

You now have **two completely separate Flask servers**, each dedicated to one trading strategy:

- **Ichimoku Dashboard** (Port **5001**) — Cloud-based trend-following strategy
- **Order Block Dashboard** (Port **5002**) — Advanced price action detection

Each server runs independently with its own branded UI, data, and branding.

## Quick Start

### Option 1: Using the startup script (Easiest)

```bash
cd /workspaces/AVVV
./start_dashboards.sh
```

This starts both servers in the background:
- ☁️ Ichimoku: http://127.0.0.1:5001
- 🧩 Order Block: http://127.0.0.1:5002

### Option 2: Start each server manually

**Terminal 1 - Ichimoku:**
```bash
cd /workspaces/AVVV
source .venv/bin/activate
python ichimoku_ui.py
# Or specify custom port:
python ichimoku_ui.py --port 5001 --host 0.0.0.0
```

**Terminal 2 - Order Block:**
```bash
cd /workspaces/AVVV
source .venv/bin/activate
python ob_ui.py
# Or specify custom port:
python ob_ui.py --port 5002 --host 0.0.0.0
```

## Dashboard Features

### Ichimoku Dashboard (Port 5001)
- **Theme:** Purple gradient (☁️ Cloud icon)
- **Data:** Ichimoku backtest results across Forex, Stocks, Commodities
- **Features:**
  - Unified Ichimoku-specific branding
  - Quick link to Order Block dashboard
  - Full backtest summary table
  - Chart serving capability

### Order Block Dashboard (Port 5002)
- **Theme:** Pink/Red gradient (🧩 Block icon)
- **Data:** Order Block backtest results across Forex, Stocks, Commodities
- **Features:**
  - Tabbed interface (Forex/Stocks/Commodities)
  - Dedicated OB branding and styling
  - Quick link to Ichimoku dashboard
  - Full backtest summary tables

## Server Capabilities

Each server provides:

1. **Main Dashboard** (`/`)
   - Overview of strategy results
   - Cross-links to the other dashboard
   - Asset-class breakdown (Forex/Stocks/Commodities)

2. **Build Endpoint** (`/rebuild_async`)
   - Trigger cache rebuild
   - Available if RQ job queue is configured

3. **Chart Serving** (`/chart/<filename>`)
   - Serve historical chart HTML files
   - Equity curves, candlesticks, technical indicators

## Command Line Options

Both servers accept the same arguments:

```bash
python ichimoku_ui.py [OPTIONS]
python ob_ui.py [OPTIONS]
```

**Options:**
- `--build` — Build cache and exit (don't start server)
- `--host HOST` — Bind to host (default: 127.0.0.1)
- `--port PORT` — Bind to port (default: 5001 for Ichimoku, 5002 for OB)

**Examples:**
```bash
# Run Ichimoku on external IP
python ichimoku_ui.py --host 0.0.0.0 --port 5001

# Build caches only
python ichimoku_ui.py --build
python ob_ui.py --build

# Custom ports
python ichimoku_ui.py --port 8001
python ob_ui.py --port 8002
```

## Stopping the Servers

If started with the script:
```bash
# Kill by process ID (shown in startup output)
kill <PID_1> <PID_2>

# Or kill by name
pkill -f ichimoku_ui
pkill -f ob_ui
```

If started manually:
- Press `Ctrl+C` in each terminal

## File Structure

```
/workspaces/AVVV/
├── ichimoku_ui.py              # Ichimoku-specific Flask server
├── ob_ui.py                    # Order Block-specific Flask server
├── start_dashboards.sh         # Startup script (both servers)
├── templates/
│   ├── ichimoku_ui.html        # Ichimoku template (legacy, for reference)
│   └── ob_ui.html              # OB template (legacy, for reference)
└── [CSV cache files]
    ├── backtest_summary.csv    # Ichimoku Forex
    ├── stock_backtest_summary.csv
    ├── commodity_backtest_summary.csv
    ├── ob_backtest_summary.csv # OB Forex
    ├── ob_stock_backtest_summary.csv
    └── ob_commodity_backtest_summary.csv
```

## Cross-Navigation

Each dashboard header displays:
- Current strategy branding (Ichimoku ☁️ or Order Block 🧩)
- **Quick link to the other dashboard**

Click the navigation buttons at the top of each page to switch between strategies.

## Notes

- Both servers run independently and can be accessed simultaneously
- Each server caches its own strategy results
- Caches are stored in the repo root (CSV files)
- Chart HTML files (equity curves, etc.) are shared between servers
- Each server has its own distinct styling and branding

## Troubleshooting

**Port already in use?**
```bash
# Find process using port 5001
lsof -i :5001

# Kill it
kill -9 <PID>

# Or use different ports
python ichimoku_ui.py --port 5011
python ob_ui.py --port 5012
```

**Import errors?**
```bash
# Ensure virtual environment is activated
source /workspaces/AVVV/.venv/bin/activate

# Check dependencies
pip install -r requirements.txt
```

**No data showing?**
```bash
# Build caches first
python ichimoku_ui.py --build
python ob_ui.py --build

# Then start servers
./start_dashboards.sh
```
