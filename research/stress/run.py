"""DEV-039 runner (descriptive; plan PR-DEV039-v1).

  python -m research.stress.data --binance <dir> --coinmetrics <file> --bills <dir> --fetch-bills
  python -m research.stress.run [--paths 5000] [--tax-rate 0.31] [--out PATH] [--skip-bootstrap]

Refuses to run if the plan bytes differ from docs/prereg/dev-039-plan.sha256 or if any input fails
its recorded checksum. The JSON is saved after each section.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import time

from research.allocation import core as alloc
from research.allocation.data import load_closes
from research.exposure_mix.run import load_prices
from research.funding_carry.core import Bills, load_bills
from research.stress import core
from research.stress.data import BILLS, BINANCE, COINMETRICS, bill_checksums, verify_all

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-039-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-039-plan.sha256"
OUT = ROOT / "docs/benchmarks/dev-039-stress.json"
DEV038 = ROOT / "docs/benchmarks/dev-038-allocation.json"
SYM = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
LABEL = ("DESCRIPTIVE ONLY. Simulated and resampled history, not a forecast, not a strategy, "
         "not advice, no weight recommended.")


def verify_plan() -> tuple[dict, str]:
    d = hashlib.sha256(PLAN.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    rec = PLAN_SHA.read_text().split()[0]
    if d != rec:
        raise SystemExit(f"plan hash mismatch: {d} != {rec}")
    return json.loads(PLAN.read_text("utf-8")), d


def save(out: dict, path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


def bootstrap_section(plan: dict, binance: dict, cm: dict, n_paths: int) -> dict:
    sb = plan["stress_bootstrap"]
    thr = plan["limits"]["drawdown_thresholds"]
    cost = plan["real_history"]["cost_per_side"]
    res = {}
    for hname, src in (("history_joint", None), ("history_harsh", None)):
        h = sb[hname]
        first, last = dt.date.fromisoformat(h["first_sunday"]), dt.date.fromisoformat(h["last_sunday"])
        if hname == "history_joint":
            rets = {a: core.simple_returns(core.sunday_closes(binance[a], first, last)) for a in ("BTC", "ETH")}
        else:
            rets = {"BTC": core.simple_returns(core.sunday_closes(cm, first, last))}
        mixes = {m: sb["mix_weights"][m] for m in h["mixes"]}
        t0 = time.time()
        rows = core.run_bootstrap(rets, mixes, sb["crypto_shares"], paths=n_paths, block=sb["block_weeks"],
                                  weeks=sb["path_weeks"], seed=sb["seed"][hname], cost=cost, every=4,
                                  thresholds=thr)
        res[hname] = {"source": h["source"], "first_sunday": h["first_sunday"], "last_sunday": h["last_sunday"],
                      "weekly_returns": len(next(iter(rets.values()))), "seed": sb["seed"][hname],
                      "paths": n_paths, "block_weeks": sb["block_weeks"], "path_weeks": sb["path_weeks"],
                      "mixes": {m: {"rows": rows[m], "largest_share_p_dd_gt_30_le_5pct": core.largest_share(rows[m])}
                                for m in mixes},
                      "seconds": round(time.time() - t0, 1)}
        print(f"bootstrap {hname}: {res[hname]['seconds']}s")
    return res


def real_history_section(plan: dict, binance: dict, bills: Bills, rate: float) -> dict:
    rh = plan["real_history"]
    w = rh["window"]
    entry, end = dt.date.fromisoformat(w["entry_day"]), dt.date.fromisoformat(w["end"])
    prices, carried = {}, {}
    for a, v in binance.items():
        prices[a], carried[a] = alloc.fill_forward(v, entry, end)
    mixes = plan["stress_bootstrap"]["mix_weights"]
    out = {"window": w, "carried_forward_days": carried, "tax_rate": rate, "cost_per_side": rh["cost_per_side"],
           "bill_rate_mean_pct": None, "rows": []}
    days = list(alloc.daterange(entry + core.DAY, end))
    out["bill_rate_mean_pct"] = sum(bills.before(d) for d in days) / len(days)
    for cash in rh["cash"]["cases"]:
        bb = bills.before if cash == "bill" else None
        for m in rh["mixes"]:
            for s in rh["shares"]:
                targets = {a: s * x for a, x in mixes[m].items()}
                for rule in rh["rules"]:
                    sims = {k: core.simulate(prices, targets, entry, end, rule=rule, cost=rh["cost_per_side"],
                                             case=k, rate=rate, bill_before=bb) for k in ("a", "b")}
                    out["rows"].append({"cash": cash, "mix": m, "share": s, "rule": rule,
                                        **core.row_metrics(sims, entry, end)})
    return out


def dev038_check(rows: list) -> list:
    """Monthly, 0% cash, before tax rows vs DEV-038 table B full_2018_2026 (same engine and rule)."""
    j = json.loads(DEV038.read_text("utf-8"))["windows"]["full_2018_2026"]["table_B"]
    key = {"BTC_only": "100/0", "BTC70_ETH30": "70/30"}
    out = []
    for r in rows:
        if r["cash"] == "zero" and r["rule"] == "monthly":
            ref = next(x for x in j[key[r["mix"]]]["rows"] if abs(x["share"] - r["share"]) < 1e-9)
            out.append({"mix": r["mix"], "share": r["share"],
                        "dev039_cagr_before_tax": r["before_tax"]["cagr"], "dev038_cagr_a": ref["cagr_a"],
                        "dev039_mdd": r["max_drawdown_daily"], "dev038_mdd": ref["max_drawdown"]})
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paths", type=int, default=None)
    ap.add_argument("--tax-rate", type=float, default=None)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--skip-bootstrap", action="store_true")
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    problems = verify_all(plan)
    if problems:
        raise SystemExit(f"BLOCKED: inputs fail their checksums: {problems[:10]}")
    rate = plan["real_history"]["tax"]["rate_parameter"] if a.tax_rate is None else a.tax_rate
    n_paths = plan["stress_bootstrap"]["paths"] if a.paths is None else a.paths
    binance = {k: load_closes(BINANCE, s) for k, s in SYM.items()}
    cm = load_prices(COINMETRICS)
    bills = Bills(load_bills(sorted(BILLS / n for n in bill_checksums(plan))))
    out_path = pathlib.Path(a.out)
    out = {"task": "DEV-039", "plan_id": plan["id"], "plan_sha256": digest, "label": LABEL,
           "caveat": plan["limits"]["caveat_required"],
           "weekly_caveat": plan["stress_bootstrap"]["weekly_caveat"],
           "block_caveat": plan["stress_bootstrap"]["block_caveat"],
           "tax_name": "flat 31% tax parameter", "tax_rate": rate, "paths_per_history": n_paths,
           "inputs_verified": True,
           "data": {**{k: {"symbol": SYM[k], "first_day": min(v).isoformat(), "last_day": max(v).isoformat(),
                           "days": len(v)} for k, v in binance.items()},
                    "BTC_coinmetrics": {"first_day": min(cm).isoformat(), "last_day": max(cm).isoformat(),
                                        "days": len(cm)},
                    "bills": {"first_day": bills.dates[0].isoformat(), "last_day": bills.dates[-1].isoformat(),
                              "days": len(bills.dates)}}}
    out["real_history"] = real_history_section(plan, binance, bills, rate)
    out["dev038_consistency"] = dev038_check(out["real_history"]["rows"])
    save(out, out_path)
    print("real history: done")
    if not a.skip_bootstrap:
        out["bootstrap"] = bootstrap_section(plan, binance, cm, n_paths)
        save(out, out_path)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
