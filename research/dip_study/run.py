"""DEV-040 runner. Each window is run once; its output is saved and a second run is refused.

  python -m research.dip_study.run --window development
  python -m research.dip_study.run --window test
  python -m research.dip_study.run --window replication
  python -m research.dip_study.run --window eth
  python -m research.dip_study.run --assemble     # docs/dev-040-results.json from the saved outputs

The runner checks the plan bytes against docs/prereg/dev-040-plan.sha256 and every input against
docs/dev-040-step1-access.json before computing anything.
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

from research.dip_study import core
from research.dip_study.gpr import read_dta118

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-040-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-040-plan.sha256"
ACCESS = ROOT / "docs/dev-040-step1-access.json"
RAW = ROOT / "data/dev040/raw"
OUT = ROOT / "data/dev040/out"
RESULTS = ROOT / "docs/dev-040-results.json"
RULES = ["D0", "D1", "D2", "D3", "D4"]
TAX = 0.31
REPS, BLOCK = 10_000, 3
WINDOWS = {
    "development": ("2018-02-01", "2021-12-31", RULES, 4140, "btc"),
    "test": ("2022-01-01", "2026-11-30", RULES, 4040, "btc"),
    "replication": ("2012-01-01", "2017-12-31", ["D0", "D2", "D4"], 4240, "btc"),
    "eth_development": ("2018-02-01", "2021-12-31", RULES, 4340, "eth"),
    "eth_test": ("2022-01-01", "2026-11-30", RULES, 4440, "eth"),
}
HALVES = (("2022-01-01", "2024-06-15"), ("2024-06-16", "2026-11-30"))


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_integrity() -> str:
    want = PLAN_SHA.read_text("utf-8").split()[0]
    got = sha256(PLAN)
    if got != want:
        raise SystemExit(f"plan SHA-256 mismatch: {got} != {want}")
    bad = [f["path"] for f in json.loads(ACCESS.read_text("utf-8"))["files"]
           if not (ROOT / f["path"]).exists() or sha256(ROOT / f["path"]) != f["sha256"]]
    if bad:
        raise SystemExit(f"input mismatch: {bad[:5]}")
    return got


def load_prices(asset: str) -> dict:
    rows = json.loads((RAW / f"coinmetrics_{asset}_priceusd.json").read_text("utf-8"))["data"]
    return {dt.date.fromisoformat(r["time"][:10]): float(r["PriceUSD"]) for r in rows if r.get("PriceUSD")}


def load_fng() -> dict:
    rows = json.loads((RAW / "fear_greed.json").read_text("utf-8"))["data"]
    return {dt.datetime.fromtimestamp(int(r["timestamp"]), dt.timezone.utc).date(): int(r["value"]) for r in rows}


def load_funding() -> tuple:
    ev = {}
    for r in json.loads((RAW / "funding_fapi_2019.json").read_text("utf-8"))["data"]:
        ev[int(r["fundingTime"]) // 1000] = (int(r["fundingTime"]), float(r["fundingRate"]))
    for z in sorted((RAW / "funding_bv").glob("*.zip")):  # later segment wins on the same second
        with zipfile.ZipFile(z) as zf:
            text = zf.read(zf.namelist()[0]).decode("utf-8")
        for r in csv.DictReader(io.StringIO(text)):
            t = int(r["calc_time"])
            ev[t // 1000] = (t, float(r["last_funding_rate"]) * 8 / float(r["funding_interval_hours"]))
    items = sorted(ev.values())
    return [t for t, _ in items], [v for _, v in items]


def load_gpr() -> dict:
    names, rows = read_dta118((RAW / "data_gpr_daily_recent.dta").read_bytes())
    i, j = names.index("DAY"), names.index("GPRD")
    return {dt.date(int(r[i][:4]), int(r[i][4:6]), int(r[i][6:8])): float(r[j]) for r in rows if r[j] is not None}


def rule_block(prices, signal, start, end, seed, rule_index, bench, with_halves) -> dict:
    trades = core.run_trades(prices, signal, start, end)
    n = len(trades)
    x = [t["net_0.3"] - bench for t in trades]
    bs = core.bootstrap_mean(x, BLOCK, REPS, seed + rule_index)
    bn = core.bootstrap_mean([t["net_0.3"] for t in trades], BLOCK, REPS, seed + rule_index)
    pre, held = core.strategy_daily(prices, trades, start, end, 0.003)
    days = len(pre)
    w = len(held) / days
    mix = core.mix_daily(prices, w, start, end)
    taxed = core.after_tax_daily(prices, trades, start, end, 0.003, TAX)
    mean = lambda v: sum(v) / len(v) if v else None  # noqa: E731
    out = {
        "n_trades": n,
        "mean_gross": mean([t["gross"] for t in trades]),
        "mean_net_0.3": mean([t["net_0.3"] for t in trades]),
        "mean_net_0.6": mean([t["net_0.6"] for t in trades]),
        "median_net_0.3": sorted(t["net_0.3"] for t in trades)[n // 2] if n else None,
        "win_rate_0.3": mean([1.0 if t["net_0.3"] > 0 else 0.0 for t in trades]),
        "mean_net_0.3_ci95": bn["ci"],
        "benchmark_14d": bench,
        "mean_excess_0.3": mean(x),
        "mean_excess_0.3_ci95": bs["ci"],
        "mean_excess_0.6": (mean([t["net_0.6"] for t in trades]) - bench) if n else None,
        "p_raw": bs["p"],
        "exposure_share": w,
        "rule_0.3": core.summary(pre),
        "equal_exposure_mix": core.summary(mix),
        "rule_after_tax": core.summary(taxed),
        "income": {
            "trades_per_year": n / (days / 365.25),
            "share_of_days_invested": w,
            "yearly_before_tax": core.yearly(pre, start),
            "yearly_after_tax": core.yearly(taxed, start),
            "max_consecutive_losing_trades": core.max_losing_streak(trades),
            "longest_underwater_days_before_tax": core.longest_underwater(pre),
            "longest_underwater_days_after_tax": core.longest_underwater(taxed),
        },
        "trades": trades,
        "_boot_net_means": bn.get("means"),
        "_daily": pre, "_mix": mix,
    }
    yb, ya = out["income"]["yearly_before_tax"], out["income"]["yearly_after_tax"]
    out["income"]["worst_year_before_tax"] = min(yb.items(), key=lambda kv: kv[1])
    out["income"]["worst_year_after_tax"] = min(ya.items(), key=lambda kv: kv[1])
    if with_halves:
        hs = []
        for a, b in HALVES:
            v = [t["net_0.3"] for t in trades if a <= t["signal"] <= b]
            hs.append({"from": a, "to": b, "n": len(v), "mean_net_0.3": mean(v)})
        out["halves"] = hs
    return out


def run_window(name: str) -> None:
    plan_sha = check_integrity()
    path = OUT / f"{name}.json"
    if path.exists():
        raise SystemExit(f"{name} was already run ({path}); each window is run once")
    s, e, rules, seed, asset = WINDOWS[name]
    start, end = dt.date.fromisoformat(s), dt.date.fromisoformat(e)
    prices = load_prices(asset)
    ftimes, frates = load_funding()
    g7 = core.g7_series(load_gpr())
    fns = core.make_rules(prices, load_fng(), ftimes, frates, g7)
    bench = core.benchmark_14d(prices, start, end)
    res = {"window": name, "start": s, "end": e, "asset": asset, "plan_sha256": plan_sha,
           "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "benchmark_14d": bench, "PB1": core.summary(core.hold_daily(prices, start, end)), "rules": {}}
    is_test = name == "test"
    for rname in rules:
        k = RULES.index(rname)
        blk = rule_block(prices, fns[rname], start, end, seed, k, bench, is_test)
        res["rules"][rname] = blk
        print(name, rname, "n", blk["n_trades"], flush=True)
    pvals = {r: res["rules"][r]["p_raw"] for r in rules}
    res["holm"] = core.holm(pvals)
    if is_test:
        pb1 = core.hold_daily(prices, start, end)
        res["PB1_chance_dd_gt_30pct_5y"] = core.chance_dd(pb1, 1826, 30, 2000, 7039)
        d0 = res["rules"]["D0"]
        for rname in rules:
            r = res["rules"][rname]
            k = RULES.index(rname)
            r["sharpe_diff_vs_mix_ci95"] = core.sharpe_diff_ci(r["_daily"], r["_mix"], 30, 2000, 6040 + k)
            r["chance_dd_gt_30pct_5y"] = core.chance_dd(r["_daily"], 1826, 30, 2000, 7040 + k)
            if rname != "D0" and r["n_trades"] >= BLOCK:
                b = core.bootstrap_mean([t["net_0.3"] for t in r["trades"]], BLOCK, REPS, 5040 + k)
                r["diff_vs_D0"] = {"mean_net_0.3": r["mean_net_0.3"] - d0["mean_net_0.3"],
                                   "ci95": core.diff_interval(b["means"], d0["_boot_net_means"])}
            r["criteria"] = criteria(r, res["holm"][rname])
            print(rname, r["criteria"]["verdict"], flush=True)
    for r in res["rules"].values():
        for k in ("_boot_net_means", "_daily", "_mix"):
            r.pop(k, None)
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, indent=1, default=str) + "\n", newline="\n")


def criteria(r: dict, holm_p) -> dict:
    n = r["n_trades"]
    a = n > 0 and r["mean_excess_0.3"] > 0 and holm_p is not None and holm_p < 0.05
    b = all(h["n"] > 0 and h["mean_net_0.3"] > 0 for h in r["halves"])
    c = (r["rule_0.3"]["sharpe"] > r["equal_exposure_mix"]["sharpe"]
         and r["rule_0.3"]["max_drawdown"] <= r["equal_exposure_mix"]["max_drawdown"]) if n else False
    d = n > 0 and r["mean_excess_0.6"] > 0
    if n < 20:
        v = "INCONCLUSIVE"
    else:
        v = "PASS" if (a and b and c and d) else "FAIL"
    return {"a": a, "b": b, "c": c, "d": d, "holm_p": holm_p, "n_test_trades": n, "verdict": v}


def assemble() -> None:
    check_integrity()
    out = {"task": "DEV-040", "plan": "docs/prereg/dev-040-plan.json",
           "plan_sha256": PLAN_SHA.read_text("utf-8").split()[0],
           "tax_note": "flat 31% tax parameter", "windows": {}}
    for name in WINDOWS:
        p = OUT / f"{name}.json"
        if p.exists():
            out["windows"][name] = json.loads(p.read_text("utf-8"))
    RESULTS.write_text(json.dumps(out, indent=1) + "\n", newline="\n")
    print("wrote", RESULTS)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", choices=list(WINDOWS))
    ap.add_argument("--assemble", action="store_true")
    a = ap.parse_args(argv)
    if a.assemble:
        assemble()
    elif a.window:
        run_window(a.window)
    else:
        ap.error("give --window or --assemble")


if __name__ == "__main__":
    main()
