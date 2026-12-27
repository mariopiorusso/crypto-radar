"""DEV-039 engine (plan docs/prereg/dev-039-plan.json, PR-DEV039-v1). Pure stdlib.

Two parts:
  * moving block bootstrap of weekly returns -> drawdown distribution of small crypto shares
  * real-history simulator: DEV-038 Book (cost, flat-rate tax with loss carry-forward) plus
    five rebalance rules and optional interest on cash from a bill-rate series
"""
from __future__ import annotations

import datetime as dt
import math
import random
import statistics

from research.allocation import core as alloc

DAY = dt.timedelta(days=1)


# ---------------------------------------------------------------- weekly data

def sunday_closes(closes: dict, first: dt.date, last: dt.date) -> list:
    """Closes on every Sunday in [first, last], last close carried forward over gaps."""
    if first.weekday() != 6 or last.weekday() != 6:
        raise ValueError("first and last must be Sundays")
    filled, _ = alloc.fill_forward(closes, first, last)
    out, d = [], first
    while d <= last:
        out.append(filled[d])
        d += 7 * DAY
    return out


def simple_returns(px: list) -> list:
    return [b / a - 1 for a, b in zip(px, px[1:])]


# ---------------------------------------------------------------- bootstrap

def block_path(rng: random.Random, n: int, block: int, weeks: int) -> list:
    """Indices 0..n-1 of one moving-block path (non-circular, last block truncated)."""
    if n < block:
        raise ValueError("fewer returns than one block")
    idx = []
    while len(idx) < weeks:
        s = rng.randrange(0, n - block + 1)
        idx.extend(range(s, s + block))
    return idx[:weeks]


def path_drawdown(rets: dict, idx: list, targets: dict, cost: float, every: int) -> tuple[float, float]:
    """(max drawdown depth >= 0, final NAV) of one weekly path.

    rets: {asset: [weekly returns]}; idx: week indices; targets: {asset: weight}, rest is cash at 0%.
    Entry buys the targets paying `cost` per side; after weeks every, 2*every, ... trade back.
    """
    assets = list(targets)
    w = [targets[a] for a in assets]
    r = [rets[a] for a in assets]
    share = sum(w)
    nav = 1.0 / (1.0 + cost * share)               # entry: N = 1 - cost * share * N
    vals = [wi * nav for wi in w]
    cash = nav - sum(vals)
    peak, mdd = 1.0, 1.0 - nav
    for k, i in enumerate(idx, start=1):
        for j in range(len(assets)):
            vals[j] *= 1.0 + r[j][i]
        nav = cash + sum(vals)
        if nav > peak:
            peak = nav
        dd = 1.0 - nav / peak
        if dd > mdd:
            mdd = dd
        if k % every == 0 and k < len(idx):
            after = nav
            for _ in range(4):                    # fixed point: after = nav - cost * traded
                after = nav - cost * sum(abs(wi * after - v) for wi, v in zip(w, vals))
            vals = [wi * after for wi in w]
            nav = after
            cash = nav - sum(vals)
            # the post-trade NAV is the same week's NAV minus cost; count it for drawdown
            dd = 1.0 - nav / peak
            if dd > mdd:
                mdd = dd
    return mdd, nav


def nearest_rank(sorted_vals: list, q: float) -> float:
    return sorted_vals[max(0, math.ceil(q * len(sorted_vals)) - 1)]


def summarize_dd(dds: list, finals: list, thresholds) -> dict:
    s = sorted(dds)
    n = len(s)
    out = {f"p_dd_gt_{round(t * 100)}": sum(1 for x in s if x > t) / n for t in thresholds}
    out.update({"median_dd": statistics.median(s), "p95_dd": nearest_rank(s, 0.95),
                "worst_dd": s[-1], "mean_final_nav": statistics.fmean(finals), "paths": n})
    return out


def run_bootstrap(rets: dict, mixes: dict, shares: list, *, paths: int, block: int, weeks: int,
                  seed: int, cost: float, every: int, thresholds) -> dict:
    """{mix: [{share, ...summary}]} with common random paths across all mixes and shares."""
    n = min(len(v) for v in rets.values())
    rng = random.Random(seed)
    combos = [(m, s) for m in mixes for s in shares]
    dds = {c: [] for c in combos}
    fin = {c: [] for c in combos}
    for _ in range(paths):
        idx = block_path(rng, n, block, weeks)
        for m, s in combos:
            t = {a: s * w for a, w in mixes[m].items()}
            dd, f = path_drawdown(rets, idx, t, cost, every)
            dds[(m, s)].append(dd)
            fin[(m, s)].append(f)
    return {m: [{"share": s, **summarize_dd(dds[(m, s)], fin[(m, s)], thresholds)} for s in shares]
            for m in mixes}


