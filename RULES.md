# Paper-trading rules

**Frozen on 28 December 2026, before the first session on 29 December 2026.** No real orders are placed. The system has no broker order code.

The rules are the owner's "Dark Horse Independent 36" backtest. `config/rules.csv` is the unchanged `frozen36.csv`, and every run checks its fingerprint before it trades.

## Books

Each book starts with ₹10,00,000 of virtual money, split over the 36 rules by their backtest weights. The rules never share cash and are never rebalanced.

| Book | Fill | Cost per side |
|---|---|---|
| **Tested** (default) | Second opening after the signal | 0.40% |
| **Next open** | First opening after the signal | 0.20% |

The backtest chose its rules under the Tested conditions, so that is the fair comparison.

## Which stocks

Top 500 by median daily traded value over the 126 sessions before each January and July. The dated lists are in `state/universe.csv`.

## The three setups

- **Strong high:** touches its 250-day high, gains over 3% on above-average volume, with short averages lined up.
- **Pullback:** in an uptrend, dips to its 20-day average and closes back above it, near its high.
- **Retest:** broke out strongly in the last 30 sessions, came back to the breakout level and held it.

Each rule adds its own screen and ranking and holds up to 2, 3 or 8 stocks.

All 1,226 buys the backtest made from signals since June 2024 were already above their 200-day average, so the owner's "above the 200-day average" rule is met without an extra filter.

## Market gate

A rule buys only when enough of the top 500 are above their 200-day average (10% to 60%, by rule) and its index is above one of two averages. If the index is below both, the rule sells everything.

## Selling

At a close below the rule's exit average (50, 100 or 200 days), at a fall of 15% to 30% from the highest close, or when the market gate closes. There is no profit target.

## Fills

NSE's official opening price, whole shares, sales before buys. A stock locked at one price all day is not filled: its sale waits and its buy is dropped. Splits and bonuses are applied from NSE's own list. Dividends, interest on cash and tax are left out.

## Limits added for paper trading

| Limit | Action |
|---|---|
| A book falls 17.6% from its peak, 1.5 times the backtest's worst | Buying stops, the owner decides |
| A book moves more than 12% in one day | Buying stops until someone checks the data |
| Down 10%, one stock above 15%, one sector above 30% | Warning |

**Off switch:** set `halt_buys` or `halt_all` to `true` in `config/control.json`.

## Paper gate

63 sessions, 30 closed trades, and a 63-session return between -4.3% and +26.7% with no fall beyond 10.7%. Those are the 5% to 95% limits of the backtest's own 63-session stretches. Until then no rule may be changed.

This is a research tool, not investment advice.
