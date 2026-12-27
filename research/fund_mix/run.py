"""MIX-001 runner. python -I friendly: paths are arguments, results go to --out.

  python -m research.fund_mix.run --spy spy.csv --div div.csv --btc btc.csv --ibit ibit.csv --fx fx.csv --out x.json
Input CSVs have two columns without header: ISO date, value.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import hashlib
import json
import pathlib

import numpy as np

from research.fund_mix.core import block_index, largest_fund, shift_growth, simulate

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/mix-001-plan.json"
END = "2026-12-18"
SPLICE = "2026-05-22"
BTCS = (0, 5, 10, 15, 20)
GRID = [(f, b) for b in BTCS for f in range(0, 101, 5) if f + b <= 100]
BASE = (0, 15)
TAX = dict(interest=0.02, tax_interest=0.33, tax_fund=0.35, tax_btc=0.31)


def load(path) -> dict:
    with open(path, newline="") as fh:
        return {r[0]: float(r[1]) for r in csv.reader(fh) if r and r[1]}


def total_return(close: dict, div: dict, withholding=0.15) -> dict:
    """Close series with net dividends reinvested at the ex-date close, starting at 1."""
    days, clean, last = sorted(close), {}, None
    for d in sorted(x for x in div if div[x] > 0):
        if last and (dt.date.fromisoformat(d) - dt.date.fromisoformat(last)).days <= 20:
            continue
        clean[d], last = div[d], d
    out, level = {days[0]: 1.0}, 1.0
    for a, b in zip(days, days[1:]):
        paid = sum(v for d, v in clean.items() if a < d <= b)
        level *= (close[b] + paid * (1 - withholding)) / close[a]
        out[b] = level
    return out


def splice_btc(cm: dict, ibit: dict) -> dict:
    k = cm[SPLICE] / ibit[SPLICE]
    out = {d: v for d, v in cm.items() if d <= SPLICE}
    out.update({d: v * k for d, v in ibit.items() if d > SPLICE})
    return out


def fridays(start: str, end: str = END) -> list:
    d, e, out = dt.date.fromisoformat(start), dt.date.fromisoformat(end), []
    d += dt.timedelta((4 - d.weekday()) % 7)
    while d <= e:
        out.append(d.isoformat())
        d += dt.timedelta(7)
    return out


def weekly(series: dict, start: str, end: str = END) -> tuple:
    days, dates, px = sorted(series), fridays(start, end), []
    for d in dates:
        i = bisect.bisect_right(days, d) - 1
        if i < 0 or (dt.date.fromisoformat(d) - dt.date.fromisoformat(days[i])).days > 6:
            raise ValueError(f"no close for week ending {d}")
        px.append(series[days[i]])
    px = np.array(px)
    return dates[1:], px[1:] / px[:-1] - 1


def in_eur(series: dict, fx: dict) -> dict:
    """fx = EUR per USD; last known rate, at most 10 days old."""
    days, out = sorted(fx), {}
    for d, v in series.items():
        i = bisect.bisect_right(days, d) - 1
        if i >= 0 and (dt.date.fromisoformat(d) - dt.date.fromisoformat(days[i])).days <= 10:
            out[d] = v * fx[days[i]]
    return out


def histories(fund: dict, btc: dict, fx: dict) -> dict:
    fe, be = in_eur(fund, fx), in_eur(btc, fx)
    j = "2018-01-05"
    w = lambda s, a, e=END: weekly(s, a, e)[1]
    return {"A": (w(fund, j), w(btc, j), True), "B": (w(fund, "1996-01-26"), w(btc, j), False),
            "C": (w(fund, "1999-12-31", "2012-12-28"), w(btc, j), False),
            "D": (w(fund, "2010-12-31"), w(btc, "2010-12-31"), True),
            "A_eur": (w(fe, j), w(be, j), True), "B_eur": (w(fe, "1999-01-08"), w(be, j), False)}


def draw(h, block, paths=5000, weeks=260, seed=39):
    rf, rb, joint = h
    rng = np.random.default_rng(seed)
    i = block_index(len(rf), block, paths, weeks, rng)
    k = i if joint else block_index(len(rb), block, paths, weeks, rng)
    return rf[i], rb[k]


def chances(dd) -> dict:
    return {"p20": float((dd > .2).mean()), "p30": float((dd > .3).mean()), "p40": float((dd > .4).mean()),
            "median": float(np.median(dd)), "p95": float(np.quantile(dd, .95))}


def main(argv=None):
    a = argparse.ArgumentParser()
    for n in ("spy", "div", "btc", "ibit", "fx", "out"):
        a.add_argument("--" + n, required=True)
    a = a.parse_args(argv)
    fund = total_return(load(a.spy), load(a.div))
    btc = splice_btc(load(a.btc), load(a.ibit))
    hs = histories(fund, btc, load(a.fx))
    key = lambda m: f"{m[0]}/{m[1]}"
    res = {"plan_sha256": hashlib.sha256(PLAN.read_bytes()).hexdigest(), "mix_key": "fund%/btc%, rest cash",
           "inputs_sha256": {n: hashlib.sha256(pathlib.Path(getattr(a, n)).read_bytes()).hexdigest()
                             for n in ("spy", "div", "btc", "ibit", "fx")},
           "weeks": {k: [len(h[0]), len(h[1])] for k, h in hs.items()}, "risk": {}}
    for name, h in hs.items():
        for block in (8, 26, 52):
            f, b = draw(h, block)
            res["risk"][f"{name}_{block}"] = {key(m): chances(simulate(f, b, m[0] / 100, m[1] / 100)[1])
                                              for m in GRID}
            if name == "A" and block == 8:
                p = res["risk"]["A_8"][key(BASE)]["p30"]
                print("replication", p)
                if abs(p - .023) > .015:
                    raise SystemExit("replication check failed")
    ok = lambda cells: {m: all(res["risk"][c][key(m)]["p30"] <= .05 for c in cells) for m in GRID}
    basic = ok(["A_8", "B_8"])
    strict = ok([f"{h}_{b}" for h in ("A", "B", "A_eur", "B_eur") for b in (8, 26, 52)])
    res["Q1"] = {str(b): {"basic": largest_fund(basic, b), "strict": largest_fund(strict, b)} for b in BTCS}
    res["growth"] = {}
    for name in ("A", "B"):
        for cautious in (False, True):
            rf, rb, joint = hs[name]
            if cautious:
                rf, rb = shift_growth(rf, cut=.04), shift_growth(rb, to_zero=True)
            f, b = draw((rf, rb, joint), 8)
            cell = {}
            for m in GRID:
                end, _ = simulate(f, b, m[0] / 100, m[1] / 100, **TAX)
                g = np.maximum(end, 1e-9) ** (1 / (260 * 7 / 365.25)) - 1
                cell[key(m)] = {"median": float(np.median(g)), "p10": float(np.quantile(g, .1)),
                                "less": float((end < 1).mean())}
            res["growth"][name + ("_cautious" if cautious else "")] = cell
    wins = [m for m in GRID if strict[m] and all(
        c[key(m)]["median"] > c[key(BASE)]["median"] and c[key(m)]["less"] < c[key(BASE)]["less"]
        for c in res["growth"].values())]
    res["Q2"] = {"verdict": "ADDING THE FUND HELPS" if wins else "NOT SHOWN", "mixes": [key(m) for m in wins]}
    res["Q3"] = {}
    for name, fs, bs in (("S1", "2000-03-24", "2017-12-15"), ("S2", "2007-10-12", "2021-11-12")):
        f, b = weekly(fund, fs)[1][:260], weekly(btc, bs)[1][:260]
        n = min(len(f), len(b))
        res["Q3"][name] = {"weeks": n, "falls": {key(m): float(simulate(f[None, :n], b[None, :n], m[0] / 100, m[1] / 100)[1][0])
                                                 for m in GRID}}
    res["real"] = {}
    for name, fs, e, tax in (("1996-2026", "1996-01-26", END, {}), ("2000-2012", "1999-12-31", "2012-12-28", {}),
                             ("2018-2026", "2018-01-05", END, {}), ("2018-2026 after tax", "2018-01-05", END, TAX)):
        f = weekly(fund, fs, e)[1][None, :]
        has_btc = fs >= "2011"
        b = weekly(btc, fs, e)[1][None, :] if has_btc else np.zeros_like(f)
        cell = {}
        for m in GRID:
            if m[1] and not has_btc:
                continue
            end, dd = simulate(f, b, m[0] / 100, m[1] / 100, **tax)
            cell[key(m)] = {"growth": float(end[0] ** (365.25 / 7 / f.shape[1]) - 1), "fall": float(dd[0])}
        res["real"][name] = cell
    pathlib.Path(a.out).write_text(json.dumps(res, indent=1) + "\n", "utf-8")
    print(json.dumps({k: res[k] for k in ("weeks", "Q1", "Q2")}))


if __name__ == "__main__":
    main()
