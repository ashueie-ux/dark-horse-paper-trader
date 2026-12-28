"""Commands the scheduled agents run. AGENTS.md says when each one is used.

  python3 -m darkhorse.run fetch                   data and corporate-action agents; lists what needs a decision
  python3 -m darkhorse.run mark-gap SYM DAY KIND   record a jump in a held stock as "demerger" or "real"
  python3 -m darkhorse.run close                   regime, signal, trader, risk and planner agents
  python3 -m darkhorse.run notices                 NSE announcements of the last ten sessions for the planned buys
  python3 -m darkhorse.run news SYM FLAG NOTE URL  record a news flag (clear, caution or avoid) on a planned buy
  python3 -m darkhorse.run report                  reporter agent: dashboard and evening email
  python3 -m darkhorse.run live [FILE]             price watch: today's live prices; FILE holds quotes from the NSE or Groww tools
  python3 -m darkhorse.run weekly                  weekly email
  python3 -m darkhorse.run verify                  rebuild the ledger from the first session and compare (auditor)
  python3 -m darkhorse.run review                  paper results, gate progress and incident counts
  python3 -m darkhorse.run incident KIND DETAIL    log a fault
  python3 -m darkhorse.run challenger ID CHANGE WHY | retire ID WHY | add-agent ID NAME DOES JOB KIND
"""
import copy, json, sys
from datetime import date

import numpy as np

from . import data as D, engine, report, review, risk, strategy as S
from .records import CONFIG, OUT, RESEARCH, STATE, audit, incident, log, next_session, now_ist, read, table, write
from .status import working

HELD_JUMP = "price jump in a held stock"


def books(cfg):
    return [b for b in cfg["books"] if not b.get("retired")]


def load_state(cfg):
    s = read(STATE / "ledger.json") or {"last": cfg["start_after"], "books": {}}
    for b in books(cfg):
        if b["id"] not in s["books"]:
            s["books"][b["id"]] = engine.new_book({**b, "start_after": s["last"]}, cfg["capital"], review.book_rules(b))
        old = s["books"][b["id"]]
        if (old["lag"], old["fee"]) != (b["lag"], b["fee"]) or set(old["sleeves"]) != {r.id for r in review.book_rules(b)}:
            raise SystemExit(f"Book {b['id']}: config differs from the ledger. Changed rules need a new book.")
    return s


def positions(state):
    """{symbol: first entry date} over every book."""
    out = {}
    for b in state["books"].values():
        for s in b["sleeves"].values():
            for sym, x in s["positions"].items():
                out[sym] = min(out.get(sym, "9999"), x["entry_date"])
    return out


def follow_renames(state):
    ren = D.read_renames()
    for b in state["books"].values() if len(ren) else ():
        for s in b["sleeves"].values():
            for part in ("positions", "sold"):
                s[part] = {D.renamed(k, state["last"], ren): v for k, v in s[part].items()}


def check_coverage(p):
    n = p.traded.sum(axis=1)
    usual = np.median(n[-22:-1])
    if n[-1] < 0.9 * usual:
        raise D.DataError(f"Only {n[-1]} stocks traded on {p.dates[-1].date()}, usually about {int(usual)}")


def questions(p, held):
    """Jumps no recorded action explains: (in stocks held at the time, all others)."""
    d = D.read_adjustments()
    known = set(zip(d.symbol[d.kind != "split"], d.date.astype(str)[d.kind != "split"]))
    ask, rest = [], []
    for s, day, f in D.find_gaps(p):
        if (s, day) not in known:
            (ask if s in held and day > held[s] else rest).append((s, day, f))
    return ask, rest


def universe(p):
    """Dated top 500. A stored list is always used again; a new half-year is ranked once and stored."""
    d = table("universe")
    saved, ren, fresh = {str(k): set(g.symbol) for k, g in d.groupby("effective")}, D.read_renames(), []

    def member(t):
        key = S.half_year(p.dates[t])
        if key not in saved:
            first = int(p.dates.searchsorted(D.pd.Timestamp(f"{key}-01")))
            if first < S.TURNOVER:
                return set()
            rank = S.rank_universe(p, first)
            saved[key] = {s for s, _ in rank}
            if first < len(p.dates):
                fresh.extend({"effective": key, "rank": i, "symbol": s, "median_value": round(v)} for i, (s, v) in enumerate(rank, 1))
        return saved[key] | {D.renamed(s, f"{key}-01", ren) for s in saved[key]}
    return member, fresh


