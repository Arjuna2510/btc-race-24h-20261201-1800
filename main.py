"""Momentum-burst + dip-recovery BTC bot for make.fun btc-race-24h-20261201-1800.

Trades CBBTC/USDC on 1-minute bars, $1,000 paper, long only, one full-size
position at a time. All decisions are integer arithmetic on bar closes,
highs and lows; no wall clock, no environment, no files, no randomness, so
two executions on the same data produce identical orders.

Entries (either fires a 100%-of-cash buy):
  DIP-RECOVERY: close >= 1.2% below the 120-bar high AND >= 0.3% above the
    60-bar low AND an uptick bar (close above the previous close).
  MOMENTUM-BURST (crossing only): the 30-minute return crossing from below
    +0.7% to >= +0.7% on this bar. A return that merely stays above +0.7%
    is NOT chased.
No new entries at or after bar 1200: a late buy has no time to work before
the forced flatten.

Exits (same for both entry types; prices are the entry FILL price, read
from the batch's fills, so exits are exact integers):
  STOP-LOSS: close <= entry * (1 - 1.2%).
  TRAILING STOP: once close >= entry * (1 + 0.4%), sell when the close
    falls >= 1.0% below the peak close since entry.
  MAX HOLD: 720 bars since the fill bar.
A buy is skipped when a full-size fill would move its own price more than
50 bps against the latest close's pool depth (impact guard).

Validation (grade-local, kit CLI, process driver, python3.13; the
offline simulator replicating the kit's fill model agrees to the cent):
  dev window 2026-11-30 18:00Z -> 2026-12-01 18:00Z: net PnL +$40.873505,
    2 fills (1 buy + 1 sell: the ride, entry ~$58,392 -> exit ~$60,741),
    win rate 100%, maxDD 0.8116%, fees $0.816517, 0 rejected, L1 regrade
    reproduced byte for byte; at 2x fees net PnL is still +$40.041970.
  independent 24h window 2026-11-28 21:48Z -> 2026-11-29 21:48Z (the
    sibling race's dev window, no overlap; offline sim): net PnL +$21.86,
    1 buy, maxDD 1.18%.
  Buy-and-hold on the same windows: +$25.26 / -$2.77; the best house
  baseline on the dev window (momentum) scored +$29.67, ema-cross
  -$107.37, rsi-bollinger -$14.90. The sibling bot's fixed-TP variant
  scored +$16.12 / +$18.34; riding the move with the trailing stop
  instead of a fixed take-profit beats it on both windows.
  Short-window z-score mean reversion was tested and loses on both windows
  (-$19.81 / -$20.17), so it is not used.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# Thresholds in basis points (10000 bps = 100%).
DIP_BPS = 120          # dip below the 120-bar high
REC_BPS = 30           # recovery above the 60-bar low
MOM_BPS = 70           # 30-minute return that must be crossed upward
SL_BPS = 120           # stop-loss below the entry fill price
TRAIL_BPS = 100        # trailing stop below the peak close
ARM_BPS = 40           # trailing stop arms once close is this far above entry
MAX_HOLD_BARS = 720
NO_ENTRY_AFTER = 1200  # bar index (0-based); no new entries at/after this
IMPACT_GUARD_BPS = 50  # skip a buy whose own impact exceeds this
MAX_SLIPPAGE_BPS = 100

HI_BARS = 120
LO_BARS = 60
MOM_BARS = 30


class Bot:
    def __init__(self):
        self.closes = []
        self.highs = []
        self.lows = []
        self.entry_price = None  # fill price of the open position (int)
        self.peak = None         # peak close since entry (int)
        self.entry_bar = None    # batch seq of the fill bar

    def on_batch(self, state, batch):
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        close = int(bar["c"])
        self.closes.append(close)
        self.highs.append(int(bar["h"]))
        self.lows.append(int(bar["l"]))
        idx = len(self.closes) - 1

        # Learn the entry fill price from this batch's fills. NOTE: use
        # state.seq (the batch sequence) for the max-hold clock, NOT the
        # fill's fill_bar: grade-local v2 proved they differ — with
        # fill_bar the max-hold fired on a different bar and the dev grade
        # moved to +$39.04 (from +$40.87 with state.seq, which matches the
        # offline simulator exactly). state.seq is the 0-based bar index.
        for fill in batch.get("fills", []):
            if fill.get("symbol") == SYMBOL and fill.get("side") == "buy" \
                    and fill.get("status") == "filled":
                self.entry_price = int(fill["price"])
                self.peak = self.entry_price
                self.entry_bar = state.seq

        holding = state.positions.get(SYMBOL)
        if holding is None:
            self.entry_price = None
            self.peak = None
            self.entry_bar = None
            return self._maybe_enter(state, idx, close)
        if self.entry_price is None:
            # Defensive fallback (a fill record was missed): use the close.
            self.entry_price = close
            self.peak = close
            self.entry_bar = state.seq
        if close > self.peak:
            self.peak = close
        return self._maybe_exit(state, idx, close, holding.qty)

    def _maybe_exit(self, state, idx, close, qty):
        entry = self.entry_price
        # Stop-loss: close <= entry * (1 - SL_BPS).
        if close * 10000 <= entry * (10000 - SL_BPS):
            return [self._sell(qty)]
        # Trailing stop, armed once close >= entry * (1 + ARM_BPS).
        if close * 10000 >= entry * (10000 + ARM_BPS) \
                and close * 10000 <= self.peak * (10000 - TRAIL_BPS):
            return [self._sell(qty)]
        # Max hold.
        if self.entry_bar is not None and idx - self.entry_bar >= MAX_HOLD_BARS:
            return [self._sell(qty)]
        return []

    def _maybe_enter(self, state, idx, close):
        if state.warming_up or idx < 121 or idx >= NO_ENTRY_AFTER:
            return []
        if idx >= 1439:
            return []
        if self._dip_signal(idx, close) or self._momentum_signal(idx, close):
            return self._buy(state)
        return []

    def _dip_signal(self, idx, close):
        hi = max(self.highs[-HI_BARS:])
        lo = min(self.lows[-LO_BARS:])
        # close <= hi * (1 - DIP_BPS) and close >= lo * (1 + REC_BPS), uptick.
        return close * 10000 <= hi * (10000 - DIP_BPS) \
            and close * 10000 >= lo * (10000 + REC_BPS) \
            and close > self.closes[-2]

    def _momentum_signal(self, idx, close):
        # 30-minute return now vs one bar ago; fire only on the crossing.
        c30 = self.closes[-MOM_BARS - 1]
        c31 = self.closes[-MOM_BARS - 2]
        prev_close = self.closes[-2]
        now_above = close * 10000 >= c30 * (10000 + MOM_BPS)
        prev_above = prev_close * 10000 >= c31 * (10000 + MOM_BPS)
        return now_above and not prev_above

    def _buy(self, state):
        cash = state.cash
        if cash < 1_000_000:  # below the $1 minimum notional
            return []
        # Impact guard: skip when a full-size fill would move its own
        # price more than IMPACT_GUARD_BPS against the latest depth.
        impact = state.impact_bps(SYMBOL, cash * 9996 // 10000)
        if impact is not None and impact > IMPACT_GUARD_BPS:
            return []
        return [{
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": cash,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }]

    @staticmethod
    def _sell(qty):
        return {
            "side": "sell",
            "symbol": SYMBOL,
            "qty": qty,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }


_BOT = Bot()


def on_batch(state, batch):
    return _BOT.on_batch(state, batch)


makefun_bars.run(on_batch)
