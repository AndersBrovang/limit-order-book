"""A guided tour of the order book, and a look at market impact.

Run it:  python examples/ladder_demo.py
"""

from lob import OrderBook, Side, limit, market
from lob.metrics import depth_imbalance, effective_spread, vwap, weighted_mid

TICK = 0.01


def money(ticks: float | None, dp: int = 2) -> str:
    """Ticks to currency. Midpoints land between ticks, so they need more dp."""
    return "-" if ticks is None else f"${ticks * TICK:,.{dp}f}"


def main() -> None:
    book = OrderBook()

    print("=" * 62)
    print("1. Market makers post liquidity on both sides")
    print("=" * 62)

    # Sellers stacked above, buyers stacked below: a normal, balanced book.
    for price, qty in [(10_102, 300), (10_103, 500), (10_104, 800), (10_105, 1_200)]:
        book.submit(limit(Side.SELL, price=price, quantity=qty, agent_id="mm"))
    for price, qty in [(10_101, 400), (10_100, 600), (10_099, 900), (10_098, 1_100)]:
        book.submit(limit(Side.BUY, price=price, quantity=qty, agent_id="mm"))

    print(book.format_depth())
    print(f"\nbest bid {money(book.best_bid)}   best ask {money(book.best_ask)}")
    print(f"spread   {book.spread} ticks ({money(book.spread)})")
    print(f"midpoint {money(book.mid_price, 3)}")
    print(f"microprice {money(weighted_mid(book), 3)}")
    print(f"imbalance (top level) {depth_imbalance(book):+.3f}")

    print()
    print("=" * 62)
    print("2. A patient buyer joins the queue instead of crossing")
    print("=" * 62)

    patient = limit(Side.BUY, price=10_101, quantity=200, agent_id="patient")
    trades = book.submit(patient)
    print(f"trades: {len(trades)}  -- none, it rested at the existing bid")
    print(f"queue at best bid is now {book.volume_at(Side.BUY, 10_101)} "
          f"(it sits behind the 400 already there)")

    print()
    print("=" * 62)
    print("3. An impatient buyer crosses the spread")
    print("=" * 62)

    mid_before = book.mid_price
    trades = book.submit(market(Side.BUY, quantity=250, agent_id="impatient"))
    print(f"filled {sum(t.quantity for t in trades)} at {money(trades[0].price)}")
    print(f"it paid {effective_spread(trades[0], mid_before):+.1f} ticks "
          f"versus the midpoint -- the cost of immediacy")
    print(f"the maker earned that half-spread for standing ready to trade")

    print()
    print("=" * 62)
    print("4. Market impact: a big order walks up the book")
    print("=" * 62)

    mid_before = book.mid_price
    print(f"midpoint before: {money(mid_before, 3)}")
    print(f"visible ask depth: {book.depth(Side.SELL)}")

    whale = market(Side.BUY, quantity=1_500, agent_id="whale")
    fills = book.submit(whale)

    print(f"\nthe order ate {len(fills)} price levels:")
    for trade in fills:
        print(f"   {trade.quantity:>5} @ {money(trade.price)}")

    average = vwap(fills)
    print(f"\naverage price paid  {money(average, 3)}")
    print(f"best price available {money(fills[0].price)}")
    print(f"slippage            {average - fills[0].price:.2f} ticks")
    print(f"midpoint after      {money(book.mid_price, 3)}")
    print(f"price moved         {book.mid_price - mid_before:+.1f} ticks")
    print(
        "\nThis is market impact: size moves price. Liquidity is finite, so a\n"
        "large order pays progressively worse prices as it consumes depth --\n"
        "which is exactly why execution algorithms slice orders over time."
    )

    print()
    print("=" * 62)
    print("5. The book after the damage")
    print("=" * 62)
    print(book.format_depth())
    print(f"\n{book!r}")


if __name__ == "__main__":
    main()
