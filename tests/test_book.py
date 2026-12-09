"""Matching engine behaviour."""

import pytest

from lob import OrderBook, Side, limit, market


@pytest.fixture
def book():
    return OrderBook()


# ----------------------------------------------------------------------
# empty book
# ----------------------------------------------------------------------
def test_empty_book_has_no_quotes(book):
    assert book.best_bid is None
    assert book.best_ask is None
    assert book.spread is None
    assert book.mid_price is None
    assert len(book) == 0


def test_market_order_into_empty_book_does_nothing(book):
    trades = book.submit(market(Side.BUY, quantity=10))
    assert trades == []
    assert len(book) == 0, "a market order must never rest"


# ----------------------------------------------------------------------
# resting and quoting
# ----------------------------------------------------------------------
def test_resting_limit_order_sets_the_quote(book):
    book.submit(limit(Side.BUY, price=100, quantity=5))
    assert book.best_bid == 100
    assert book.best_ask is None
    assert len(book) == 1


def test_two_sided_book_quotes_and_spread(book):
    book.submit(limit(Side.BUY, price=100, quantity=5))
    book.submit(limit(Side.SELL, price=103, quantity=5))
    assert (book.best_bid, book.best_ask) == (100, 103)
    assert book.spread == 3
    assert book.mid_price == 101.5


def test_non_crossing_orders_do_not_trade(book):
    book.submit(limit(Side.SELL, price=105, quantity=5))
    trades = book.submit(limit(Side.BUY, price=104, quantity=5))
    assert trades == []
    assert len(book) == 2


def test_best_price_wins_across_levels(book):
    book.submit(limit(Side.BUY, price=100, quantity=1))
    book.submit(limit(Side.BUY, price=102, quantity=1))
    book.submit(limit(Side.BUY, price=101, quantity=1))
    assert book.best_bid == 102, "highest bid has priority"

    book.submit(limit(Side.SELL, price=110, quantity=1))
    book.submit(limit(Side.SELL, price=108, quantity=1))
    assert book.best_ask == 108, "lowest ask has priority"


# ----------------------------------------------------------------------
# fills
# ----------------------------------------------------------------------
def test_exact_fill_clears_both_orders(book):
    book.submit(limit(Side.SELL, price=101, quantity=10))
    trades = book.submit(limit(Side.BUY, price=101, quantity=10))

    assert len(trades) == 1
    assert (trades[0].price, trades[0].quantity) == (101, 10)
    assert trades[0].aggressor is Side.BUY
    assert len(book) == 0
    assert book.best_ask is None


def test_small_taker_partially_fills_the_maker(book):
    book.submit(limit(Side.SELL, price=101, quantity=10))
    trades = book.submit(market(Side.BUY, quantity=4))

    assert trades[0].quantity == 4
    assert book.volume_at(Side.SELL, 101) == 6, "maker keeps its remaining size"
    assert book.best_ask == 101


def test_large_limit_taker_rests_its_remainder(book):
    book.submit(limit(Side.SELL, price=101, quantity=4))
    trades = book.submit(limit(Side.BUY, price=101, quantity=10))

    assert sum(t.quantity for t in trades) == 4
    assert book.best_ask is None, "ask side is consumed"
    assert book.best_bid == 101, "unfilled remainder becomes the bid"
    assert book.volume_at(Side.BUY, 101) == 6


def test_market_order_remainder_is_discarded_not_rested(book):
    book.submit(limit(Side.SELL, price=101, quantity=4))
    trades = book.submit(market(Side.BUY, quantity=10))

    assert sum(t.quantity for t in trades) == 4
    assert len(book) == 0, "market remainder must not rest"
    assert book.best_bid is None


def test_market_order_sweeps_levels_in_price_order(book):
    book.submit(limit(Side.SELL, price=101, quantity=5))
    book.submit(limit(Side.SELL, price=102, quantity=5))
    book.submit(limit(Side.SELL, price=103, quantity=5))

    trades = book.submit(market(Side.BUY, quantity=12))

    assert [(t.price, t.quantity) for t in trades] == [(101, 5), (102, 5), (103, 2)]
    assert book.best_ask == 103
    assert book.volume_at(Side.SELL, 103) == 3


def test_trade_prints_at_the_maker_price(book):
    """Price improvement goes to the order that crossed."""
    book.submit(limit(Side.SELL, price=101, quantity=5))
    trades = book.submit(limit(Side.BUY, price=105, quantity=5))

    assert trades[0].price == 101, "buyer willing to pay 105 still pays 101"


def test_limit_price_caps_how_far_a_taker_sweeps(book):
    book.submit(limit(Side.SELL, price=101, quantity=5))
    book.submit(limit(Side.SELL, price=104, quantity=5))

    trades = book.submit(limit(Side.BUY, price=102, quantity=10))

    assert sum(t.quantity for t in trades) == 5, "stops at its limit price"
    assert book.best_ask == 104
    assert book.best_bid == 102, "remainder rests at the limit"


