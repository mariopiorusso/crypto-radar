"""DEV-042 evaluation helpers (stdlib only). Implements docs/prereg/dev-042-plan.json (PR-DEV042-v1).

The rule itself is research/netflow_regime/core.py (DEV-032) unchanged; returns, metrics and the
state machine come from research/regime_filter/core.py; the mix, tax view and drawdown chance from
research/calendar_study/core.py.
"""
from __future__ import annotations

import datetime as dt
import math
import random

from research.calendar_study import core as cal
from research.netflow_regime import core as nf
from research.regime_filter import core as rf

ON, OFF = rf.ON, rf.OFF
DAY = rf.DAY
TAX_RATE = 0.31  # 'flat 31% tax parameter'
PB1_SIDE = 0.0015
DD_LIMIT, DD_HORIZON, DD_PATHS, BLOCK = 0.30, 1826, 2000, 30
SEED_BOOT, SEED_AUX = 20261214, 20261227


def full_history_count(s7: dict, d: dt.date) -> int:
    """Number of defined S7 values among the 365 days before d (the Z history of day d)."""
    return sum(1 for j in range(1, nf.HISTORY + 1) if (d - j * DAY) in s7)


def boot_sharpe_diff(strat: list[float], bh: list[float], block: int = BLOCK, b: int = 2000,
                     seed: int = SEED_BOOT) -> dict:
    """Same draws as rf.bootstrap_p; returns its p plus the 95% percentile interval of the differences."""
    n = len(strat)
    rng = random.Random(seed)
    nblocks = math.ceil(n / block)
    diffs = []
    for _ in range(b):
        idx = []
        for _ in range(nblocks):
            s = rng.randrange(n)
            idx.extend((s + k) % n for k in range(block))
        idx = idx[:n]
        diffs.append(rf.sharpe([strat[i] for i in idx]) - rf.sharpe([bh[i] for i in idx]))
    le = sum(1 for x in diffs if x <= 0)
    sd = sorted(diffs)
    return {"observed": rf.sharpe(strat) - rf.sharpe(bh), "p_one_sided": (1 + le) / (b + 1),
            "ci95": [cal.percentile(sd, 0.025), cal.percentile(sd, 0.975)]}


def criteria_c1_c5(full_s: dict, full_b: dict, years: dict, p: float) -> dict:
    """DEV-032 C1-C5; C4 Sharpe count needs ceil(0.75 * number of years) (3 of 4, 4 of 5)."""
    c1 = full_s["sharpe"] > full_b["sharpe"]
    c2 = abs(full_s["max_drawdown"]) <= 0.75 * abs(full_b["max_drawdown"])
    c3 = rf.return_ok(full_s["net_return"], full_b["net_return"])
    per_year = {y: {"sharpe_better": s["sharpe"] > b["sharpe"],
                    "drawdown_not_deeper": s["max_drawdown"] >= b["max_drawdown"],
                    "return_ok": rf.return_ok(s["net_return"], b["net_return"])} for y, (s, b) in years.items()}
    need = math.ceil(0.75 * len(years))
    n_sh = sum(v["sharpe_better"] for v in per_year.values())
    c4 = n_sh >= need and all(v["drawdown_not_deeper"] and v["return_ok"] for v in per_year.values())
    c5 = p < 0.05
    return {"C1_sharpe": c1, "C2_drawdown": c2, "C3_return": c3, "C4_years": c4, "C5_p": c5,
            "years_sharpe_better": n_sh, "years_sharpe_needed": need, "per_year": per_year}


def window_result(c: dict, c6: bool, c7: bool, n_spells: int) -> str:
    allok = all(c[k] for k in ("C1_sharpe", "C2_drawdown", "C3_return", "C4_years", "C5_p")) and c6 and c7
    if not allok:
        return "FAIL"
    return "PASS" if n_spells >= 5 else "INCONCLUSIVE"


def overall_verdict(deciding: str, replication: str) -> str:
    n_pass = (deciding == "PASS") + (replication == "PASS")
    if n_pass == 2:
        return "PASS"
    if n_pass == 1:
        return "INCONCLUSIVE"
    return "INCONCLUSIVE" if "INCONCLUSIVE" in (deciding, replication) else "FAIL"


def sim_summary(sim: dict) -> dict:
    """calendar_study summary plus the daily Sharpe used for criterion C6."""
    out = cal.summary(sim)
    out["sharpe_daily"] = rf.sharpe(cal.daily_returns(sim["navs"]))
    out.pop("worst_year", None)
    return out


def held_from_states(states: dict):
    return lambda d: states[d] == ON


def pb1_beat(states: dict, r_asset: dict, r_btc: dict, start: dt.date, end: dt.date, years: dict,
             cost: float) -> dict:
    """DEV-025 beat rule with R4 on the asset against PB1 on BTC (years with >= 26 weeks count)."""
    days = list(rf.daterange(start, end))
    s = nf.beat_metrics(days, nf.strategy_with_exit(states, r_asset, start, end, cost))
    p = nf.beat_metrics(days, nf.pb1_returns(r_btc, start, end, PB1_SIDE))
    per_year = {}
    for y, (ys, ye) in years.items():
        yd = list(rf.daterange(ys, ye))
        eligible = sum(1 for d in yd if d.weekday() == 6) - 1 >= 26
        ss = nf.weekly_sharpe(yd, nf.nav(nf.strategy_with_exit(states, r_asset, ys, ye, cost)))
        ps = nf.weekly_sharpe(yd, nf.nav(nf.pb1_returns(r_btc, ys, ye, PB1_SIDE)))
        per_year[y] = {"strategy_sharpe_weekly": ss, "pb1_sharpe_weekly": ps, "sharpe_better": ss > ps,
                       "eligible_26_weeks": eligible}
    elig = [v for v in per_year.values() if v["eligible_26_weeks"]]
    need = math.ceil(0.75 * len(elig))
    n_better = sum(v["sharpe_better"] for v in elig)
    checks = {"a_cagr": s["cagr"] > p["cagr"], "b_sharpe": s["sharpe_weekly"] > p["sharpe_weekly"],
              "c_drawdown": s["max_drawdown"] >= p["max_drawdown"], "d_years": n_better >= need}
    return {"strategy": s, "pb1": p, "per_year": per_year, "years_sharpe_better": n_better,
            "years_needed": need, "checks": checks, "beats_pb1": all(checks.values()),
            "tax_case": "a (no tax) only; provisional"}


def rename_spells(spells: list[dict]) -> list[dict]:
    return [{k.replace("btc_", "eth_"): v for k, v in s.items()} for s in spells]
