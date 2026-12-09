"""Execution records."""

from __future__ import annotations

from dataclasses import dataclass

from .order import Side


@dataclass(frozen=True)
class Trade:
    """One execution between an incoming (taker) and a resting (maker) order.

    The trade prints at the **maker's** price, not the taker's. If you send a
    buy limit at 105 into an ask resting at 101, you pay 101: price
    improvement accrues to the order that crossed, and the resting order gets
    exactly the price it advertised. Getting this backwards is the classic
    matching-engine bug -- it quietly invents revenue that does not exist.
    """

    price: int
    quantity: int
    aggressor: Side
    taker_order_id: int
    maker_order_id: int
    taker_agent: str
    maker_agent: str
    sequence: int

    @property
    def notional(self) -> int:
        """Traded value in ticks x units."""
        return self.price * self.quantity

    def __repr__(self) -> str:
        return (
            f"Trade(#{self.sequence} {self.quantity} @ {self.price} "
            f"aggressor={self.aggressor.value})"
        )
