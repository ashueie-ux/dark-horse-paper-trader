"""Dashboard page and emails. All text from data files is escaped before it reaches HTML."""
import json
from html import escape

import pandas as pd

from . import data as D, review, risk
from .records import CONFIG, DOCS, OUT, RESEARCH, ROOT, STATE, now_ist, read, table
from .status import working
from .strategy import EXIT_EMA, INDEX, SETUP, rules

URL = "https://ashueie-ux.github.io/dark-horse-paper-trader/"


def sectors():
    d = pd.read_csv(D.SECTORS, keep_default_na=False)
    return dict(zip(d.symbol, d.sector))


def rows(d):
    return json.loads(d.to_json(orient="records"))


def merged(orders, value="qty"):
    """One line per stock, adding up the rules that want it."""
    out = {}
    for o in orders:
        x = out.setdefault(o["symbol"], {**o, "qty": 0, "rules": []})
        x["qty"] += o["qty"]
        x["rules"].append(o["rule"])
    return sorted(out.values(), key=lambda x: -x["qty"] * x["close"])


def holdings(b, sec):
    out = {}
    for rid, s in b["sleeves"].items():
        for sym, x in s["positions"].items():
            h = out.setdefault(sym, {"symbol": sym, "sector": sec.get(sym) or "Unmapped", "qty": 0, "paid": 0, "last": round(x["last"], 2), "since": x["entry_date"], "rules": []})
            h["qty"] += x["qty"]
            h["paid"] += x["paid"]
            h["since"] = min(h["since"], x["entry_date"])
            h["rules"].append(rid)
    for h in out.values():
        h["value"] = round(h["qty"] * h["last"])
        h["gain"] = round(h["qty"] * h["last"] / h.pop("paid") - 1, 4)
    return sorted(out.values(), key=lambda h: -h["value"])


def gather():
    cfg, lim, sec = read(CONFIG / "books.json"), read(CONFIG / "limits.json"), sectors()
    led, eq, res = read(STATE / "ledger.json", {"last": cfg["start_after"], "books": {}}), table("equity"), {r["id"]: r for r in review.results()}
    dates = sorted(eq.date.unique())
    ix = pd.read_csv(D.INDEX).set_index("date").nifty500 if D.INDEX.exists() else pd.Series(dtype=float)
    tri = pd.read_csv(D.TRI).set_index("date").tri if D.TRI.exists() else pd.Series(dtype=float)
    base = cfg["start_after"]
    full = base in tri.index and all(d in tri.index for d in dates)
    src = tri if full else ix
    bench = {"label": "Nifty 500 with dividends" if full else "Nifty 500", "curve": [round(float(src[d] / src[base]) * 100, 3) if d in src.index and base in src.index else None for d in dates]}
    books = []
    for c in cfg["books"]:
        b = led["books"].get(c["id"])
        mine = eq[eq.book == c["id"]].set_index("date").equity
        st, se = risk.exposure(b, sec) if b else ({}, {})
        books.append({**{k: c.get(k) for k in ("id", "label", "role", "why", "created", "retired")}, **res[c["id"]], "capital": cfg["capital"], "equity": b["equity"] if b else cfg["capital"],
                      "cash": b["cash"] if b else cfg["capital"], "fall_now": 1 - b["equity"] / b["peak"] if b else 0, "holdings": holdings(b, sec) if b else [], "sectors": se,
                      "sleeves": {k: {"nav": round(s["nav"], 2), "held": list(s["positions"])} for k, s in b["sleeves"].items()} if b else {},
                      "curve": [round(float(mine[d]) / cfg["capital"] * 100, 3) if d in mine.index else None for d in dates]})
    sig, plan = read(STATE / "signals.json", {"gates": {}, "setups": [], "breadth": None}), read(STATE / "plan.json", {"for": None, "books": {}})
    flags = {r["symbol"]: r for r in rows(table("news")) if r["for"] == plan["for"]}
    d = plan["books"].get(cfg["default"], {"buy": [], "sell": []})
    orders = [{"side": side, **{k: o.get(k) for k in ("symbol", "qty", "close", "reason", "rules")}, "news": flags.get(o["symbol"]) if side == "Buy" else None} for side, key in (("Sell", "sell"), ("Buy", "buy")) for o in merged(d[key])]
    tr = table("trades")
    log, al = RESEARCH / "log.csv", read(STATE / "alerts.json", {"alerts": [], "warnings": []})
    return {"as_of": led["last"], "start": base, "built": now_ist().strftime("%Y-%m-%d %H:%M"), "default": cfg["default"], "dates": dates, "bench": bench, "books": books,
            "plan_for": plan["for"], "orders": orders, "market": {**sig, "history": rows(table("market").tail(120))}, "alerts": al["alerts"], "warnings": al["warnings"],
            "rules": [{"id": r.id, "setup": SETUP[r.entry], "index": INDEX[r.index], "breadth": r.breadth, "slots": r.slots, "trail": r.trail, "exit": EXIT_EMA[r.exit], "weight": r.weight} for r in rules()],
            "trades": rows(tr[tr.book == cfg["default"]].iloc[::-1].head(150).drop(columns=["book", "value", "fee", "signal"])),
            "live": read(STATE / "live.json"), "agents": read(ROOT / "agents" / "registry.json"), "schedule": read(CONFIG / "schedule.json"), "holidays": read(CONFIG / "holidays.json")["holidays"],
            "status": read(DOCS / "agents.json", {"updated": "", "agents": {}, "log": []}), "backtest": read(RESEARCH / "backtest.json"),
            "incidents": table("incidents").kind.value_counts().to_dict(), "need": lim["new_agents"]["incidents"], "unlocked": next(r["passed"] for r in res.values() if r["id"] == cfg["default"]),
            "gate": lim["paper_gate"], "research": rows(pd.read_csv(log).iloc[::-1].head(40)) if log.exists() else []}


