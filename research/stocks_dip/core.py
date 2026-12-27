"""STK-001 engine: pure functions, standard library only. Definitions: docs/prereg/stk-001-plan.json."""
from __future__ import annotations

import bisect
import math
import random

HOLD = 60
MAX_LATE = 5          # trading days a price may be late at entry or exit
SLOT = 0.05
MAX_SLOTS = 20


def pick_factor(split_factor, yahoo_factor, neighbours_agreeing):
    """Share factor of one day. The Yahoo-implied one wins only on a clear, isolated disagreement."""
    if yahoo_factor and neighbours_agreeing >= 6 and abs(split_factor / yahoo_factor - 1) > 0.05:
        return yahoo_factor, True
    return split_factor, False


def space_events(days, gap=60):
    """Keep falls with no kept event in the previous `gap` calendar days."""
    kept = []
    for d in sorted(days):
        if not kept or (d - kept[-1]).days > gap:
            kept.append(d)
    return kept


def classify(items):
    if not items:
        return "no filing"
    return "earnings" if "2.02" in items else "other filing"


def is_officer_or_director(title):
    parts = [p.strip().lower() for p in (title or "").split(",") if p.strip()]
    return any(p not in ("10% owner", "other") for p in parts)


def first_on_or_after(dates, day, calendar, late=MAX_LATE):
    """Index of the first price on/after `day`, at most `late` calendar trading days later, else None."""
    i = bisect.bisect_left(dates, day)
    if i == len(dates):
        return None
    lag = bisect.bisect_left(calendar, dates[i]) - bisect.bisect_left(calendar, day)
    return i if lag <= late else None


def delisting_return(last_close, entry_value_ratio, bankrupt, deal):
    """Return applied to the last price when prices stop before the exit."""
    if last_close < 1 or (bankrupt and entry_value_ratio < 0.5):
        return -1.0
    if deal and entry_value_ratio >= 0.5:
        return 0.0
    return -0.30


def simulate(dates, gross, closes, entry_day, calendar, hold, delist_info):
    """One trade. `gross[i]` is the total-return ratio of row i over row i-1.

    `delist_info(last_day)` gives (bankrupt, deal). Returns None when the trade cannot be judged or entered,
    else a dict with entry, exit, gross return, daily path [(day, ratio)] and the delisting flag.
    """
    i = first_on_or_after(dates, entry_day, calendar)
    if i is None:
        return None
    e = bisect.bisect_left(calendar, dates[i])
    if e + hold >= len(calendar):
        return None
    target = calendar[e + hold]
    j = first_on_or_after(dates, target, calendar)
    path, value = [], 1.0
    if j is not None:
        for k in range(i + 1, j + 1):
            value *= gross[k]
            path.append((dates[k], gross[k]))
        return {"entry": dates[i], "exit": dates[j], "ret": value - 1, "path": path, "delisted": False}
    last = bisect.bisect_right(dates, target) - 1
    for k in range(i + 1, last + 1):
        value *= gross[k]
        path.append((dates[k], gross[k]))
    hit = 1 + delisting_return(closes[last], value, *delist_info(dates[last]))
    after = calendar[min(bisect.bisect_right(calendar, dates[last]), e + hold)]
    path.append((after, hit))
    return {"entry": dates[i], "exit": max(target, after), "ret": value * hit - 1, "path": path, "delisted": True,
            "delist_ret": hit - 1}


def net(ret, cost):
    """Round-trip cost, half at each end."""
    return (1 + ret) * (1 - cost / 2) ** 2 - 1


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def month_bootstrap(items, n=10_000, block=3, seed=1):
    """items: [(entry_day, excess)]. Circular blocks of entry months; one-sided p (centred) and a 95% interval."""
    groups = {}
    for d, x in items:
        groups.setdefault((d.year, d.month), []).append(x)
    if not groups:
        return float("nan"), (float("nan"), float("nan"))
    lo, hi = min(groups), max(groups)
    months, m = [], lo
    while m <= hi:
        g = groups.get(m, [])
        months.append((sum(g), len(g)))
        m = (m[0] + 1, 1) if m[1] == 12 else (m[0], m[1] + 1)
    k, obs, rng, sims = len(months), mean([x for _, x in items]), random.Random(seed), []
    while len(sims) < n:
        s = c = taken = 0
        while taken < k:
            a = rng.randrange(k)
            for t in range(min(block, k - taken)):
                q = months[(a + t) % k]
                s += q[0]
                c += q[1]
            taken += block
        if c:
            sims.append(s / c)
    sims.sort()
    p = (1 + sum(1 for x in sims if x - obs >= obs)) / (n + 1)
    return p, (sims[int(0.025 * n)], sims[int(0.975 * n)])


def holm(ps):
    order, out, run = sorted(ps, key=ps.get), {}, 0.0
    for i, k in enumerate(order):
        run = max(run, min(1.0, (len(order) - i) * ps[k]))
        out[k] = run
    return out


def drop_best(xs, share=0.01):
    k = max(1, int(len(xs) * share))
    return sorted(xs)[:-k]


def sharpe(rets):
    m = mean(rets)
    v = sum((r - m) ** 2 for r in rets) / max(1, len(rets) - 1)
    return m / math.sqrt(v) * math.sqrt(252) if v > 0 else 0.0


def max_drawdown(rets):
    peak = nav = 1.0
    worst = 0.0
    for r in rets:
        nav *= 1 + r
        peak = max(peak, nav)
        worst = max(worst, 1 - nav / peak)
    return worst


def sleeve(trades, calendar, cost):
    """5% of the sleeve per trade, at most 20 at once, idle money in cash. Returns daily returns and exposure."""
    by_entry = {}
    for t in sorted(trades, key=lambda t: (t["entry"], t["s"])):
        by_entry.setdefault(t["entry"], []).append(t)
    cash, live, rets, expo, prev, taken = 1.0, [], [], [], 1.0, 0
    for day in calendar:
        for p in live:
            r = p["moves"].pop(day, None)
            if r is not None:
                p["v"] *= r
        for p in [p for p in live if p["exit"] <= day]:
            cash += p["v"] * (1 - cost / 2)
            live.remove(p)
        nav = cash + sum(p["v"] for p in live)
        for t in by_entry.get(day, []):
            if len(live) < MAX_SLOTS and cash > 0:
                size = min(SLOT * nav, cash)
                cash -= size
                live.append({"v": size * (1 - cost / 2), "exit": t["exit"], "moves": dict(t["path"])})
                taken += 1
        nav = cash + sum(p["v"] for p in live)
        rets.append(nav / prev - 1)
        expo.append(1 - cash / nav)
        prev = nav
    return rets, expo, taken


def after_tax(rets, days, tax, yearly):
    """Final value after tax: yearly on the year's gain (losses carried forward), or once at the end."""
    nav, start, carry = 1.0, 1.0, 0.0
    for i, r in enumerate(rets):
        nav *= 1 + r
        end = i == len(rets) - 1
        if end or (yearly and days[i + 1].year != days[i].year):
            gain = nav - start + carry
            if gain > 0:
                nav -= tax * gain
                carry = 0.0
            else:
                carry = gain
            start = nav
    return nav
