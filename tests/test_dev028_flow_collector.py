"""DEV-028: hourly aggregation, buckets, gap accounting, append-only output and disk guard. No network."""
import csv
import json
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import dev028_flow_collector as fc  # noqa: E402
import dev028_health as hc  # noqa: E402

FIX = ROOT / 'tests' / 'fixtures' / 'dev028_sample_messages.jsonl'   # recorded live 2026-12-19
H0 = fc.parse_iso('2026-12-19T10:00:00Z')
GB = 1024 ** 3
Usage = namedtuple('Usage', 'total used free')


def sample():
    return [json.loads(x) for x in FIX.read_text(encoding='utf-8').splitlines() if x.strip()]


def agg_msg(sym, a, p, q, m, t):
    return {'e': 'aggTrade', 'E': int(t * 1000), 'a': a, 's': sym, 'p': str(p), 'q': str(q), 'nq': str(q),
            'f': a, 'l': a, 'T': int(t * 1000), 'm': m, 'st': 1}


def liq_msg(sym, side, q, p, ap, z, t):
    return {'e': 'forceOrder', 'E': int(t * 1000) + 5,
            'o': {'s': sym, 'S': side, 'o': 'LIMIT', 'f': 'IOC', 'q': str(q), 'p': str(p), 'ap': str(ap),
                  'X': 'FILLED', 'l': str(z), 'z': str(z), 'T': int(t * 1000)}}


def row_dict(rows, sym):
    for r in rows:
        if r[1] == sym:
            return dict(zip(fc.FLOW_COLS, r))
    raise KeyError(sym)


class FakeClock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class FakeWS:
    """Replays messages, advancing the fake clock by `step` per message; then the peer disconnects."""

    def __init__(self, clock, msgs, step=1.0):
        self.clock, self.msgs, self.step = clock, list(msgs), step

    def recv(self, timeout):
        self.clock.t += self.step
        if not self.msgs:
            raise fc.WSClosed('peer closed')
        return self.msgs.pop(0)

    def close(self):
        pass


def ok_guard(out):
    return fc.DiskGuard(out, usage=lambda p: Usage(100 * GB, 0, 50 * GB))


class TmpDir(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        p = mock.patch.object(fc.time, 'sleep', lambda s: None)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._td.cleanup)


class Buckets(unittest.TestCase):
    def test_edges_four_per_decade_from_1000(self):
        self.assertEqual(fc.EDGES[0], 1000)
        self.assertAlmostEqual(fc.EDGES[4], 10_000, places=6)
        self.assertAlmostEqual(fc.EDGES[-1], 1e9, delta=1)
        self.assertEqual(fc.BUCKET_LABELS[:3], ['lt1000', 'ge1000', 'ge1778'])
        self.assertEqual(len(fc.BUCKET_LABELS), 26)

    def test_assignment(self):
        cases = [(0.5, 'lt1000'), (999.99, 'lt1000'), (1000, 'ge1000'), (1777, 'ge1000'), (1779, 'ge1778'),
                 (9999, 'ge5623'), (10_000, 'ge10000'), (123_456, 'ge100000'), (5e9, 'ge1000000000')]
        for notional, label in cases:
            with self.subTest(notional=notional):
                self.assertEqual(fc.BUCKET_LABELS[fc.bucket_index(notional)], label)


