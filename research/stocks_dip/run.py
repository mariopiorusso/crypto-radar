"""STK-001 runner. Needs duckdb, only here. Inputs stay outside the repository.

python -m research.stocks_dip.run build --data DIR      build the tables and print data checks (no returns)
python -m research.stocks_dip.run dev|test --data DIR --out FILE
DIR holds ohlcv.csv, split.csv, dividend.csv, form4.csv, yahoo.parquet, items/*.parquet
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import hashlib
import json
import pathlib

from . import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/stk-001-plan.json"
D = dt.date
WINDOWS = {"dev": (D(2020, 1, 1), D(2022, 12, 31)), "test": (D(2023, 1, 1), D(2030, 1, 1))}
RULES = {"S1": (None, True), "S2": ("no filing", True), "S3": ("earnings", True), "S4": ("no filing", False)}


def check_plan():
    want = PLAN.with_suffix(".sha256").read_text().split()[0]
    if hashlib.sha256(PLAN.read_bytes()).hexdigest() != want:
        raise SystemExit("plan changed after registration")
    return want


def build(con, data, since="2019-10-01"):
    p = str(data)
    con.execute("set preserve_insertion_order=false")
    con.execute(f"""create or replace table px as select act_symbol s, date::date d, close::double c, volume::double v
      from read_csv('{p}/ohlcv.csv', all_varchar=true) where date>='{since}' and close::double>0
      qualify row_number() over (partition by act_symbol,date order by volume::double desc)=1""")
    con.execute(f"""create or replace table sp as select act_symbol s, ex_date::date d, product(to_factor::double/for_factor::double) f
      from read_csv('{p}/split.csv', all_varchar=true) where for_factor::double>0 and to_factor::double>0 group by all""")
    con.execute(f"""create or replace table dv as select act_symbol s, ex_date::date d, sum(amount::double) a
      from read_csv('{p}/dividend.csv', all_varchar=true) group by all""")
    con.execute(f"""create or replace table yh as select symbol s, report_date::date d, close::double c,
      lag(close::double) over w pc, lag(report_date::date) over w pd from '{p}/yahoo.parquet'
      where report_date>='{since}' window w as (partition by symbol order by report_date)""")
    con.execute("""create or replace table r0 as with a as (select *, lag(c) over w pc, lag(d) over w pd,
        avg(c*v) over (partition by s order by d rows between 20 preceding and 1 preceding) dv20
        from px window w as (partition by s order by d))
      select a.*, coalesce(sp.f,1) sf, coalesce(dv.a,0) div,
        case when yh.pd=a.pd and yh.pc>0 and yh.c>0 then (yh.c/yh.pc)/(a.c/a.pc) end yf
      from a left join sp using(s,d) left join dv using(s,d) left join yh on yh.s=a.s and yh.d=a.d""")
    con.execute("""create or replace table r1 as select *, coalesce(sum((abs(sf/yf-1)<0.01)::int) over
        (partition by s order by d rows between 5 preceding and 5 following exclude current row),0) nb from r0""")
    con.execute("""create or replace table bars as with x as (select *,
        (yf is not null and nb>=6 and abs(sf/yf-1)>0.05) fixed from r1)
      select s,d,pd,c,pc,v,dv20,fixed, case when fixed then yf else sf end f, case when fixed then 0 else div end div,
        (c*(case when fixed then yf else sf end)+(case when fixed then 0 else div end))/pc g from x""")
    con.execute(f"""create or replace table f4 as select cik,ticker s,insider_title title,tx_date::date t,filed_at::date f,
      tx_code,price_per_share::double pr,value_usd::double val from read_csv('{p}/form4.csv', all_varchar=true) where ticker is not null""")
    con.execute(f"""create or replace table k8 as select cik,item_code,accepted_at,
      timezone('America/New_York',accepted_at) ny from '{p}/items/*.parquet' where filing_date>='{since}'""")
    con.execute("""create or replace table falls as select s,d,pc,c*f/pc-1 r from bars
      where pc>=5 and dv20>=5e6 and d-pd<=5 and c*f/pc-1<=-0.15 and div<0.1*pc and d>='2020-01-01'""")


def load(con):
    """Events with cause, insider filing and price rows. Computes no post-event return."""
    cal = [r[0] for r in con.execute("select d from bars where s='SPY' order by d").fetchall()]
    span = collections.defaultdict(list)
    for s, cik, a, b in con.execute("select s,cik,min(f),max(f) from f4 group by all").fetchall():
        span[s].append((a, b, cik))
    falls = collections.defaultdict(list)
    for s, d in con.execute("select s,d from falls").fetchall():
        falls[s].append(d)
    events, reasons = [], collections.Counter()
    for s, days in sorted(falls.items()):
        for d in core.space_events(days):
            near = [(max((a - d).days, (d - b).days, 0), cik) for a, b, cik in span.get(s, [])]
            near = sorted(x for x in near if x[0] <= 400)
            if not near:
                reasons["no Form 4 issuer"] += 1
                continue
            events.append({"s": s, "d": d, "cik": near[0][1]})
    syms = sorted({e["s"] for e in events} | {"SPY", "IWM"})
    con.execute("create or replace temp table want(s varchar)")
    con.executemany("insert into want values (?)", [(s,) for s in syms])
    bars = {}
    for s, d, c, g, fixed in con.execute("""select s,list(d order by d),list(c order by d),list(coalesce(g,1) order by d),
            sum(fixed::int) from bars join want using(s) group by s""").fetchall():
        bars[s] = (d, g, c)
    ciks = {e["cik"] for e in events}
    items, filings = collections.defaultdict(list), collections.defaultdict(list)
    for cik, code, ny in con.execute("select cik,item_code,ny from k8 order by ny").fetchall():
        if cik in ciks:
            items[cik].append((ny, code))
    for cik, title, t, f, pr, val in con.execute("""select cik,title,t,f,pr,val from f4 where tx_code='P'
            and val between 10000 and 1e9 and pr>0 order by f""").fetchall():
        if cik in ciks and core.is_officer_or_director(title):
            filings[cik].append((f, t, pr))
    for e in events:
        k = bisect.bisect_left(cal, e["d"])
        nxt = cal[min(k + 1, len(cal) - 1)]
        lo, hi = dt.datetime.combine(cal[k - 1], dt.time()), dt.datetime.combine(nxt, dt.time(16))
        e["cause"] = core.classify([c for ny, c in items[e["cik"]] if lo <= ny < hi])
        e["next"] = nxt
        dates, _, closes = bars[e["s"]]
        e["ins"] = None
        for f, t, pr in filings[e["cik"]]:
            if e["d"] <= f <= e["d"] + dt.timedelta(30) and t >= e["d"]:
                a, b = bisect.bisect_left(dates, e["d"]), bisect.bisect_right(dates, f)
                if any(0.5 <= pr / c <= 1.5 for c in closes[a:b]):
                    e["ins"] = f
                    break
    return cal, bars, items, events, reasons


def make_trades(cal, bars, items, events, window, cause, insider, hold=core.HOLD, lag=1, exclude_insider=False):
    lo, hi = window
    held, out, skipped = {}, [], collections.Counter()
    picked = []
    for e in events:
        if not lo <= e["d"] <= hi or (cause and e["cause"] != cause):
            continue
        if (insider and not e["ins"]) or (exclude_insider and e["ins"]):
            continue
        base = e["ins"] if insider else e["d"]
        k = bisect.bisect_right(cal, base) + lag - 1
        if k >= len(cal):
            skipped["too recent"] += 1
            continue
        picked.append((cal[k], e))
    spy, iwm = bars["SPY"], bars["IWM"]
    for day, e in sorted(picked, key=lambda x: (x[0], x[1]["s"])):
        if held.get(e["s"], D(1900, 1, 1)) >= day:
            skipped["already held"] += 1
            continue

        def info(last, cik=e["cik"]):
            t = dt.datetime.combine(last, dt.time())
            days = [((ny - t).days, c) for ny, c in items[cik]]
            return (any(c == "1.03" and -90 <= x <= 60 for x, c in days),
                    any(c in ("2.01", "3.01", "5.01") and -15 <= x <= 15 for x, c in days))
        t = core.simulate(*bars[e["s"]], day, cal, hold, info)
        if t is None:
            skipped["no price at entry or window not finished"] += 1
            continue
        held[e["s"]] = t["exit"]
        for name, b in (("spy", spy), ("iwm", iwm)):
            i, j = bisect.bisect_left(b[0], t["entry"]), bisect.bisect_left(b[0], t["exit"])
            v = 1.0
            for x in b[1][i + 1:j + 1]:
                v *= x
            t[name] = v - 1
        out.append({**t, "s": e["s"], "d": e["d"], "cause": e["cause"]})
    return out, dict(skipped)


def judge(trades, cal, bars, window, cost, stress, tax):
    if not trades:
        return {"trades": 0}
    ex = [core.net(t["ret"], cost) - t["spy"] for t in trades]
    p, ci = core.month_bootstrap([(t["entry"], x) for t, x in zip(trades, ex)])
    first, last = min(t["d"] for t in trades), max(t["d"] for t in trades)
    lo = window[0]
    mid = lo + (last - lo) / 2
    h1 = [x for t, x in zip(trades, ex) if t["d"] <= mid]
    h2 = [x for t, x in zip(trades, ex) if t["d"] > mid]
    a, b = min(t["entry"] for t in trades), max(t["exit"] for t in trades)
    days = [d for d in cal if a <= d <= b]
    rets, expo, taken = core.sleeve(trades, days, cost)
    g = dict(zip(bars["SPY"][0], bars["SPY"][1]))
    spy = [0.0] + [g[d] - 1 for d in days[1:]]
    w = core.mean(expo)
    mix = [w * r for r in spy]
    tot = lambda rs: __import__("math").prod(1 + r for r in rs) - 1
    nets = [core.net(t["ret"], cost) for t in trades]
    return {
        "trades": len(trades), "first_event": str(first), "last_event": str(last), "middle_day": str(mid),
        "mean_net": core.mean(nets), "median_net": sorted(nets)[len(nets) // 2], "win_rate": core.mean([x > 0 for x in nets]),
        "beat_spy_rate": core.mean([x > 0 for x in ex]),
        "mean_spy": core.mean([t["spy"] for t in trades]), "excess": core.mean(ex), "excess_ci95": ci, "p": p,
        "excess_half1": core.mean(h1), "n_half1": len(h1), "excess_half2": core.mean(h2), "n_half2": len(h2),
        "excess_stress": core.mean([core.net(t["ret"], stress) - t["spy"] for t in trades]),
        "excess_without_best": core.mean(core.drop_best(ex)),
        "excess_iwm": core.mean([core.net(t["ret"], cost) - t["iwm"] for t in trades]),
        "delisted": sum(t["delisted"] for t in trades),
        "delisting_returns": dict(collections.Counter(str(round(t["delist_ret"], 2)) for t in trades if t["delisted"])),
        "sleeve": {"trades_taken": taken, "exposure": w, "sharpe": core.sharpe(rets), "mix_sharpe": core.sharpe(mix),
                   "drawdown": core.max_drawdown(rets), "spy_drawdown": core.max_drawdown(spy), "mix_drawdown": core.max_drawdown(mix),
                   "total": tot(rets), "spy_total": tot(spy), "mix_total": tot(mix),
                   "after_tax_total": core.after_tax(rets, days, tax, True) - 1,
                   "spy_after_tax_total": core.after_tax(spy, days, tax, False) - 1},
    }


def verdict(r, holm_p):
    if r["trades"] < 100:
        return "INCONCLUSIVE", {}
    s = r["sleeve"]
    c = {"a": r["excess"] > 0 and holm_p < 0.05 and r["excess_ci95"][0] > 0,  # interval: amendment 1
         "b": r["excess_half1"] > 0 and r["excess_half2"] > 0,
         "c": r["excess_stress"] > 0, "d": r["excess_without_best"] > 0,
         "e": s["sharpe"] > s["mix_sharpe"] and s["drawdown"] <= s["spy_drawdown"]}
    return ("PASS" if all(c.values()) else "FAIL"), c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["build", "dev", "test"])
    ap.add_argument("--data", required=True, type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    a = ap.parse_args()
    import duckdb
    plan_hash = check_plan()
    con = duckdb.connect(str(a.data / "stk001.db"))
    if a.mode == "build":
        build(con, a.data)
    cal, bars, items, events, reasons = load(con)
    if a.mode == "build":
        print("calendar", cal[0], cal[-1], len(cal), "events", len(events), dict(reasons))
        c = collections.Counter((e["d"].year, e["cause"], bool(e["ins"])) for e in events)
        for k in sorted(c):
            print(*k, c[k])
        print("corrected days", con.execute("select count(*),count(distinct s) from bars where fixed").fetchall())
        return
    if a.out.exists():
        raise SystemExit("result file exists: each window is run once")
    plan = json.loads(PLAN.read_text())
    cost, stress, tax = plan["costs"]["round_trip"], plan["costs"]["stress"], plan["costs"]["tax_parameter"]
    w = WINDOWS[a.mode]
    J = lambda t: judge(t, cal, bars, w, cost, stress, tax)
    res = {"plan_sha256": plan_hash, "window": a.mode, "prices_to": str(cal[-1]), "rules": {}, "info": {}}
    for k, (cause, ins) in RULES.items():
        t, skipped = make_trades(cal, bars, items, events, w, cause, ins)
        res["rules"][k] = {**J(t), "skipped": skipped}
    hp = core.holm({k: r["p"] for k, r in res["rules"].items() if r["trades"]})
    for k, r in res["rules"].items():
        if r["trades"]:
            r["holm_p"] = hp[k]
            if a.mode == "test":
                r["verdict"], r["criteria"] = verdict(r, hp[k])
    for k, (cause, ins) in RULES.items():
        for h in (20, 120):
            res["info"][f"{k}_hold{h}"] = J(make_trades(cal, bars, items, events, w, cause, ins, hold=h)[0])
    res["info"]["no_insider_entered_6_days_later"] = J(make_trades(cal, bars, items, events, w, None, False, lag=6, exclude_insider=True)[0])
    if a.mode == "dev":
        calm = [e for e in events if not D(2020, 2, 1) <= e["d"] <= D(2020, 4, 30)]
        res["info"]["S1_without_2020_crash"] = J(make_trades(cal, bars, items, calm, w, None, True)[0])
    a.out.write_text(json.dumps(res, indent=1, default=str) + "\n")
    for k, r in {**res["rules"], **res["info"]}.items():
        if r["trades"]:
            print(f"{k:34} n={r['trades']:4} net={r['mean_net']:+.4f} excess={r['excess']:+.4f} ci=[{r['excess_ci95'][0]:+.3f},{r['excess_ci95'][1]:+.3f}] p={r['p']:.4f} iwm={r['excess_iwm']:+.4f} {r.get('verdict','')}")


if __name__ == "__main__":
    main()
