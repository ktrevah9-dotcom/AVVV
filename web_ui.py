"""
Lightweight Flask web UI to view backtest summaries and charts.

Usage:
  # Build cached summary and exit
  python web_ui.py --build

  # Run web server (default host=127.0.0.1, port=5000)
  python web_ui.py

Endpoints:
  /           - Backtest summary (runs backtests if no cache)
  /pair/<pair> - Details and run single backtest for a table (e.g., EUR_USD_daily)
  /chart/<filename> - Serve saved HTML chart files

Notes:
- By default the app will look for `backtest_summary.csv` and chart HTML files in the repo root.
- If cache missing, running the summary will trigger backtests (may take time).
"""

import os
import argparse
import threading
import time
from flask import Flask, request, send_from_directory, redirect, render_template
import pandas as pd

from ichimoku_backtest import run_all_pairs_backtest, run_backtest_from_database
from config import DATABASE_PATH
import plotting
import ichimoku
from backtest_analysis import analyze_backtest_results, format_analysis_for_html, get_analysis_css
from strategy_framework import get_registry
from backtest_runner import run_backtest_with_custom_strategy
from ichimoku_strategy import create_ichimoku_strategy
from rsi_strategy import create_rsi_strategy
try:
    from ob_strategy import create_ob_refined_strategy
except Exception:
    create_ob_refined_strategy = None

APP = Flask(__name__)
CACHE_FILE = "backtest_summary.csv"
CHART_EXT = ".html"

# Background build state (threaded fallback)
_build_lock = threading.Lock()
_build_thread = None
_build_state = {
    "running": False,
    "last_started": None,
    "last_finished": None,
    "last_error": None,
}

# Try to use RQ job queue if available
try:
    import job_queue
    from build_tasks import build_summary as build_tasks_build_summary
    _rq_available = True
except Exception:
    job_queue = None
    build_tasks_build_summary = None
    _rq_available = False


def get_base_css():
    """Return a consistent HTML header + CSS used by pages.

    This function intentionally returns a minimal, well-formed HTML header
    including styles. Templates and route handlers append the page body
    content and closing tags.
    """
    return '''
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial; background: #f7f9fc; color: #111; margin:0; padding:18px; }
    .container { max-width:1100px; margin: 12px auto; background: white; padding:18px; border-radius:8px; box-shadow: 0 8px 30px rgba(12,18,33,0.06); }
    header h1 { margin: 0 0 6px 0; font-size:1.6em; }
    .btn { display:inline-block; padding:10px 16px; border-radius:8px; background: linear-gradient(135deg,#667eea,#764ba2); color:white; text-decoration:none; }
    .btn.secondary { background:#f0f0f0; color:#334155; }
    .results-table { width:100%; border-collapse: collapse; }
    .results-table th, .results-table td { padding:8px 10px; border-bottom:1px solid #eee; }
    .tab-nav { display:flex; gap:12px; margin-bottom:12px; }
    .tab-btn { padding:8px 12px; border-radius:6px; background:#f2f4f8; cursor:pointer; }
    .tab-btn.active { background: linear-gradient(135deg,#667eea,#764ba2); color:white; }
    .tab-content { display:none; }
    .tab-content.active { display:block; }
    .back-link { display:inline-block; margin-top:12px; color:#334155; text-decoration:none; }
    .equity-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(500px, 1fr)); gap: 20px; margin-top: 20px; }
    .equity-card { background: #f9f9f9; border: 1px solid #ddd; border-radius: 8px; padding: 15px; }
    .equity-card h4 { margin: 0 0 10px 0; color: #667eea; }
    .equity-card iframe { width: 100%; height: 400px; border: none; border-radius: 4px; }
    .card-footer { margin-top: 10px; text-align: center; }
    .card-footer a { color: #667eea; text-decoration: none; font-size: 0.9em; }
    .card-footer a:hover { text-decoration: underline; }
  </style>
</head>
<body>
'''


def build_summary(cache_path: str = CACHE_FILE):
    """Synchronous build that delegates to worker-safe `build_tasks.build_summary`.

    This keeps the same behavior while allowing the RQ worker to import
    `build_tasks` and run the job without importing the Flask app.
    """
    # Prefer build_tasks.build_summary (it also builds OB summary). If the
    # import at module load-time didn't set `build_tasks_build_summary`, import
    # and call the function directly so web UI `--build` produces both
    try:
        if build_tasks_build_summary:
            return build_tasks_build_summary(cache_path)
    except Exception:
        pass
    print(f"Build cache created: {cache_path}")