class Aggregation(unittest.TestCase):
    def test_recorded_messages(self):
        msgs = sample()
        syms = ['BTCUSDT', 'ETHUSDT', 'DOGEUSDT']
        first_t = min(m['data']['T'] for m in msgs if m['data']['e'] == 'aggTrade') / 1000
        a = fc.Aggregator(syms, first_t)
        for m in msgs:
            fc.dispatch(a, json.dumps(m), first_t)
        out = a.close(fc.hour_of(first_t) + 2 * fc.HOUR)
        h, rows, hrow = out[0]
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(rows[0]), len(fc.FLOW_COLS))
        trades = [m['data'] for m in msgs if m['data']['e'] == 'aggTrade']
        for s in syms:
            r = row_dict(rows, s)
            mine = [t for t in trades if t['s'] == s]
            buys = [float(t['p']) * float(t['q']) for t in mine if not t['m']]
            sells = [float(t['p']) * float(t['q']) for t in mine if t['m']]
            self.assertEqual(int(r['msgs_agg']), len(mine))
            self.assertEqual((int(r['buy_count']), int(r['sell_count'])), (len(buys), len(sells)))
            self.assertAlmostEqual(float(r['buy_notional']), sum(buys), delta=0.01)
            self.assertAlmostEqual(float(r['sell_notional']), sum(sells), delta=0.01)
            for side, vals in (('buy', buys), ('sell', sells)):
                self.assertEqual(sum(int(r['%s_n_%s' % (side, lab)]) for lab in fc.BUCKET_LABELS), len(vals))
                self.assertAlmostEqual(sum(float(r['%s_v_%s' % (side, lab)]) for lab in fc.BUCKET_LABELS),
                                       sum(vals), delta=0.05)
        self.assertEqual(int(dict(zip(fc.HOUR_COLS, hrow))['messages_total']), len(msgs))
        # the recorded liquidations are for symbols outside this 3-coin universe: ignored, not miscounted
        self.assertEqual(sum(int(row_dict(rows, s)['msgs_liq']) for s in syms), 0)

    def test_recorded_liquidation_counted_when_in_universe(self):
        liqs = [m['data'] for m in sample() if m['data']['e'] == 'forceOrder']
        o = liqs[0]['o']
        a = fc.Aggregator([o['s']], o['T'] / 1000)
        fc.dispatch(a, json.dumps({'stream': '!forceOrder@arr', 'data': liqs[0]}), o['T'] / 1000)
        (_, rows, _), = a.close(o['T'] / 1000 + 2 * fc.HOUR)
        r = row_dict(rows, o['s'])
        side = 'long' if o['S'] == 'SELL' else 'short'
        self.assertEqual(r['liq_%s_count' % side], '1')
        self.assertAlmostEqual(float(r['liq_%s_notional' % side]), float(o['ap']) * float(o['z']), delta=0.01)

    def test_liquidation_sides_and_notional(self):
        a = fc.Aggregator(['BTCUSDT'], H0)
        t = H0 + 100
        a.on_liq(liq_msg('BTCUSDT', 'SELL', 2, 100, 99, 2, t), t)     # long liquidated, filled: ap*z
        a.on_liq(liq_msg('BTCUSDT', 'BUY', 1, 50, 0, 0, t), t)        # short liquidated, unfilled: p*q
        a.on_liq(liq_msg('ETHUSDT', 'BUY', 1, 50, 50, 1, t), t)       # not in universe
        (_, rows, _), = a.close(H0 + fc.HOUR + 60)
        r = row_dict(rows, 'BTCUSDT')
        self.assertEqual((r['liq_long_count'], r['liq_long_notional']), ('1', '198.00'))
        self.assertEqual((r['liq_short_count'], r['liq_short_notional']), ('1', '50.00'))
        self.assertEqual(r['msgs_liq'], '2')

    def test_exchange_hour_and_late_messages(self):
        a = fc.Aggregator(['BTCUSDT'], H0)
        a.on_agg(agg_msg('BTCUSDT', 1, 100, 1, False, H0 + 10), H0 + 10)
        a.on_agg(agg_msg('BTCUSDT', 2, 100, 2, True, H0 + fc.HOUR + 1), H0 + fc.HOUR + 1)
        out = a.close(H0 + fc.HOUR + fc.CLOSE_GRACE_S)
        self.assertEqual([h for h, _, _ in out], [H0])
        self.assertEqual(row_dict(out[0][1], 'BTCUSDT')['buy_count'], '1')
        a.on_agg(agg_msg('BTCUSDT', 3, 100, 1, False, H0 + 50), H0 + fc.HOUR + 30)   # late, hour already closed
        (h1, rows1, hrow1), = a.close(H0 + 2 * fc.HOUR + 60)
        self.assertEqual(h1, H0 + fc.HOUR)
        r = row_dict(rows1, 'BTCUSDT')
        self.assertEqual((r['sell_count'], r['buy_count']), ('1', '0'))
        self.assertEqual(dict(zip(fc.HOUR_COLS, hrow1))['late_messages'], '1')

    def test_agg_id_gap_counts_missed_trades(self):
        a = fc.Aggregator(['BTCUSDT'], H0)
        for i in (10, 11, 15, 16, 14):        # 12..14 missing when 15 arrives; 14 comes late, out of order
            a.on_agg(agg_msg('BTCUSDT', i, 1, 1, False, H0 + i), H0 + i)
        (_, rows, _), = a.close(H0 + 2 * fc.HOUR)
        self.assertEqual(row_dict(rows, 'BTCUSDT')['agg_id_gap'], '3')

    def test_unparsed_messages_are_counted(self):
        a = fc.Aggregator(['BTCUSDT'], H0)
        fc.dispatch(a, 'not json', H0 + 1)
        fc.dispatch(a, '{"stream":"x","data":{"e":"aggTrade","s":"BTCUSDT"}}', H0 + 2)
        (_, _, hrow), = a.close(H0 + 2 * fc.HOUR)
        d = dict(zip(fc.HOUR_COLS, hrow))
        self.assertEqual((d['messages_total'], d['messages_unparsed']), ('2', '2'))