# ----------------------------------------------------------------------
# time priority
# ----------------------------------------------------------------------
def test_time_priority_is_fifo_within_a_level(book):
    first = limit(Side.SELL, price=101, quantity=5, agent_id="early")
    second = limit(Side.SELL, price=101, quantity=5, agent_id="late")
    book.submit(first)
    book.submit(second)

    trades = book.submit(market(Side.BUY, quantity=5))

    assert trades[0].maker_order_id == first.order_id
    assert trades[0].maker_agent == "early"
    assert second.remaining == 5, "later order keeps its place in the queue"


def test_queue_position_is_not_improved_by_resubmitting_at_same_price(book):
    early = limit(Side.BUY, price=100, quantity=5, agent_id="early")
    late = limit(Side.BUY, price=100, quantity=5, agent_id="late")
    book.submit(early)
    book.submit(late)

    trades = book.submit(market(Side.SELL, quantity=10))
    assert [t.maker_agent for t in trades] == ["early", "late"]


# ----------------------------------------------------------------------
# cancellation
# ----------------------------------------------------------------------
def test_cancel_removes_resting_order(book):
    order = limit(Side.BUY, price=100, quantity=5)
    book.submit(order)

    assert book.cancel(order.order_id) is True
    assert book.best_bid is None
    assert len(book) == 0


def test_cancel_is_idempotent_and_reports_failure(book):
    order = limit(Side.BUY, price=100, quantity=5)
    book.submit(order)

    assert book.cancel(order.order_id) is True
    assert book.cancel(order.order_id) is False, "already cancelled"
    assert book.cancel(999_999) is False, "never existed"


def test_cancel_one_of_several_at_a_level_keeps_the_rest(book):
    a = limit(Side.BUY, price=100, quantity=5, agent_id="a")
    b = limit(Side.BUY, price=100, quantity=7, agent_id="b")
    book.submit(a)
    book.submit(b)

    book.cancel(a.order_id)

    assert book.best_bid == 100
    assert book.volume_at(Side.BUY, 100) == 7
    trades = book.submit(market(Side.SELL, quantity=7))
    assert trades[0].maker_agent == "b"


def test_cancelled_price_level_is_not_revived_by_stale_heap_entry(book):
    """Regression guard for lazy heap deletion."""
    top = limit(Side.BUY, price=105, quantity=5)
    book.submit(top)
    book.submit(limit(Side.BUY, price=100, quantity=5))

    book.cancel(top.order_id)

    assert book.best_bid == 100, "stale 105 entry must be discarded"
    trades = book.submit(market(Side.SELL, quantity=5))
    assert trades[0].price == 100


def test_fully_filled_order_cannot_be_cancelled(book):
    maker = limit(Side.SELL, price=101, quantity=5)
    book.submit(maker)
    book.submit(market(Side.BUY, quantity=5))

    assert book.cancel(maker.order_id) is False


# ----------------------------------------------------------------------
# depth
# ----------------------------------------------------------------------
def test_depth_is_ordered_best_first(book):
    for price in (99, 100, 101):
        book.submit(limit(Side.BUY, price=price, quantity=price - 90))
    for price in (105, 104, 103):
        book.submit(limit(Side.SELL, price=price, quantity=1))

    assert book.depth(Side.BUY, levels=2) == [(101, 11), (100, 10)]
    assert book.depth(Side.SELL, levels=2) == [(103, 1), (104, 1)]


def test_depth_aggregates_quantity_at_a_level(book):
    book.submit(limit(Side.BUY, price=100, quantity=3))
    book.submit(limit(Side.BUY, price=100, quantity=4))
    assert book.depth(Side.BUY) == [(100, 7)]


# ----------------------------------------------------------------------
# validation
# ----------------------------------------------------------------------
@pytest.mark.parametrize("quantity", [0, -5])
def test_non_positive_quantity_is_rejected(quantity):
    with pytest.raises(ValueError):
        limit(Side.BUY, price=100, quantity=quantity)


@pytest.mark.parametrize("price", [0, -100])
def test_non_positive_price_is_rejected(price):
    with pytest.raises(ValueError):
        limit(Side.BUY, price=price, quantity=5)


def test_float_price_is_rejected():
    """Prices are ticks. Accepting floats would reintroduce comparison bugs."""
    with pytest.raises(TypeError):
        limit(Side.BUY, price=100.5, quantity=5)


def test_resubmitting_a_live_order_is_rejected(book):
    order = limit(Side.BUY, price=100, quantity=5)
    book.submit(order)
    with pytest.raises(ValueError):
        book.submit(order)


# ----------------------------------------------------------------------
# tape
# ----------------------------------------------------------------------
def test_book_records_the_tape_and_last_price(book):
    book.submit(limit(Side.SELL, price=101, quantity=5))
    book.submit(limit(Side.SELL, price=102, quantity=5))
    book.submit(market(Side.BUY, quantity=8))

    assert len(book.trades) == 2
    assert book.last_trade_price == 102
    assert [t.sequence for t in book.trades] == [1, 2]
