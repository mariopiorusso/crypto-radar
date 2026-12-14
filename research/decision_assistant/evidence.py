"""Hash-pinned evidence registry and loaders for the DEV-017 decision report.

Every source is pinned by SHA-256. A source that is absent, unreadable, has a different hash or lacks
an expected field is reported as MISSING / HASH_MISMATCH / MALFORMED and contributes no numbers: the
decision logic then abstains. Nothing here is recomputed from raw data; the numbers are the ones the
earlier, reviewed studies already published.
"""
import hashlib
import json
import os
import re

SNAPSHOT_ID = 'CRADAR-SNAPSHOT-002'
SNAPSHOT_CUTOFF = '2026-12-09T16:24:31Z'
SNAPSHOT_MANIFEST_SHA256 = '489fc826632ece657c68997ee7ab9299f757e26ecacc820eb48b2d56689f6918'
SNAPSHOT_ARCHIVE_SHA256 = '6359004fec7f6b81fb13833893c1a7582bf83626ae9ddd276cc431e1a1b52205'
BASELINE_NOV26_CUTOFF = '2026-11-26T19:47:11.507850Z'
BASELINE_NOV26_ARCHIVE_SHA256 = 'afa96325bd9f365a466d62fac8220d6814107e7141be2f14122b6232b5592262'

# id -> (location, relative path, pinned sha256, role)
#   location 'repo' = relative to the repository root; 'snapshot' = relative to the snapshot folder.
SOURCES = {
    'dev021_results': ('repo', 'docs/dev-021-test-results.json',
                       '2c1598a8a9ead399107ad950a31f872ec31ed2c85fffc954cfcff76b85e11f6b',
                       'pre-registered test results (PR-DEV020-v1, run once)'),
    'dev020_plan': ('repo', 'docs/prereg/dev-020-plan.json',
                    '0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb',
                    'pre-registration for DEV-021'),
    'scanner_scores_plan': ('repo', 'docs/prereg/scanner-scores-plan.json',
                            'cad41fa863986824cbeb30de62bc1f834ca2d5bbcd38cd8ed658fe2cfa49799a',
                            'pre-registration for the scanner scores study'),
    'scanner_scores_results': ('snapshot', 'work/scanner_scores.json',
                               '9ef63c5fe536c57376feb3b0668082138c9dc916654806d172fdb546a10dfa4c',
                               'pre-registered scanner scores study results (snapshot 002)'),
    'snap002_alert_study': ('repo', 'research/cradar_snapshot_002/results.json',
                            'd1b5b69fbdcfd68631dcb624052b1903a3583cfbc0135304e1cd07efc13e516b',
                            'exploratory alert simulation on snapshot 002 (not pre-registered)'),
    'snap002_manifest': ('snapshot', 'manifest.json', SNAPSHOT_MANIFEST_SHA256,
                         'snapshot 002 volume manifest'),
    'dev015_decision': ('repo', 'docs/dev-015-forward-check.md', None, 'forward-check gate decision'),
    'dev016_decision': ('repo', 'docs/dev-016-paper-trading-check.md', None, 'paper-trading gate decision'),
    'pr20_candidate_shadow': ('repo', 'docs/candidate-shadow-report.md', None,
                              'PR #20 candidate shadow (26 Nov baseline), context only'),
    'pr21_coinbase': ('repo', 'docs/coinbase-offline-research.md', None,
                      'PR #21 offline Coinbase research, context only'),
}

COST_KEYS = ('low_0.2pct', 'base_0.5pct', 'stressed_1.0pct')
COST_PCT = {'low_0.2pct': 0.2, 'base_0.5pct': 0.5, 'stressed_1.0pct': 1.0}


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(chunk), b''):
            h.update(block)
    return h.hexdigest()


def check_source(source_id, repo_root, snapshot_dir, sources=SOURCES):
    """Return a provenance record: status OK / MISSING / HASH_MISMATCH / NO_SNAPSHOT_DIR."""
    location, rel, pinned, role = sources[source_id]
    rec = {'id': source_id, 'location': location, 'path': rel, 'role': role,
           'pinned_sha256': pinned, 'sha256': None, 'status': None}
    base = repo_root if location == 'repo' else snapshot_dir
    if not base:
        rec['status'] = 'NO_SNAPSHOT_DIR'
        return rec
    path = os.path.join(base, rel)
    if not os.path.isfile(path):
        rec['status'] = 'MISSING'
        return rec
    rec['sha256'] = sha256_file(path)
    rec['status'] = 'OK' if pinned is None or rec['sha256'] == pinned else 'HASH_MISMATCH'
    rec['_abs'] = path
    return rec


