# Price watch (three times each trading day)

1. Is NSE open today? Check `config/holidays.json`, or Groww `resolve_market_time_and_calendar`. If it is closed, stop: nothing to show, commit or send.
2. `python3 -m darkhorse.status watch start "Reading live prices"`
3. Read `state/plan.json` and get live quotes for the stocks with orders today, at most 20, largest first.
   - **NSE first:** `cm_get_stock_quote`, one call per symbol. Use a quote only if its time is today.
   - **Groww if NSE fails or is stale:** `get_ltp` (`segment` CASH, `query_type` Stocks). Use only results whose key starts with `NSE-` and whose `symbol` matches exactly.
   - If both fail, log `python3 -m darkhorse.run incident "live quote tools unreachable" "..."` and carry on. The next command covers the rest from Yahoo.
4. Save them as `out/live.json`: `{"SYMBOL": {"open": 0, "ltp": 0, "prev_close": 0, "source": "NSE"}}`. Leave out what you could not get.
5. `python3 -m darkhorse.run live out/live.json` (without the file name if you have no quotes)
6. `python3 -m darkhorse.status watch done "..."`, for example "14 of 15 prices, 6 orders opened within 1% of the last close". Then run `python3 -m darkhorse.run dashboard`.
7. Commit and push. Then send the email if one is ready. Only the first run of the day writes one.

This run books no trades. The evening run does that at the official opening price.
