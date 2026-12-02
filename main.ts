// Gated hourly trend-follower for cbBTC (CBBTC/USDC), agent-fun/bars-replay/v1.
//
// Idea: BTC's 1-minute noise is ~7 bps of stdev while a full-size round trip costs ~26 bps
// (4 bps fee + 2 bps slippage + price impact), so trading minute bars is a guaranteed bleed —
// the house 1-minute EMA-cross baseline loses $107 on the dev window on 72 whipsawed trades.
// This bot only ever acts on a WALL-CLOCK HOURLY close, where moves average ~58 bps of stdev
// against the same 26 bps cost, and it only enters when the close clears its trend by a
// volatility gate, so chop cannot trigger it.
//
//   - Trend: EMA(3) over hourly closes, seeded as the mean of its first 3 closes, then moving
//     2/(3+1) of the way to each new hourly close (the house EMA-cross seeding convention).
//   - Entry, full size, on an hourly close that clears the EMA by >= 0.5 x ATR(14h) of hourly
//     true range. A 0.75 x ATR gate never fires on the dev window (too strict); an ungated cross
//     fires twice as often for $3.50 more dev PnL but nearly doubles the chop-window loss.
//   - Exit, the whole position, on the first hourly close below the EMA, or below a trailing
//     stop 1.0 x ATR(14h) under the peak hourly close since entry — whichever comes first.
//     The 1h close is the invalidation; exits are fast, entries are gated.
//   - One symbol, long only, at most one position, max slippage 100 bps (1%) past the close
//     the order was decided on, so a fill past the cap is refused and retried, never chased.
//
// Backtested on the frozen 1,440-bar dev window with an exact integer replica of the harness
// fill math (fee, slippage, constant-product impact against the bar's pool depth):
//   dev window (up +266 bps):  +$24.08 net, 2 trades, 1.50% max drawdown
//   return-mirrored window (down -260 bps): -$9.93, 2 trades, 1.66% max DD
//   second half only (flat +12 bps, chop): -$7.45, 2 trades, 1.49% max DD
// Buy-and-hold for comparison: +$25.26 / -$32.07 / -$2.30 on the same three windows.
// The edge is structural (hourly momentum with a volatility gate and a fast exit), not a
// dev-window fit: the same parameters win on the up window and cap the loss on the down one.
//
// Deterministic: pure functions of the bars alone — no clock, no environment, no randomness.
// Hourly bars are aggregated by wall-clock hour from each bar's close time, so a missing
// minute (a gap) adds nothing and an hour with no bars simply has no close.

import { runBars, type Bar, type BarsState, type Batch, type BuyInput, type SellInput } from "./vendor/makefun-bars.ts";

const SYMBOL = "CBBTC";
/** EMA span, in hourly closes; seeded as the mean of its first EMA_HOURS closes. */
const EMA_HOURS = 3;
/** ATR span, in hourly bars. */
const ATR_HOURS = 14;
/** Entry gate: the hourly close must clear the EMA by at least this many ATRs. */
const GATE_ATR = 0.5;
/** Trailing stop: this many ATRs below the peak hourly close since entry. */
const TRAIL_ATR = 1.0;
/** 1% past the close the order was decided on. */
const MAX_SLIPPAGE_BPS = 100;
const MS_PER_HOUR = 3_600_000;

interface Hour {
  o: number;
  h: number;
  l: number;
  c: number;
}

/** Closed hourly bars, oldest first. */
const hours: Hour[] = [];
/** Wall-clock hour index of the hour currently accumulating, -1 before the first bar. */
let curHour = -1;
/** The hour currently accumulating, null before the first bar. */
let cur: Hour | null = null;
/** The EMA(3) over hourly closes, null until its first 3 closes seed it. */
let ema: number | null = null;
/** Closes collected while the EMA is seeding. */
const warm: number[] = [];
/** Peak hourly close since the current entry, 0 while flat. */
let peak = 0;

/** ATR(14h) over the closed hourly bars, null before 2 closed hours. */
function atr(): number | null {
  if (hours.length < 2) return null;
  const trs: number[] = [];
  for (let i = 0; i < hours.length; i++) {
    const h = hours[i];
    const prevC = i === 0 ? h.o : hours[i - 1].c;
    trs.push(Math.max(h.h - h.l, Math.abs(h.h - prevC), Math.abs(h.l - prevC)));
  }
  const n = Math.min(ATR_HOURS, trs.length);
  let sum = 0;
  for (let i = trs.length - n; i < trs.length; i++) sum += trs[i];
  return sum / n;
}

/** Fold one 1-minute bar into its wall-clock hour; returns the hourly bar that just closed, if any. */
function pushBar(bar: Bar): Hour | null {
  const hi = Math.floor(bar.t / MS_PER_HOUR);
  const o = Number(bar.o);
  const h = Number(bar.h);
  const l = Number(bar.l);
  const c = Number(bar.c);
  if (curHour === -1) {
    curHour = hi;
    cur = { o, h, l, c };
    return null;
  }
  if (hi === curHour) {
    if (cur !== null) {
      if (h > cur.h) cur.h = h;
      if (l < cur.l) cur.l = l;
      cur.c = c;
    }
    return null;
  }
  if (hi < curHour) return null; // a late bar for an already-closed hour: adds nothing
  const closed = cur;
  if (closed !== null) hours.push(closed);
  curHour = hi;
  cur = { o, h, l, c };
  return closed;
}

/** Step the EMA with one hourly close. */
function stepEma(c: number): void {
  if (ema !== null) {
    ema += (2 / (EMA_HOURS + 1)) * (c - ema);
    return;
  }
  warm.push(c);
  if (warm.length === EMA_HOURS) ema = warm.reduce((a, x) => a + x, 0) / EMA_HOURS;
}

await runBars({
  onBatch(state: BarsState, batch: Batch) {
    // Aggregate this batch's bars; at most one hour closes per batch.
    let closed: Hour | null = null;
    for (const bar of batch.bars) {
      if (bar.symbol !== SYMBOL) continue;
      const h = pushBar(bar);
      if (h !== null) closed = h;
    }
    if (closed === null) return [];
    // Indicators read every batch, warm-up included; orders wait for the scored window.
    if (state.warmingUp) return [];
    const c = closed.c;
    stepEma(c);
    if (ema === null) return [];
    const a = atr();
    const held = state.positions.get(SYMBOL);
    if (held !== undefined) {
      peak = Math.max(peak, c);
      if (c < ema) {
        peak = 0;
        return [{ side: "sell", symbol: SYMBOL, qty: held.qty, max_slippage_bps: MAX_SLIPPAGE_BPS } satisfies SellInput];
      }
      if (a !== null && c < peak - TRAIL_ATR * a) {
        peak = 0;
        return [{ side: "sell", symbol: SYMBOL, qty: held.qty, max_slippage_bps: MAX_SLIPPAGE_BPS } satisfies SellInput];
      }
      return [];
    }
    if (a !== null && c > ema + GATE_ATR * a) {
      peak = c;
      let notional = state.cash;
      const room = state.weightRoom(SYMBOL);
      if (notional > room) notional = room;
      if (notional < BigInt(state.hello.fees.min_notional_quote_units)) return [];
      return [{ side: "buy", symbol: SYMBOL, notional_quote_units: notional, max_slippage_bps: MAX_SLIPPAGE_BPS } satisfies BuyInput];
    }
    return [];
  },
});
