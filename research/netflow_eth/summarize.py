"""DEV-042 summary: docs/dev-042-results.json from the two window results, plus markdown tables on stdout.

  python -m research.netflow_eth.summarize
"""
from __future__ import annotations

import json
import pathlib

from research.regime_filter import core as rf

from . import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PRIOR_RULES = 32  # research summary section 2: 23; DEV-040: 5; DEV-041: 4
P = "primary_0.2pct"


def pct(x):
    return "n/a" if x is None else f"{100 * x:+.1f}%"


def running_total(prior: int, added: int, passes: int = 0) -> dict:
    n = prior + added
    return {"rules_before": prior, "rules_this_task": added, "rules_total": n, "passes_total": passes,
            "expected_false_passes": 0.05 * n, "chance_at_least_one_false_pass": 1 - 0.95 ** n}


def main() -> None:
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    w = {k: json.loads((ROOT / "docs" / f"dev-042-{k}-results.json").read_text("utf-8"))
         for k in ("deciding", "replication")}
    out = {"task": "DEV-042", "plan_id": w["deciding"]["plan_id"], "plan_sha256": w["deciding"]["plan_sha256"],
           "windows": {}, "notes": {}}
    for k, r in w.items():
        v2, v9 = r["variants"]["lag2_primary"], r["variants"]["lag9_robustness"]
        cmp_ = r["comparisons"]
        blk = {"range": r["range"], "window_result": r["window_result"], "on_fraction_lag2": v2["on_fraction"],
               "switches_lag2": v2["switches"], "spells_lag2": v2["n_risk_off_spells"],
               "spells_lag9": v9["n_risk_off_spells"], "mix_weight": cmp_["mix_weight"], "by_cost": {}}
        for c in r["window_result"]:
            p = v2["by_cost"][c]["sharpe_diff_bootstrap"]["p_one_sided"]
            blk["by_cost"][c] = {
                "r4_lag2": v2["by_cost"][c]["strategy"], "r4_lag9": v9["by_cost"][c]["strategy"],
                "eth_hold": v2["by_cost"][c]["eth_hold"],
                "sharpe_diff_lag2": v2["by_cost"][c]["sharpe_diff_bootstrap"],
                "sharpe_diff_lag9": v9["by_cost"][c]["sharpe_diff_bootstrap"],
                "holm_p_m1": rf.holm({"R4_ETH": p})["R4_ETH"],
                "mix_before_tax": cmp_["by_cost"][c]["before_tax"]["constant_mix"],
                "r4_sim_before_tax": cmp_["by_cost"][c]["before_tax"]["r4_lag2"],
                "r4_minus_mix_annual_log": cmp_["by_cost"][c]["r4_minus_mix_annual_log"],
                "pb1_beat": {kk: cmp_["by_cost"][c]["pb1_beat_rule_dev025"][kk]
                             for kk in ("strategy", "pb1", "checks", "beats_pb1", "years_sharpe_better", "years_needed")}}
        blk["tax_view_primary"] = {t: {n: {kk: s[kk] for kk in ("total_return", "cagr", "max_drawdown", "tax_paid", "trades")}
                                       for n, s in cmp_["by_cost"][P][t].items()}
                                   for t in ("before_tax", "after_flat_31pct_tax_parameter")}
        blk["chance_dd_over_30pct_in_5y"] = cmp_["by_cost"][P]["chance_dd_over_30pct_in_5y"]
        if "csv_vintage_information_only" in r:
            cv = r["csv_vintage_information_only"]
            blk["csv_vintage_information_only"] = {
                "on_fraction": cv["on_fraction"], "switches": cv["switches"], "spells": cv["n_risk_off_spells"],
                "r4": cv[P]["strategy"], "sharpe_diff": cv[P]["sharpe_diff_bootstrap"],
                "spell_starts": [s["first_off_day"] for s in cv["spells"]]}
        out["windows"][k] = blk
    dec, rep = (out["windows"][k]["window_result"][P]["result"] for k in ("deciding", "replication"))
    out["overall_verdict"] = core.overall_verdict(dec, rep)
    out["overall_verdict_0.5pct"] = core.overall_verdict(*(out["windows"][k]["window_result"]["secondary_0.5pct"]["result"]
                                                         for k in ("deciding", "replication")))
    out["holm"] = "m = 1 rule in this task; Holm p = raw p (see holm_p_m1 per window and cost)"
    out["running_total_since_dev021"] = running_total(PRIOR_RULES, 1, 0)
    out["notes"]["point_in_time"] = ("Flow labels are revised later, so the history is not point-in-time; the ETH "
                                     "May-2026 and Dec-2026 vintages differ materially (docs/dev-042-step1-access.json).")
    out["notes"]["tax"] = "flat 31% tax parameter on realised gains, losses carried forward, all sold at window end"
    (ROOT / "docs" / "dev-042-results.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")

    # ------- markdown helper tables
    for k, r in w.items():
        print(f"\n### {k} {r['range']}")
        v2, v9 = r["variants"]["lag2_primary"], r["variants"]["lag9_robustness"]
        for c in ("primary_0.2pct", "secondary_0.5pct"):
            a, b = v2["by_cost"][c], v9["by_cost"][c]
            mix = r["comparisons"]["by_cost"][c]["before_tax"]["constant_mix"]
            r4s = r["comparisons"]["by_cost"][c]["before_tax"]["r4_lag2"]
            print(c, "R4 lag2", pct(a["strategy"]["net_return"]), round(a["strategy"]["sharpe"], 3), pct(a["strategy"]["max_drawdown"]),
                  "| lag9", pct(b["strategy"]["net_return"]), round(b["strategy"]["sharpe"], 3), pct(b["strategy"]["max_drawdown"]),
                  "| ETH hold", pct(a["eth_hold"]["net_return"]), round(a["eth_hold"]["sharpe"], 3), pct(a["eth_hold"]["max_drawdown"]),
                  "| p2", round(a["sharpe_diff_bootstrap"]["p_one_sided"], 4), [round(x, 3) for x in a["sharpe_diff_bootstrap"]["ci95"]],
                  "d", round(a["sharpe_diff_bootstrap"]["observed"], 3),
                  "| p9", round(b["sharpe_diff_bootstrap"]["p_one_sided"], 4), [round(x, 3) for x in b["sharpe_diff_bootstrap"]["ci95"]],
                  "d", round(b["sharpe_diff_bootstrap"]["observed"], 3),
                  "| mix sim", pct(mix["total_return"]), round(mix["sharpe_daily"], 3), pct(-mix["max_drawdown"]),
                  "| r4 sim", pct(r4s["total_return"]), round(r4s["sharpe_daily"], 3),
                  "| r4-mix", {kk: (round(vv, 4) if isinstance(vv, float) else [round(x, 4) for x in vv])
                               for kk, vv in r["comparisons"]["by_cost"][c]["r4_minus_mix_annual_log"].items()})
            cr = a["criteria_c1_c5"]
            print("   criteria", {kk: cr[kk] for kk in ("C1_sharpe", "C2_drawdown", "C3_return", "C4_years", "C5_p",
                                                      "years_sharpe_better", "years_sharpe_needed")})
            print("   per_year", {y: {kk: vv for kk, vv in v.items()} for y, v in cr["per_year"].items()})
            pb = r["comparisons"]["by_cost"][c]["pb1_beat_rule_dev025"]
            print("   PB1", {kk: round(vv, 3) for kk, vv in pb["strategy"].items()}, {kk: round(vv, 3) for kk, vv in pb["pb1"].items()},
                  pb["checks"], pb["years_sharpe_better"], "/", pb["years_needed"], pb["beats_pb1"])
        print("on", round(v2["on_fraction"], 4), "sw", v2["switches"], "spells", v2["n_risk_off_spells"], "lag9 spells", v9["n_risk_off_spells"])
        print("| Year | R4 lag 2 | ETH hold | R4 lag 9 | mix | BTC hold | checks |")
        a = v2["by_cost"][P]
        mixy = r["comparisons"]["by_cost"][P]["before_tax"]["constant_mix"]["years"]
        btcy = r["comparisons"]["by_cost"][P]["before_tax"]["btc_hold_pb1"]["years"]
        for y, yy in a["years"].items():
            s, h, n9 = yy["strategy"], yy["eth_hold"], v9["by_cost"][P]["years"][y]["strategy"]
            f = lambda q: f"{pct(q['net_return'])} / {q['sharpe']:.2f} / {pct(q['max_drawdown'])}"  # noqa: E731
            py = a["criteria_c1_c5"]["per_year"][y]
            print(f"| {y} | {f(s)} | {f(h)} | {f(n9)} | {pct(mixy.get(y))} | {pct(btcy.get(y))} | "
                  f"Sh {'✅' if py['sharpe_better'] else '❌'} DD {'✅' if py['drawdown_not_deeper'] else '❌'} "
                  f"ret {'✅' if py['return_ok'] else '❌'} |")
        print("spells:")
        for s in v2["spells"]:
            print(f"| {s['first_off_day']} .. {s['last_off_day']} | {s['days']} | {s['trigger_z']:.2f} | "
                  f"{pct(s['eth_return_during_spell'])} | {pct(s['eth_max_drawdown_during_spell'])} | {pct(s['eth_return_30d_after_spell'])} |")
        tv = out["windows"][k]["tax_view_primary"]
        for n in ("r4_lag2", "constant_mix", "eth_hold", "btc_hold_pb1"):
            print(f"| {n} | {pct(tv['before_tax'][n]['total_return'])} | {pct(tv['after_flat_31pct_tax_parameter'][n]['total_return'])} | "
                  f"{pct(tv['before_tax'][n]['cagr'])} | {pct(tv['after_flat_31pct_tax_parameter'][n]['cagr'])} | "
                  f"{100 * tv['before_tax'][n]['max_drawdown']:.1f}% | {tv['before_tax'][n]['trades']} | "
                  f"{100 * out['windows'][k]['chance_dd_over_30pct_in_5y'][n]:.0f}% |")
        if "csv_vintage_information_only" in out["windows"][k]:
            cv = out["windows"][k]["csv_vintage_information_only"]
            print("CSV vintage", round(cv["on_fraction"], 4), cv["switches"], cv["spells"], pct(cv["r4"]["net_return"]),
                  round(cv["r4"]["sharpe"], 3), pct(cv["r4"]["max_drawdown"]), round(cv["sharpe_diff"]["p_one_sided"], 4),
                  round(cv["sharpe_diff"]["observed"], 3))
            api_starts = [s["first_off_day"] for s in v2["spells"]]
            print("   common spell starts", len(set(api_starts) & set(cv["spell_starts"])), "of api", len(api_starts),
                  "csv", len(cv["spell_starts"]), "csv starts", cv["spell_starts"])
    print("\noverall", out["overall_verdict"], out["overall_verdict_0.5pct"], out["running_total_since_dev021"])


if __name__ == "__main__":
    main()
