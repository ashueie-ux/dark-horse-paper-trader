"""The paper books. Each book runs the 36 rules as separate sleeves that never share cash, as in the backtest.

A signal at one close is filled `lag` openings later: sales first, then buys. No language model has any say in here.
"""
import copy

REASON = {1: "Closed below its exit average", 2: "Fell to its trailing stop", 3: "Market gate closed"}


def new_book(b, capital, rules):
    return {"id": b["id"], "lag": b["lag"], "fee": b["fee"], "capital": capital, "equity": capital, "cash": capital, "peak": capital, "max_drawdown": 0.0,
            "start_after": b.get("start_after"), "sleeves": {r.id: {"cash": capital * r.weight, "nav": capital * r.weight, "positions": {}, "sold": {}} for r in rules}}


def mark_exits(s, r, m, s_day, t):
    """Update highest closes with session `s_day` and flag what must be sold. Prices are put on session t's basis."""
    p = m.p
    day, gate = str(m.dates[s_day].date()), m.state(r, s_day)
    for sym, x in s["positions"].items():
        if x["reason"] or day < x["entry_date"]:
            continue
        j = p.col[sym]
        px = float(m.close[s_day, j] / p.factor[t, j])
        x["peak"] = max(x["peak"], px)
        if m.flags[s_day, j] >> r.exit & 1:
            x["reason"] = 1
        elif px <= x["peak"] * (1 - r.trail / 100):
            x["reason"] = 2
        elif gate == 0:
            x["reason"] = 3
        if x["reason"]:
            x["exit_signal"] = day


def wanted(s, r, m, s_day):
    """Candidates of session `s_day` in buying order, without stocks this sleeve holds or sold on or after that day."""
    if m.state(r, s_day) != 2:
        return []
    day = str(m.dates[s_day].date())
    names = [m.p.syms[j] for j in m.picks(r, s_day)]
    return [n for n in names if n not in s["positions"] and s["sold"].get(n, "") < day]


def split_adjust(s, m, t, log):
    """Splits and bonuses with ex-date t change shares, cost per share and the highest close. Part shares become cash."""
    for sym, x in s["positions"].items():
        f = m.p.factors.get((t, sym))
        if not f:
            continue
        q = x["qty"] / f
        whole = q if isinstance(x["qty"], float) else int(q + 1e-6)
        last = float(m.close[t - 1, m.p.col[sym]] / m.p.factor[t, m.p.col[sym]])
        s["cash"] += (q - whole) * last
        x["qty"] = whole
        x["entry"] *= f
        x["peak"] *= f
        log.append(f"{sym}: split or bonus on {m.dates[t].date()}, price factor {f:.4g}")