@APP.route("/")
def dashboard():
    """Main dashboard with Ichimoku and OB backtest results."""
    forex_df = None
    if os.path.exists(CACHE_FILE):
        forex_df = pd.read_csv(CACHE_FILE)
    else:
        build_summary_async(CACHE_FILE)
        forex_df = pd.DataFrame([{"Pair": "(building)", "Return [%]": None}])

    if os.path.exists("stock_backtest_summary.csv"):
        stock_df = pd.read_csv("stock_backtest_summary.csv")
    else:
        stock_df = pd.DataFrame([{"Symbol": "(building)", "Return [%]": None}])

    # OB refined strategy summary (generated by build_tasks)
    ob_df = None
    if os.path.exists('ob_backtest_summary.csv'):
        try:
            ob_df = pd.read_csv('ob_backtest_summary.csv')
        except Exception:
            ob_df = None

    # Helper for details link
    def chart_link_fx(pair_text: str):
        try:
            sym = pair_text.replace("/", "_") + "_daily"
            return f'<a href="/pair/{sym}">View Details →</a>'
        except Exception:
            return "(no data)"

    def chart_link_stock(symbol: str):
        try:
            sym = symbol + "_daily"
            return f'<a href="/pair/{sym}">View Details →</a>'
        except Exception:
            return "(no data)"

    fx_display = forex_df.copy()
    fx_display["Details"] = fx_display["Pair"].apply(chart_link_fx)
    if "Chart" in fx_display.columns:
        fx_display = fx_display.drop("Chart", axis=1)
    for col in fx_display.columns:
        if col not in ["Pair", "Details"]:
            try:
                fx_display[col] = fx_display[col].apply(lambda x: f"{x:.2f}" if x is not None else "N/A")
            except:
                pass

    stock_display = stock_df.copy()
    stock_display["Details"] = stock_display["Symbol"].apply(chart_link_stock)
    for col in stock_display.columns:
        if col not in ["Symbol", "Details"]:
            try:
                stock_display[col] = stock_display[col].apply(lambda x: f"{x:.2f}" if x is not None else "N/A")
            except:
                pass

    status_html = ""
    if _build_state.get("running"):
        status_html = f"<div class='status-banner running'><div><span class='building-indicator'>⚙️</span> Build running...</div></div>"
    elif _build_state.get("last_error"):
        status_html = f"<div class='error-box'><strong>Last Build Error:</strong> {_build_state.get('last_error')}</div>"
    else:
        status_html = f"<div class='status-banner success'>✅ All systems operational</div>"

    html = get_base_css()
    # Register default strategies (id -> description) in a shared registry for comparison
    try:
        registry = get_registry()
        # Register if not present
        if registry.get('ichimoku_v1') is None:
            registry.register('ichimoku_v1', create_ichimoku_strategy())
        if registry.get('rsi_v1') is None:
            registry.register('rsi_v1', create_rsi_strategy())
        if create_ob_refined_strategy is not None and registry.get('ob_refined_v1') is None:
            registry.register('ob_refined_v1', create_ob_refined_strategy())
    except Exception:
        registry = None
    # Build strategy checkboxes HTML for the compare tab
    strategy_checkboxes_html = ""
    compare_results_html = ""
    try:
        if registry is not None:
            for sid, desc in registry.list_strategies().items():
                safe_label = sid.replace('_', ' ')
                strategy_checkboxes_html += f'<label style="margin-right:12px;"><input type="checkbox" name="strategies" value="{sid}"> {safe_label}</label>'
    except Exception:
        strategy_checkboxes_html = ""

    html += """
    <div class="container">
        <header>
            <h1>📊 Ichimoku Backtest Dashboard</h1>
            <p style="color: #999; margin-top: 10px;">Real-time FX & Stock trading strategy analysis and equity curve visualization</p>
        </header>
        <div style="margin-top:18px; padding:12px; background:#fafafa; border-radius:8px; display:flex; gap:12px; align-items:center; flex-wrap:wrap;">
            <strong>Quick Strategy:</strong>
            <a href="/strategy/ichimoku_v1" class="btn secondary" style="margin-left:8px;">☁️ Ichimoku</a>
            <a href="/strategy/ob_refined_v1" class="btn secondary" style="margin-left:4px;">🧩 Order Block (OB)</a>
            <a href="/compare" class="btn" style="margin-left:auto;">⚖️ Compare Strategies</a>
        </div>

        <div style="margin-top:18px;">
            <section style="margin-bottom:28px;">
                <h3>📈 Ichimoku Strategy Results (Forex)</h3>
                {forex_table}
                <h4 style="margin-top:12px;">💹 Forex Equity Curves</h4>
                {forex_equity}
            </section>

            <section style="margin-bottom:28px;">
                <h3>📈 Stock Backtest Results</h3>
                {stock_table}
                <h4 style="margin-top:12px;">💹 Stock Equity Curves</h4>
                {stock_equity}
            </section>

            <section style="margin-bottom:28px;">
                <h3>⛏️ Commodity Backtest Results</h3>
                {commodity_table}
                <h4 style="margin-top:12px;">💹 Commodity Equity Curves</h4>
                {commodity_equity}
            </section>

            <section style="margin-bottom:18px;">
                <h3>🧩 OB Refined Strategy Results</h3>
                {ob_table}
            </section>
        </div>

        <hr>
        <div class="button-group">
            <a href="/rebuild_async" class="btn">🔄 Rebuild Summary (Async)</a>
            <a href="/build_status" class="btn secondary">📊 Build Status</a>
        </div>
        <footer>Ichimoku Backtest Dashboard • Powered by Python, Flask & Plotly</footer>
    </div>
    """

    # Render tables and equity curves
    forex_table = fx_display.to_html(escape=False, index=False, classes="results-table")
    stock_table = stock_display.to_html(escape=False, index=False, classes="results-table")
    # OB table
    ob_table = ""
    if ob_df is not None:
        def chart_link_ob(pair_text: str):
            try:
                sym = pair_text.replace('/', '_') + '_daily'
                return f'<a href="/pair/{sym}">View Details →</a>'
            except Exception:
                return '(no data)'

        ob_display = ob_df.copy()
        if 'Pair' in ob_display.columns:
            # Link to pair details and request the OB strategy specifically
            def chart_link_ob_with_strategy(pair_text: str):
                try:
                    sym = pair_text.replace('/', '_') + '_daily'
                    return f'<a href="/pair/{sym}?strategy=ob_refined_v1">View OB Details →</a>'
                except Exception:
                    return '(no data)'

            ob_display['Details'] = ob_display['Pair'].apply(chart_link_ob_with_strategy)
        for col in ob_display.columns:
            if col not in ['Pair', 'Details']:
                try:
                    ob_display[col] = ob_display[col].apply(lambda x: f"{x:.2f}" if pd.notna(x) else "N/A")
                except Exception:
                    pass
        ob_table = ob_display.to_html(escape=False, index=False, classes='results-table')
    else:
        ob_table = "<p>⏳ OB summary not available yet.</p>"

    # Forex equity curves
    forex_equity_files = []
    for pair in ["EUR_USD_daily", "GBP_USD_daily", "USD_JPY_daily", "AUD_USD_daily", "USD_CAD_daily"]:
        eq_file = f"{pair}_equity{CHART_EXT}"
        if os.path.exists(eq_file):
            pair_display = pair.replace("_daily", "").replace("_", "/")
            forex_equity_files.append((pair_display, eq_file, pair))
    forex_equity = ""
    if forex_equity_files:
        forex_equity += "<div class='equity-grid'>"
        for pair_display, eq_file, pair_full in forex_equity_files:
            forex_equity += f"""
            <div class='equity-card'>
                <h4>💰 {pair_display}</h4>
                <iframe src="/chart/{eq_file}"></iframe>
                <div class='card-footer'>
                    <a href="/pair/{pair_full}">View Full Analysis →</a>
                </div>
            </div>
            """
        forex_equity += "</div>"
    else:
        forex_equity += "<p>⏳ No equity curves available yet.</p>"

    # Stock equity curves (if any)
    stock_equity_files = []
    for symbol in stock_df["Symbol"].dropna().unique():
        eq_file = f"{symbol}_daily_equity{CHART_EXT}"
        if os.path.exists(eq_file):
            stock_equity_files.append((symbol, eq_file, f"{symbol}_daily"))
    stock_equity = ""
    if stock_equity_files:
        stock_equity += "<div class='equity-grid'>"
        for symbol, eq_file, pair_full in stock_equity_files:
            stock_equity += f"""
            <div class='equity-card'>
                <h4>💰 {symbol}</h4>
                <iframe src="/chart/{eq_file}"></iframe>
                <div class='card-footer'>
                    <a href="/pair/{pair_full}">View Full Analysis →</a>
                </div>
            </div>
            """
        stock_equity += "</div>"
    else:
        stock_equity += "<p>⏳ No equity curves available yet.</p>"

    # Fill template
    # Insert tables and equity sections using f-string to avoid KeyError from CSS curly braces
    # Commodity table (if available)
    commodity_table = ""
    commodity_equity = ""
    if os.path.exists('commodity_backtest_summary.csv'):
        commodity_df = pd.read_csv('commodity_backtest_summary.csv')
        def chart_link_comm(row):
            try:
                sym = row.replace('=','_') + '_daily'
                return f'<a href="/pair/{sym}">View Details →</a>'
            except Exception:
                return '(no data)'
        comm_display = commodity_df.copy()
        if 'Ticker' in comm_display.columns:
            comm_display['Details'] = comm_display['Ticker'].apply(chart_link_comm)
        commodity_table = comm_display.to_html(escape=False, index=False, classes='results-table')

    html = html.replace("{forex_table}", forex_table)
    html = html.replace("{forex_equity}", forex_equity)
    html = html.replace("{stock_table}", stock_table)
    html = html.replace("{stock_equity}", stock_equity)
    html = html.replace("{commodity_table}", commodity_table)
    html = html.replace("{commodity_equity}", commodity_equity)
    html = html.replace('{strategy_checkboxes}', strategy_checkboxes_html)
    html = html.replace('{compare_results}', compare_results_html)
    return html


