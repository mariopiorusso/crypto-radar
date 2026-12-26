"""DEV-035 runner. Usage: python -m research.funding_carry.run --period development|test

Verifies the pre-registered plan hash, loads the checksummed raw files, runs C1 and C2 at both
cost levels, and writes docs/dev-035-<period>-results.json. Each period may be run once: the run
refuses to overwrite an existing results file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import statistics

from research.funding_carry import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-035-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-035-plan.sha256"
RAW = ROOT / "data/dev035/raw"
D = dt.date
PERIODS = {"development": (D(2020, 1, 1), D(2022, 12, 31)), "test": (D(2023, 1, 1), D(2026, 11, 30))}
HALVES = {"H1": (D(2023, 1, 2), D(2024, 12, 31)), "H2": (D(2025, 1, 1), D(2026, 11, 30))}
COSTS = {"0.3%": 0.003 / 4, "0.6%": 0.006 / 4}
RULES = ("C1", "C2")


def verify_plan() -> tuple[dict, str]:
    digest = hashlib.sha256(PLAN.read_bytes()).hexdigest()
    recorded = PLAN_SHA.read_text().split()[0]
    if digest != recorded:
        raise SystemExit(f"plan hash mismatch: {digest} != {recorded}")
    return json.loads(PLAN.read_text()), digest


def load() -> tuple[dict, dict, dict, core.Bills]:
    spot, perp, funding = {}, {}, {}
    for a in core.ASSETS:
        spot[a] = core.load_klines(sorted((RAW / "spot_1d").glob(f"{a}-1d-*.zip")))
        perp[a] = core.load_klines(sorted((RAW / "um_1d").glob(f"{a}-1d-*.zip")))
        funding[a] = core.Funding(core.load_funding(sorted((RAW / "um_funding").glob(f"{a}-fundingRate-*.zip"))))
    bills = core.Bills(core.load_bills(sorted((RAW / "treasury_bills").glob("*.csv"))))
    return spot, perp, funding, bills


def funding_by_year(funding: dict, start: D, end: D) -> dict:
    out = {}
    for a in core.ASSETS:
        f = funding[a]
        for y in range(start.year, end.year + 1):
            a0 = core.day_start_s(max(start, D(y, 1, 1)))
            b0 = core.day_start_s(min(end, D(y, 12, 31)) + core.DAY)
            vals = f.window(a0, b0)
            days = (b0 - a0) / 86400
            out.setdefault(str(y), {})[a] = {"annualised": sum(vals) * 365 / days, "events": len(vals),
                                              "share_negative": sum(v < 0 for v in vals) / len(vals)}
    return out


def evaluate(period: str) -> dict:
    plan, digest = verify_plan()
    start, end = PERIODS[period]
    spot, perp, funding, bills = load()
    halves = HALVES if period == "test" else None
    res = {"task": "DEV-035", "plan_id": plan["id"], "plan_sha256": digest, "period": period,
           "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "simulated": "All figures are simulated backtest results, not real profit.",
           "rules": {}}
    sims = {}
    for rule in RULES:
        res["rules"][rule] = {}
        for cname, cu in COSTS.items():
            sim = core.simulate(spot, perp, funding, bills, start, end, rule, cu)
            sims[(rule, cname)] = sim
            s = core.summarize(sim, halves)
            e = [x["r"] - x["rb"] for x in sim["days"]]
            s["bootstrap"] = core.block_bootstrap(e)
            res["rules"][rule][cname] = s
        res["rules"][rule]["c2_decisions" if rule == "C2" else "decisions_count"] = (
            sims[(rule, "0.3%")]["decisions"] if rule == "C2" else len(sims[(rule, "0.3%")]["decisions"]))
    p = {r: res["rules"][r]["0.3%"]["bootstrap"]["p_one_sided"] for r in RULES}
    res["holm_0.3%"] = core.holm(p)
    res["pb1_btc_hold"] = core.pb1(spot["BTCUSDT"], start, end)
    res["funding_by_year"] = funding_by_year(funding, core.first_monday(start), end)
    res["bill_rate_mean_pct"] = statistics.fmean(
        bills.before(x["date"]) for x in sims[("C1", "0.3%")]["days"])
    res["criteria"] = {}
    for r in RULES:
        a3, a6 = res["rules"][r]["0.3%"], res["rules"][r]["0.6%"]
        crit = {
            "a": a3["ann_excess"] > 0 and a3["bootstrap"]["lo95"] > 0 and res["holm_0.3%"][r] < 0.05,
            "c": a3["max_drawdown"] >= -0.05,
            "d": a6["ann_excess"] > 0,
            "no_liquidation": len(a3["liquidations"]) == 0,
        }
        yrs = [v["ann_excess"] > 0 for v in a3["years"].values()]
        if halves:
            crit["b"] = all(h["ann_excess"] > 0 for h in a3["halves"].values()) and sum(yrs) >= 3
        else:
            crit["b_years_positive"] = f"{sum(yrs)}/{len(yrs)}"
        crit["verdict"] = "PASS" if all(v for k, v in crit.items() if isinstance(v, bool)) else "FAIL"
        if period != "test":
            crit["note"] = "development run: code check only, verdict is information only"
        res["criteria"][r] = crit
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=list(PERIODS), required=True)
    a = ap.parse_args()
    out = ROOT / f"docs/dev-035-{a.period}-results.json"
    if out.exists():
        raise SystemExit(f"{out} exists: each period is run once only")
    res = evaluate(a.period)
    out.write_text(json.dumps(res, indent=1, default=str) + "\n", newline="\n")
    print(json.dumps({"criteria": res["criteria"], "holm": res["holm_0.3%"],
                      **{r: {c: {k: res["rules"][r][c][k] for k in
                                 ("cagr", "bill_cagr", "ann_excess", "max_drawdown", "weeks_on", "liquidations")}
                             for c in COSTS} for r in RULES}}, indent=1, default=str))


if __name__ == "__main__":
    main()
