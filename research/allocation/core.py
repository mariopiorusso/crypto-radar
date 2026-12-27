"""DEV-038 engine: passive BTC/ETH/cash portfolios with cost and three tax cases.

Plan: docs/prereg/dev-038-plan.json (PR-DEV038-v1); definitions from
docs/benchmarks/passive-default-v1.json. Pure stdlib. Prices are {symbol: {date: close}}.
Every decision on day D uses only closes up to and including D (targets are constants;
threshold checks use the same-day close, which is the Monday 00:00 UTC price).
"""
from __future__ import annotations

import datetime as dt
import math
import statistics

DAY = dt.timedelta(days=1)
TAX_CASES = ("a", "b", "c")


def daterange(start: dt.date, end: dt.date):
    d = start
    while d <= end:
        yield d
        d += DAY


def is_month_end(d: dt.date) -> bool:
    return (d + DAY).month != d.month


def is_quarter_check(d: dt.date) -> bool:
    """Sunday close before the first Monday of Jan, Apr, Jul, Oct."""
    m = d + DAY
    return d.weekday() == 6 and m.month in (1, 4, 7, 10) and m.day <= 7


def fill_forward(series: dict, start: dt.date, end: dt.date) -> tuple[dict, int]:
    """Carry the last close forward over missing days in [start, end]; return (filled, n_carried)."""
    out, last, carried = {}, None, 0
    prior = [d for d in series if d < start]
    if prior:
        last = series[max(prior)]
    for d in daterange(start, end):
        if d in series and series[d] > 0:
            last = series[d]
        else:
            if last is None:
                raise ValueError(f"no price on or before {d}")
            carried += 1
        out[d] = last
    return out, carried


# ---------------------------------------------------------------- portfolio state

class Book:
    """Holdings with average-cost basis, cash, cost and tax accounting."""

    def __init__(self, assets, cost: float, case: str, rate: float):
        if case not in TAX_CASES:
            raise ValueError(case)
        self.assets = list(assets)
        self.units = {a: 0.0 for a in self.assets}
        self.basis = {a: 0.0 for a in self.assets}
        self.cash = 1.0
        self.cost, self.case, self.rate = cost, case, rate
        self.loss_pool = 0.0
        self.tax_paid = 0.0
        self.cost_paid = 0.0
        self.traded = 0.0          # sum |notional| / NAV-before, total
        self.traded_rebal = 0.0    # same, excluding entry and final sale
        self.trade_dates = []

    def value(self, px: dict) -> float:
        return self.cash + sum(self.units[a] * px[a] for a in self.assets)

    def _plan(self, deltas: dict, px: dict) -> tuple[float, float, float]:
        """(cost, tax, new_loss_pool) of trading `deltas` (notional, + buy / - sell)."""
        cost = self.cost * sum(abs(x) for x in deltas.values())
        gain = 0.0
        for a, x in deltas.items():
            if x < 0 and self.units[a] > 0:
                sold_units = min(-x / px[a], self.units[a])
                proceeds = -x * (1 - self.cost)
                gain += proceeds - self.basis[a] * sold_units / self.units[a]
        tax, pool = 0.0, self.loss_pool
        if self.case == "b" and any(x < 0 for x in deltas.values()):
            if gain < 0:
                pool += -gain
            else:
                use = min(pool, gain)
                pool -= use
                tax = self.rate * (gain - use)
        return cost, tax, pool

    def trade_to(self, weights: dict, px: dict, d: dt.date, kind: str = "rebalance") -> None:
        """Trade so that, after this trade's cost and tax, asset values = weights x NAV-after.

        Fixed-point on NAV-after (cost and tax are small fractions, so it converges fast).
        """
        nav = self.value(px)
        if nav <= 0:
            return
        cur = {a: self.units[a] * px[a] for a in self.assets}
        after = nav
        for _ in range(100):
            deltas = {a: weights.get(a, 0.0) * after - cur[a] for a in self.assets}
            cost, tax, _ = self._plan(deltas, px)
            new_after = nav - cost - tax
            if abs(new_after - after) < 1e-14:
                after = new_after
                break
            after = new_after
        deltas = {a: weights.get(a, 0.0) * after - cur[a] for a in self.assets}
        if kind == "final":  # sell exactly everything
            deltas = {a: -cur[a] for a in self.assets}
        deltas = {a: x for a, x in deltas.items() if abs(x) > 1e-13}
        if not deltas:
            return
        cost, tax, pool = self._plan(deltas, px)
        for a, x in deltas.items():
            if x > 0:
                self.units[a] += x / px[a]
                self.basis[a] += x * (1 + self.cost)
                self.cash -= x * (1 + self.cost)
            else:
                sold_units = min(-x / px[a], self.units[a])
                self.basis[a] -= self.basis[a] * sold_units / self.units[a] if self.units[a] else 0.0
                self.units[a] -= sold_units
                if self.units[a] < 1e-15:
                    self.units[a], self.basis[a] = 0.0, 0.0
                self.cash += -x * (1 - self.cost)
        self.cash -= tax
        self.loss_pool = pool
        self.tax_paid += tax
        self.cost_paid += cost
        frac = sum(abs(x) for x in deltas.values()) / nav
        self.traded += frac
        if kind == "rebalance":
            self.traded_rebal += frac
        self.trade_dates.append((d, kind))


