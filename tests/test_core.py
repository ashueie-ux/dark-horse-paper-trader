"""Synthetic prices only, so these run anywhere in seconds."""
import copy, json

import numpy as np
import pandas as pd
import pytest

from darkhorse import data as D, engine, records, report, review, risk, status, strategy as S

SYMS = [f"S{k:02d}" for k in range(24)]


def panel(n=560, seed=3, splits=()):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-01", periods=n)
    mkt = rng.normal(.0008, .008, n)
    r = mkt[:, None] + rng.normal(.0008, .018, (n, len(SYMS)))
    close = 100 * np.exp(np.cumsum(r, axis=0))
    open_ = close * np.exp(rng.normal(0, .006, close.shape))
    high, low = np.maximum(open_, close) * (1 + abs(rng.normal(0, .008, close.shape))), np.minimum(open_, close) * (1 - abs(rng.normal(0, .008, close.shape)))
    vol = rng.lognormal(12, .5, close.shape)
    lock = rng.random(close.shape) < .01
    open_[lock] = high[lock] = low[lock] = close[lock]
    gone = rng.random(close.shape) < .01
    for a in (open_, high, low, close, vol):
        a[gone] = np.nan
    ix = np.column_stack([20000 * np.exp(np.cumsum(mkt)), 25000 * np.exp(np.cumsum(mkt * .9))])
    adj = pd.DataFrame(splits, columns=["symbol", "date", "factor", "kind", "source"])
    return D.Panel(dates, SYMS, dict(open=open_, high=high, low=low, close=close, volume=vol), ix, {}, adj)


def cut(p, n):
    raw = dict(open=p.raw_open[:n], high=p.raw_high[:n], low=p.raw_low[:n], close=p.raw_close[:n], volume=p.raw_volume[:n])
    return D.Panel(p.dates[:n], p.syms, raw, np.column_stack([p.n500[:n], p.n50[:n]]), {}, pd.DataFrame(columns=["symbol", "date", "factor", "kind", "source"]))


ALL = lambda t: set(SYMS)


@pytest.fixture(scope="module")
def m():
    return S.Market(panel(), ALL, 300)


def reference(m, r, a, b, lag, fee):
    """The owner's engine.cpp for one rule, written out separately with fractional shares. Returns daily wealth."""
    p, T = m.p, len(m.dates)
    op = np.where(p.traded & (p.high > p.low), p.open, 0)
    held, owned, cash, prev, out = [], {}, 1.0, 1.0, []
    for d in range(a, b + 1):
        s, keep = d - lag, []
        for x in held:
            j = x["j"]
            if s >= x["day"] and not x["why"]:
                x["peak"] = max(x["peak"], m.close[s, j])
                x["why"] = 1 if m.flags[s, j] & (1 << r.exit) else 2 if m.close[s, j] <= x["peak"] * (1 - r.trail / 100) else 3 if not m.state(r, s) else 0
            if x["why"] and op[d, j] > 0:
                cash += x["qty"] * op[d, j] * (1 - fee)
                owned[j] = d
            else:
                keep.append(x)
        held = keep
        if m.state(r, s) == 2:
            for j in m.picks(r, s):
                if len(held) >= r.slots or cash <= 1e-10:
                    break
                if owned.get(j, -1) >= s or op[d, j] <= 0:
                    continue
                paid = min(cash, prev * r.size / 100 / r.slots)
                held.append({"j": j, "day": d, "why": 0, "qty": paid / (op[d, j] * (1 + fee)), "peak": op[d, j]})
                cash -= paid
                owned[j] = T + 1
        prev = cash + sum(x["qty"] * m.close[d, x["j"]] for x in held)
        out.append(prev)
    return np.array(out)


@pytest.mark.parametrize("lag,fee", [(2, .004), (1, .002)])
def test_engine_matches_the_backtest_engine(m, lag, fee):
    rules = S.rules()
    b, sold = engine.new_book({"id": "X", "lag": lag, "fee": fee}, 1.0, rules), 0
    want = sum(r.weight * reference(m, r, 310, 559, lag, fee) for r in rules)
    got = []
    for t in range(310, 560):
        tr, _, _ = engine.step(b, rules, m, t, whole=False)
        sold += sum(x["side"] == "SELL" for x in tr)
        got.append(b["equity"])
    assert sold > 20
    np.testing.assert_allclose(got, want, rtol=1e-9)


def test_signals_never_use_later_prices(m):
    short = S.Market(cut(m.p, 480), ALL, 300)
    assert len(short.signals) > 50
    np.testing.assert_allclose(short.signals, m.signals[m.signals[:, 0] < 480])
    np.testing.assert_allclose(short.breadth, m.breadth[:480])


