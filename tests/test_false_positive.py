"""DEV-011 false-positive denominator tests. Synthetic data only; no network, no production state."""
import contextlib
from datetime import datetime, timezone
import io
import json
import math
import os
from pathlib import Path
import pickle
import tempfile
import unittest

from research.false_positive import snapshot002 as fp_snap
from research.false_positive.denominator import (DEFAULT_RULES, analyse, build_cell, build_events, build_grid,
                                                 ceil_hour, dedupe_alerts, make_period)

H = 3600
T0 = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()   # a whole hour


def path(start, hours, price=100.0, step=300, moves=None, skip=None):
    """5-minute path; moves = {offset_s: price} applies from that offset on; skip = (lo_s, hi_s) removed."""
    out, p, moves = [], price, moves or {}
    for k in range(int(hours * H / step) + 1):
        off = k * step
        if off in moves:
            p = moves[off]
        if skip and skip[0] <= off < skip[1]:
            continue
        out.append((start + off, p))
    return out


def cell(series, hour, cutoff=math.inf):
    times = [t for t, _ in series]
    prices = [p for _, p in series]
    return build_cell('a', hour, times, prices, cutoff)


# ---------------------------------------------------------------- labels and look-ahead

class LabelTest(unittest.TestCase):
    def test_non_mover_is_an_eligible_negative(self):
        c = cell(path(T0, 60), T0 + 2 * H)
        self.assertTrue(c.eligible)
        self.assertFalse(c.up)
        self.assertFalse(c.down)
        self.assertAlmostEqual(c.returns[24], 0.0)

    def test_move_after_the_hour_is_positive_with_hit_time(self):
        c = cell(path(T0, 60, moves={5 * H: 105.0}), T0 + 2 * H)
        self.assertTrue(c.up)
        self.assertEqual(c.hit_ts, T0 + 5 * H)
        self.assertAlmostEqual(c.returns[24], 0.05)

    def test_move_just_below_threshold_is_negative(self):
        self.assertFalse(cell(path(T0, 60, moves={5 * H: 104.99}), T0 + 2 * H).up)

    def test_prices_at_or_before_the_hour_never_create_a_positive(self):
        # spike up to 200 at/before h then back to 100 at h: the reference is the price at h, the outcome is after h
        s = path(T0, 60, moves={H: 200.0, 2 * H: 100.0})
        c = cell(s, T0 + 2 * H)
        self.assertTrue(c.eligible)
        self.assertFalse(c.up)

    def test_prices_after_the_horizon_do_not_change_the_label(self):
        h = T0 + 2 * H
        a = cell(path(T0, 60), h)
        b = cell(path(T0, 60, moves={h - T0 + 24 * H + 300: 150.0}), h)   # spike 5 min after the horizon end
        self.assertEqual((a.up, a.hit_ts), (b.up, b.hit_ts))

    def test_downside_move_recorded(self):
        self.assertTrue(cell(path(T0, 60, moves={4 * H: 94.0}), T0 + 2 * H).down)


# ---------------------------------------------------------------- missing data