def make_veto(b):
    """The news filter a challenger may switch on. None for the original rules."""
    if not b.get("overrides", {}).get("skip_flagged"):
        return None
    d = table("news")
    avoid = set(zip(d.symbol[d.flag == "avoid"], d["for"][d.flag == "avoid"]))

    return lambda sym, day: "Flagged by the news agent" if (sym, day) in avoid else None


# ---------------------------------------------------------------- evening

def fetch():
    cfg = read(CONFIG / "books.json")
    state, today = load_state(cfg), now_ist().date()
    with working("data", "Downloading NSE price files") as say:
        D.DAILY.mkdir(parents=True, exist_ok=True)
        D.refresh_reference()
        have = len(D.sessions())
        new = D.update(today, start=date.fromisoformat(cfg["history_from"]), workers=32)
        p = D.load()
        check_coverage(p)
        D.update_tri(date.fromisoformat(cfg["start_after"]), today)
        say.append(f"{p.traded[-1].sum():,} stocks priced for {p.dates[-1].date()}, {have + len(new):,} sessions of history")
        if str(p.dates[-1].date()) < str(today) and next_session(p.dates[-1].date()) <= str(today):
            say.append("Today's file is not out yet")
            incident("late price file", f"No NSE file for {today} at {now_ist():%H:%M}")
    with working("actions", "Checking splits, bonuses and jumps") as say:
        value = np.median(np.nan_to_num(p.raw_close * p.raw_volume)[-126:], axis=0)
        held = positions(state)
        errors = D.refresh_splits(sorted({p.syms[j] for j in np.argsort(-value)[:800]} | set(held)), p.dates[-30].date())
        newest = {a[:2]: a for d in p.dates[-6:] for a in D.nse_actions(d.date())}
        notes = D.reconcile(p, sorted(newest.values()))
        p = D.load()
        ask, rest = questions(p, held)
        D.mark_unexplained(rest)
        mine = [n for n in notes if any(f" {s} " in f" {n.replace(':', ' ')} " for s in held)]
        print("\n".join(mine))
        say.append(f"{len(D.read_adjustments()):,} price adjustments on file, {len(notes)} corrected from NSE's list, {len(ask)} questions on held stocks")
        if errors:
            incident("split check failed", f"{len(errors)} stocks: {errors[0]}")
        for s, d, f in ask:
            incident(HELD_JUMP, f"{s} {d} {f - 1:+.1%}")
            print(f"DECIDE: held stock {s} opened {f - 1:+.1%} on {d}. Find out why, then run mark-gap {s} {d} demerger|real")


def mark_gap(symbol, day, kind):
    f = [g for s, d, g in D.find_gaps(D.load()) if s == symbol and d == day]
    if not f or kind not in ("demerger", "real"):
        raise SystemExit("No unexplained jump for that stock and date, or the kind is not demerger/real")
    D.add_adjustments([(symbol, day, f[0] if kind == "demerger" else 1.0, kind, "checked by an agent")])


def market(p, cfg):
    member, fresh = universe(p)
    first = max(260, int(p.dates.searchsorted(D.pd.Timestamp(cfg["start_after"]))) - 25)
    return S.Market(p, member, first), fresh


