"""DEV-041 core: calendar cases, joint tests, block bootstrap, Holm, simulator with tax.

Implements docs/prereg/dev-041-plan.json (PR-DEV041-v1). Pure Python, reads no files.
Prices are dicts {date: close of that UTC day}.
"""
from __future__ import annotations

import calendar
import datetime as dt
import math
import random
import statistics
from typing import Callable, Optional

DAY = dt.timedelta(days=1)
SIDE_COST = 0.0015  # 0.3% round trip
Z_MDE = 3.34        # z(1 - 0.0125/2) + z(0.80) = 2.498 + 0.842


def days(start: dt.date, end: dt.date) -> list:
    return [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]


# ---------------------------------------------------------------- returns and cases
def log_returns(prices: dict, start: dt.date, end: dt.date) -> list:
    """[(D, ln P(D) - ln P(D-1))] for D in [start, end] with both closes present."""
    out = []
    for d in days(start, end):
        a, b = prices.get(d - DAY), prices.get(d)
        if a and b:
            out.append((d, math.log(b / a)))
    return out


def ret(prices: dict, a: dt.date, b: dt.date) -> Optional[float]:
    pa, pb = prices.get(a), prices.get(b)
    return pb / pa - 1 if pa and pb else None


def s1_case(prices: dict, y: int) -> Optional[float]:
    return ret(prices, dt.date(y - 1, 12, 31), dt.date(y, 1, 31))


def s2_parts(prices: dict, y: int) -> tuple:
    return (ret(prices, dt.date(y, 4, 15), dt.date(y, 4, 29)),
            ret(prices, dt.date(y, 4, 1), dt.date(y, 4, 15)))


def overlapping_mean(prices: dict, start: dt.date, end: dt.date, h: int) -> float:
    """Mean of P(t+h)/P(t)-1 over t in [start-1, end-h] (both closes present)."""
    vals = []
    t = start - DAY
    while t + dt.timedelta(days=h) <= end:
        r = ret(prices, t, t + dt.timedelta(days=h))
        if r is not None:
            vals.append(r)
        t += DAY
    return statistics.fmean(vals)


# ---------------------------------------------------------------- bootstrap
def block_starts(n: int, block: int, rng: random.Random) -> list:
    """Non-circular moving block bootstrap: (start, length) pairs covering exactly n items."""
    out, filled, hi = [], 0, max(0, n - block)
    while filled < n:
        s = rng.randint(0, hi)
        k = min(block, n - filled, n - s)
        out.append((s, k))
        filled += k
    return out


def percentile(sorted_vals: list, q: float) -> float:
    """Nearest-rank percentile of an ascending list."""
    k = max(1, math.ceil(q * len(sorted_vals)))
    return sorted_vals[min(k, len(sorted_vals)) - 1]


def mean_test(x: list, block: int, b: int, seed: int) -> dict:
    """Two-sided centred block-bootstrap test of mean(x) = 0, interval and SE."""
    n = len(x)
    m = statistics.fmean(x)
    rng = random.Random(seed)
    pre = [0.0]
    for v in x:
        pre.append(pre[-1] + v)
    means = []
    for _ in range(b):
        tot = 0.0
        for s, k in block_starts(n, block, rng):
            tot += pre[s + k] - pre[s]
        means.append(tot / n)
    hits = sum(1 for mb in means if abs(mb - m) >= abs(m))
    sm = sorted(means)
    se = statistics.stdev(means)
    return {"n": n, "mean": m, "p": (1 + hits) / (1 + b), "ci95": [percentile(sm, 0.025), percentile(sm, 0.975)],
            "se": se, "mde80": Z_MDE * se}


class GroupPrefix:
    """Per-group prefix sums of values and counts, for fast block resampling."""

    def __init__(self, labels: list, values: list, k: int):
        self.k, self.n = k, len(values)
        self.s = [[0.0] * (self.n + 1) for _ in range(k)]
        self.c = [[0] * (self.n + 1) for _ in range(k)]
        for i, (g, v) in enumerate(zip(labels, values)):
            for j in range(k):
                self.s[j][i + 1] = self.s[j][i] + (v if j == g else 0.0)
                self.c[j][i + 1] = self.c[j][i] + (1 if j == g else 0)

    def resample(self, blocks: list) -> tuple:
        sums, cnts = [0.0] * self.k, [0] * self.k
        for s, kk in blocks:
            e = s + kk
            for j in range(self.k):
                sums[j] += self.s[j][e] - self.s[j][s]
                cnts[j] += self.c[j][e] - self.c[j][s]
        return sums, cnts


