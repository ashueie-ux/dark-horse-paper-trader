# Audits

## 2027-01-02

**Verdict: PASS. No errors found in the first four sessions (29 December 2026 to 1 January 2027). Two items could not be fully checked.**

| Step | Result | Evidence |
|---|---|---|
| Unit tests | PASS | 14 of 14 passed. |
| Ledger replay | PASS | Prices downloaded again in a fresh container. `verify` replayed 4 sessions: values, holdings and trade counts match in both books. |
| Bookkeeping, separate script | PASS | All 72 trades: price equals the NSE opening price, value and fee (0.40% and 0.20%) are right, and no fill was on a stock locked at one price. Cash, equity and holdings rebuilt from the trade list match on all 8 book days. |
| Fill timing | PASS | 71 of 72 trades filled at the right opening (second for Tested, first for Next open). The other, D1's sale of SHREEJISPG, was one session later because the stock was locked at 685.95 on 31 December. It is in `state/skips.csv`. |
| Rules unchanged | PASS | `rules.csv`, `limits.json`, `books.json`, `engine.py` and `strategy.py` have one commit, the original build `eb4baf8`. The rules fingerprint matches. Both buying switches are off. |
| Five random trades against the NSE Bhavcopy tool | PASS | COFORGE 29 Dec 2222.00, SHREEJISPG 29 Dec 779.45 (two trades), POLYMED 29 Dec 1980.20, DIACABS 30 Dec 396.70. All equal the tool's opening price. Also checked: SHREEJISPG sale 1 Jan 651.70. |
| January 2027 stock list | PASS | Top 500 ranked again by a separate script over the 126 sessions to 31 December, after symbol changes. No differences. |
| Repeated failures | PASS | No `state/incidents.csv` exists. No trade or session is marked late. All five evening runs are recorded as ok. |
| 2027 holidays | PASS | `config/holidays.json` matches NSE circular 173/2026 (NSE/CMTR/78111): 10 weekday holidays, with Muhurat trading on 29 October. |
| Signals worked out independently | UNKNOWN | The replay uses the same signal code as the live run, so it cannot show a mistake in that code itself. |
| Extra weekend or holiday sessions | UNKNOWN | A web search found no announcement beyond 29 October, which is already listed. NSE's full circular list was not read. |

Nothing in code, rules, configuration or the ledger was edited.
