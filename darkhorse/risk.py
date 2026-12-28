"""Risk manager. Plain Python, no input from a language model.

The backtested rules have no stock, sector or portfolio limit, so most checks here only warn. Two switch buying off until
the owner decides: a one-day move that looks like bad data, and a fall 1.5 times the backtest's worst.
"""


def exposure(b, sectors):
    """Value by stock and by sector across all sleeves, as shares of the book."""
    st, se = {}, {}
    for s in b["sleeves"].values():
        for sym, x in s["positions"].items():
            v = x["qty"] * x["last"] / b["equity"]
            st[sym] = st.get(sym, 0) + v
            k = sectors.get(sym) or "Unmapped"
            se[k] = se.get(k, 0) + v
    order = lambda d: dict(sorted(d.items(), key=lambda i: -i[1]))
    return order(st), order(se)


def warnings(b, label, sectors, lim):
    st, se = exposure(b, sectors)
    fall = 1 - b["equity"] / b["peak"]
    out = [f"{label}: down {fall:.1%} from its peak. Buying stops at {lim['halt_drawdown']:.1%}."] if fall >= lim["warn_drawdown"] else []
    out += [f"{label}: {k} is {v:.0%} of the book, across several rules." for k, v in st.items() if v > lim["warn_stock"]]
    if len(st) >= 6:
        out += [f"{label}: {k} is {v:.0%} of the book." for k, v in se.items() if v > lim["warn_sector"] and k != "Unmapped"]
    return out


def must_halt(b, label, move, lim, day):
    if abs(move) > lim["daily_move_alarm"]:
        return f"Automatic stop on {day}: {label} moved {move:+.1%} in one day. Check the data."
    fall = 1 - b["equity"] / b["peak"]
    if fall >= lim["halt_drawdown"]:
        return f"Automatic stop on {day}: {label} is {fall:.1%} below its peak, past 1.5 times the backtest's worst fall. The owner decides."
    return None
