"""Senja Pump Sprint: confirmed early momentum, small stakes, fast exits.

Idea in one line: most fresh pump.fun coins die, so only pay up for a coin
that already shows broad, buy-led demand (many distinct buyers, buy volume
well above sell volume, price lifting off its launch level but not yet
parabolic), size each bet at a small slice of the 10 SOL bankroll, and get
out quickly on a take-profit, a trailing stop, a hard stop, or a clock.

Guardrails shape the sizing: the run needs round trips of at least
0.01 SOL on at least 20 coins, at most 5 positions may be open, and one
order may spend at most 1% of a coin's real SOL reserve.  So a coin only
qualifies once its real reserve is deep enough that the cap allows a
meaningful stake, and stakes stay in a narrow band so no single coin can
sink the drawdown limit.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry filters -------------------------------------------------------
MIN_REAL_RESERVE = 3 * SOL          # cap (1%) then allows >= 0.04 SOL
MAX_REAL_RESERVE = 90 * SOL         # late-stage curves: upside mostly gone
MIN_DISTINCT_BUYERS = 7
MIN_BUY_COUNT = 10
MIN_BUY_SELL_RATIO = 3.0            # cumulative buy SOL vs sell SOL
MIN_LIFT = 1.05                     # price vs launch price
MAX_LIFT = 1.45                      # do not chase a vertical candle
MAX_AGE_SLOTS = 600                # ~24 min at 0.4 s/slot; fresh coins only
RECENT_SLOTS = 300                  # ~2 min window for live momentum
MIN_RECENT_BUY_SOL = SOL // 3
MAX_SINGLE_BUY_SHARE = 0.45         # one whale != broad demand

# --- sizing --------------------------------------------------------------
BASE_STAKE = 60_000_000             # 0.06 SOL
STRONG_STAKE = 100_000_000          # 0.11 SOL when demand is exceptional
MIN_STAKE = 15_000_000              # comfortably above the 0.01 round trip
MAX_TOTAL_EXPOSURE = 700_000_000    # 0.7 SOL across all open positions

# --- exits ---------------------------------------------------------------
TAKE_PROFIT = 1.18                  # +45% vs average entry price: sell all
TRAIL_ARM = 1.10                    # after +22%, trail the peak ...
TRAIL_DROP = 0.95                   # ... and exit 12% below that peak
STOP_LOSS = 0.92                    # -18%: thesis is wrong, leave
SOFT_TIME_SLOTS = 350              # ~7.5 min: leave unless clearly winning
HARD_TIME_SLOTS = 1000              # ~20 min: always leave
SLIPPAGE_BPS = 900


class Coin:
    """Per-mint tape summary built only from events this run has seen."""

    __slots__ = (
        "born_slot", "launch_price", "buy_sol", "sell_sol", "buy_count",
        "buyers", "biggest_buy", "recent", "creator", "creator_sold",
    )

    def __init__(self, slot, price, creator):
        self.born_slot = slot
        self.launch_price = price
        self.buy_sol = 0
        self.sell_sol = 0
        self.buy_count = 0
        self.buyers = set()
        self.biggest_buy = 0
        self.recent = deque()       # (slot, signed_sol) buys +, sells -
        self.creator = creator
        self.creator_sold = False


coins = {}
entered = set()                     # one shot per coin, win or lose
entry_info = {}                     # mint -> (slot, entry_price, peak_price)
pending_sell = set()


def curve_price(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def note_events(state, batch):
    slot = batch["slot"]
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            # Launch price from the event itself: state.curves already
            # reflects every trade in this batch, so it is not the open.
            vt = int(e.get("virtual_token_reserves") or 0)
            vq = int(e.get("virtual_quote_reserves") or 0)
            price = vq / vt if vt > 0 else curve_price(state.curves.get(mint))
            coins[mint] = Coin(slot, price, e.get("creator") or e.get("user"))
        elif kind == "TradeEvent":
            coin = coins.get(mint)
            if coin is None:
                # Coin existed before the window: no launch anchor, skip it
                # for entry purposes but still track exits via positions.
                coin = Coin(slot, curve_price(state.curves.get(mint)), None)
                coin.born_slot = slot - MAX_AGE_SLOTS - 1
                coins[mint] = coin
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            user = e.get("user")
            if e.get("is_buy") in (True, "True", "true"):
                coin.buy_sol += amount
                coin.buy_count += 1
                if user:
                    coin.buyers.add(user)
                coin.biggest_buy = max(coin.biggest_buy, amount)
                coin.recent.append((slot, amount))
            else:
                coin.sell_sol += amount
                if user and coin.creator and user == coin.creator:
                    coin.creator_sold = True
                coin.recent.append((slot, -amount))
            while coin.recent and coin.recent[0][0] < slot - RECENT_SLOTS:
                coin.recent.popleft()


def recent_flow(coin):
    buys = sum(a for _, a in coin.recent if a > 0)
    sells = -sum(a for _, a in coin.recent if a < 0)
    return buys, sells


def exit_orders(state, slot, budget):
    """Sell whole positions on TP / trailing / stop / clock / dead tape."""
    orders = []
    for mint in sorted(state.positions):
        if len(orders) >= budget or mint in pending_sell:
            continue
        holding = state.positions[mint]
        curve = state.curves.get(mint)
        price = curve_price(curve)
        info = entry_info.get(mint)
        avg = holding.cost_lamports / holding.token_amount if holding.token_amount else price
        if info is None:
            # Position appeared without our note (fill raced the batch):
            # anchor entry price on cost basis and start the clock now.
            info = entry_info[mint] = [slot, avg, price, True]
        elif len(info) < 4:
            # First sighting of the fill: replace the pre-trade price guess
            # with the real average cost so exit ratios are honest.
            info[1] = avg
            info[2] = max(info[2], price)
            info.append(True)
        held = slot - info[0]
        info[2] = max(info[2], price)
        ratio = price / info[1] if info[1] > 0 else 1.0
        peak_ratio = info[2] / info[1] if info[1] > 0 else 1.0
        coin = coins.get(mint)
        recent_buys, recent_sells = recent_flow(coin) if coin else (0, 0)
        tape_dead = held > 250 and recent_sells > 2 * max(recent_buys, 1) and ratio < 1.05
        complete = curve is not None and curve.complete
        reason = (
            complete
            or ratio >= TAKE_PROFIT
            or (peak_ratio >= TRAIL_ARM and price <= info[2] * TRAIL_DROP)
            or ratio <= STOP_LOSS
            or held >= HARD_TIME_SLOTS
            or (held >= SOFT_TIME_SLOTS and ratio < 1.12)
            or tape_dead
        )
        if reason and holding.token_amount > 0:
            orders.append({
                "side": "sell", "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            pending_sell.add(mint)
    # A sell that filled removes the position; forget stale pending marks.
    pending_sell.intersection_update(state.positions)
    return orders


def entry_score(state, mint, slot):
    """Return (score, stake) for a qualifying coin, else None."""
    coin = coins.get(mint)
    curve = state.curves.get(mint)
    if coin is None or curve is None or curve.complete:
        return None
    if mint in entered or mint in state.positions:
        return None
    if slot - coin.born_slot > MAX_AGE_SLOTS or coin.creator_sold:
        return None
    if not (MIN_REAL_RESERVE <= curve.real_quote_reserves <= MAX_REAL_RESERVE):
        return None
    if coin.buy_count < MIN_BUY_COUNT or len(coin.buyers) < MIN_DISTINCT_BUYERS:
        return None
    if coin.buy_sol < MIN_BUY_SELL_RATIO * max(coin.sell_sol, 1):
        return None
    if coin.biggest_buy > MAX_SINGLE_BUY_SHARE * coin.buy_sol:
        return None
    price = curve_price(curve)
    if coin.launch_price <= 0:
        return None
    lift = price / coin.launch_price
    if not (MIN_LIFT <= lift <= MAX_LIFT):
        return None
    recent_buys, recent_sells = recent_flow(coin)
    if recent_buys < MIN_RECENT_BUY_SOL or recent_buys < 1.6 * max(recent_sells, 1):
        return None
    # Score favours broad, fresh, still-rising demand over a late spike.
    age = max(slot - coin.born_slot, 1)
    score = (
        len(coin.buyers) * 2.0
        + min(coin.buy_sol / SOL, 30.0)
        + min(recent_buys / SOL, 10.0) * 2.0
        + (lift - 1.0) * 6.0
        - age / 600.0
    )
    exceptional = len(coin.buyers) >= 14 and recent_buys >= 2 * SOL and lift <= 2.0
    stake = STRONG_STAKE if exceptional else BASE_STAKE
    return score, stake, price


def on_batch(state, batch):
    slot = batch["slot"]
    note_events(state, batch)
    caps = state.hello["caps"]
    orders = exit_orders(state, slot, caps["max_orders_per_batch"])

    slots_free = caps["max_open_positions"] - state.committed_position_count()
    # Sells sent this batch do not free a slot until they fill, so entries
    # only use slots that are genuinely empty right now.
    if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
        return orders
    exposure = sum(p.cost_lamports for p in state.positions.values())
    for p in state.pending.values():
        if p.order["side"] == "buy":
            exposure += int(p.order["quote_lamports"])
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()

    # Only scan coins touched recently; the full curve dict grows all run.
    touched = {e["mint"] for e in batch["events"]}
    candidates = []
    for mint in touched:
        got = entry_score(state, mint, slot)
        if got is not None:
            candidates.append((got[0], mint, got[1], got[2]))
    candidates.sort(key=lambda c: (-c[0], c[1]))

    for _score, mint, stake, price in candidates:
        if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
            break
        amount = min(stake, state.max_buy_lamports(mint))
        if amount < MIN_STAKE:
            continue
        if exposure + amount > MAX_TOTAL_EXPOSURE or free < amount + tx:
            continue
        orders.append({
            "side": "buy", "mint": mint, "quote_lamports": amount,
            "max_slippage_bps": SLIPPAGE_BPS,
        })
        entered.add(mint)
        entry_info[mint] = [slot, price, price]
        exposure += amount
        free -= amount + tx
        slots_free -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