class MissingDataTest(unittest.TestCase):
    def test_no_reference_price_within_15_minutes(self):
        s = path(T0, 60, skip=(H + 40 * 60, 2 * H + 300))   # last obs before 02:00 is 01:35 (> 15 min)
        self.assertEqual(cell(s, T0 + 2 * H).status, 'no_reference_price')

    def test_reference_14_minutes_old_is_accepted(self):
        s = [(T0 + 2 * H - 14 * 60, 100.0)] + path(T0 + 2 * H + 60, 30)
        self.assertTrue(cell(s, T0 + 2 * H).eligible)

    def test_horizon_after_cutoff_is_incomplete(self):
        h = T0 + 2 * H
        c = cell(path(T0, 60), h, cutoff=h + 24 * H - 1)
        self.assertEqual(c.status, 'incomplete_horizon')

    def test_missing_end_observation_is_incomplete(self):
        h = T0 + 2 * H
        s = [(t, p) for t, p in path(T0, 60) if t <= h + 23 * H]   # series stops 1 h before the horizon end
        self.assertEqual(cell(s, h).status, 'incomplete_horizon')

    def test_gap_in_forward_window_is_excluded_not_negative(self):
        h = T0 + 2 * H
        s = path(T0, 60, skip=(10 * H, 11 * H + 300))   # 65 min hole inside the window
        self.assertEqual(cell(s, h).status, 'data_gap')
        # same hole outside the window does not matter
        self.assertTrue(cell(s, T0 + 12 * H).eligible)

    def test_invalid_prices_are_dropped_not_used(self):
        h = T0 + 2 * H
        s = path(T0, 60)
        s[30] = (s[30][0], float('nan'))
        s[31] = (s[31][0], 0.0)
        s[32] = (s[32][0], -5.0)
        g = build_grid({'a': s}, ['a'], h, T0 + 60 * H)
        self.assertTrue(g[('a', h)].eligible)
        self.assertFalse(g[('a', h)].up)

    def test_asset_without_prices_is_counted_in_the_denominator(self):
        cutoff = T0 + 40 * H
        report, grid, _, _ = analyse([], {'a': path(T0, 40)}, universe=['a', 'ghost'], start_ts=T0, cutoff=cutoff,
                                     reps=0)
        d = report['periods']['all']['denominator']
        self.assertEqual(d['assets_in_universe'], 2)
        self.assertEqual(d['assets_with_prices'], 1)
        self.assertIn('ghost', d['assets_without_any_eligible_cell'])
        self.assertEqual(d['status_counts']['no_reference_price'], 41)
        self.assertEqual(d['grid_cells'], 82)
        # every grid cell is accounted for by exactly one status
        self.assertEqual(sum(d['status_counts'].values()), d['grid_cells'])

    def test_alert_on_ineligible_cell_is_reported_not_counted(self):
        cutoff = T0 + 60 * H
        s = path(T0, 60, skip=(10 * H, 11 * H + 300))
        report, *_ = analyse([('m', 'a', T0 + 2 * H - 60)], {'a': s}, universe=['a'], start_ts=T0, cutoff=cutoff,
                             reps=0)
        m = report['periods']['all']['strategies']['m']
        self.assertEqual(m['alerts'], 0)
        self.assertEqual(m['alerts_on_ineligible_cells'], {'data_gap': 1})


# ---------------------------------------------------------------- dedup and event overlap

class DedupTest(unittest.TestCase):
    def setUp(self):
        self.grid = build_grid({'a': path(T0, 120), 'b': path(T0, 120)}, ['a', 'b'], T0, T0 + 120 * H)

    def test_alert_maps_to_next_whole_hour(self):
        self.assertEqual(ceil_hour(T0 + 1), T0 + H)
        self.assertEqual(ceil_hour(T0 + H), T0 + H)     # exactly on the hour: known at that hour

    def test_same_cell_and_refractory_duplicates(self):
        alerts = [('m', 'a', T0 + 10), ('m', 'a', T0 + 20),          # same cell 01:00
                  ('m', 'a', T0 + 10 * H),                            # 9 h later: overlapping window
                  ('m', 'a', T0 + 25 * H),                            # 24 h after the kept cell: new alert
                  ('m', 'b', T0 + 10),                                # other asset: independent
                  ('m', 'zzz', T0 + 10)]                              # outside the universe
        kept, drops = dedupe_alerts(alerts, self.grid)
        self.assertEqual([(a['asset'], a['hour']) for a in kept['m']],
                         [('a', T0 + H), ('b', T0 + H), ('a', T0 + 25 * H)])
        self.assertEqual(drops['m'], dict(raw=6, same_cell=1, refractory=1, outside_grid=1))

    def test_dedup_is_per_strategy(self):
        kept, _ = dedupe_alerts([('m', 'a', T0 + 10), ('n', 'a', T0 + 20)], self.grid)
        self.assertEqual(len(kept['m']), 1)
        self.assertEqual(len(kept['n']), 1)

    def test_input_order_does_not_matter(self):
        alerts = [('m', 'a', T0 + 30 * H), ('m', 'a', T0 + 10), ('m', 'a', T0 + 5 * H)]
        k1, d1 = dedupe_alerts(alerts, self.grid)
        k2, d2 = dedupe_alerts(list(reversed(alerts)), self.grid)
        self.assertEqual((k1, d1), (k2, d2))