def close():
    S.check_frozen()
    cfg, ctl, lim = read(CONFIG / "books.json"), read(CONFIG / "control.json"), read(CONFIG / "limits.json")
    p = D.load()
    check_coverage(p)
    state = load_state(cfg)
    follow_renames(state)
    ask, _ = questions(p, positions(state))
    if ask:
        raise D.DataError("Unexplained price jump in a holding: " + ", ".join(f"{s} on {d}" for s, d, _ in ask) + ". Run mark-gap first.")
    days = [str(d.date()) for d in p.dates]
    if state["last"] not in days:
        raise D.DataError(f"Prices do not reach back to the last processed session, {state['last']}")
    todo = [t for t, d in enumerate(days) if d > state["last"]]
    base = S.rules()
    with working("regime", "Measuring breadth and trend") as say:
        m, fresh = market(p, cfg)
        T = len(days) - 1
        gates = {r.id: m.state(r, T) for r in base}
        n = [sum(g == k for g in gates.values()) for k in (2, 1, 0)]
        say.append(f"Breadth {m.breadth[T]:.0%}. {n[0]} of 36 rules may buy, {n[1]} hold, {n[2]} sell out")
    with working("signals", "Searching the top 500 stocks") as say:
        rows = []
        for t in todo or [T]:
            b = m.signals[m.signals[:, 0] == t][:, 2].astype(int)
            g = [m.state(r, t) for r in base]
            rows.append({"date": days[t], "breadth": round(float(m.breadth[t]), 4), "gates_buy": g.count(2), "gates_hold": g.count(1), "gates_sell": g.count(0),
                         "strong_high": int((b & 1 > 0).sum()), "pullback": int((b & 4 > 0).sum()), "retest": int((b & 128 > 0).sum())})
        write(STATE / "signals.json", {"date": days[T], "gates": gates, "breadth": round(float(m.breadth[T]), 4), "setups": setups(m, base, T)})
        say.append(f"{rows[-1]['strong_high']} strong highs, {rows[-1]['pullback']} pullbacks, {rows[-1]['retest']} retests on {days[T]}")
    plan, alerts, out = read(STATE / "plan.json", {}), [], {"trades": [], "skips": [], "equity": []}
    live, missed = books(cfg), []
    R = {b["id"]: review.book_rules(b) for b in live}
    with working("trader", f"Booking fills for {len(todo)} session(s)") as say:
        for t in todo:
            day, late = days[t], int(plan.get("for") != days[t])
            for c in live:
                b = state["books"][c["id"]]
                before = b["equity"]
                if not ctl["halt_all"]:
                    a, k, notes = engine.step(b, R[c["id"]], m, t, halt=ctl["halt_buys"], veto=make_veto(c))
                    out["trades"] += [{**x, "late": late} for x in a]
                    out["skips"] += k
                    alerts += [f"{c['label']}: {x}" for x in dict.fromkeys(notes)]
                held = {s for z in b["sleeves"].values() for s in z["positions"]}
                out["equity"].append({"date": day, "book": c["id"], "equity": round(b["equity"], 2), "cash": round(b["cash"], 2), "holdings": len(held),
                                      "drawdown": round(1 - b["equity"] / b["peak"], 5), "nifty500": round(float(p.n500[t]), 2), "halt": int(ctl["halt_buys"]), "late": late})
                why = risk.must_halt(b, c["label"], b["equity"] / before - 1, lim, day)
                if why and not ctl["halt_buys"]:
                    ctl["halt_buys"], ctl["note"] = True, why
            state["last"] = day
            if late:
                missed.append(day)
                incident("missed session", day)
        if missed:
            alerts.append(f"Processed late: {', '.join(missed[:5])}{' and more' if len(missed) > 5 else ''}. Trades on late sessions are marked and are not a timely record.")
        k = [x["side"] for x in out["trades"]]
        say.append(f"{k.count('BUY')} buys and {k.count('SELL')} sales booked" if todo else "No new session to book")
    with working("risk", "Checking limits") as say:
        sec = report.sectors()
        warn = [w for c in live for w in risk.warnings(state["books"][c["id"]], c["label"], sec, lim)]
        if ctl["halt_buys"] or ctl["halt_all"]:
            alerts.append("Safety switch is on: " + (ctl["note"] or "set by hand"))
        say.append(f"{len(warn)} warnings. Buying is " + ("off" if ctl["halt_buys"] or ctl["halt_all"] else "on"))
    with working("planner", "Writing the next orders") as say:
        nxt = next_session(days[-1])
        orders = {c["id"]: {"sell": [], "buy": []} if ctl["halt_all"] else engine.plan(state["books"][c["id"]], R[c["id"]], m, halt=ctl["halt_buys"]) for c in live}
        d = orders[cfg["default"]]
        n = {k: len({o["symbol"] for o in d[k]}) for k in d}
        say.append(f"For {nxt}: buy {n['buy']} stocks, sell {n['sell']}, in the {next(c['label'] for c in live if c['id'] == cfg['default'])} book")
    # everything is computed; save it together
    for name, r in {**out, "market": rows if todo else [], "universe": fresh}.items():
        log(name, r)
    write(CONFIG / "control.json", ctl)
    write(STATE / "ledger.json", state)
    write(STATE / "plan.json", {"as_of": days[-1], "for": nxt, "books": orders})
    write(STATE / "alerts.json", {"date": days[-1], "alerts": list(dict.fromkeys(alerts)), "warnings": warn, "new": len(todo)})
    (STATE / "live.json").unlink(missing_ok=True)
    audit("close", "ok", D.DAILY / f"{days[-1]}.csv.gz", len(todo), len(out["trades"]), f"plan for {nxt}")
    names = sorted({o["symbol"] for v in orders.values() for o in v["buy"]})
    print("PLANNED BUYS: " + (", ".join(names) or "none"))