class GapAccounting(TmpDir):
    def test_connected_seconds_split_across_hours(self):
        a = fc.Aggregator(['BTCUSDT'], H0)
        a.on_connect(H0 + 600)
        a.on_disconnect(H0 + 3000)                # 2400 s
        a.on_connect(H0 + 3100)                   # 100 s gap
        a.accrue(H0 + fc.HOUR + 200)              # +500 s in hour 0, 200 s in hour 1
        a.on_disconnect(H0 + 2 * fc.HOUR - 100)   # hour 1 total 3500 s
        out = a.close(H0 + 2 * fc.HOUR + 60)
        secs = {h: float(dict(zip(fc.HOUR_COLS, hr))['seconds_connected']) for h, _, hr in out}
        self.assertEqual(secs, {H0: 2900, H0 + fc.HOUR: 3500})
        self.assertTrue(all(float(r[2]) == 2900 for r in out[0][1]))
        hr0 = dict(zip(fc.HOUR_COLS, out[0][2]))
        self.assertEqual((hr0['connects'], hr0['disconnects']), ('2', '1'))

    def test_collector_logs_gaps_and_writes_append_only(self):
        clock = FakeClock(H0 + 3590)
        conns = []

        def connect():
            if len(conns) == 1:
                conns.append('fail')
                raise OSError('dns failure')
            ws = FakeWS(clock, [json.dumps({'stream': 'btcusdt@aggTrade',
                                            'data': agg_msg('BTCUSDT', len(conns) * 100 + i, 10, 1, False,
                                                            clock.t)}) for i in range(5)])
            conns.append(ws)
            return ws

        c = fc.Collector(['BTCUSDT'], self.tmp, clock=clock, guard=ok_guard(self.tmp), connect=connect)
        c.sleep = lambda s, stop_at: setattr(clock, 't', min(clock.t + s, stop_at)) or c.tick()
        c.run(stop_at=H0 + fc.HOUR + 200)
        with open(self.tmp / 'gaps.csv', encoding='utf-8', newline='') as f:
            gaps = list(csv.DictReader(f))
        self.assertEqual(gaps[0]['reason'], 'start')
        lost = [g for g in gaps if g['reason'].startswith('error: peer closed')]
        # first outage spans the failed reconnect attempt and both backoff waits (1 s + 1-1.2 s)
        self.assertGreaterEqual(float(lost[0]['seconds']), 2)
        self.assertFalse(any(g['reason'] == 'connect_failed' for g in gaps))   # same outage, not a new gap
        total_gap = sum(float(g['seconds']) for g in gaps if g['start_utc'] < '2026-12-19T11:00:00Z')
        with open(self.tmp / 'flow_2026-12-19.csv', encoding='utf-8', newline='') as f:
            flows = list(csv.DictReader(f))
        self.assertEqual([r['hour_utc'] for r in flows], ['2026-12-19T10:00:00Z'])
        # hour 10:00 runs 10 s from 10:59:50: connected seconds + gap seconds inside the hour == 10
        self.assertAlmostEqual(float(flows[0]['seconds_connected']) + total_gap, 10, delta=0.2)
        # restart: closed hour never rewritten; first gap is 'process_down' from the end of the last hour
        clock.t = H0 + 3 * fc.HOUR + 5
        c2 = fc.Collector(['BTCUSDT'], self.tmp, clock=clock, guard=ok_guard(self.tmp),
                          connect=lambda: FakeWS(clock, []))
        self.assertEqual(c2.agg.last_written, H0)
        self.assertEqual((c2.gap_start, c2.gap_reason), (H0 + fc.HOUR, 'process_down'))
        c2.agg.hours.setdefault(H0, fc.HourState(['BTCUSDT']))
        self.assertTrue(all(h != H0 for h, _, _ in c2.agg.close(H0 + 5 * fc.HOUR)))

    def test_proactive_reconnect_before_24h(self):
        clock = FakeClock(H0)

        class Endless(FakeWS):
            def recv(self, timeout):
                self.clock.t += 600
                return '{"stream":"x","data":{}}'
        conns = []
        c = fc.Collector(['BTCUSDT'], self.tmp, clock=clock, guard=ok_guard(self.tmp),
                         connect=lambda: conns.append(1) or Endless(clock, []))
        c.run(stop_at=H0 + 30 * fc.HOUR)
        self.assertEqual(len(conns), 2)
        with open(self.tmp / 'gaps.csv', encoding='utf-8', newline='') as f:
            reasons = [g['reason'] for g in csv.DictReader(f)]
        self.assertIn('scheduled_reconnect', reasons)


