"""DEV-032 R4 features, spells and DEV-025 beat-rule metrics (stdlib only).

Implements docs/prereg/dev-032-plan.json (PR-DEV032-v1). State machine, returns, metrics,
bootstrap and Holm are reused from research/regime_filter/core.py (DEV-023).
"""
from __future__ import annotations

import datetime as dt
import math
import statistics
from typing import Optional

from research.regime_filter import core as rf

DAY = rf.DAY
ON, OFF = rf.ON, rf.OFF
Z_THRESHOLD = 2.0
WINDOW = 7
HISTORY = 365
MIN_HISTORY = 330


def s7_series(inflow: dict, outflow: dict) -> dict:
    """S7(d) = sum of NF over d-6..d; only days with all 7 NF values."""
    nf = {d: inflow[d] - outflow[d] for d in inflow if d in outflow}
    out = {}
    for d in nf:
        vals = [nf.get(d - k * DAY) for k in range(WINDOW)]
        if all(v is not None for v in vals):
            out[d] = sum(vals)
    return out


def z_series(s7: dict) -> dict:
    """Z(d) vs the previous 365 S7 values (excluding d), ddof=1; needs >= 330 defined, sd > 0."""
    out = {}
    for d in s7:
        h = [s7.get(d - j * DAY) for j in range(1, HISTORY + 1)]
        h = [v for v in h if v is not None]
        if len(h) < MIN_HISTORY:
            continue
        sd = statistics.stdev(h)
        if sd == 0:
            continue
        out[d] = (s7[d] - statistics.fmean(h)) / sd
    return out


def raw_r4(z: dict, lag: int):
    """Decision on day D uses Z(D - lag) only."""
    def f(d: dt.date) -> Optional[str]:
        v = z.get(d - lag * DAY)
        return None if v is None else (OFF if v > Z_THRESHOLD else ON)
    return f


def off_spells(states: dict, start: dt.date, end: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Maximal OFF runs intersecting [start, end]; a spell running at `start` is extended back to its real start."""
    spells, cur = [], None
    for d in rf.daterange(start, end):
        if states[d] == OFF and cur is None:
            cur = d
            while cur - DAY in states and states[cur - DAY] == OFF:
                cur -= DAY
        if states[d] == ON and cur is not None:
            spells.append((cur, d - DAY))
            cur = None
    if cur is not None:
        e = end
        spells.append((cur, e))
    return spells


def spell_detail(spells, close: dict, z: dict, lag: int, test_end: dt.date) -> list[dict]:
    out = []
    for a, b in spells:
        c0, c1 = close.get(a - DAY), close.get(b)
        path = [close[d] for d in rf.daterange(a - DAY, b) if d in close]
        peak, mdd = path[0] if path else None, 0.0
        for p in path:
            peak = max(peak, p)
            mdd = min(mdd, p / peak - 1)
        after_end = b + 30 * DAY
        c_after = close.get(after_end) if after_end <= test_end else None
        out.append({"first_off_day": a.isoformat(), "last_off_day": b.isoformat(), "days": (b - a).days + 1,
                    "trigger_z": z.get(a - lag * DAY),
                    "btc_return_during_spell": (c1 / c0 - 1) if c0 and c1 else None,
                    "btc_max_drawdown_during_spell": mdd,
                    "btc_return_30d_after_spell": (c_after / c1 - 1) if c_after and c1 else None,
                    "after_30d_note": None if c_after else "30 days after the spell end fall outside the evaluated period"})
    return out


# ------------------------------------------------- DEV-025 beat rule (PB1) metrics
def nav(rets: list[float]) -> list[float]:
    e, out = 1.0, []
    for x in rets:
        e *= 1 + x
        out.append(e)
    return out


def weekly_sharpe(days: list[dt.date], navs: list[float]) -> float:
    """Sunday-close to Sunday-close weekly returns; partial edge weeks dropped; sqrt(52)."""
    sun = [v for d, v in zip(days, navs) if d.weekday() == 6]
    w = [b / a - 1 for a, b in zip(sun, sun[1:])]
    if len(w) < 2:
        return 0.0
    sd = statistics.stdev(w)
    return 0.0 if sd == 0 else statistics.fmean(w) / sd * math.sqrt(52)


def beat_metrics(days: list[dt.date], rets: list[float]) -> dict:
    n = nav(rets)
    cal = (days[-1] - days[0]).days + 1
    final = n[-1]
    return {"net_return": final - 1, "cagr": final ** (365.25 / cal) - 1 if final > 0 else -1.0,
            "sharpe_weekly": weekly_sharpe(days, n), "max_drawdown": rf.max_drawdown(rets)}


def pb1_returns(r: dict, start: dt.date, end: dt.date, side: float = 0.0015) -> list[float]:
    out = [r[d] for d in rf.daterange(start, end)]
    out[0] = (1 + out[0]) * (1 - side) - 1
    out[-1] = (1 + out[-1]) * (1 - side) - 1
    return out


def strategy_with_exit(states: dict, r: dict, start: dt.date, end: dt.date, cost: float) -> list[float]:
    out = rf.strategy_returns(states, r, start, end, cost)
    if states[end] == ON:
        out[-1] = (1 + out[-1]) * (1 - cost) - 1
    return out


def beat_rule(states: dict, r: dict, start: dt.date, end: dt.date, years: dict, cost: float) -> dict:
    days = list(rf.daterange(start, end))
    s = beat_metrics(days, strategy_with_exit(states, r, start, end, cost))
    p = beat_metrics(days, pb1_returns(r, start, end))
    per_year = {}
    for y, (ys, ye) in years.items():
        yd = list(rf.daterange(ys, ye))
        ss = weekly_sharpe(yd, nav(strategy_with_exit(states, r, ys, ye, cost)))
        ps = weekly_sharpe(yd, nav(pb1_returns(r, ys, ye)))
        per_year[y] = {"strategy_sharpe_weekly": ss, "pb1_sharpe_weekly": ps, "sharpe_better": ss > ps}
    n_better = sum(v["sharpe_better"] for v in per_year.values())
    checks = {"a_cagr": s["cagr"] > p["cagr"], "b_sharpe": s["sharpe_weekly"] > p["sharpe_weekly"],
              "c_drawdown": s["max_drawdown"] >= p["max_drawdown"], "d_years": n_better >= 3}
    return {"strategy": s, "pb1": p, "p5_cash": {"net_return": 0.0, "cagr": 0.0, "sharpe_weekly": 0.0,
                                                  "max_drawdown": 0.0},
            "per_year": per_year, "years_sharpe_better": n_better, "checks": checks,
            "beats_pb1": all(checks.values()), "tax_case": "a (no tax) only; provisional"}


def final_verdict(h2: bool, h9: bool, n_spells: int) -> str:
    if not h2:
        return "FAIL"
    return "PASS" if (n_spells >= 5 and h9) else "INCONCLUSIVE"
