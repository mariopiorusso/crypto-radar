"""DEV-017 decision assistant: missing evidence, abstention and determinism tests (offline)."""
import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from research.decision_assistant import evidence as ev
from research.decision_assistant.decide import GATES, decide, evaluate_candidate
from research.decision_assistant.report import build, to_markdown

ROOT = Path(__file__).resolve().parents[1]
REPO_FILES = [v[1] for v in ev.SOURCES.values() if v[0] == 'repo']


def passing_candidate(**over):
    c = {'id': 'X:ok', 'label': 'synthetic', 'evidence_class': 'preregistered_test', 'source': 'synthetic',
         'verdict': 'PASS', 'data_status': 'OK', 'distinct_days': 300,
         'net_per_trade_pct': {'low_0.2pct': 1.3, 'base_0.5pct': 1.0, 'stressed_1.0pct': 0.5},
         'edge_vs_control_pct': 0.8, 'edge_vs_control_ci95': [0.2, 1.4]}
    c.update(over)
    return c


def make_repo(tmp, skip=(), mutate=None):
    """Copy the repo evidence files into tmp; optionally skip some or mutate one JSON."""
    for rel in REPO_FILES:
        if rel in skip:
            continue
        dst = Path(tmp, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dst)
    if mutate:
        rel, fn = mutate
        p = Path(tmp, rel)
        data = json.loads(p.read_text(encoding='utf-8'))
        fn(data)
        p.write_text(json.dumps(data), encoding='utf-8')
    return tmp


class DecideRules(unittest.TestCase):
    def test_all_gates_pass_is_only_owner_review_and_no_orders(self):
        out = decide([passing_candidate()], 'PASS', 'PASS')
        self.assertEqual(out['decision'], 'OWNER_REVIEW')
        self.assertEqual(out['eligible'], ['X:ok'])
        self.assertEqual(out['orders'], [])
        self.assertEqual(out['candidates'][0]['confidence'], 'moderate')

    def test_each_single_failure_abstains(self):
        cases = {
            'G1_integrity': (passing_candidate(data_status='HASH_MISMATCH'), 'PASS', 'PASS'),
            'G2_validated': (passing_candidate(evidence_class='exploratory_simulation'), 'PASS', 'PASS'),
            'G3_verdict_pass': (passing_candidate(verdict='FAIL'), 'PASS', 'PASS'),
            'G4_forward_pass': (passing_candidate(), 'NOT APPLICABLE', 'PASS'),
            'G5_paper_pass': (passing_candidate(), 'PASS', 'MISSING'),
            'G6_edge_ci_above_zero': (passing_candidate(edge_vs_control_ci95=[-0.1, 1.0]), 'PASS', 'PASS'),
            'G7_positive_at_stressed_cost': (passing_candidate(net_per_trade_pct={
                'low_0.2pct': 0.6, 'base_0.5pct': 0.3, 'stressed_1.0pct': -0.2}), 'PASS', 'PASS'),
        }
        self.assertEqual(set(cases), set(GATES))
        for gate, (c, fwd, paper) in cases.items():
            with self.subTest(gate=gate):
                r = evaluate_candidate(c, fwd, paper)
                self.assertEqual(r['decision'], 'ABSTAIN')
                self.assertIn(gate, r['failed_gates'])
                out = decide([c], fwd, paper)
                self.assertEqual(out['decision'], 'ABSTAIN')
                self.assertEqual(out['orders'], [])

    def test_missing_fields_abstain_not_default_to_act(self):
        for drop in ('edge_vs_control_ci95', 'net_per_trade_pct', 'verdict', 'data_status', 'evidence_class'):
            with self.subTest(drop=drop):
                c = passing_candidate()
                del c[drop]
                self.assertEqual(decide([c], 'PASS', 'PASS')['decision'], 'ABSTAIN')
        c = passing_candidate(net_per_trade_pct={'base_0.5pct': 1.0})  # stressed cost never evaluated
        self.assertIn('G7_positive_at_stressed_cost', evaluate_candidate(c, 'PASS', 'PASS')['failed_gates'])

    def test_no_candidates_abstains(self):
        out = decide([], 'PASS', 'PASS')
        self.assertEqual(out['decision'], 'ABSTAIN')
        self.assertTrue(out['reasons'][0].startswith('NO_EVIDENCE'))

    def test_missing_evidence_reason_and_confidence_none(self):
        c = {'id': 'X:*', 'evidence_class': 'preregistered_test', 'verdict': 'MISSING', 'data_status': 'MISSING'}
        out = decide([c], 'PASS', 'PASS')
        self.assertEqual(out['decision'], 'ABSTAIN')
        self.assertTrue(any(r.startswith('MISSING_EVIDENCE') for r in out['reasons']))
        self.assertEqual(out['candidates'][0]['confidence'], 'none')

    def test_pass_without_forward_and_paper_is_low_confidence(self):
        r = evaluate_candidate(passing_candidate(), 'NOT APPLICABLE', 'NOT APPLICABLE')
        self.assertEqual((r['decision'], r['confidence']), ('ABSTAIN', 'low'))

    def test_costs_and_calibration(self):
        out = decide([passing_candidate(net_per_trade_pct={'low_0.2pct': -0.58, 'base_0.5pct': -0.88,
                                                           'stressed_1.0pct': -1.38},
                                        early_alerts_only_net_pct=2.05, hit_plus5_pct=19.9,
                                        control_hit_plus5_pct=20.1, down5_pct=24.9, control_down5_pct=23.4)],
                     'PASS', 'PASS')
        row = out['candidates'][0]
        self.assertEqual(row['expected_costs']['implied_gross_pct'], -0.38)
        self.assertIsNone(row['expected_costs']['break_even_round_trip_cost_pct'])
        self.assertEqual(row['calibration']['hindsight_overstatement_pts'], 2.93)
        self.assertEqual(row['calibration']['down5_lift_pts'], 1.5)


