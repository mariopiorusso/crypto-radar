"""DEV-037 engine: constant BTC/cash mixes, monthly rebalance (docs/prereg/dev-037-plan.json, PR-DEV037-v1).

Descriptive only. Pure stdlib functions; prices are dicts keyed by datetime.date.
The target weight is a constant, so no decision uses any future price.
"""
from __future__ import annotations

import datetime as dt
import math
import statistics

DAY = dt.timedelta(days=1)


def daterange(start: dt.date, end: dt.date):
    d = start
    while d <= end:
        yield d
        d += DAY


def is_month_end(d: dt.date) -> bool:
    return (d + DAY).month != d.month


def simulate(prices: dict, w: float, entry: dt.date, end: dt.date, cost: float = 0.002) -> dict:
    """Daily NAV path of a constant-weight BTC/cash mix.

    Buy w at entry-day price, rebalance at every month-end price, sell all at end-day price.
    Cost is `cost` x amount traded, paid from cash. Cash earns 0%.
    """
    if not 0 < w <= 1:
        raise ValueError("w must be in (0, 1]")
    days = list(daterange(entry, end))
    missing = [d for d in days if d not in prices or prices[d] <= 0]
    if missing:
        raise ValueError(f"missing or non-positive price on {len(missing)} day(s), first {missing[0]}")
    p0 = prices[entry]
    buy = w * 1.0
    units = buy / p0
    cash = 1.0 - buy - cost * buy
    traded, paid, trades = buy, cost * buy, 1
    navs = [(entry, units * p0 + cash)]
    for d in days[1:]:
        p = prices[d]
        nav = units * p + cash
        if d == end:
            sell = units * p
            cash += sell - cost * sell
            traded, paid, trades = traded + sell, paid + cost * sell, trades + 1
            units = 0.0
            nav = cash
        elif is_month_end(d):
            delta = w * nav - units * p  # >0 buy, <0 sell
            if abs(delta) > 1e-15:
                # trade so that post-cost weight is w of post-cost NAV (closed form)
                c = cost if delta > 0 else -cost
                # NAV after = nav - cost*|x|; want units*p + x = w*(nav - cost*|x|) -> x = (w*nav - v)/(1 + w*c)
                x = (w * nav - units * p) / (1 + w * c)
                units += x / p
                cash -= x + cost * abs(x)
                traded, paid, trades = traded + abs(x), paid + cost * abs(x), trades + 1
                nav = units * p + cash
        navs.append((d, nav))
    return {"w": w, "navs": navs, "traded": traded, "cost_paid": paid, "trades": trades}


def metrics(navs: list, start_nav: float = 1.0) -> dict:
    entry, end = navs[0][0], navs[-1][0]
    span = (end - entry).days
    final = navs[-1][1]
    cagr = (final / start_nav) ** (365.25 / span) - 1
    peak, peak_d = start_nav, entry
    mdd, mdd_peak, mdd_trough = 0.0, entry, entry
    for d, v in navs:
        if v > peak:
            peak, peak_d = v, d
        dd = v / peak - 1
        if dd < mdd:
            mdd, mdd_peak, mdd_trough = dd, peak_d, d
    by_day = dict(navs)
    worst12, worst12_end = None, None
    for d, v in navs:
        prev = d - 365 * DAY
        if prev >= entry and prev in by_day:
            r = v / by_day[prev] - 1
            if worst12 is None or r < worst12:
                worst12, worst12_end = r, d
    rets = [b[1] / a[1] - 1 for a, b in zip(navs, navs[1:])]
    vol = statistics.stdev(rets) * math.sqrt(365) if len(rets) > 1 else 0.0
    return {"entry_day": entry.isoformat(), "end_day": end.isoformat(), "final_nav": final, "cagr": cagr,
            "max_drawdown": mdd, "mdd_peak_day": mdd_peak.isoformat(), "mdd_trough_day": mdd_trough.isoformat(),
            "worst_12m": worst12, "worst_12m_end_day": worst12_end.isoformat() if worst12_end else None,
            "ann_vol": vol}


def largest_within(rows: list, limit: float):
    """Largest weight whose max drawdown stayed within -limit; None if no weight did."""
    ok = [r["w"] for r in rows if r["max_drawdown"] >= -limit - 1e-12]
    return max(ok) if ok else None
