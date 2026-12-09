# Limit Order Book

A limit order book matching engine with price-time priority, written from
scratch in Python with no dependencies — plus the microstructure metrics that
make its output mean something.

This is the mechanism that sets prices in essentially every modern equity,
futures and crypto market. Not a model of it: the actual matching rules, the
actual priority queue, the actual tape.

## Why

Market microstructure is the part of economics where the theory is inseparable
from the data structure. "Where does the bid-ask spread come from?" and "what
is the time complexity of finding the best quote?" are the same question asked
in two languages. Building the engine is the only way to see that.

## Quick start

```bash
pip install -e ".[dev]"
pytest
python examples/ladder_demo.py
```

Requires Python 3.11+. The engine itself imports nothing outside the standard
library.

```python
from lob import OrderBook, Side, limit, market

book = OrderBook()
book.submit(limit(Side.SELL, price=10_102, quantity=300))
book.submit(limit(Side.BUY,  price=10_101, quantity=400))

book.best_bid, book.best_ask, book.spread   # (10101, 10102, 1)

trades = book.submit(market(Side.BUY, quantity=100))
trades[0].price      # 10102 — crossed the spread to get filled now
```

## Design

### Prices are integers

Prices are **ticks**, never floats. Real exchanges quote on a discrete price
grid, so integers are the honest model rather than an approximation of one —
and `0.1 + 0.2 != 0.3` in binary floating point, which in a matching loop
means fills that should never have happened. Conversion to currency happens
only at the display boundary.

### Two indexes per side

| Structure | Purpose |
|---|---|
| `dict[price -> deque[Order]]` | orders resting at each level, in arrival order |
| binary heap of live prices | O(1) read of the best quote, O(log n) upkeep |

A `deque` gives O(1) access to the front of the queue (the order with time
priority) and O(1) append at the back (the newest arrival). The heap is a
min-heap for asks and a max-heap for bids (prices negated).

Why not one sorted list of prices? Because the hot operation is not "iterate
prices in order", it is "give me the extreme price, cheaply, and let me add
and remove levels". That is a priority queue. A sorted list pays O(n) per
insertion from shifting elements.

### Lazy heap deletion

When a price level empties it is removed from the dict, but its heap entry is
left behind and discarded the next time the best price is read. Eagerly
removing an arbitrary element from a binary heap is O(n); deferring makes it
amortized O(log n), and correctness is unaffected because the dict — not the
heap — is the authority on what is live.

### Complexity

| Operation | Cost |
|---|---|
| `submit` (resting, no match) | O(log n) in live price levels |
| `submit` (per fill) | O(1) per maker order consumed |
| `best_bid` / `best_ask` | O(1) amortized |
| `cancel` | O(k) within its own price level |

`cancel` is the honest wart. A production engine hangs an intrusive doubly
linked node off each order so cancellation is O(1) — which matters, because
real markets cancel the large majority of orders they send. That is on the
roadmap as a deliberate next step, not an oversight.

## The rules the engine enforces

**Price priority, then time priority.** The best price trades first; ties are
broken by who arrived first. This is what makes posting a quote a real
commitment: you cannot jump the queue at your own price without improving it.

**Trades print at the maker's price.** Send a buy limit at 105 into an ask
resting at 101 and you pay 101. Price improvement accrues to the order that
crossed; the resting order gets exactly the price it advertised. Reversing
this is the classic matching-engine bug — it quietly invents revenue that
does not exist.

**Market orders never rest.** A market order has no price to rest at, so any
unfilled remainder is discarded rather than parked on the book.

**The book is never crossed.** A bid at or above the best ask is a trade
waiting to happen, so it happens immediately. This is asserted directly
against randomised order flow in the test suite.

## Metrics

`lob.metrics` computes what microstructure theory actually talks about:

- **spread** — the round-trip cost of immediacy; the market's price for liquidity
- **microprice** — size-weighted midpoint. With 900 bid and 300 offered, the next
  print is likelier at the ask, so fair value sits above the midpoint. Weighting
  each quote by the *opposite* side's size captures that.
- **depth imbalance** — in `[-1, +1]`; one of the most robust short-horizon
  predictors of price moves in equity microstructure. Buying pressure is
  visible in the book before it is visible in the price.
- **effective spread** — what the aggressor paid away from the midpoint, which
  is also the maker's compensation for standing ready to trade.
- **VWAP** and tape summaries.

## What the demo shows

`examples/ladder_demo.py` walks through a populated book and then sends a
1,500-unit market order into 4 levels of visible depth:

```
      50 @ $101.02
     500 @ $101.03
     800 @ $101.04
     150 @ $101.05

average price paid  $101.037
best price available $101.02
slippage            1.70 ticks
price moved         +1.5 ticks
```

That is **market impact**, falling out of the mechanism rather than being
assumed: liquidity is finite, so a large order pays progressively worse prices
as it consumes depth. Which is precisely why execution algorithms slice large
orders over time.

## Tests

```bash
pytest
```

203 tests. Beyond the unit cases, `tests/test_invariants.py` runs randomised
order flows and asserts the properties a real exchange must never violate:

- the book is never crossed
- every unit filled is filled exactly twice — once as taker, once as maker
- no fully filled order is still resting
- the id index and the price-level index never disagree
- no empty price levels are left behind
- no trade prints outside the taker's limit price

## Roadmap

- [x] Matching engine — price-time priority, limit/market orders, cancellation
- [x] Microstructure metrics — spread, microprice, depth imbalance, VWAP
- [ ] Agent-based simulation — market makers, noise traders, momentum traders
- [ ] Emergent phenomena — fat-tailed returns, volatility clustering, impact curves
- [ ] O(1) cancellation via intrusive linked-list order nodes
- [ ] Iceberg and stop orders; call-auction open

## Project layout

```
lob/
  order.py      Side, Order, limit(), market()
  trade.py      Trade — one execution record
  book.py       OrderBook — the matching engine
  metrics.py    spread, microprice, imbalance, VWAP
tests/
  test_book.py        matching behaviour
  test_invariants.py  randomised order flow properties
  test_metrics.py     microstructure metrics
examples/
  ladder_demo.py      guided tour + market impact
```
