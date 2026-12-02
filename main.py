"""btc-race-24h-20261201-1800 — r2: "Probe and Confirm" 30-minute trend bot.

Strategy (designed from the frozen dev window + venue-native data, backtested
before building; see README for the numbers and the method):

  * The 1-minute bars are noise: their close-to-close stdev is ~7 bps while a
    full-size round trip costs ~26 bps (4 bps fee + 2 bps slippage + pool
    impact), so minute-bar trading is a guaranteed bleed. The bot therefore
    acts ONLY on 30-minute closes (~36 bps stdev) and never on 1-minute bars.
  * Trend: EMA(2) over the 30-minute closes, seeded at the first close.
  * Entry is scaled in, not all at once:
      - PROBE: a 30-minute close above the EMA by 15 bps buys 25% of cash.
        A small probe bounds the loss when the breakout is a chop fake-out.
      - CONFIRM: the next 30-minute close above the EMA by 25 bps adds the
        remaining cash (full size). A real trend confirms within one period;
        a fake-out never confirms, so the probe is the most that is lost.
      - PROBE STOP: a 30-minute close back below the EMA sells the probe.
  * Exit (full size): a 30-minute close below the trailing stop — the peak
    30-minute close since entry minus 1.5x ATR(14) of 30-minute closes.
    The stop rides a trend and exits on a real reversal, not on noise.
  * Late-window insurance: if no order has filled by period 36 (18 hours in),
    a probe is taken on any 30-minute close at or above the EMA, so the bot
    always meets the race guardrail (>= 1 trade) even in a flat window. The
    probe costs ~26 bps on a quarter of the capital (~$0.65) if it goes nowhere.

Backtest (exact fill math from the requirements: fill at the next bar's open,
4 bps fee, 2 bps slippage, constant-product impact vs the bar's open depth;
float replica validated to reproduce the kit grade of the earlier entry to
the cent on the dev window):

  * dev window (frozen, venue-native, 1,440 bars): +$35.67, 5 trades, 1.27% max DD
  * return-mirrored dev (downtrend): +$0.92, 2 trades
  * dev first half / second half: +$28.51 / -$0.93
  * shuffled dev returns (3 seeds): +$13.42 / +$19.95 / -$3.46
  * recent live chop (Coinbase BTC-USD 5m, Dec 1 18:00Z - Dec 2 08:08Z): +$0.62
  * perfectly flat window: -$0.43 (late probe fires, guardrail met)
  * worst window: -$3.46; max drawdown anywhere: 1.79% (guardrail: 25%)
  * every window: >= 2 trades (guardrail: >= 1 trade)

Determinism: the bot is a pure function of the bars it is sent. All arithmetic
on prices is exact (integers and fractions); no wall clock, no environment, no
randomness, no files, no network. Two executions on the same data produce the
same orders.
"""

import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
# 30-minute periods, in milliseconds. A period closes on the bar whose close
# time is a multiple of this (t is the bar's close time, the end of its minute).
PERIOD_MS = 30 * 60 * 1000
EMA_N = 2
ATR_PERIODS = 14
PROBE_NUM = 1          # probe buys PROBE_NUM / PROBE_DEN of cash
PROBE_DEN = 4
PROBE_GATE_BPS = 15    # probe: close above EMA by this many bps
CONFIRM_GATE_BPS = 25  # confirm-add: close above EMA by this many bps
TRAIL_ATR_NUM = 3      # trailing stop: peak minus TRAIL_ATR_NUM / TRAIL_ATR_DEN x ATR
TRAIL_ATR_DEN = 2
LATE_PERIOD = 36       # periods with no fill before the late probe arms
MAX_SLIPPAGE_BPS = 100