# ---------------------------------------------------------------- simulation

def simulate(prices: dict, targets: dict, entry: dt.date, end: dt.date, *, rule: str = "none",
             band: tuple | None = None, cost: float = 0.0015, case: str = "a", rate: float = 0.26,
             p4: dict | None = None) -> dict:
    """Daily NAV path of a passive portfolio.

    targets: {asset: weight}, weights sum <= 1, remainder cash at 0%.
    rule: 'none' | 'quarterly' | 'threshold' | 'monthly'.
    band: (lo, hi) for the BTC weight in 'threshold'.
    p4: {'exit_frac': 0.70, 'reentry_mult': 1.20, 'shadow': 'BTC'} drawdown rule on top.
    """
    assets = [a for a in targets if targets[a] > 0]
    days = list(daterange(entry, end))
    for a in assets:
        miss = [d for d in days if d not in prices[a]]
        if miss:
            raise ValueError(f"{a}: missing price on {len(miss)} day(s), first {miss[0]}")
    if not targets or sum(targets.values()) <= 0:  # P5 cash
        navs = [(d, 1.0) for d in days]
        return {"navs": navs, "pre_tax_final": 1.0, "final": 1.0, "tax_paid": 0.0, "cost_paid": 0.0,
                "traded": 0.0, "traded_rebal": 0.0, "trade_dates": [], "p4_events": []}
    book = Book(assets, cost, case, rate)
    px = lambda d: {a: prices[a][d] for a in assets}
    book.trade_to(targets, px(entry), entry, kind="entry")
    navs = [(entry, book.value(px(entry)))]
    invested = True
    peak = navs[0][1]
    shadow_min = None
    p4_events = []
    for d in days[1:]:
        p = px(d)
        if d == end:
            book.trade_to({}, p, d, kind="final")
            navs.append((d, book.value(p)))
            break
        if p4 is not None:
            nav = book.value(p)
            if invested:
                peak = max(peak, nav)
                if d.weekday() == 6 and nav <= p4["exit_frac"] * peak:
                    book.trade_to({}, p, d, kind="rebalance")
                    invested = False
                    shadow_min = prices[p4["shadow"]][d]
                    p4_events.append({"date": d.isoformat(), "event": "exit", "nav_before": nav,
                                      "peak": peak})
            elif d.weekday() == 6:
                s = prices[p4["shadow"]][d]
                if s >= p4["reentry_mult"] * shadow_min:
                    book.trade_to(targets, p, d, kind="rebalance")
                    invested = True
                    peak = book.value(p)
                    p4_events.append({"date": d.isoformat(), "event": "re-entry", "nav_after": peak,
                                      "shadow_min": shadow_min})
                else:
                    shadow_min = min(shadow_min, s)
        elif rule == "quarterly" and is_quarter_check(d):
            book.trade_to(targets, p, d)
        elif rule == "monthly" and is_month_end(d):
            book.trade_to(targets, p, d)
        elif rule == "threshold" and d.weekday() == 6:
            nav = book.value(p)
            wb = book.units["BTC"] * p["BTC"] / nav
            if wb < band[0] or wb > band[1]:
                book.trade_to(targets, p, d)
        navs.append((d, book.value(p)))
    pre_tax_final = navs[-1][1]
    final = pre_tax_final
    if case == "c":
        tax = rate * max(0.0, pre_tax_final - 1.0)
        final -= tax
        book.tax_paid += tax
    return {"navs": navs, "pre_tax_final": pre_tax_final, "final": final, "tax_paid": book.tax_paid,
            "cost_paid": book.cost_paid, "traded": book.traded, "traded_rebal": book.traded_rebal,
            "trade_dates": book.trade_dates, "p4_events": p4_events}


