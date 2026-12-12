"""DEV-021: audit the single test-period run and apply the owner scope of 2026-12-12 (H1, H2, H4; H3/H5 DEFERRED).

    python -m research.derivatives_test.audit                       # prints the audit, exit 1 on any mismatch
    python -m research.derivatives_test.audit --out data/dev021/audit.json

It does NOT run the test period again and loads no market data. It only re-derives, from the committed
results file (docs/dev-021-test-results.json, written once by `run test`):
  - the plan SHA-256 (file on disk and the hash recorded by the run),
  - the regime precondition from the recorded BTC monthly returns,
  - every criterion's holds/fails from its recorded values, the Holm step-down from the recorded p-values,
  - each verdict from the criteria,
  - the data budget (bytes downloaded <= 2 GB; no aggTrades downloaded) from docs/dev-021-data-manifest.json.

Owner scope 2026-12-12: H3 and H5 are reported as DEFERRED (owner decision; aggTrades not approved). In the plan's
vocabulary this is the NOT_TESTED case (required data not approved), so they enter Holm with p = 1 (m = 5); the
run recorded exactly that, so the scope changes no H1/H2/H4 number.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-020-plan.json'
PLAN_SHA256 = '0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb'
RESULTS = ROOT / 'docs' / 'dev-021-test-results.json'
MANIFEST = ROOT / 'docs' / 'dev-021-data-manifest.json'
IN_SCOPE = ['H1_funding_neg_extreme', 'H2_oi_price_up', 'H4_top3_72h_gainer']
DEFERRED = ['H3_large_taker_buy', 'H5_flow_and_position']
H4 = 'H4_top3_72h_gainer'
ALPHA = 0.025
CAP_BYTES = 2 * 10 ** 9


def holm(pvals, alpha=ALPHA):
    m = len(pvals)
    out, going = {}, True
    for k, h in enumerate(sorted(pvals, key=lambda h: (pvals[h], h)), start=1):
        thr = alpha / (m - k + 1)
        going = going and pvals[h] <= thr
        out[h] = dict(p=pvals[h], rank=k, threshold=thr, significant=going)
    return out


def regime_ok(btc, last_month):
    vals = [v for m, v in btc.items() if '2025-08' <= m <= last_month and v is not None]
    return any(v >= 0.05 for v in vals) and any(v <= -0.05 for v in vals)


def criteria(res, sign, holm_row):
    """holds/applies per criterion, recomputed from the recorded values only."""
    c = res['criteria']
    lo, hi = c['C2']['raw_ci']
    e = c['C2']['raw_edge']
    c6 = c['C6']
    out = {
        'C1': dict(applies=sign > 0, holds=c['C1']['raw'] > 0),
        'C2': dict(applies=True, holds=(e > 0 and lo > 0) if sign > 0 else (e < 0 and hi < 0)),
        'C3': dict(applies=True, holds=c['C3']['trades'] >= 300 and c['C3']['distinct_days'] >= 60),
        'C4': dict(applies=True, holds=holm_row['significant']),
        'C5': dict(applies=True, holds=all(x is not None and (x > 0 if sign > 0 else x < 0)
                                           for x in c['C5']['half_edges'])),
        'C6': dict(applies=sign > 0,
                   holds=(c6['strategy_sharpe'] > c6['btc_hold_sharpe']
                          and abs(c6['strategy_max_dd_pct']) <= abs(c6['btc_hold_max_dd_pct']))),
    }
    return out


def audit(results, manifest, plan_bytes):
    problems = []
    digest = hashlib.sha256(plan_bytes).hexdigest()
    if digest != PLAN_SHA256:
        problems.append(f'plan file SHA-256 {digest} != {PLAN_SHA256}')
    for where in (results['plan_sha256'], results['preregistration']['sha256']):
        if where != PLAN_SHA256:
            problems.append(f'run recorded plan SHA-256 {where}')
    call = results['bench_call']
    expect = dict(cutoff='2026-12-01T00:00:00Z', period='test', reps=2000, seed=7, benchmark_asset='bitcoin',
                  split=dict(train_end='2025-07-01T00:00:00Z', embargo_hours=168.0),
                  h4_window=['2025-07-08T00:00:00Z', '2026-09-15T00:00:00Z'])
    for k, v in expect.items():
        if call.get(k) != v:
            problems.append(f'bench_call.{k} = {call.get(k)!r}, plan says {v!r}')

    btc = results['regime']['btc_monthly_returns']
    reg_all, reg_h4 = regime_ok(btc, '2026-11'), regime_ok(btc, '2026-08')
    if (reg_all, reg_h4) != (results['regime']['all_ok'], results['regime']['h4_ok']):
        problems.append('regime precondition differs from the recorded one')

    res = results['results']
    pvals = {h: (1.0 if h in DEFERRED else res[h]['holm']['p']) for h in IN_SCOPE + DEFERRED}
    hl = holm(pvals)
    out = {}
    for h in IN_SCOPE:
        sign = -1 if h == H4 else 1
        if any(abs(hl[h][k] - res[h]['holm'][k]) > 1e-15 for k in ('p', 'threshold')) or \
                hl[h]['significant'] != res[h]['holm']['significant']:
            problems.append(f'{h}: Holm differs from the recorded one')
        crit = criteria(res[h], sign, hl[h])
        for k, v in crit.items():
            if v['holds'] != res[h]['criteria'][k]['holds'] or v['applies'] != res[h]['criteria'][k]['applies']:
                problems.append(f'{h} {k}: recomputed {v}, recorded {res[h]["criteria"][k]}')
        ok = reg_h4 if h == H4 else reg_all
        passed = all(v['holds'] for v in crit.values() if v['applies'])
        verdict = 'INCONCLUSIVE_REGIME' if not ok else ('PASS' if passed else 'FAIL')
        if verdict != res[h]['verdict']:
            problems.append(f'{h}: recomputed verdict {verdict}, recorded {res[h]["verdict"]}')
        out[h] = dict(verdict=verdict, criteria=crit, holm=hl[h])
    for h in DEFERRED:
        if res[h]['verdict'] != 'NOT_TESTED' or res[h]['holm']['p'] != 1.0:
            problems.append(f'{h}: expected NOT_TESTED with p = 1 in the run')
        out[h] = dict(verdict='DEFERRED', plan_equivalent='NOT_TESTED (required data not approved)',
                      reason='Owner decision 2026-12-12: aggTrades (H3/H5) not approved; revisit only if H1/H2/H4 '
                             'show an edge after costs.', holm=hl[h])

    total = manifest['total_downloaded_bytes']
    if total > CAP_BYTES:
        problems.append(f'downloaded {total} bytes > 2 GB cap')
    if any('aggtrades' in d.lower() for d in manifest['datasets']):
        problems.append('an aggTrades dataset was downloaded')
    data = dict(downloaded_bytes=total, cap_bytes=CAP_BYTES, within_cap=total <= CAP_BYTES,
                datasets=sorted(manifest['datasets']), aggtrades_downloaded=False)
    return dict(plan_sha256=digest, regime=dict(all_ok=reg_all, h4_ok=reg_h4), data=data, verdicts=out,
                problems=problems, ok=not problems)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=None)
    a = ap.parse_args(argv)
    rep = audit(json.loads(RESULTS.read_text(encoding='utf-8')), json.loads(MANIFEST.read_text(encoding='utf-8')),
                PLAN.read_bytes())
    text = json.dumps(rep, indent=1)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0 if rep['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
