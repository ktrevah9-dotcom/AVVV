"""Ichimoku Strategy Dashboard on Port 5001"""
import os
from flask import Flask
import pandas as pd

APP = Flask(__name__)

@APP.route("/")
def dashboard():
    try:
        forex_html = "<p>Loading Forex...</p>"
        stock_html = "<p>Loading Stocks...</p>"
        commodity_html = "<p>Loading Commodities...</p>"
        
        if os.path.exists("backtest_summary.csv"):
            try:
                df = pd.read_csv("backtest_summary.csv")
                forex_html = df.to_html(classes='results-table', index=False, escape=False)
            except Exception as e:
                forex_html = f"<p>Error: {str(e)}</p>"
        
        if os.path.exists("stock_backtest_summary.csv"):
            try:
                df = pd.read_csv("stock_backtest_summary.csv")
                stock_html = df.to_html(classes='results-table', index=False, escape=False)
            except Exception as e:
                stock_html = f"<p>Error: {str(e)}</p>"
        
        if os.path.exists("commodity_backtest_summary.csv"):
            try:
                df = pd.read_csv("commodity_backtest_summary.csv")
                commodity_html = df.to_html(classes='results-table', index=False, escape=False)
            except Exception as e:
                commodity_html = f"<p>Error: {str(e)}</p>"

        html = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ichimoku Strategy Dashboard</title>
  <style>
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body { font-family: 'Segoe UI', Tahoma, Geneva; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: #333; min-height: 100vh; padding: 20px; }
    .container { max-width: 1200px; margin: 0 auto; }
    .header { background: white; padding: 40px; border-radius: 12px; box-shadow: 0 10px 40px rgba(0,0,0,0.15); margin-bottom: 30px; text-align: center; }
    .header h1 { font-size: 2.8em; color: #667eea; margin-bottom: 10px; }
    .header p { color: #666; font-size: 1.1em; margin-bottom: 20px; }
    .nav-buttons { display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; }
    .nav-buttons a { padding: 10px 20px; border-radius: 8px; background: linear-gradient(135deg, #667eea, #764ba2); color: white; text-decoration: none; font-weight: 600; transition: all 0.3s ease; }
    .nav-buttons a:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(102, 126, 234, 0.4); }
    .nav-buttons a.ob { background: linear-gradient(135deg, #f093fb, #f5576c); }
    .nav-buttons a.main { background: white; color: #667eea; border: 2px solid #667eea; }
    .card { background: white; border-radius: 12px; padding: 30px; box-shadow: 0 10px 40px rgba(0,0,0,0.15); margin-bottom: 30px; }
    .card h2 { color: #667eea; margin-bottom: 20px; font-size: 1.6em; }
    .tab-nav { display: flex; gap: 10px; margin-bottom: 20px; border-bottom: 2px solid #f0f0f0; }
    .tab-btn { padding: 12px 20px; border: none; background: transparent; cursor: pointer; color: #999; font-weight: 600; border-bottom: 3px solid transparent; margin-bottom: -2px; transition: all 0.3s ease; }
    .tab-btn.active { color: #667eea; border-bottom-color: #667eea; }
    .tab-content { display: none; }
    .tab-content.active { display: block; }
    .results-table { width: 100%; border-collapse: collapse; margin-top: 15px; }
    .results-table th { background: linear-gradient(135deg, #667eea, #764ba2); color: white; padding: 12px; text-align: left; font-weight: 600; }
    .results-table td { padding: 12px; border-bottom: 1px solid #eee; }
    .results-table tbody tr:hover { background: #f5f7fa; }
    footer { text-align: center; color: white; margin-top: 40px; }
  </style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>☁️ Ichimoku Strategy</h1>
    <p>Cloud-based trend-following backtest results</p>
    <div class="nav-buttons">
      <a href="http://127.0.0.1:5000" class="main">🏠 Main</a>
      <a href="/" style="background: white; color: #667eea; border: 2px solid #667eea;">📊 Ichimoku</a>
      <a href="http://127.0.0.1:5002" class="ob">🧩 Order Block</a>
    </div>
  </div>
  <div class="card">
    <h2>📊 Ichimoku Backtest Results</h2>
    <div class="tab-nav">
      <button class="tab-btn active" data-tab="forex">💱 Forex</button>
      <button class="tab-btn" data-tab="stock">📈 Stocks</button>
      <button class="tab-btn" data-tab="commodity">⛏️ Commodities</button>
    </div>
    <div id="tab-forex" class="tab-content active">
      <h3>💱 Forex</h3>
      """ + forex_html + """
    </div>
    <div id="tab-stock" class="tab-content">
      <h3>📈 Stocks</h3>
      """ + stock_html + """
    </div>
    <div id="tab-commodity" class="tab-content">
      <h3>⛏️ Commodities</h3>
      """ + commodity_html + """
    </div>
  </div>
  <footer>☁️ Ichimoku Strategy Dashboard</footer>
</div>
<script>
document.querySelectorAll('.tab-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
  });
});
</script>
</body>
</html>"""
        return html
    except Exception as e:
        return f"<h2>Error: {str(e)}</h2><pre>{str(e)}</pre>"

if __name__ == "__main__":
    APP.run(host="127.0.0.1", port=5001, debug=True)
