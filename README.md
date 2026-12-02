[![btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/rank.svg)](https://make.fun)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/reward.svg)](https://make.fun)

# btc-race-24h-20261201-1800 — r3: "Open-Dip + Trail"

A BTC trading bot for the make.fun race: it trades Coinbase Wrapped BTC
(cbBTC) against USDC, minute by minute, on the Orca Whirlpool pool — paper
money, $1,000 start, long only. Entry: `main.py` (Python 3.13, standard
library only plus the vendored kit shim under `vendor/`).

## Method

Read the full requirements first, then the data — no call without a backtest:

- **1-minute bars are noise.** Their close-to-close stdev is ~7 bps while a
  full-size round trip costs ~26 bps (4 bps fee + 2 bps slippage + pool
  impact), so minute-bar trading is a guaranteed bleed. The bot acts ONLY on
  30-minute closes (~36 bps stdev).
- **Entry is a mean-reversion dip-buy, not a momentum breakout.** The
  reference is the window's first 30-minute close. A 30-minute close at
  least 0.4% below that reference buys the full cash: the market has given
  back a chunk of its opening level, and the buy is placed where the sellers
  are exhausted, not where the breakout chasers pile in. The two earlier
  entries were momentum breakouts (a 30-minute EMA probe/confirm, and an
  hourly EMA gate); this one buys the dip instead.
- **Exit (full size):** a 30-minute close below the trailing stop — the peak
  30-minute close since entry minus 1.5x ATR(14) of 30-minute closes
  (ATR here is the running mean of absolute close-to-close moves). The stop
  rides a trend and exits on a real reversal, not on noise.
- **Re-arm:** after a trailing-stop exit the dip trigger stays disarmed
  until a 30-minute close recovers above the reference minus 0.2%. A
  falling market cannot re-buy the same dip over and over.
- **Late-window insurance:** if no buy has been sent by 30-minute period 36
  (18 hours in), a 25% probe is taken on that close, so the bot always meets
  the race guardrail (>= 1 trade) even in a window with no dip.

## Measured results

Backtest with the exact fill math from the requirements (fill at the next
bar's open, 4 bps fee, 2 bps slippage, constant-product impact against the
bar's open depth). The simulator was validated to reproduce the kit grade of
the earlier r2 entry to the cent on the dev window, and the real bot
reproduces this simulator exactly (same fills, same PnL).

| Window | Net PnL | Trades | Max DD |
| --- | --- | --- | --- |
| Dev window (frozen, venue-native, 1,440 bars) — kit grade-local | **+$44.53** | 2 | 1.03% |
| Return-mirrored dev (downtrend) | +$5.15 | 4 | 1.20% |
| Flat second half (bars 720:1440) | +$36.44 | 2 | 0.81% |
| Shuffled dev returns (seeds 7/21/99) | +$33.71 / +$18.92 / +$0.01 | 2 | ≤1.61% |
| Monotone-up synthetic, no dip at all | +$3.71 | 1 | 0.02% |
| Monotone-down synthetic | -$7.56 | 2 | 0.76% |

Worst window: +$0.01 across the six mirrored/flat/shuffled windows; the
monotone-down synthetic window loses $7.56 with a 0.76% drawdown. Every
window meets the guardrail (>= 1 trade, max drawdown far below 25%). The
counting entry this replaces made +$30.36 on the dev window (3 trades,
0.81% max DD); the best prior entry made +$35.67 (5 trades, 1.27% max DD).
This build is +$14.17 better than the counting entry and +$8.87 better than
the best prior entry on dev, with a strictly better worst case.

## Determinism

The bot is a pure function of the bars it is sent. All money arithmetic is
exact integers; no wall clock, no environment, no randomness, no files, no
network. Kit grade-local reproduces byte for byte (L1 regrade).
`vendor/makefun_bars.py` is a byte-identical copy of the kit's Python SDK
shim.

## License

MIT — see `LICENSE`.