# ---------------------------------------------------------------- metrics

def cagr(final: float, entry: dt.date, end: dt.date) -> float:
    return final ** (365.25 / (end - entry).days) - 1 if final > 0 else -1.0


def drawdown(navs: list) -> dict:
    peak, peak_d = 1.0, navs[0][0]
    mdd, mp, mt = 0.0, navs[0][0], navs[0][0]
    for d, v in navs:
        if v > peak:
            peak, peak_d = v, d
        dd = v / peak - 1
        if dd < mdd:
            mdd, mp, mt = dd, peak_d, d
    return {"max_drawdown": mdd, "mdd_peak_day": mp.isoformat(), "mdd_trough_day": mt.isoformat()}


def worst_12m(navs: list) -> dict:
    by_day = dict(navs)
    entry = navs[0][0]
    w, wd = None, None
    for d, v in navs:
        prev = d - 365 * DAY
        if prev >= entry and prev in by_day:
            r = v / by_day[prev] - 1
            if w is None or r < w:
                w, wd = r, d
    return {"worst_12m": w, "worst_12m_end_day": wd.isoformat() if wd else None}


def weekly_returns(navs: list) -> list:
    sundays = [v for d, v in navs if d.weekday() == 6]
    return [b / a - 1 for a, b in zip(sundays, sundays[1:])]


def vol_sharpe(navs: list) -> dict:
    r = weekly_returns(navs)
    if len(r) < 2:
        return {"volatility": 0.0, "sharpe": 0.0, "weeks": len(r)}
    sd = statistics.stdev(r)
    if sd < 1e-15:
        return {"volatility": 0.0, "sharpe": 0.0, "weeks": len(r)}
    return {"volatility": sd * math.sqrt(52), "sharpe": statistics.fmean(r) / sd * math.sqrt(52),
            "weeks": len(r)}


def summarize(sims: dict, entry: dt.date, end: dt.date) -> dict:
    """sims: {'a': sim, 'b': sim, 'c': sim}. Path metrics from case a."""
    a = sims["a"]
    years = (end - entry).days / 365.25
    out = {"entry_day": entry.isoformat(), "end_day": end.isoformat()}
    for k in TAX_CASES:
        out[f"final_nav_{k}"] = sims[k]["final"]
        out[f"cagr_{k}"] = cagr(sims[k]["final"], entry, end)
        out[f"tax_paid_{k}"] = sims[k]["tax_paid"]
    out.update(vol_sharpe(a["navs"]))
    out.update(drawdown(a["navs"]))
    out.update(worst_12m(a["navs"]))
    out["max_drawdown_case_b"] = drawdown(sims["b"]["navs"])["max_drawdown"]
    reb_dates = sorted({d for d, k in a["trade_dates"] if k == "rebalance"})
    all_dates = sorted({d for d, _ in a["trade_dates"]})
    out["turnover_per_year_total"] = a["traded"] / years
    out["turnover_per_year_rebalance"] = a["traded_rebal"] / years
    out["actions_per_year"] = len(reb_dates) / years
    out["rebalance_dates"] = len(reb_dates)
    out["trade_dates_total"] = len(all_dates)
    out["cost_paid_a"] = a["cost_paid"]
    if a["p4_events"]:
        out["p4_events"] = a["p4_events"]
    return out


def largest_within(rows: list, limit: float):
    ok = [r["share"] for r in rows if r["max_drawdown"] >= -limit - 1e-12]
    return max(ok) if ok else None
