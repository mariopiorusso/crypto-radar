"""DEV-040 report: adds the verdict and multiple-testing summary to docs/dev-040-results.json and
writes the tables of docs/dev-040-results.md (prose sections are static text in this file).

  python -m research.dip_study.report
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
RESULTS = ROOT / "docs/dev-040-results.json"
MD = ROOT / "docs/dev-040-results.md"
RULES_BEFORE = 23
NAMES = {"D0": "every dip", "D1": "dip + Fear & Greed <= 20", "D2": "dip + 7-day GPR > 95th pct of 365 d",
         "D3": "dip + negative 3-day funding", "D4": "dip on 15 Nov..31 Dec"}


def pct(x, d=1):
    return "n/a" if x is None else f"{x * 100:+.{d}f}%"


def ci(c, d=1):
    return "n/a" if not c or c[0] is None else f"[{c[0] * 100:+.{d}f}, {c[1] * 100:+.{d}f}]"


def num(x, d=2):
    return "n/a" if x is None else f"{x:.{d}f}"


def p(x):
    return "n/a" if x is None else (f"{x:.4f}" if x >= 0.0001 else "<0.0001")


def summary_block(res: dict) -> dict:
    t = res["windows"]["test"]
    n_rules = len(t["rules"])
    total = RULES_BEFORE + n_rules
    passes = sum(1 for r in t["rules"].values() if r["criteria"]["verdict"] == "PASS")
    return {
        "verdicts": {k: r["criteria"]["verdict"] for k, r in t["rules"].items()},
        "multiple_testing": {"rules_before_since_DEV021": RULES_BEFORE, "this_task": n_rules,
                             "total": total, "passes_total": passes,
                             "expected_false_passes_at_0_05": round(0.05 * total, 2),
                             "chance_at_least_one_false_pass": round(1 - 0.95 ** total, 3)},
    }


def window_table(w: dict, with_test: bool) -> list:
    rows = ["| Rule | Trades | Mean net/trade (0.3%) [95% CI] | Excess vs avg 14-day BTC [95% CI] | Raw p | Holm p (this window) | Win rate | Exposure | Rule Sharpe / max DD | Equal-exposure mix Sharpe / max DD |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in w["rules"].items():
        rows.append(f"| {k} {NAMES[k]} | {r['n_trades']} | {pct(r['mean_net_0.3'], 2)} {ci(r['mean_net_0.3_ci95'])} | "
                    f"{pct(r['mean_excess_0.3'], 2)} {ci(r['mean_excess_0.3_ci95'])} | {p(r['p_raw'])} | {p(w['holm'][k])} | "
                    f"{num(r['win_rate_0.3'] * 100 if r['win_rate_0.3'] is not None else None, 0)}% | {r['exposure_share'] * 100:.1f}% | "
                    f"{num(r['rule_0.3']['sharpe'])} / {r['rule_0.3']['max_drawdown'] * 100:.1f}% | "
                    f"{num(r['equal_exposure_mix']['sharpe'])} / {r['equal_exposure_mix']['max_drawdown'] * 100:.1f}% |")
    pb = w["PB1"]
    rows.append(f"| PB1 BTC hold | - | - | - | - | - | - | 100% | {num(pb['sharpe'])} / {pb['max_drawdown'] * 100:.1f}% "
                f"(total {pct(pb['total_return'], 0)}) | - |")
    rows.append(f"\nAverage 14-day {w['asset'].upper()} return of the window (benchmark of (a)): {pct(w['benchmark_14d'], 2)}.")
    return rows


def tables(res: dict) -> dict:
    W = res["windows"]
    t = W["test"]
    out = {}
    v = ["| Rule | Test trades | (a) excess > 0, Holm p < 0.05 | (b) both halves > 0 | (c) Sharpe > mix and DD no deeper | (d) excess > 0 at 0.6% | Verdict |",
         "|---|---|---|---|---|---|---|"]
    yn = lambda b: "yes" if b else "no"  # noqa: E731
    for k, r in t["rules"].items():
        c = r["criteria"]
        v.append(f"| {k} {NAMES[k]} | {r['n_trades']} | {yn(c['a'])} (excess {pct(r['mean_excess_0.3'], 2)}, Holm p {p(c['holm_p'])}) | "
                 f"{yn(c['b'])} ({', '.join(f'{h['n']} tr {pct(h['mean_net_0.3'], 2)}' for h in r['halves'])}) | "
                 f"{yn(c['c'])} (Sharpe {num(r['rule_0.3']['sharpe'])} vs {num(r['equal_exposure_mix']['sharpe'])}; DD {r['rule_0.3']['max_drawdown'] * 100:.1f}% vs {r['equal_exposure_mix']['max_drawdown'] * 100:.1f}%) | "
                 f"{yn(c['d'])} ({pct(r['mean_excess_0.6'], 2)}) | **{c['verdict']}** |")
    out["verdict"] = v
    out["test"] = window_table(t, True)
    d = ["| Rule | Mean net minus D0 (test) | 95% CI | Sharpe(rule) - Sharpe(mix), 95% CI |", "|---|---|---|---|"]
    for k, r in t["rules"].items():
        dd = r.get("diff_vs_D0")
        d.append(f"| {k} | {pct(dd['mean_net_0.3'], 2) if dd else '-'} | {ci(dd['ci95']) if dd else '-'} | "
                 f"{ci([x / 100 if x is not None else None for x in r['sharpe_diff_vs_mix_ci95']], 2).replace('%', '')} |")
    out["diff"] = d
    out["dev"] = window_table(W["development"], False)
    out["rep"] = window_table(W["replication"], False)
    out["eth_dev"] = window_table(W["eth_development"], False)
    out["eth_test"] = window_table(W["eth_test"], False)
    inc = ["| Rule | Trades/yr | Time invested | 2022 | 2023 | 2024 | 2025 | 2026 (to 30 Nov) | Whole window | Worst year | Most losing trades in a row | Longest below previous peak |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in t["rules"].items():
        i = r["income"]
        for label, yk, sk, uk in (("before tax", "yearly_before_tax", "rule_0.3", "longest_underwater_days_before_tax"),
                                  ("after flat 31% tax parameter", "yearly_after_tax", "rule_after_tax", "longest_underwater_days_after_tax")):
            y = i[yk]
            worst = min(y.items(), key=lambda kv: kv[1])
            inc.append(f"| {k} {label} | {i['trades_per_year']:.1f} | {i['share_of_days_invested'] * 100:.0f}% | "
                       + " | ".join(pct(y.get(str(yr)), 1) for yr in range(2022, 2027))
                       + f" | {pct(r[sk]['total_return'], 1)} | {worst[0]} {pct(worst[1], 1)} | {i['max_consecutive_losing_trades']} | {i[uk]} days |")
    out["income"] = inc
    pl = ["| Series (test window daily returns) | Chance of a drawdown deeper than 30% over 5 years (block bootstrap) | Observed max drawdown 2022-01..2026-11 | Within the planning limit (<= 5%)? |",
          "|---|---|---|---|"]
    for k, r in t["rules"].items():
        c = r["chance_dd_gt_30pct_5y"]
        pl.append(f"| {k} | {c * 100:.1f}% | {r['rule_0.3']['max_drawdown'] * 100:.1f}% | {'yes' if c <= 0.05 else 'no'} |")
    pl.append(f"| PB1 BTC hold | {t['PB1_chance_dd_gt_30pct_5y'] * 100:.1f}% | {t['PB1']['max_drawdown'] * 100:.1f}% | "
              f"{'yes' if t['PB1_chance_dd_gt_30pct_5y'] <= 0.05 else 'no'} |")
    out["planning"] = pl
    ev = ["| Window | Rule | Signal day | 7-day return at signal | Entry | Exit | Gross | Net 0.3% |", "|---|---|---|---|---|---|---|---|"]
    for k, r in t["rules"].items():
        for tr in r["trades"]:
            ev.append(f"| test | {k} | {tr['signal']} | {pct(tr['r7'], 1)} | {tr['entry']} | {tr['exit']} | {pct(tr['gross'], 1)} | {pct(tr['net_0.3'], 1)} |")
    out["events"] = ev
    return out


def main() -> None:
    res = json.loads(RESULTS.read_text("utf-8"))
    res.update(summary_block(res))
    RESULTS.write_text(json.dumps(res, indent=1) + "\n", newline="\n")
    tb = tables(res)
    tmpl = (ROOT / "research/dip_study/results_template.md").read_text("utf-8")
    for k, rows in tb.items():
        tmpl = tmpl.replace("{{" + k + "}}", "\n".join(rows))
    MD.write_text(tmpl, encoding="utf-8", newline="\n")
    print("wrote", MD)


if __name__ == "__main__":
    main()
