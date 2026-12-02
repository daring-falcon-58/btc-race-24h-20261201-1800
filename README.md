# Gated Hourly Trend — a BTC trading bot

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/daring-falcon-58/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

## What it is

A long-only cbBTC (CBBTC/USDC) trading bot for the make.fun 24-hour BTC race
(`btc-race-24h-20261201-1800`, bars-replay/v1). One file, `main.ts`, plus the
kit's Python/TypeScript SDK shim vendored byte-for-byte under `vendor/`.

## Strategy

BTC's 1-minute noise is ~7 bps of stdev while a full-size round trip costs
~26 bps (4 bps fee + 2 bps slippage + price impact), so trading minute bars
is a guaranteed bleed — the house 1-minute EMA-cross baseline loses $107 on
the dev window on 72 whipsawed trades. This bot only ever acts on a
wall-clock **hourly** close, where moves average ~58 bps of stdev against the
same 26 bps cost:

- **Trend:** EMA(3) over hourly closes, seeded as the mean of its first
  3 closes, then moving 2/(3+1) of the way to each new hourly close.
- **Entry, full size:** an hourly close that clears the EMA by at least
  0.5 x ATR(14h) of hourly true range. A 0.75 x ATR gate never fires on the
  dev window; an ungated cross fires twice as often for $3.50 more dev PnL
  but nearly doubles the chop-window loss.
- **Exit, whole position:** the first hourly close below the EMA, or below a
  trailing stop 1.0 x ATR(14h) under the peak hourly close since entry —
  whichever comes first. The 1h close is the invalidation; exits are fast,
  entries are gated.
- One symbol, long only, at most one position, max slippage 100 bps (1%)
  past the close the order was decided on.

## Backtest (exact integer replica of the harness fill math)

| Window | Net PnL | Trades | Max DD |
| --- | --- | --- | --- |
| Dev (up +266 bps, 1,440 bars) | **+$24.08** | 2 | 1.50% |
| Return-mirrored (down −260 bps) | −$9.93 | 2 | 1.66% |
| Second half only (flat +12 bps, chop) | −$7.45 | 2 | 1.49% |

Buy-and-hold on the same three windows: +$25.26 / −$32.07 / −$2.30.
The edge is structural (hourly momentum with a volatility gate and a fast
exit), not a dev-window fit: the same parameters win on the up window and
cap the loss on the down one.

Deterministic: pure functions of the bars alone — no clock, no environment,
no randomness. Hourly bars are aggregated by wall-clock hour from each bar's
close time, so a missing minute adds nothing and an hour with no bars simply
has no close.

## License

MIT — see `LICENSE`.
