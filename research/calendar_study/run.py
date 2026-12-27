"""DEV-041 runner (plan PR-DEV041-v1).

  python -m research.calendar_study.run --phase discovery      # once: signs, best weekday and month
  python -m research.calendar_study.run --phase confirmation   # once: verdicts (needs discovery)
  python -m research.calendar_study.run --phase information    # ETH and top-50 basket, no verdict
  python -m research.calendar_study.run --phase assemble       # docs/dev-041-results.json

Refuses to run if the plan bytes differ from docs/prereg/dev-041-plan.sha256 or an input differs
from docs/dev-041-step1-access.json. Each phase writes data/dev041/out/<phase>.json and a lock.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import statistics

from research.calendar_study import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-041-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-041-plan.sha256"
ACCESS = ROOT / "docs/dev-041-step1-access.json"
OUT = ROOT / "data/dev041/out"
RESULTS = ROOT / "docs/dev-041-results.json"
D = dt.date
WINDOWS = {"discovery": (D(2012, 1, 1), D(2018, 12, 31), range(2012, 2019)),
           "confirmation": (D(2019, 1, 1), D(2026, 11, 30), range(2019, 2027))}
INFO = (D(2018, 1, 1), D(2026, 11, 30), range(2018, 2027))
TESTS = ("S1", "S2", "S3", "S4")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
TAX = 0.31  # flat 31% tax parameter
B_P, B_CI = 10_000, 2_000
MDE_LIMIT = 0.05


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify() -> tuple[dict, str]:
    d = hashlib.sha256(PLAN.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    rec = PLAN_SHA.read_text().split()[0]
    if d != rec:
        raise SystemExit(f"plan hash mismatch {d} != {rec}; refusing to run")
    acc = json.loads(ACCESS.read_text("utf-8"))
    for f in acc["files"]:
        if sha(ROOT / f["path"]) != f["sha256"]:
            raise SystemExit(f"input changed: {f['path']}")
    return json.loads(PLAN.read_text("utf-8")), d


def load_cm(name: str) -> dict:
    rows = json.loads((ROOT / "data/dev041/raw" / name).read_text("utf-8"))["data"]
    return {D.fromisoformat(r["time"][:10]): float(r["PriceUSD"]) for r in rows if r.get("PriceUSD")}


def load_basket() -> dict:
    """Equal-weight top-50 basket NAV (DEV-024 rule, no cost) as a daily 'price' series."""
    from research.calendar_study.fetch import BINANCE_RAW, dev024_expected, zip_path
    from research.slow_strategies import core as sc
    from research.slow_strategies import run as r24
    bad = [k for k, (_, h) in dev024_expected().items() if sha(zip_path(*k)) != h]
    if bad:
        raise SystemExit(f"{len(bad)} DEV-024 files fail their checksum, e.g. {bad[:3]}")
    end = INFO[1]
    candles = r24.load_candles(end, BINANCE_RAW)
    first_month = {p.name: min(z.stem[-7:] for z in p.glob("*.zip")) for p in BINANCE_RAW.iterdir() if p.is_dir()}
    assets = r24.build_assets(candles, end, first_month)
    by_name = {a.name: a for a in assets}
    ms = r24.mondays(INFO[0], end)
    univ = {t: sc.universe(assets, t) for t in ms}
    res = sc.simulate(ms, lambda t: sc.ew_target(univ[t], t), by_name, 0.0)
    return {d: v for d, v in res.daily_nav}, statistics.fmean(len(u) for u in univ.values())


def lock(phase: str, digest: str) -> pathlib.Path:
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{phase}.json"
    if out.exists() or (OUT / f"{phase}.lock").exists():
        raise SystemExit(f"{phase} already run once; refusing to rerun")
    (OUT / f"{phase}.lock").write_text(dt.datetime.now(dt.timezone.utc).isoformat() + f" plan={digest}\n")
    return out


def save(path: pathlib.Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=1, default=str) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- statistics per window
def yearly_cases(prices: dict, start: dt.date, end: dt.date, years) -> dict:
    b31 = core.overlapping_mean(prices, start, end, 31)
    b14 = core.overlapping_mean(prices, start, end, 14)
    s1, s2 = {}, {}
    for y in years:
        r = core.s1_case(prices, y)
        if r is not None and D(y, 1, 31) <= end:
            s1[str(y)] = {"R1": r, "X1": r - b31}
        a, b = core.s2_parts(prices, y)
        if a is not None and b is not None and D(y, 4, 29) <= end:
            s2[str(y)] = {"after": a, "before": b, "X2": a - b}
    return {"B31": b31, "B14": b14, "S1": s1, "S2": s2}


def window_stats(prices: dict, start: dt.date, end: dt.date, years, seed0: int, ci: bool = False) -> dict:
    cases = yearly_cases(prices, start, end, years)
    out = {"range": [start.isoformat(), end.isoformat()], "B31_mean_31d_return": cases["B31"],
           "B14_mean_14d_return": cases["B14"], "per_year": {"S1": cases["S1"], "S2": cases["S2"]}}
    x1 = [v["X1"] for v in cases["S1"].values()]
    x2 = [v["X2"] for v in cases["S2"].values()]
    out["S1"] = core.mean_test(x1, 2, B_P, seed0 + 0)
    out["S2"] = core.mean_test(x2, 2, B_P, seed0 + 1)
    out["S2"]["mean_after_minus_B14"] = statistics.fmean(v["after"] for v in cases["S2"].values()) - cases["B14"]
    lr = core.log_returns(prices, start, end)
    vals = [v for _, v in lr]
    for name, lab, k, s in (("S3", [d.weekday() for d, _ in lr], 7, 2), ("S4", [d.month - 1 for d, _ in lr], 12, 3)):
        jt = core.joint_test(lab, vals, k, 30, B_P, seed0 + s)
        names = WEEKDAYS if k == 7 else MONTHS
        jt["best"] = names[max(range(k), key=lambda j: jt["means"][j])]
        jt["means_by_name"] = dict(zip(names, jt["means"]))
        if ci:
            jt["mean_ci95_by_name"] = dict(zip(names, core.group_mean_intervals(lab, vals, k, 30, B_CI, 5141)))
        # per-year: mean daily log return of each group minus the all-days mean of that year
        py = {}
        for y in sorted({d.year for d, _ in lr}):
            yl = [(g, v) for (d, v), g in zip(lr, lab) if d.year == y]
            gm, _ = core.group_means([g for g, _ in yl], [v for _, v in yl], k)
            allm = statistics.fmean(v for _, v in yl)
            py[str(y)] = {n: (m - allm if m is not None else None) for n, m in zip(names, gm)}
        jt["per_year_group_minus_all"] = py
        del jt["means"]
        out[name] = jt
    out["n_daily_returns"] = len(vals)
    return out


def rule_param(test: str, disc: dict):
    if test in ("S1", "S2"):
        return disc[test]["mean"]
    if test == "S3":
        return WEEKDAYS.index(disc["S3"]["best"])
    return MONTHS.index(disc["S4"]["best"]) + 1


def rule_label(test: str, param) -> str:
    if test == "S1":
        return "hold BTC from the 31 Dec close to the 31 Jan close" if param > 0 else "hold BTC except 31 Dec close to 31 Jan close"
    if test == "S2":
        return "hold BTC from the 15 Apr close to the 29 Apr close" if param > 0 else "hold BTC from the 1 Apr close to the 15 Apr close"
    if test == "S3":
        return f"hold BTC over every {WEEKDAYS[param]} (UTC), close to close"
    return f"hold BTC during {MONTHS[param - 1]}, month-end close to month-end close"


def compare(prices: dict, start: dt.date, end: dt.date, test: str, param, idx: int, full: bool) -> dict:
    held = core.held_fn(test, param)
    rule = core.simulate(prices, start, end, held=held)
    w = rule["share_held"]
    mix = core.simulate(prices, start, end, mix_w=w)
    out = {"rule": rule_label(test, param), "share_held": w,
           "rule_pre_tax": core.summary(rule), "mix_pre_tax": core.summary(mix)}
    out["rule_minus_mix_total_return"] = out["rule_pre_tax"]["total_return"] - out["mix_pre_tax"]["total_return"]
    rr, rm = core.daily_returns(rule["navs"]), core.daily_returns(mix["navs"])
    out["annual_log_diff"] = core.diff_interval(rr, rm, 30, B_CI, 6141 + idx)
    if full:
        out["rule_after_tax"] = core.summary(core.simulate(prices, start, end, held=held, tax_rate=TAX))
        out["mix_after_tax"] = core.summary(core.simulate(prices, start, end, mix_w=w, tax_rate=TAX))
        out["chance_dd_over_30pct_5y"] = core.chance_dd_over(rr, 0.30, 1826, 30, 2000, 7141 + idx)
    return out


# ---------------------------------------------------------------- phases
def phase_discovery(digest: str) -> None:
    out = lock("discovery", digest)
    btc = load_cm("coinmetrics_btc_priceusd.json")
    s, e, ys = WINDOWS["discovery"]
    res = {"plan_sha256": digest, "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           **window_stats(btc, s, e, ys, 4241)}
    res["chosen"] = {t: rule_label(t, rule_param(t, res)) for t in TESTS}
    res["comparison_discovery"] = {t: compare(btc, s, e, t, rule_param(t, res), i, False) for i, t in enumerate(TESTS)}
    save(out, res)
    print(json.dumps(res["chosen"], indent=1))


def verdicts(disc: dict, conf: dict, comp: dict) -> dict:
    h = core.holm({t: conf[t]["p"] for t in TESTS})
    out = {}
    for t in TESTS:
        a = h[t] < 0.05
        if t in ("S1", "S2"):
            b = disc[t]["mean"] != 0 and conf[t]["mean"] != 0 and (disc[t]["mean"] > 0) == (conf[t]["mean"] > 0)
        else:
            best = disc[t]["best"]
            b = conf[t]["means_by_name"][best] > conf[t]["grand_mean"]
        c = comp[t]["rule_minus_mix_total_return"] > 0
        if a and b and c:
            v = "PASS"
        elif t in ("S1", "S2") and conf[t]["mde80"] > MDE_LIMIT:
            v = "INCONCLUSIVE"
        else:
            v = "FAIL"
        out[t] = {"p_raw": conf[t]["p"], "p_holm": h[t], "a_holm_lt_0_05": a, "b_same_sign": b,
                  "c_net_above_equal_exposure_mix": c, "verdict": v}
        if t in ("S1", "S2"):
            out[t]["n_cases"] = conf[t]["n"]
            out[t]["mde80"] = conf[t]["mde80"]
    return out


def phase_confirmation(digest: str) -> None:
    disc_path = OUT / "discovery.json"
    if not disc_path.exists():
        raise SystemExit("run discovery first")
    disc = json.loads(disc_path.read_text("utf-8"))
    out = lock("confirmation", digest)
    btc = load_cm("coinmetrics_btc_priceusd.json")
    s, e, ys = WINDOWS["confirmation"]
    conf = window_stats(btc, s, e, ys, 4141, ci=True)
    save(OUT / "confirmation_partial.json", conf)
    comp = {}
    for i, t in enumerate(TESTS):
        comp[t] = compare(btc, s, e, t, rule_param(t, disc), i, True)
        print(t, "compared", flush=True)
    hold = core.simulate(btc, s, e, mix_w=1.0)
    hold_r = core.daily_returns(hold["navs"])
    btc_hold = {"pre_tax": core.summary(hold),
                "after_tax": core.summary(core.simulate(btc, s, e, mix_w=1.0, tax_rate=TAX)),
                "chance_dd_over_30pct_5y": core.chance_dd_over(hold_r, 0.30, 1826, 30, 2000, 7140)}
    res = {"plan_sha256": digest, "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           **conf, "comparison": comp, "btc_hold": btc_hold, "verdicts": verdicts(disc, conf, comp)}
    save(out, res)
    print(json.dumps(res["verdicts"], indent=1))


def phase_information(digest: str) -> None:
    disc = json.loads((OUT / "discovery.json").read_text("utf-8"))
    if not (OUT / "confirmation.json").exists():
        raise SystemExit("run confirmation first")
    out = lock("information", digest)
    res = {"plan_sha256": digest, "label": "INFORMATION ONLY: no verdict, not in Holm or the running total"}
    eth = load_cm("coinmetrics_eth_priceusd.json")
    basket, umean = load_basket()
    for name, pr, seed in (("ETH", eth, 4341), ("top50_basket", basket, 4441)):
        end = min(INFO[1], max(pr))
        r = window_stats(pr, INFO[0], end, INFO[2], seed)
        r["btc_rules_2019_on"] = {t: compare(pr, D(2019, 1, 1), end, t, rule_param(t, disc), i, False)
                                  for i, t in enumerate(TESTS)}
        if name == "top50_basket":
            r["mean_universe_size"] = umean
        res[name] = r
        save(OUT / "information_partial.json", res)
        print(name, "done", flush=True)
    save(out, res)


def phase_assemble(plan: dict, digest: str) -> None:
    disc = json.loads((OUT / "discovery.json").read_text("utf-8"))
    conf = json.loads((OUT / "confirmation.json").read_text("utf-8"))
    info_p = OUT / "information.json"
    info = json.loads(info_p.read_text("utf-8")) if info_p.exists() else {"status": "not run"}
    acc = json.loads(ACCESS.read_text("utf-8"))
    mt = plan["multiple_testing_count"]
    passes = sum(1 for v in conf["verdicts"].values() if v["verdict"] == "PASS")
    n = mt["total_after"]
    res = {"task": "DEV-041", "plan_id": plan["id"], "plan_sha256": digest,
           "label": "Simulated history, not realised profit, not advice. A PASS is only a candidate for a forward paper test.",
           "inputs": {"btc": acc["files"][0], "eth": acc["files"][1], "dev024_binance": acc["dev024_binance"]},
           "tax": "flat 31% tax parameter (rate 0.31)", "cost_round_trip": 0.003,
           "discovery": disc, "confirmation": conf, "information_only": info,
           "multiple_testing": {"rules_before_since_DEV021": mt["rules_before_this_task_since_DEV021"],
                                "this_task": mt["this_task_counted"], "total": n, "passes_total": passes,
                                "expected_false_passes_at_0_05": round(0.05 * n, 2),
                                "chance_at_least_one_false_pass": round(1 - 0.95 ** n, 3)}}
    RESULTS.write_text(json.dumps(res, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    print("wrote", RESULTS.relative_to(ROOT).as_posix())


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["discovery", "confirmation", "information", "assemble"], required=True)
    a = ap.parse_args(argv)
    plan, digest = verify()
    {"discovery": lambda: phase_discovery(digest), "confirmation": lambda: phase_confirmation(digest),
     "information": lambda: phase_information(digest), "assemble": lambda: phase_assemble(plan, digest)}[a.phase]()


if __name__ == "__main__":
    main()
