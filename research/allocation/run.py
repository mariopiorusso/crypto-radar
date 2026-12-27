"""DEV-038 runner (descriptive; plan PR-DEV038-v1).

  python -m research.allocation.data --source <DEV-024 raw dir>   # copy + verify inputs
  python -m research.allocation.run [--tax-rate 0.26] [--out PATH]

Refuses to run if the plan bytes differ from docs/prereg/dev-038-plan.sha256 or if any input
zip fails docs/dev-024-file-checksums.csv. --tax-rate lets the owner's real rate be applied later
(the default 0.26 is the passive-default-v1 placeholder).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib

from research.allocation import core
from research.allocation.data import RAW, expected_checksums, load_closes, verify_dir

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-038-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-038-plan.sha256"
OUT = ROOT / "docs/benchmarks/dev-038-allocation.json"
SYM = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}


def verify_plan() -> tuple[dict, str]:
    d = hashlib.sha256(PLAN.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    rec = PLAN_SHA.read_text().split()[0]
    if d != rec:
        raise SystemExit(f"plan hash mismatch: {d} != {rec}")
    return json.loads(PLAN.read_text("utf-8")), d


def table_a_specs(plan: dict) -> dict:
    ta = plan["table_A"]
    specs = {}
    for name in ("P1", "P2-N", "P2-Q", "P2-T", "P3-N", "P3-Q", "P3-T"):
        assets = ta[name]["assets"]
        rule = "none" if name in ("P1",) or name.endswith("-N") else ("quarterly" if name.endswith("-Q") else "threshold")
        band = None
        if rule == "threshold":
            b = assets["BTC"]
            band = (round(b - 0.10, 10), round(b + 0.10, 10))
        specs[name] = {"targets": dict(assets), "rule": rule, "band": band, "p4": None}
    specs["P4"] = {"targets": {"BTC": 1.0}, "rule": "none", "band": None,
                   "p4": {"exit_frac": 0.70, "reentry_mult": 1.20, "shadow": "BTC"}}
    specs["P5"] = {"targets": {}, "rule": "none", "band": None, "p4": None}
    return specs


def run_spec(prices, spec, entry, end, cost, rate) -> dict:
    sims = {k: core.simulate(prices, spec["targets"], entry, end, rule=spec["rule"], band=spec["band"],
                             cost=cost, case=k, rate=rate, p4=spec["p4"]) for k in core.TAX_CASES}
    return core.summarize(sims, entry, end)


def closest_btc(row: dict, btc_rows: list) -> dict:
    return min(btc_rows, key=lambda r: (abs(r["max_drawdown"] - row["max_drawdown"]), r["share"]))


def compact(r: dict) -> dict:
    keys = ("share", "max_drawdown", "cagr_a", "cagr_b", "cagr_c", "sharpe", "volatility", "worst_12m")
    return {k: r.get(k) for k in keys}


def btc_episodes(btc: dict) -> dict:
    """FU-2: largest BTC close-to-close drawdowns in 2018 and 2021-22."""
    def episode(lo, hi, peak_from):
        # all-time-high running max from `peak_from`; trough searched in [lo, hi]
        peak, peak_d, best = 0.0, None, (0.0, None, None)
        for d in sorted(x for x in btc if peak_from <= x <= hi):
            v = btc[d]
            if v > peak:
                peak, peak_d = v, d
            if d >= lo:
                dd = v / peak - 1
                if dd < best[0]:
                    best = (dd, peak_d, d)
        return {"drawdown": best[0], "peak_day": best[1].isoformat(), "peak_close": btc[best[1]],
                "trough_day": best[2].isoformat(), "trough_close": btc[best[2]]}
    first = min(btc)
    return {
        "2018_inside_window_from_2017-12-31": episode(dt.date(2018, 1, 1), dt.date(2018, 12, 31), dt.date(2017, 12, 31)),
        "2018_from_all_time_high_in_data": episode(dt.date(2018, 1, 1), dt.date(2018, 12, 31), first),
        "2021_22_from_all_time_high_in_data": episode(dt.date(2021, 11, 1), dt.date(2022, 12, 31), first),
        "note": "drawdown on daily closes; running max from the stated start date; trough searched in the stated years",
    }


def reconciliation(p1: dict) -> dict:
    d24 = {}
    for period, f in (("in_sample_2018_2021", "dev-024-in-sample-results.json"), ("test_2022_2026", "dev-024-test-results.json")):
        j = json.loads((ROOT / "docs" / f).read_text("utf-8"))
        bh = j["strategies"]["BTC_BH"]["by_cost"]
        d24[period] = {"range": j["range"], "weeks": j["weeks"]}
        for c in ("0.2pct", "0.5pct"):
            if c in bh:
                s = bh[c]["summary"]
                d24[period][c] = {k: s[k] for k in ("cagr", "net_total_return", "volatility", "sharpe", "max_drawdown")}
    dev025 = {"in_sample_2018_2021": {"net_total_0.30pct": 2.696, "net_total_after_tax": 1.995, "cagr_pre_tax": 0.387, "cagr_after_tax": 0.316},
              "test_2022_2026": {"net_total_0.30pct": 0.267, "net_total_after_tax": 0.198, "cagr_pre_tax": 0.049, "cagr_after_tax": 0.037}}
    ours = {w: {"net_total_a": p1[w]["final_nav_a"] - 1, "net_total_c": p1[w]["final_nav_c"] - 1,
                "cagr_a": p1[w]["cagr_a"], "cagr_b": p1[w]["cagr_b"], "cagr_c": p1[w]["cagr_c"],
                "volatility": p1[w]["volatility"], "sharpe": p1[w]["sharpe"], "max_drawdown": p1[w]["max_drawdown"],
                "entry_day": p1[w]["entry_day"], "end_day": p1[w]["end_day"], "weeks": p1[w]["weeks"]}
            for w in ("in_sample_2018_2021", "test_2022_2026")}
    return {"dev038_P1": ours, "dev024_BTC_BH": d24, "dev025_memo": dev025}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tax-rate", type=float, default=None)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    problems = verify_dir(RAW, expected_checksums())
    if problems:
        raise SystemExit(f"BLOCKED: input files fail DEV-024 checksums: {problems[:10]}")
    rate = plan["tax"]["rate_parameter"] if a.tax_rate is None else a.tax_rate
    cost = plan["cost_model"]["total_cost_per_side"]
    raw = {k: load_closes(RAW, s) for k, s in SYM.items()}
    out_path = pathlib.Path(a.out)
    out = {"task": "DEV-038", "plan_id": plan["id"], "plan_sha256": digest,
           "label": "DESCRIPTIVE ONLY. Simulated history, not a strategy, not realised profit, not advice, no weight recommended.",
           "caveat": plan["limits"]["caveat_required"],
           "tax_rate": rate, "tax_rate_is_placeholder": a.tax_rate is None, "cost_per_side": cost,
           "data": {k: {"symbol": SYM[k], "first_day": min(v).isoformat(), "last_day": max(v).isoformat(),
                        "days": len(v)} for k, v in raw.items()},
           "checksum_files_ok": len(expected_checksums()),
           "fu2_btc_episodes": btc_episodes(raw["BTC"]), "windows": {}}
    specs = table_a_specs(plan)
    tb = plan["table_B"]
    for wname, w in plan["windows"].items():
        if wname == "interpretation":
            continue
        start, end = dt.date.fromisoformat(w["start"]), dt.date.fromisoformat(w["end"])
        entry = start - core.DAY
        prices, carried = {}, {}
        for k, v in raw.items():
            prices[k], carried[k] = core.fill_forward(v, entry, end)
        res = {"start": w["start"], "end": w["end"], "entry_day": entry.isoformat(),
               "carried_forward_days": carried, "table_A": {}, "table_B": {}}
        for name, spec in specs.items():
            res["table_A"][name] = run_spec(prices, spec, entry, end, cost, rate)
        for split in tb["split_btc_eth"]:
            key = f"{round(split[0] * 100)}/{round(split[1] * 100)}"
            rows = []
            for share in tb["crypto_share"]:
                targets = {"BTC": share * split[0], "ETH": share * split[1]}
                targets = {k: v for k, v in targets.items() if v > 0}
                spec = {"targets": targets, "rule": "monthly", "band": None, "p4": None}
                rows.append({"share": share, **run_spec(prices, spec, entry, end, cost, rate)})
            res["table_B"][key] = {"rows": rows,
                                   "largest_share_within": {f"{round(L * 100)}pct": core.largest_within(rows, L)
                                                            for L in plan["limits"]["drawdown_limits"]}}
        btc_rows = res["table_B"]["100/0"]["rows"]
        at_limit = {}
        for L in plan["limits"]["drawdown_limits"]:
            lk = f"{round(L * 100)}pct"
            at_limit[lk] = {}
            for key, tbl in res["table_B"].items():
                s = tbl["largest_share_within"][lk]
                at_limit[lk][key] = compact(next(r for r in tbl["rows"] if r["share"] == s)) if s else None
        similar = {}
        for key in ("70/30", "50/50"):
            similar[key] = [{"mix": compact(r), "btc_only_closest_dd": compact(closest_btc(r, btc_rows))}
                            for r in res["table_B"][key]["rows"]]
        res["eth_vs_btc"] = {"at_drawdown_limit": at_limit, "closest_drawdown_pairs": similar}
        out["windows"][wname] = res
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")  # incremental save
        print(f"{wname}: done")
    out["reconciliation"] = reconciliation({w: out["windows"][w]["table_A"]["P1"] for w in out["windows"]})
    out_path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
