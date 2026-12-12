"""Do the scanner's own continuous scores predict forward returns after costs?

Pre-registered plan: docs/prereg/scanner-scores-plan.json (SHA-256 in scanner-scores-plan.sha256).
Read-only on the snapshot DB. Writes one JSON report. Research only: nothing here trades.

Usage:
    python -I research/scanner_scores/score_study.py <snapshot.db> <out.json> [--plan docs/prereg/scanner-scores-plan.json]
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

CUTOFF = pd.Timestamp('2026-12-09T16:24:31Z')
TRAIN_END = pd.Timestamp('2026-11-16T00:00:00Z')
EMBARGO = pd.Timedelta(hours=24)
HORIZONS = (1, 6, 24, 72)
COSTS = {'low_0.2pct': 0.002, 'base_0.5pct': 0.005, 'stressed_1.0pct': 0.01}
BASE = 'base_0.5pct'
SCORE_TOL = pd.Timedelta(minutes=15).value
ENTRY_TOL = pd.Timedelta(minutes=15).value
EXIT_TOL = pd.Timedelta(minutes=30).value
REPS, SEED = 2000, 7
BTC = 'bitcoin'
PLAN_SHA = 'cad41fa863986824cbeb30de62bc1f834ca2d5bbcd38cd8ed658fe2cfa49799a'


def check_plan(path):
    raw = Path(path).read_bytes().replace(b'\r\n', b'\n')
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PLAN_SHA:
        sys.exit(f'Plan hash mismatch: {digest} != {PLAN_SHA}. The plan is frozen; refuse to run.')
    return digest


def load(db):
    c = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    c.execute('PRAGMA query_only=1')
    m = pd.read_sql('SELECT ts, coin_id, price FROM market_observations WHERE price > 0', c)
    ce = pd.read_sql('SELECT market_ts, coin_id, pre_score, decision FROM candidate_evaluations '
                     'WHERE pre_score IS NOT NULL', c)
    cols = {r[1] for r in c.execute('PRAGMA table_info(assessments)')}
    kind = "WHERE coalesce(assessment_kind,'ai')='ai'" if 'assessment_kind' in cols else ''
    a = pd.read_sql(f'SELECT ts, coin_id, surge_score, confidence FROM assessments {kind}', c)
    c.close()
    for df, col in ((m, 'ts'), (ce, 'market_ts'), (a, 'ts')):
        df[col] = pd.to_datetime(df[col], utc=True, format='ISO8601').dt.as_unit('ns').astype('int64')
    if (m['ts'] > CUTOFF.value).any():
        sys.exit('Prices after the snapshot cutoff: refuse to run (look-ahead guard).')
    return m, ce, a


def price_index(m):
    out = {}
    for coin, g in m.sort_values(['coin_id', 'ts']).groupby('coin_id'):
        out[coin] = (g['ts'].to_numpy(), g['price'].to_numpy())
    return out


def first_after(ts, t, tol, strict=True):
    i = np.searchsorted(ts, t, 'right' if strict else 'left')
    ok = (i < len(ts)) & (ts[np.clip(i, 0, len(ts) - 1)] - t <= tol)
    return np.where(ok, i, -1)


def forward(prices, coin, t_ns):
    """Entry = first price strictly after t (<=15 min); exits at entry+H (<=30 min). Returns entry ts, {H: return}."""
    t_ns = np.asarray(t_ns, dtype='int64')
    if coin not in prices:
        return np.full(len(t_ns), -1), {h: np.full(len(t_ns), np.nan) for h in HORIZONS}
    ts, px = prices[coin]
    e = first_after(ts, t_ns, ENTRY_TOL)
    ets = np.where(e >= 0, ts[np.clip(e, 0, None)], -1)
    rets = {}
    for h in HORIZONS:
        target = ets + pd.Timedelta(hours=h).value
        x = first_after(ts, target, EXIT_TOL, strict=False)
        ok = (e >= 0) & (x >= 0) & (target + EXIT_TOL <= CUTOFF.value)
        r = np.where(ok, px[np.clip(x, 0, None)] / px[np.clip(e, 0, None)] - 1, np.nan)
        rets[h] = r
    return ets, rets


def build_panel(prices, ce):
    ce = ce.sort_values(['coin_id', 'market_ts'])
    start = pd.Timestamp(ce['market_ts'].min(), tz='UTC').ceil('h')
    hours = pd.date_range(start, CUTOFF, freq='h').as_unit('ns').asi8
    rows = []
    for coin, g in ce.groupby('coin_id'):
        st, sc = g['market_ts'].to_numpy(), g['pre_score'].to_numpy()
        i = np.searchsorted(st, hours, 'right') - 1
        ok = (i >= 0) & (hours - st[np.clip(i, 0, None)] < SCORE_TOL)
        hh, ss = hours[ok], sc[i[ok]]
        _, rets = forward(prices, coin, hh)
        d = pd.DataFrame({'hour': hh, 'coin_id': coin, 'score': ss, **{f'r{h}': rets[h] for h in HORIZONS}})
        rows.append(d)
    p = pd.concat(rows, ignore_index=True)
    for h in HORIZONS:
        p[f'x{h}'] = p[f'r{h}'] - p.groupby('hour')[f'r{h}'].transform('mean')
    p['day'] = pd.to_datetime(p['hour'], utc=True).dt.floor('D')
    return p


def period_mask(t_ns, h_hours, period):
    end = t_ns + pd.Timedelta(hours=h_hours).value + EXIT_TOL
    if period == 'train':
        return end <= TRAIN_END.value
    if period == 'test':
        return t_ns >= (TRAIN_END + EMBARGO).value
    return np.ones(len(t_ns), bool)


def boot_mean_ci(daily, rng):
    v = np.asarray(daily, float)
    v = v[~np.isnan(v)]
    if len(v) < 5:
        return [None, None]
    idx = rng.integers(0, len(v), (REPS, len(v)))
    b = v[idx].mean(1)
    return [round(float(np.percentile(b, 2.5)), 4), round(float(np.percentile(b, 97.5)), 4)]


def ic_stats(p, h, period):
    col = f'x{h}'
    d = p[period_mask(p['hour'].to_numpy(), h, period) & p[col].notna()]
    per_hour = d.groupby('hour').filter(lambda g: len(g) >= 10).groupby('hour').apply(
        lambda g: g['score'].rank().corr(g[col].rank()), include_groups=False)
    if per_hour.empty:
        return dict(hours=0, days=0, ic=None, t=None)
    day = pd.to_datetime(per_hour.index, utc=True).floor('D')
    daily = per_hour.groupby(day).mean().dropna()
    n = len(daily)
    t = float(daily.mean() / (daily.std(ddof=1) / np.sqrt(n))) if n > 2 and daily.std() > 0 else None
    return dict(hours=int(len(per_hour)), days=n, ic=round(float(daily.mean()), 4), t=round(t, 2) if t else None)


def quintiles(p, period, h=24):
    col = f'x{h}'
    d = p[period_mask(p['hour'].to_numpy(), h, period) & p[col].notna()].copy()
    d['q'] = d.groupby('hour')['score'].transform(
        lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) if len(s) >= 10 else np.nan)
    d = d.dropna(subset=['q'])
    out = {}
    for q, g in d.groupby('q'):
        daily = g.groupby('day')[col].mean()
        out[f'Q{int(q) + 1}'] = dict(rows=int(len(g)), mean_excess_pct=round(100 * float(daily.mean()), 3),
                                     mean_score=round(float(g['score'].mean()), 1))
    return out


def stats(daily):
    v = np.asarray(daily, float)
    if len(v) == 0:
        return {}
    eq = np.cumprod(1 + v)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    sd = v.std(ddof=1) if len(v) > 1 else 0
    return dict(days=len(v), cum_net_pct=round(100 * float(eq[-1] - 1), 2),
                mean_daily_pct=round(100 * float(v.mean()), 3),
                sharpe_365=round(float(v.mean() / sd * np.sqrt(365)), 2) if sd > 0 else None,
                max_drawdown_pct=round(100 * dd, 2))


def daily_books(p, prices, period, rng):
    """00:00 UTC rebalance, 24 h hold. Books: top quintile, ex-bottom quintile, pre_score>=45, equal-weight all."""
    d = p[(pd.to_datetime(p['hour'], utc=True).dt.hour == 0)
          & period_mask(p['hour'].to_numpy(), 24, period) & p['r24'].notna()].copy()
    d = d.groupby('hour').filter(lambda g: len(g) >= 10)
    if d.empty:
        return {'note': 'no eligible days'}
    d['pct'] = d.groupby('hour')['score'].rank(pct=True, method='first')
    gross = pd.DataFrame({
        'top_quintile': d[d['pct'] > 0.8].groupby('hour')['r24'].mean(),
        'ex_bottom_quintile': d[d['pct'] > 0.2].groupby('hour')['r24'].mean(),
        'candidates_ge45': d[d['score'] >= 45].groupby('hour')['r24'].mean(),
        'equal_weight_all': d.groupby('hour')['r24'].mean(),
    })
    out = {'days': int(len(gross)), 'first_day': str(pd.Timestamp(gross.index.min(), tz='UTC').date()),
           'last_day': str(pd.Timestamp(gross.index.max(), tz='UTC').date()),
           'candidate_days_with_any_coin': int(gross['candidates_ge45'].notna().sum()),
           'gross': {k: stats(gross[k].dropna()) for k in gross}}
    # BTC buy-and-hold over the same span, one round trip.
    btc = None
    if BTC in prices:
        ts, px = prices[BTC]
        a = first_after(ts, np.array([gross.index.min()]), ENTRY_TOL)[0]
        b = first_after(ts, np.array([gross.index.max() + pd.Timedelta(hours=24).value]), EXIT_TOL, strict=False)[0]
        if a >= 0 and b >= 0:
            btc = float(px[b] / px[a] - 1)
    for name, cost in COSTS.items():
        net = gross.sub(cost)
        net['candidates_ge45'] = gross['candidates_ge45'].sub(cost).fillna(0.0)  # no candidate -> cash
        block = {k: stats(net[k]) for k in net}
        block['btc_buy_hold'] = dict(cum_net_pct=round(100 * (btc - cost), 2)) if btc is not None else None
        block['cash'] = dict(cum_net_pct=0.0)
        for k in ('top_quintile', 'ex_bottom_quintile', 'candidates_ge45'):
            ex = (net[k] - net['equal_weight_all']).dropna()
            block[k]['excess_vs_equal_weight_mean_daily_pct'] = round(100 * float(ex.mean()), 3)
            block[k]['excess_vs_equal_weight_ci95_pct'] = [None if x is None else round(100 * x, 3)
                                                           for x in boot_mean_ci(ex, rng)]
        out[f'net_{name}'] = block
    return out


def surge(a, prices, p, period, rng):
    if a.empty:
        return {'assessments': 0}
    rows = []
    hour_mean = p.groupby('hour')['r24'].mean()
    for coin, g in a.groupby('coin_id'):
        ets, rets = forward(prices, coin, g['ts'].to_numpy())
        h = pd.DatetimeIndex(pd.to_datetime(ets, utc=True)).floor('h').as_unit('ns').asi8
        bench = hour_mean.reindex(h).to_numpy()
        rows.append(pd.DataFrame({'ts': g['ts'].to_numpy(), 'surge': g['surge_score'].to_numpy(),
                                  'r24': rets[24], 'x24': rets[24] - bench}))
    d = pd.concat(rows, ignore_index=True)
    d = d[period_mask(d['ts'].to_numpy(), 24, period) & d['x24'].notna() & d['surge'].notna()]
    if d.empty:
        return {'assessments': 0}
    d['day'] = pd.to_datetime(d['ts'], utc=True).dt.floor('D')
    out = dict(assessments=int(len(d)), days=int(d['day'].nunique()),
               spearman_surge_vs_excess=round(float(d['surge'].rank().corr(d['x24'].rank())), 4))
    for name, g in (('surge_ge80', d[d['surge'] >= 80]), ('surge_lt80', d[d['surge'] < 80])):
        if g.empty:
            out[name] = {'n': 0}
            continue
        dly = g.groupby('day')['x24'].mean()
        out[name] = dict(n=int(len(g)), days=int(g['day'].nunique()),
                         mean_net_24h_pct=round(100 * float(g['r24'].mean() - COSTS[BASE]), 3),
                         mean_excess_24h_pct=round(100 * float(g['x24'].mean()), 3),
                         excess_ci95_pct=[None if x is None else round(100 * x, 3) for x in boot_mean_ci(dly, rng)])
    return out


def verdict(r):
    test, train = r['periods']['test'], r['periods']['train']
    try:
        net = test['daily_books'][f'net_{BASE}']
        lo = net['top_quintile']['excess_vs_equal_weight_ci95_pct'][0]
        a = lo is not None and lo > 0
        b = net['btc_buy_hold'] is not None and net['top_quintile']['cum_net_pct'] > net['btc_buy_hold']['cum_net_pct']
        ic_tr, ic_te = train['ic'][24]['ic'], test['ic'][24]['ic']
        c = ic_tr is not None and ic_te is not None and np.sign(ic_tr) == np.sign(ic_te) and ic_te != 0
    except (KeyError, TypeError):
        return dict(result='INSUFFICIENT_DATA')
    return dict(result='PASS' if (a and b and c) else 'FAIL', a_excess_ci_above_zero=bool(a),
                b_beats_btc=bool(b), c_ic_sign_stable=bool(c))


def run(db, plan):
    digest = check_plan(plan) if plan else None
    rng = np.random.default_rng(SEED)
    m, ce, a = load(db)
    prices = price_index(m)
    p = build_panel(prices, ce)
    r = dict(plan=str(plan) if plan else None, plan_sha256=digest, cutoff=str(CUTOFF), train_end=str(TRAIN_END),
             inputs=dict(market_rows=int(len(m)), scored_evaluations=int(len(ce)), ai_assessments=int(len(a)),
                         panel_rows=int(len(p)), panel_coins=int(p['coin_id'].nunique()),
                         first_hour=str(pd.Timestamp(p['hour'].min(), tz='UTC')),
                         last_hour=str(pd.Timestamp(p['hour'].max(), tz='UTC')),
                         decisions=ce['decision'].value_counts().to_dict(),
                         score_quantiles=[round(float(x), 1) for x in ce['pre_score'].quantile([.1, .25, .5, .75, .9])]),
             periods={})
    for period in ('train', 'test', 'all'):
        r['periods'][period] = dict(
            ic={h: ic_stats(p, h, period) for h in HORIZONS},
            quintiles_24h=quintiles(p, period),
            daily_books=daily_books(p, prices, period, rng),
            ai_surge=surge(a, prices, p, period, rng))
    r['verdict'] = verdict(r)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('db')
    ap.add_argument('out')
    ap.add_argument('--plan', default=str(Path(__file__).resolve().parents[2] / 'docs/prereg/scanner-scores-plan.json'))
    a = ap.parse_args(argv)
    r = run(a.db, a.plan)
    Path(a.out).write_text(json.dumps(r, indent=1, default=str))
    print(json.dumps(r['verdict']), json.dumps(r['inputs'], default=str))


if __name__ == '__main__':
    main()
