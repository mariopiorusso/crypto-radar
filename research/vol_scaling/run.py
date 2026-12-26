"""DEV-036 runner. Usage: python -m research.vol_scaling.run --window deciding|replication

Verifies the pre-registered plan hash (LF-normalised) and the pinned price-file hash, runs the
rule, BTC hold and the constant-exposure mix at 0.2% and 0.5%, and writes
docs/dev-036-<window>-results.json. Each window may be run once: the run refuses to overwrite.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib

from research.vol_scaling import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-036-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-036-plan.sha256"
PRICE_FILE = ROOT / "data/dev036/raw/coinmetrics_api_priceusd.json"
PRICE_SHA = "821ab87d5fa1c1d6974e1edb6164e19e3b26f4f1fe73ac8f5e78202d7b0281e4"
D = dt.date
WINDOWS = {"deciding": (D(2012, 7, 2), D(2016, 12, 31)), "replication": (D(2017, 1, 2), D(2026, 11, 30))}
COSTS = {"0.2%": 0.002, "0.5%": 0.005}
PRIMARY = "0.2%"


def plan_digest() -> str:
    return hashlib.sha256(PLAN.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify() -> tuple[dict, str]:
    digest = plan_digest()
    recorded = PLAN_SHA.read_text().split()[0]
    if digest != recorded:
        raise SystemExit(f"plan hash mismatch: {digest} != {recorded}")
    ph = hashlib.sha256(PRICE_FILE.read_bytes()).hexdigest()
    if ph != PRICE_SHA:
        raise SystemExit(f"price file hash mismatch: {ph}")
    return json.loads(PLAN.read_text()), digest


def year_slices(start: D, end: D) -> dict:
    return {str(y): (max(start, D(y, 1, 1)), min(end, D(y, 12, 31))) for y in range(start.year, end.year + 1)}


def beat_years(window: str, start: D, end: D) -> dict:
    ys = year_slices(start, end)
    if window == "deciding":
        ys.pop("2012")  # partial first year not counted (plan: 2013-2016)
    return ys


def slice_rets(sim: dict, lo: D, hi: D) -> list[float]:
    return [r for d, r in zip(sim["days"], sim["rets"]) if lo <= d <= hi]


def evaluate(window: str, out_path: pathlib.Path | None = None) -> dict:
    out_path = out_path or ROOT / f"docs/dev-036-{window}-results.json"
    if out_path.exists():
        raise SystemExit(f"{out_path} exists: each window is run once")
    plan, digest = verify()
    prices = core.load_api_prices(PRICE_FILE)
    start, end = WINDOWS[window]
    sig = core.Signal(prices)
    years = year_slices(start, end)
    by = beat_years(window, start, end)
    min_years = len(by) // 2 + 1
    res = {"task": "DEV-036", "plan_id": plan["id"], "plan_sha256": digest, "price_file_sha256": PRICE_SHA,
           "window": window, "from": start.isoformat(), "to_inclusive": end.isoformat(),
           "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "simulated": "All figures are simulated backtest results on reference prices, not real profit.",
           "costs": {}}
    for cname, c in COSTS.items():
        rule = core.simulate(prices, start, end, c, sig.target)
        wbar = core.avg_exposure(rule)
        const = core.simulate(prices, start, end, c, lambda s, w=wbar: w)
        hold = core.simulate(prices, start, end, c, lambda s: 1.0)
        sr, sh, sc = core.summary(rule["rets"]), core.summary(hold["rets"]), core.summary(const["rets"])
        p_const = core.bootstrap_p(rule["rets"], const["rets"])
        p_hold = core.bootstrap_p(rule["rets"], hold["rets"])
        to, nt = core.turnover(rule)
        cto, cnt = core.turnover(const)
        yrs_n = (end - start).days / 365.25
        targets = [t for _, t, _ in rule["targets"]]
        per_year = {}
        for y, (lo, hi) in years.items():
            yto, ynt = core.turnover(rule, lo, hi)
            per_year[y] = {"from": lo.isoformat(), "to": hi.isoformat(),
                           "rule": core.summary(slice_rets(rule, lo, hi)),
                           "hold": core.summary(slice_rets(hold, lo, hi)),
                           "const": core.summary(slice_rets(const, lo, hi)),
                           "rule_avg_exposure": core.avg_exposure(rule, lo, hi),
                           "rule_turnover": yto, "rule_trades": ynt}
        block = {
            "rule": sr, "hold": sh, "const": sc, "const_weight_w_bar": wbar,
            "rule_avg_exposure": wbar, "rule_min_target": min(targets), "rule_max_target": max(targets),
            "weeks": len(targets), "share_weeks_target_below_1": sum(t < 1 for t in targets) / len(targets),
            "rule_turnover_total": to, "rule_turnover_per_year": to / yrs_n, "rule_trades": nt,
            "const_turnover_total": cto, "const_trades": cnt,
            "bootstrap_p_vs_const": p_const, "bootstrap_p_vs_hold": p_hold,
            "checks": core.window_checks(sr, sh, sc, p_const, require_p=(window == "deciding")),
            "per_year": per_year,
            "beat_rule_dev025": core.beat_rule(rule, prices, by, c, min_years),
            "rule_trades_list": rule["trades"],
        }
        res["costs"][cname] = block
        out_path.write_text(json.dumps(res, indent=1) + "\n", newline="\n")  # save incrementally
    res["window_pass_primary"] = res["costs"][PRIMARY]["checks"]["window_pass"]
    res["window_pass_secondary_0.5%"] = res["costs"]["0.5%"]["checks"]["window_pass"]
    out_path.write_text(json.dumps(res, indent=1) + "\n", newline="\n")
    return res


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", choices=tuple(WINDOWS), required=True)
    a = ap.parse_args(argv)
    r = evaluate(a.window)
    for cname, b in r["costs"].items():
        print(cname, {k: b[k] for k in ("rule", "hold", "const", "const_weight_w_bar", "bootstrap_p_vs_const",
                                        "rule_turnover_per_year", "rule_trades", "checks")})


if __name__ == "__main__":
    main()