def dashboard():
    blob = json.dumps(gather(), ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    DOCS.mkdir(exist_ok=True)
    (DOCS / "index.html").write_text((ROOT / "darkhorse" / "dashboard.html").read_text().replace("/*DATA*/null", blob))
    (DOCS / ".nojekyll").write_text("")


# ---------------------------------------------------------------- email

TD = 'style="padding:6px 12px 6px 0;border-bottom:1px solid #e5e5e5;text-align:left"'


def rupees(x):
    """Indian digit grouping: 12,34,567."""
    n = f"{abs(round(x))}"
    head, tail = n[:-3], n[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    return ("-" if x < 0 else "") + "₹" + (head + "," if head else "") + tail


def pct(x, sign=True):
    return "" if x is None or pd.isna(x) else f"{x:+.1%}" if sign else f"{x:.1%}"


def grid(head, body):
    tr = lambda r, t: "<tr>" + "".join(f"<{t} {TD}>{escape(str(x))}</{t}>" for x in r) + "</tr>"
    return f'<table style="border-collapse:collapse;font-size:14px">{tr(head, "th")}{"".join(tr(r, "td") for r in body)}</table>'


def h(text):
    return f'<h3 style="margin:22px 0 6px">{escape(text)}</h3>'


def lst(items):
    return "<ul>" + "".join(f"<li>{escape(x)}</li>" for x in items) + "</ul>"


def save_email(subject, parts):
    OUT.mkdir(exist_ok=True)
    foot = f'<p><a href="{URL}">Open the dashboard</a></p><p style="color:#666;font-size:12px">Paper trading only. No real orders are placed. Not investment advice.</p>'
    (OUT / "email.json").write_text(json.dumps({"subject": subject, "html": f'<div style="font-family:Arial,sans-serif;color:#191919;max-width:680px">{"".join(parts)}{foot}</div>'}, ensure_ascii=False))
    print(f"EMAIL READY: out/email.json | {subject}")


def score(d):
    b = d["bench"]["curve"]
    return grid(["Book", "Value", "Return", "Worst fall", "Stocks", "Cash"], [[p["label"], rupees(p["equity"]), pct(p["return"]), pct(p["worst_fall"], False), len(p["holdings"]), rupees(p["cash"])] for p in d["books"] if not p["retired"]]) \
        + (f"<p>{escape(d['bench']['label'])} since the start: {pct(b[-1] / 100 - 1)}</p>" if b and b[-1] else "")


def orders_table(orders):
    return grid(["", "Stock", "Shares", "Last close", "Rules", "Note"], [[o["side"], o["symbol"], o["qty"], o["close"] and round(o["close"], 2), len(o["rules"]),
                o["reason"] or (f"{o['news']['flag']}: {o['news']['note']}" if o["news"] else "")] for o in orders])


def evening():
    with working("reporter", "Updating the dashboard and email") as say:
        d = gather()
        new = read(STATE / "alerts.json", {}).get("new", 0)
        t = [x for x in d["trades"] if x["date"] == d["as_of"]] if new else []
        if t or d["orders"] or d["alerts"]:
            sells, buys = (sum(o["side"] == s for o in d["orders"]) for s in ("Sell", "Buy"))
            parts = [h("Needs attention"), lst(d["alerts"])] if d["alerts"] else []
            parts += [h(f"Paper orders for the opening on {d['plan_for']}"), orders_table(d["orders"])] if d["orders"] else []
            if t:
                parts += [h(f"Filled at the opening on {d['as_of']}"), grid(["", "Stock", "Shares", "Price", "Result", "Why", "Rule"], [[x["side"], x["symbol"], x["qty"], x["price"], pct(x["pnl_pct"]), x["reason"] or "", x["rule"]] for x in t])]
            m = d["market"]
            parts += [h("Where things stand"), score(d), f"<p>Market breadth {pct(m['breadth'], False)}. {sum(g == 2 for g in m['gates'].values())} of 36 rules may buy.</p>"]
            parts += [h("Close to a limit"), lst(d["warnings"])] if d["warnings"] else []
            save_email(f"Dark Horse {d['as_of']}: {buys} to buy, {sells} to sell on {d['plan_for']}" + (" | needs attention" if d["alerts"] else ""), parts)
            say.append(f"Dashboard updated, email ready: {buys} buys, {sells} sales")
        else:
            print("Quiet day: no trades, orders or alerts. No email.")
            say.append("Dashboard updated. Quiet day, no email")
    dashboard()  # after the stage closes, so the page carries the finished run


def morning_email(plan, px):
    d = gather()
    if not d["orders"]:
        print("No orders today. No email.")
        return
    body = []
    for o in d["orders"]:
        q = px.get(o["symbol"])
        body.append([o["side"], o["symbol"], o["qty"], q["open"] if q else "not available", q["ltp"] if q else "", pct(q["open"] / o["close"] - 1) if q and q.get("open") else "", q.get("source", "") if q else ""])
    save_email(f"Dark Horse {plan['for']}: {len(body)} paper orders at the opening",
               [h("Today's paper orders at live prices"), grid(["", "Stock", "Shares", "Opened", "Now", "Gap from last close", "Source"], body),
                "<p>Tonight's run books these at NSE's official opening price. Share counts are set then.</p>"])


def weekly():
    d = gather()
    if not d["dates"]:
        print("No sessions yet. No email.")
        return
    last = pd.Timestamp(d["dates"][-1])
    monday = str((last - pd.Timedelta(days=last.weekday())).date())
    eq, tr, body = table("equity"), table("trades"), []
    for p in d["books"]:
        e = eq[eq.book == p["id"]].set_index("date").equity
        if p["retired"] or not len(e[e.index >= monday]):
            continue
        before, t = e[e.index < monday], tr[(tr.book == p["id"]) & (tr.date >= monday)]
        body.append([p["label"], pct(e.iloc[-1] / (before.iloc[-1] if len(before) else p["capital"]) - 1), pct(p["return"]), pct(p["worst_fall"], False), int((t.side == "BUY").sum()), int((t.side == "SELL").sum()),
                     f"{pct(p['win_rate'], False)} ({pct(p['avg_win'])} / {pct(p['avg_loss'])})" if p["closed"] else "none closed"])
    b = next(p for p in d["books"] if p["id"] == d["default"])
    parts = [h(f"Week of {monday}"), grid(["Book", "This week", "Since start", "Worst fall", "Buys", "Sales", "Win rate (average win / loss)"], body), score(d),
             h("Progress to the paper gate"), lst([f"{k}: {'not yet known' if v is None else 'yes' if v else 'not yet'}" for k, v in b["gate"].items()]), f"<p>{b['sessions']} sessions and {b['closed']} closed trades so far.</p>"]
    parts += [h("Alerts and warnings"), lst(d["alerts"] + d["warnings"])] if d["alerts"] or d["warnings"] else []
    save_email(f"Dark Horse weekly report, week of {monday}", parts)
