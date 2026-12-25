#!/usr/bin/env python3
"""Washout rider, third generation: recycle faster, add once into deeper washouts.

Strategy in one paragraph
-------------------------
Every hourly bar, look at each of the seven symbols and measure how far its
close has fallen versus the close six bars earlier. A symbol down at least 3%
over that span is a "washout" candidate; candidates are bought deepest-first,
at most five positions at once, each sized at 19% of equity and never more
than the cash actually on hand (a sell decided on the same bar does not fund
a buy, because the harness fills both at the next open). A position leaves
when its value at the latest close reaches 102.5% of its total cost (fees
included), or after 36 bars from its fill, whichever comes first. There is
no stop-loss: the sweep below showed stops consistently amputated the
recovery leg. If a held symbol washes out further -- down at least 5% over
six bars -- one extra tranche is added, capped by the 25% weight room, so
the average cost steps down into the deeper dislocation instead of chasing
strength. Buys whose estimated pool impact exceeds 50 bps are skipped, and
every order carries a 300 bps max-slippage bound so a gap at the fill open
cannot turn a washout entry into a chase. Everything else sits in cash.

Why these numbers (measured, not guessed)
-----------------------------------------
The previous generation (same washout entry, +3% take-profit, 48-bar hold,
no scale-in) graded +$376.65 on the dev window with 5.08% max drawdown.
Before changing anything I rebuilt the harness economics in a causal
simulator -- one-bar latency, 10 bps fee, 5 bps slippage, constant-product
pool impact from each bar's depth, end-of-window flattening at cost -- and
it reproduced that entry exactly: +$376.65, 5.08% drawdown, 13 buys,
8 sells, 10 of 13 closes green, six symbols. Only then did I sweep:

* Take-profit: 1.5% +$431, 2.0% +$438, 2.25% +$462, 2.5% +$565,
  2.75% +$586, 3.0% +$377, 4.0% +$120. A broad shelf below 3%: banking
  the bounce earlier recycles capital into the next washout instead of
  watching the last half-percent round-trip. 2.5% sits mid-shelf, away
  from the cliff at 3%.
* Hold cap at 2.5% TP: 24 bars +$555, 30 +$605, 36 +$602, 42 +$601,
  48 +$565. Another flat shelf; 36 is its middle and suits a 72-bar
  final window better than 48, because a position opened mid-window
  still exits by rule rather than by flattening.
* Scale-in at -5%: +$641 versus +$602 without; the -4.5% and -6%
  neighbours give +$641 and +$610, so the effect is not a knife-edge.
* Rejected by the same sweep: threshold -2.5%/-3.5% (+$324/+$313),
  lookback 4/12 (-$115/+$147; lookback 8 printed +$646 but its second
  split-half was only +$4 and its neighbours collapse, a spike, not a
  shelf), 4x24% sizing (+$436, pure size, more tail), trailing exits
  (+$367), stop-losses -4%/-6%/-8% (+$223/+$287/+$255), breadth filters
  (+$167), a momentum sleeve (+$292), and a late-window threshold
  relaxation meant to insure the minimum-trades guardrail, which cut
  the rolling-72-bar median from +$43 to +$0.50 and was dropped.

Robustness of the chosen configuration in the simulator: net +$641.05,
max drawdown 3.94%, 28 trades, split halves +$529 / +$112, +$508 at
double fees, and a +$43 median across rolling 72-bar windows (the final
window's length) versus -$4 for the previous generation. The final is
three forward days nobody has seen, so the design deliberately keeps
the entry rule that already worked and only changes how profits are
banked and how a deepening washout is averaged -- both shelves, not
spikes. Deterministic: no clock, no randomness, integer money math.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- strategy constants (see the module docstring for how each was chosen) ---
LOOKBACK = 6            # bars over which a washout is measured
WASHOUT_BPS = 300       # entry: close at least 3.00% below the lookback close
SCALE_BPS = 500         # scale-in: held symbol down at least 5.00%
TAKE_PROFIT_PERMILLE = 1025   # exit at value >= 102.5% of total cost
HOLD_BARS = 36          # exit this many bars after the fill, win or lose
MAX_POSITIONS = 5       # concurrent washout positions
SIZE_PCT = 19           # percent of equity per first tranche
IMPACT_CAP_BPS = 50     # skip buys whose pool impact estimate exceeds this
MAX_SLIPPAGE_BPS = 300  # bound the fill move from the decision close
MIN_NOTIONAL = 1_000_000      # harness minimum, quote units (1 USDC)

# Rolling close history per symbol, oldest first, appended once per batch.
closes = {}
# Per held symbol: [first_seen_seq, tranches, last_known_cost]. The fill bar
# is the batch where the position first appears, which is exactly the bar
# whose open priced it, so age = state.seq - first_seen_seq.
tracked = {}


def sync_positions(state):
    """Reconcile local bookkeeping with the harness account snapshot."""
    for symbol in list(tracked):
        if symbol not in state.positions:
            del tracked[symbol]
    for symbol, holding in state.positions.items():
        if symbol not in tracked:
            tracked[symbol] = [state.seq, 1, holding.cost]
        elif holding.cost > tracked[symbol][2]:
            # Cost grew since last bar: the scale-in tranche filled.
            tracked[symbol][1] += 1
            tracked[symbol][2] = holding.cost


def exit_orders(state):
    """Sell every position that hit its take-profit or its hold cap."""
    orders = []
    exiting = set()
    for symbol, holding in state.positions.items():
        value = state.value(symbol, holding.qty)
        banked = value * 1000 >= holding.cost * TAKE_PROFIT_PERMILLE
        first_seen = tracked.get(symbol, [state.seq])[0]
        stale = state.seq - first_seen >= HOLD_BARS
        if banked or stale:
            exiting.add(symbol)
            orders.append({
                "side": "sell",
                "symbol": symbol,
                "qty": holding.qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
    return orders, exiting


def washout_candidates(state, exiting):
    """Symbols down enough over the lookback, deepest fall first.

    A held symbol only qualifies at the deeper scale-in threshold and only
    while it still has its one extra tranche unused; a symbol being sold
    this bar never re-enters on the same decision.
    """
    found = []
    for symbol in state.symbols:
        history = closes.get(symbol, [])
        if len(history) <= LOOKBACK:
            continue
        now, then = history[-1], history[-1 - LOOKBACK]
        if then <= 0:
            continue
        fall_bps = (then - now) * 10000 // then
        held = symbol in state.positions
        if held and symbol in exiting:
            continue
        if held:
            first_seen, tranches = tracked.get(symbol, [state.seq, 1])[:2]
            # A late scale-in would pay two fees for a handful of bars
            # before the hold cap forces the exit anyway; only add while
            # at least six bars of runway remain for the bounce to pay.
            if tranches >= 2 or fall_bps < SCALE_BPS:
                continue
            if state.seq - first_seen > HOLD_BARS - 6:
                continue
        elif fall_bps < WASHOUT_BPS:
            continue
        found.append((-fall_bps, symbol, held))
    found.sort()
    return [(symbol, held) for _, symbol, held in found]


def entry_orders(state, exiting):
    """Buy washouts deepest-first within slots, cash, weight and impact."""
    orders = []
    slots = MAX_POSITIONS - len(state.positions)
    cash_left = state.cash  # same-bar sells do not fund these buys
    for symbol, held in washout_candidates(state, exiting):
        if not held and slots <= 0:
            continue
        spend = min(state.equity * SIZE_PCT // 100, cash_left,
                    state.weight_room(symbol))
        if spend < MIN_NOTIONAL:
            continue
        # Impact is priced on the spend after the 10 bps fee, matching how
        # the harness models the pool leg of the fill.
        impact = state.impact_bps(symbol, spend * 999 // 1000)
        if impact is None or impact > IMPACT_CAP_BPS:
            continue
        orders.append({
            "side": "buy",
            "symbol": symbol,
            "notional_quote_units": spend,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        })
        cash_left -= spend
        if not held:
            slots -= 1
    return orders


def on_batch(state, batch):
    for bar in batch["bars"]:
        history = closes.setdefault(bar["symbol"], [])
        history.append(int(bar["c"]))
        # Only the lookback window is ever read; keep memory flat however
        # long the replay runs instead of accumulating every close.
        del history[:-LOOKBACK - 1]
    sync_positions(state)
    if state.warming_up:
        return []
    sells, exiting = exit_orders(state)
    return sells + entry_orders(state, exiting)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
