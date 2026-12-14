"""DEV-023 rule engine: features, state machine, metrics, statistics, verdict.

Pure functions (stdlib only) implementing docs/prereg/dev-023-plan.json (PR-DEV023-v1).
Days are datetime.date objects; series are dicts keyed by date.
"""
from __future__ import annotations

import datetime as dt
import math
import random
import statistics
from typing import Callable, Optional

DAY = dt.timedelta(days=1)
ON, OFF = "ON", "OFF"


def daterange(start: dt.date, end: dt.date):
    d = start
    while d <= end:
        yield d
        d += DAY


# ---------------------------------------------------------------- features
def g30(stable: dict, d: dt.date) -> Optional[float]:
    """R1 input: S(D-1)/S(D-31) - 1."""
    a, b = stable.get(d - DAY), stable.get(d - 31 * DAY)
    if a is None or b is None or a <= 0 or b <= 0:
        return None
    return a / b - 1


def m7(funding: list[tuple[int, float]], d: dt.date, _idx=None) -> Optional[float]:
    """R2 input: mean F8 over funding events in [D-7d, D). funding = sorted (unix_s, f8)."""
    end = _ts(d)
    start = end - 7 * 86400
    vals = [f for t, f in funding if start <= t < end] if _idx is None else _idx(start, end)
    if len(vals) < 18:
        return None
    return sum(vals) / len(vals)


def funding_window_index(funding: list[tuple[int, float]]):
    """Fast range lookup for m7 over a sorted event list."""
    import bisect
    ts = [t for t, _ in funding]
    fs = [f for _, f in funding]

    def idx(start: int, end: int) -> list[float]:
        return fs[bisect.bisect_left(ts, start):bisect.bisect_left(ts, end)]
    return idx


def q90(m7_of: Callable[[dt.date], Optional[float]], d: dt.date) -> Optional[float]:
    """R2 threshold: 90th percentile (linear) of M7(D-j), j=1..365; needs >= 330 values."""
    vals = [m7_of(d - j * DAY) for j in range(1, 366)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 330:
        return None
    return percentile_linear(vals, 0.90)


def percentile_linear(vals: list[float], q: float) -> float:
    """numpy 'linear' percentile."""
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def fg7(fng: dict, d: dt.date) -> Optional[float]:
    """R3 input: mean FG(D-7..D-1); needs >= 6 values."""
    vals = [fng.get(d - j * DAY) for j in range(1, 8)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 6:
        return None
    return sum(vals) / len(vals)


def _ts(d: dt.date) -> int:
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())


def _day_iso(ts_s: int) -> str:
    return dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).isoformat()


# ---------------------------------------------------------------- raw signals
def raw_r1(stable):
    def f(d):
        g = g30(stable, d)
        return None if g is None else (OFF if g < 0 else ON)
    return f


def raw_r2(funding):
    idx = funding_window_index(funding)
    cache: dict = {}

    def m(d):
        if d not in cache:
            cache[d] = m7(funding, d, idx)
        return cache[d]

    def f(d):
        x, q = m(d), q90(m, d)
        if x is None or q is None:
            return None
        return OFF if x > q else ON
    return f


def raw_r3(fng):
    def f(d):
        v = fg7(fng, d)
        return None if v is None else (OFF if v > 80 else ON)
    return f


# ---------------------------------------------------------------- state machine
def run_states(raw: Callable[[dt.date], Optional[str]], start: dt.date, end: dt.date,
               min_stay: int = 7) -> dict:
    """Continuous causal state path. Initial state ON set on `start`."""
    state, last_switch = ON, start
    out = {}
    for d in daterange(start, end):
        r = raw(d)
        if r is not None and r != state and (d - last_switch).days >= min_stay:
            state, last_switch = r, d
        out[d] = state
    return out


# ---------------------------------------------------------------- returns & metrics
def btc_returns(close: dict, start: dt.date, end: dt.date) -> dict:
    out = {}
    for d in daterange(start, end):
        a, b = close.get(d), close.get(d - DAY)
        if a is None or b is None:
            raise ValueError(f"missing BTC close around {d}")
        out[d] = a / b - 1
    return out


