"""DEV-036 summary: reads the two window results files and writes docs/dev-036-results.json.

  python -m research.vol_scaling.report   (prints markdown tables used in docs/dev-036-results.md)
No new evaluation: it only reshapes figures already produced by run.py.
"""
from __future__ import annotations

import json
import pathlib

from research.vol_scaling import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/dev-036-results.json"


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def main() -> None:
    w = {k: json.loads((ROOT / f"docs/dev-036-{k}-results.json").read_text()) for k in ("deciding", "replication")}
    verdict = core.overall_verdict(w["deciding"]["window_pass_primary"], w["replication"]["window_pass_primary"])
    verdict_05 = core.overall_verdict(w["deciding"]["window_pass_secondary_0.5%"],
                                      w["replication"]["window_pass_secondary_0.5%"])
    out = {"task": "DEV-036", "plan_id": w["deciding"]["plan_id"], "plan_sha256": w["deciding"]["plan_sha256"],
           "price_file_sha256": w["deciding"]["price_file_sha256"],
           "verdict": verdict, "verdict_at_0.5%_sensitivity": verdict_05,
           "simulated": "All figures are simulated backtest results on reference prices, not real profit.",
           "caveat": "Early BTC prices (2010-2016) came from thin, fragile exchanges (Mt. Gox until Feb 2014, then "
                     "Bitstamp, BTC-e, Bitfinex); reference prices are not tradable size and costs then were "
                     "probably higher than 0.2%/0.5%.",
           "windows": {}}
    for k, r in w.items():
        out["windows"][k] = {"from": r["from"], "to_inclusive": r["to_inclusive"], "costs": {}}
        for c, b in r["costs"].items():
            out["windows"][k]["costs"][c] = {
                key: b[key] for key in ("rule", "hold", "const", "const_weight_w_bar", "rule_avg_exposure",
                                        "share_weeks_target_below_1", "rule_min_target", "rule_turnover_total",
                                        "rule_turnover_per_year", "rule_trades", "bootstrap_p_vs_const",
                                        "bootstrap_p_vs_hold", "checks")}
            br = b["beat_rule_dev025"]
            out["windows"][k]["costs"][c]["beat_rule_dev025"] = {
                kk: br[kk] for kk in ("rule", "pb1", "years_counted", "years_sharpe_better", "years_required",
                                      "literal_at_least_3", "checks", "beats_pb1", "tax_case")}
            out["windows"][k]["costs"][c]["per_year"] = b["per_year"]
    OUT.write_text(json.dumps(out, indent=1) + "\n", newline="\n")

    print(f"verdict {verdict}; at 0.5% {verdict_05}\n")
    for k, r in w.items():
        b = r["costs"]["0.2%"]
        print(f"### {k} {r['from']}..{r['to_inclusive']} at 0.2%\n")
        print("| | Rule | BTC hold | Constant mix |\n|---|---:|---:|---:|")
        for m, f in (("net_return", pct), ("sharpe", lambda x: f"{x:.2f}"), ("max_drawdown", pct)):
            print(f"| {m} | {f(b['rule'][m])} | {f(b['hold'][m])} | {f(b['const'][m])} |")
        print(f"\nw_bar {b['const_weight_w_bar']:.3f}; p_const {b['bootstrap_p_vs_const']:.3f}; p_hold "
              f"{b['bootstrap_p_vs_hold']:.3f}; turnover/yr {b['rule_turnover_per_year']:.2f}; trades "
              f"{b['rule_trades']}; weeks<1 {b['share_weeks_target_below_1']:.2f}; min target {b['rule_min_target']:.2f}")
        print("0.5%:", {m: (round(r['costs']['0.5%'][s][m], 3)) for s in ("rule", "hold", "const")
                        for m in ("sharpe",)}, r["costs"]["0.5%"]["checks"])
        print("\n| Year | Rule ret | Hold ret | Const ret | Rule Sh | Hold Sh | Const Sh | Rule MDD | Hold MDD | "
              "Const MDD | Avg exp | Turnover | Trades |\n|---|" + "---:|" * 12)
        for y, v in b["per_year"].items():
            print(f"| {y} | {pct(v['rule']['net_return'])} | {pct(v['hold']['net_return'])} | "
                  f"{pct(v['const']['net_return'])} | {v['rule']['sharpe']:.2f} | {v['hold']['sharpe']:.2f} | "
                  f"{v['const']['sharpe']:.2f} | {pct(v['rule']['max_drawdown'])} | {pct(v['hold']['max_drawdown'])} | "
                  f"{pct(v['const']['max_drawdown'])} | {v['rule_avg_exposure']:.2f} | {v['rule_turnover']:.2f} | "
                  f"{v['rule_trades']} |")
        br = b["beat_rule_dev025"]
        print(f"\nbeat: rule {br['rule']} pb1 {br['pb1']} years {br['years_sharpe_better']}/{br['years_counted']} "
              f"checks {br['checks']} beats {br['beats_pb1']}")
        br5 = r["costs"]["0.5%"]["beat_rule_dev025"]
        print(f"beat 0.5%: {br5['checks']} beats {br5['beats_pb1']}\n")


if __name__ == "__main__":
    main()