def largest_share(rows: list, threshold: float = 0.30, chance: float = 0.05):
    key = f"p_dd_gt_{round(threshold * 100)}"
    ok = [r["share"] for r in rows if r[key] <= chance]
    if not ok:
        return "NONE"
    best = max(ok)
    if best >= max(r["share"] for r in rows):
        return f"at least {best:.2f} (grid max)"
    return best


# ---------------------------------------------------------------- real history

def is_year_end(d: dt.date) -> bool:
    return d.month == 12 and d.day == 31


def simulate(prices: dict, targets: dict, entry: dt.date, end: dt.date, *, rule: str, cost: float,
             case: str, rate: float, bill_before=None) -> dict:
    """Daily path of a passive portfolio. rule: none|monthly|quarterly|yearly|drift_quarter.

    bill_before(d) -> percent rate published strictly before d, or None for 0% cash.
    Interest for day d is credited at the close of d on the cash held since the close of d-1,
    before any trade of that day. In case 'b' interest is taxed at `rate` the same day.
    """
    assets = [a for a in targets if targets[a] > 0]
    share = sum(targets[a] for a in assets)
    days = list(alloc.daterange(entry, end))
    book = alloc.Book(assets, cost, case, rate)
    px = lambda d: {a: prices[a][d] for a in assets}
    book.trade_to(targets, px(entry), entry, kind="entry")
    p0 = px(entry)
    navs = [(entry, book.value(p0))]
    max_share = sum(book.units[a] * p0[a] for a in assets) / navs[0][1]
    int_gross = int_tax = 0.0
    for d in days[1:]:
        p = px(d)
        if bill_before is not None and book.cash > 0:
            i = book.cash * bill_before(d) / 100.0 / 365.0
            book.cash += i
            int_gross += i
            if case == "b":
                t = rate * i
                book.cash -= t
                int_tax += t
        if d == end:
            book.trade_to({}, p, d, kind="final")
            navs.append((d, book.value(p)))
            break
        do = False
        if rule == "monthly":
            do = alloc.is_month_end(d)
        elif rule == "quarterly":
            do = alloc.is_quarter_check(d)
        elif rule == "yearly":
            do = is_year_end(d)
        elif rule == "drift_quarter":
            nav = book.value(p)
            cs = sum(book.units[a] * p[a] for a in assets) / nav
            do = cs < 0.75 * share or cs > 1.25 * share
        elif rule != "none":
            raise ValueError(rule)
        if do:
            book.trade_to(targets, p, d)
        nav = book.value(p)
        navs.append((d, nav))
        max_share = max(max_share, sum(book.units[a] * p[a] for a in assets) / nav)
    return {"navs": navs, "final": navs[-1][1], "tax_paid_gains": book.tax_paid, "tax_paid_interest": int_tax,
            "cost_paid": book.cost_paid, "traded_rebal": book.traded_rebal, "trade_dates": book.trade_dates,
            "interest_gross": int_gross, "interest_net": int_gross - int_tax, "max_crypto_share": max_share}


def sunday_drawdown(navs: list) -> float:
    return alloc.drawdown([(d, v) for d, v in navs if d.weekday() == 6] or navs[:1])["max_drawdown"]


def row_metrics(sims: dict, entry: dt.date, end: dt.date) -> dict:
    """sims: {'a': sim, 'b': sim}. Path metrics from case a (before tax)."""
    a, b = sims["a"], sims["b"]
    years = (end - entry).days / 365.25
    reb = sorted({d for d, k in a["trade_dates"] if k == "rebalance"})
    out = {}
    for k, s in (("before_tax", a), ("after_tax", b)):
        gain = s["final"] - 1.0
        out[k] = {"final_nav": s["final"], "cagr": alloc.cagr(s["final"], entry, end),
                  "tax_paid": s["tax_paid_gains"] + s["tax_paid_interest"],
                  "tax_on_gains": s["tax_paid_gains"], "tax_on_interest": s["tax_paid_interest"],
                  "cash_part": s["interest_net"], "crypto_part": gain - s["interest_net"],
                  "max_drawdown_daily": alloc.drawdown(s["navs"])["max_drawdown"]}
    dd = alloc.drawdown(a["navs"])
    out.update({"max_drawdown_daily": dd["max_drawdown"], "mdd_peak_day": dd["mdd_peak_day"],
                "mdd_trough_day": dd["mdd_trough_day"], "max_drawdown_sunday": sunday_drawdown(a["navs"]),
                "max_crypto_share": a["max_crypto_share"], "rebalances": len(reb),
                "trades_per_year": len(reb) / years, "turnover_per_year": a["traded_rebal"] / years,
                "cost_paid": a["cost_paid"]})
    return out