def setups(m, base, t):
    """Today's setups with how many rules would take each, for the dashboard."""
    out = {}
    for d, j, b, mom, roc, blend, vol, r21, stretch, ratio, align in m.signals[m.signals[:, 0] == t]:
        out[int(j)] = {"symbol": m.p.syms[int(j)], "setups": [S.SETUP[k] for k in S.SETUP if int(b) & k], "return_6m": round(mom, 3), "return_3m": round(roc, 3), "volume": round(ratio, 2), "rules": []}
    for r in base:
        if m.state(r, t) == 2:
            for j in m.picks(r, t)[:r.slots]:
                out[j]["rules"].append(r.id)
    return sorted((x for x in out.values() if x["setups"]), key=lambda x: (-len(x["rules"]), -x["return_6m"]))


def notices():
    """NSE announcements of the last ten sessions for every planned buy."""
    names = sorted({o["symbol"] for v in read(STATE / "plan.json")["books"].values() for o in v["buy"]})
    found = D.notices(names, D.sessions()[-10:])
    for s in names:
        print(f"== {s}")
        print("\n".join(f"{d}: {t}" for x, d, t in found if x == s) or "no announcements")


def news(symbol, flag, text, source):
    plan = read(STATE / "plan.json")
    if flag not in ("clear", "caution", "avoid") or symbol not in {o["symbol"] for v in plan["books"].values() for o in v["buy"]}:
        raise SystemExit("The flag must be clear, caution or avoid, and the stock must be a planned buy")
    log("news", [{"date": plan["as_of"], "for": plan["for"], "symbol": symbol, "flag": flag, "note": " ".join(text.split())[:200], "source": source[:300]}])


# ---------------------------------------------------------------- live prices

def yahoo(symbol):
    raw = D.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{D.urllib.parse.quote(symbol)}.NS?range=1d&interval=1d", tries=2)
    r = json.loads(raw)["chart"]["result"][0] if raw else None
    if not r or not r.get("timestamp"):
        return None
    day = D.pd.Timestamp(r["meta"]["regularMarketTime"], unit="s", tz="UTC").tz_convert("Asia/Kolkata")
    return {"open": r["indicators"]["quote"][0]["open"][0], "ltp": r["meta"]["regularMarketPrice"], "prev_close": r["meta"]["chartPreviousClose"], "source": "Yahoo"} if day.date() == now_ist().date() else None


