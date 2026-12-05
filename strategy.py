"""Launch-sniper paper-trading bot for the pump.fun bonding-curve replay (agent-fun/replay/v2).

Idea: almost every new pump.fun coin dumps, so the bot only ever buys once, in the
fourth slot after a coin is created (age 3: the opening dump has already shown itself),
only launches that pass a rug filter (the creator bought at least 0.05 SOL and has not
sold, at most two distinct wallets piled in at the open), and only a small fixed stake
of 0.03 SOL per coin. Every position is then managed the same way: sell it whole at a
take-profit, at a stop loss, the moment the creator sells, or when it has been held
longer than a few slots. Winners are small and frequent; losers are cut before they
can bleed. With hundreds of launches in a window, the edge comes from the filter plus
the hard exits, not from any single coin. The settings were picked by sweeping the
dev window and preferring flat regions over single best cells: later entry, a creator
with skin in the game, and a small stake each cut the dev loss by an order of
magnitude against the kit's pilot sniper.

Everything here is a pure function of the hello and batch messages the harness sends:
no clock, no environment reads, no randomness, and iteration only over insertion-ordered
dicts and lists, so the two graded executions produce byte-identical action logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

LAMPORTS = 1_000_000_000
CURVE_FEE = 0.0125  # protocol 95 bps + creator 30 bps taken on every curve trade
BPS = 10_000


class Params:
    """All tunables in one place so a sweep can rebuild the bot with new numbers."""

    def __init__(self, **over):
        # entry: age window (slots since the CreateEvent)
        self.min_age = 3
        self.max_age = 3
        # sizing (SOL)
        self.stake_sol = 0.03
        self.min_buy_sol = 0.005
        # real SOL reserve window at decision time
        self.min_rq_sol = 0.30
        self.max_rq_sol = 30.0
        # creator's own buys (SOL) in the opening tape
        self.min_dev_buy_sol = 0.05
        self.max_dev_buy_sol = 2.5
        # opening-tape filters
        self.max_buyers = 2  # distinct non-creator buyers seen before entry
        self.skip_dev_sold = True
        self.max_big_sell_bps = 10_000  # off: largest single non-creator sell, bps of real SOL
        # price now over the create price (fraction)
        self.min_runup = 0.0
        self.max_runup = 100.0
        # exits (fractions of cost)
        self.take_profit = 0.30
        self.stop_loss = 0.12
        self.trail_arm = 1e9  # off: trailing stop never arms
        self.trail = 0.10
        self.max_hold = 10  # slots
        self.exit_on_dev_sell = True
        self.buy_slip_bps = 10_000
        for k, v in over.items():
            setattr(self, k, v)


DEFAULT_PARAMS = Params()


class Book:
    """Everything watched about one coin, from its CreateEvent on."""

    __slots__ = ("created", "creator", "create_price", "dev_buy", "dev_sold",
                 "buyers", "biggest_sell", "decided", "last_exit")

    def __init__(self, created, creator, create_price):
        self.created = created
        self.creator = creator
        self.create_price = create_price
        self.dev_buy = 0.0  # SOL the creator bought in the opening tape
        self.dev_sold = False
        self.buyers = set()  # distinct non-creator buyers
        self.biggest_sell = 0.0  # largest single non-creator sell (SOL)
        self.decided = False  # entry decision already made (bought or passed)
        self.last_exit = -10**12


class Held:
    __slots__ = ("opened", "peak", "exiting", "filled")

    def __init__(self, opened):
        self.opened = opened
        self.peak = 0.0  # best close value seen (SOL)
        self.exiting = False
        self.filled = False


def _price(vq, vt):
    return vq / vt if vt else 0.0


def create_strategy(p=None):
    p = p or DEFAULT_PARAMS
    books = {}
    held = {}

    def book_of(mint, created, creator, create_price):
        b = books.get(mint)
        if b is None:
            b = Book(created, creator, create_price)
            books[mint] = b
        return b

    def on_batch(state, batch):
        now = batch["slot"]
        fresh = []  # mints whose CreateEvent arrived in this batch, in order
        for e in batch["events"]:
            mint = e["mint"]
            kind = e["event"]
            if kind == "CreateEvent":
                price = _price(int(e["virtual_quote_reserves"]), int(e["virtual_token_reserves"]))
                book_of(mint, e["slot"], e.get("creator") or e.get("user"), price)
                fresh.append(mint)
            elif kind == "TradeEvent":
                b = books.get(mint)
                if b is None:
                    continue
                sol = int(e["sol_amount"]) / LAMPORTS
                user = e["user"]
                if user == b.creator:
                    if e["is_buy"]:
                        b.dev_buy += sol
                    else:
                        b.dev_sold = True
                else:
                    if e["is_buy"]:
                        b.buyers.add(user)
                    elif sol > b.biggest_sell:
                        b.biggest_sell = sol

        marks = {m["mint"]: m for m in batch["marks"]}
        pending_by_mint = {}
        for po in state.pending.values():
            pending_by_mint[po.order["mint"]] = pending_by_mint.get(po.order["mint"], 0) + 1

        orders = []
        cap = state.hello["caps"]["max_orders_per_batch"]
        tx = state.tx_fee_lamports() / LAMPORTS

        def position_value(mint, pos, curve):
            mk = marks.get(mint)
            if mk is not None:
                vq = int(mk["virtual_quote_reserves"])
                vt = int(mk["virtual_token_reserves"])
            else:
                vq = curve.virtual_quote_reserves
                vt = curve.virtual_token_reserves
            tokens = pos.token_amount
            return (tokens * vq / (vt + tokens) / LAMPORTS) * (1 - CURVE_FEE) - tx

        # Exits first: take profit, stop loss, creator sold, or held too long.
        for mint in list(held):
            h = held[mint]
            pos = state.positions.get(mint)
            curve = state.curves.get(mint)
            if pos is None:
                if mint not in pending_by_mint:
                    held.pop(mint)
                    b = books.get(mint)
                    if b is not None and h.filled:
                        b.last_exit = now
                continue
            h.filled = True
            if curve is None or curve.complete:
                continue
            value = position_value(mint, pos, curve)
            cost = pos.cost_lamports / LAMPORTS
            if value > h.peak:
                h.peak = value
            do_exit = h.exiting
            if not do_exit and value >= cost * (1 + p.take_profit):
                do_exit = True
            if not do_exit and value <= cost * (1 - p.stop_loss):
                do_exit = True
            if not do_exit and h.peak >= cost * (1 + p.trail_arm) and value < h.peak * (1 - p.trail):
                do_exit = True
            if not do_exit and now - h.opened > p.max_hold:
                do_exit = True
            if not do_exit and p.exit_on_dev_sell:
                b = books.get(mint)
                if b is not None and b.dev_sold:
                    do_exit = True
            if not do_exit:
                continue
            h.exiting = True
            if mint in pending_by_mint:
                sell_pending = any(
                    po.order["mint"] == mint and po.order["side"] == "sell"
                    for po in state.pending.values()
                )
                if sell_pending:
                    continue
            if len(orders) >= cap:
                break
            orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount,
                           "max_slippage_bps": 10_000})

        # Entries: coins still inside the age window that pass the rug filter.
        free = state.free_cash_lamports() / LAMPORTS
        slots_left = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
        for mint in list(books):
            if len(orders) >= cap or slots_left <= 0:
                break
            b = books[mint]
            if b.decided or mint in held or mint in pending_by_mint:
                continue
            age = now - b.created
            if age < p.min_age or age > p.max_age:
                if age > p.max_age:
                    b.decided = True
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                b.decided = True
                continue
            rq_sol = curve.real_quote_reserves / LAMPORTS
            if rq_sol < p.min_rq_sol or rq_sol > p.max_rq_sol:
                continue
            if b.dev_buy < p.min_dev_buy_sol or b.dev_buy > p.max_dev_buy_sol:
                b.decided = True
                continue
            if p.skip_dev_sold and b.dev_sold:
                b.decided = True
                continue
            if len(b.buyers) > p.max_buyers:
                b.decided = True
                continue
            if b.biggest_sell * BPS > p.max_big_sell_bps * max(rq_sol, 1e-9):
                b.decided = True
                continue
            price = _price(curve.virtual_quote_reserves, curve.virtual_token_reserves)
            if b.create_price > 0:
                runup = price / b.create_price - 1.0
                if runup < p.min_runup or runup > p.max_runup:
                    b.decided = True
                    continue
            cap_sol = state.max_buy_lamports(mint) / LAMPORTS
            amount = min(cap_sol, p.stake_sol)
            if amount > free - tx:
                amount = free - tx
            if amount < p.min_buy_sol:
                continue
            orders.append({"side": "buy", "mint": mint,
                           "quote_lamports": int(amount * LAMPORTS),
                           "max_slippage_bps": p.buy_slip_bps})
            b.decided = True
            held[mint] = Held(now)
            free -= amount + tx
            slots_left -= 1
        return orders

    return on_batch


if __name__ == "__main__":
    makefun_bot.run(create_strategy())
