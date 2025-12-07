"""
Background tasks for builds (RQ worker-friendly).

This module exposes `build_summary` which runs the multi-pair backtest
and writes `backtest_summary.csv`. It is intentionally standalone so an
RQ worker can import and execute it without importing the Flask app.
"""
import pandas as pd
from ichimoku_backtest import run_all_pairs_backtest, run_backtest_from_database
from backtest_runner import run_all_pairs_with_strategy, run_backtest_with_custom_strategy
from ob_strategy import create_ob_refined_strategy
from stock_backtest_runner import create_stock_comparison_csv, run_all_stocks_backtest
from config import STOCK_SYMBOLS, COMMODITY_SYMBOLS, COMMODITY_NAMES, STOCKS_DB_PATH, COMMODITIES_DB_PATH
import pandas as pd


def build_summary(cache_path: str = "backtest_summary.csv") -> pd.DataFrame:
    """Run multi-pair backtests and save summary CSV to cache_path.

    Additionally build per-asset-class summaries for stocks and commodities,
    and produce per-strategy CSVs for the OB strategy where possible.

    Returns the main forex summary DataFrame.
    """
    print("[build_tasks] Running multi-pair backtests (worker)")
    df_summary = run_all_pairs_backtest(show_plot=False)
    df_summary.to_csv(cache_path, index=False)
    print(f"[build_tasks] Summary saved to {cache_path}")

    # Also run the refined OB strategy across all pairs and save a separate summary
    try:
        print("[build_tasks] Running OB refined strategy across all pairs...")
        ob_strategy = create_ob_refined_strategy()
        ob_summary = run_all_pairs_with_strategy(ob_strategy)
        ob_summary.to_csv('ob_backtest_summary.csv', index=False)
        print("[build_tasks] OB summary saved to ob_backtest_summary.csv")
    except Exception as e:
        print(f"[build_tasks] Warning: OB summary build failed: {e}")

    # Stocks: write Ichimoku stock summary
    try:
        print("[build_tasks] Building Ichimoku stock summary...")
        try:
            # Prefer the helper if available
            create_stock_comparison_csv(STOCK_SYMBOLS, output_file='stock_backtest_summary.csv')
        except Exception:
            stock_summary = run_all_stocks_backtest(STOCK_SYMBOLS)
            stock_summary.to_csv('stock_backtest_summary.csv', index=False)
        print("[build_tasks] Stock summary saved to stock_backtest_summary.csv")
    except Exception as e:
        print(f"[build_tasks] Warning: stock summary build failed: {e}")

    # Commodities: run Ichimoku backtest across configured commodity symbols
    try:
        print("[build_tasks] Running Ichimoku backtests for commodities...")
        comm_rows = []
        for sym in COMMODITY_SYMBOLS:
            table = sym.replace('=', '_') + '_daily'
            try:
                stats, _, _ = run_backtest_from_database(table, db_path=COMMODITIES_DB_PATH, show_plot=False)
                comm_rows.append({
                    'Ticker': sym,
                    'Name': COMMODITY_NAMES.get(sym, sym),
                    'Return [%]': stats.get('Return [%]', None),
                    'Max. Drawdown [%]': stats.get('Max. Drawdown [%]', None),
                    'Win Rate [%]': stats.get('Win Rate [%]', None),
                    '# Trades': stats.get('# Trades', None),
                    'Exposure Time [%]': stats.get('Exposure Time [%]', None),
                })
            except Exception as e:
                print(f"   ⚠️ Commodity {sym} failed: {e}")
                comm_rows.append({'Ticker': sym, 'Name': COMMODITY_NAMES.get(sym, sym), 'Error': str(e)})
        comm_df = pd.DataFrame(comm_rows)
        comm_df.to_csv('commodity_backtest_summary.csv', index=False)
        print("[build_tasks] Commodity summary saved to commodity_backtest_summary.csv")
    except Exception as e:
        print(f"[build_tasks] Warning: commodity summary build failed: {e}")

    # Additionally, run OB strategy across Stocks and Commodities (per-strategy CSVs)
    try:
        if create_ob_refined_strategy is not None:
            ob_strategy = create_ob_refined_strategy()
            # OB across stocks
            print('[build_tasks] Running OB refined strategy across stocks...')
            stock_rows = []
            for sym in STOCK_SYMBOLS:
                table = f"{sym}_daily"
                try:
                    stats, _, _ = run_backtest_with_custom_strategy(table, ob_strategy, db_path=STOCKS_DB_PATH, show_plot=False)
                    stock_rows.append({
                        'Symbol': sym,
                        'Return [%]': stats.get('Return [%]', None),
                        'Max. Drawdown [%]': stats.get('Max. Drawdown [%]', None),
                        'Win Rate [%]': stats.get('Win Rate [%]', None),
                        '# Trades': stats.get('# Trades', None),
                        'Exposure Time [%]': stats.get('Exposure Time [%]', None),
                    })
                except Exception as e:
                    print(f"   ⚠️ OB stock {sym} failed: {e}")
                    stock_rows.append({'Symbol': sym, 'Error': str(e)})
            pd.DataFrame(stock_rows).to_csv('ob_stock_backtest_summary.csv', index=False)
            print('[build_tasks] OB stock summary saved to ob_stock_backtest_summary.csv')

            # OB across commodities
            print('[build_tasks] Running OB refined strategy across commodities...')
            ob_comm_rows = []
            for sym in COMMODITY_SYMBOLS:
                table = sym.replace('=', '_') + '_daily'
                try:
                    stats, _, _ = run_backtest_with_custom_strategy(table, ob_strategy, db_path=COMMODITIES_DB_PATH, show_plot=False)
                    ob_comm_rows.append({
                        'Ticker': sym,
                        'Name': COMMODITY_NAMES.get(sym, sym),
                        'Return [%]': stats.get('Return [%]', None),
                        'Max. Drawdown [%]': stats.get('Max. Drawdown [%]', None),
                        'Win Rate [%]': stats.get('Win Rate [%]', None),
                        '# Trades': stats.get('# Trades', None),
                        'Exposure Time [%]': stats.get('Exposure Time [%]', None),
                    })
                except Exception as e:
                    print(f"   ⚠️ OB commodity {sym} failed: {e}")
                    ob_comm_rows.append({'Ticker': sym, 'Name': COMMODITY_NAMES.get(sym, sym), 'Error': str(e)})
            pd.DataFrame(ob_comm_rows).to_csv('ob_commodity_backtest_summary.csv', index=False)
            print('[build_tasks] OB commodity summary saved to ob_commodity_backtest_summary.csv')
    except Exception as e:
        print(f"[build_tasks] Warning: OB per-asset summaries failed: {e}")

    return df_summary