class EventOverlapTest(unittest.TestCase):
    def test_overlapping_positive_windows_merge_into_one_event(self):
        # +5% at 30h: every cell from 07:00 to 29:00 sees it (windows overlap) -> one event
        s = path(T0, 100, moves={30 * H: 106.0})
        grid = build_grid({'a': s}, ['a'], T0, T0 + 100 * H)
        events, idx = build_events(grid)
        self.assertEqual(len(events), 1)
        e = events[0]
        self.assertEqual((e['first_hour'], e['last_hour']), (T0 + 6 * H, T0 + 29 * H))
        self.assertEqual(e['onset_ts'], T0 + 30 * H)
        self.assertEqual(e['cells'], 24)

    def test_separate_moves_more_than_a_day_apart_are_two_events(self):
        s = path(T0, 150, moves={30 * H: 106.0, 31 * H: 100.0, 90 * H: 106.0, 91 * H: 100.0})
        events, _ = build_events(build_grid({'a': s}, ['a'], T0, T0 + 150 * H))
        self.assertEqual(len(events), 2)

    def test_same_move_on_two_assets_is_two_events(self):
        s = path(T0, 100, moves={30 * H: 106.0})
        events, _ = build_events(build_grid({'a': s, 'b': s}, ['a', 'b'], T0, T0 + 100 * H))
        self.assertEqual(len(events), 2)

    def test_two_alerts_inside_one_long_event_detect_it_once(self):
        # sustained rally: +5% every 20 h -> one long event; alerts 26 h apart both survive refractory
        moves = {k * 20 * H: 100.0 * 1.06 ** k for k in range(1, 6)}
        s = path(T0, 140, moves=moves)
        alerts = [('m', 'a', T0 + 10 * H - 600), ('m', 'a', T0 + 36 * H - 600)]
        report, grid, kept, events = analyse(alerts, {'a': s}, universe=['a'], start_ts=T0, cutoff=T0 + 140 * H,
                                             reps=0)
        self.assertEqual(len(events), 1)
        m = report['periods']['all']['strategies']['m']
        self.assertEqual(m['confusion']['tp'], 2)
        self.assertEqual(m['events'], 1)
        self.assertEqual(m['events_detected'], 1)
        self.assertEqual(m['recall_events_pct'], 100.0)


# ---------------------------------------------------------------- metrics

