"""Microstructure metrics."""

import pytest

from lob import OrderBook, Side, limit, market
from lob.metrics import (
    depth_imbalance,
    effective_spread,
    tape_summary,
    to_currency,
    vwap,
    weighted_mid,
)


@pytest.fixture
def book():
    return OrderBook()


def test_to_currency_converts_ticks():
    assert to_currency(10_050, tick_size=0.01) == pytest.approx(100.50)
    assert to_currency(None) is None


def test_weighted_mid_equals_mid_when_sizes_match(book):
    book.submit(limit(Side.BUY, price=100, quantity=10))
    book.submit(limit(Side.SELL, price=102, quantity=10))
    assert weighted_mid(book) == pytest.approx(101.0)


def test_weighted_mid_leans_toward_the_thin_side(book):
    """Heavy bid, thin ask -> fair value sits above the midpoint."""
    book.submit(limit(Side.BUY, price=100, quantity=90))
    book.submit(limit(Side.SELL, price=102, quantity=10))

    assert book.mid_price == 101.0
    assert weighted_mid(book) > 101.0


def test_weighted_mid_is_none_on_a_one_sided_book(book):
    book.submit(limit(Side.BUY, price=100, quantity=10))
    assert weighted_mid(book) is None


def test_depth_imbalance_bounds(book):
    book.submit(limit(Side.BUY, price=100, quantity=10))
    assert depth_imbalance(book) == pytest.approx(1.0), "bid only"

    book2 = OrderBook()
    book2.submit(limit(Side.SELL, price=100, quantity=10))
    assert depth_imbalance(book2) == pytest.approx(-1.0), "ask only"


def test_depth_imbalance_is_zero_when_balanced(book):
    book.submit(limit(Side.BUY, price=100, quantity=7))
    book.submit(limit(Side.SELL, price=101, quantity=7))
    assert depth_imbalance(book) == pytest.approx(0.0)


def test_depth_imbalance_is_none_on_empty_book(book):
    assert depth_imbalance(book) is None


def test_vwap_weights_by_quantity(book):
    book.submit(limit(Side.SELL, price=100, quantity=1))
    book.submit(limit(Side.SELL, price=110, quantity=9))
    book.submit(market(Side.BUY, quantity=10))

    # (100*1 + 110*9) / 10
    assert vwap(book.trades) == pytest.approx(109.0)


def test_vwap_of_empty_tape_is_none():
    assert vwap([]) is None


def test_effective_spread_is_positive_for_an_aggressive_buyer(book):
    book.submit(limit(Side.BUY, price=99, quantity=5))
    book.submit(limit(Side.SELL, price=101, quantity=5))
    mid_before = book.mid_price

    trades = book.submit(market(Side.BUY, quantity=5))

    assert effective_spread(trades[0], mid_before) == pytest.approx(1.0)


def test_effective_spread_is_positive_for_an_aggressive_seller(book):
    book.submit(limit(Side.BUY, price=99, quantity=5))
    book.submit(limit(Side.SELL, price=101, quantity=5))
    mid_before = book.mid_price

    trades = book.submit(market(Side.SELL, quantity=5))

    assert effective_spread(trades[0], mid_before) == pytest.approx(1.0)


def test_tape_summary_on_empty_tape():
    assert tape_summary([])["trades"] == 0


def test_tape_summary_counts_aggressor_volume(book):
    book.submit(limit(Side.SELL, price=101, quantity=5))
    book.submit(limit(Side.BUY, price=99, quantity=3))
    book.submit(market(Side.BUY, quantity=5))
    book.submit(market(Side.SELL, quantity=3))

    summary = tape_summary(book.trades)
    assert summary["trades"] == 2
    assert summary["volume"] == 8
    assert summary["buy_volume"] == 5
    assert summary["sell_volume"] == 3
    assert summary["high"] == 101
    assert summary["low"] == 99