@APP.route("/rebuild")
def rebuild():
    if os.path.exists(CACHE_FILE):
        os.remove(CACHE_FILE)
    build_summary(CACHE_FILE)
    return redirect("/")


@APP.route('/compare')
def compare():
    """Run selected strategies on a given pair and return a simple HTML table of results."""
    pair = request.args.get('pair', '')
    strategies = request.args.getlist('strategies')
    if not pair or not strategies:
        return redirect('/')

    # Normalize pair into table name
    table_name = pair
    if '/' in pair:
        table_name = pair.replace('/', '_') + '_daily'
    elif pair.endswith('_daily'):
        table_name = pair
    else:
        # fallback assume daily
        table_name = pair + '_daily'

    registry = get_registry()
    results_rows = []
    for sid in strategies:
        strat = registry.get(sid)
        if strat is None:
            results_rows.append({'Strategy': sid, 'Return [%]': 'N/A', 'Max DD [%]': 'N/A', 'Win Rate [%]': 'N/A', '# Trades': 'N/A'})
            continue
        try:
            stats, df, bt = run_backtest_with_custom_strategy(table_name, strat)
            # Normalize stats access
            if hasattr(stats, '_stats'):
                sm = stats._stats
            elif hasattr(stats, 'stats'):
                sm = stats.stats
            else:
                try:
                    sm = dict(stats)
                except Exception:
                    sm = {}

            results_rows.append({
                'Strategy': sid,
                'Return [%]': sm.get('Return [%]', 'N/A'),
                'Max DD [%]': sm.get('Max. Drawdown [%]', 'N/A'),
                'Win Rate [%]': sm.get('Win Rate [%]', 'N/A'),
                '# Trades': sm.get('# Trades', 'N/A'),
            })
        except Exception as e:
            results_rows.append({'Strategy': sid, 'Return [%]': 'ERR', 'Max DD [%]': str(e), 'Win Rate [%]': 'ERR', '# Trades': 'ERR'})

    # Build HTML table
    table_html = '<table class="results-table"><thead><tr><th>Strategy</th><th>Return [%]</th><th>Max DD [%]</th><th>Win Rate [%]</th><th># Trades</th></tr></thead><tbody>'
    for r in results_rows:
        table_html += f"<tr><td>{r['Strategy']}</td><td>{r['Return [%]']}</td><td>{r['Max DD [%]']}</td><td>{r['Win Rate [%]']}</td><td>{r['# Trades']}</td></tr>"
    table_html += '</tbody></table>'

    html = get_base_css()
    html += "<div class='container'><header><h1>Compare Strategies</h1></header>"
    html += f"<h3>Pair: {table_name}</h3>"
    html += table_html
    html += '<p><a href="/" class="back-link">← Back to Dashboard</a></p>'
    html += '</div>'
    return html


