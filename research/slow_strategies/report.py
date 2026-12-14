"""Render DEV-024 result tables (markdown) from the results JSON files.

Usage: python -m research.slow_strategies.report > data/dev024/tables.md
The narrative in docs/dev-024-results.md is written by hand around these tables.
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAMES = ("BTC_BH", "EW", "M1", "M2", "F1", "M1F")


def pct(x, d=1):
    return "n/a" if x is None else f"{100 * x:.{d}f}%"


def num(x, d=2):
    return "n/a" if x is None else f"{x:.{d}f}"


def load(period: str) -> dict | None:
    p = ROOT / "docs" / f"dev-024-{period}-results.json"
    return json.loads(p.read_text()) if p.exists() else None


def side_by_side(ins: dict, oos: dict, cost: str) -> str:
    h = ("| Strategy | Period | CAGR | Net total | Vol | Sharpe | Sortino | Max DD | Calmar | "
         "Turnover/wk | Cost drag (CAGR) | Weeks in cash |")
    lines = [h, "|" + "---|" * 12]
    for s in NAMES:
        for label, res in (("IS 2018-21", ins), ("OOS 2022-26/11", oos)):
            if res is None:
                continue
            m = res["strategies"][s]["by_cost"][cost]["summary"]
            lines.append(f"| {s} | {label} | {pct(m['cagr'])} | {pct(m['net_total_return'])} | "
                         f"{pct(m['volatility'])} | {num(m['sharpe'])} | {num(m['sortino'])} | "
                         f"{pct(m['max_drawdown'])} | {num(m['calmar'])} | {pct(m['weekly_turnover'])} | "
                         f"{pct(m.get('cost_drag_cagr'))} | {pct(m['share_weeks_in_cash'], 0)} |")
    return "\n".join(lines)


def years_table(res: dict, cost: str) -> str:
    years = sorted(res["strategies"]["BTC_BH"]["by_cost"][cost]["summary"]["years"])
    lines = ["| Strategy | " + " | ".join(years) + " |", "|---|" + "---|" * len(years)]
    for s in NAMES:
        ys = res["strategies"][s]["by_cost"][cost]["summary"]["years"]
        lines.append(f"| {s} | " + " | ".join(
            f"{pct(ys[y]['return'], 0)} (S {num(ys[y]['sharpe'], 2)})" if y in ys else "n/a" for y in years) + " |")
    return "\n".join(lines)


def cost_table(res: dict) -> str:
    lines = ["| Strategy | CAGR @0.2% | CAGR @0.5% | CAGR @1.0% | Sharpe @0.2% | Sharpe @0.5% | Sharpe @1.0% |",
             "|---|---|---|---|---|---|---|"]
    for s in NAMES:
        b = res["strategies"][s]["by_cost"]
        lines.append(f"| {s} | " + " | ".join(pct(b[c]["summary"]["cagr"]) for c in ("0.2pct", "0.5pct", "1.0pct"))
                     + " | " + " | ".join(num(b[c]["summary"]["sharpe"]) for c in ("0.2pct", "0.5pct", "1.0pct"))
                     + " |")
    return "\n".join(lines)


def stats_table(res: dict) -> str:
    lines = ["| Strategy | Excess vs | Mean weekly excess @0.5% | p one-sided | Holm p @0.2% | Holm p @0.5% | "
             "Holm p @1.0% |", "|---|---|---|---|---|---|---|"]
    for s in ("M1", "M2", "F1", "M1F"):
        b = res["strategies"][s]["by_cost"]
        lines.append(f"| {s} | {b['0.5pct']['excess_vs']} | {pct(b['0.5pct']['mean_weekly_excess'], 3)} | "
                     f"{num(b['0.5pct']['bootstrap_p_one_sided'], 4)} | "
                     + " | ".join(num(b[c]["holm_p"], 4) for c in ("0.2pct", "0.5pct", "1.0pct")) + " |")
    return "\n".join(lines)


def verdict_table(res: dict) -> str:
    lines = ["| Strategy | Criteria (test, 0.5% cost) | History verdict | Forward holdout |", "|---|---|---|---|"]
    for s in ("M1", "M2", "F1", "M1F"):
        c = res["strategies"][s]["by_cost"]["0.5pct"]["criteria"]
        crit = "; ".join(f"{k}={v}" for k, v in c.items() if k != "verdict")
        lines.append(f"| {s} | {crit} | **{c['verdict']}** | {res['verdicts'][s]['forward_holdout']} |")
    return "\n".join(lines)


def main() -> None:
    ins, oos = load("in-sample"), load("test")
    print("## Main case, 0.5% round trip\n")
    print(side_by_side(ins, oos, "0.5pct"))
    for cost in ("0.2pct", "1.0pct"):
        print(f"\n## Sensitivity, {cost}\n")
        print(side_by_side(ins, oos, cost))
    for label, res in (("In-sample", ins), ("Out-of-sample", oos)):
        if res:
            print(f"\n## {label} per calendar year, 0.5% (return, S = Sharpe)\n")
            print(years_table(res, "0.5pct"))
            print(f"\n## {label} cost sensitivity\n")
            print(cost_table(res))
    if oos:
        print("\n## Bootstrap (4-week circular blocks, 10,000 resamples), Holm m = 4\n")
        print(stats_table(oos))
        print("\n## Verdicts\n")
        print(verdict_table(oos))


if __name__ == "__main__":
    main()
