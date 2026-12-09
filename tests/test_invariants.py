"""Properties that must hold after *any* sequence of orders.

Unit tests check the cases you thought of. These check the cases you did not:
thousands of randomised order flows, each asserting the invariants a real
exchange must never violate.
"""

import random

import pytest

from lob import OrderBook, Side, limit, market


def random_flow(seed: int, steps: int = 400):
    """Run a randomised order flow and return (book, every order submitted)."""
    rng = random.Random(seed)
    book = OrderBook()
    submitted = []

    for _ in range(steps):
        action = rng.random()
        side = rng.choice([Side.BUY, Side.SELL])

        if action < 0.15 and len(book):
            # cancel a random live order
            live_id = rng.choice(list(book._by_id))
            book.cancel(live_id)
            continue

        if action < 0.30:
            order = market(side, quantity=rng.randint(1, 20))
        else:
            order = limit(side, price=rng.randint(90, 110), quantity=rng.randint(1, 20))

        submitted.append(order)
        book.submit(order)

    return book, submitted


@pytest.mark.parametrize("seed", range(25))
def test_book_is_never_crossed(seed):
    """The defining invariant: a bid above an ask means a missed trade."""
    book, _ = random_flow(seed)
    bid, ask = book.best_bid, book.best_ask
    if bid is not None and ask is not None:
        assert bid < ask, f"crossed book: bid {bid} >= ask {ask}"


@pytest.mark.parametrize("seed", range(25))
def test_quantity_is_conserved(seed):
    """Every unit filled is filled exactly twice: once as taker, once as maker."""
    book, submitted = random_flow(seed)
    filled = sum(o.filled for o in submitted)
    traded = sum(t.quantity for t in book.trades)
    assert filled == 2 * traded


@pytest.mark.parametrize("seed", range(25))
def test_no_resting_order_is_fully_filled(seed):
    """A filled order must leave the book, or it would fill again from nothing."""
    book, _ = random_flow(seed)
    for order in book._by_id.values():
        assert order.remaining > 0


@pytest.mark.parametrize("seed", range(25))
def test_resting_orders_match_the_price_levels(seed):
    """The id index and the price-level index never disagree."""
    book, _ = random_flow(seed)
    in_levels = [
        order
        for levels in (book._bid_levels, book._ask_levels)
        for queue in levels.values()
        for order in queue
    ]
    assert len(in_levels) == len(book)
    assert {o.order_id for o in in_levels} == set(book._by_id)


@pytest.mark.parametrize("seed", range(25))
def test_no_empty_price_levels_are_left_behind(seed):
    """Spent levels are removed, so `depth` never reports a phantom price."""
    book, _ = random_flow(seed)
    for levels in (book._bid_levels, book._ask_levels):
        for price, queue in levels.items():
            assert queue, f"empty level left at {price}"


@pytest.mark.parametrize("seed", range(25))
def test_market_orders_never_rest(seed):
    book, submitted = random_flow(seed)
    live = set(book._by_id)
    for order in submitted:
        if order.is_market:
            assert order.order_id not in live


@pytest.mark.parametrize("seed", range(10))
def test_trades_only_happen_at_prices_both_sides_accepted(seed):
    """No trade may print outside the taker's limit."""
    rng = random.Random(seed)
    book = OrderBook()
    for _ in range(300):
        side = rng.choice([Side.BUY, Side.SELL])
        price = rng.randint(90, 110)
        order = limit(side, price=price, quantity=rng.randint(1, 10))
        for trade in book.submit(order):
            if side is Side.BUY:
                assert trade.price <= price
            else:
                assert trade.price >= price


def test_sweeping_an_entire_side_empties_it_cleanly():
    """A big taker that eats the whole book leaves no residue."""
    book = OrderBook()
    for price in range(100, 110):
        book.submit(limit(Side.SELL, price=price, quantity=10))

    trades = book.submit(market(Side.BUY, quantity=1_000))

    assert sum(t.quantity for t in trades) == 100
    assert book.best_ask is None
    assert len(book) == 0
    assert book._ask_levels == {}
