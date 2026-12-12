"""DEV-021: run the frozen DEV-020 plan (PR-DEV020-v1) on the DEV-013 validation bench.

    python -m research.derivatives_test.run dev     # development period only (bench 'train'); reads no row >= 2025-07-01
    python -m research.derivatives_test.run test    # test period, ONCE: refuses if data/dev021/TEST_RUN.lock exists

Nothing here changes a plan parameter: thresholds come from research.derivatives_prereg.dev_checks (tests check
they equal the plan JSON) and periods, split and bench call from the plan JSON itself, read after its SHA-256 is
verified. H3 and H5 are NOT_TESTED: their aggTrades data (measured by fetch --size-aggtrades) exceed the 50 GB
download cap, which is the plan's "required data not approved or not obtainable" case; they enter Holm with p = 1.
"""
import argparse
import csv
import hashlib
import json
import random
import statistics as st
import sys
import time
from pathlib import Path

from research.derivatives_prereg import dev_checks as dc
from research.validation_bench import bench as vb

from . import features as fx

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-020-plan.json'
PLAN_SHA256 = '0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb'
DL = Path('data/dev021/dl')
OUTDIR = Path('data/dev021')
LOCK = OUTDIR / 'TEST_RUN.lock'
HYPS = ['H1_funding_neg_extreme', 'H2_oi_price_up', 'H3_large_taker_buy', 'H4_top3_72h_gainer',
        'H5_flow_and_position']
TESTED = ['H1_funding_neg_extreme', 'H2_oi_price_up', 'H4_top3_72h_gainer']
NOT_TESTED = {'H3_large_taker_buy': 'aggTrades for the H3 windows exceed the 50 GB DEV-021 download cap '
                                    '(not approved / not obtainable within the cap)',
              'H5_flow_and_position': 'needs the H3 condition (aggTrades), see H3'}
