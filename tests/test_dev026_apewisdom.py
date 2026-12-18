"""DEV-026: cross-page ambiguous tickers are excluded, not merged, under exclude_ticker."""
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import yaml

from crypto_radar.db import connect
from crypto_radar.collectors.attention import ApeSettings, ApeWisdomCollector
from crypto_radar.collectors.social_providers import ProviderError
from crypto_radar.attention_report import features
from crypto_radar.experiment_config import normalize

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
ASSETS = [{'id': 'example', 'symbol': 'ex'}, {'id': 'other', 'symbol': 'ot'}]
ROOT = Path(__file__).resolve().parents[1]


def response(payload):
    result = Mock(status_code=200, content=b'{}', headers={})
    result.json.return_value = copy.deepcopy(payload)
    return result


def row(ticker, rank, mentions='5'):
    return dict(rank=rank, ticker=ticker, mentions=mentions, upvotes='1',
                mentions_24h_ago='2', rank_24h_ago=str(rank + 1))


def page(n, pages, rows):
    return dict(count=len(rows), pages=pages, current_page=n, results=rows)


class ExcludeAmbiguousTickerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.db = connect(str(Path(tmp.name) / 't.db')); self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        net = patch('socket.socket.connect', side_effect=AssertionError('offline'))
        net.start(); self.addCleanup(net.stop)
        self.session = Mock()

    def collect(self, pages, policy='exclude_ticker', max_pages=5):
        self.session.get.side_effect = [response(p) for p in pages]
        settings = ApeSettings(enabled=True, access_confirmed=True, max_pages=max_pages,
                               asset_map={'example': 'EX', 'other': 'OT'},
                               ambiguous_ticker_policy=policy)
        return ApeWisdomCollector(settings, self.session).collect_persist(self.db, ASSETS, NOW, lambda: NOW)

    def tickers(self):
        return sorted(r[0] for r in self.db.execute('SELECT ticker FROM apewisdom_snapshots'))

    def test_default_policy_is_legacy_discard(self):
        self.assertEqual(ApeSettings().ambiguous_ticker_policy, 'discard_run')
        result = self.collect([page(1, 2, [row('EX', 1), row('DUP', 2)]), page(2, 2, [row('DUP', 101)])],
                              policy='discard_run')
        self.assertEqual(result, ('partial', 0))
        self.assertEqual(self.tickers(), [])

    def test_cross_page_duplicate_excluded_rest_persisted(self):
        result = self.collect([page(1, 2, [row('EX', 1), row('DUP', 2, '9')]),
                               page(2, 2, [row('DUP', 101, '1'), row('OT', 102)])])
        self.assertEqual(result, ('available', 2))
        self.assertEqual(self.tickers(), ['EX', 'OT'])          # no copy of DUP survives
        run = self.db.execute('SELECT * FROM attention_runs').fetchone()
        self.assertEqual((run['status'], run['complete'], run['pages'], run['resources']), ('available', 1, 2, 2))
        note = json.loads(run['error'])
        self.assertEqual((note['category'], note['excluded_tickers'], note['excluded_mapped'],
                          note['first_page'], note['page'], note['row_index']),
                         ('ambiguous_excluded', 1, 0, 1, 2, 0))
        self.assertNotIn('DUP', run['error'])                  # bounded counts, no ticker text
        self.assertTrue(features(self.db, 'example', NOW.isoformat())['apewisdom_observed'])

    def test_mapped_ticker_ambiguity_leaves_that_coin_unavailable(self):
        self.collect([page(1, 2, [row('EX', 1), row('OT', 2)]), page(2, 2, [row('EX', 101)])])
        self.assertEqual(self.tickers(), ['OT'])
        note = json.loads(self.db.execute('SELECT error FROM attention_runs').fetchone()[0])
        self.assertEqual(note['excluded_mapped'], 1)
        self.assertFalse(features(self.db, 'example', NOW.isoformat())['apewisdom_observed'])
        self.assertTrue(features(self.db, 'other', NOW.isoformat())['apewisdom_observed'])

    def test_three_copies_and_page_three(self):
        result = self.collect([page(1, 3, [row('EX', 1), row('DUP', 2)]),
                               page(2, 3, [row('DUP', 101), row('OT', 102)]),
                               page(3, 3, [row('DUP', 201), row('Z', 202)])])
        self.assertEqual(result, ('available', 3))
        self.assertEqual(self.tickers(), ['EX', 'OT', 'Z'])
        self.assertEqual(json.loads(self.db.execute('SELECT error FROM attention_runs').fetchone()[0])['excluded_tickers'], 1)

    def test_same_page_duplicate_still_fails_even_after_exclusion(self):
        for pages in ([page(1, 1, [row('EX', 1), row('EX', 2)])],
                      [page(1, 2, [row('DUP', 1)]), page(2, 2, [row('DUP', 101), row('DUP', 102)])]):
            with self.subTest(pages=len(pages)):
                with self.assertRaises(ProviderError):
                    self.collect(pages)
                last = self.db.execute('SELECT * FROM attention_runs ORDER BY rowid DESC LIMIT 1').fetchone()
                self.assertEqual(last['status'], 'failed')
                self.assertEqual(json.loads(last['error'])['reason'], 'same_page_duplicate_ticker')
        self.assertEqual(self.tickers(), [])

    def test_invalid_counts_on_excluded_row_still_fail(self):
        bad = row('DUP', 101); bad['mentions'] = -1
        with self.assertRaises(ValueError):
            self.collect([page(1, 2, [row('DUP', 1)]), page(2, 2, [bad])])
        self.assertEqual(self.tickers(), [])

    def test_clean_run_has_no_note_and_fingerprint_repeat(self):
        pages = [page(1, 2, [row('EX', 1)]), page(2, 2, [row('OT', 101)])]
        self.assertEqual(self.collect(pages), ('available', 2))
        self.assertEqual(self.collect(pages), ('repeated', 2))
        self.assertIsNone(self.db.execute('SELECT error FROM attention_runs LIMIT 1').fetchone()[0])

    def test_more_pages_than_max_pages_stays_incomplete(self):
        result = self.collect([page(1, 4, [row('EX', 1)]), page(2, 4, [row('OT', 101)]),
                               page(3, 4, [row('Z', 201)])], max_pages=3)
        self.assertEqual(result, ('partial', 3))
        self.assertEqual(self.db.execute('SELECT complete FROM attention_runs').fetchone()[0], 0)

    def test_stops_at_reported_pages_below_max_pages(self):
        self.collect([page(1, 2, [row('EX', 1)]), page(2, 2, [row('OT', 101)])], max_pages=5)
        self.assertEqual(self.session.get.call_count, 2)

    def test_production_config_enables_policy_without_lowering_poll(self):
        cfg = yaml.safe_load((ROOT / 'config.yaml').read_text(encoding='utf-8'))
        ape = normalize(cfg['v12'])['social']['provider_options']['apewisdom']
        self.assertEqual(ape['ambiguous_ticker_policy'], 'exclude_ticker')
        self.assertGreaterEqual(ape['poll_seconds'], 1800)
        self.assertEqual(ape['max_pages'], 5)
        with self.assertRaises(Exception):
            ApeSettings(ambiguous_ticker_policy='merge')


if __name__ == '__main__':
    unittest.main()
