"""A price-time priority limit order book.

Data structure
--------------
Two indexes per side, kept in sync:

* ``dict[price -> deque[Order]]`` -- the orders resting at each price level, in
  arrival order. A deque gives O(1) access to the front (the order with time
  priority) and O(1) append at the back (the newest arrival).
* a binary heap of live price levels -- a min-heap of prices for the asks, and
  a max-heap (prices negated) for the bids. This is what makes "what is the
  best price right now?" O(1) to read and O(log n) to maintain.

Why not keep one sorted list of prices? Because the hot operation is not
"iterate all prices in order", it is "give me the extreme price, and let me
add and remove levels cheaply". That is exactly a priority queue. A sorted
list would cost O(n) per insertion from shifting elements.

Stale heap entries are removed **lazily**: when a price level empties, it is
deleted from the dict but its heap entry is left in place, and the next read
of the best price discards it. Eagerly removing an arbitrary element from a
binary heap is O(n); deferring the work makes it amortized O(log n) and costs
nothing in correctness, because the dict is the authority on what is live.

Complexity
----------
========================  ==========================================
submit (no match)         O(log n) in the number of live price levels
submit (per fill)         O(1) per maker order consumed
best bid / best ask       O(1) amortized
cancel                    O(k) within its own price level
========================  ==========================================

``cancel`` is the one honest wart: scanning a deque to find the order is O(k)
in the size of that level. A production engine stores an intrusive doubly
linked node per order so cancellation is O(1), which matters because real
markets cancel the large majority of orders they send. Fixing that is a
deliberate next step, not an oversight -- see the roadmap in the README.
"""

from __future__ import annotations

import heapq
from collections import deque
from itertools import count

from .order import Order, Side
from .trade import Trade


