"""DEV-035 summary JSON from the two once-only run outputs.

Usage: python -m research.funding_carry.report  -> docs/dev-035-results.json
Reads docs/dev-035-development-results.json and docs/dev-035-test-results.json; computes nothing new
except reshaping. All figures are simulated, not real profit.
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def build() -> dict:
    dev = json.loads((ROOT / "docs/dev-035-development-results.json").read_text())
    test = json.loads((ROOT / "docs/dev-035-test-results.json").read_text())
    if dev["plan_sha256"] != test["plan_sha256"]:
        raise SystemExit("plan hash differs between runs")
    rules = {}
    for r in ("C1", "C2"):
        t3, t6 = test["rules"][r]["0.3%"], test["rules"][r]["0.6%"]
        rules[r] = {
            "verdict": test["criteria"][r]["verdict"],
            "criteria": {k: v for k, v in test["criteria"][r].items() if k != "verdict"},
            "test_0.3%": {"cagr": t3["cagr"], "bill_cagr": t3["bill_cagr"], "ann_excess": t3["ann_excess"],
                          "boot95": [t3["bootstrap"]["lo95"], t3["bootstrap"]["hi95"]],
                          "p_one_sided": t3["bootstrap"]["p_one_sided"], "holm_p": test["holm_0.3%"][r],
                          "max_drawdown": t3["max_drawdown"], "halves": t3["halves"],
                          "years": {y: v["ann_excess"] for y, v in t3["years"].items()},
                          "weeks_on": t3["weeks_on"], "weeks": t3["weeks"], "switches": t3["switches"],
                          "liquidations": t3["liquidations"], "worst_rise_vs_short": t3["worst_rise_vs_short"]},
            "test_0.6%": {"cagr": t6["cagr"], "ann_excess": t6["ann_excess"], "max_drawdown": t6["max_drawdown"]},
            "development_0.3%_info_only": {
                "cagr": dev["rules"][r]["0.3%"]["cagr"], "ann_excess": dev["rules"][r]["0.3%"]["ann_excess"],
                "liquidations": dev["rules"][r]["0.3%"]["liquidations"],
                "verdict_info_only": dev["criteria"][r]["verdict"]},
        }
    return {
        "task": "DEV-035", "plan_id": test["plan_id"], "plan_sha256": test["plan_sha256"],
        "simulated": "All figures are simulated backtest results, not real profit.",
        "overall_verdict": "FAIL" if all(v["verdict"] == "FAIL" for v in rules.values()) else "SEE_RULES",
        "rules": rules,
        "pb1_btc_hold_test": test["pb1_btc_hold"],
        "pb1_note": "PB1's beat rule does not decide this verdict: the carry position carries no market exposure.",
        "funding_by_year_test": test["funding_by_year"],
        "bill_rate_mean_pct_test": test["bill_rate_mean_pct"],
        "not_modelled": ["exchange default", "auto-deleveraging", "mark vs last price", "interest on idle margin",
                         "taxes", "access/permission to use perpetuals"],
        "next_steps_ranked": [
            "1. Close the funding-carry line at these settings; no re-tuning on 2023-2026 data (it is spent).",
            "2. Only if the owner confirms perpetuals are usable: pre-register a forward-only test (from 2026-12) of a "
            "capital-efficient variant (idle margin in a bill-yielding collateral), since unpaid idle margin "
            "was the main drag.",
            "3. Low priority: broader universe / other venues (capacity, counterparty risk grow).",
        ],
    }


def main() -> None:
    out = ROOT / "docs/dev-035-results.json"
    out.write_text(json.dumps(build(), indent=1) + "\n", newline="\n")
    print(out)


if __name__ == "__main__":
    main()
