# Does this system repeat the backtest?

28 December 2026. Fresh NSE price files, the backtest's own holdings on 31 December 2024 as the start, then every session to 24 December 2026.

| Check | Result |
|---|---|
| Backtest buys whose stock this system also selects, for the same rule on the same day | 926 of 965 (96%) |
| Buys identical in rule, stock and date | 805 of 965 |
| Daily returns, correlation | 0.978 |
| Growth over the two years | +22.6% here, +19.6% in the backtest |

Most of the 39 misses are stocks near the edge of the top 500 (22). The rest are market gates that were close to switching (7), candidates ranked lower here (5) and price adjustments around company actions (5). One different buy changes what a rule can hold for weeks, so identical trades are fewer than identical selections.
The gap in growth is therefore path noise, not evidence that this version is better.
