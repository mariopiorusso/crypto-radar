"""DEV-040 engine: dip signals D0-D4, 14-day trades, daily NAV, benchmarks, bootstrap, Holm, income view.

Pure functions on plain dicts/lists (standard library only). Dates are datetime.date. Prices are
{date: close of that date}. See docs/prereg/dev-040-plan.json for every definition.
"""
from __future__ import annotations

import bisect
import datetime as dt
import math
import random
from typing import Callable, Optional

DAY = dt.timedelta(days=1)
HOLD = 14
DIP = -0.10
FG_MAX = 20
FUND_WINDOW_MS = 72 * 3600 * 1000
FUND_MIN = 7
GPR_MIN = 300


def daterange(a: dt.date, b: dt.date):
    d = a
    while d <= b:
        yield d
        d += DAY


# ---------- signals ----------

def r7(prices: dict, d: dt.date) -> Optional[float]:
    a, b = prices.get(d), prices.get(d - 7 * DAY)
    if a is None or b is None or b <= 0:
        return None
    return a / b - 1


def is_dip(prices: dict, d: dt.date) -> bool:
    x = r7(prices, d)
    return x is not None and x <= DIP + 1e-15


def fg_ok(fng: dict, d: dt.date) -> bool:
    v = fng.get(d)
    return v is not None and v <= FG_MAX


def close_ms(d: dt.date) -> int:
    """Decision time of day d: 00:00 UTC of d+1, in ms."""
    t = dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    return int(t.timestamp() * 1000)


def funding_mean(times: list, rates: list, d: dt.date) -> Optional[float]:
    """Mean funding over settlements with time in [close-72h, close). times sorted (ms)."""
    end = close_ms(d)
    i = bisect.bisect_left(times, end - FUND_WINDOW_MS)
    j = bisect.bisect_left(times, end)
    vals = rates[i:j]
    if len(vals) < FUND_MIN:
        return None
    return sum(vals) / len(vals)


def funding_negative(times: list, rates: list, d: dt.date) -> bool:
    m = funding_mean(times, rates, d)
    return m is not None and m < 0


def gpr_latest_day(d: dt.date) -> dt.date:
    """Newest GPR day usable at the close of d: Sunday before the latest Monday M <= d-1."""
    x = d - DAY
    m = x - dt.timedelta(days=x.weekday())  # weekday(): Monday = 0
    return m - DAY


def g7_series(gpr: dict) -> dict:
    out = {}
    for d in gpr:
        vals = [gpr.get(d - k * DAY) for k in range(7)]
        if all(v is not None for v in vals):
            out[d] = sum(vals) / 7
    return out


def percentile_linear(vals: list, q: float) -> float:
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def gpr_high(g7: dict, d: dt.date) -> bool:
    a = gpr_latest_day(d)
    cur = g7.get(a)
    if cur is None:
        return False
    hist = [g7[x] for x in (a - k * DAY for k in range(1, 366)) if x in g7]
    if len(hist) < GPR_MIN:
        return False
    return cur > percentile_linear(hist, 0.95)


def in_year_end(d: dt.date) -> bool:
    return (d.month == 11 and d.day >= 15) or d.month == 12


def make_rules(prices: dict, fng: dict, ftimes: list, frates: list, g7: dict) -> dict:
    dip = lambda d: is_dip(prices, d)  # noqa: E731
    return {
        "D0": dip,
        "D1": lambda d: dip(d) and fg_ok(fng, d),
        "D2": lambda d: dip(d) and gpr_high(g7, d),
        "D3": lambda d: dip(d) and funding_negative(ftimes, frates, d),
        "D4": lambda d: dip(d) and in_year_end(d),
    }


# ---------- trades ----------

def net_return(gross: float, round_trip: float) -> float:
    side = round_trip / 2
    return (1 - side) ** 2 * (1 + gross) - 1


