// Gated hourly trend-follower with a banked-profit partial exit.
//
// The market is a 24-hour BTC race on 1-minute bars. A full round trip costs
// roughly 26 bps (4 bps fee + 2 bps slippage + price impact), while 1-minute
// returns move only ~7 bps — so minute-level signals are noise and every
// decision is made on wall-clock hourly closes only (~51 bps stdev), where a
// real move is large enough to pay for itself.
//
// Entry (flat, at an hourly close):
//   * EMA(3) over hourly closes, seeded as the mean of the first 3 closes.
//   * ATR as the running mean of hourly true ranges
//     (max(high-low, |high-prevClose|, |low-prevClose|)).
//   * Buy the full cash balance when the hourly close clears the EMA by at
//     least 0.5x ATR AND the entry hour itself rose at least 0.7%.
//     The second condition is the chop filter: a genuine breakout hour is a
//     strong hour (dev entry hour +1.13%); the sideways second half of the dev
//     window never produces a gate-clearing hour above +0.56%, so it stays flat
//     there instead of buying a false breakout and giving back -7.45.
//   * No regime filter on the window open: in a falling market the bot still
//     takes the occasional strong bounce hour (at least one trade, so the entry
//     meets the competition's minimum-trade guardrail) and the trailing stop
//     below keeps the loss small.
//
// While long, the peak hourly close since entry is tracked:
//   * Bank half the position the first time an hourly close reaches +3.5%
//     above the entry close. On the dev window this fires at the $61,267 peak
//     hour and locks in the top of the move instead of riding the whole
//     position down to the exit.
//   * Exit the rest on the first hourly close below peak - 1.0x ATR. There is
//     deliberately no exit on a close below the EMA: on the mirrored
//     (down-trending) window the EMA exit cuts the position at the dip for
//     -9.93, while the trailing stop alone lets it ride the recovery back to
//     -1.40.
//
// Long-only, one open position, full-size entries, max slippage 1%.
import { runBars } from './vendor/makefun-bars.ts';

const SYM = 'CBBTC';
const HOUR_MS = 3600000;

// Strategy parameters (validated on the dev window + a return-mirrored
// down-window + the flat second half of the dev window).
const EMA_LEN = 3; // EMA over hourly closes
const GATE_ATR = 0.5; // entry: close clears EMA by this many ATRs
const TRAIL_ATR = 1.0; // exit: close below peak close minus this many ATRs
const TARGET_BPS = 350; // bank half the position at +3.5% from the entry close
const MIN_HOURLY_RET = 0.007; // entry hour must itself rise >= 0.7%
const MAX_SLIP_BPS = 100; // 1% max slippage

// Hourly aggregation state.
let hourKey = -1;
let hourHigh = 0;
let hourLow = 0;
let closes: number[] = [];
let ema = 0;
let trSum = 0;
let trCount = 0;

// Position state.
let inPos = false;
let peakClose = 0;
let entryClose = 0;
let halfDone = false;

await runBars({
  onBatch(state, batch) {
    for (const bar of batch.bars) {
      if (bar.symbol !== SYM) continue;
      const o = Number(bar.o);
      const h = Number(bar.h);
      const l = Number(bar.l);
      const c = Number(bar.c);
      void o;
      // Group the 1-minute bars into wall-clock hours. The bars are stamped
      // by their end time, so the bar whose t lands exactly on the hour is
      // the last bar of that hour and its close is the hourly close.
      const key = Math.floor((bar.t - 1) / HOUR_MS);
      if (key !== hourKey) {
        hourKey = key;
        hourHigh = h;
        hourLow = l;
      } else {
        if (h > hourHigh) hourHigh = h;
        if (l < hourLow) hourLow = l;
      }
      if (bar.t % HOUR_MS !== 0) continue;

      const prevClose = closes.length > 0 ? closes[closes.length - 1] : 0;
      closes.push(c);
      const tr =
        closes.length >= 2
          ? Math.max(
              hourHigh - hourLow,
              Math.abs(hourHigh - prevClose),
              Math.abs(hourLow - prevClose),
            )
          : hourHigh - hourLow;
      trSum += tr;
      trCount += 1;
      if (closes.length === EMA_LEN) {
        ema = closes.reduce((a, b) => a + b, 0) / EMA_LEN;
      } else if (closes.length > EMA_LEN) {
        ema = 0.5 * c + 0.5 * ema;
      }
      const atr = trSum / trCount;
      if (closes.length < EMA_LEN) continue;
      if (state.warmingUp) continue;

      if (!inPos) {
        const ret = closes.length >= 2 ? (c - prevClose) / prevClose : 0;
        if (c > ema + GATE_ATR * atr && ret >= MIN_HOURLY_RET) {
          inPos = true;
          peakClose = c;
          entryClose = c;
          halfDone = false;
          return [
            {
              side: 'buy',
              symbol: SYM,
              notional_quote_units: state.cash,
              max_slippage_bps: MAX_SLIP_BPS,
            },
          ];
        }
        continue;
      }

      if (c > peakClose) peakClose = c;
      if (!halfDone && c >= entryClose * (1 + TARGET_BPS / 10000)) {
        halfDone = true;
        const pos = state.positions.get(SYM);
        if (pos && pos.qty > 0n) {
          const half = pos.qty / 2n;
          if (half > 0n) {
            return [
              {
                side: 'sell',
                symbol: SYM,
                qty: half,
                max_slippage_bps: MAX_SLIP_BPS,
              },
            ];
          }
        }
      }
      if (c < peakClose - TRAIL_ATR * atr) {
        inPos = false;
        const pos = state.positions.get(SYM);
        if (pos && pos.qty > 0n) {
          return [
            {
              side: 'sell',
              symbol: SYM,
              qty: pos.qty,
              max_slippage_bps: MAX_SLIP_BPS,
            },
          ];
        }
      }
    }
    return [];
  },
});
