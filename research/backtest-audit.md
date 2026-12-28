# Audit of the supplied backtest

28 December 2026. Written by the session that built this system, so a separate audit is still worth having.

**Verdict: not proven.** The arithmetic holds up. The evidence that it will work in future does not go beyond the history it was built on.

| Severity | Finding | Evidence |
|---|---|---|
| High | No untouched test period. Rules, weights and later changes were all chosen on 2015 to 2026 prices | The backtest README says so itself. Its "fresh" draws use new random settings on the same prices |
| High | Recent years are far below the average: +3.4% in 2025 and +15.7% in 2026, against 31.6% a year overall | `results/daily.csv` |
| High | Started in cash on 1 January 2025, the same rules made about 14% in two years. The Nifty 500 made about 6% without dividends | This system, NSE prices |
| Medium | One more day of delay breaks it: with fills at the third opening only 61 of 83 windows passed | `results/execution.csv` |
| Medium | Rules overlap. One stock reached 24% of the portfolio | README |
| Medium | Tax on short-term gains and market impact are left out | README |
| Unknown | Whether delisted stocks are fully covered. The price archive was not supplied | README says delistings may bias it |
| Pass | Signal timing. No later prices are used when a signal is worked out | Code read, and `test_signals_never_use_later_prices` |
| Pass | The results can be repeated with independent prices | [Parity check](parity.md) |