def run_trades(prices: dict, signal: Callable[[dt.date], bool], start: dt.date, end: dt.date) -> list:
    """Non-overlapping trades: signal S -> buy close S+1 -> sell close S+15. Exit must be <= end."""
    trades = []
    d = start
    while d <= end:
        x = d + (HOLD + 1) * DAY
        if x <= end and signal(d):
            e = d + DAY
            pe, px = prices.get(e), prices.get(x)
            if pe is None or px is None:
                raise ValueError(f"missing price for trade {d}")
            g = px / pe - 1
            trades.append({"signal": d.isoformat(), "entry": e.isoformat(), "exit": x.isoformat(),
                           "r7": r7(prices, d), "entry_price": pe, "exit_price": px, "gross": g,
                           "net_0.3": net_return(g, 0.003), "net_0.6": net_return(g, 0.006)})
            d = x  # next signal day considered is the exit day S+15
            continue
        d += DAY
    return trades


def benchmark_14d(prices: dict, start: dt.date, end: dt.date) -> float:
    vals = [prices[t + HOLD * DAY] / prices[t] - 1 for t in daterange(start, end - HOLD * DAY)]
    return sum(vals) / len(vals)


# ---------- daily NAV ----------

def strategy_daily(prices: dict, trades: list, start: dt.date, end: dt.date, round_trip: float):
    """Daily returns of the rule over start..end and the set of held days."""
    side = round_trip / 2
    entry_days, exit_days, held = set(), set(), set()
    for t in trades:
        e, x = dt.date.fromisoformat(t["entry"]), dt.date.fromisoformat(t["exit"])
        entry_days.add(e)
        exit_days.add(x)
        held.update(daterange(e + DAY, x))
    rets = []
    for d in daterange(start, end):
        r = 0.0
        if d in held:
            r = prices[d] / prices[d - DAY] - 1
        if d in exit_days:
            r = (1 + r) * (1 - side) - 1
        if d in entry_days:  # entry on an exit day cannot happen (next signal >= exit day)
            r = (1 + r) * (1 - side) - 1
        rets.append(r)
    return rets, held


def mix_daily(prices: dict, w: float, start: dt.date, end: dt.date, side: float = 0.0015) -> list:
    """Constant BTC weight w, bought at the close before start, rebalanced at each month-end close."""
    btc, cash = w * (1 - side), 1 - w
    nav_prev = btc + cash
    out = []
    for d in daterange(start, end):
        btc *= prices[d] / prices[d - DAY]
        if (d + DAY).month != d.month and d != end:
            nav = btc + cash
            target = w * nav
            cost = side * abs(target - btc)
            btc, cash = target, nav - target - cost
        nav = btc + cash
        out.append(nav / nav_prev - 1)
        nav_prev = nav
    return out


def hold_daily(prices: dict, start: dt.date, end: dt.date, side: float = 0.0015) -> list:
    out = []
    for i, d in enumerate(daterange(start, end)):
        r = prices[d] / prices[d - DAY] - 1
        out.append((1 + r) * (1 - side) - 1 if i == 0 else r)
    return out


def nav_path(rets: list) -> list:
    nav, out = 1.0, [1.0]
    for r in rets:
        nav *= 1 + r
        out.append(nav)
    return out


def max_drawdown(rets: list) -> float:
    peak, mdd, nav = 1.0, 0.0, 1.0
    for r in rets:
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = max(mdd, 1 - nav / peak)
    return mdd


def sharpe(rets: list) -> float:
    n = len(rets)
    if n < 2:
        return float("nan")
    m = sum(rets) / n
    sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (n - 1))
    return m / sd * math.sqrt(365) if sd > 0 else float("nan")


def summary(rets: list) -> dict:
    nav = nav_path(rets)
    years = len(rets) / 365.25
    return {"total_return": nav[-1] - 1, "cagr": nav[-1] ** (1 / years) - 1 if nav[-1] > 0 else -1.0,
            "sharpe": sharpe(rets), "max_drawdown": max_drawdown(rets)}


# ---------- statistics ----------

def mbb_indices(rng: random.Random, n: int, block: int) -> list:
    idx = []
    while len(idx) < n:
        s = rng.randrange(0, n - block + 1)
        idx.extend(range(s, s + block))
    return idx[:n]