def q_from(sums: list, cnts: list) -> float:
    n = sum(cnts)
    m = sum(sums) / n
    return sum(c * (s / c - m) ** 2 for s, c in zip(sums, cnts) if c)


def group_means(labels: list, values: list, k: int) -> list:
    sums, cnts = [0.0] * k, [0] * k
    for g, v in zip(labels, values):
        sums[g] += v
        cnts[g] += 1
    return [s / c if c else None for s, c in zip(sums, cnts)], cnts


def joint_test(labels: list, values: list, k: int, block: int, b: int, seed: int) -> dict:
    """Bootstrap p of Q = sum n_k (mean_k - mean)^2 under the null of equal group means."""
    means, cnts = group_means(labels, values, k)
    sums = [m * c for m, c in zip(means, cnts)]
    q_obs = q_from(sums, cnts)
    grand = sum(values) / len(values)
    null_vals = [v - means[g] + grand for g, v in zip(labels, values)]
    gp = GroupPrefix(labels, null_vals, k)
    rng = random.Random(seed)
    hits = 0
    for _ in range(b):
        s, c = gp.resample(block_starts(len(values), block, rng))
        if q_from(s, c) >= q_obs - 1e-18:
            hits += 1
    return {"n": len(values), "Q": q_obs, "p": (1 + hits) / (1 + b), "means": means, "counts": cnts,
            "grand_mean": grand}


def group_mean_intervals(labels: list, values: list, k: int, block: int, b: int, seed: int) -> list:
    gp = GroupPrefix(labels, values, k)
    rng = random.Random(seed)
    draws = [[] for _ in range(k)]
    for _ in range(b):
        s, c = gp.resample(block_starts(len(values), block, rng))
        for j in range(k):
            if c[j]:
                draws[j].append(s[j] / c[j])
    return [[percentile(sorted(d), 0.025), percentile(sorted(d), 0.975)] if d else None for d in draws]