def step(b, rules, m, t, whole=True, halt=False, veto=None):
    """Process session t. Returns (trades, skips, notes). `veto(symbol, order date)` can name a reason not to buy."""
    p, day, s_day = m.p, str(m.dates[t].date()), t - b["lag"]
    sig = str(m.dates[s_day].date())
    trades, skips, notes, fee = [], [], [], b["fee"]
    for r in rules:
        s = b["sleeves"][r.id]
        split_adjust(s, m, t, notes)
        mark_exits(s, r, m, s_day, t)
        row = lambda side, sym, qty, px, **k: trades.append({"date": day, "book": b["id"], "rule": r.id, "side": side, "symbol": sym, "qty": qty, "price": round(px, 4),
                                                              "value": round(qty * px, 2), "fee": round(qty * px * fee, 2), **k})

        def can(j):  # a stock locked at one price all day cannot be traded
            return p.traded[t, j] and p.raw_high[t, j] > p.raw_low[t, j]
        for sym, x in list(s["positions"].items()):
            j = p.col[sym]
            if not x["reason"]:
                continue
            if not can(j):
                skips.append({"date": day, "book": b["id"], "rule": r.id, "side": "SELL", "symbol": sym, "reason": "Locked at one price or not traded, sale waits"})
                continue
            px = float(p.raw_open[t, j])
            net = x["qty"] * px * (1 - fee)
            s["cash"] += net
            row("SELL", sym, x["qty"], px, reason=REASON[x["reason"]], signal=x["exit_signal"], entry_date=x["entry_date"], entry=round(x["entry"], 4),
                pnl=round(net - x["paid"], 2), pnl_pct=round(net / x["paid"] - 1, 5))
            s["sold"][sym] = day
            del s["positions"][sym]
        for sym in wanted(s, r, m, s_day):
            if len(s["positions"]) >= r.slots or s["cash"] <= 1e-6:
                break
            j = p.col[sym]
            why = "Buying is switched off" if halt else None if can(j) else "Locked at one price or not traded, buy dropped"
            why = why or (veto and veto(sym, day))
            if why:
                skips.append({"date": day, "book": b["id"], "rule": r.id, "side": "BUY", "symbol": sym, "reason": why})
                continue
            px = float(p.raw_open[t, j])
            money = min(s["cash"], s["nav"] * r.size / 100 / r.slots)
            qty = money / (px * (1 + fee))
            if whole:
                qty = int(qty)
                if not qty:
                    skips.append({"date": day, "book": b["id"], "rule": r.id, "side": "BUY", "symbol": sym, "reason": "One share costs more than the order"})
                    continue
            paid = qty * px * (1 + fee)
            s["cash"] -= paid
            s["positions"][sym] = {"qty": qty, "paid": paid, "entry": px, "entry_date": day, "signal": sig, "peak": px, "reason": 0, "exit_signal": None}
            row("BUY", sym, qty, px, reason="", signal=sig, entry_date=day, entry=round(px, 4), pnl=None, pnl_pct=None)
        s["sold"] = {k: v for k, v in s["sold"].items() if v >= str(m.dates[max(0, t - 10)].date())}
        for sym, x in s["positions"].items():
            x["last"] = float(m.close[t, p.col[sym]] / p.factor[t, p.col[sym]])
        s["nav"] = s["cash"] + sum(x["qty"] * x["last"] for x in s["positions"].values())
    b["equity"] = sum(s["nav"] for s in b["sleeves"].values())
    b["cash"] = sum(s["cash"] for s in b["sleeves"].values())
    b["peak"] = max(b["peak"], b["equity"])
    b["max_drawdown"] = max(b["max_drawdown"], 1 - b["equity"] / b["peak"])
    return trades, skips, notes


def plan(b, rules, m, halt=False):
    """Orders for the opening after the last session, assuming every sale fills. Works on a copy."""
    t = len(m.dates) - 1
    s_day = t + 1 - b["lag"]
    sells, buys = [], []
    for r in rules:
        s = copy.deepcopy(b["sleeves"][r.id])
        mark_exits(s, r, m, s_day, t)
        for sym, x in list(s["positions"].items()):
            if x["reason"]:
                sells.append({"rule": r.id, "symbol": sym, "qty": x["qty"], "close": x["last"], "entry": x["entry"], "reason": REASON[x["reason"]]})
                s["cash"] += x["qty"] * x["last"] * (1 - b["fee"])
                del s["positions"][sym]
        for sym in [] if halt else wanted(s, r, m, s_day):
            free = r.slots - len(s["positions"])
            if free <= 0 or s["cash"] <= 1e-6:
                break
            px = float(m.close[t, m.p.col[sym]])
            money = min(s["cash"], s["nav"] * r.size / 100 / r.slots)
            qty = int(money / (px * (1 + b["fee"])))
            if not qty:
                continue
            s["cash"] -= qty * px * (1 + b["fee"])
            s["positions"][sym] = {}
            buys.append({"rule": r.id, "symbol": sym, "qty": qty, "close": px, "signal": str(m.dates[s_day].date())})
    return {"sell": sells, "buy": buys}