def _load_json(rec):
    if rec['status'] != 'OK':
        return None
    try:
        with open(rec['_abs'], encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        rec['status'] = 'MALFORMED'
        return None


def gate_status(rec):
    """Read a gate decision from a markdown title such as '# DEV-015: ...: NOT APPLICABLE'."""
    if rec['status'] != 'OK':
        return 'MISSING'
    try:
        with open(rec['_abs'], encoding='utf-8') as f:
            title = f.readline().strip()
    except OSError:
        return 'MISSING'
    m = re.match(r'^#\s+.*:\s*([A-Z][A-Z ]+?)(?:\s*\(.*\))?$', title)
    return m.group(1).strip() if m else 'UNPARSEABLE'


def _missing_candidate(cid, label, evidence_class, source, status):
    return {'id': cid, 'label': label, 'evidence_class': evidence_class, 'source': source,
            'verdict': status, 'data_status': status}


def dev021_candidates(rec):
    """Strategy candidates from the DEV-021 pre-registered test (H1..H5)."""
    data = _load_json(rec)
    if data is None:
        return [_missing_candidate('DEV021:*', 'DEV-021 hypotheses', 'preregistered_test',
                                   rec['id'], rec['status'])]
    out = []
    try:
        for hid, res in sorted(data['results'].items()):
            c = {'id': f'DEV021:{hid}', 'label': hid, 'evidence_class': 'preregistered_test',
                 'source': rec['id'], 'verdict': res['verdict'], 'data_status': 'OK',
                 'plan_id': data['plan_id'], 'period': 'test, ' + data['bench_call']['split']['train_end']
                 + ' + embargo to cutoff ' + data['bench_call']['cutoff']}
            if 'reason' in res:
                c['verdict_reason'] = res['reason']
            b = res.get('bench') or {}
            if b:
                pf = b['portfolio']
                c.update({
                    'trades': b['trades'], 'distinct_days': b['distinct_days'],
                    'net_per_trade_pct': {k: b['net_per_trade_pct'][k] for k in COST_KEYS},
                    'net_per_trade_base_ci95': b['net_per_trade_base_ci95'],
                    'edge_vs_control_pct': b['edge_vs_random_pct'],
                    'edge_vs_control_ci95': b['edge_vs_random_ci95'],
                    'hit_plus5_pct': b['hit_plus5_pct'], 'control_hit_plus5_pct': b['control_hit_plus5_pct'],
                    'win_rate_base_pct': b['win_rate_base_pct'],
                    'downside': {'max_drawdown_pct': pf['strategy']['max_drawdown_pct'],
                                 'net_return_pct': pf['strategy']['net_return_pct'],
                                 'benchmark_btc_net_return_pct': pf['buy_and_hold']['net_return_pct'],
                                 'benchmark_btc_max_drawdown_pct': pf['buy_and_hold']['max_drawdown_pct'],
                                 'cash_net_return_pct': pf['cash']['net_return_pct']},
                    'holm_significant': res['holm']['significant'],
                })
            out.append(c)
    except (KeyError, TypeError):
        rec['status'] = 'MALFORMED'
        return [_missing_candidate('DEV021:*', 'DEV-021 hypotheses', 'preregistered_test',
                                   rec['id'], 'MALFORMED')]
    return out


def scanner_score_candidates(rec):
    """Candidates from the pre-registered scanner scores study (test period, 0.5% base cost)."""
    data = _load_json(rec)
    books = ('top_quintile', 'candidates_ge45', 'ex_bottom_quintile')
    if data is None:
        return [_missing_candidate(f'SCORES:{b}', f'pre_score {b} daily book', 'preregistered_test',
                                   rec['id'], rec['status']) for b in books]
    out = []
    try:
        verdict = data['verdict']['result']
        test = data['periods']['test']['daily_books']
        for b in books:
            per_cost = {k: test[f'net_{k}'][b] for k in ('low_0.2pct', 'base_0.5pct')}
            base = per_cost['base_0.5pct']
            out.append({
                'id': f'SCORES:{b}', 'label': f'pre_score {b} daily book', 'evidence_class': 'preregistered_test',
                'source': rec['id'], 'verdict': verdict, 'data_status': 'OK',
                'period': f"test {test['first_day']} to {test['last_day']}", 'distinct_days': test['days'],
                # daily-book returns are per day, not per trade; the stressed 1.0% scenario was not run
                'net_per_day_pct': {k: v['mean_daily_pct'] for k, v in per_cost.items()},
                'edge_vs_control_pct': base['excess_vs_equal_weight_mean_daily_pct'],
                'edge_vs_control_ci95': base['excess_vs_equal_weight_ci95_pct'],
                'downside': {'max_drawdown_pct': base['max_drawdown_pct'],
                             'net_return_pct': base['cum_net_pct'],
                             'benchmark_btc_net_return_pct': test['net_base_0.5pct']['btc_buy_hold']['cum_net_pct'],
                             'cash_net_return_pct': test['net_base_0.5pct']['cash']['cum_net_pct']},
            })
    except (KeyError, TypeError):
        rec['status'] = 'MALFORMED'
        return [_missing_candidate(f'SCORES:{b}', f'pre_score {b} daily book', 'preregistered_test',
                                   rec['id'], 'MALFORMED') for b in books]
    return out


def alert_study_candidates(rec):
    """Exploratory (not pre-registered) alert rules from the snapshot-002 simulation."""
    data = _load_json(rec)
    if data is None:
        return [_missing_candidate('SNAP002:*', 'snapshot-002 alert rules', 'exploratory_simulation',
                                   rec['id'], rec['status'])]
    out = []
    try:
        if data['snapshot'] != SNAPSHOT_ID or not data['cutoff'].startswith(SNAPSHOT_CUTOFF[:19]):
            rec['status'] = 'MALFORMED'
            raise KeyError('snapshot id or cutoff')
        for sid, s in data['signals'].items():
            out.append({
                'id': f'SNAP002:{sid}', 'label': f'{sid} alert, TP/SL 24 h', 'evidence_class': 'exploratory_simulation',
                'source': rec['id'], 'verdict': 'NOT_PREREGISTERED', 'data_status': 'OK',
                'period': 'Sep 2026 to 8 Dec 2026', 'trades': s['alerts'], 'distinct_days': s['days'],
                'net_per_trade_pct': {k: s['tpsl_net_by_cost'][k] for k in COST_KEYS},
                'edge_vs_control_pct': s['edge_vs_random_tpsl_pct'],
                'edge_vs_control_ci95': s['edge_vs_random_tpsl_ci95'],
                'hit_plus5_pct': s['hit5_from_entry_pct'], 'control_hit_plus5_pct': s['control_hit5_same_hour_pct'],
                'down5_pct': s['down5_from_entry_pct'], 'control_down5_pct': s['control_down5_same_hour_pct'],
                'early_alerts_only_net_pct': s['early_alerts_only_tpsl_net_pct'],
                'downside': {'worst_24h_drawdown_pct': s['worst_24h_drawdown_pct'],
                             'down5_within_24h_pct': s['down5_from_entry_pct']},
            })
    except (KeyError, TypeError):
        rec['status'] = 'MALFORMED'
        return [_missing_candidate('SNAP002:*', 'snapshot-002 alert rules', 'exploratory_simulation',
                                   rec['id'], 'MALFORMED')]
    return out


def verify_snapshot_volumes(snapshot_dir, manifest_rec):
    """Re-hash the snapshot volumes listed in the pinned manifest (read-only)."""
    data = _load_json(manifest_rec)
    if data is None:
        return {'status': manifest_rec['status'], 'volumes': []}
    vols = []
    for v in data.get('volumes', []):
        p = os.path.join(snapshot_dir, v['filename'])
        got = sha256_file(p) if os.path.isfile(p) else None
        vols.append({'filename': v['filename'], 'expected_sha256': v['sha256'], 'sha256': got,
                     'ok': got == v['sha256']})
    ok = bool(vols) and all(v['ok'] for v in vols) and data.get('source_sha256') == SNAPSHOT_ARCHIVE_SHA256
    return {'status': 'OK' if ok else 'FAILED', 'source_sha256': data.get('source_sha256'), 'volumes': vols}
