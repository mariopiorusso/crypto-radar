"""DEV-036 engine: volatility-scaled BTC exposure (docs/prereg/dev-036-plan.json, PR-DEV036-v1).

Pure functions (stdlib only). Days are datetime.date objects; prices are dicts keyed by date.
Causality: the decision on Monday D uses target(S) with S = D - 1 day, which reads prices <= P(S) only.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import random
import statistics
from typing import Callable

DAY = dt.timedelta(days=1)
VOL_WINDOW = 30
MEDIAN_WINDOW = 365
BAND = 0.10
BOOT_BLOCK, BOOT_B, BOOT_SEED = 30, 2000, 20261214


def daterange(start: dt.date, end: dt.date):
    d = start
    while d <= end:
        yield d
        d += DAY


def load_api_prices(path) -> dict:
    rows = json.loads(open(path, encoding="utf-8").read())["data"]
    return {dt.date.fromisoformat(r["time"][:10]): float(r["PriceUSD"]) for r in rows
            if r.get("PriceUSD") not in (None, "")}


# ---------------------------------------------------------------- signal
class Signal:
    """V(d), M(d) and target(d) per the plan, computed lazily from prices <= d only."""

    def __init__(self, prices: dict):
        self.p = prices
        self._v: dict = {}

    def logret(self, d: dt.date):
        a, b = self.p.get(d), self.p.get(d - DAY)
        if a is None or b is None:
            return None
        return math.log(a / b)

    def V(self, d: dt.date):
        if d not in self._v:
            rs = [self.logret(d - k * DAY) for k in range(VOL_WINDOW)]
            self._v[d] = None if any(x is None for x in rs) else statistics.stdev(rs) * math.sqrt(365)
        return self._v[d]

    def M(self, d: dt.date):
        vs = [self.V(d - j * DAY) for j in range(1, MEDIAN_WINDOW + 1)]
        if any(v is None for v in vs):
            return None
        return statistics.median(vs)

    def target(self, d: dt.date):
        v, m = self.V(d), self.M(d)
        if v is None or m is None:
            return None
        return 1.0 if v == 0 else min(1.0, m / v)


# ---------------------------------------------------------------- simulation
def simulate(prices: dict, start: dt.date, end: dt.date, cost: float,
             target_of: Callable[[dt.date], float], band: float = BAND) -> dict:
    """Weekly Monday decisions with a band on the drifted weight; starts in cash on `start` (a Monday).

    Returns daily returns, start-of-day weights (after any trade), and the trade list.
    target_of(S) must use only prices <= S (S = the Sunday before the Monday decision).
    """
    if start.weekday() != 0:
        raise ValueError("window must start on a Monday")
    w = 0.0
    days, rets, weights, trades, targets = [], [], [], [], []
    for d in daterange(start, end):
        a, b = prices.get(d), prices.get(d - DAY)
        if a is None or b is None:
            raise ValueError(f"missing price around {d}")
        factor = 1.0
        if d.weekday() == 0:
            s = d - DAY
            tgt = target_of(s)
            if tgt is None:
                raise ValueError(f"target undefined on {s}")
            targets.append((d, tgt, w))
            if abs(tgt - w) >= band - 1e-12:
                factor = 1.0 - cost * abs(tgt - w)
                trades.append({"day": d.isoformat(), "w_pre": w, "w_new": tgt, "traded": abs(tgt - w)})
                w = tgt
        r = a / b - 1
        days.append(d)
        weights.append(w)
        rets.append((1 + w * r) * factor - 1)
        g = 1 + w * r
        w = w * (1 + r) / g if g > 0 else 0.0
    return {"days": days, "rets": rets, "weights": weights, "trades": trades, "targets": targets,
            "end_weight": w}


def avg_exposure(sim: dict, lo: dt.date | None = None, hi: dt.date | None = None) -> float:
    ws = [w for d, w in zip(sim["days"], sim["weights"]) if (lo is None or d >= lo) and (hi is None or d <= hi)]
    return sum(ws) / len(ws)


def turnover(sim: dict, lo: dt.date | None = None, hi: dt.date | None = None) -> tuple[float, int]:
    ts = [t for t in sim["trades"] if (lo is None or t["day"] >= lo.isoformat())
          and (hi is None or t["day"] <= hi.isoformat())]
    return sum(t["traded"] for t in ts), len(ts)


# ---------------------------------------------------------------- metrics
def net_return(rets) -> float:
    e = 1.0
    for x in rets:
        e *= 1 + x
    return e - 1


def sharpe(rets) -> float:
    """mean / stdev(ddof=1) * sqrt(365); fast float version of the DEV-023 definition."""
    n = len(rets)
    if n < 2:
        return 0.0
    m = math.fsum(rets) / n
    var = math.fsum((x - m) ** 2 for x in rets) / (n - 1)
    return 0.0 if var <= 0 else m / math.sqrt(var) * math.sqrt(365)


def max_drawdown(rets) -> float:
    e, peak, mdd = 1.0, 1.0, 0.0
    for x in rets:
        e *= 1 + x
        peak = max(peak, e)
        mdd = min(mdd, e / peak - 1)
    return mdd


def summary(rets) -> dict:
    return {"net_return": net_return(rets), "sharpe": sharpe(rets), "max_drawdown": max_drawdown(rets),
            "days": len(rets)}


def bootstrap_p(a: list[float], b: list[float], block: int = BOOT_BLOCK, nb: int = BOOT_B,
                seed: int = BOOT_SEED) -> float:
    """One-sided paired circular block bootstrap p for Sharpe(a) - Sharpe(b) <= 0 (DEV-023 index scheme)."""
    n = len(a)
    rng = random.Random(seed)
    nblocks = math.ceil(n / block)
    le = 0
    for _ in range(nb):
        idx = []
        for _ in range(nblocks):
            s = rng.randrange(n)
            idx.extend((s + k) % n for k in range(block))
        idx = idx[:n]
        if sharpe([a[i] for i in idx]) - sharpe([b[i] for i in idx]) <= 0:
            le += 1
    return (1 + le) / (nb + 1)


# ---------------------------------------------------------------- verdict
def window_checks(rule: dict, hold: dict, const: dict, p_const: float | None, require_p: bool) -> dict:
    c = {"S1_sharpe_vs_hold": rule["sharpe"] > hold["sharpe"],
         "S2_sharpe_vs_const": rule["sharpe"] > const["sharpe"],
         "D1_mdd_10pct_shallower_than_const": abs(rule["max_drawdown"]) <= 0.90 * abs(const["max_drawdown"])}
    if require_p:
        c["P1_bootstrap_p_lt_0.05"] = p_const is not None and p_const < 0.05
    c["window_pass"] = all(c.values())
    return c


def overall_verdict(deciding_pass: bool, replication_pass: bool) -> str:
    if deciding_pass and replication_pass:
        return "PASS"
    if deciding_pass or replication_pass:
        return "INCONCLUSIVE"
    return "FAIL"


# ---------------------------------------------------------------- DEV-025 beat rule
def nav(rets) -> list[float]:
    e, out = 1.0, []
    for x in rets:
        e *= 1 + x
        out.append(e)
    return out


def weekly_sharpe(days, navs) -> float:
    """Sunday-close to Sunday-close weekly returns; partial edge weeks dropped; sqrt(52)."""
    sun = [v for d, v in zip(days, navs) if d.weekday() == 6]
    w = [y / x - 1 for x, y in zip(sun, sun[1:])]
    if len(w) < 2:
        return 0.0
    sd = statistics.stdev(w)
    return 0.0 if sd == 0 else statistics.fmean(w) / sd * math.sqrt(52)


def beat_metrics(days, rets) -> dict:
    n = nav(rets)
    cal = (days[-1] - days[0]).days + 1
    return {"net_return": n[-1] - 1, "cagr": n[-1] ** (365.25 / cal) - 1 if n[-1] > 0 else -1.0,
            "sharpe_weekly": weekly_sharpe(days, n), "max_drawdown": max_drawdown(rets)}


def pb1_returns(prices: dict, days, side: float = 0.0015) -> list[float]:
    out = [prices[d] / prices[d - DAY] - 1 for d in days]
    out[0] = (1 + out[0]) * (1 - side) - 1
    out[-1] = (1 + out[-1]) * (1 - side) - 1
    return out


def with_exit(sim: dict, cost: float) -> list[float]:
    """Rule returns plus a final exit cost on the weight held at the window end (after drift)."""
    out = list(sim["rets"])
    out[-1] = (1 + out[-1]) * (1 - cost * sim["end_weight"]) - 1
    return out


def beat_rule(sim: dict, prices: dict, years: dict, cost: float, min_years: int) -> dict:
    days = sim["days"]
    srets = with_exit(sim, cost)
    prets = pb1_returns(prices, days)
    s, p = beat_metrics(days, srets), beat_metrics(days, prets)
    per_year, n_better = {}, 0
    for y, (lo, hi) in years.items():
        idx = [i for i, d in enumerate(days) if lo <= d <= hi]
        yd = [days[i] for i in idx]
        ss = weekly_sharpe(yd, nav([srets[i] for i in idx]))
        ps = weekly_sharpe(yd, nav([prets[i] for i in idx]))
        per_year[y] = {"rule_sharpe_weekly": ss, "pb1_sharpe_weekly": ps, "sharpe_better": ss > ps}
        n_better += ss > ps
    checks = {"a_cagr": s["cagr"] > p["cagr"], "b_sharpe": s["sharpe_weekly"] > p["sharpe_weekly"],
              "c_drawdown": s["max_drawdown"] >= p["max_drawdown"],
              "d_years": n_better >= 3 and n_better >= min_years}
    return {"rule": s, "pb1": p, "p5_cash": {"net_return": 0.0, "cagr": 0.0, "sharpe_weekly": 0.0, "max_drawdown": 0.0},
            "per_year": per_year, "years_counted": len(years), "years_sharpe_better": n_better,
            "years_required": max(3, min_years), "literal_at_least_3": n_better >= 3,
            "checks": checks, "beats_pb1": all(checks.values()), "tax_case": "a (no tax) only; provisional"}
