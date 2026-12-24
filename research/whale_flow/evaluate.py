"""DEV-031 test runner for the frozen plan PR-DEV031-v1 (docs/prereg/dev-031-plan.json).

    python -m research.whale_flow.evaluate insample [--out C:/crypto-radar-data/dev031]   # once
    python -m research.whale_flow.evaluate test     [--out C:/crypto-radar-data/dev031]   # once

Refuses unless (1) the plan bytes match the committed SHA-256, (2) the collection under --out is complete
(every planned coin-month and BTC kline month has a final ledger status), and (3) <out>/<PHASE>_RUN.lock does not
exist; it writes that lock before computing anything. Reads only the hourly aggregates and BTC opens kept by the
collector; downloads nothing. Weekly portfolio maths, bootstrap and criteria are DEV-022's
(research/derivatives_ranks/portfolio.py), with Holm m = 1.
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from research.derivatives_ranks import portfolio as pf

from . import aggregate as ag
from . import common as cm

HOUR_MS = ag.HOUR_MS
WEEK_MS = 7 * ag.DAY_MS
WINDOW_HOURS = 168
MIN_HOURS = 160
ENTRY_FALLBACK_HOURS = 6
AGE_DAYS = 30
MIN_ELIGIBLE = 10
COSTS = [0.002, 0.005, 0.010]
BASE_RT = 0.005
PB1_SIDE = 0.0015
F = {k: i for i, k in enumerate(ag.FIELDS)}


def ms(iso):
    return int(datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp() * 1000)


def iso(t):
    return datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def mondays(first, last):
    out, t = [], ms(first)
    while t <= ms(last):
        out.append(t)
        t += WEEK_MS
    return out


# ---------------------------------------------------------------- data

def load_coin(out, sym, months):
    hours = {}
    for ym in months:
        p = Path(out) / 'agg' / sym / f'{ym}.json'
        if p.exists():
            for r in json.loads(p.read_text(encoding='utf-8'))['hourly']:
                hours[r[0]] = r
    return hours


def load_btc(out, months):
    opens = {}
    for ym in months:
        p = Path(out) / 'btc' / f'{ym}.json'
        if p.exists():
            opens.update(json.loads(p.read_text(encoding='utf-8'))['open_by_date'])
    return opens


def signal_w(hours, t):
    """Plan signal: net large taker buy / total notional over hours [t - 168h, t); None if undefined."""
    lb = ls = tot = 0.0
    n = 0
    for i in range(1, WINDOW_HOURS + 1):
        r = hours.get(t - i * HOUR_MS)
        if r is None:
            continue
        if r[F['threshold']] is None:
            return None
        n += 1
        lb += r[F['large_buy']]
        ls += r[F['large_sell']]
        tot += r[F['all_buy']] + r[F['all_sell']]
    if n < MIN_HOURS or tot <= 0:
        return None
    return (lb - ls) / tot


def entry(hours, t):
    for i in range(0, ENTRY_FALLBACK_HOURS):
        r = hours.get(t + i * HOUR_MS)
        if r is not None:
            return r[F['first_price']]
    return None


def exit_price(hours, t):
    """(price, fallback_used)."""
    e = entry(hours, t + WEEK_MS)
    if e is not None:
        return e, False
    for i in range(WEEK_MS // HOUR_MS - 1, -1, -1):
        r = hours.get(t + i * HOUR_MS)
        if r is not None:
            return r[F['last_price']], True
    return None, False


def coin_records(hours, listing, times):
    lst = ms(listing + 'T00:00:00Z') if listing else None
    out = []
    for t in times:
        e = entry(hours, t)
        x, fb = exit_price(hours, t) if e is not None else (None, False)
        out.append(dict(W=signal_w(hours, t), E=e, X=x, X_fallback=fb,
                        aged=lst is not None and lst <= t - AGE_DAYS * ag.DAY_MS))
    return out


def weekly_books(recs, times, top):
    weeks = []
    for i, t in enumerate(times):
        el = sorted(c for c, r in recs.items() if r[i]['aged'] and r[i]['W'] is not None
                    and r[i]['E'] is not None and r[i]['X'] is not None)
        ret = {c: recs[c][i]['X'] / recs[c][i]['E'] - 1 for c in el}
        if len(el) < MIN_ELIGIBLE:
            sel = None
        elif top:
            sel = pf.top_quintile({c: recs[c][i]['W'] for c in el}, True)
        else:
            sel = el
        weeks.append(dict(t=t, n_eligible=len(el), selected=sel, ret=ret))
    return weeks


def btc_book(opens, times):
    weeks = []
    for t in times:
        d0 = date.fromisoformat(iso(t)[:10])
        a, b = opens.get(d0.isoformat()), opens.get((d0 + timedelta(days=7)).isoformat())
        ok = a is not None and b is not None
        weeks.append(dict(t=t, n_eligible=1, selected=['BTCUSDT'] if ok else None,
                          ret={'BTCUSDT': b / a - 1} if ok else {}))
    return weeks


def pb1(btc_weeks, times):
    """DEV-025 PB1: BTC buy-and-hold, 0.15% per side, entry at the first week and exit at the last."""
    g = [w['ret'].get('BTCUSDT', 0.0) for w in btc_weeks]
    net = list(g)
    if net:
        net[0] = (1 + net[0]) * (1 - PB1_SIDE) - 1
        net[-1] = (1 + net[-1]) * (1 - PB1_SIDE) - 1
    return net


def cagr(rets):
    if not rets:
        return None
    v = 1 + pf.compound(rets)
    return v ** (52 / len(rets)) - 1 if v > 0 else -1.0


def by_year(rets, times):
    out = {}
    for r, t in zip(rets, times):
        out.setdefault(iso(t)[:4], []).append(r)
    return {y: pf.sharpe(v) for y, v in sorted(out.items())}


# ---------------------------------------------------------------- evaluation

def evaluate(out, plan, phase):
    per = plan['periods']['in_sample' if phase == 'insample' else 'test']
    times = mondays(per['first_rebalance'], per['last_rebalance'])
    months = plan['subset']['months']
    recs = {}
    for c in plan['subset']['coins']:
        recs[c['symbol']] = coin_records(load_coin(out, c['symbol'], months), c['listing_first_aggtrades'], times)
    top_w, uni_w = weekly_books(recs, times, True), weekly_books(recs, times, False)
    btc_w = btc_book(load_btc(out, months), times)
    halves = None
    if phase == 'test':
        h = plan['periods']['test_halves']
        halves = [(ms(h['first'][0]), ms(h['first'][1])), (ms(h['second'][0]), ms(h['second'][1]))]
    res = dict(phase=phase, weeks=len(times), first_rebalance=iso(times[0]), last_rebalance=iso(times[-1]),
               cash_weeks=sum(w['selected'] is None for w in uni_w),
               mean_eligible=pf.mean([w['n_eligible'] for w in uni_w]),
               min_eligible=min(w['n_eligible'] for w in uni_w),
               mean_top_k=pf.mean([len(w['selected']) for w in top_w if w['selected']]),
               exit_fallbacks=sum(recs[c][i]['X_fallback'] for i in range(len(times))
                                  for c in (top_w[i]['selected'] or [])),
               by_cost={})
    weekly = []
    for rt in COSTS:
        top, uni, btc = pf.simulate(top_w, rt), pf.simulate(uni_w, rt), pf.simulate(btc_w, rt)
        tn, un, bn = [w['net'] for w in top], [w['net'] for w in uni], [w['net'] for w in btc]
        spread = [a - b for a, b in zip(tn, un)]
        ci, p = pf.ci_and_p(spread)
        rec = dict(mean_weekly_spread=pf.mean(spread), spread_ci95=ci, p_one_sided=p,
                   top_cum_net=pf.compound(tn), universe_cum_net=pf.compound(un), btc_cum_net=pf.compound(bn),
                   top_cagr=cagr(tn), top_sharpe=pf.sharpe(tn), universe_sharpe=pf.sharpe(un), btc_sharpe=pf.sharpe(bn),
                   top_max_dd=pf.max_drawdown(tn), universe_max_dd=pf.max_drawdown(un), btc_max_dd=pf.max_drawdown(bn),
                   top_mean_turnover=pf.mean([w['turnover'] for w in top]))
        if halves:
            rec['halves'] = [pf.mean([s for s, t in zip(spread, times) if lo <= t <= hi]) for lo, hi in halves]
            rec['halves_weeks'] = [sum(lo <= t <= hi for t in times) for lo, hi in halves]
        res['by_cost'][pf.cost_key(rt)] = rec
        if rt == BASE_RT:
            weekly = [dict(t=iso(t), n=su['n_eligible'], top=a, universe=b, btc=c, spread=a - b,
                           selected=st['selected'])
                      for t, a, b, c, st, su in zip(times, tn, un, bn, top_w, uni_w)]
            pb = pb1(btc_w, times)
            res['pb1'] = dict(cagr=cagr(pb), sharpe=pf.sharpe(pb), max_dd=pf.max_drawdown(pb),
                              sharpe_by_year=by_year(pb, times), top_sharpe_by_year=by_year(tn, times))
            res['pb1']['beats_pb1'] = (None not in (rec['top_cagr'], res['pb1']['cagr'], rec['top_sharpe'], res['pb1']['sharpe'])
                                       and rec['top_cagr'] > res['pb1']['cagr'] and rec['top_sharpe'] > res['pb1']['sharpe']
                                       and abs(rec['top_max_dd']) <= abs(res['pb1']['max_dd']))
    res['gross_mean_weekly_spread'] = pf.mean([a['gross'] - b['gross'] for a, b in
                                               zip(pf.simulate(top_w, 0.0), pf.simulate(uni_w, 0.0))])
    if phase == 'test':
        holm_p = res['by_cost'][pf.cost_key(BASE_RT)]['p_one_sided']      # Holm with m = 1
        c, history, final = pf.criteria(res, holm_p, holdout_spread=None)
        res.update(holm_adjusted_p=holm_p, criteria=c, history_verdict=history, final_verdict=final)
    return res, weekly


# ---------------------------------------------------------------- CLI

def preflight(out, plan, phase):
    st = ag.collection_status(out, plan)
    if not st['complete']:
        raise SystemExit(f'REFUSED: collection incomplete ({st["items_done"]}/{st["items_total"]} items) under {out}')
    lock = Path(out) / f'{phase.upper()}_RUN.lock'
    if lock.exists():
        raise SystemExit(f'REFUSED: {lock} exists; the {phase} period may be run only once under this plan')
    return st, lock


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('phase', choices=['insample', 'test'])
    ap.add_argument('--out', default=str(cm.DEFAULT_OUT))
    ap.add_argument('--docs', default=str(cm.ROOT / 'docs'))
    a = ap.parse_args(argv)
    plan, digest = cm.load_plan()
    out = Path(a.out)
    st, lock = preflight(out, plan, a.phase)
    if a.phase == 'test' and not (out / 'INSAMPLE_RUN.lock').exists():
        raise SystemExit('REFUSED: run the in-sample period first (plan order)')
    lock.write_text(f'{plan["id"]} {digest} {datetime.now(timezone.utc).isoformat()}\n')
    res, weekly = evaluate(out, plan, a.phase)
    res.update(plan_id=plan['id'], plan_sha256=digest, collection=dict(
        items_ok=st['items_ok'], items_missing=st['items_missing'], missing=st['missing'],
        bytes_transferred=st['bytes_transferred'], kept_bytes=st['kept_bytes']))
    name = 'in-sample' if a.phase == 'insample' else 'test'
    path = Path(a.docs) / f'dev-031-{name}-results.json'
    path.write_text(json.dumps(dict(summary=res, weekly_at_0_5pct=weekly), indent=1, default=str) + '\n', encoding='utf-8')
    b = res['by_cost'][pf.cost_key(BASE_RT)]
    print(f'{a.phase}: weeks={res["weeks"]} mean spread@0.5%={b["mean_weekly_spread"]} CI={b["spread_ci95"]} '
          f'verdict={res.get("final_verdict", "n/a (in-sample)")} -> {path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
