"""DEV-042 runner. Implements docs/prereg/dev-042-plan.json (PR-DEV042-v1).

  python -m research.netflow_eth.run --window deciding      # exactly once (lock file)
  python -m research.netflow_eth.run --window replication   # exactly once, after deciding

Partial results go to data/dev042/results/<window>_results.json after each variant; the final JSON
goes to docs/dev-042-<window>-results.json.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib

from research.calendar_study import core as cal
from research.netflow_regime import core as nf
from research.netflow_regime.run import plan_digest
from research.regime_filter import core as rf
from research.regime_filter.run import _csv_rows, _day, _norm_seconds, save

from . import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-042-plan.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-042-plan.sha256"
RAW = ROOT / "data" / "dev042" / "raw"
OUT = ROOT / "data" / "dev042" / "results"
ACCESS = ROOT / "docs" / "dev-042-step1-access.json"
API_SHA = "d661d68f74f888a7cb2b9e2113047d8d98218dd7b9f09fb3a927ca841c487992"
CSV_SHA = "46b18f3df967405374b1f6ee8a3d11ee1b7a5b176ac9fb4342caf6bf8648f2cc"
SIM_START = dt.date(2018, 3, 1)
NOMINAL_DECIDING_START = dt.date(2018, 9, 1)
WINDOWS = {"deciding": (NOMINAL_DECIDING_START, dt.date(2022, 12, 31)),
           "replication": (dt.date(2023, 1, 1), dt.date(2026, 11, 30))}
YEARS = {"deciding": {"2018": (dt.date(2018, 9, 1), dt.date(2018, 12, 31)),
                      **{str(y): (dt.date(y, 1, 1), dt.date(y, 12, 31)) for y in range(2019, 2023)}},
         "replication": {**{str(y): (dt.date(y, 1, 1), dt.date(y, 12, 31)) for y in range(2023, 2026)},
                         "2026": (dt.date(2026, 1, 1), dt.date(2026, 11, 30))}}
COSTS = {"primary_0.2pct": 0.002, "secondary_0.5pct": 0.005}
LAGS = {"lag2_primary": 2, "lag9_robustness": 9}


def verify_plan() -> tuple[dict, str]:
    b = PLAN.read_bytes()
    digest = plan_digest(b)
    recorded = PLAN_SHA.read_text().split()[0]
    if digest != recorded:
        raise SystemExit(f"plan hash {digest} != recorded {recorded}; refusing to run")
    return json.loads(b), digest


def _sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_flows_api(raw: pathlib.Path = RAW, check_hash: bool = True) -> tuple[dict, dict]:
    p = raw / "coinmetrics_eth_flows_api.json"
    if check_hash and _sha(p) != API_SHA:
        raise SystemExit("API flow file hash differs from the plan; refusing to run")
    fin, fout = {}, {}
    for r in json.loads(p.read_text("utf-8"))["data"]:
        if r.get("FlowInExNtv") not in (None, "") and r.get("FlowOutExNtv") not in (None, ""):
            d = dt.date.fromisoformat(r["time"][:10])
            fin[d], fout[d] = float(r["FlowInExNtv"]), float(r["FlowOutExNtv"])
    return fin, fout


def load_flows_csv(raw: pathlib.Path = RAW, check_hash: bool = True) -> tuple[dict, dict]:
    p = raw / "coinmetrics_eth.csv"
    if check_hash and _sha(p) != CSV_SHA:
        raise SystemExit("CSV flow file hash differs from the plan; refusing to run")
    fin, fout = {}, {}
    for r in csv.DictReader(io.StringIO(p.read_text("utf-8"))):
        if r.get("FlowInExNtv") and r.get("FlowOutExNtv"):
            d = dt.date.fromisoformat(r["time"][:10])
            fin[d], fout[d] = float(r["FlowInExNtv"]), float(r["FlowOutExNtv"])
    return fin, fout


def load_close(symbol: str, raw: pathlib.Path = RAW) -> dict:
    out = {}
    for p in sorted((raw / "spot_1d" / symbol).glob("*.zip")):
        for row in _csv_rows(p):
            out[_day(_norm_seconds(int(row[0])))] = float(row[4])
    return out


def verify_prices(raw: pathlib.Path = RAW) -> None:
    from .fetch import dev024_expected, zip_path
    bad = [f"{s}/{m}" for (s, m), (_, h) in dev024_expected().items()
           if not zip_path(s, m, raw).exists() or _sha(zip_path(s, m, raw)) != h]
    if bad:
        raise SystemExit(f"price zips differ from DEV-024 checksums: {bad[:5]}")


def deciding_start(s7: dict) -> dt.date:
    """Plan: 2018-09-01, or the first D with a full 365-value Z history at D-9 if later."""
    d = NOMINAL_DECIDING_START
    while core.full_history_count(s7, d - 9 * rf.DAY) < nf.HISTORY:
        d += rf.DAY
    return d


def evaluate_lag(z: dict, close: dict, lag: int, start: dt.date, end: dt.date, years: dict) -> dict:
    raw = nf.raw_r4(z, lag)
    states = rf.run_states(raw, SIM_START, end)
    r = rf.btc_returns(close, start, end)  # generic close-to-close returns; here ETH
    spells = nf.off_spells(states, start, end)
    res = {"lag_days": lag, "switches": rf.switches(states, start, end),
           "on_fraction": rf.on_fraction(states, start, end), "state_on_first_day": states[start],
           "n_risk_off_spells": len(spells),
           "spells": core.rename_spells(nf.spell_detail(spells, close, z, lag, end)), "by_cost": {}}
    for cname, c in COSTS.items():
        s = rf.strategy_returns(states, r, start, end, c)
        b = rf.bh_returns(r, start, end, c)
        blk = {"strategy": rf.summary(s), "eth_hold": rf.summary(b), "years": {}}
        for y, (ys, ye) in years.items():
            blk["years"][y] = {"strategy": rf.summary(rf.strategy_returns(states, r, ys, ye, c)),
                               "eth_hold": rf.summary(rf.bh_returns(r, ys, ye, c))}
        blk["sharpe_diff_bootstrap"] = core.boot_sharpe_diff(s, b)
        p = blk["sharpe_diff_bootstrap"]["p_one_sided"]
        blk["criteria_c1_c5"] = core.criteria_c1_c5(
            blk["strategy"], blk["eth_hold"], {y: (v["strategy"], v["eth_hold"]) for y, v in blk["years"].items()}, p)
        res["by_cost"][cname] = blk
    return res, states


def comparisons(states: dict, close: dict, close_btc: dict, start: dt.date, end: dt.date, years: dict) -> dict:
    """Constant mix (C6), PB1 beat rule, tax view and planning-limit drawdown chance."""
    w = rf.on_fraction(states, start, end)
    held = core.held_from_states(states)
    r_eth = rf.btc_returns(close, start, end)
    r_btc = rf.btc_returns(close_btc, start, end)
    out = {"mix_weight": w, "by_cost": {}}
    for cname, c in COSTS.items():
        blk = {}
        for tax_name, rate in (("before_tax", 0.0), ("after_flat_31pct_tax_parameter", core.TAX_RATE)):
            sims = {"r4_lag2": cal.simulate(close, start, end, held=held, tax_rate=rate, side=c),
                    "constant_mix": cal.simulate(close, start, end, mix_w=w, tax_rate=rate, side=c),
                    "eth_hold": cal.simulate(close, start, end, held=lambda d: True, tax_rate=rate, side=c),
                    "btc_hold_pb1": cal.simulate(close_btc, start, end, held=lambda d: True, tax_rate=rate,
                                                 side=core.PB1_SIDE)}
            blk[tax_name] = {k: core.sim_summary(v) for k, v in sims.items()}
            if rate == 0.0:
                rets = {k: cal.daily_returns(v["navs"]) for k, v in sims.items()}
                blk["C6_r4_sharpe_above_mix"] = (blk[tax_name]["r4_lag2"]["sharpe_daily"]
                                                 > blk[tax_name]["constant_mix"]["sharpe_daily"])
                blk["r4_minus_mix_annual_log"] = cal.diff_interval(rets["r4_lag2"], rets["constant_mix"],
                                                                   core.BLOCK, 2000, core.SEED_AUX)
                if cname == "primary_0.2pct":
                    blk["chance_dd_over_30pct_in_5y"] = {
                        k: cal.chance_dd_over(v, core.DD_LIMIT, core.DD_HORIZON, core.BLOCK, core.DD_PATHS,
                                              core.SEED_AUX) for k, v in rets.items()}
        blk["pb1_beat_rule_dev025"] = core.pb1_beat(states, r_eth, r_btc, start, end, years, c)
        out["by_cost"][cname] = blk
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", choices=sorted(WINDOWS), required=True)
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    fin_all, fout_all = load_flows_api()
    verify_prices()
    eth_all, btc_all = load_close("ETHUSDT"), load_close("BTCUSDT")

    final = ROOT / "docs" / f"dev-042-{a.window}-results.json"
    lock = OUT / f"{a.window}.lock"
    if lock.exists() or final.exists():
        raise SystemExit(f"{a.window} already run once (lock or results file exists); refusing to rerun")
    if a.window == "replication" and not (ROOT / "docs" / "dev-042-deciding-results.json").exists():
        raise SystemExit("run the deciding window first")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(dt.datetime.now(dt.timezone.utc).isoformat() + f" plan_sha256={digest}\n")

    start, end = WINDOWS[a.window]
    years = YEARS[a.window]
    # no access to anything after the window end
    fin = {d: v for d, v in fin_all.items() if d <= end}
    fout = {d: v for d, v in fout_all.items() if d <= end}
    close = {d: v for d, v in eth_all.items() if d <= end}
    close_btc = {d: v for d, v in btc_all.items() if d <= end}
    s7 = nf.s7_series(fin, fout)
    if a.window == "deciding":
        st = deciding_start(s7)
        if st != NOMINAL_DECIDING_START:
            raise SystemExit(f"deciding start would be {st}, not 2018-09-01 as the plan asserts; stop")
    z = nf.z_series(s7)
    partial = OUT / f"{a.window}_results.json"
    res = {"task": "DEV-042", "plan_id": plan["id"], "plan_sha256": digest, "window": a.window,
           "range": [start.isoformat(), end.isoformat()],
           "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "data_sha256": {"coinmetrics_eth_flows_api.json": API_SHA,
                           "prices": "DEV-024 checksums, docs/dev-042-step1-access.json dev024_binance"},
           "inputs_last_day": {"eth_close": max(close).isoformat(), "btc_close": max(close_btc).isoformat(),
                               "flows": max(fin).isoformat()},
           "variants": {}, "complete": False}
    states2 = None
    for name, lag in LAGS.items():
        res["variants"][name], st_ = evaluate_lag(z, close, lag, start, end, years)
        if lag == 2:
            states2 = st_
        save(partial, res)
        print("saved", name, flush=True)
    res["comparisons"] = comparisons(states2, close, close_btc, start, end, years)
    save(partial, res)
    print("saved comparisons", flush=True)
    if a.window == "deciding":
        cfin, cfout = load_flows_csv()
        cz = nf.z_series(nf.s7_series({d: v for d, v in cfin.items() if d <= end},
                                      {d: v for d, v in cfout.items() if d <= end}))
        v = evaluate_lag(cz, close, 2, start, end, years)[0]
        res["csv_vintage_information_only"] = {
            "flows_sha256": CSV_SHA, "lag_days": 2, "switches": v["switches"], "on_fraction": v["on_fraction"],
            "n_risk_off_spells": v["n_risk_off_spells"], "primary_0.2pct": v["by_cost"]["primary_0.2pct"],
            "spells": v["spells"]}
    res["window_result"] = {}
    for cname in COSTS:
        c = res["variants"]["lag2_primary"]["by_cost"][cname]["criteria_c1_c5"]
        c6 = res["comparisons"]["by_cost"][cname]["C6_r4_sharpe_above_mix"]
        c7 = res["variants"]["lag9_robustness"]["by_cost"][cname]["sharpe_diff_bootstrap"]["observed"] > 0
        res["window_result"][cname] = {
            "C1_sharpe": c["C1_sharpe"], "C2_drawdown": c["C2_drawdown"], "C3_return": c["C3_return"],
            "C4_years": c["C4_years"], "C5_p": c["C5_p"], "C6_mix": c6, "C7_lag9_sign": c7,
            "n_risk_off_spells_lag2": res["variants"]["lag2_primary"]["n_risk_off_spells"],
            "result": core.window_result(c, c6, c7, res["variants"]["lag2_primary"]["n_risk_off_spells"])}
    res["complete"] = True
    save(partial, res)
    save(final, res)
    print(json.dumps(res["window_result"], indent=1))
    print("wrote", final.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