class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.cutoff = T0 + 72 * H
        self.paths = {'mover': path(T0, 72, moves={20 * H: 106.0}),       # event, onset at 20:00
                      'flat': path(T0, 72),
                      'faller': path(T0, 72, moves={20 * H: 94.0})}
        self.alerts = [('s', 'mover', T0 + 10 * H - 20 * 60),               # 09:40 -> cell 10:00, TP, lead 10h20m
                       ('s', 'flat', T0 + 10 * H - 20 * 60),                # FP
                       ('s', 'faller', T0 + 10 * H - 20 * 60)]              # FP, down 6%
        self.report, self.grid, self.kept, self.events = analyse(
            self.alerts, self.paths, universe=sorted(self.paths), start_ts=T0, cutoff=self.cutoff,
            strategies=['s', 'never'], reps=200)
        self.m = self.report['periods']['all']['strategies']['s']

    def test_confusion_partitions_the_eligible_denominator(self):
        c = self.m['confusion']
        self.assertEqual(sum(c.values()), self.m['eligible_cells'])
        self.assertEqual((c['tp'], c['fp']), (1, 2))
        self.assertEqual(c['fn'], self.m['positives'] - 1)
        self.assertEqual(self.m['eligible_cells'], 3 * 49)         # hours 0..48 have a complete 24 h horizon
        d = self.report['periods']['all']['denominator']
        self.assertEqual(d['status_counts']['incomplete_horizon'], 3 * 24)

    def test_rates(self):
        self.assertAlmostEqual(self.m['precision_pct'], 33.33)
        self.assertEqual(self.m['eligible_days'], 3)               # 1, 2, 3 Nov
        self.assertEqual(self.m['false_alerts_per_day'], round(2 / 3, 2))
        self.assertEqual(self.m['alerts_per_day'], 1.0)
        self.assertEqual(self.m['recall_events_pct'], 100.0)
        # same-hour base rate at 10:00: only the mover is positive -> 1/3
        self.assertAlmostEqual(self.m['same_hour_baseline_up_pct'], 33.33)
        self.assertAlmostEqual(self.m['precision_lift_vs_same_hour_pts'], 0.0)

    def test_lead_time_and_onset_lag(self):
        self.assertAlmostEqual(self.m['lead_time_h']['median'], round((20 * H - (10 * H - 1200)) / H, 2))
        e = self.events[0]
        self.assertEqual(e['first_hour'], T0)                       # the grid's first cell (00:00) already sees 20:00
        self.assertEqual(self.m['onset_lag_h']['median'], 10.0)

    def test_subsequent_returns_split_true_and_false(self):
        r = self.m['returns']
        self.assertAlmostEqual(r['true_alerts']['mean_r24h_pct'], 6.0)
        self.assertAlmostEqual(r['false_alerts']['mean_r24h_pct'], -3.0)
        self.assertAlmostEqual(r['all_alerts']['mean_r24h_pct'], round(100 * (0.06 + 0 - 0.06) / 3, 2))
        self.assertEqual(r['false_alerts']['down5_pct'], 50.0)

    def test_strategy_without_alerts_is_reported(self):
        n = self.report['periods']['all']['strategies']['never']
        self.assertEqual(n['alerts'], 0)
        self.assertIsNone(n['precision_pct'])
        self.assertEqual(n['confusion']['fn'], n['positives'])

    def test_deterministic(self):
        again, *_ = analyse(self.alerts, self.paths, universe=sorted(self.paths), start_ts=T0, cutoff=self.cutoff,
                            strategies=['s', 'never'], reps=200)
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(self.report, sort_keys=True))

    def test_period_with_baseline_horizon(self):
        p = make_period('base', horizon_end=T0 + 30 * H)
        rep, *_ = analyse(self.alerts, self.paths, universe=sorted(self.paths), start_ts=T0, cutoff=self.cutoff,
                          periods=[p], reps=0)
        m = rep['periods']['base']['strategies']['s']
        self.assertEqual(m['eligible_cells'], 3 * 7)                # hours 0..6 finish by 30:00
        self.assertEqual(m['alerts'], 0)                            # the 10:00 alerts finish after the baseline


# ---------------------------------------------------------------- snapshot runner on a synthetic extract

def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def episode(i, coin, start, market=None, news=None, v11=None):
    return dict(id=i, coin_id=coin, started_ts=iso(start), first_market_anomaly_ts=market and iso(market),
                first_news_event_ts=news and iso(news), first_v11_candidate_ts=v11 and iso(v11),
                significant_move_ts=None)


