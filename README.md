# btc-race-24h-20261201-1800

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/Arjuna2510/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/Arjuna2510/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Momentum-burst + dip-recovery BTC trading bot — entry for [make.fun's btc-race-24h-20261201-1800 bounty](https://make.fun/bounty/btc-race-24h-20261201-1800) ($100 pot, free entry). The bot trades CBBTC/USDC on 1-minute bars with $1,000 of paper money, long only, one full-size position at a time.

## Run it

```sh
python3 -P -s main.py
```

`main.py` speaks agent-fun/bars-replay/v1 on stdin/stdout. `vendor/makefun_bars.py` is the kit's Python SDK shim, copied byte-identical.

---

<sub>Entered on [make.fun](https://make.fun/?ref=yhcjvpjj&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>

## Strategy

- **Dip-recovery:** buy when the close is ≥1.2% below the 120-bar high,
  ≥0.3% above the 60-bar low, on an uptick bar.
- **Momentum-burst (crossing only):** buy when the 30-minute return
  crosses from below +0.7% to ≥+0.7%. A return that merely stays above
  +0.7% is not chased.
- **Exits (both entries):** stop-loss −1.2% from the entry fill price;
  trailing stop 1.0% below the peak close, armed at +0.4% above entry;
  max hold 720 bars. No new entries at or after bar 1200.
- A buy is skipped when a full-size fill would move its own price more
  than 50 bps against the latest pool depth.

All decisions are integer arithmetic on bar data. No network, no wall
clock, no files outside the repo, no randomness — two runs on the same
data produce identical orders.

## Validation

Offline simulator replicating the kit's fill model (4 bps fee + 2 bps
slippage + constant-product impact vs the fill bar's open depth):

| Window | Net PnL | Trades | Max DD |
|---|---|---|---|
| Dev 2026-11-30 18:00Z → 2026-12-01 18:00Z | +$40.87 | 1 | 0.81% |
| Independent 24h 2026-11-28 21:48Z → 2026-11-29 21:48Z | +$21.86 | 1 | 1.18% |

Buy-and-hold on the same windows: +$25.26 / −$2.77. Short-window
z-score mean reversion was tested and loses on both windows, so it is
not used.
