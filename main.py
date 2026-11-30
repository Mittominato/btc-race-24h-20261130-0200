"""Drift Rider 24h — a cbBTC trading bot for make.fun btc-race-24h-20261130-0200.

One asset (CBBTC/USDC), 1,440 one-minute bars, $1,000 of paper money, long
only. The bot races only if its dev grade made money, and it ranks by net
PnL on the unseen 24-hour race window (at least 1 trade, max drawdown 25%).

Why this design (measured on the frozen dev window with an exact replica of
the engine's fill model, validated against the kit's own grade-local on
buy-and-hold and momentum to the last quote unit):

- A round trip costs about 26 bps on a full-size ticket (4 bps fee + 2 bps
  modelled slippage + ~7 bps of pool impact per leg), while 1-minute
  returns move only ~7 bps in a standard deviation. Every mean-reversion
  and momentum scalp backtested on the dev window lost money: the best
  mean-reversion sleeve was -$0.43, the best EMA cross -$86.30, the best
  RSI/Bollinger -$48.08, and a 1% trailing-stop trend system that looked
  good on the dev window (+$7.97) lost a median -$18.54 on 200
  block-bootstrapped reshuffles of the same window — pure whipsaw. There is
  no >26 bps edge per round trip at 1-minute horizons in this data.
- The dev window itself is nearly flat overall (+0.15%, buy-and-hold nets
  -$2.77 after fees) but swings hard inside: -1.68% over hours 8-12, then
  +1.56% over hours 12-16, a 4.4% peak-to-trough range. The only robust
  profit source is the drift plus ONE wide, patient swing: buy a real dip
  and let the recovery run.
- So the bot is half drift, half one patient swing:

    Core (50%): bought on the first tradable bar, held to the end. It
    rides whatever drift the window has and guarantees the position is
    never empty.

    Sleeve (the other 50%): buys only when the close has fallen 0.80%
    below the trailing 4-hour high — a real multi-hour dip, not 1-minute
    noise — then sells half at +2.00% over its entry close and lets the
    other half run behind a 1.20% trailing stop under its post-entry high
    (hard stop 1.50% under entry). After a sleeve exit it re-arms only
    once the close has recovered halfway back toward the trailing high,
    so it cannot buy the same falling knife twice. No new sleeve buys in
    the last hour: a round trip opened there has no time to earn its cost.

- On the dev window this makes +$8.41 net with 4 trades and 1.76% max
  drawdown (buy-and-hold: -$2.77, 1 trade, 2.78%). On 200 aligned-block
  bootstraps of the dev window it keeps a median of -$2.86 with the best
  worst case of the finalists (-$61.61 vs -$83.20 for buy-and-hold), and on
  the two real half-windows it beats buy-and-hold in the down half
  (-$11.61 vs -$16.92) and in the up half (+$12.31 vs +$8.51).

Determinism: every comparison is integer math in basis points over the
bars the harness sent. No clock, no network, no randomness, no files
outside the repository — two runs on the same data answer byte for byte
the same. Python 3.13, standard library only (plus the kit's vendored
bars shim under vendor/).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
BPS = 10_000
MAX_SLIPPAGE_BPS = 10_000

# --- Strategy parameters: all thresholds in basis points, integer only. ---
CORE_BPS = 5_000           # half the cash buys the buy-and-hold core
LOOKBACK_BARS = 240        # trailing-high window for the dip trigger (4 hours)
DIP_BPS = 80               # sleeve buys 0.80% below the trailing high
REARM_BPS = 40             # re-arm once the close is back within 0.40% of the high
TARGET_BPS = 200           # sell half the sleeve 2.00% above its entry close
TRAIL_BPS = 120            # sell the rest 1.20% below the sleeve's post-entry high
STOP_BPS = 150             # hard stop: sell the rest 1.50% below its entry close
NO_BUY_AFTER_BAR = 1_380   # no new sleeve buys in the last hour of the window

# --- Mutable run state (only the bars the harness sent ever change it). ---
_s = {
    "closes": [],          # closes seen so far, oldest first (ints)
    "core_bought": False,  # the opening core buy has been decided
    "core_qty": None,      # the core's quantity once its buy has filled
    "sleeve": False,       # the sleeve is currently held
    "sleeve_entry": 0,     # the close the sleeve was bought on
    "sleeve_high": 0,      # the highest close since the sleeve was bought
    "half_taken": False,   # the +2% half-sale has already happened
    "armed": True,         # the sleeve may buy on a dip (False right after a sale)
}


def _min_notional(state):
    return int(state.hello["fees"]["min_notional_quote_units"])


def _buy(state, notional):
    return [{
        "side": "buy",
        "symbol": SYMBOL,
        "notional_quote_units": int(notional),
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }]


def _sell(state, qty):
    return [{
        "side": "sell",
        "symbol": SYMBOL,
        "qty": int(qty),
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }]


def on_batch(state, batch):
    """Decide this bar's orders (they fill at the next bar's open)."""
    if state.warming_up:
        return []
    close = state.close(SYMBOL)
    if close is None:
        return []
    _s["closes"].append(close)
    scored_bar = state.seq - state.warmup_bars
    min_notional = _min_notional(state)

    # The opening core buy is decided once, on the first scored batch.
    if not _s["core_bought"]:
        _s["core_bought"] = True
        notional = state.cash * CORE_BPS // BPS
        if notional >= min_notional:
            return _buy(state, notional)
        return []

    # Record the core's quantity once its buy has filled (one batch later).
    holding = state.positions.get(SYMBOL)
    if _s["core_qty"] is None and holding is not None and holding.qty > 0:
        _s["core_qty"] = holding.qty
    if _s["core_qty"] is None:
        return []

    qty = holding.qty if holding is not None else 0
    sleeve_qty = qty - _s["core_qty"]
    if sleeve_qty < 0:
        sleeve_qty = 0
    window = _s["closes"][-LOOKBACK_BARS:]
    trailing_high = max(window)

    if _s["sleeve"]:
        # The sleeve is held: track its post-entry high, then exit.
        if close > _s["sleeve_high"]:
            _s["sleeve_high"] = close
        if sleeve_qty > 0 and not _s["half_taken"] \
                and close * BPS >= _s["sleeve_entry"] * (BPS + TARGET_BPS):
            # Take half the profit at +2.00% and let the rest run.
            _s["half_taken"] = True
            half = sleeve_qty // 2
            if half > 0 and state.value(SYMBOL, half) >= min_notional:
                return _sell(state, half)
            return []
        if sleeve_qty > 0 and (
                close * BPS <= _s["sleeve_high"] * (BPS - TRAIL_BPS)
                or close * BPS <= _s["sleeve_entry"] * (BPS - STOP_BPS)):
            # Trailing stop (1.20% under the post-entry high) or hard stop
            # (1.50% under entry): sell the rest of the sleeve.
            _s["sleeve"] = False
            _s["armed"] = False
            _s["half_taken"] = False
            if state.value(SYMBOL, sleeve_qty) >= min_notional:
                return _sell(state, sleeve_qty)
            return []
        return []

    # No sleeve held: re-arm only after a halfway recovery, then buy a dip.
    if not _s["armed"] and close * BPS >= trailing_high * (BPS - REARM_BPS):
        _s["armed"] = True
    if (_s["armed"] and scored_bar <= NO_BUY_AFTER_BAR
            and close * BPS <= trailing_high * (BPS - DIP_BPS)
            and state.cash >= min_notional):
        _s["sleeve"] = True
        _s["sleeve_entry"] = close
        _s["sleeve_high"] = close
        _s["half_taken"] = False
        return _buy(state, state.cash)
    return []


makefun_bars.run(on_batch)
