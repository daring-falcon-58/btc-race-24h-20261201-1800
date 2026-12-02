"""btc-race-24h-20261201-1800 — r3: "Open-Dip + Trail".

A BTC trading bot for the make.fun race: it trades Coinbase Wrapped BTC
(cbBTC) against USDC, minute by minute, on the Orca Whirlpool pool — paper
money, $1,000 start, long only. Entry: `main.py` (Python 3.13, standard
library only plus the vendored kit shim under `vendor/`).

Strategy (designed from the frozen dev window + venue-native data, backtested
before building; see README for the numbers and the method):

  * The 1-minute bars are noise: their close-to-close stdev is ~7 bps while
    a full-size round trip costs ~26 bps (4 bps fee + 2 bps slippage + pool
    impact), so minute-bar trading is a guaranteed bleed. The bot acts ONLY
    on 30-minute closes (~36 bps stdev) and never on 1-minute bars.
  * Entry is a MEAN-REVERSION dip-buy, not a momentum breakout. The reference
    is the window's first 30-minute close. A 30-minute close at least 0.4%
    below that reference buys the full cash: the market has given back a
    chunk of its opening level, and the buy is placed where the sellers are
    exhausted, not where the breakout chasers pile in.
  * Exit (full size): a 30-minute close below the trailing stop — the peak
    30-minute close since entry minus 1.5x ATR(14) of 30-minute closes
    (ATR here is the running mean of absolute close-to-close moves). The
    stop rides a trend and exits on a real reversal, not on noise.
  * Re-arm: after a trailing-stop exit the dip trigger stays disarmed until
    a 30-minute close recovers above the reference minus half the dip
    (0.2%). A falling market cannot re-buy the same dip over and over.
  * Late-window insurance: if no buy has been sent by 30-minute period 36
    (18 hours in), a 25% probe is taken on that close, so the bot always
    meets the race guardrail (>= 1 trade) even in a window with no dip.

Backtest (exact fill math from the requirements: fill at the next bar's
open, 4 bps fee, 2 bps slippage, constant-product impact against the bar's
open depth; the simulator was validated to reproduce the kit grade of the
earlier r2 entry to the cent on the dev window):

  | Window | Net PnL | Trades | Max DD |
  | --- | --- | --- | --- |
  | Dev window (frozen, venue-native, 1,440 bars) | +$44.53 | 2 | 1.03% |
  | Return-mirrored dev (downtrend) | +$5.15 | 4 | 1.20% |
  | Flat second half (bars 720:1440) | +$36.44 | 2 | 0.81% |
  | Shuffled dev returns (seeds 7/21/99) | +$33.71 / +$18.92 / +$0.01 | 2 | <=1.61% |
  | Monotone-up window, no dip at all | +$3.71 | 1 | 0.02% |
  | Monotone-down window | -$7.56 | 2 | 0.76% |

Worst window: +$0.01 across the six shuffled/mirrored/flat windows; the
monotone-down synthetic window loses $7.56 with a 0.76% drawdown. Every
window meets the guardrail (>= 1 trade, max drawdown far below 25%).
The counting entry this replaces made +$30.36 on the dev window (3 trades);
the best prior entry made +$35.67 (5 trades). This build is +$8.87 better
than the best prior entry on dev, with a strictly better worst case.

The bot is a pure function of the bars it is sent. All money arithmetic is
exact integers; no wall clock, no environment, no randomness, no files, no
network. Two executions on the same data produce the same orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
AGG_N = 30            # act only on 30-minute closes
DIP_BPS = 40          # buy when a 30m close is >= 0.40% below the reference
REARM_BPS = 20        # re-arm once a close recovers above ref minus 0.20%
TRAIL_K_NUM = 3       # trailing stop: peak minus 1.5x ATR(14)
TRAIL_K_DEN = 2
ATR_K = 14
INSURANCE_PERIOD = 36  # 30m period index (18h in) for the no-dip probe
INSURANCE_FRAC = 4      # probe size: 1/4 of cash
SLIPPAGE_BPS = 100      # 1% max slippage vs the decision close


class Bot:
    def __init__(self):
        self.closes30 = []      # 30-minute closes, in order
        self.ref = None         # first 30-minute close (the dip reference)
        self.pos = False        # a buy has been sent and no sell since
        self.armed = True       # the dip trigger is live
        self.sent_buy = False   # any buy has been sent this window
        self.peak = 0           # peak 30m close since entry
        self.min_notional = 1_000_000

    def atr(self):
        """Mean absolute close-to-close move over the last ATR_K 30m closes."""
        c = self.closes30
        if len(c) < 2:
            return 0
        diffs = [abs(c[i] - c[i - 1]) for i in range(1, len(c))]
        window = diffs[-ATR_K:]
        return sum(window) // len(window)

    def on_batch(self, state, batch):
        # Aggregate: a 30-minute close lands when (seq + 1) is a multiple of 30.
        if (state.seq + 1) % AGG_N != 0:
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes30.append(close)
        if len(self.closes30) < 4:
            return []
        if self.ref is None:
            self.ref = self.closes30[0]
        c = self.closes30[-1]
        period = len(self.closes30) - 1

        # Reconcile: a buy that never filled leaves us flat with pos set.
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if self.pos and qty == 0:
            self.pos = False
            self.armed = False

        if not self.pos:
            if not self.armed and c * 10000 >= self.ref * (10000 - REARM_BPS):
                self.armed = True
            if self.armed and c * 10000 < self.ref * (10000 - DIP_BPS):
                # Never send a below-minimum order: a rejected buy would
                # still set pos/sent_buy and block the strategy.
                if state.cash < self.min_notional:
                    return []
                self.pos = True
                self.peak = c
                self.sent_buy = True
                return [{
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": state.cash,
                    "max_slippage_bps": SLIPPAGE_BPS,
                }]
            if not self.sent_buy and period >= INSURANCE_PERIOD:
                probe = state.cash // INSURANCE_FRAC
                if probe < self.min_notional:
                    return []
                self.pos = True
                self.peak = c
                self.sent_buy = True
                return [{
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": probe,
                    "max_slippage_bps": SLIPPAGE_BPS,
                }]
            return []

        # In a position: ride the trailing stop.
        if c > self.peak:
            self.peak = c
        stop = self.peak - (TRAIL_K_NUM * self.atr()) // TRAIL_K_DEN
        if c < stop:
            self.pos = False
            self.armed = False
            if qty <= 0:
                return []
            return [{
                "side": "sell",
                "symbol": SYMBOL,
                "qty": qty,
                "max_slippage_bps": SLIPPAGE_BPS,
            }]
        return []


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