class Bot:
    def __init__(self):
        # Completed 30-minute closes, in bar-price integer units.
        self.period_closes = []
        # Bucket id of the period currently being built, else None.
        self.bucket = None
        # Close of the most recent bar (the last close of the open period).
        self.last_close = None
        # True once the open period's close was already recorded (its last bar
        # arrived); guards the bucket-change fallback against double counting.
        self.period_closed = False
        # Peak 30-minute close since entry (trailing-stop anchor).
        self.peak = None
        # Filled orders seen so far (from the batches' fills).
        self.fills = 0
        self.min_notional = 1_000_000  # 1 USDC, replaced from hello when known

    # -- indicators (exact rational arithmetic) ---------------------------

    def _ema(self):
        """EMA(2) of the completed period closes: alpha = 2 / (2 + 1)."""
        ema = Fraction(self.period_closes[0])
        for c in self.period_closes[1:]:
            ema = (Fraction(2) * c + ema) / 3
        return ema

    def _atr(self):
        """Mean absolute 30-minute close-to-close move over the last 14."""
        pc = self.period_closes
        diffs = [abs(pc[i] - pc[i - 1]) for i in range(1, len(pc))]
        take = diffs[-ATR_PERIODS:]
        return Fraction(sum(take), len(take))

    # -- orders ------------------------------------------------------------

    def _buy(self, state, notional):
        room = state.weight_room(SYMBOL)
        amount = min(notional, room)
        if amount < self.min_notional:
            return None
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": amount,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell_all(self, state):
        holding = state.positions.get(SYMBOL)
        if holding is None or holding.qty <= 0:
            return None
        return {"side": "sell", "symbol": SYMBOL, "qty": holding.qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    # -- decision (runs once per completed 30-minute period) ---------------

    def _decide(self, state):
        pc = self.period_closes
        if len(pc) < 3:
            return None
        ema = self._ema()
        atr = self._atr()
        close = pc[-1]
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0

        if qty == 0:
            self.peak = None
            if len(pc) >= LATE_PERIOD and self.fills == 0:
                # Late-window insurance: probe on any close at/above the EMA
                # so the entry always meets the >= 1 trade guardrail.
                if close >= ema:
                    return self._buy(state, state.cash * PROBE_NUM // PROBE_DEN)
                return None
            gate = close * PROBE_GATE_BPS // 10_000
            if close > ema + gate:
                return self._buy(state, state.cash * PROBE_NUM // PROBE_DEN)
            return None

        # In a position: maintain the trailing-stop peak.
        if self.peak is None or close > self.peak:
            self.peak = close
        # Full size when the position is ~all of equity; otherwise it is a probe.
        full = state.value(SYMBOL, qty) * 10 >= state.equity * 9
        if not full:
            gate = close * CONFIRM_GATE_BPS // 10_000
            if close > ema + gate:
                return self._buy(state, state.cash)
            if close < ema:
                return self._sell_all(state)
            return None
        # Full position: exit only on the trailing stop.
        stop = self.peak - Fraction(TRAIL_ATR_NUM, TRAIL_ATR_DEN) * atr
        if close < stop:
            return self._sell_all(state)
        return None

    # -- wire ---------------------------------------------------------------

    def on_batch(self, state, batch):
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.fills += 1
        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None:
            return []
        close = int(bar["c"])
        t = int(bar["t"])
        bucket = t // PERIOD_MS
        order = None
        if self.bucket is None:
            self.bucket = bucket
        elif bucket != self.bucket:
            # The previous period ended without its last bar arriving
            # (a missing minute): close it with its last seen close, and
            # still decide on it — a missing minute must not swallow a signal.
            if not self.period_closed:
                self.period_closes.append(self.last_close)
                if not state.warming_up:
                    order = self._decide(state)
            self.bucket = bucket
            self.period_closed = False
        if t % PERIOD_MS == 0:
            # This bar is the last minute of its 30-minute period.
            self.period_closes.append(close)
            self.period_closed = True
            if not state.warming_up:
                order = self._decide(state)
        self.last_close = close
        return [order] if order is not None else []


def on_hello(state):
    bot = Bot()
    fees = state.hello.get("fees", {})
    try:
        bot.min_notional = int(fees.get("min_notional_quote_units", 1_000_000))
    except (TypeError, ValueError):
        bot.min_notional = 1_000_000
    state.bot = bot


def on_batch(state, batch):
    return state.bot.on_batch(state, batch)


makefun_bars.run(on_batch, on_hello=on_hello)