@APP.route("/rebuild_async")
def rebuild_async():
    started = build_summary_async(CACHE_FILE)
    if started:
        return redirect("/")
    else:
        return "A build is already running.", 409


@APP.route("/build_status")
def build_status():
    s = _build_state.copy()
    html = get_base_css()
    html += """
    <div class="container">
        <header>
            <h1>📊 Build Status</h1>
        </header>
    """
    
    if s.get("running"):
        html += "<div class='status-banner running'><span class='building-indicator'>⚙️</span> Build is currently running...</div>"
    else:
        html += "<div class='status-banner success'>✅ Build completed</div>"
    
    html += "<div class='stat-box'>"
    html += f"<strong>Last Started:</strong> <span>{s.get('last_started', 'Never')}</span><br>"
    html += f"<strong>Last Finished:</strong> <span>{s.get('last_finished', 'Never')}</span><br>"
    if s.get('last_error'):
        html += f"<strong style='color: red;'>Last Error:</strong> <span>{s.get('last_error')}</span>"
    html += "</div>"
    
    html += '<p><a href="/" class="back-link">← Back to Dashboard</a></p>'
    html += '</div>'
    return html


@APP.route('/strategy/<strategy_id>')
def strategy_page(strategy_id: str):
    """Render a per-strategy page using a Jinja template.

    The template shows three nested tabs (Forex, Stocks, Commodities) and
    expects `forex_table`, `stock_table`, and `commodity_table` HTML fragments.
    """
    # Helper to find candidate summary files for each asset class
    def find_summary_files(strategy_id, cls):
        candidates = []
        base = strategy_id
        if cls == 'forex':
            candidates.append(f"{base}_backtest_summary.csv")
            candidates.append("backtest_summary.csv")
        elif cls == 'stock':
            candidates.append(f"{base}_stock_backtest_summary.csv")
            candidates.append("stock_backtest_summary.csv")
        elif cls == 'commodity':
            candidates.append(f"{base}_commodity_backtest_summary.csv")
            candidates.append("commodity_backtest_summary.csv")
        return [p for p in candidates if os.path.exists(p)]

    # Default placeholders
    forex_table = "<p>⏳ No Forex summary available for this strategy.</p>"
    stock_table = "<p>⏳ No Stock summary available for this strategy.</p>"
    commodity_table = "<p>⏳ No Commodity summary available for this strategy.</p>"

    fx_files = find_summary_files(strategy_id, 'forex')
    if fx_files:
        try:
            df_fx = pd.read_csv(fx_files[0])
            # Add Equity thumbnail column if equity files exist
            try:
                equity_col = []
                for idx, row in df_fx.iterrows():
                    # Expect Pair like 'EUR/USD'
                    pair_text = str(row.get('Pair', ''))
                    sym = pair_text.replace('/', '_') + '_daily_equity' + CHART_EXT
                    if os.path.exists(sym):
                        thumb = f'<a href="/chart/{sym}" target="_blank"><iframe src="/chart/{sym}" style="width:260px;height:140px;border:none;"></iframe></a>'
                    else:
                        thumb = '—'
                    equity_col.append(thumb)
                if equity_col:
                    df_fx['Equity'] = equity_col
            except Exception:
                pass
            forex_table = df_fx.to_html(escape=False, index=False, classes='results-table')
        except Exception:
            forex_table = "<p>⚠️ Could not read Forex summary file.</p>"

    st_files = find_summary_files(strategy_id, 'stock')
    if st_files:
        try:
            df_st = pd.read_csv(st_files[0])
            # Add equity thumbnails for stocks
            try:
                eqs = []
                for idx, row in df_st.iterrows():
                    sym = str(row.get('Symbol', ''))
                    eq_file = f"{sym}_daily_equity{CHART_EXT}"
                    if os.path.exists(eq_file):
                        eqs.append(f'<a href="/chart/{eq_file}" target="_blank"><iframe src="/chart/{eq_file}" style="width:260px;height:140px;border:none;"></iframe></a>')
                    else:
                        eqs.append('—')
                if eqs:
                    df_st['Equity'] = eqs
            except Exception:
                pass
            stock_table = df_st.to_html(escape=False, index=False, classes='results-table')
        except Exception:
            stock_table = "<p>⚠️ Could not read Stock summary file.</p>"

    comm_files = find_summary_files(strategy_id, 'commodity')
    if comm_files:
        try:
            df_comm = pd.read_csv(comm_files[0])
            # Add equity thumbnails for commodities
            try:
                comm_eqs = []
                for idx, row in df_comm.iterrows():
                    ticker = str(row.get('Ticker', ''))
                    table_fn = ticker.replace('=', '_') + '_daily_equity' + CHART_EXT
                    if os.path.exists(table_fn):
                        comm_eqs.append(f'<a href="/chart/{table_fn}" target="_blank"><iframe src="/chart/{table_fn}" style="width:260px;height:140px;border:none;"></iframe></a>')
                    else:
                        comm_eqs.append('—')
                if comm_eqs:
                    df_comm['Equity'] = comm_eqs
            except Exception:
                pass
            commodity_table = df_comm.to_html(escape=False, index=False, classes='results-table')
        except Exception:
            commodity_table = "<p>⚠️ Could not read Commodity summary file.</p>"

    # If no CSV summaries found, attempt live DB pulls for each asset class
    if forex_table.startswith('<p>') and stock_table.startswith('<p>') and commodity_table.startswith('<p>'):
        try:
            from config import DATABASE_PATH, STOCKS_DB_PATH, COMMODITIES_DB_PATH
            from database import list_tables, load_from_database

            def build_live_html(db_path):
                try:
                    tables = list_tables(db_path)
                    rows = []
                    for t in tables:
                        try:
                            df = load_from_database(t, db_path)
                            if df is None or len(df) == 0:
                                continue
                            latest = df['Close'].iloc[-1] if 'Close' in df.columns else 'N/A'
                            updated = str(df.index[-1])[:10] if hasattr(df.index, '__getitem__') else 'N/A'
                            rows.append({'Pair': t.replace('_daily', '').replace('_', '/'), 'Records': len(df), 'Latest': f"{latest:.4f}" if isinstance(latest, (int, float)) else latest, 'Updated': updated})
                        except Exception:
                            continue
                    if rows:
                        return pd.DataFrame(rows).to_html(escape=False, index=False, classes='results-table')
                except Exception:
                    return '<p>⏳ No live data available</p>'
                return '<p>⏳ No live data available</p>'

            forex_table = build_live_html(DATABASE_PATH)
            stock_table = build_live_html(STOCKS_DB_PATH)
            commodity_table = build_live_html(COMMODITIES_DB_PATH)
        except Exception:
            # keep the placeholders if DB pull fails
            pass

    # Determine CSV download links (prefer per-strategy files)
    forex_csv = None
    stock_csv = None
    commodity_csv = None
    ob_stock_csv = None
    ob_commodity_csv = None

    # pick first existing candidate for each
    fx_cands = [f"{strategy_id}_backtest_summary.csv", 'backtest_summary.csv']
    for c in fx_cands:
        if os.path.exists(c):
            forex_csv = c
            break
    st_cands = [f"{strategy_id}_stock_backtest_summary.csv", 'stock_backtest_summary.csv']
    for c in st_cands:
        if os.path.exists(c):
            stock_csv = c
            break
    comm_cands = [f"{strategy_id}_commodity_backtest_summary.csv", 'commodity_backtest_summary.csv']
    for c in comm_cands:
        if os.path.exists(c):
            commodity_csv = c
            break
    if os.path.exists('ob_stock_backtest_summary.csv'):
        ob_stock_csv = 'ob_stock_backtest_summary.csv'
    if os.path.exists('ob_commodity_backtest_summary.csv'):
        ob_commodity_csv = 'ob_commodity_backtest_summary.csv'

    # Select appropriate template based on strategy_id
    template_name = 'strategy_template.html'  # default
    if 'ichimoku' in strategy_id.lower():
        template_name = 'ichimoku_ui.html'
    elif 'ob' in strategy_id.lower():
        template_name = 'ob_ui.html'
    
    # Render Jinja template
    try:
        return render_template(template_name, strategy_id=strategy_id,
                               forex_table=forex_table, stock_table=stock_table,
                               commodity_table=commodity_table,
                               forex_csv=forex_csv, stock_csv=stock_csv, commodity_csv=commodity_csv,
                               ob_stock_csv=ob_stock_csv, ob_commodity_csv=ob_commodity_csv)
    except Exception as e:
        # Fallback to inline HTML if templating fails
        html = get_base_css()
        html += f"<div class='container'><h1>Strategy: {strategy_id}</h1><p>Template error: {e}</p></div>"
        return html