def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m, run, out = len(items), 0.0, {}
    for i, (name, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[name] = run
    return out


# ---------------------------------------------------------------- rules
def last_day_of_month(d: dt.date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def held_fn(test: str, param) -> Callable[[dt.date], bool]:
    """Whether BTC is held over day D (close D-1 to close D)."""
    if test == "S1":
        def jan(d):  # held over (31 Dec close, 31 Jan close] = every day of January
            return d.month == 1
        return jan if param > 0 else (lambda d: not jan(d))
    if test == "S2":
        if param > 0:
            return lambda d: d.month == 4 and 16 <= d.day <= 29
        return lambda d: d.month == 4 and 2 <= d.day <= 15
    if test == "S3":
        return lambda d: d.weekday() == param
    if test == "S4":
        return lambda d: d.month == param
    raise ValueError(test)


def simulate(prices: dict, start: dt.date, end: dt.date, *, held: Optional[Callable] = None,
             mix_w: Optional[float] = None, tax_rate: float = 0.0, side: float = SIDE_COST) -> dict:
    """Daily close-to-close simulation of a 0/1 rule (held) or a constant mix (mix_w).

    NAV base 1 at the close of start-1 before any trade; trades at closes; everything sold at
    the close of `end`. Tax: average cost basis incl. buy cost, losses carried forward.
    """
    st = {"cash": 1.0, "units": 0.0, "basis": 0.0, "carry": 0.0, "tax": 0.0, "cost": 0.0, "trades": 0}

    def trade(target: float, p: float) -> None:
        nav = st["cash"] + st["units"] * p
        want = target * nav - st["units"] * p  # notional to buy (>0) or sell (<0)
        if abs(want) < 1e-12 * max(nav, 1e-12):
            return
        st["trades"] += 1
        if want > 0:
            notional = want / (1 + side)
            fee = notional * side
            st["cash"] -= notional + fee
            st["units"] += notional / p
            st["basis"] += notional + fee
            st["cost"] += fee
        else:
            q = min(st["units"], -want / p)
            proceeds = q * p * (1 - side)
            frac = q / st["units"]
            realised = proceeds - st["basis"] * frac
            st["basis"] -= st["basis"] * frac
            st["units"] -= q
            st["cash"] += proceeds
            st["cost"] += q * p * side
            if realised > 0:
                taxable = max(0.0, realised - st["carry"])
                st["carry"] = max(0.0, st["carry"] - realised)
                t = tax_rate * taxable
                st["cash"] -= t
                st["tax"] += t
            else:
                st["carry"] += -realised

    d0 = start - DAY
    held_days = 0
    if held is not None:
        if held(start):
            trade(1.0, prices[d0])
    else:
        trade(mix_w, prices[d0])
    navs = [(d0, 1.0)]
    for d in days(start, end):
        p = prices[d]
        if held is not None and held(d):
            held_days += 1
        if d == end:
            trade(0.0, p)
        elif held is not None:
            nxt = held(d + DAY)
            if nxt != held(d):
                trade(1.0 if nxt else 0.0, p)
        elif last_day_of_month(d):
            trade(mix_w, p)
        navs.append((d, st["cash"] + st["units"] * p))
    n_days = (end - start).days + 1
    return {"navs": navs, "trades": st["trades"], "tax_paid": st["tax"], "cost_paid": st["cost"],
            "share_held": held_days / n_days if held is not None else mix_w}


def daily_returns(navs: list) -> list:
    return [navs[i][1] / navs[i - 1][1] - 1 for i in range(1, len(navs))]


def max_drawdown(values: list) -> float:
    peak, mdd = -math.inf, 0.0
    for v in values:
        peak = max(peak, v)
        mdd = max(mdd, 1 - v / peak)
    return mdd


def year_returns(navs: list) -> dict:
    out, prev_nav, prev_year = {}, navs[0][1], None
    for i, (d, v) in enumerate(navs[1:], start=1):
        last = i == len(navs) - 1 or navs[i + 1][0].year != d.year
        if last:
            out[str(d.year)] = v / prev_nav - 1
            prev_nav = v
    return out


def summary(sim: dict) -> dict:
    navs = sim["navs"]
    n = len(navs) - 1
    total = navs[-1][1] / navs[0][1] - 1
    years = year_returns(navs)
    return {"total_return": total, "cagr": (1 + total) ** (365.25 / n) - 1 if total > -1 else -1.0,
            "max_drawdown": max_drawdown([v for _, v in navs]), "trades": sim["trades"],
            "trades_per_year": sim["trades"] / (n / 365.25), "share_held": sim["share_held"],
            "tax_paid": sim["tax_paid"], "cost_paid": sim["cost_paid"], "years": years,
            "worst_year": min(years.items(), key=lambda kv: kv[1]) if years else None}


def diff_interval(r_a: list, r_b: list, block: int, b: int, seed: int) -> dict:
    """Annualised log-return difference a - b with a paired block-bootstrap 95% interval."""
    la = [math.log1p(x) for x in r_a]
    lb = [math.log1p(x) for x in r_b]
    dif = [x - y for x, y in zip(la, lb)]
    n = len(dif)
    pre = [0.0]
    for v in dif:
        pre.append(pre[-1] + v)
    rng = random.Random(seed)
    means = []
    for _ in range(b):
        tot = sum(pre[s + k] - pre[s] for s, k in block_starts(n, block, rng))
        means.append(365 * tot / n)
    sm = sorted(means)
    return {"annual_log_diff": 365 * pre[-1] / n, "ci95": [percentile(sm, 0.025), percentile(sm, 0.975)]}


def chance_dd_over(r: list, limit: float, horizon: int, block: int, paths: int, seed: int) -> float:
    """Share of block-bootstrap paths of `horizon` days whose max drawdown exceeds `limit`."""
    rng = random.Random(seed)
    n = len(r)
    hit = 0
    for _ in range(paths):
        nav, peak, bad, filled = 1.0, 1.0, False, 0
        while filled < horizon and not bad:
            s = rng.randint(0, n - block)
            k = min(block, horizon - filled)
            filled += k
            for i in range(s, s + k):
                nav *= 1 + r[i]
                if nav > peak:
                    peak = nav
                elif 1 - nav / peak > limit:
                    bad = True
                    break
        hit += bad
    return hit / paths