def live(path=None):
    """Quotes the agent got from the NSE or Groww tools come first. Yahoo fills the holdings it did not ask for."""
    cfg, plan, state = read(CONFIG / "books.json"), read(STATE / "plan.json"), read(STATE / "ledger.json")
    px = {k: v for k, v in (json.loads(open(path).read()) if path else {}).items() if v.get("ltp")}
    want = {o["symbol"] for v in plan["books"].values() for o in v["buy"] + v["sell"]} | set(positions(state))

    def one(s):
        try:
            return s, yahoo(s)
        except (D.DataError, KeyError, IndexError, TypeError, ValueError):
            return s, None
    with D.ThreadPoolExecutor(8) as ex:
        px.update({s: q for s, q in ex.map(one, sorted(want - set(px))) if q and q["ltp"]})
    bad = sorted(s for s, q in px.items() if q.get("prev_close") and abs(q["ltp"] / q["prev_close"] - 1) > 0.21)
    for s in bad:
        del px[s]
    if want and len(px) < 0.6 * len(want):
        incident("live prices missing", f"{len(px)} of {len(want)} stocks")
    value = {}
    for bid, b in state["books"].items():
        held = [(sym, x) for s in b["sleeves"].values() for sym, x in s["positions"].items()]
        value[bid] = round(b["cash"] + sum(x["qty"] * (px[sym]["ltp"] if sym in px else x["last"]) for sym, x in held), 2)
    first = not (STATE / "live.json").exists()
    write(STATE / "live.json", {"time": now_ist().strftime("%Y-%m-%d %H:%M"), "prices": px, "value": value, "missing": sorted(want - set(px))})
    print(f"{len(px)} of {len(want)} prices. Missing or implausible: {', '.join(sorted(want - set(px))) or 'none'}")
    report.dashboard()
    if first and plan["for"] == str(now_ist().date()):
        report.morning_email(plan, px)


# ---------------------------------------------------------------- audit

def verify():
    """Rebuild every session from raw prices and the frozen rules, and compare with the saved ledger."""
    S.check_frozen()
    cfg, saved = read(CONFIG / "books.json"), read(STATE / "ledger.json")
    if not saved or saved["last"] == cfg["start_after"]:
        print("VERIFY: nothing to check yet, no session has been processed.")
        return
    p = D.load()
    m, _ = market(p, cfg)
    eq, tr, bad = table("equity"), table("trades"), []
    days = [str(d.date()) for d in p.dates]
    for c in cfg["books"]:
        old = saved["books"].get(c["id"])
        if not old:
            continue
        rules, e = review.book_rules(c), eq[eq.book == c["id"]].set_index("date")
        b, n = engine.new_book({**c, "start_after": old["start_after"]}, cfg["capital"], rules), 0
        for t, d in enumerate(days):
            if old["start_after"] < d <= saved["last"] and d in e.index:
                a, _, _ = engine.step(b, rules, m, t, halt=bool(e.halt[d]), veto=make_veto(c))
                n += len(a)
                if abs(b["equity"] - e.equity[d]) > 0.02:
                    bad.append(f"{c['id']} {d}: replay {b['equity']:.2f}, ledger {e.equity[d]:.2f}")
                    break
        hold = lambda x: {(r, s): z["qty"] for r, v in x["sleeves"].items() for s, z in v["positions"].items()}
        if hold(b) != hold(old):
            bad.append(f"{c['id']}: holdings differ")
        if n != (tr.book == c["id"]).sum():
            bad.append(f"{c['id']}: {n} trades in the replay, {(tr.book == c['id']).sum()} in the ledger")
    audit("verify", "different" if bad else "ok", D.DAILY / f"{days[-1]}.csv.gz", detail="; ".join(bad))
    if bad:
        incident("ledger mismatch", bad[0])
        print("VERIFY FAILED: " + "; ".join(bad))
        sys.exit(3)
    print(f"VERIFY OK: {eq.date.nunique()} sessions replayed. Values, holdings and trade counts match.")


COMMANDS = {"fetch": fetch, "close": close, "report": report.evening, "weekly": report.weekly, "verify": verify, "review": review.show, "live": live, "news": news, "notices": notices,
            "mark-gap": mark_gap, "incident": incident, "dashboard": report.dashboard,
            "challenger": lambda *a: review.add_challenger(*a, str(now_ist().date())), "retire": lambda *a: review.retire(*a, str(now_ist().date())),
            "add-agent": lambda *a: review.add_agent(*a, str(now_ist().date()))}


def main(args):
    if not args or args[0] not in COMMANDS:
        raise SystemExit(__doc__)
    try:
        COMMANDS[args[0]](*args[1:])
    except TypeError as e:
        if "argument" in str(e):
            raise SystemExit(f"{e}\n{__doc__}")
        raise
    except D.DataError as e:
        audit(args[0], "stopped", detail=e)
        incident(f"{args[0]} stopped", e)
        print(f"STOPPED, nothing was traded: {e}")
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
