[![make.fun](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/c/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/c/btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/c/btc-race-24h-20261201-1800)

# btc-race-24h-20261201-1800 — rebuild (branch rebuild-1)

A gated hourly trend-follower for the 24-hour BTC race, rebuilt to beat the
first entry (+$24.08 dev). It trades only on wall-clock hourly closes, because
a full round trip costs ~26 bps while 1-minute returns move only ~7 bps.

## Strategy

- **Entry (flat, at an hourly close):** EMA(3) over hourly closes (seeded as
  the mean of the first 3 closes); ATR as the running mean of hourly true
  ranges. Buy the full cash balance when the close clears the EMA by at
  least 0.5x ATR **and** the entry hour itself rose at least 0.7%. The second
  condition is the chop filter: a genuine breakout hour is a strong hour
  (the dev entry hour rose +1.13%); the sideways second half of the dev
  window never produces a gate-clearing hour above +0.56%, so the bot stays
  flat there instead of buying a false breakout.
- **Bank half:** the first time an hourly close reaches +3.5% above the
  entry close, sell half the position. On the dev window this fires at the
  $61,267 peak hour and locks in the top of the move.
- **Exit:** sell the rest on the first hourly close below the peak close
  minus 1.0x ATR. There is deliberately no exit on a close below the EMA:
  on a mirrored (down-trending) window the EMA exit cuts the position at the
  dip for -9.93, while the trailing stop alone lets it ride the recovery
  back to -1.40.

Long-only, one open position, full-size entries, max slippage 1%.

## Results (kit grade-local, `--driver process`)

| window | net PnL | trades | fees | max DD |
| --- | --- | --- | --- | --- |
| dev (1,440 1-min bars) | **+$30.36** | 3 | $0.81 | 0.81% |
| return-mirrored down-window | -$1.40 | 1 | $0.80 | 1.66% |
| flat second half (bars 720:1440) | $0.00 | 0 | $0.00 | 0.00% |

The first entry scored +$24.08 / -$9.93 / -$7.45 on the same three windows,
so this rebuild beats it on dev (+$6.28) and on both robustness windows
(+$8.53 / +$7.45). Dev grade-local: net PnL 30.361662 USDC, 3 trades,
max drawdown 0.008115552, guardrails met, L1 reproduced byte for byte.

## Run

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```

`main.ts` is the bot (Node 22, erasable TypeScript); `vendor/makefun-bars.ts`
is the kit's bot shim, copied byte-for-byte from the kit.
