"""
Order Block (OB) - Strategy wrapper for the strategy framework

This module provides `OBRefinedStrategy` implementing `BaseStrategy` so the
refined OB setup from `ob_refined_strategy.py` can be used with the project's
strategy framework and `run_backtest_with_strategy` utilities.

It marks per-bar `signal` values (1 long, -1 short, 0 none) when an OB
mitigation+confirmation entry is detected within the configured window.
"""
from typing import Any, Dict
import pandas as pd

from strategy_framework import BaseStrategy


class OBRefinedStrategy(BaseStrategy):
    """Wraps the refined OB script as a framework-compatible strategy.

    Notes:
    - The underlying implementation in `ob_refined_strategy` uses lower-case
      column names (`open, high, low, close`). This wrapper converts the
      incoming DataFrame columns appropriately, copies back important
      indicator columns (ATR, EMA) and produces a `signal` column for
      the `SignalStrategy` backtester.
    """

    def __init__(
        self,
        name: str = "ob_refined",
        ema_length: int = 50,
        atr_length: int = 14,
        atr_threshold: float = 0.0060,
        entry_wait: int = 60,
        lookback: int = 10,
    ):
        super().__init__(name=name, description=f"Refined OB strategy (EMA={ema_length})")
        self.ema_length = ema_length
        self.atr_length = atr_length
        self.atr_threshold = atr_threshold
        self.entry_wait = entry_wait
        self.lookback = lookback

    def add_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add ATR and EMA columns expected by the backtester.

        The strategy framework helpers expect uppercase column names (`High`),
        so the incoming DataFrame is assumed to have `Open,High,Low,Close`.
        """
        print(f"   📊 Adding OB indicators (EMA={self.ema_length}, ATR={self.atr_length})")

        # Ensure expected columns exist
        required = {"Open", "High", "Low", "Close"}
        if not required.issubset(set(df.columns)):
            raise ValueError(f"DataFrame must contain columns: {required}")

        # Use framework helpers to add ATR and EMA (these produce 'ATR' and 'EMA_{n}')
        df = self.add_atr(df, length=self.atr_length)
        df = self.add_ema(df, column='Close', length=self.ema_length, name=f'EMA_{self.ema_length}')

        return df

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Detect OB entries and populate `signal` column (1 long, -1 short).

        This function builds a lowercase copy for use with the original
        detection helpers in `ob_refined_strategy` and mirrors indicator
        columns back to the upper-case DataFrame used by the backtester.
        """
        print("   🎯 Generating OB signals")

        # Prepare lowercase copy for the detection functions
        df_l = df[['Open', 'High', 'Low', 'Close']].copy()
        df_l.columns = ['open', 'high', 'low', 'close']
        df_l.index = df.index

        # Import implementation lazily to avoid heavy imports at module load
        import ob_refined_strategy as ob_impl

        # Compute indicators using existing implementation (adds 'ema' and 'atr')
        df_l = ob_impl.compute_indicators(df_l, ema_span=self.ema_length, atr_span=self.atr_length)

        # Mirror indicator names back to the main DataFrame
        df['ATR'] = df_l['atr'].values
        df[f'EMA_{self.ema_length}'] = df_l['ema'].values

        # Initialize signal column
        df['signal'] = 0

        # Detect order blocks (lazy import already done above)
        ob_df = ob_impl.detect_order_blocks(df_l, lookback=self.lookback)

        # Helper to get index location
        def idx_of(ts):
            try:
                return df_l.index.get_loc(ts)
            except KeyError:
                return df_l.index.searchsorted(ts)

        highs = df_l['high'].values
        lows = df_l['low'].values
        opens = df_l['open'].values
        closes = df_l['close'].values
        n = len(df_l)

        for _, row in ob_df.iterrows():
            typ = row['type']
            bos_i = idx_of(row['bos_date'])
            if bos_i is None or bos_i >= n - 1:
                continue

            ob_open = row['ob_open']
            ob_close = row['ob_close']
            ob_low = row['ob_low']
            ob_high = row['ob_high']
            mid = (ob_open + ob_close) / 2.0

            # Search for mitigation + confirmation within window
            start = bos_i + 1
            end = min(bos_i + 1 + self.entry_wait, n)
            entry_i = None

            if typ == 'Bullish':
                for i in range(start, end):
                    if lows[i] <= mid:
                        if closes[i] > opens[i] and closes[i] > mid:
                            if df_l['ema'].iloc[i] is not None and df_l['atr'].iloc[i] >= self.atr_threshold:
                                entry_i = i
                                break
                if entry_i is None:
                    continue
                # Mark long signal at the entry bar
                df.at[df.index[entry_i], 'signal'] = 1

            else:  # Bearish
                for i in range(start, end):
                    if highs[i] >= mid:
                        if closes[i] < opens[i] and closes[i] < mid:
                            if df_l['ema'].iloc[i] is not None and df_l['atr'].iloc[i] >= self.atr_threshold:
                                entry_i = i
                                break
                if entry_i is None:
                    continue
                df.at[df.index[entry_i], 'signal'] = -1

        return df

    def get_parameters(self) -> Dict[str, Any]:
        return {
            'ema_length': self.ema_length,
            'atr_length': self.atr_length,
            'atr_threshold': self.atr_threshold,
            'entry_wait': self.entry_wait,
            'lookback': self.lookback,
        }


def create_ob_refined_strategy(**kwargs) -> OBRefinedStrategy:
    """Factory for creating an OBRefinedStrategy instance."""
    return OBRefinedStrategy(**kwargs)
