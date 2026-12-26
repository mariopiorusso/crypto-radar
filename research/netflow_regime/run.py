"""DEV-032 runner. Implements docs/prereg/dev-032-plan.json (PR-DEV032-v1).

  python -m research.netflow_regime.run --period development   # once
  python -m research.netflow_regime.run --period test          # exactly once (lock file)
  python -m research.netflow_regime.run --period holdout       # PENDING until data exist

Partial results are saved after each variant to data/dev032/results/<period>_results.json;
the final JSON goes to docs/dev-032-<dev|test>-results.json.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib

from research.regime_filter import core as rf
from research.regime_filter.run import load_btc_close, save

from . import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-032-plan.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-032-plan.sha256"
RAW = ROOT / "data" / "dev032" / "raw"
OUT = ROOT / "data" / "dev032" / "results"
DEV023_TEST = ROOT / "docs" / "dev-023-test-results.json"
CSV_SHA = "06495ff8e643432e6948b7b4686ce44fc106217287dabdc1b38351d9ddec46c3"
API_SHA = "1d977004332877c054fb5a35bee2ad63102e6e89406bcf2e71432e0ffb4d78a6"
CSV_LAST = dt.date(2026, 5, 23)
SIM_START = dt.date(2018, 3, 1)
PERIODS = {"development": (dt.date(2019, 1, 1), dt.date(2022, 12, 31)),
           "test": (dt.date(2023, 1, 1), dt.date(2026, 11, 30)),
           "holdout": (dt.date(2026, 12, 1), dt.date(2027, 2, 28))}
TEST_YEARS = {"2023": (dt.date(2023, 1, 1), dt.date(2023, 12, 31)),
              "2024": (dt.date(2024, 1, 1), dt.date(2024, 12, 31)),
              "2025": (dt.date(2025, 1, 1), dt.date(2025, 12, 31)),
              "2026": (dt.date(2026, 1, 1), dt.date(2026, 11, 30))}
DEV_YEARS = {str(y): (dt.date(y, 1, 1), dt.date(y, 12, 31)) for y in range(2019, 2023)}
COSTS = {"primary_0.2pct": 0.002, "secondary_0.5pct": 0.005}
LAGS = {"lag2_primary": 2, "lag9_robustness": 9}
R123 = ("R1_stablecoin_growth", "R2_crowded_funding", "R3_extreme_greed")


def plan_digest(b: bytes) -> str:
    return hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()


def verify_plan() -> tuple[dict, str]:
    b = PLAN.read_bytes()
    digest = plan_digest(b)
    recorded = PLAN_SHA.read_text().split()[0]
    if digest != recorded:
        raise SystemExit(f"plan hash {digest} != recorded {recorded}; refusing to run")
    return json.loads(b), digest


def _sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_flows(raw: pathlib.Path = RAW, check_hash: bool = True) -> tuple[dict, dict]:
    """CSV rows up to 2026-05-23, API rows from 2026-05-24 (plan data.flows.segments)."""
    cp, ap = raw / "coinmetrics_btc.csv", raw / "coinmetrics_api_flows_full.json"
    if check_hash and (_sha(cp) != CSV_SHA or _sha(ap) != API_SHA):
        raise SystemExit("flow file hash differs from the plan; refusing to run")
    fin, fout = {}, {}
    for r in csv.DictReader(io.StringIO(cp.read_text("utf-8"))):
        d = dt.date.fromisoformat(r["time"][:10])
        if d <= CSV_LAST and r.get("FlowInExNtv") and r.get("FlowOutExNtv"):
            fin[d], fout[d] = float(r["FlowInExNtv"]), float(r["FlowOutExNtv"])
    for r in json.loads(ap.read_text())["data"]:
        d = dt.date.fromisoformat(r["time"][:10])
        if d > CSV_LAST and r.get("FlowInExNtv") and r.get("FlowOutExNtv"):
            fin[d], fout[d] = float(r["FlowInExNtv"]), float(r["FlowOutExNtv"])
    return fin, fout


def r123_pvalues() -> dict:
    res = json.loads(DEV023_TEST.read_text())["rules"]
    return {c: {k: res[k]["by_cost"][c]["bootstrap_p_one_sided"] for k in R123} for c in COSTS}


def evaluate(z: dict, close: dict, lag: int, start: dt.date, end: dt.date, years: dict,
             is_test: bool) -> dict:
    raw = core.raw_r4(z, lag)
    states = rf.run_states(raw, SIM_START, end)
    r = rf.btc_returns(close, start, end)
    spells = core.off_spells(states, start, end)
    res = {"lag_days": lag, "first_defined_signal_day": next(
        (d.isoformat() for d in rf.daterange(SIM_START, end) if raw(d) is not None), None),
           "switches": rf.switches(states, start, end), "on_fraction": rf.on_fraction(states, start, end),
           "state_on_first_day": states[start], "n_risk_off_spells": len(spells),
           "spells": core.spell_detail(spells, close, z, lag, end), "by_cost": {}}
    for cname, c in COSTS.items():
        s = rf.strategy_returns(states, r, start, end, c)
        b = rf.bh_returns(r, start, end, c)
        blk = {"strategy": rf.summary(s), "buy_and_hold": rf.summary(b), "years": {}}
        for y, (ys, ye) in years.items():
            blk["years"][y] = {"strategy": rf.summary(rf.strategy_returns(states, r, ys, ye, c)),
                               "buy_and_hold": rf.summary(rf.bh_returns(r, ys, ye, c))}
        if is_test:
            p = rf.bootstrap_p(s, b)
            blk["bootstrap_p_one_sided"] = p
            yrs = {y: (v["strategy"], v["buy_and_hold"]) for y, v in blk["years"].items()}
            blk["criteria"] = rf.criteria(blk["strategy"], blk["buy_and_hold"], yrs, p)
            blk["criteria"]["note"] = "C5_holm here = C5_p: unadjusted bootstrap p < 0.05 (single test, plan)"
        blk["beat_rule_dev025"] = core.beat_rule(states, r, start, end, years, c)
        res["by_cost"][cname] = blk
    return res


def finalize(results: dict) -> None:
    p123 = r123_pvalues()
    v2, v9 = results["variants"]["lag2_primary"], results["variants"]["lag9_robustness"]
    results["holm_R1_R4"] = {}
    for cname in COSTS:
        ps = dict(p123[cname])
        ps["R4_exchange_netflow"] = v2["by_cost"][cname]["bootstrap_p_one_sided"]
        adj = rf.holm(ps)
        results["holm_R1_R4"][cname] = {"raw_p": ps, "holm_adjusted_p": adj,
                                        "R4_significant_after_holm": adj["R4_exchange_netflow"] < 0.05}
    out = {}
    for cname in COSTS:
        h2 = v2["by_cost"][cname]["criteria"]["history_verdict"] == "PASS"
        h9 = v9["by_cost"][cname]["criteria"]["history_verdict"] == "PASS"
        verdict = core.final_verdict(h2, h9, v2["n_risk_off_spells"])
        beats = v2["by_cost"][cname]["beat_rule_dev025"]["beats_pb1"]
        label = []
        if verdict == "PASS" and not beats:
            label.append("filter candidate only, not a strategy")
        if h2 and not results["holm_R1_R4"][cname]["R4_significant_after_holm"]:
            label.append("not significant after Holm across R1-R4")
        out[cname] = {"H2_lag2_C1_C5": h2, "H9_lag9_C1_C5": h9, "n_risk_off_spells_lag2": v2["n_risk_off_spells"],
                      "history_verdict": verdict, "beats_pb1": beats, "labels": label}
    results["verdict"] = out
    results["history_verdict"] = out["primary_0.2pct"]["history_verdict"]
    results["forward_holdout"] = "PENDING"


def holdout_status(close: dict, fin: dict) -> dict:
    s, e = PERIODS["holdout"]
    have = all(d in close for d in rf.daterange(s - rf.DAY, e)) and (e - 2 * rf.DAY) in fin
    return {"period": [s.isoformat(), e.isoformat()], "status": "AVAILABLE" if have else "PENDING",
            "reason": None if have else "BTCUSDT 1d closes through 2027-02-28 and flows through 2027-02-26 "
                                        f"not yet in the frozen inputs (checked {dt.date.today().isoformat()})"}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=sorted(PERIODS), required=True)
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    fin, fout = load_flows()
    close_all = load_btc_close(RAW)

    if a.period == "holdout":
        st = holdout_status(close_all, fin)
        print(json.dumps(st, indent=1))
        if st["status"] == "PENDING":
            return
        raise SystemExit("holdout data available: implement the holdout evaluation per plan before running")

    start, end = PERIODS[a.period]
    is_test = a.period == "test"
    final = ROOT / "docs" / f"dev-032-{'test' if is_test else 'dev'}-results.json"
    lock = OUT / f"{a.period}.lock"
    if lock.exists() or final.exists():
        raise SystemExit(f"{a.period} period already run once (lock or results file exists); refusing to rerun")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(dt.datetime.now(dt.timezone.utc).isoformat() + f" plan_sha256={digest}\n")

    # no access to anything after the period end
    fin = {d: v for d, v in fin.items() if d <= end}
    fout = {d: v for d, v in fout.items() if d <= end}
    close = {d: v for d, v in close_all.items() if d <= end}
    z = core.z_series(core.s7_series(fin, fout))
    partial = OUT / f"{a.period}_results.json"
    results = {"task": "DEV-032", "plan_id": plan["id"], "plan_sha256": digest, "period": a.period,
               "range": [start.isoformat(), end.isoformat()],
               "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "data_sha256": {"coinmetrics_btc.csv": CSV_SHA, "coinmetrics_api_flows_full.json": API_SHA,
                               "btc_klines": "docs/dev-032-data-manifest.json"},
               "inputs_last_day": {"btc_close": max(close).isoformat(), "flows": max(fin).isoformat()},
               "variants": {}, "complete": False}
    for name, lag in LAGS.items():
        results["variants"][name] = evaluate(z, close, lag, start, end, TEST_YEARS if is_test else DEV_YEARS,
                                             is_test)
        save(partial, results)
        print(f"saved {name}", flush=True)
    if is_test:
        finalize(results)
        results["forward_holdout"] = holdout_status(close_all, fin)
    results["complete"] = True
    save(partial, results)
    save(final, results)
    print(f"wrote {final.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
