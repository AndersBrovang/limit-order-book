"""Microstructure measurements taken off a book or a trade tape.

These are the quantities market microstructure theory actually talks about.
Each one is cheap to compute and says something an economist would recognise.
"""

from __future__ import annotations

from collections.abc import Sequence

from .book import OrderBook
from .order import Side
from .trade import Trade


def to_currency(ticks: float | None, tick_size: float = 0.01) -> float | None:
    """Convert a tick price to currency at the display boundary only."""
    if ticks is None:
        return None
    return ticks * tick_size


def weighted_mid(book: OrderBook) -> float | None:
    """Size-weighted midpoint, a.k.a. the microprice.

    The plain midpoint ignores how much size is standing on each side. If
    1,000 units are bid and only 10 offered, the next trade is far likelier to
    print at the ask, so the "true" price sits above the midpoint. Weighting
    each quote by the *opposite* side's size captures that:

        (bid x ask_qty + ask x bid_qty) / (bid_qty + ask_qty)

    Heavy bid pressure pulls the result toward the ask, which is the direction
    price is likely to move. This is a standard short-horizon fair-value proxy
    and predicts the next print better than the midpoint does.
    """
    bid, ask = book.best_bid, book.best_ask
    if bid is None or ask is None:
        return None
    bid_qty = book.volume_at(Side.BUY, bid)
    ask_qty = book.volume_at(Side.SELL, ask)
    total = bid_qty + ask_qty
    if total == 0:
        return book.mid_price
    return (bid * ask_qty + ask * bid_qty) / total


def depth_imbalance(book: OrderBook, levels: int = 1) -> float | None:
    """Order book imbalance in [-1, 1]: +1 is all bid, -1 is all ask.

    Computed over the top ``levels`` price levels. Persistently positive
    imbalance is one of the most robust short-horizon predictors of price
    moves in equity microstructure -- buying pressure is visible in the book
    before it is visible in the price.
    """
    bid_qty = sum(q for _, q in book.depth(Side.BUY, levels))
    ask_qty = sum(q for _, q in book.depth(Side.SELL, levels))
    total = bid_qty + ask_qty
    if total == 0:
        return None
    return (bid_qty - ask_qty) / total


def vwap(trades: Sequence[Trade]) -> float | None:
    """Volume-weighted average price of a trade tape, in ticks."""
    volume = sum(t.quantity for t in trades)
    if volume == 0:
        return None
    return sum(t.notional for t in trades) / volume


def effective_spread(trade: Trade, mid_before: float) -> float:
    """Signed cost the aggressor paid versus the pre-trade midpoint, in ticks.

    Positive means the taker paid away from the midpoint -- the usual case,
    and the maker's compensation for providing immediacy. Doubling it gives
    the conventional "effective spread" quoted in the literature.
    """
    direction = 1 if trade.aggressor is Side.BUY else -1
    return direction * (trade.price - mid_before)


def tape_summary(trades: Sequence[Trade]) -> dict[str, float | int | None]:
    """Headline stats for a trade tape."""
    if not trades:
        return {"trades": 0, "volume": 0, "vwap": None, "high": None, "low": None}
    prices = [t.price for t in trades]
    return {
        "trades": len(trades),
        "volume": sum(t.quantity for t in trades),
        "vwap": vwap(trades),
        "high": max(prices),
        "low": min(prices),
        "buy_volume": sum(t.quantity for t in trades if t.aggressor is Side.BUY),
        "sell_volume": sum(t.quantity for t in trades if t.aggressor is Side.SELL),
    }
