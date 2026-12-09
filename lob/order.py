"""Order primitives.

Prices are **integers measured in ticks**, never floats. Two reasons:

1. Real exchanges quote on a discrete price grid -- a tick -- so integers are
   the honest model, not an approximation of one.
2. Float arithmetic makes ``0.1 + 0.2 == 0.3`` false. Inside a matching loop
   that compares prices millions of times, that silently produces fills that
   should not have happened. Integers make the comparison exact.

Convert to currency only at the display boundary: ``lob.metrics.to_currency``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from itertools import count


class Side(Enum):
    """Which direction an order trades in."""

    BUY = "buy"
    SELL = "sell"

    @property
    def opposite(self) -> Side:
        return Side.SELL if self is Side.BUY else Side.BUY


# Process-wide order id source. The book itself stamps its own arrival
# sequence, so ids only need to be unique, not meaningful.
_order_ids = count(1)


@dataclass(eq=False)
class Order:
    """A single order.

    ``price is None`` means a market order: it takes whatever liquidity the
    book is showing and any unfilled remainder is discarded rather than rested
    (that is the standard "immediate-or-cancel the remainder" treatment -- a
    market order has no price to rest at).

    ``eq=False`` keeps dataclass identity semantics, so two orders with equal
    fields are still distinct objects. The book relies on that when removing a
    specific order from a price level.
    """

    side: Side
    quantity: int
    price: int | None = None
    agent_id: str = "anon"
    order_id: int = field(default_factory=lambda: next(_order_ids))
    filled: int = 0

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError(f"quantity must be positive, got {self.quantity}")
        if self.price is not None and self.price <= 0:
            raise ValueError(f"price must be a positive tick, got {self.price}")
        if not isinstance(self.quantity, int):
            raise TypeError("quantity must be an int")
        if self.price is not None and not isinstance(self.price, int):
            raise TypeError("price must be an int number of ticks, not a float")

    @property
    def is_market(self) -> bool:
        return self.price is None

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled

    @property
    def is_filled(self) -> bool:
        return self.remaining == 0

    def __repr__(self) -> str:
        kind = "MKT" if self.is_market else f"{self.price}"
        return (
            f"Order(#{self.order_id} {self.side.value} {self.remaining}"
            f"/{self.quantity} @ {kind})"
        )


def limit(side: Side, price: int, quantity: int, agent_id: str = "anon") -> Order:
    """A limit order: trade only at ``price`` or better."""
    return Order(side=side, price=price, quantity=quantity, agent_id=agent_id)


def market(side: Side, quantity: int, agent_id: str = "anon") -> Order:
    """A market order: cross the spread for up to ``quantity``."""
    return Order(side=side, price=None, quantity=quantity, agent_id=agent_id)
