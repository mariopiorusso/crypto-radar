"""Render the DEV-038 results JSON as markdown tables (stdout or --out file).

  python -m research.allocation.report [--json docs/benchmarks/dev-038-allocation.json]
"""
from __future__ import annotations

import argparse
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
WNAMES = {"in_sample_2018_2021": "2018-01-01..2021-12-31", "test_2022_2026": "2022-01-03..2026-11-30",
          "full_2018_2026": "2018-01-01..2026-11-30"}


def pct(x, nd=1):
    return "n/a" if x is None else f"{x * 100:.{nd}f}%"


def table_a(w: dict) -> str:
    h = ("| Id | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) "
         "| Turnover/yr total (rebal.) | Actions/yr |\n|---|---|---|---|---|---|---|---|---|---|---|\n")
    rows = []
    for n, m in w["table_A"].items():
        rows.append(f"| {n} | {pct(m['cagr_a'])} | {pct(m['cagr_b'])} | {pct(m['cagr_c'])} | {pct(m['volatility'])} "
                    f"| {m['sharpe']:.2f} | {pct(m['max_drawdown'])} | {m['mdd_peak_day']} → {m['mdd_trough_day']} "
                    f"| {pct(m['worst_12m'])} ({m['worst_12m_end_day']}) | {pct(m['turnover_per_year_total'], 0)} "
                    f"({pct(m['turnover_per_year_rebalance'], 0)}) | {m['actions_per_year']:.2f} |")
    return h + "\n".join(rows) + "\n"


def table_b(w: dict, split: str) -> str:
    t = w["table_B"][split]
    h = ("| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) "
         "| Turnover/yr total (rebal.) | Actions/yr |\n|---|---|---|---|---|---|---|---|---|---|---|\n")
    rows = []
    for m in t["rows"]:
        rows.append(f"| {m['share'] * 100:.0f}% | {pct(m['cagr_a'])} | {pct(m['cagr_b'])} | {pct(m['cagr_c'])} "
                    f"| {pct(m['volatility'])} | {m['sharpe']:.2f} | {pct(m['max_drawdown'])} "
                    f"| {m['mdd_peak_day']} → {m['mdd_trough_day']} | {pct(m['worst_12m'])} ({m['worst_12m_end_day']}) "
                    f"| {pct(m['turnover_per_year_total'], 0)} ({pct(m['turnover_per_year_rebalance'], 0)}) "
                    f"| {m['actions_per_year']:.1f} |")
    return h + "\n".join(rows) + "\n"


def limits(d: dict) -> str:
    h = "| Window | Split BTC/ETH | ≤20% DD | ≤30% DD | ≤40% DD |\n|---|---|---|---|---|\n"
    rows = []
    for wn, w in d["windows"].items():
        for split, t in w["table_B"].items():
            L = t["largest_share_within"]
            f = lambda s: "NONE" if s is None else f"{s * 100:.0f}%"
            rows.append(f"| {wn} | {split} | {f(L['20pct'])} | {f(L['30pct'])} | {f(L['40pct'])} |")
    return h + "\n".join(rows) + "\n"


def at_limit(d: dict) -> str:
    h = ("| Window | DD limit | Split | Share | Worst DD | CAGR a | CAGR b | CAGR c | Sharpe |\n"
         "|---|---|---|---|---|---|---|---|---|\n")
    rows = []
    for wn, w in d["windows"].items():
        for lk, splits in w["eth_vs_btc"]["at_drawdown_limit"].items():
            for split, r in splits.items():
                if r is None:
                    rows.append(f"| {wn} | {lk[:-3]}% | {split} | NONE | | | | | |")
                    continue
                rows.append(f"| {wn} | {lk[:-3]}% | {split} | {r['share'] * 100:.0f}% | {pct(r['max_drawdown'])} "
                            f"| {pct(r['cagr_a'])} | {pct(r['cagr_b'])} | {pct(r['cagr_c'])} | {r['sharpe']:.2f} |")
    return h + "\n".join(rows) + "\n"


def pairs(d: dict) -> str:
    h = ("| Window | Mix (split, share) | Mix DD | Mix CAGR a / b / c | Mix Sharpe | BTC-only share at closest DD | BTC DD "
         "| BTC CAGR a / b / c | BTC Sharpe |\n|---|---|---|---|---|---|---|---|---|\n")
    rows = []
    for wn, w in d["windows"].items():
        for split, lst in w["eth_vs_btc"]["closest_drawdown_pairs"].items():
            for p in lst:
                m, b = p["mix"], p["btc_only_closest_dd"]
                rows.append(f"| {wn} | {split} {m['share'] * 100:.0f}% | {pct(m['max_drawdown'])} "
                            f"| {pct(m['cagr_a'])} / {pct(m['cagr_b'])} / {pct(m['cagr_c'])} | {m['sharpe']:.2f} "
                            f"| {b['share'] * 100:.0f}% | {pct(b['max_drawdown'])} "
                            f"| {pct(b['cagr_a'])} / {pct(b['cagr_b'])} / {pct(b['cagr_c'])} | {b['sharpe']:.2f} |")
    return h + "\n".join(rows) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(ROOT / "docs/benchmarks/dev-038-allocation.json"))
    ap.add_argument("--out", default=None, help="write UTF-8 markdown here instead of stdout")
    a = ap.parse_args(argv)
    d = json.loads(pathlib.Path(a.json).read_text("utf-8"))
    parts = []
    for wn, w in d["windows"].items():
        parts.append(f"### Table A, {wn} ({WNAMES.get(wn, '')})\n\n" + table_a(w))
    for wn, w in d["windows"].items():
        for split in w["table_B"]:
            parts.append(f"### Table B, {wn}, BTC/ETH split {split} (rest cash at 0%, monthly rebalance)\n\n" + table_b(w, split))
    parts.append("### Largest crypto share within each drawdown limit\n\n" + limits(d))
    parts.append("### ETH vs BTC-only at each drawdown limit (row at the largest share within the limit)\n\n" + at_limit(d))
    parts.append("### ETH mixes vs the BTC-only row with the closest worst drawdown\n\n" + pairs(d))
    text = "\n".join(parts)
    if a.out:
        pathlib.Path(a.out).write_text(text, encoding="utf-8")
    else:
        print(text.encode("ascii", "replace").decode())


if __name__ == "__main__":
    main()
