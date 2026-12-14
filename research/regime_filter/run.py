"""DEV-023 runner. Implements docs/prereg/dev-023-plan.json (PR-DEV023-v1).

  python -m research.regime_filter.run --period development
  python -m research.regime_filter.run --period test        # exactly once (lock file)
  python -m research.regime_filter.run --period holdout     # PENDING until data exist

Partial results are written after each rule to data/dev023/results/<period>_results.json,
and the final JSON is copied to docs/dev-023-<period>-results.json.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import zipfile

from . import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-023-plan.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-023-plan.sha256"
RAW = ROOT / "data" / "dev023" / "raw"
OUT = ROOT / "data" / "dev023" / "results"
SIM_START = dt.date(2018, 3, 1)
PERIODS = {
    "development": (dt.date(2019, 1, 1), dt.date(2022, 12, 31)),
    "test": (dt.date(2023, 1, 1), dt.date(2026, 11, 30)),
    "holdout": (dt.date(2026, 12, 1), dt.date(2027, 2, 28)),
}
TEST_YEARS = {"2023": (dt.date(2023, 1, 1), dt.date(2023, 12, 31)),
              "2024": (dt.date(2024, 1, 1), dt.date(2024, 12, 31)),
              "2025": (dt.date(2025, 1, 1), dt.date(2025, 12, 31)),
              "2026": (dt.date(2026, 1, 1), dt.date(2026, 11, 30))}
DEV_YEARS = {str(y): (dt.date(y, 1, 1), dt.date(y, 12, 31)) for y in range(2019, 2023)}
COSTS = {"primary_0.2pct": 0.002, "secondary_0.5pct": 0.005}
RULES = ("R1_stablecoin_growth", "R2_crowded_funding", "R3_extreme_greed")


def verify_plan() -> tuple[dict, str]:
    b = PLAN.read_bytes()
    digest = hashlib.sha256(b).hexdigest()
    recorded = PLAN_SHA.read_text().split()[0]
    if digest != recorded:
        raise SystemExit(f"plan hash {digest} != recorded {recorded}; refusing to run")
    return json.loads(b), digest


def _day(ts_s: float) -> dt.date:
    return dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).date()


def _csv_rows(zpath: pathlib.Path):
    with zipfile.ZipFile(zpath) as z:
        text = z.read(z.namelist()[0]).decode()
    for row in csv.reader(io.StringIO(text)):
        if row and row[0].strip().lstrip("-").isdigit():  # skip header lines
            yield row


def _norm_seconds(t: int) -> float:
    """Binance timestamps: ms before 2025, microseconds in spot files from 2025."""
    return t / 1e6 if t > 10**14 else t / 1e3


def load_btc_close(raw: pathlib.Path = RAW) -> dict:
    out = {}
    for p in sorted((raw / "spot_1d").glob("*.zip")):
        for row in _csv_rows(p):
            out[_day(_norm_seconds(int(row[0])))] = float(row[4])
    return out


def load_funding(raw: pathlib.Path = RAW) -> list[tuple[int, float]]:
    """Merged (unix_s, F8) list; later segments win on equal seconds."""
    ev: dict[int, float] = {}
    for r in json.loads((raw / "funding_fapi" / "BTCUSDT-funding-2019.json").read_text()):
        ev[int(r["fundingTime"]) // 1000] = float(r["fundingRate"])
    for seg in ("funding_bv", "funding_dev021"):
        for p in sorted((raw / seg).glob("*.zip")):
            for row in _csv_rows(p):
                t = int(row[0]) // 1000
                interval = float(row[1]) if len(row) >= 3 else 8.0
                rate = float(row[-1])
                ev[t] = rate * 8.0 / interval
    return sorted(ev.items())


def load_fng(raw: pathlib.Path = RAW) -> dict:
    data = json.loads((raw / "fear_greed.json").read_text())["data"]
    return {_day(int(r["timestamp"])): int(r["value"]) for r in data}


def load_stable(raw: pathlib.Path = RAW) -> dict:
    out = {}
    for r in json.loads((raw / "stablecoincharts_all.json").read_text()):
        v = (r.get("totalCirculatingUSD") or {}).get("peggedUSD")
        if v is not None:
            out[_day(int(r["date"]))] = float(v)
    return out


def truncate(inputs: dict, end: dt.date) -> dict:
    """Drop every input after the period end (no access to later data)."""
    lim = core._ts(end + core.DAY)
    return {"close": {d: v for d, v in inputs["close"].items() if d <= end},
            "funding": [(t, f) for t, f in inputs["funding"] if t < lim],
            "fng": {d: v for d, v in inputs["fng"].items() if d <= end},
            "stable": {d: v for d, v in inputs["stable"].items() if d <= end}}


def raw_fn(rule: str, inp: dict):
    return {"R1_stablecoin_growth": lambda: core.raw_r1(inp["stable"]),
            "R2_crowded_funding": lambda: core.raw_r2(inp["funding"]),
            "R3_extreme_greed": lambda: core.raw_r3(inp["fng"])}[rule]()


def first_defined(raw, start: dt.date, end: dt.date):
    for d in core.daterange(start, end):
        if raw(d) is not None:
            return d.isoformat()
    return None


def evaluate_rule(rule: str, inp: dict, start: dt.date, end: dt.date, years: dict | None,
                  do_bootstrap: bool) -> dict:
    raw = raw_fn(rule, inp)
    states = core.run_states(raw, SIM_START, end)
    r = core.btc_returns(inp["close"], start, end)
    res = {"rule": rule, "first_defined_signal_day": first_defined(raw, SIM_START, end),
           "switches": core.switches(states, start, end),
           "on_fraction": core.on_fraction(states, start, end),
           "state_on_first_day": states[start], "by_cost": {}}
    off_spells = []
    cur = None
    for d in core.daterange(start, end):
        if states[d] == core.OFF and cur is None:
            cur = d
        if states[d] == core.ON and cur is not None:
            off_spells.append([cur.isoformat(), (d - core.DAY).isoformat()])
            cur = None
    if cur is not None:
        off_spells.append([cur.isoformat(), end.isoformat()])
    res["off_spells"] = off_spells
    for cname, c in COSTS.items():
        s = core.strategy_returns(states, r, start, end, c)
        b = core.bh_returns(r, start, end, c)
        block = {"strategy": core.summary(s), "buy_and_hold": core.summary(b)}
        if years:
            block["years"] = {}
            for y, (ys, ye) in years.items():
                block["years"][y] = {"strategy": core.summary(core.strategy_returns(states, r, ys, ye, c)),
                                     "buy_and_hold": core.summary(core.bh_returns(r, ys, ye, c))}
        if do_bootstrap:
            block["bootstrap_p_one_sided"] = core.bootstrap_p(s, b)
        res["by_cost"][cname] = block
    return res


def save(path: pathlib.Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str) + "\n", newline="\n")
    tmp.replace(path)


def finalize(results: dict) -> None:
    """Holm across the 3 rules and per-rule verdicts (test period)."""
    for cname in COSTS:
        ps = {k: v["by_cost"][cname]["bootstrap_p_one_sided"] for k, v in results["rules"].items()}
        adj = core.holm(ps)
        for k, v in results["rules"].items():
            blk = v["by_cost"][cname]
            blk["holm_p"] = adj[k]
            years = {y: (yv["strategy"], yv["buy_and_hold"]) for y, yv in blk["years"].items()}
            blk["criteria"] = core.criteria(blk["strategy"], blk["buy_and_hold"], years, adj[k])
    for v in results["rules"].values():
        v["history_verdict"] = v["by_cost"]["primary_0.2pct"]["criteria"]["history_verdict"]
        v["history_verdict_at_0.5pct"] = v["by_cost"]["secondary_0.5pct"]["criteria"]["history_verdict"]
        v["forward_holdout"] = "PENDING"


def holdout_status(inp: dict) -> dict:
    s, e = PERIODS["holdout"]
    have = all(d in inp["close"] for d in core.daterange(s - core.DAY, e))
    return {"period": [s.isoformat(), e.isoformat()], "status": "AVAILABLE" if have else "PENDING",
            "reason": None if have else "BTCUSDT 1d closes through 2027-02-28 not yet published (checked "
                                         f"{dt.date.today().isoformat()})"}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=sorted(PERIODS), required=True)
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    inputs = {"close": load_btc_close(), "funding": load_funding(), "fng": load_fng(),
              "stable": load_stable()}

    if a.period == "holdout":
        st = holdout_status(inputs)
        print(json.dumps(st, indent=1))
        if st["status"] == "PENDING":
            return
        raise SystemExit("holdout data available: implement the holdout evaluation per plan before running")

    start, end = PERIODS[a.period]
    is_test = a.period == "test"
    lock = OUT / "test.lock"
    final = ROOT / "docs" / f"dev-023-{'test' if is_test else 'dev'}-results.json"
    if is_test:
        if lock.exists() or final.exists():
            raise SystemExit("test period already run once (lock or results file exists); refusing to rerun")
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(dt.datetime.now(dt.timezone.utc).isoformat() + f" plan_sha256={digest}\n")

    inp = truncate(inputs, end)
    partial = OUT / f"{a.period}_results.json"
    results = {"task": "DEV-023", "plan_id": plan["id"], "plan_sha256": digest, "period": a.period,
               "range": [start.isoformat(), end.isoformat()],
               "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "inputs_last_day": {"btc_close": max(inp["close"]).isoformat(),
                                   "funding": core._day_iso(inp["funding"][-1][0]),
                                   "fng": max(inp["fng"]).isoformat(),
                                   "stable": max(inp["stable"]).isoformat()},
               "rules": {}, "complete": False}
    for rule in RULES:
        results["rules"][rule] = evaluate_rule(rule, inp, start, end, TEST_YEARS if is_test else DEV_YEARS,
                                               do_bootstrap=is_test)
        save(partial, results)  # incremental save after each rule
        print(f"saved {rule}", flush=True)
    if is_test:
        finalize(results)
        results["forward_holdout"] = holdout_status(inputs)
    results["complete"] = True
    save(partial, results)
    save(final, results)
    print(f"wrote {final.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