def test_rules_are_the_frozen_file():
    S.check_frozen()
    r = S.rules()
    assert len(r) == 36 and abs(sum(x.weight for x in r) - 1) < 1e-9


def test_whole_shares_and_cash_never_negative(m):
    rules = S.rules()
    b = engine.new_book({"id": "X", "lag": 2, "fee": .004}, 1e6, rules)
    for t in range(310, 560):
        for x in engine.step(b, rules, m, t)[0]:
            assert x["qty"] == int(x["qty"]) > 0
        assert all(s["cash"] >= -1e-6 for s in b["sleeves"].values())


def test_halt_stops_buys_only(m):
    rules = S.rules()
    b = engine.new_book({"id": "X", "lag": 2, "fee": .004}, 1e6, rules)
    for t in range(310, 400):
        engine.step(b, rules, m, t)
    tr = [x for t in range(400, 560) for x in engine.step(b, rules, m, t, halt=True)[0]]
    assert tr and all(x["side"] == "SELL" for x in tr)


def test_plan_matches_what_is_filled_next_day(m):
    """Every sale and every buy the engine books was in the plan written the evening before."""
    rules = S.rules()
    b = engine.new_book({"id": "X", "lag": 2, "fee": .004}, 1e6, rules)
    seen = 0
    for t in range(310, 420):
        engine.step(b, rules, m, t)
        view = copy.copy(m)
        view.dates = m.dates[:t + 1]
        view.gate, view.lists = m.gate, m.lists
        pl = engine.plan(b, rules, view)
        planned = {(o["rule"], o["symbol"]) for o in pl["sell"]}
        tr = engine.step(copy.deepcopy(b), rules, m, t + 1)[0]
        assert {(x["rule"], x["symbol"]) for x in tr if x["side"] == "SELL"} <= planned
        seen += len(tr)
    assert seen > 50


def test_split_keeps_value():
    p = panel(splits=[("S01", "2025-08-01", .2, "split", "x")])
    t = int(p.dates.searchsorted(pd.Timestamp("2025-08-01")))
    m = S.Market(p, ALL, 300)
    s = {"cash": 0.0, "positions": {"S01": {"qty": 7, "entry": 100.0, "peak": 120.0, "reason": 0}}}
    engine.split_adjust(s, m, t, [])
    x = s["positions"]["S01"]
    assert (x["qty"], x["entry"], x["peak"]) == (35, 20.0, 24.0) and s["cash"] == 0


def test_risk_halts():
    lim = {"daily_move_alarm": .12, "halt_drawdown": .176}
    b = {"equity": 82.0, "peak": 100.0}
    assert risk.must_halt(b, "T", -.01, lim, "d") and risk.must_halt({"equity": 100, "peak": 100}, "T", .2, lim, "d")
    assert risk.must_halt({"equity": 90, "peak": 100}, "T", -.05, lim, "d") is None


def test_improver_is_locked(monkeypatch, tmp_path):
    monkeypatch.setattr(records, "STATE", tmp_path)
    with pytest.raises(SystemExit, match="LOCKED"):
        review.add_challenger("C1", "trail=1", "x", "2027-01-01")
    with pytest.raises(SystemExit, match="LOCKED"):
        review.add_agent("x", "X", "does", "evening", "some fault", "2027-01-01")


def test_challenger_overrides():
    base, new = S.rules(), review.book_rules({"overrides": {"trail": 1}})
    assert all(b.trail + 1 == n.trail for b, n in zip(base, new))
    d = review.book_rules({"overrides": {"drop": ["A1"]}})
    assert len(d) == 35 and abs(sum(r.weight for r in d) - 1) < 1e-9


def test_next_session_skips_weekends_and_holidays():
    assert records.next_session("2026-12-24") == "2026-12-28"
    assert records.next_session("2027-01-25") == "2027-01-27"


def test_status_keeps_a_log(monkeypatch, tmp_path):
    monkeypatch.setattr(status, "FILE", tmp_path / "agents.json")
    monkeypatch.setattr(status, "git", lambda *a, **k: type("R", (), {"returncode": 1, "stdout": ""}))
    status.record("news", "start", "Reading", "2027-01-01T10:00:00Z")
    status.record("news", "done", "Fine", "2027-01-01T10:01:00Z")
    d = json.loads((tmp_path / "agents.json").read_text())
    assert d["agents"]["news"] == {"state": "done", "message": "Fine", "started": "2027-01-01T10:00:00Z", "finished": "2027-01-01T10:01:00Z"} and len(d["log"]) == 2
    with pytest.raises(SystemExit):
        status.record("nobody", "start")


def test_email_escapes_text():
    assert "<script>" not in report.grid(["a"], [["<script>"]]) and report.rupees(1234567) == "₹12,34,567"