class GateParsing(unittest.TestCase):
    def test_titles(self):
        with tempfile.TemporaryDirectory() as tmp:
            for title, want in [('# DEV-015: Forward check: NOT APPLICABLE', 'NOT APPLICABLE'),
                                ('# DEV-016: Paper trading: NOT APPLICABLE (gate not met)', 'NOT APPLICABLE'),
                                ('# DEV-015: Forward check: PASS', 'PASS'),
                                ('# Something else', 'UNPARSEABLE')]:
                Path(tmp, 'g.md').write_text(title + '\n', encoding='utf-8')
                src = {'g': ('repo', 'g.md', None, 'gate')}
                self.assertEqual(ev.gate_status(ev.check_source('g', tmp, None, src)), want)
            self.assertEqual(ev.gate_status(ev.check_source('g', tmp + '/nope', None, src)), 'MISSING')


class RepoEvidence(unittest.TestCase):
    def test_repo_only_abstains_with_missing_snapshot_evidence(self):
        rep = build(str(ROOT), None)
        self.assertEqual(rep['decision'], 'ABSTAIN')
        self.assertEqual(rep['orders'], [])
        self.assertTrue(any(r.startswith('MISSING_EVIDENCE') for r in rep['reasons']))
        st = {p['id']: p['status'] for p in rep['provenance']}
        self.assertEqual(st['scanner_scores_results'], 'NO_SNAPSHOT_DIR')
        self.assertEqual(st['dev021_results'], 'OK')
        self.assertEqual(st['snap002_alert_study'], 'OK')
        verdicts = {r['candidate']['id']: r['candidate']['verdict'] for r in rep['candidates']}
        self.assertEqual(verdicts['DEV021:H1_funding_neg_extreme'], 'FAIL')
        self.assertEqual(verdicts['DEV021:H3_large_taker_buy'], 'NOT_TESTED')
        self.assertEqual(verdicts['SCORES:top_quintile'], 'NO_SNAPSHOT_DIR')
        self.assertEqual(rep['gates'], {'forward_DEV015': 'NOT APPLICABLE', 'paper_DEV016': 'NOT APPLICABLE',
                                        'order': list(GATES)})

    def test_missing_results_file_abstains(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, skip={'docs/dev-021-test-results.json', 'docs/dev-015-forward-check.md'})
            rep = build(tmp, None)
        self.assertEqual(rep['decision'], 'ABSTAIN')
        self.assertEqual(rep['gates']['forward_DEV015'], 'MISSING')
        dev021 = [r for r in rep['candidates'] if r['candidate']['id'].startswith('DEV021')]
        self.assertEqual(len(dev021), 1)
        self.assertEqual(dev021[0]['candidate']['data_status'], 'MISSING')
        self.assertIn('G1_integrity', dev021[0]['failed_gates'])

    def test_tampered_pass_is_rejected(self):
        def to_pass(d):
            d['results']['H1_funding_neg_extreme']['verdict'] = 'PASS'
            d['results']['H1_funding_neg_extreme']['bench']['edge_vs_random_ci95'] = [0.5, 1.0]
            d['results']['H1_funding_neg_extreme']['bench']['net_per_trade_pct']['stressed_1.0pct'] = 2.0
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, mutate=('docs/dev-021-test-results.json', to_pass))
            for name in ('dev-015-forward-check.md', 'dev-016-paper-trading-check.md'):
                Path(tmp, 'docs', name).write_text('# gate: PASS\n', encoding='utf-8')
            rep = build(tmp, None)
        st = {p['id']: p['status'] for p in rep['provenance']}
        self.assertEqual(st['dev021_results'], 'HASH_MISMATCH')
        self.assertEqual(rep['decision'], 'ABSTAIN')
        self.assertEqual(rep['eligible'], [])

    def test_malformed_results_abstain(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp)
            p = Path(tmp, 'research/cradar_snapshot_002/results.json')
            p.write_text('{not json', encoding='utf-8')
            src = dict(ev.SOURCES)
            loc, rel, _, role = src['snap002_alert_study']
            src['snap002_alert_study'] = (loc, rel, ev.sha256_file(p), role)  # hash ok, content broken
            rec = ev.check_source('snap002_alert_study', tmp, None, src)
            cands = ev.alert_study_candidates(rec)
        self.assertEqual(rec['status'], 'MALFORMED')
        self.assertEqual(cands[0]['data_status'], 'MALFORMED')
        self.assertEqual(decide(cands, 'PASS', 'PASS')['decision'], 'ABSTAIN')

    def test_deterministic(self):
        a, b = build(str(ROOT), None), build(str(ROOT), None)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(to_markdown(copy.deepcopy(a)), to_markdown(b))

    def test_no_network_or_trading_code(self):
        pkg = ROOT / 'research' / 'decision_assistant'
        banned = ('import requests', 'urllib', 'import socket', 'http.client', 'ccxt', 'create_order',
                  'place_order', 'subprocess')
        for f in pkg.glob('*.py'):
            text = f.read_text(encoding='utf-8')
            for word in banned:
                self.assertNotIn(word, text, f'{f.name} contains {word}')


