"""DEV-029 runner. Implements docs/prereg/dev-029-plan.json (PR-DEV029-v1).

  python -m research.wiki_attention.run --period in_sample   # once, code check
  python -m research.wiki_attention.run --period test        # exactly once (lock file)
Results: data/dev029/results/<period>.json (incremental), docs/dev-029-<period>-results.json.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import statistics

from research.slow_strategies import core as sc
from research.slow_strategies import run as r24

from . import core
from .fetch import path_for

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-029-plan.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-029-plan.sha256"
OUT = ROOT / "data" / "dev029" / "results"
PERIODS = {"in_sample": (dt.date(2018, 1, 1), dt.date(2021, 12, 31)),
           "test": (dt.date(2022, 1, 1), dt.date(2026, 11, 30))}
COSTS = {"0.5pct": 0.005, "0.2pct": 0.002, "1.0pct": 0.01}
PB1_SIDE = 0.0015


def verify_plan() -> tuple[dict, str]:
    b = PLAN.read_bytes()
    digest = hashlib.sha256(b).hexdigest()
    if digest != PLAN_SHA.read_text().split()[0]:
        raise SystemExit("plan hash mismatch; refusing to run")
    return json.loads(b.decode("utf-8")), digest


def load_views(titles) -> dict:
    out = {}
    for t in titles:
        p = path_for(t)
        if p.exists():
            v = json.loads(p.read_text(encoding="utf-8"))["views"]
            out[t] = {dt.date(int(k[:4]), int(k[4:6]), int(k[6:8])): n for k, n in v.items()}
    return out


def pb1(ms, btc, by_name) -> dict:
    """PB1: BTC buy-and-hold, 0.15%/side on entry and final sale (tax case a)."""
    res = sc.simulate(ms, lambda t: {btc.name: 1.0} if t == ms[0] else None, by_name, 2 * PB1_SIDE)
    d, v = res.daily_nav[-1]
    res.daily_nav[-1] = (d, v * (1 - PB1_SIDE))
    t, x = res.weekly[-1]
    res.weekly[-1] = (t, (1 + x) * (1 - PB1_SIDE) - 1)
    return sc.summarize(res)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=sorted(PERIODS), required=True)
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    start, end = PERIODS[a.period]
    is_test = a.period == "test"
    final = ROOT / "docs" / f"dev-029-{a.period.replace('_', '-')}-results.json"
    lock = OUT / f"{a.period}.lock"
    if lock.exists() or final.exists():
        raise SystemExit(f"{a.period} already run once; refusing to rerun")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(dt.datetime.now(dt.timezone.utc).isoformat() + f" plan_sha256={digest}\n")

    article_of = {b: t for b, t in plan["mapping"]["frozen_table"].items() if t}
    views_of = load_views(set(article_of.values()))
    inv = json.loads((ROOT / "data" / "dev024" / "inventory.json").read_text())["months"]
    first_month = {s: m[0] for s, m in inv.items()}
    candles = r24.load_candles(end, ROOT / "data" / "dev024" / "raw")
    assets = r24.build_assets(candles, end, first_month)
    by_name = {x.name: x for x in assets}
    ms = r24.mondays(start, end)
    btc = next(x for x in assets if x.symbol == "BTCUSDT" and x.first <= ms[0] - sc.DAY <= x.last)
    univ_of = {t: sc.universe(assets, t) for t in ms}
    rows_of = {t: core.mapped_members(univ_of[t], t, article_of, views_of) for t in ms}
    cov = [len(rows_of[t]) for t in ms]
    coverage = statistics.fmean(cov)
    by_year_cov: dict[str, list] = {}
    for t in ms:
        by_year_cov.setdefault(str(t.year), []).append(len(rows_of[t]))

    tf = {"A_quiet": lambda t: core.quiet_target(rows_of[t]),
          "EWM_mapped": lambda t: core.ewm_target(rows_of[t]),
          "EW_universe": lambda t: sc.ew_target(univ_of[t], t),
          "EWF_filtered": lambda t: core.filtered_target(univ_of[t], rows_of[t])}
    results = {"task": "DEV-029", "plan_id": plan["id"], "plan_sha256": digest, "period": a.period,
               "range": [start.isoformat(), end.isoformat()], "weeks": [ms[0].isoformat(), ms[-1].isoformat(), len(ms)],
               "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "coverage": {"mean_mapped_with_signal_per_week": coverage, "min": min(cov), "max": max(cov),
                            "universe_mean": statistics.fmean(len(univ_of[t]) for t in ms),
                            "per_year_mean": {y: statistics.fmean(v) for y, v in sorted(by_year_cov.items())},
                            "weeks_below_15": sum(1 for c in cov if c < 15),
                            "articles_with_views": len(views_of), "mapped_bases": len(article_of)},
               "strategies": {}, "complete": False}
    partial = OUT / f"{a.period}.json"
    sims = {}
    for s, f in tf.items():
        gross = sc.simulate(ms, f, by_name, 0.0)
        entry = {"by_cost": {}}
        for cname, c in COSTS.items():
            res = sc.simulate(ms, f, by_name, c)
            sims[(s, cname)] = res
            summ = sc.summarize(res, gross)
            summ["years_mdd"] = core.yearly_mdd(res.daily_nav)
            entry["by_cost"][cname] = {"summary": summ}
        results["strategies"][s] = entry
        r24.save(partial, results)
        print("saved", s, flush=True)
    results["PB1"] = pb1(ms, btc, by_name)

    for cname in COSTS:
        wk = {s: [x for _, x in sims[(s, cname)].weekly] for s in tf}
        spread = [x - y for x, y in zip(wk["A_quiet"], wk["EWM_mapped"])]
        fdiff = [x - y for x, y in zip(wk["EWF_filtered"], wk["EW_universe"])]
        ba, bb = core.bootstrap(spread), core.bootstrap(fdiff)
        adj = sc.holm({"A": ba["p_one_sided"], "B": bb["p_one_sided"]})
        S = {s: results["strategies"][s]["by_cost"][cname]["summary"] for s in tf}
        blk = {"A_spread": {**ba, "holm_p": adj["A"], "halves_mean": core.halves(spread)},
               "B_filtered_minus_unfiltered": {**bb, "holm_p": adj["B"], "halves_mean": core.halves(fdiff)},
               "A_verdict": core.verdict_a(ba, adj["A"], core.halves(spread), coverage),
               "B_verdict": core.verdict_b(S["EWF_filtered"], S["EW_universe"], S["EWF_filtered"]["years_mdd"],
                                           S["EW_universe"]["years_mdd"], coverage),
               "A_vs_PB1": core.beats_pb1(S["A_quiet"], results["PB1"]),
               "B_vs_PB1": core.beats_pb1(S["EWF_filtered"], results["PB1"])}
        results.setdefault("evaluation", {})[cname] = blk
        r24.save(partial, results)
    ev = results["evaluation"]["0.5pct"]
    results["verdicts"] = {
        "A_quiet_long": ev["A_verdict"]["verdict"], "B_avoid_filter": ev["B_verdict"]["verdict"],
        "A_beats_PB1_tax_a": ev["A_vs_PB1"]["beats_pb1_tax_case_a"],
        "B_beats_PB1_tax_a": ev["B_vs_PB1"]["beats_pb1_tax_case_a"],
        "binding": is_test, "holdout": "PENDING (2026-12..2027-02, reported later)"}
    results["complete"] = True
    r24.save(partial, results)
    r24.save(final, results)
    print(json.dumps({"coverage": coverage, **results["verdicts"]}, indent=1))


if __name__ == "__main__":
    main()
