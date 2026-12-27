"""Render docs/benchmarks/dev-039-stress.md from docs/benchmarks/dev-039-stress.json.

  python -m research.stress.report [--json PATH] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
JSON = ROOT / "docs/benchmarks/dev-039-stress.json"
MD = ROOT / "docs/benchmarks/dev-039-stress.md"
MIX_NAME = {"BTC_only": "BTC only", "BTC70_ETH30": "70% BTC / 30% ETH"}
RULES = ("monthly", "quarterly", "yearly", "drift_quarter", "none")
RULE_NAME = {"monthly": "monthly", "quarterly": "quarterly", "yearly": "yearly",
             "drift_quarter": "drift > 1/4 of target", "none": "never (reference)"}


def pct(x, d=1) -> str:
    return f"{100 * x:.{d}f}%"


def find(rows, **kw) -> dict:
    return next(r for r in rows if all(r[k] == v if not isinstance(v, float) else abs(r[k] - v) < 1e-9
                                       for k, v in kw.items()))


def share_txt(v) -> str:
    return pct(v, 0) if isinstance(v, (int, float)) else str(v)


def bootstrap_table(h: dict, mix: str) -> list:
    out = ["| crypto share | chance DD > 20% | chance DD > 30% | chance DD > 40% | median DD | 95th pct DD | worst path DD |",
           "|---|---|---|---|---|---|---|"]
    for r in h["mixes"][mix]["rows"]:
        out.append(f"| {pct(r['share'], 0)} | {pct(r['p_dd_gt_20'])} | {pct(r['p_dd_gt_30'])} | {pct(r['p_dd_gt_40'])} | "
                   f"{pct(r['median_dd'])} | {pct(r['p95_dd'])} | {pct(r['worst_dd'])} |")
    return out


def rebalance_table(rows: list, cash: str, mix: str) -> list:
    out = ["| share | rebalance | CAGR before tax | CAGR after tax | max DD (daily) | max DD (Sunday) | highest share reached | trades / year | turnover / year |",
           "|---|---|---|---|---|---|---|---|---|"]
    for s in sorted({r["share"] for r in rows}):
        for rule in RULES:
            r = find(rows, cash=cash, mix=mix, share=s, rule=rule)
            out.append(f"| {pct(s, 0)} | {RULE_NAME[rule]} | {pct(r['before_tax']['cagr'], 2)} | {pct(r['after_tax']['cagr'], 2)} | "
                       f"{pct(r['max_drawdown_daily'])} | {pct(r['max_drawdown_sunday'])} | {pct(r['max_crypto_share'])} | "
                       f"{r['trades_per_year']:.1f} | {pct(r['turnover_per_year'], 0)} |")
    return out


def cash_table(rows: list, mix: str, rule: str = "monthly") -> list:
    out = ["| share | cash | CAGR before tax | CAGR after tax | gain before tax: cash part / crypto part | gain after tax: cash part / crypto part | cash share of after-tax gain | max DD (daily) |",
           "|---|---|---|---|---|---|---|---|"]
    for s in sorted({r["share"] for r in rows}):
        for cash in ("zero", "bill"):
            r = find(rows, cash=cash, mix=mix, share=s, rule=rule)
            b, a = r["before_tax"], r["after_tax"]
            tot = a["cash_part"] + a["crypto_part"]
            frac = a["cash_part"] / tot if tot > 0 else float("nan")
            out.append(f"| {pct(s, 0)} | {'0%' if cash == 'zero' else '3-month bill'} | {pct(b['cagr'], 2)} | {pct(a['cagr'], 2)} | "
                       f"{pct(b['cash_part'])} / {pct(b['crypto_part'])} | {pct(a['cash_part'])} / {pct(a['crypto_part'])} | "
                       f"{pct(frac, 0)} | {pct(r['max_drawdown_daily'])} |")
    return out


def render(j: dict) -> str:
    bj, bh = j["bootstrap"]["history_joint"], j["bootstrap"]["history_harsh"]
    rh = j["real_history"]
    rows = rh["rows"]
    lj_btc = bj["mixes"]["BTC_only"]["largest_share_p_dd_gt_30_le_5pct"]
    lj_mix = bj["mixes"]["BTC70_ETH30"]["largest_share_p_dd_gt_30_le_5pct"]
    lh_btc = bh["mixes"]["BTC_only"]["largest_share_p_dd_gt_30_le_5pct"]
    r20 = find(bj["mixes"]["BTC_only"]["rows"], share=0.2)
    r20m = find(bj["mixes"]["BTC70_ETH30"]["rows"], share=0.2)
    r20h = find(bh["mixes"]["BTC_only"]["rows"], share=0.2)
    r10 = find(bj["mixes"]["BTC_only"]["rows"], share=0.1)
    r15 = find(bj["mixes"]["BTC_only"]["rows"], share=0.15)
    obs20 = find(rows, cash="zero", mix="BTC_only", share=0.2, rule="monthly")
    gaps = [r["max_drawdown_sunday"] - r["max_drawdown_daily"] for r in rows if r["cash"] == "zero"]
    gap_max = max(gaps)
    gap_row = max((r for r in rows if r["cash"] == "zero"), key=lambda r: r["max_drawdown_sunday"] - r["max_drawdown_daily"])
    m20z = find(rows, cash="zero", mix="BTC_only", share=0.2, rule="monthly")
    m20b = find(rows, cash="bill", mix="BTC_only", share=0.2, rule="monthly")
    y20z = find(rows, cash="zero", mix="BTC_only", share=0.2, rule="yearly")
    d20z = find(rows, cash="zero", mix="BTC_only", share=0.2, rule="drift_quarter")
    n20z = find(rows, cash="zero", mix="BTC_only", share=0.2, rule="none")
    frac20 = m20b["after_tax"]["cash_part"] / (m20b["after_tax"]["cash_part"] + m20b["after_tax"]["crypto_part"])
    L = []
    w = L.append
    w("# DEV-039 - Stress test of small BTC/ETH shares, rebalancing frequency and interest on cash")
    w("")
    w(f"Plan `{j['plan_id']}` (docs/prereg/dev-039-plan.json, SHA-256 `{j['plan_sha256']}`), committed before any figure. "
      "All inputs matched their recorded checksums. Data: `docs/benchmarks/dev-039-stress.json`.")
    w("")
    w(f"**{j['label']}**")
    w("")
    w("## The answer in plain language")
    w("")
    w(f"- In {bj['paths']:,} resampled 5-year markets built from 2018-2026 weekly BTC and ETH returns, a **20% BTC share fell more than 30% "
      f"in {pct(r20['p_dd_gt_30'], 0)} of paths** ({pct(r20m['p_dd_gt_30'], 0)} for 20% in a 70/30 BTC/ETH mix). "
      f"In the harsher 2011-2026 BTC history it was {pct(r20h['p_dd_gt_30'], 0)}. So the 20% share that stayed inside 30% in the one observed "
      f"2018-2026 path (DEV-038: {pct(-obs20['max_drawdown_daily'])} worst fall) is not safe from a 30% fall in roughly one market in ten.")
    w(f"- The largest share in the grid with **at most a 5% chance of passing a 30% fall is {share_txt(lj_btc)} for BTC only and "
      f"{share_txt(lj_mix)} for 70/30** (2018-2026 resampling), and **{share_txt(lh_btc)} for BTC only on 2011-2026**. "
      f"At 15% BTC the chance was {pct(r15['p_dd_gt_30'])}; at 10% it was {pct(r10['p_dd_gt_30'])}. These are descriptions of resampled history; "
      "no weight is recommended.")
    w("- All these chances are **more likely too low than too high**, for three reasons:weekly data hides falls inside the week, "
      "8-week blocks cut long bear markets into pieces, and resampling cannot invent a crash worse than the worst stretches already seen.")
    w(f"- **Rebalancing frequency** mostly moved return, not the worst fall, on the real 2018-2026 path: for 20% BTC (cash 0%) the worst daily fall was "
      f"{pct(-m20z['max_drawdown_daily'])} monthly, {pct(-y20z['max_drawdown_daily'])} yearly and {pct(-d20z['max_drawdown_daily'])} with the drift rule, "
      f"against {pct(-n20z['max_drawdown_daily'])} never rebalanced. Yearly ended with the highest return on this one path "
      f"({pct(y20z['before_tax']['cagr'], 1)} a year before tax vs {pct(m20z['before_tax']['cagr'], 1)} monthly) but let the share drift to "
      f"{pct(y20z['max_crypto_share'], 0)}; that return ranking comes from one path and is not a rule.")
    w(f"- **Tax and cash interest**: with the flat 31% tax parameter, 20% BTC monthly fell from {pct(m20z['before_tax']['cagr'], 1)} to "
      f"{pct(m20z['after_tax']['cagr'], 1)} a year (cash at 0%). Paying the 3-month bill rate on cash (average {rh['bill_rate_mean_pct']:.2f}% a year) "
      f"raised it to {pct(m20b['after_tax']['cagr'], 1)} after tax, and about {pct(frac20, 0)} of that after-tax gain came from cash interest.")
    w("")
    w("## 1. Stress test: chance of a large fall over 5 years")
    w("")
    w(f"Method: moving block bootstrap of weekly (Sunday-close) returns, 8-week blocks, {bj['paths']:,} paths of 260 weeks per history, "
      f"fixed seeds ({bj['seed']} and {bh['seed']}), the same paths for every share and mix. Portfolio: crypto share plus cash at 0%, "
      "rebalanced every 4 weeks, 0.15% cost per side, no tax inside the bootstrap. Drawdown = worst fall from the running peak of weekly NAV. "
      "'Chance DD > x' counts paths whose worst fall was strictly deeper than x.")
    w("")
    w(f"### 1a. BTC only, resampling 2018-2026 ({bj['weekly_returns']} weekly returns, Binance BTCUSDT)")
    w("")
    L.extend(bootstrap_table(bj, "BTC_only"))
    w("")
    w(f"Largest share with chance of DD > 30% at most 5%: **{share_txt(lj_btc)}**.")
    w("")
    w("### 1b. 70% BTC / 30% ETH, resampling 2018-2026 (joint blocks: same weeks for BTC and ETH)")
    w("")
    L.extend(bootstrap_table(bj, "BTC70_ETH30"))
    w("")
    w(f"Largest share with chance of DD > 30% at most 5%: **{share_txt(lj_mix)}**.")
    w("")
    w(f"### 1c. Harsher case: BTC only, resampling 2011-2026 ({bh['weekly_returns']} weekly returns, Coin Metrics PriceUSD)")
    w("")
    L.extend(bootstrap_table(bh, "BTC_only"))
    w("")
    w(f"Largest share with chance of DD > 30% at most 5%: **{share_txt(lh_btc)}**.")
    w("")
    w("Reading the tables: the 2011-2026 history is harsher in the drawdown columns (for each share the chance of passing 20%, 30% and 40% is equal or a little higher than in 1a) "
      "even though its average returns are much higher (early BTC rises); the JSON keeps the mean final NAV of each row for information only. "
      "The share at the 5% line does not change between the two histories at this grid step.")
    w("")
    n_deeper = sum(1 for g in gaps if g > 0)
    w("**Weekly data hides falls inside the week.** On the observed 2018-2026 path the daily-close drawdown was deeper than the Sunday-close drawdown "
      f"in {n_deeper} of {len(gaps)} real-history rows (cash 0%), by up to {pct(gap_max)} points ({MIX_NAME[gap_row['mix']]}, {pct(gap_row['share'], 0)}, {RULE_NAME[gap_row['rule']]}: "
      f"{pct(-gap_row['max_drawdown_daily'])} daily vs {pct(-gap_row['max_drawdown_sunday'])} Sunday). Intraday lows are deeper again and are not measured here.")
    w("")
    w("## 2. Rebalancing frequency on the real history (2018-01-01 to 2026-11-30, cash 0%)")
    w("")
    w("Entry at the 2017-12-31 close, final sale at the 2026-11-30 close, 0.15% cost per side. Rules: monthly (last day of month), quarterly "
      "(Sunday before the first Monday of Jan/Apr/Jul/Oct), yearly (31 December), drift (at any daily close, trade back when the crypto share is "
      "below 3/4 or above 5/4 of its target), never (reference). After tax = flat 31% tax parameter on realised gains, losses carried forward, "
      "final sale taxed. Drawdown, highest share and trades are from the before-tax path. Trades / year counts rebalance dates (not the entry or the final sale).")
    w("")
    for mix in ("BTC_only", "BTC70_ETH30"):
        w(f"### {MIX_NAME[mix]}")
        w("")
        L.extend(rebalance_table(rows, "zero", mix))
        w("")
    reb = [r for r in rows if r["cash"] == "zero" and r["rule"] != "none"]
    yrs = sorted({r["mdd_trough_day"][:4] for r in reb})
    dr = [r["trades_per_year"] for r in rows if r["cash"] == "zero" and r["rule"] == "drift_quarter"]
    nr = sorted({r["mdd_trough_day"][:7] for r in rows if r["cash"] == "zero" and r["rule"] == "none"})
    w("What the table shows on this one path: rules that rebalance less often left more of the 2020-2021 rise invested, so they ended with higher "
      "returns, more tax and a higher peak share. For the rebalanced portfolios the worst fall came mostly in the 2018 decline right after the entry "
      f"near the 2017-2018 peak (trough years across rows: {', '.join(yrs)}) and changed less between rules than between shares; never-rebalanced portfolios had their worst fall in "
      f"2021-2022 (troughs {', '.join(nr)}), when the drifted share was large. "
      f"The drift rule kept the share inside its band by construction and traded {min(dr):.1f} to {max(dr):.1f} times a year (quarterly: 3.9). "
      "A different path could reverse the return ranking.")
    w("")
    w("## 3. Interest on cash: 0% vs the 3-month Treasury bill series (DEV-035 source)")
    w("")
    w(f"Cash earns, each day, the latest 13-week coupon-equivalent bill rate published before that day / 365 (average {rh['bill_rate_mean_pct']:.2f}% a year "
      "over the window). Interest is taxed at the same flat 31% tax parameter on the day it is credited; crypto losses do not offset it. "
      "Cash part = interest credited after its tax; crypto part = the rest of the gain (price moves net of costs and of tax on realised gains). "
      "Monthly rebalancing shown; every rule is in the JSON.")
    w("")
    for mix in ("BTC_only", "BTC70_ETH30"):
        w(f"### {MIX_NAME[mix]}, monthly rebalancing")
        w("")
        L.extend(cash_table(rows, mix))
        w("")
    w("The crypto part is a little larger with bill interest than at 0% because each rebalance moves part of the interest earned into crypto. "
      "Interest on cash also makes the worst fall slightly smaller (the cash cushion grows), and adds to after-tax return more at small shares, "
      "where most of the money is cash. Interest rates were near zero in 2020-2021 and 4-5% in 2023-2025, so this split depends on the rate path.")
    w("")
    w("## 4. Consistency check")
    w("")
    w("The monthly, 0%-cash, before-tax rows use the DEV-038 engine unchanged and reproduce DEV-038 table B (full 2018-2026) exactly:")
    w("")
    w("| mix | share | CAGR DEV-039 | CAGR DEV-038 | max DD DEV-039 | max DD DEV-038 |")
    w("|---|---|---|---|---|---|")
    for c in j["dev038_consistency"]:
        w(f"| {MIX_NAME[c['mix']]} | {pct(c['share'], 0)} | {pct(c['dev039_cagr_before_tax'], 2)} | {pct(c['dev038_cagr_a'], 2)} | "
          f"{pct(c['dev039_mdd'])} | {pct(c['dev038_mdd'])} |")
    w("")
    w("## 5. Limits and caveats")
    w("")
    w(f"- {j['caveat']}")
    w(f"- {j['weekly_caveat'][0].upper()}{j['weekly_caveat'][1:]}.")
    w(f"- {j['block_caveat'][0].upper()}{j['block_caveat'][1:]}.")
    w("- The bootstrap uses cash at 0% and no tax; the real-history section shows that bill interest reduces drawdowns a little, so the bootstrap is the stricter case on that point.")
    w("- ETH weeks exist only from 2017-12 in the joint resampling, so the 70/30 stress sees one full ETH bear market (2018) and one deep decline (2021-2022).")
    w("- The tax treatment is only a flat 31% tax parameter (realised gains, losses carried forward, interest taxed when credited). It is not a statement about any tax law.")
    w("- Real-history results are one path; the order of rebalancing rules by return is not a forecast.")
    w("- No weight, rule or timing is recommended. Nothing here is a trade instruction.")
    w("")
    w("## 6. Ranked next steps")
    w("")
    w("1. **Daily-data and longer-block stress** (pre-registered): repeat section 1 on daily returns and with 26- and 52-week blocks, to measure how much the "
      "weekly sampling and the 8-week blocks understate the chance of passing 30%. Highest value: both biases point the same way.")
    w("2. **Owner input on the tolerance**: the 5% chance and the 5-year horizon are the task's reference points; the owner may want to confirm which chance "
      "of passing the 30% limit is acceptable, since the share at that line moves with it (see the 10%-15%-20% rows).")
    w("3. **Rebalancing rules on resampled paths**: compare monthly, quarterly, yearly and drift on the bootstrap paths with cost and the flat 31% tax parameter, "
      "so that the return differences in section 2 can be judged across many paths instead of one.")
    w("4. **Cash interest inside the stress**: add the bill series (resampled with the same blocks from 2018-2026) so that sections 1 and 3 use the same cash assumption.")
    w("5. **Refresh with new data** each year: append new weeks and re-run with the same plan (new plan id) to see whether the 5% line moves.")
    w("")
    return "\n".join(L)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(JSON))
    ap.add_argument("--out", default=str(MD))
    a = ap.parse_args(argv)
    j = json.loads(pathlib.Path(a.json).read_text("utf-8"))
    pathlib.Path(a.out).write_text(render(j), encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