def _snapshot_dir():
    w = os.environ.get('CRADAR_SNAP002_WORKDIR')
    if not w:
        return None
    w = os.path.normpath(w)
    return os.path.dirname(w) if os.path.basename(w) == 'work' else w


@unittest.skipUnless(os.environ.get('CRADAR_SNAP002_WORKDIR'), 'needs the verified snapshot extract on the owner PC')
class RealSnapshot(unittest.TestCase):
    def test_real_report_abstains_and_matches_committed(self):
        rep = build(str(ROOT), _snapshot_dir(), verify_volumes=True)
        self.assertEqual(rep['decision'], 'ABSTAIN')
        self.assertEqual(rep['eligible'], [])
        self.assertEqual(rep['orders'], [])
        self.assertTrue(all(p['status'] == 'OK' for p in rep['provenance']), rep['provenance'])
        self.assertEqual(rep['snapshot']['volumes']['status'], 'OK')
        self.assertEqual(rep['snapshot']['cutoff'], '2026-12-09T16:24:31Z')
        scores = [r for r in rep['candidates'] if r['candidate']['id'].startswith('SCORES')]
        self.assertTrue(scores and all(r['candidate']['verdict'] == 'FAIL' for r in scores))
        committed = (ROOT / 'docs' / 'dev-017-decision-report.md').read_text(encoding='utf-8')
        self.assertEqual(to_markdown(rep), committed)


if __name__ == '__main__':
    unittest.main()