class SnapshotRunnerTest(unittest.TestCase):
    def test_strategy_definitions_point_in_time(self):
        e = episode(1, 'a', T0, market=T0 + 2 * H, news=T0 + H, v11=T0 + 3 * H)
        got = {s: f(e) for s, f in fp_snap.STRATEGIES.items()}
        self.assertEqual(got['market_only'], T0 + 2 * H)
        self.assertEqual(got['news_only'], T0 + H)
        self.assertEqual(got['market_or_news'], T0 + H)
        self.assertEqual(got['market_and_news'], T0 + 2 * H)
        self.assertEqual(got['v11'], T0 + 3 * H)
        self.assertIsNone(got['market_without_news_yet'])          # news already fired before market
        self.assertEqual(got['news_without_market_yet'], T0 + H)
        e2 = episode(2, 'a', T0, news=T0 + H)
        self.assertIsNone(fp_snap.STRATEGIES['market_and_news'](e2))
        self.assertIsNone(fp_snap.STRATEGIES['market_only'](e2))

    def _workdir(self, d, paths, episodes):
        json.dump(episodes, open(Path(d) / 'episodes.json', 'w'))
        pickle.dump(paths, open(Path(d) / 'paths.pkl', 'wb'))

    def test_end_to_end_on_synthetic_extract(self):
        start = fp_snap.CUTOFF - 20 * 24 * H
        start = start - start % H
        paths = {'a': path(start, 20 * 24 - 1, moves={50 * H: 106.0}), 'b': path(start, 20 * 24 - 1),
                 'c': path(start, 20 * 24 - 1, moves={100 * H: 94.0})}
        eps = [episode(1, 'a', start + 40 * H, market=start + 40 * H, news=start + 41 * H),
               episode(2, 'b', start + 40 * H, news=start + 40 * H, v11=start + 42 * H),
               episode(3, 'c', start + 90 * H, market=start + 90 * H)]
        with tempfile.TemporaryDirectory() as d:
            self._workdir(d, paths, eps)
            out = Path(d) / 'out.json'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(fp_snap.main([d, '--out', str(out), '--reps', '50']), 0)
            rep = json.loads(out.read_text())
        self.assertEqual(set(rep['periods']), {'all', 'baseline_to_nov26', 'after_nov26'})
        self.assertEqual(set(rep['periods']['all']['strategies']), set(fp_snap.STRATEGIES))
        m = rep['periods']['all']['strategies']
        self.assertEqual(m['market_only']['confusion']['tp'], 1)
        self.assertEqual(m['market_only']['confusion']['fp'], 1)
        self.assertEqual(m['news_only']['confusion']['fp'], 1)
        self.assertEqual(m['market_and_news']['alerts'], 1)
        self.assertEqual(rep['provenance']['episodes'], 3)
        self.assertFalse(rep['provenance']['episodes_match'])
        self.assertTrue(rep['missing_denominator_evidence'])
        self.assertIn('| Market only |', fp_snap.render_table(rep))

    def test_refuses_prices_after_cutoff(self):
        paths = {'a': [(fp_snap.CUTOFF - H, 1.0), (fp_snap.CUTOFF + 60, 1.0)]}
        with tempfile.TemporaryDirectory() as d:
            self._workdir(d, paths, [episode(1, 'a', fp_snap.CUTOFF - 2 * H, market=fp_snap.CUTOFF - 2 * H)])
            with self.assertRaises(SystemExit):
                fp_snap.run(d)


@unittest.skipUnless(os.environ.get('CRADAR_SNAP002_WORKDIR'), 'needs the verified snapshot extract on the owner PC')
class RealSnapshotTest(unittest.TestCase):
    def test_runs_on_snapshot002(self):
        rep = fp_snap.run(os.environ['CRADAR_SNAP002_WORKDIR'], reps=200)
        self.assertTrue(rep['provenance']['episodes_match'])
        for p in rep['periods'].values():
            for m in p['strategies'].values():
                self.assertEqual(sum(m['confusion'].values()), m['eligible_cells'])


if __name__ == '__main__':
    unittest.main()