def strategy_returns(states: dict, r: dict, start: dt.date, end: dt.date, cost: float) -> list[float]:
    out = []
    for d in daterange(start, end):
        s = states[d]
        x = r[d] if s == ON else 0.0
        if d == start:
            if s == ON:
                x = (1 + x) * (1 - cost) - 1
        elif s != states[d - DAY]:
            x = (1 + x) * (1 - cost) - 1
        out.append(x)
    return out


def bh_returns(r: dict, start: dt.date, end: dt.date, cost: float) -> list[float]:
    out = [r[d] for d in daterange(start, end)]
    out[0] = (1 + out[0]) * (1 - cost) - 1
    return out


def net_return(rets: list[float]) -> float:
    e = 1.0
    for x in rets:
        e *= 1 + x
    return e - 1


def sharpe(rets: list[float]) -> float:
    if len(rets) < 2:
        return 0.0
    sd = statistics.stdev(rets)
    return 0.0 if sd == 0 else statistics.fmean(rets) / sd * math.sqrt(365)


def max_drawdown(rets: list[float]) -> float:
    e, peak, mdd = 1.0, 1.0, 0.0
    for x in rets:
        e *= 1 + x
        peak = max(peak, e)
        mdd = min(mdd, e / peak - 1)
    return mdd


def summary(rets: list[float]) -> dict:
    return {"net_return": net_return(rets), "sharpe": sharpe(rets), "max_drawdown": max_drawdown(rets),
            "days": len(rets)}


def switches(states: dict, start: dt.date, end: dt.date) -> int:
    return sum(1 for d in daterange(start + DAY, end) if states[d] != states[d - DAY])


def on_fraction(states: dict, start: dt.date, end: dt.date) -> float:
    ds = list(daterange(start, end))
    return sum(states[d] == ON for d in ds) / len(ds)


# ---------------------------------------------------------------- statistics
def bootstrap_p(strat: list[float], bh: list[float], block: int = 30, b: int = 2000,
                seed: int = 20261214) -> float:
    """One-sided circular block bootstrap p for Sharpe(strat) - Sharpe(bh) <= 0."""
    n = len(strat)
    rng = random.Random(seed)
    nblocks = math.ceil(n / block)
    le = 0
    for _ in range(b):
        idx = []
        for _ in range(nblocks):
            s = rng.randrange(n)
            idx.extend((s + k) % n for k in range(block))
        idx = idx[:n]
        if sharpe([strat[i] for i in idx]) - sharpe([bh[i] for i in idx]) <= 0:
            le += 1
    return (1 + le) / (b + 1)


def holm(pvals: dict) -> dict:
    """Holm step-down adjusted p-values."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out, running = {}, 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[k] = running
    return out


# ---------------------------------------------------------------- verdict
def return_ok(strat_ret: float, bh_ret: float) -> bool:
    return strat_ret >= 0.70 * bh_ret if bh_ret > 0 else strat_ret > bh_ret


def criteria(full_s: dict, full_b: dict, years: dict, holm_p: Optional[float]) -> dict:
    """years: {year: (strat_summary, bh_summary)}."""
    c1 = full_s["sharpe"] > full_b["sharpe"]
    c2 = abs(full_s["max_drawdown"]) <= 0.75 * abs(full_b["max_drawdown"])
    c3 = return_ok(full_s["net_return"], full_b["net_return"])
    per_year = {}
    for y, (s, b) in years.items():
        per_year[y] = {"sharpe_better": s["sharpe"] > b["sharpe"],
                       "drawdown_not_deeper": s["max_drawdown"] >= b["max_drawdown"],
                       "return_ok": return_ok(s["net_return"], b["net_return"])}
    n_sharpe = sum(v["sharpe_better"] for v in per_year.values())
    c4 = n_sharpe >= 3 and all(v["drawdown_not_deeper"] and v["return_ok"] for v in per_year.values())
    c5 = holm_p is not None and holm_p < 0.05
    out = {"C1_sharpe": c1, "C2_drawdown": c2, "C3_return": c3, "C4_years": c4, "C5_holm": c5,
           "years_sharpe_better": n_sharpe, "per_year": per_year}
    out["history_verdict"] = "PASS" if all((c1, c2, c3, c4, c5)) else "FAIL"
    return out
