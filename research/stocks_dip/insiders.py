"""STK-002: three or more insiders buying within 30 days. Definitions: docs/prereg/stk-002-plan.json.

python -m research.stocks_dip.insiders build|run --data DIR [--out FILE]
DIR as for research.stocks_dip.run, plus insiders.csv and entity.parquet.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import hashlib
import json
import pathlib

from . import core, run

PLAN = run.ROOT / "docs/prereg/stk-002-plan.json"
D = dt.date
HOLD = 120
WINDOWS = {"deciding": (D(2018, 4, 1), D(2019, 12, 31)), "later_1": (D(2020, 1, 1), D(2022, 12, 31)),
           "later_2": (D(2023, 1, 1), D(2030, 1, 1)), "information_2012_2017": (D(2012, 1, 1), D(2017, 12, 31))}


def signals(purchases, need=3, span=30):
    """purchases: [(filing day, insider id)] of one issuer. Days on which `need` insiders filed within `span` days."""
    purchases = sorted(purchases)
    out = []
    for f in sorted({p[0] for p in purchases}):
        who = {i for g, i in purchases if f - dt.timedelta(span - 1) <= g <= f}
        if len(who) >= need:
            out.append(f)
    return out


def follow(bars, symbol, others, calendar, until):
    """Append the rows of a successor ticker when `symbol` stops trading before `until`."""
    dates, gross, closes = bars[symbol]
    if dates[-1] >= until:
        return bars[symbol]
    i = bisect.bisect_right(calendar, dates[-1])
    limit = calendar[min(i + core.MAX_LATE - 1, len(calendar) - 1)]
    for o in others:
        if o == symbol or o not in bars:
            continue
        d, g, c = bars[o]
        k = bisect.bisect_right(d, dates[-1])
        if k < len(d) and d[k] <= limit and 0.7 <= c[k] / closes[-1] <= 1.3:
            return dates + d[k:], gross + [c[k] / closes[-1]] + g[k + 1:], closes + c[k:]
    return bars[symbol]


def build(con, data):
    run.build(con, data, since="2011-01-01")
    con.execute(f"""create or replace table ins as select filing_date::date f, trade_date::date t, lpad(company_cik,10,'0') cik,
      insider_cik who, avg_price::double pr, value_usd::double val,
      upper(trim(regexp_replace(split_part(split_part(ticker,',',1),';',1),'^.*:',''))) s
      from read_csv('{data}/insiders.csv', all_varchar=true) where transaction='buy'""")
    con.execute(f"create or replace table ent as select cik, max(sic) sic from '{data}/entity.parquet' group by cik")


def load(con):
    cal = [r[0] for r in con.execute("select d from bars where s='SPY' order by d").fetchall()]
    rows = con.execute("""select i.cik,i.s,i.f,i.who,i.pr from ins i left join ent using(cik)
      where val between 10000 and 1e9 and f-t between 0 and 30 and pr>0 and coalesce(sic,'') not in ('6726','6770')
      and s in (select distinct s from bars) order by i.cik,i.f,i.who,i.pr""").fetchall()
    con.execute("create or replace temp table want as select distinct s from (values ('SPY'),('IWM')) t(s) union select s from ins")
    bars, volume = {}, {}
    for s, d, c, g, v in con.execute("""select s,list(d order by d),list(c order by d),list(coalesce(g,1) order by d),
            list(coalesce(dv20,0) order by d) from bars join want using(s) group by s""").fetchall():
        bars[s], volume[s] = (d, g, c), v
    buys, tickers = collections.defaultdict(list), collections.defaultdict(set)
    for cik, s, f, who, pr in rows:
        tickers[cik].add(s)
        d, _, c = bars[s]
        k = bisect.bisect_right(d, f) - 1
        if k >= 0 and 0.5 <= pr / c[k] <= 2:
            buys[cik].append((f, who, s))
    items = collections.defaultdict(list)
    for cik, code, ny in con.execute("select cik,item_code,ny from k8 order by ny").fetchall():
        if cik in buys:
            items[cik].append((ny, code))
    out = []
    for cik, b in sorted(buys.items()):
        latest = {}
        for f, _, s in b:
            latest.setdefault(f, s)
        for f in signals([(x[0], x[1]) for x in b]):
            s = latest[f]
            d, _, c = bars[s]
            k = bisect.bisect_right(d, f) - 1
            if (f - d[k]).days <= 5 and c[k] >= 5 and volume[s][k] >= 1e6 \
                    and k + 1 - bisect.bisect_right(d, f - dt.timedelta(120)) >= 60:
                out.append((f, cik, s))
    return cal, bars, items, tickers, sorted(out)


def make_trades(cal, bars, items, tickers, sig, window):
    held, out, skipped = {}, [], collections.Counter()
    for f, cik, s in sig:
        if not window[0] <= f <= window[1]:
            continue
        k = bisect.bisect_right(cal, f)
        if k + HOLD >= len(cal):
            skipped["window not finished"] += 1
            continue
        day = cal[k]
        if held.get(cik, D(1900, 1, 1)) >= day:
            skipped["already held"] += 1
            continue
        rows = follow(bars, s, sorted(tickers[cik]), cal, cal[k + HOLD])

        def info(last):
            t = dt.datetime.combine(last, dt.time())
            days = [((ny - t).days, c) for ny, c in items[cik]]
            return (any(c == "1.03" and -90 <= x <= 60 for x, c in days),
                    any(c in ("2.01", "3.01", "5.01") and -15 <= x <= 15 for x, c in days))
        t = core.simulate(*rows, day, cal, HOLD, info)
        if t is None:
            skipped["no price at entry or window not finished"] += 1
            continue
        held[cik] = t["exit"]
        for name, b in (("spy", bars["SPY"]), ("iwm", bars["IWM"])):
            i, j = bisect.bisect_left(b[0], t["entry"]), bisect.bisect_left(b[0], t["exit"])
            v = 1.0
            for x in b[1][i + 1:j + 1]:
                v *= x
            t[name] = v - 1
        out.append({**t, "s": s, "d": f})
    return out, dict(skipped)


def verdict(res):
    r = res["deciding"]
    if r["trades"] < 100:
        return "INCONCLUSIVE", {}
    s = r["sleeve"]
    c = {"a": r["excess"] > 0 and r["p"] < 0.05 and r["excess_ci95"][0] > 0,
         "b": r["excess_half1"] > 0 and r["excess_half2"] > 0, "c": r["excess_stress"] > 0,
         "d": r["excess_without_best"] > 0,
         "e": s["sharpe"] > s["mix_sharpe"] and s["drawdown"] <= s["spy_drawdown"],
         "g": res["later_1"]["excess"] > 0 and res["later_2"]["excess"] > 0}
    return ("PASS" if all(c.values()) else "FAIL"), c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["build", "run"])
    ap.add_argument("--data", required=True, type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    a = ap.parse_args()
    import duckdb
    plan_hash = hashlib.sha256(PLAN.read_bytes()).hexdigest()
    if PLAN.with_suffix(".sha256").read_text().split()[0] != plan_hash:
        raise SystemExit("plan changed after registration")
    con = duckdb.connect(str(a.data / "stk002.db"))
    if a.mode == "build":
        build(con, a.data)
    cal, bars, items, tickers, sig = load(con)
    if a.mode == "build":
        print("signal days by year", sorted(collections.Counter(f.year for f, _, _ in sig).items()))
        return
    if a.out.exists():
        raise SystemExit("result file exists: the test is run once")
    c = json.loads(PLAN.read_text())["costs"]
    res = {"plan_sha256": plan_hash, "prices_to": str(cal[-1])}
    for name, w in WINDOWS.items():
        t, skipped = make_trades(cal, bars, items, tickers, sig, w)
        res[name] = {**run.judge(t, cal, bars, w, c["round_trip"], c["stress"], c["tax_parameter"]), "skipped": skipped}
    res["verdict"], res["criteria"] = verdict(res)
    a.out.write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
