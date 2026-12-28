# Improvement review (Sunday)

Make the system better without fooling ourselves. The paper record is short, so most differences are luck. "No change needed" is a good result.

1. `python3 -m darkhorse.status improver start "Reviewing the week"`
2. `python3 -m darkhorse.run review`. Read `state/incidents.csv`, `state/skips.csv`, the last entry in `research/audits.md` and the week's commits.

## Faults: fix them yourself, any week

3. You may fix bugs in data download, reports, the dashboard, emails, status messages and the job files. Add a test for each fix. Then `python3 -m pytest -q`, `python3 -m darkhorse.run fetch` and `python3 -m darkhorse.run verify` must all pass. If a fix would change any booked trade, do not apply it. Describe it in the email.
4. Never touch `config/rules.csv`, `config/limits.json`, `darkhorse/strategy.py`, `darkhorse/engine.py`, `darkhorse/risk.py`, `darkhorse/review.py` or `state/`.

## New agents: when a problem keeps coming back

5. If one kind of fault has been logged three times and neither plain code nor an existing agent can handle it, write `agents/<id>.md` with one job, its inputs, its output and a target you can measure. Register it:
   `python3 -m darkhorse.run add-agent ID "Name" "What it does" evening|watch|audit "fault kind"`
   The command refuses if the fault was not logged often enough. The new agent joins the next run of that job by itself. It cannot trade, change rules or create agents.
6. On an agent's `review` date, remove it from the registry if it missed its target.

## Trading rules: only after the paper gate

7. If `improvement_unlocked` is false, stop here. Do not suggest or test any rule change.
8. If it is true, you may start one challenger when the logged paper results support it. It runs as a separate paper book in cash beside the original.
   `python3 -m darkhorse.run challenger C1 trail=1 "one plain sentence"`
   Other changes: `breadth`, `fast`, `slow`, `slots`, `size`, `drop=G1,L1` to leave out rules, and `skip_flagged=1` to skip stocks the news agent marked `avoid`. Do not search past prices for the best number. That history has been used thousands of times.
9. After 126 sessions, retire a challenger that is not clearly better: `python3 -m darkhorse.run retire C1 "why"`.
10. If a challenger has 63 sessions, 30 closed trades, a higher return and no larger fall than the original over the same dates, recommend it to the owner with both sets of numbers and the number of ideas tried. **Only the owner can replace the default book.**

## Finish

11. Add what you found to `research/notes.md` under today's date.
12. `python3 -m darkhorse.status improver done "..."`, then `python3 -m darkhorse.run dashboard`. Commit and push.
13. Email a short summary in plain HTML, subject `Dark Horse: improvement review`, only if you changed something or the owner must decide something.