def bootstrap_mean(x: list, block: int, reps: int, seed: int) -> dict:
    """Moving block bootstrap of the mean: centred one-sided p for mean <= 0, 95% interval."""
    n = len(x)
    if n < block:
        return {"p": None, "ci": [None, None]}
    rng = random.Random(seed)
    m = sum(x) / n
    means = []
    for _ in range(reps):
        idx = mbb_indices(rng, n, block)
        means.append(sum(x[i] for i in idx) / n)
    p = (1 + sum(1 for b in means if b - m >= m)) / (1 + reps)
    s = sorted(means)
    return {"p": p, "ci": [nearest(s, 0.025), nearest(s, 0.975)], "means": means}


def nearest(sorted_vals: list, q: float) -> float:
    k = max(0, min(len(sorted_vals) - 1, math.ceil(q * len(sorted_vals)) - 1))
    return sorted_vals[k]


def diff_interval(a_means: list, b_means: list) -> list:
    s = sorted(x - y for x, y in zip(a_means, b_means))
    return [nearest(s, 0.025), nearest(s, 0.975)]


def sharpe_diff_ci(a: list, b: list, block: int, reps: int, seed: int) -> list:
    rng = random.Random(seed)
    n = len(a)
    out = []
    for _ in range(reps):
        idx = mbb_indices(rng, n, block)
        out.append(sharpe([a[i] for i in idx]) - sharpe([b[i] for i in idx]))
    out = sorted(v for v in out if not math.isnan(v))
    return [nearest(out, 0.025), nearest(out, 0.975)] if out else [None, None]


def chance_dd(rets: list, days: int, block: int, paths: int, seed: int, level: float = 0.30) -> float:
    rng = random.Random(seed)
    n = len(rets)
    hit = 0
    for _ in range(paths):
        idx = []
        while len(idx) < days:
            s = rng.randrange(0, n - block + 1)
            idx.extend(range(s, s + block))
        if max_drawdown([rets[i] for i in idx[:days]]) > level:
            hit += 1
    return hit / paths


def holm(pvals: dict) -> dict:
    items = sorted((p, k) for k, p in pvals.items() if p is not None)
    m = len(items)
    out, run = {}, 0.0
    for i, (p, k) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    for k, p in pvals.items():
        if p is None:
            out[k] = None
    return out


# ---------- income view ----------

def after_tax_daily(prices: dict, trades: list, start: dt.date, end: dt.date, round_trip: float,
                    rate: float) -> list:
    """Daily returns with the flat tax parameter paid at each exit (losses carried forward)."""
    pre, _ = strategy_daily(prices, trades, start, end, round_trip)
    entry = {dt.date.fromisoformat(t["entry"]) for t in trades}
    exits = {dt.date.fromisoformat(t["exit"]) for t in trades}
    nav, carry, before, out = 1.0, 0.0, None, []
    for d, r in zip(daterange(start, end), pre):
        if d in entry:
            before = nav
        new = nav * (1 + r)
        if d in exits:
            gain = new - before
            if gain < 0:
                carry += -gain
            else:
                use = min(carry, gain)
                carry -= use
                new -= rate * (gain - use)
        out.append(new / nav - 1)
        nav = new
    return out


def yearly(rets: list, start: dt.date) -> dict:
    out, cur, acc = {}, None, 1.0
    for d, r in zip(daterange(start, start + (len(rets) - 1) * DAY), rets):
        if d.year != cur:
            if cur is not None:
                out[str(cur)] = acc - 1
            cur, acc = d.year, 1.0
        acc *= 1 + r
    out[str(cur)] = acc - 1
    return out


def longest_underwater(rets: list) -> int:
    peak, nav, run, best = 1.0, 1.0, 0, 0
    for r in rets:
        nav *= 1 + r
        if nav >= peak - 1e-15:
            peak, run = nav, 0
        else:
            run += 1
            best = max(best, run)
    return best


def max_losing_streak(trades: list, key: str = "net_0.3") -> int:
    run = best = 0
    for t in trades:
        run = run + 1 if t[key] < 0 else 0
        best = max(best, run)
    return best