H4 = 'H4_top3_72h_gainer'
BASE = 'base_0.5pct'
ALPHA = 0.025
N_SLOTS = int((fx.ts('2026-12-02T00:00:00Z') - fx.T0) // fx.STEP)


def verify_plan():
    digest = hashlib.sha256(PLAN.read_bytes()).hexdigest()
    if digest != PLAN_SHA256:
        raise SystemExit(f'plan SHA-256 mismatch: {digest} != {PLAN_SHA256}')
    return json.loads(PLAN.read_text(encoding='utf-8')), digest


# ---------------------------------------------------------------- statistics (identical procedure to the bench)

def boot_replicates(rows, fn, reps=2000, seed=7):
    """The replicate values vb.day_bootstrap sorts and cuts for its CI (same RNG, same day order)."""
    days = {}
    for r in rows:
        days.setdefault(r['day'], []).append(r)
    keys = sorted(days)
    rnd = random.Random(seed)
    return [fn([x for k in (rnd.choice(keys) for _ in keys) for x in days[k]]) for _ in range(reps)]


def edge(rows):
    return st.mean(r['tpsl'] - r['ctrl_tpsl'] for r in rows)


def one_sided_p(rows, sign, reps=2000, seed=7):
    """Plan: p = (1 + #{replicate mean edge <= 0}) / (reps + 1) for '+'; '>= 0' for '-' (H4)."""
    if not rows:
        return 1.0, None
    vals = boot_replicates(rows, edge, reps, seed)
    bad = sum(v <= 0 for v in vals) if sign > 0 else sum(v >= 0 for v in vals)
    s = sorted(vals)
    return (1 + bad) / (reps + 1), (s[int(0.025 * reps)], s[int(0.975 * reps) - 1])


def holm(pvals, alpha=ALPHA):
    """Holm step-down: sort ascending, reject p_(k) while p_(k) <= alpha / (m - k + 1); stop at first failure."""
    m = len(pvals)
    order = sorted(pvals, key=lambda h: (pvals[h], h))
    out, going = {}, True
    for k, h in enumerate(order, start=1):
        thr = alpha / (m - k + 1)
        going = going and pvals[h] <= thr
        out[h] = dict(p=pvals[h], rank=k, threshold=thr, significant=going)
    return out


# ---------------------------------------------------------------- data

def load_all(universe, max_ts=float('inf')):
    kp = fx.verified_paths(DL, 'um_klines_5m')
    for s, ps in fx.verified_paths(DL, 'um_klines_5m_daily').items():
        kp.setdefault(s, []).extend(ps)
    fp, mp = fx.verified_paths(DL, 'um_fundingRate'), fx.verified_paths(DL, 'um_metrics')
    kl, fund, mets, files = {}, {}, {}, dict(klines=0, funding=0, metrics=0)
    for u in universe:
        s, c = u['symbol'], u['coin_id']
        kl[c] = fx.load_klines(kp.get(s, []), N_SLOTS, max_ts)
        fund[c] = fx.load_funding(fp.get(s, []), max_ts)
        mets[c] = fx.load_metrics(mp.get(s, []), max_ts)
        files['klines'] += len(kp.get(s, []))
        files['funding'] += len(fp.get(s, []))
        files['metrics'] += len(mp.get(s, []))
    return kl, fund, mets, files


def coverage(universe, kl, fund, mets):
    out = {}
    for u in universe:
        c = u['coin_id']
        out[c] = dict(symbol=u['symbol'],
                      first_kline=vb.iso(kl[c].first_open) if kl[c].first_open else None,
                      funding_settlements=len(fund[c].rows), metrics_hour_rows=len(mets[c]))
    return out


def events_to_signals(evs):
    return [vb.SignalEvent(h, c, float(t), 1, 1.0) for h, lst in evs.items() for t, c in lst]


def prices_for(kl, start, end):
    return vb.PriceSource({c: k.series(start, end) for c, k in kl.items()})


def write_rows(path, rows):
    keys = ['signal', 'asset', 'alert_ts', 'entry_ts', 'entry_px', 'tpsl', 'hold', 'exit', 'ctrl_tpsl', 'ctrl_hold',
            'day']
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(keys)
        for r in rows:
            w.writerow([r[k] for k in keys])


def brief(rep):
    keys = ('trades', 'distinct_days', 'assets', 'dropped', 'net_per_trade_pct', 'net_per_trade_base_ci95',
            'edge_vs_random_pct', 'edge_vs_random_ci95', 'hit_plus5_pct', 'control_hit_plus5_pct', 'exits',
            'win_rate_base_pct')
    out = {k: rep.get(k) for k in keys}
    p = rep.get('portfolio')
    if p:
        out['portfolio'] = dict(first_day=p['first_day'], last_day=p['last_day'], strategy=p['strategy'][BASE],
                                buy_and_hold=p['buy_and_hold'][BASE], cash=p['cash'],
                                strategy_minus_hold_daily_mean_ci95=p['strategy_minus_hold_daily_mean_ci95'])
    return out


# ---------------------------------------------------------------- development period

def run_dev(a):
    plan, digest = verify_plan()
    universe = dc.load_universe()
    split = vb.FrozenSplit.from_dict(plan['split'])
    dev = plan['periods']['development']
    start, end = fx.ts(dev['signals_from']), fx.ts(dev['signals_before'])
    t0 = time.time()
    kl, fund, mets, files = load_all(universe, max_ts=end)
    cov = coverage(universe, kl, fund, mets)
    evs, diag = fx.build_events(universe, kl, fund, mets, start, end)
    prices = prices_for(kl, fx.ts('2023-12-01T00:00:00Z'), end)
    report, rows = vb.run_bench(events_to_signals(evs), prices, cutoff=end, split=split, period='train',
                                benchmark_asset='bitcoin', reps=2000, seed=7)
    out = dict(task='DEV-021', phase='development (bench train)', plan_id=plan['id'], plan_sha256=digest,
               window=[dev['signals_from'], dev['signals_before']], max_row_ts_loaded=vb.iso(end),
               files_loaded=files, feature_diagnostics=diag,
               coins_with_funding=sum(v['funding_settlements'] > 0 for v in cov.values()),
               coins_with_metrics=sum(v['metrics_hour_rows'] > 0 for v in cov.values()),
               coins_with_klines=sum(v['first_kline'] is not None for v in cov.values()),
               coverage=cov,
               events={h: dict(events=len(v), distinct_days=len({int(t // fx.DAY) for t, _ in v}),
                               coins=len({c for _, c in v})) for h, v in evs.items()},
               not_tested=NOT_TESTED, signals={h: brief(r) for h, r in report['signals'].items()},
               note='Development results are diagnostics only; they changed no plan parameter.',
               runtime_s=round(time.time() - t0, 1))
    OUTDIR.mkdir(parents=True, exist_ok=True)
    (OUTDIR / 'dev_report_full.json').write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    write_rows(OUTDIR / 'dev_trades.csv', rows)
    Path(a.out).write_text(json.dumps(out, indent=1, default=str) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=1, default=str))
    return 0


# ---------------------------------------------------------------- test period (once)

def criteria(h, rep, rows, halves, p_holm, sign):
    """Evaluate the plan criteria. Means and CI bounds are taken unrounded from the trade rows (the bench's
    rounded values are reported alongside)."""
    n, days = rep.get('trades', 0), rep.get('distinct_days', 0)
    raw_edge = edge(rows) if rows else None
    raw_net = st.mean(r['tpsl'] - 0.005 for r in rows) if rows else None
    lo, hi = p_holm['ci'] if p_holm.get('ci') else (None, None)
    port = rep.get('portfolio') or {}
    s = (port.get('strategy') or {}).get(BASE) or {}
    b = (port.get('buy_and_hold') or {}).get(BASE) or {}
    half_edges = [edge(x) if x else None for x in halves]
    c = {}
    c['C1'] = dict(value_pct=rep.get('net_per_trade_pct', {}).get(BASE), raw=raw_net,
                   holds=raw_net is not None and raw_net > 0, applies=sign > 0)
    if sign > 0:
        c['C2'] = dict(edge_pct=rep.get('edge_vs_random_pct'), ci95_pct=rep.get('edge_vs_random_ci95'),
                       raw_edge=raw_edge, raw_ci=[lo, hi],
                       holds=raw_edge is not None and raw_edge > 0 and lo is not None and lo > 0, applies=True)
    else:
        c['C2'] = dict(edge_pct=rep.get('edge_vs_random_pct'), ci95_pct=rep.get('edge_vs_random_ci95'),
                       raw_edge=raw_edge, raw_ci=[lo, hi],
                       holds=raw_edge is not None and raw_edge < 0 and hi is not None and hi < 0, applies=True)
    c['C3'] = dict(trades=n, distinct_days=days, holds=n >= 300 and days >= 60, applies=True)
    c['C4'] = dict(p=p_holm['p'], holm_rank=p_holm['rank'], holm_threshold=p_holm['threshold'],
                   holds=p_holm['significant'], applies=True)
    c['C5'] = dict(half_edges=half_edges,
                   holds=all(e is not None and (e > 0 if sign > 0 else e < 0) for e in half_edges), applies=True)
    ss, bs = s.get('sharpe'), b.get('sharpe')
    sd, bd = s.get('max_drawdown_pct'), b.get('max_drawdown_pct')
    c6 = ss is not None and bs is not None and ss > bs and sd is not None and bd is not None and abs(sd) <= abs(bd)
    c['C6'] = dict(strategy_sharpe=ss, btc_hold_sharpe=bs, strategy_max_dd_pct=sd, btc_hold_max_dd_pct=bd,
                   strategy_net_return_pct=s.get('net_return_pct'), btc_hold_net_return_pct=b.get('net_return_pct'),
                   cash=(port.get('cash') or {}), holds=c6, applies=sign > 0)
    return c


def run_test(a):
    if LOCK.exists():
        raise SystemExit(f'REFUSED: the test period was already run ({LOCK} exists); the plan forbids a rerun')
    plan, digest = verify_plan()
    universe = dc.load_universe()
    split = vb.FrozenSplit.from_dict(plan['split'])
    per = plan['periods']
    test = per['test']
    start, end, cutoff = fx.ts(test['signals_from']), fx.ts(test['signals_before']), fx.ts(test['bench_cutoff'])
    h4w = per['H4_test_window']
    h4_end = fx.ts(h4w['signals_before'])
    OUTDIR.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(json.dumps(dict(started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                    plan_sha256=digest)), encoding='utf-8')
    t0 = time.time()
    kl, fund, mets, files = load_all(universe)

    # regime precondition (plan periods.regime_precondition)
    months = [f'{y}-{m:02d}' for y in (2025, 2026) for m in range(1, 13)]
    btc = fx.btc_monthly_returns(kl['bitcoin'], [m for m in months if '2025-08' <= m <= '2026-11'])
    def regime_ok(ms):
        vals = [btc[m] for m in ms if btc[m] is not None]
        return any(v >= 0.05 for v in vals) and any(v <= -0.05 for v in vals)
    regime = dict(btc_monthly_returns=btc,
                  all_ok=regime_ok([m for m in btc if m <= '2026-11']),
                  h4_ok=regime_ok([m for m in btc if m <= '2026-08']))

    evs, diag = fx.build_events(universe, kl, fund, mets, start, end, h4_end=h4_end)
    prices = prices_for(kl, split.train_end, cutoff)
    kw = dict(cutoff=cutoff, split=split, period='test', prereg_path=str(PLAN), prereg_sha256=PLAN_SHA256,
              benchmark_asset='bitcoin', reps=2000, seed=7)
    sigs = events_to_signals(evs)
    report, rows = vb.run_bench(sigs, prices, **kw)

    def in_half(e, lo, hi):
        return fx.ts(lo) <= e.ts < fx.ts(hi)
    half_rows = {}
    for name in ('first', 'second'):
        lo, hi = per['test_halves'][name]
        hlo, hhi = h4w['halves'][name]
        sub = [e for e in sigs if (in_half(e, hlo, hhi) if e.signal == H4 else in_half(e, lo, hi))]
        _, r = vb.run_bench(sub, prices, **kw)
        half_rows[name] = r

    pvals, cis = {}, {}
    for h in HYPS:
        if h in NOT_TESTED:
            pvals[h] = 1.0
            continue
        rs = [r for r in rows if r['signal'] == h]
        pvals[h], cis[h] = one_sided_p(rs, -1 if h == H4 else 1)
    hl = holm(pvals)
    results = {}
    for h in HYPS:
        if h in NOT_TESTED:
            results[h] = dict(verdict='NOT_TESTED', reason=NOT_TESTED[h], holm=hl[h])
            continue
        rep = report['signals'].get(h, dict(trades=0))
        rs = [r for r in rows if r['signal'] == h]
        halves = [[r for r in half_rows[n] if r['signal'] == h] for n in ('first', 'second')]
        sign = -1 if h == H4 else 1
        crit = criteria(h, rep, rs, halves, dict(hl[h], ci=cis.get(h)), sign)
        ok_regime = regime['h4_ok'] if h == H4 else regime['all_ok']
        passed = all(v['holds'] for v in crit.values() if v['applies'])
        verdict = 'INCONCLUSIVE_REGIME' if not ok_regime else ('PASS' if passed else 'FAIL')
        results[h] = dict(verdict=verdict, criteria=crit, holm=hl[h],
                          half_trades=[len(x) for x in halves], bench=brief(rep))
    out = dict(task='DEV-021', phase='test (run once)', plan_id=plan['id'], plan_sha256=digest,
               bench_call=dict(cutoff=vb.iso(cutoff), split=split.to_dict(), period='test', reps=2000, seed=7,
                               benchmark_asset='bitcoin', h4_window=[h4w['signals_from'], h4w['signals_before']]),
               preregistration=report['preregistration'], files_loaded=files, feature_diagnostics=diag,
               regime=regime,
               events={h: dict(events=len(v), distinct_days=len({int(t // fx.DAY) for t, _ in v}),
                               coins=len({c for _, c in v})) for h, v in evs.items()},
               results=results, runtime_s=round(time.time() - t0, 1))
    (OUTDIR / 'test_report_full.json').write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    write_rows(OUTDIR / 'test_trades.csv', rows)
    Path(a.out).write_text(json.dumps(out, indent=1, default=str) + '\n', encoding='utf-8')
    LOCK.write_text(LOCK.read_text(encoding='utf-8')[:-1] + ', "finished_utc": "%s"}' %
                    time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), encoding='utf-8')
    print(json.dumps({h: r['verdict'] for h, r in results.items()}))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('phase', choices=['dev', 'test'])
    ap.add_argument('--out', default=None)
    a = ap.parse_args(argv)
    if a.out is None:
        a.out = f'docs/dev-021-{a.phase}-results.json'
    return run_dev(a) if a.phase == 'dev' else run_test(a)


if __name__ == '__main__':
    sys.exit(main())
