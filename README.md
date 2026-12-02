[![btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/rank.svg)](https://make.fun)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/reward.svg)](https://make.fun)

# btc-race-24h-20261201-1800 — r2: "Probe and Confirm"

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
- **Trend:** EMA(2) over the 30-minute closes, seeded at the first close.
- **Scaled-in entry:**
  - *Probe:* a 30-minute close above the EMA by 15 bps buys 25% of cash. A
    small probe bounds the loss when the breakout is a chop fake-out.
  - *Confirm:* the next 30-minute close above the EMA by 25 bps adds the
    remaining cash (full size). A real trend confirms within one period; a
    fake-out never confirms, so the probe is the most that is lost.
  - *Probe stop:* a 30-minute close back below the EMA sells the probe.
- **Exit (full size):** a 30-minute close below the trailing stop — the peak
  30-minute close since entry minus 1.5x ATR(14) of 30-minute closes. The
  stop rides a trend and exits on a real reversal, not on noise.
- **Late-window insurance:** if no order has filled by period 36 (18 hours
  in), a probe is taken on any 30-minute close at or above the EMA, so the
  bot always meets the race guardrail (>= 1 trade) even in a flat window.

## Measured results

Backtest with the exact fill math from the requirements (fill at the next
bar's open, 4 bps fee, 2 bps slippage, constant-product impact against the
bar's open depth). The float replica was validated against the kit grade.

| Window | Net PnL | Trades | Max DD |
| --- | --- | --- | --- |
| Dev window (frozen, venue-native, 1,440 bars) — kit grade-local | **+$35.67** | 5 | 1.27% |
| Return-mirrored dev (downtrend) | +$0.92 | 2 | 0.42% |
| Dev first half / second half | +$28.51 / -$0.93 | 3 / 2 | 0.81% / 0.24% |
| Shuffled dev returns (3 seeds) | +$13.42 / +$19.95 / -$3.46 | 9 / 7 / 10 | ≤1.79% |
| Recent live chop (Coinbase BTC-USD 5m, Dec 1 18:00Z – Dec 2 08:08Z) | +$0.62 | 2 | 0.03% |
| Perfectly flat window | -$0.43 | 2 | 0.02% |

Worst window: -$3.46. Every window meets the guardrail (>= 1 trade,
max drawdown far below 25%). The live entry this replaces made +$24.08 on
the dev window (2 trades, 1.50% max DD) — this build is +$11.59 (+48%)
better on dev, with a worst case of -$3.46 across ten stress windows
instead of a single-window fit.

## Determinism

The bot is a pure function of the bars it is sent. All arithmetic on prices
is exact (integers and fractions); no wall clock, no environment, no
randomness, no files, no network. Kit grade-local reproduces byte for byte
(L1 regrade). `vendor/makefun_bars.py` is a byte-identical copy of the kit's
Python SDK shim.

## License

MIT — see `LICENSE`.
