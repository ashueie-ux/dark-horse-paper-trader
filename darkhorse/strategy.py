"""The 36 Dark Horse rules as code: setups, screens, rankings, market gate and exit flags.

A port of the owner's prepare.py, lab.py and full.py. Same formulas, applied to live NSE prices. Nothing here trades.
`research/parity.md` shows how closely it repeats the backtest's own trades.
"""
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

RULES = Path(__file__).resolve().parent.parent / "config" / "rules.csv"
FROZEN = "e34e882600025223cb4bcd93a084f4153750ccf3ec5fafe58af8a5d807a8d1a2"  # frozen36.sha256 from the owner's backtest
UNIVERSE, TURNOVER = 500, 126
STRONG, PULLBACK, RETEST = 1, 4, 128
SETUP = {STRONG: "Strong high", PULLBACK: "Pullback", RETEST: "Retest"}
INDEX = {0: "Nifty 500", 2: "Nifty 50", 3: "Equal weight"}
EXIT_EMA = {0: 200, 1: 150, 2: 100, 3: 50}
KEYS = ("mom", "roc", "blend", "vol", "r21", "stretch", "ratio", "aligned")


class Rule(NamedTuple):
    id: str
    entry: int
    screen: int
    rank: int
    breadth: int
    index: int
    fast: int
    slow: int
    slots: int
    size: int
    trail: int
    exit: int
    weight: float


def rules(path=RULES):
    d = pd.read_csv(path)
    n = d.groupby("part").cumcount() + 1
    return [Rule(f"{r.part}{k}", *(int(v) for v in r[2:-1]), float(r[-1])) for k, r in zip(n, d.itertuples())]


def check_frozen():
    got = hashlib.sha256(RULES.read_bytes()).hexdigest()
    if got != FROZEN:
        raise SystemExit("config/rules.csv is not the frozen file the backtest used. Nothing was traded.")


def ema(x, n):
    y = np.full(len(x), np.nan)
    if len(x) >= n:
        z = x[n - 1:].copy()
        z[0] = np.mean(x[:n])
        y[n - 1:] = pd.Series(z).ewm(span=n, adjust=False).mean()
    return y


def prev(x, n=1):
    out = np.full(len(x), np.nan)
    if n < len(x):
        out[n:] = x[:-n]
    return out


def rank_universe(p, first):
    """Top 500 by median daily traded value over the 126 sessions before `first`. Ties go alphabetically."""
    if first < TURNOVER:
        raise ValueError(f"Only {first} sessions before the ranking date, {TURNOVER} needed")
    v = np.nan_to_num(p.raw_close[first - TURNOVER:first] * p.raw_volume[first - TURNOVER:first])
    m = np.median(v, axis=0)
    return [(p.syms[j], float(m[j])) for j in sorted(range(len(p.syms)), key=lambda j: (-m[j], p.syms[j]))[:UNIVERSE] if m[j] > 0]


def half_year(d):
    return f"{d.year}-{'01' if d.month < 7 else '07'}"


