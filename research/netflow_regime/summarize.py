"""Build docs/dev-032-results.json (compact summary) from the frozen dev/test result files.

  python -m research.netflow_regime.summarize
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"


def _r(x, n=4):
    return None if x is None else round(x, n)


def per_year(variant: dict) -> dict:
    out = {}
    for cname, blk in variant["by_cost"].items():
        out[cname] = {y: {"R4_net": _r(v["strategy"]["net_return"]), "BH_net": _r(v["buy_and_hold"]["net_return"]),
                          "R4_sharpe": _r(v["strategy"]["sharpe"], 3), "BH_sharpe": _r(v["buy_and_hold"]["sharpe"], 3),
                          "R4_mdd": _r(v["strategy"]["max_drawdown"]), "BH_mdd": _r(v["buy_and_hold"]["max_drawdown"])}
                      for y, v in blk["years"].items()}
    return out


def main() -> None:
    test = json.loads((DOCS / "dev-032-test-results.json").read_text())
    dev = json.loads((DOCS / "dev-032-dev-results.json").read_text())
    v2, v9 = test["variants"]["lag2_primary"], test["variants"]["lag9_robustness"]
    out = {
        "task": "DEV-032", "plan_id": test["plan_id"], "plan_sha256": test["plan_sha256"],
        "data_sha256": test["data_sha256"], "test_range": test["range"], "test_run_utc": test["run_utc"],
        "history_verdict": test["history_verdict"], "verdict_by_cost": test["verdict"],
        "forward_holdout": test["forward_holdout"],
        "criteria_lag2": {c: {k: v for k, v in b["criteria"].items() if k != "per_year"}
                          for c, b in v2["by_cost"].items()},
        "criteria_lag9": {c: {k: v for k, v in b["criteria"].items() if k != "per_year"}
                          for c, b in v9["by_cost"].items()},
        "full_period": {name: {c: {"R4": b["strategy"], "BH": b["buy_and_hold"],
                                   "bootstrap_p": b["bootstrap_p_one_sided"],
                                   "beat_rule_dev025": {k: b["beat_rule_dev025"][k] for k in
                                                        ("strategy", "pb1", "checks", "beats_pb1",
                                                         "years_sharpe_better", "tax_case")}}
                                for c, b in v["by_cost"].items()}
                        for name, v in test["variants"].items()},
        "holm_R1_R4": test["holm_R1_R4"],
        "per_year_test": {"lag2_primary": per_year(v2), "lag9_robustness": per_year(v9)},
        "spells_test": {"lag2_primary": v2["spells"], "lag9_robustness": v9["spells"]},
        "n_spells_test": {"lag2_primary": v2["n_risk_off_spells"], "lag9_robustness": v9["n_risk_off_spells"]},
        "development_descriptive": {name: {"switches": v["switches"], "n_risk_off_spells": v["n_risk_off_spells"],
                                           "full": {c: {"R4": b["strategy"], "BH": b["buy_and_hold"]}
                                                    for c, b in v["by_cost"].items()},
                                           "per_year": per_year(v)}
                                    for name, v in dev["variants"].items()},
        "caveat_not_point_in_time": ("Coin Metrics exchange address labels are revised after the fact, so the "
                                     "flow history used here is NOT point-in-time. Past decisions in this backtest "
                                     "may use flows that were not knowable on the decision day. The CSV (May-2026 "
                                     "vintage) and API (Dec-2026 vintage) agree exactly, which rules out revisions "
                                     "only between those two dates."),
    }
    (DOCS / "dev-032-results.json").write_text(json.dumps(out, indent=1, default=str) + "\n", newline="\n")
    print("wrote docs/dev-032-results.json")


if __name__ == "__main__":
    main()
