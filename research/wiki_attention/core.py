"""DEV-029 core: attention signal, targets, bootstrap with CI, verdicts (pure Python).

Implements docs/prereg/dev-029-plan.json (PR-DEV029-v1). Reuses the DEV-024 universe and
simulator from research/slow_strategies/core.py.
"""
from __future__ import annotations

import datetime as dt
import math
import random
import statistics
from typing import Optional

from research.slow_strategies import core as sc

MIN_PRIOR_MEAN = 10.0
SEED = 20261222


def attention_change(views: dict, t: dt.date) -> Optional[float]:
    """views: {date: daily views}. A = mean(t-8..t-2), B = mean(t-36..t-9); A/B if B >= 10.

    Only days <= t-2 are read (strictly before decision time, allowing for publication lag)."""
    a = sum(views.get(t - dt.timedelta(days=j), 0) for j in range(2, 9)) / 7
    b = sum(views.get(t - dt.timedelta(days=j), 0) for j in range(9, 37)) / 28
    if b < MIN_PRIOR_MEAN:
        return None
    return a / b


def mapped_members(univ: list, t: dt.date, article_of: dict, views_of: dict) -> list[tuple[float, str, object]]:
    """[(signal, name, asset)] for universe members with a mapped article and defined signal, sorted asc."""
    rows = []
    for a in univ:
        art = article_of.get(sc.base_of(a.symbol))
        if not art or art not in views_of:
            continue
        s = attention_change(views_of[art], t)
        if s is not None:
            rows.append((s, a.name, a))
    rows.sort(key=lambda x: (x[0], x[1]))
    return rows


def quiet_target(rows: list) -> dict:
    k = sc.quintile_k(len(rows))
    sel = rows[:k]
    return {a.name: 1 / len(sel) for _, _, a in sel} if sel else {}


def ewm_target(rows: list) -> dict:
    return {a.name: 1 / len(rows) for _, _, a in rows} if rows else {}


def loud_names(rows: list) -> set:
    """Top quintile of attention_change (highest ratios; ties by name)."""
    k = sc.quintile_k(len(rows))
    desc = sorted(rows, key=lambda x: (-x[0], x[1]))
    return {a.name for _, _, a in desc[:k]}


def filtered_target(univ: list, rows: list) -> dict:
    drop = loud_names(rows)
    keep = [a for a in univ if a.name not in drop]
    return {a.name: 1 / len(keep) for a in keep} if keep else {}


# ---------------------------------------------------------------- statistics
def bootstrap(series: list[float], block: int = 4, b: int = 10_000, seed: int = SEED) -> dict:
    """Circular block bootstrap of the mean: one-sided p (mean <= 0) and 95% percentile CI."""
    n = len(series)
    rng = random.Random(seed)
    nblocks = math.ceil(n / block)
    means = []
    for _ in range(b):
        s, cnt = 0.0, 0
        for _ in range(nblocks):
            st = rng.randrange(n)
            for k in range(block):
                if cnt == n:
                    break
                s += series[(st + k) % n]
                cnt += 1
        means.append(s / n)
    means.sort()
    le = sum(1 for m in means if m <= 0)
    return {"mean": statistics.fmean(series), "p_one_sided": (1 + le) / (b + 1),
            "ci95": [means[int(0.025 * b)], means[int(0.975 * b) - 1]]}


def halves(series: list[float]) -> list[float]:
    h = len(series) // 2
    return [statistics.fmean(series[:h]), statistics.fmean(series[h:])]


def yearly_mdd(daily_nav: list) -> dict:
    """Max drawdown per calendar year on the daily NAV path (starting from the last NAV before the year)."""
    out, prev = {}, None
    by: dict[str, list] = {}
    for d, v in daily_nav:
        y = str(d.year)
        if y not in by:
            by[y] = [prev] if prev is not None else []
        by[y].append(v)
        prev = v
    for y, navs in by.items():
        out[y] = sc.max_drawdown(navs)
    return out


# ---------------------------------------------------------------- verdicts
def verdict_a(spread_boot: dict, holm_p: float, hv: list, coverage: float) -> dict:
    c = {"mean_spread_gt_0": spread_boot["mean"] > 0, "ci95_lower_gt_0": spread_boot["ci95"][0] > 0,
         "holm_p_lt_0.05": holm_p < 0.05, "both_halves_gt_0": all(h > 0 for h in hv),
         "coverage_ok": coverage >= 15}
    ok = all(v for k, v in c.items() if k != "coverage_ok")
    c["verdict"] = "INCONCLUSIVE" if not c["coverage_ok"] else ("PASS" if ok else "FAIL")
    return c


def verdict_b(filt: dict, unf: dict, filt_mdd: dict, unf_mdd: dict, coverage: float) -> dict:
    years = {}
    for y in sc.TEST_YEARS:
        if y in filt["years"] and y in unf["years"]:
            s_ok = filt["years"][y]["sharpe"] > unf["years"][y]["sharpe"]
            d_ok = filt_mdd[y] >= unf_mdd[y]
            years[y] = {"sharpe_filtered": filt["years"][y]["sharpe"], "sharpe_unfiltered": unf["years"][y]["sharpe"],
                        "mdd_filtered": filt_mdd[y], "mdd_unfiltered": unf_mdd[y], "both": s_ok and d_ok}
    n = sum(1 for v in years.values() if v["both"])
    c = {"years": years, "years_better": n, "at_least_3_of_5": n >= 3, "coverage_ok": coverage >= 15}
    c["verdict"] = "INCONCLUSIVE" if not c["coverage_ok"] else ("PASS" if n >= 3 else "FAIL")
    return c


def beats_pb1(s: dict, pb1: dict) -> dict:
    yrs = sc.years_sharpe_better(s, pb1)
    c = {"cagr_above": s["cagr"] > pb1["cagr"], "sharpe_above": s["sharpe"] > pb1["sharpe"],
         "mdd_not_deeper": s["max_drawdown"] >= pb1["max_drawdown"], "years_sharpe_above": yrs,
         "years_3_of_5": yrs >= 3}
    c["beats_pb1_tax_case_a"] = all(v for k, v in c.items() if k != "years_sharpe_above")
    return c
