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

## Roadmap

- [ ] Matching engine — price-time priority, limit/market orders, cancellation
- [ ] Microstructure metrics — spread, microprice, depth imbalance, VWAP
- [ ] Agent-based simulation — market makers, noise traders, momentum traders
- [ ] Emergent phenomena — fat-tailed returns, volatility clustering, impact curves
- [ ] O(1) cancellation via intrusive linked-list order nodes
- [ ] Iceberg and stop orders; call-auction open

## Getting started

```bash
pip install -e ".[dev]"
pytest
```

Requires Python 3.11+.