@APP.route("/pair/<pair>")
def pair_details(pair: str):
    try:
        # Determine which database to use based on pair name
        from config import STOCK_SYMBOLS, COMMODITY_SYMBOLS, STOCKS_DB_PATH, COMMODITIES_DB_PATH

        # Allow caller to request a specific strategy via query param
        strategy_id = request.args.get('strategy')

        # Check which DB to use
        base_symbol = pair.split('_')[0].upper()
        if base_symbol in [s.upper() for s in STOCK_SYMBOLS]:
            db_path = STOCKS_DB_PATH
        elif any(pair.startswith(sym.replace('=', '_')) for sym in COMMODITY_SYMBOLS):
            db_path = COMMODITIES_DB_PATH
        else:
            db_path = DATABASE_PATH

        # If a strategy id is provided, try to run that strategy via registry/backtest_runner
        if strategy_id:
            try:
                from strategy_framework import get_registry
                from backtest_runner import run_backtest_with_custom_strategy
                registry = get_registry()
                strat = registry.get(strategy_id)
                if strat is None:
                    raise ValueError(f"Strategy not found: {strategy_id}")
                stats, df, bt = run_backtest_with_custom_strategy(pair, strat, db_path=db_path, show_plot=False)
            except Exception as e:
                raise
        else:
            # Default: Ichimoku backtest
            stats, df, bt = run_backtest_from_database(pair, db_path=db_path, show_plot=False)
    except Exception as e:
        html = get_base_css()
        html += f"""
        <div class="container">
            <div class="error-box">
                <h2>Error</h2>
                <p>Could not run backtest for {pair}</p>
                <pre>{str(e)}</pre>
            </div>
            <a href="/" class="back-link">← Back to Dashboard</a>
        </div>
        """
        return html, 400

    pair_display = pair.replace("_daily", "").replace("_", "/")
    
    # Collect stats for display
    stats_dict = {}
    for key in ["Return [%]", "Max. Drawdown [%]", "Win Rate [%]", "# Trades", "Exposure Time [%]"]:
        val = stats.get(key, "N/A")
        if isinstance(val, float):
            stats_dict[key] = f"{val:.2f}"
        else:
            stats_dict[key] = str(val)

    # Generate analysis
    analysis = analyze_backtest_results(stats, pair=pair_display)
    analysis_html = format_analysis_for_html(analysis)

    html = get_base_css()
    html += get_analysis_css()
    html += f"""
    <div class="container">
        <header>
            <h1>📊 {pair_display} Analysis</h1>
            <p style="color: #999;">Detailed backtest results and charts</p>
        </header>
    """
    
    html += "<h3>📈 Performance Metrics</h3>"
    html += "<div class='stats-list'>"
    
    metrics = [
        ("Return [%]", "📊", stats_dict.get("Return [%]", "N/A")),
        ("Max Drawdown [%]", "📉", stats_dict.get("Max. Drawdown [%]", "N/A")),
        ("Win Rate [%]", "🎯", stats_dict.get("Win Rate [%]", "N/A")),
        ("# Trades", "💹", stats_dict.get("# Trades", "N/A")),
        ("Exposure [%]", "⏱️", stats_dict.get("Exposure Time [%]", "N/A")),
    ]
    
    for label, icon, value in metrics:
        html += f"""
        <div class='stat-box'>
            <strong>{icon} {label}</strong>
            <span>{value}</span>
        </div>
        """
    
    html += "</div>"
    
    # Add analysis section
    html += "<h3>💡 AI-Generated Analysis & Insights</h3>"
    html += analysis_html

    # Charts section
    html += "<h3>📊 Charts</h3>"
    html += "<div class='equity-grid'>"
    
    charts = []
    
    # Equity curve
    try:
        eq_html = f"{pair}_equity{CHART_EXT}"
        equity_series = getattr(stats, '_equity_series', None)
        if equity_series is None:
            equity_df = getattr(stats, '_equity_df', None)
            if equity_df is not None and 'Equity' in equity_df.columns:
                equity_series = equity_df['Equity']

        if equity_series is not None:
            plotting.plot_equity_curve(equity_series, title=f"Equity Curve: {pair_display}", filename=eq_html, show=False)
            charts.append((f"💰 Equity Curve", eq_html))
    except Exception as e:
        print(f"Equity chart error: {e}")

    # Clean candlestick chart
    try:
        clean_html = f"{pair}_clean{CHART_EXT}"
        df_clean = df.copy()
        rename_map = {}
        for orig in ['Open','High','Low','Close']:
            if orig in df_clean.columns:
                rename_map[orig] = orig.lower()
        df_clean = df_clean.rename(columns=rename_map)
        plotting.save_candlestick_html(df_clean, clean_html, title=f"{pair_display} - Clean Chart")
        charts.append((f"📈 Candlestick Chart", clean_html))
    except Exception as e:
        print(f"Clean chart error: {e}")

    # Ichimoku chart
    try:
        ann_html = f"{pair}_ichimoku{CHART_EXT}"
        fig = ichimoku.plot_signals_ichimoku(df, 0, len(df) - 1, show_cloud=True, show=False)
        fig.write_html(ann_html)
        charts.append((f"☁️ Ichimoku Analysis", ann_html))
    except Exception as e:
        print(f"Ichimoku chart error: {e}")

    for chart_label, chart_file in charts:
        html += f"""
        <div class='equity-card clickable' onclick="openModal('{chart_file}', '{chart_label}')">
            <h4>{chart_label}</h4>
            <iframe src="/chart/{chart_file}" onclick="event.stopPropagation()"></iframe>
        </div>
        """

    html += "</div>"
    
    # Add modal for chart expansion
    html += """
    <div id="chartModal" class="modal">
        <div class="modal-content">
            <div class="modal-header">
                <span id="modalTitle">Chart</span>
                <span class="close-btn" onclick="closeModal()">&times;</span>
            </div>
            <div class="modal-body">
                <iframe id="modalIframe"></iframe>
            </div>
        </div>
    </div>
    
    <script>
        function openModal(chartFile, chartLabel) {
            const modal = document.getElementById('chartModal');
            const iframe = document.getElementById('modalIframe');
            const title = document.getElementById('modalTitle');
            
            iframe.src = '/chart/' + chartFile;
            title.textContent = chartLabel + ' - Full View';
            modal.style.display = 'block';
        }
        
        function closeModal() {
            const modal = document.getElementById('chartModal');
            modal.style.display = 'none';
        }
        
        // Close modal when clicking outside
        window.onclick = function(event) {
            const modal = document.getElementById('chartModal');
            if (event.target == modal) {
                modal.style.display = 'none';
            }
        }
        
        // Close modal on Escape key
        document.addEventListener('keydown', function(event) {
            if (event.key === 'Escape') {
                closeModal();
            }
        });
    </script>
    
    <hr>
    <a href="/" class="back-link">← Back to Dashboard</a>
    <footer>Ichimoku Backtest Dashboard • Powered by Python, Flask & Plotly</footer>
    </div>
    """
    return html


@APP.route("/chart/<filename>")
def serve_chart(filename):
    return send_from_directory(".", filename)


def main():
    parser = argparse.ArgumentParser(description="Ichimoku Backtest Web UI")
    parser.add_argument("--build", action="store_true", help="Build cache and exit")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind to")
    parser.add_argument("--port", type=int, default=5000, help="Port to bind to")
    args = parser.parse_args()

    if args.build:
        print("Building cache...")
        build_summary(CACHE_FILE)
        print(f"Cache saved to {CACHE_FILE}")
        return

    print(f"Starting web server on http://{args.host}:{args.port}")
    APP.run(host=args.host, port=args.port, debug=True)


if __name__ == "__main__":
    main()