class DiskGuardTests(TmpDir):
    def test_threshold_and_hysteresis(self):
        free = {'v': 6 * GB}
        g = fc.DiskGuard('.', usage=lambda p: Usage(100 * GB, 0, free['v']))
        self.assertTrue(g.check())
        free['v'] = 4.9 * GB
        with self.assertLogs(level='ERROR'):
            self.assertFalse(g.check())
        free['v'] = 5.2 * GB                       # above 5 GB but under 5.5 GB: still blocked
        self.assertFalse(g.check())
        free['v'] = 5.6 * GB
        self.assertTrue(g.check())
        self.assertFalse(g.active)

    def test_collector_stops_writing_below_5gb(self):
        clock = FakeClock(H0 + 10)
        guard = fc.DiskGuard(self.tmp, usage=lambda p: Usage(100 * GB, 0, 4 * GB))
        calls = []
        c = fc.Collector(['BTCUSDT'], self.tmp, clock=clock, guard=guard,
                         connect=lambda: calls.append(1) or FakeWS(clock, []))
        c.sleep = lambda s, stop_at: setattr(clock, 't', min(clock.t + s, stop_at)) or c.tick()
        with self.assertLogs(level='ERROR') as logs:
            c.run(stop_at=H0 + 3 * fc.HOUR)
        self.assertTrue(guard.active)
        self.assertEqual(calls, [])                # never connects while the guard is active
        self.assertEqual(list(self.tmp.glob('flow_*.csv')) + list(self.tmp.glob('hours_*.csv')), [])
        self.assertEqual(c.rows_written, 0)
        self.assertTrue(any('DISK GUARD' in m for m in logs.output))


def write_hours(out, symbols, hours, seconds=3600.0):
    w = fc.Writer(out)
    for h in hours:
        a = fc.Aggregator(symbols, h)
        a.on_connect(h)
        a.on_disconnect(h + seconds)
        (hh, rows, hrow), = a.close(h + fc.HOUR + 60)
        w.write_hour(hh, rows, hrow)


class Health(TmpDir):
    def test_coverage_missing_hours_and_status(self):
        start = fc.parse_iso('2026-12-10T00:00:00Z')
        hours = [start + i * fc.HOUR for i in range(7 * 24)]
        write_hours(self.tmp, ['AAAUSDT', 'BBBUSDT'], [h for h in hours if h != hours[5]])
        now = hours[-1] + fc.HOUR + 30
        r = hc.evaluate(self.tmp, now=now, symbols=['AAAUSDT', 'BBBUSDT', 'CCCUSDT'])
        self.assertEqual(r['hours_in_window'], 168)
        self.assertEqual(r['per_coin']['AAAUSDT']['missing_hours'], 1)
        self.assertEqual(r['per_coin']['AAAUSDT']['missing'], [fc.iso(hours[5])])
        self.assertEqual(r['per_coin']['CCCUSDT']['coverage'], 0)     # in universe, never written
        self.assertEqual(r['status'], 'FAIL')
        r2 = hc.evaluate(self.tmp, now=now, symbols=['AAAUSDT', 'BBBUSDT'])
        self.assertEqual(r2['status'], 'OK')
        self.assertLess(r2['growth_mb_per_week'], 50)

    def test_partial_hours_are_not_covered(self):
        start = fc.parse_iso('2026-12-10T00:00:00Z')
        write_hours(self.tmp, ['AAAUSDT'], [start + i * fc.HOUR for i in range(24)], seconds=3000)
        r = hc.evaluate(self.tmp, now=start + 24 * fc.HOUR + 1, symbols=['AAAUSDT'])
        self.assertEqual(r['per_coin']['AAAUSDT']['coverage'], 0)
        self.assertEqual(r['status'], 'FAIL')

    def test_growth_limit(self):
        start = fc.parse_iso('2026-12-10T00:00:00Z')
        write_hours(self.tmp, ['AAAUSDT'], [start + i * fc.HOUR for i in range(24)])
        with mock.patch.object(hc, 'MAX_GROWTH_MB_WEEK', 0.001):
            r = hc.evaluate(self.tmp, now=start + 24 * fc.HOUR + 1, symbols=['AAAUSDT'])
        self.assertEqual(r['status'], 'FAIL')
        self.assertIn('growth', r['reasons'][0])

    def test_no_data(self):
        self.assertEqual(hc.evaluate(self.tmp)['status'], 'NO_DATA')
        self.assertEqual(hc.main(['--out', str(self.tmp)]), 2)


class Universe(unittest.TestCase):
    def test_frozen_usdt_list(self):
        u = json.loads((ROOT / 'research' / 'dev028' / 'universe.json').read_text(encoding='utf-8'))
        self.assertEqual(len(u['symbols']), 73)
        self.assertTrue(all(s.endswith('USDT') for s in u['symbols']))
        self.assertLessEqual(len(u['symbols']) + 1, 1024)
        self.assertTrue(fc.stream_path(u['symbols']).startswith('/market/stream?streams=!forceOrder@arr/'))


if __name__ == '__main__':
    unittest.main()
