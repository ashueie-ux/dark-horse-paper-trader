# Dark Horse paper trader

A cloud paper-trading test of 36 momentum rules on NSE stocks, run by a team of agents. **No real orders are placed, and the strategy is not proven.**

- **[Dashboard](https://ashueie-ux.github.io/dark-horse-paper-trader/)**
- [Trading rules](RULES.md)
- [Backtest audit](research/backtest-audit.md) and [parity check](research/parity.md)

| When (IST) | Job | Agents |
|---|---|---|
| Weekdays 09:41, 12:19, 14:37 | [Price watch](agents/watch.md) | Price watch |
| Weekdays 19:23 | [Evening run](agents/evening.md) | Data, Corporate actions, Market regime, Signal, Paper trader, Risk, Planner, News, Reporter |
| Saturday 11:07 | [Audit and weekly report](agents/audit.md) | Auditor |
| Sunday 11:21 | [Improvement review](agents/improve.md) | Improver |

The layout follows the common trading-desk pattern: analysts, trader, risk manager and portfolio planner, with an auditor outside the desk. Plain Python makes every trading decision. The language-model agents read news and prices, audit and repair. They cannot change an order.

**Data:** NSE's official daily files for signals and fills. Live prices come from the NSE tools, then Groww, then Yahoo.

Run the tests with `python3 -m pytest -q`. This is a research tool, not investment advice.
