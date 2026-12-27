"""DEV-041 tables for docs/dev-041-results.md, generated from docs/dev-041-results.json.

  python -m research.calendar_study.report > data/dev041/tables.md

The narrative in docs/dev-041-results.md is written by hand around these tables.
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
TESTS = ("S1", "S2", "S3", "S4")


def pct(x, d=1) -> str:
    return "n/a" if x is None else f"{100 * x:+.{d}f}%"


def up(x, d=0) -> str:
    return "n/a" if x is None else f"{100 * x:.{d}f}%"


def bp(x) -> str:
    return "n/a" if x is None else f"{1e4 * x:+.1f}"


def num(x, d=3) -> str:
    return "n/a" if x is None else f"{x:.{d}f}"


def verdict_table(c: dict) -> str:
    rows = ["| Test | Raw p | Holm p | (a) Holm < 0.05 | (b) same sign | (c) net > equal-exposure mix | Cases | MDE80 | Verdict |",
            "|---|---|---|---|---|---|---|---|---|"]
    for t in TESTS:
        v = c["verdicts"][t]
        yn = lambda b: "yes" if b else "no"
        rows.append(f"| {t} | {num(v['p_raw'], 4)} | {num(v['p_holm'], 4)} | {yn(v['a_holm_lt_0_05'])} | "
                    f"{yn(v['b_same_sign'])} | {yn(v['c_net_above_equal_exposure_mix'])} | "
                    f"{v.get('n_cases', c['n_daily_returns'])} | {pct(v.get('mde80'))} | **{v['verdict']}** |")
    return "\n".join(rows)


def yearly_table(d: dict, c: dict) -> str:
    rows = ["| Year | Window | S1: 31 Dec→31 Jan BTC | S1 minus mean 31-day return | S2: 14 d after 15 Apr | S2: 14 d before | S2 after − before |",
            "|---|---|---|---|---|---|---|"]
    for name, w in (("discovery", d), ("confirmation", c)):
        for y in sorted(set(w["per_year"]["S1"]) | set(w["per_year"]["S2"])):
            s1 = w["per_year"]["S1"].get(y, {})
            s2 = w["per_year"]["S2"].get(y, {})
            rows.append(f"| {y} | {name} | {pct(s1.get('R1'))} | {pct(s1.get('X1'))} | {pct(s2.get('after'))} | "
                        f"{pct(s2.get('before'))} | {pct(s2.get('X2'))} |")
    for name, w in (("discovery", d), ("confirmation", c)):
        rows.append(f"| **mean** | {name} | | {pct(w['S1']['mean'])} (95% {pct(w['S1']['ci95'][0])}..{pct(w['S1']['ci95'][1])}) | | | "
                    f"{pct(w['S2']['mean'])} (95% {pct(w['S2']['ci95'][0])}..{pct(w['S2']['ci95'][1])}) |")
    return "\n".join(rows)


def group_table(d: dict, c: dict, t: str) -> str:
    names = list(d[t]["means_by_name"])
    ci = c[t].get("mean_ci95_by_name", {})
    rows = ["| Group | Discovery mean (bp/day) | Confirmation mean (bp/day) | Confirmation 95% interval |", "|---|---|---|---|"]
    for n in names:
        lo_hi = ci.get(n)
        rows.append(f"| {n} | {bp(d[t]['means_by_name'][n])} | {bp(c[t]['means_by_name'][n])} | "
                    f"{bp(lo_hi[0]) + '..' + bp(lo_hi[1]) if lo_hi else 'n/a'} |")
    rows.append(f"| all days | {bp(d[t]['grand_mean'])} | {bp(c[t]['grand_mean'])} | |")
    rows.append(f"| joint test p | {num(d[t]['p'], 4)} | {num(c[t]['p'], 4)} | |")
    return "\n".join(rows)


def group_year_table(c: dict, t: str, best: str) -> str:
    py = c[t]["per_year_group_minus_all"]
    rows = [f"| Year | {best} minus all-days mean (bp/day) |", "|---|---|"]
    for y, v in py.items():
        rows.append(f"| {y} | {bp(v.get(best))} |")
    return "\n".join(rows)


def comparison_table(c: dict) -> str:
    rows = ["| Test | Rule (fixed in discovery) | Share of days in BTC | Rule total, before tax | Mix total, before tax | Rule after flat 31% tax parameter | Mix after tax | Rule CAGR | Mix CAGR | Rule max DD | Mix max DD | Round trips/yr | Annual log diff rule−mix (95%) | P(DD>30% in 5y) |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in TESTS:
        v = c["comparison"][t]
        r, m = v["rule_pre_tax"], v["mix_pre_tax"]
        a = v["annual_log_diff"]
        rows.append(f"| {t} | {v['rule']} | {up(v['share_held'], 1)} | {pct(r['total_return'], 0)} | {pct(m['total_return'], 0)} | "
                    f"{pct(v['rule_after_tax']['total_return'], 0)} | {pct(v['mix_after_tax']['total_return'], 0)} | "
                    f"{pct(r['cagr'])} | {pct(m['cagr'])} | {up(r['max_drawdown'])} | {up(m['max_drawdown'])} | "
                    f"{r['trades_per_year'] / 2:.0f} | {pct(a['annual_log_diff'])} ({pct(a['ci95'][0])}..{pct(a['ci95'][1])}) | "
                    f"{v['chance_dd_over_30pct_5y']:.0%} |")
    h = c["btc_hold"]
    rows.append(f"| BTC hold | 100% BTC | 100% | {pct(h['pre_tax']['total_return'], 0)} | | {pct(h['after_tax']['total_return'], 0)} | | "
                f"{pct(h['pre_tax']['cagr'])} | | {up(h['pre_tax']['max_drawdown'])} | | 0 | | {h['chance_dd_over_30pct_5y']:.0%} |")
    return "\n".join(rows)


def year_return_table(c: dict) -> str:
    years = list(c["btc_hold"]["pre_tax"]["years"])
    head = "| Year | " + " | ".join(f"{t} rule | {t} mix" for t in TESTS) + " | BTC hold |"
    rows = [head, "|" + "---|" * (2 * len(TESTS) + 2)]
    for y in years:
        cells = []
        for t in TESTS:
            v = c["comparison"][t]
            cells += [pct(v["rule_pre_tax"]["years"].get(y)), pct(v["mix_pre_tax"]["years"].get(y))]
        rows.append(f"| {y} | " + " | ".join(cells) + f" | {pct(c['btc_hold']['pre_tax']['years'].get(y))} |")
    return "\n".join(rows)


def info_table(info: dict) -> str:
    if "ETH" not in info:
        return "Information-only run not available."
    rows = ["| Asset | S1 mean excess (p) | S2 after−before (p) | S3 joint p (best day) | S4 joint p (best month) | S1 rule−mix | S2 rule−mix | S3 rule−mix | S4 rule−mix |",
            "|---|---|---|---|---|---|---|---|---|"]
    for a in ("ETH", "top50_basket"):
        x = info[a]
        br = x["btc_rules_2019_on"]
        rows.append(f"| {a} | {pct(x['S1']['mean'])} ({num(x['S1']['p'])}, n={x['S1']['n']}) | {pct(x['S2']['mean'])} ({num(x['S2']['p'])}, n={x['S2']['n']}) | "
                    f"{num(x['S3']['p'], 4)} ({x['S3']['best']}) | {num(x['S4']['p'], 4)} ({x['S4']['best']}) | "
                    + " | ".join(pct(br[t]["rule_minus_mix_total_return"], 0) for t in TESTS) + " |")
    return "\n".join(rows)


def main() -> None:
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    res =json.loads((ROOT / "docs/dev-041-results.json").read_text("utf-8"))
    d, c, info = res["discovery"], res["confirmation"], res["information_only"]
    print("## Verdicts\n\n" + verdict_table(c))
    print("\n## Per-year S1 and S2\n\n" + yearly_table(d, c))
    print("\n## S3 weekday\n\n" + group_table(d, c, "S3"))
    print("\n" + group_year_table(c, "S3", d["S3"]["best"]))
    print("\n## S4 month\n\n" + group_table(d, c, "S4"))
    print("\n" + group_year_table(c, "S4", d["S4"]["best"]))
    print("\n## Net comparison\n\n" + comparison_table(c))
    print("\n## Calendar-year returns\n\n" + year_return_table(c))
    print("\n## Information only\n\n" + info_table(info))


if __name__ == "__main__":
    main()