class Market:
    """Everything the rules need to know about each close. `member(t)` returns the set of eligible symbols on session t."""

    def __init__(self, p, member, first=0):
        """Signals are worked out for sessions from `first` on. Earlier sessions only warm up the averages."""
        self.p, self.dates = p, p.dates
        T, N = p.close.shape
        self.member = np.zeros((T, N), bool)
        last = None
        for t in range(T):
            key = half_year(p.dates[t])
            if key != last:
                last, m = key, member(t)
                row = np.array([s in m for s in p.syms]) if m else np.zeros(N, bool)
            self.member[t] = row
        self.close = pd.DataFrame(p.close).ffill().values  # marks: last known price on the latest price basis
        self.flags = np.zeros((T, N), np.int8)
        above, eligible = np.zeros((T, N), bool), np.zeros((T, N), bool)
        self.info, rows = {}, []
        for j in np.flatnonzero(self.member[first:].any(axis=0)):
            t = np.flatnonzero(p.traded[:, j])
            if len(t) < 200:
                continue
            x, hi, lo, v = p.close[t, j], p.high[t, j], p.low[t, j], p.volume[t, j]
            e5, e13, e20, e26, e50, e100, e150, e200 = (ema(x, n) for n in (5, 13, 20, 26, 50, 100, 150, 200))
            above[t, j], eligible[t, j] = x > e200, np.isfinite(e200)
            self.flags[t, j] = sum((x < e).astype(int) << k for k, e in enumerate((e200, e150, e100, e50)))
            trend = (x > e200) & (e200 > prev(e200, 20)) & (e50 > e200)
            aligned = (e5 > e13) & (e13 > e26)
            mom, roc, r21 = x / prev(x, 126) - 1, x / prev(x, 63) - 1, x / prev(x, 21) - 1
            vol = pd.Series(x).pct_change().rolling(63).std().values.clip(min=.005)
            ratio = v / prev(pd.Series(v).rolling(20).mean().values)
            ceiling = prev(pd.Series(hi).rolling(250).max().values)
            strong = (hi >= ceiling) & (x > 1.03 * prev(x)) & (prev(x) > .98 * prev(x, 2)) & aligned & (ratio > 1)
            sig = np.zeros(len(t), int)
            sig[strong] |= STRONG
            sig[trend & (x > e20) & (lo <= e20) & (x > .9 * ceiling) & (x > prev(x))] |= PULLBACK
            for k in np.flatnonzero(trend & (x > ceiling) & (ratio >= 1.5) & strong):
                for m in range(k + 1, min(k + 31, len(x))):
                    if x[m] < .97 * ceiling[k]:
                        break
                    if lo[m] <= 1.03 * ceiling[k] and x[m] >= ceiling[k]:
                        if trend[m]:
                            sig[m] |= RETEST
                        break
            i = np.flatnonzero((sig != 0) & self.member[t, j] & eligible[t, j] & (t >= first) & np.isfinite(ceiling) & np.isfinite(mom))
            blend = (mom + roc) / 2
            rows.append(np.column_stack([t[i], np.full(len(i), j), sig[i]] + [a[i] for a in (mom, roc, blend, vol, r21, x / e20 - 1, ratio, aligned)]))
        a = np.vstack(rows) if rows else np.zeros((0, 11))
        self.signals = a[np.argsort(a[:, 0], kind="stable")]
        n = (self.member & eligible).sum(1)
        self.breadth = (self.member & above).sum(1) / np.maximum(1, n)
        r = np.full((T, N), np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            r[1:] = self.close[1:] / self.close[:-1] - 1
        r[1:][~self.member[:-1]] = np.nan
        self.equal = np.cumprod(1 + np.nansum(r, axis=1) / np.maximum(1, np.isfinite(r).sum(axis=1)))
        self.bench = {0: p.n500, 2: p.n50, 3: self.equal}

    @lru_cache(None)
    def lists(self, entry, screen, rank):
        """{session: [column, ...]} of candidates, best first."""
        d, j, b, m, r, h, v, q, e, volume, align = self.signals.T
        ok = (b.astype(int) & entry) > 0
        ok &= [m > -.99, m > .1, m > .2, m > .3, h > .2, h / v > 10, v <= .03, v <= .025, r > .2, q < .15, e < .1, align > 0,
               (h > .1) & (v < .035), (m > .2) & (q < .2), h / v > 7.5, r > .1][screen]
        key = [m / v, h / v, r / v, m, h, -v, -q, volume][rank]
        ix = np.flatnonzero(ok)
        out = {}
        for i in ix[np.lexsort((j[ix], -key[ix], d[ix]))]:
            out.setdefault(int(d[i]), []).append(int(j[i]))
        return out

    @lru_cache(None)
    def gate(self, breadth, index, fast, slow):
        """2: buys allowed. 1: hold. 0: sell everything."""
        x = pd.Series(self.bench[index])
        ok = (x > x.rolling(fast).mean()) | (x > x.rolling(slow).mean())
        return (ok.astype(int) * (1 + (self.breadth > breadth / 100).astype(int))).values

    def picks(self, r, t):
        return self.lists(r.entry, r.screen, r.rank).get(t, [])

    def state(self, r, t):
        return int(self.gate(r.breadth, r.index, r.fast, r.slow)[t])