class OrderBook:
    """A single-instrument limit order book with a continuous auction.

    >>> from lob.order import Side, limit, market
    >>> book = OrderBook()
    >>> _ = book.submit(limit(Side.SELL, price=101, quantity=10))
    >>> _ = book.submit(limit(Side.BUY, price=100, quantity=5))
    >>> book.best_bid, book.best_ask, book.spread
    (100, 101, 1)
    >>> trades = book.submit(market(Side.BUY, quantity=4))
    >>> trades[0].price, trades[0].quantity
    (101, 4)
    """

    def __init__(self) -> None:
        self._bid_levels: dict[int, deque[Order]] = {}
        self._ask_levels: dict[int, deque[Order]] = {}
        self._bid_heap: list[int] = []  # negated prices -> max-heap
        self._ask_heap: list[int] = []  # prices -> min-heap
        self._by_id: dict[int, Order] = {}
        self._sequence = count(1)

        self.trades: list[Trade] = []
        self.last_trade_price: int | None = None

    # ------------------------------------------------------------------
    # side plumbing
    # ------------------------------------------------------------------
    def _own_side(self, side: Side) -> tuple[dict[int, deque[Order]], list[int], int]:
        """The (levels, heap, sign) a resting order of ``side`` belongs to."""
        if side is Side.BUY:
            return self._bid_levels, self._bid_heap, -1
        return self._ask_levels, self._ask_heap, 1

    def _best(self, levels: dict[int, deque[Order]], heap: list[int], sign: int) -> int | None:
        """Best live price on a side, discarding stale heap entries."""
        while heap:
            price = sign * heap[0]
            if levels.get(price):  # a non-empty deque is live
                return price
            heapq.heappop(heap)
            levels.pop(price, None)
        return None

    # ------------------------------------------------------------------
    # top of book
    # ------------------------------------------------------------------
    @property
    def best_bid(self) -> int | None:
        """Highest price anyone is willing to buy at."""
        return self._best(self._bid_levels, self._bid_heap, -1)

    @property
    def best_ask(self) -> int | None:
        """Lowest price anyone is willing to sell at."""
        return self._best(self._ask_levels, self._ask_heap, 1)

    @property
    def spread(self) -> int | None:
        """Ask minus bid, in ticks. ``None`` if either side is empty.

        The spread is the round-trip cost of immediacy: what you pay to buy
        now and sell now. It is the market's price for liquidity.
        """
        bid, ask = self.best_bid, self.best_ask
        if bid is None or ask is None:
            return None
        return ask - bid

    @property
    def mid_price(self) -> float | None:
        """Arithmetic midpoint of the quotes, in ticks (may be a half-tick)."""
        bid, ask = self.best_bid, self.best_ask
        if bid is None or ask is None:
            return None
        return (bid + ask) / 2

    def volume_at(self, side: Side, price: int) -> int:
        """Total resting quantity at one price on one side."""
        levels, _, _ = self._own_side(side)
        return sum(o.remaining for o in levels.get(price, ()))

    def depth(self, side: Side, levels: int = 5) -> list[tuple[int, int]]:
        """``[(price, quantity), ...]`` best price first, up to ``levels`` deep."""
        own, _, _ = self._own_side(side)
        prices = sorted(own, reverse=side is Side.BUY)
        out = []
        for price in prices:
            qty = sum(o.remaining for o in own[price])
            if qty:
                out.append((price, qty))
            if len(out) == levels:
                break
        return out

    def __len__(self) -> int:
        """Number of live resting orders."""
        return len(self._by_id)

    # ------------------------------------------------------------------
    # mutation
    # ------------------------------------------------------------------
    def submit(self, order: Order) -> list[Trade]:
        """Match ``order`` against the book, resting any unfilled remainder.

        Returns just the trades this call produced. A market order's unfilled
        remainder is discarded; a limit order's remainder joins the book at
        the back of its price level.
        """
        if order.order_id in self._by_id:
            raise ValueError(f"order #{order.order_id} is already live")
        if order.filled:
            raise ValueError("cannot submit a partially filled order")

        trades = self._match(order)
        if order.remaining and not order.is_market:
            self._rest(order)
        return trades

    def _crosses(self, taker: Order, best: int) -> bool:
        """Is the taker willing to trade at ``best``?"""
        if taker.is_market:
            return True
        if taker.side is Side.BUY:
            return taker.price >= best
        return taker.price <= best

    def _match(self, taker: Order) -> list[Trade]:
        levels, heap, sign = self._own_side(taker.side.opposite)
        trades: list[Trade] = []

        while taker.remaining:
            best = self._best(levels, heap, sign)
            if best is None or not self._crosses(taker, best):
                break

            queue = levels[best]
            while queue and taker.remaining:
                maker = queue[0]
                quantity = min(taker.remaining, maker.remaining)

                maker.filled += quantity
                taker.filled += quantity

                trade = Trade(
                    price=best,  # the maker's price -- see Trade's docstring
                    quantity=quantity,
                    aggressor=taker.side,
                    taker_order_id=taker.order_id,
                    maker_order_id=maker.order_id,
                    taker_agent=taker.agent_id,
                    maker_agent=maker.agent_id,
                    sequence=next(self._sequence),
                )
                trades.append(trade)
                self.trades.append(trade)
                self.last_trade_price = best

                if maker.is_filled:
                    queue.popleft()
                    self._by_id.pop(maker.order_id, None)

            if not queue:
                # Level is spent. Its heap entry is dropped lazily by _best.
                levels.pop(best, None)

        return trades

    def _rest(self, order: Order) -> None:
        levels, heap, sign = self._own_side(order.side)
        queue = levels.get(order.price)
        if queue is None:
            queue = levels[order.price] = deque()
            # Push only when the level is newly created, so the heap holds at
            # most one entry per live level.
            heapq.heappush(heap, sign * order.price)
        queue.append(order)
        self._by_id[order.order_id] = order

    def cancel(self, order_id: int) -> bool:
        """Pull a resting order. Returns False if it was unknown or already gone."""
        order = self._by_id.pop(order_id, None)
        if order is None:
            return False

        levels, _, _ = self._own_side(order.side)
        queue = levels.get(order.price)
        if queue is not None:
            try:
                queue.remove(order)  # O(k) -- identity comparison, eq=False
            except ValueError:
                pass
            if not queue:
                levels.pop(order.price, None)
        return True

    def get(self, order_id: int) -> Order | None:
        """The live order with this id, if it is still resting."""
        return self._by_id.get(order_id)

    # ------------------------------------------------------------------
    # presentation
    # ------------------------------------------------------------------
    def __repr__(self) -> str:
        return (
            f"OrderBook(bid={self.best_bid}, ask={self.best_ask}, "
            f"resting={len(self)}, trades={len(self.trades)})"
        )

    def format_depth(self, levels: int = 5) -> str:
        """A human-readable ladder, best prices in the middle."""
        asks = self.depth(Side.SELL, levels)[::-1]
        bids = self.depth(Side.BUY, levels)
        lines = [f"{'price':>8} {'bid':>7} {'ask':>7}"]
        for price, qty in asks:
            lines.append(f"{price:>8} {'':>7} {qty:>7}")
        for price, qty in bids:
            lines.append(f"{price:>8} {qty:>7} {'':>7}")
        spread = self.spread
        lines.append(f"spread={spread if spread is not None else '-'} mid={self.mid_price}")
        return "\n".join(lines)
