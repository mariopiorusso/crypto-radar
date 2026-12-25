"""DEV-031: plan constants, stream-and-delete collector (synthetic HTTP), and the test runner on synthetic data only."""
import hashlib
import io
import json
import math
import random
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from research.whale_flow import aggregate as ag
from research.whale_flow import common as cm
from research.whale_flow import evaluate as ev
from research.whale_flow import project as pj

DAY = 86400000
HOUR = 3600000


def ms(y, m, d, h=0):
    return int(datetime(y, m, d, h, tzinfo=timezone.utc).timestamp() * 1000)


def csv_text(rows, header=True):
    lines = ['agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker'] if header else []
    for i, (price, qty, t, maker) in enumerate(rows):
        lines.append(f'{i},{price},{qty},{i},{i},{t},{"true" if maker else "false"}')
    return '\n'.join(lines) + '\n'


def make_zip(text, name='X.csv'):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr(name, text)
    return buf.getvalue()


class FakeResp:
    def __init__(self, content, status=200):
        self.content, self.status_code = content, status
        self.text = content.decode('latin-1')

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeSession:
    def __init__(self, blobs, tamper=False):
        self.blobs, self.tamper, self.calls = blobs, tamper, []

    def get(self, url, **kw):
        self.calls.append(url)
        if url.endswith('.CHECKSUM'):
            b = self.blobs.get(url[:-9])
            if b is None:
                return FakeResp(b'', 404)
            sha = '0' * 64 if self.tamper else hashlib.sha256(b).hexdigest()
            return FakeResp(f'{sha}  file.zip\n'.encode())
        return FakeResp(self.blobs[url])


def month_rows(y, m, per_day=50, big_every=10, seed=1):
    """One small trade per hour-ish plus a periodic big trade; deterministic."""
    rnd = random.Random(seed + m)
    rows = []
    d = date(y, m, 1)
    while d.month == m:
        base = ms(d.year, d.month, d.day)
        for i in range(per_day):
            t = base + i * (DAY // per_day)
            qty = 1000.0 if i % big_every == 0 else rnd.uniform(0.5, 1.5)
            rows.append((10.0, qty, t, i % 2 == 0))
        d += timedelta(days=1)
    return rows


def mini_plan(coins=('AUSDT',), months=('2024-01', '2024-02', '2024-03'), eb=1000):
    return dict(id='PR-TEST', subset=dict(months=list(months), coins=[
        dict(symbol=s, listing_first_aggtrades='2020-01-01', expected_bytes=[eb] * len(months)) for s in coins]))


def blobs_for(plan, skip=()):
    out = {}
    for ym in plan['subset']['months']:
        y, m = map(int, ym.split('-'))
        out[cm.btc_kline_url(ym)] = make_zip(f'{ms(y, m, 1)},100.0,1,1,1,1\n')
        for c in plan['subset']['coins']:
            if (c['symbol'], ym) in skip:
                continue
            out[cm.monthly_url(c['symbol'], ym)] = make_zip(csv_text(month_rows(y, m)))
    return out


# ---------------------------------------------------------------- plan

class PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.digest = cm.load_plan()

    def test_hash_committed_and_matches(self):
        self.assertEqual(self.digest, cm.PLAN_SHA256)
        self.assertEqual(hashlib.sha256(cm.PLAN.read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
                         cm.PLAN_SHA.read_text().split()[0])

    def test_code_constants_equal_plan(self):
        p = self.plan
        self.assertEqual(p['hourly_aggregates']['fields'], ag.FIELDS)
        self.assertIn('100 bins per decade', p['large_order_rule']['threshold'])
        self.assertEqual(ag.BPD, 100)
        self.assertEqual(ag.TOP_FRACTION, 0.001)
        self.assertEqual((ag.LOOKBACK_DAYS, ag.MIN_PRIOR_DAYS), (30, 20))
        self.assertIn('fewer than 20 of the 30', p['large_order_rule']['min_prior_days'])
        self.assertIn('at least 160 of the 168', p['signal']['defined_if'])
        self.assertEqual((ev.WINDOW_HOURS, ev.MIN_HOURS, ev.ENTRY_FALLBACK_HOURS), (168, 160, 6))
        self.assertEqual(p['universe']['min_eligible'], ev.MIN_ELIGIBLE)
        self.assertEqual(p['costs']['base_round_trip'], ev.BASE_RT)
        self.assertEqual(sorted(p['costs']['sensitivities_round_trip'] + [p['costs']['base_round_trip']]), ev.COSTS)
        self.assertEqual(cm.MIN_FREE_BYTES, 25 * 10 ** 9)
        self.assertEqual(cm.MAX_TRANSFER_BYTES, 40 * 10 ** 9)
        self.assertEqual(cm.MAX_KEPT_BYTES, 10 ** 9)

    def test_subset_and_periods(self):
        p = self.plan
        self.assertEqual(len(p['subset']['coins']), 20)
        self.assertEqual(len(p['subset']['months']), 35)
        self.assertEqual(p['subset']['months'][0], '2024-01')
        self.assertEqual(p['subset']['months'][-1], '2026-11')
        self.assertLessEqual(p['subset']['expected_total_bytes'], cm.MAX_TRANSFER_BYTES)
        self.assertEqual(sum(sum(c['expected_bytes']) for c in p['subset']['coins']), p['subset']['expected_total_bytes'])
        syms = [c['symbol'] for c in p['subset']['coins']]
        self.assertNotIn('BTCUSDT', syms)
        self.assertNotIn('ETHUSDT', syms)
        sizing = json.loads((cm.ROOT / 'docs' / 'dev-031-sizing.json').read_text())
        self.assertEqual(syms, sizing['cheapest_order'][:20])
        ins = ev.mondays(p['periods']['in_sample']['first_rebalance'], p['periods']['in_sample']['last_rebalance'])
        tst = ev.mondays(p['periods']['test']['first_rebalance'], p['periods']['test']['last_rebalance'])
        self.assertEqual((len(ins), len(tst)), (59, 89))
        self.assertEqual(len(ins), math.floor(0.4 * (len(ins) + len(tst))))
        self.assertEqual(tst[0] - ins[-1], 7 * DAY)

    def test_crlf_checkout_still_verifies(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'plan.json'
            p.write_bytes(cm.PLAN.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
            with mock.patch.object(cm, 'PLAN', p):
                self.assertEqual(cm.load_plan()[1], cm.PLAN_SHA256)
            p.write_bytes(p.read_bytes().replace(b'ALGOUSDT', b'ALGOUSDX'))
            with mock.patch.object(cm, 'PLAN', p), self.assertRaises(SystemExit):
                cm.load_plan()

    def test_hash_mismatch_refused(self):
        with mock.patch.object(cm, 'PLAN_SHA256', '0' * 64):
            with self.assertRaises(SystemExit):
                cm.load_plan()


# ---------------------------------------------------------------- parsing

class ParseTests(unittest.TestCase):
    def test_sides_hours_and_no_threshold_without_history(self):
        t0 = ms(2024, 1, 5)
        rows = [(10.0, 1.0, t0 + 1, False), (10.0, 100.0, t0 + 2, True), (20.0, 50.0, t0 + HOUR + 5, False),
                (21.0, 1.0, t0 + HOUR + 9, True)]
        res = ag.parse_month(io.StringIO(csv_text(rows)), '2024-01', {})
        h0, h1 = res['hourly'][t0], res['hourly'][t0 + HOUR]
        F = ev.F
        self.assertEqual(res['rows'], 4)
        self.assertAlmostEqual(h0[F['all_buy']], 10.0)
        self.assertAlmostEqual(h0[F['all_sell']], 1000.0)
        self.assertEqual(h0[F['large_sell']], 0.0)               # no prior days -> no threshold -> nothing large
        self.assertIsNone(h0[F['threshold']])
        self.assertEqual((h1[F['first_price']], h1[F['last_price']]), (20.0, 21.0))

    def test_threshold_is_point_in_time(self):
        # 25 prior days of notional 10 with 1 trade/day at 1e6; day d has only big trades: they must not set d's threshold
        cache = {}
        d0 = ms(2024, 1, 26) // DAY
        for i in range(1, 26):
            cache[d0 - i] = {ag.nbin(10.0): 999, ag.nbin(1e6): 1}
        rows = [(1e6, 1.0, ms(2024, 1, 26, 1), False), (1e3, 1.0, ms(2024, 1, 26, 2), True)]
        res = ag.parse_month(io.StringIO(csv_text(rows)), '2024-01', cache)
        thr = res['thresholds'][d0]
        self.assertTrue(1e6 / 1.03 < thr <= 1e6)
        h = res['hourly'][ms(2024, 1, 26, 1)]
        self.assertAlmostEqual(h[ev.F['large_buy']], 1e6)
        self.assertEqual(res['hourly'][ms(2024, 1, 26, 2)][ev.F['large_sell']], 0.0)
        self.assertIn(d0, cache)                                  # day added for later days

    def test_too_few_prior_days(self):
        cache = {ms(2024, 1, 26) // DAY - i: {ag.nbin(10.0): 10} for i in range(1, 20)}   # 19 < 20
        res = ag.parse_month(io.StringIO(csv_text([(10.0, 1.0, ms(2024, 1, 26), False)])), '2024-01', cache)
        self.assertIsNone(res['thresholds'][ms(2024, 1, 26) // DAY])

    def test_out_of_month_and_out_of_order(self):
        rows = [(1.0, 1.0, ms(2024, 1, 2), False), (1.0, 1.0, ms(2024, 1, 1), False), (1.0, 1.0, ms(2024, 2, 1), False)]
        res = ag.parse_month(io.StringIO(csv_text(rows)), '2024-01', {})
        self.assertEqual((res['rows'], res['out_of_order'], res['out_of_month']), (2, 1, 1))

    def test_threshold_top_fraction(self):
        thr = ag.threshold_from_hists([{ag.nbin(1.0): 9990, ag.nbin(1e6): 10}])
        self.assertTrue(1e6 / 1.03 < thr <= 1e6)
        self.assertIsNone(ag.threshold_from_hists([]))

    def test_btc_klines_ms_and_us(self):
        o = ag.parse_btc_klines(io.StringIO(f'open_time,open\n{ms(2024, 1, 1)},42000.5,x\n{ms(2025, 1, 1) * 1000},90000,x\n'))
        self.assertEqual(o, {'2024-01-01': 42000.5, '2025-01-01': 90000.0})


# ---------------------------------------------------------------- collector

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / 'dev031'
        self.free = mock.patch.object(cm, 'free_bytes', return_value=100 * 10 ** 9)
        self.free.start()

    def tearDown(self):
        self.free.stop()
        self.tmp.cleanup()

    def col(self, plan, sess, **kw):
        return ag.Collector(self.out, plan, sess=sess, log=lambda m: None, **kw)

    def test_stream_delete_checkpoint_resume_and_status(self):
        plan = mini_plan(coins=('AUSDT', 'BUSDT'))
        sess = FakeSession(blobs_for(plan, skip={('BUSDT', '2024-03')}))
        c = self.col(plan, sess)
        self.assertIsNone(c.run())
        self.assertEqual(list(c.tmp.iterdir()), [])                      # raw files deleted
        led = ag.read_ledger(self.out)
        self.assertEqual(len(led), 9)
        self.assertEqual(led['aggtrades:BUSDT:2024-03']['status'], 'MISSING')
        ok = [r for r in led.values() if r['status'] == 'OK']
        self.assertTrue(all(r['checksum_ok'] and len(r['sha256']) == 64 and r['bytes'] > 0 for r in ok))
        # thresholds defined from day 21 of January and carried into February / March from earlier months
        jan = json.loads((self.out / 'agg' / 'AUSDT' / '2024-01.json').read_text())
        mar = json.loads((self.out / 'agg' / 'AUSDT' / '2024-03.json').read_text())
        self.assertIsNone(jan['thresholds']['2024-01-20'])
        self.assertIsNotNone(jan['thresholds']['2024-01-21'])
        self.assertTrue(all(v is not None for v in mar['thresholds'].values()))
        big = [r for r in mar['hourly'] if r[ev.F['n_large_buy']] + r[ev.F['n_large_sell']] > 0]
        self.assertTrue(big)
        btc = json.loads((self.out / 'btc' / '2024-02.json').read_text())
        self.assertEqual(btc['open_by_date'], {'2024-02-01': 100.0})
        st = ag.collection_status(self.out, plan)
        self.assertTrue(st['complete'])
        self.assertEqual((st['items_ok'], st['items_missing']), (8, 1))
        self.assertGreater(st['bytes_transferred'], 0)
        self.assertLess(st['kept_bytes'], cm.MAX_KEPT_BYTES)
        n = len(sess.calls)
        c2 = self.col(plan, sess)
        self.assertIsNone(c2.run())                                      # resume: nothing redone
        self.assertEqual(len(sess.calls), n)
        self.assertEqual(c2.state['bytes_transferred'], st['bytes_transferred'])
        self.assertEqual(len(c2.state['runs']), 2)

    def test_disk_guard_stops_before_any_download(self):
        plan = mini_plan()
        sess = FakeSession(blobs_for(plan))
        with mock.patch.object(cm, 'free_bytes', return_value=cm.MIN_FREE_BYTES - 1):
            stop = self.col(plan, sess).run()
        self.assertIn('disk guard', stop)
        self.assertEqual(sess.calls, [])

    def test_disk_guard_midway_keeps_aggregates(self):
        plan = mini_plan()
        sess = FakeSession(blobs_for(plan))
        vals = iter([100 * 10 ** 9] * 12 + [cm.MIN_FREE_BYTES - 1] * 100)
        with mock.patch.object(cm, 'free_bytes', side_effect=lambda *a: next(vals)):
            stop = self.col(plan, sess).run()
        self.assertIn('disk guard', stop)
        st = ag.collection_status(self.out, plan)
        self.assertFalse(st['complete'])
        self.assertGreater(st['items_ok'], 0)
        self.assertEqual(list((self.out / 'tmp_raw').iterdir()), [])

    def test_transfer_cap_uses_expected_size(self):
        plan = mini_plan(eb=10 ** 9)
        sess = FakeSession(blobs_for(plan))
        c = self.col(plan, sess)
        c.state['bytes_transferred'] = cm.MAX_TRANSFER_BYTES - 5 * 10 ** 8
        stop = c.run()
        self.assertIn('transfer cap', stop)
        self.assertFalse(any('aggTrades' in u for u in sess.calls))      # BTC klines (tiny) done, no aggTrades started

    def test_kept_cap(self):
        plan = mini_plan()
        sess = FakeSession(blobs_for(plan))
        with mock.patch.object(cm, 'MAX_KEPT_BYTES', 0):
            self.out.mkdir(parents=True)
            (self.out / 'x').write_text('x')
            stop = self.col(plan, sess).run()
        self.assertIn('kept-data cap', stop)

    def test_stop_request_and_time_budget(self):
        plan = mini_plan()
        sess = FakeSession(blobs_for(plan))
        self.out.mkdir(parents=True)
        (self.out / 'STOP').write_text('')
        self.assertEqual(self.col(plan, sess).run(), 'stop requested')
        self.assertFalse((self.out / 'STOP').exists())
        self.assertEqual(self.col(plan, sess, deadline=0.5).run(), 'time budget reached')
        self.assertEqual(sess.calls, [])

    def test_checksum_mismatch_refused_and_deleted(self):
        plan = mini_plan()
        sess = FakeSession(blobs_for(plan), tamper=True)
        c = self.col(plan, sess)
        with self.assertRaises(ValueError):
            c.run()
        self.assertEqual(list(c.tmp.iterdir()), [])
        self.assertEqual(ag.read_ledger(self.out), {})
        self.assertFalse((self.out / 'btc').exists())

    def test_cli_status_and_lock(self):
        with mock.patch('sys.stdout', new=io.StringIO()) as so:
            self.assertEqual(ag.main(['--out', str(self.out), '--status']), 0)
        st = json.loads(so.getvalue())
        self.assertEqual(st['items_total'], 35 + 20 * 35)
        self.assertFalse(st['complete'])
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / 'COLLECT.lock').write_text('1')
        with mock.patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(ag.main(['--out', str(self.out)]), 2)


# ---------------------------------------------------------------- test runner (synthetic data only)

def synth_plan(n=12):
    months = ['2024-01', '2024-02', '2024-03', '2024-04']
    return dict(id='PR-SYNTH', subset=dict(months=months, coins=[
        dict(symbol=f'C{i:02d}USDT', listing_first_aggtrades='2020-01-01', expected_bytes=[1] * 4) for i in range(n)]),
        periods=dict(in_sample=dict(first_rebalance='2024-01-15T00:00:00Z', last_rebalance='2024-02-12T00:00:00Z'),
                     test=dict(first_rebalance='2024-02-19T00:00:00Z', last_rebalance='2024-04-22T00:00:00Z'),
                     test_halves=dict(first=['2024-02-19T00:00:00Z', '2024-03-18T00:00:00Z'],
                                      second=['2024-03-25T00:00:00Z', '2024-04-22T00:00:00Z'])))


def write_synth(out, plan, informative=True, seed=3):
    """Hourly aggregates where the previous week's net large buying u predicts the next week's return 5% * u."""
    rnd = random.Random(seed)
    lo, hi = ms(2024, 1, 1), ms(2024, 5, 1)
    weeks = list(range(lo, hi, 7 * DAY))
    for c in plan['subset']['coins']:
        u = {w: rnd.random() for w in weeks}
        price, hours = 100.0, {}
        for w in weeks:
            nxt = u.get(w + 7 * DAY, rnd.random())          # flow this week = signal for next week
            r = 0.05 * u[w] - 0.025 if informative else rnd.uniform(-0.03, 0.03)
            if w == weeks[0]:
                r = 0.0
            for k in range(168):
                h = w + k * HOUR
                if h >= hi:
                    break
                p = price * (1 + r * k / 168)
                hours[h] = [h, 1000.0, 1000.0, 10, 10, 1000.0 * nxt, 0.0, 1, 0, p, p, 1.0]
            price *= 1 + r
        for ym in plan['subset']['months']:
            y, m = map(int, ym.split('-'))
            a, b = ms(y, m, 1), ms(y + (m == 12), m % 12 + 1, 1)
            ag.write_json_atomic(Path(out) / 'agg' / c['symbol'] / f'{ym}.json',
                                 dict(hourly=[hours[h] for h in sorted(hours) if a <= h < b]))
    d, opens = date(2024, 1, 1), {}
    while d < date(2024, 5, 1):
        opens[d.isoformat()] = 40000.0 * (1 + 0.001 * (d - date(2024, 1, 1)).days)
        d += timedelta(days=1)
    for ym in plan['subset']['months']:
        ag.write_json_atomic(Path(out) / 'btc' / f'{ym}.json',
                             dict(open_by_date={k: v for k, v in opens.items() if k.startswith(ym)}))
    with open(Path(out) / 'ledger.jsonl', 'w') as fh:
        for kind, sym, ym, _ in ag.plan_items(plan):
            fh.write(json.dumps(dict(key=ag.item_key(kind, sym, ym), status='OK')) + '\n')


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_signal_window_and_definedness(self):
        t = ms(2024, 2, 5)
        hours = {t - i * HOUR: [t - i * HOUR, 50.0, 50.0, 1, 1, 30.0, 10.0, 1, 1, 1.0, 1.0, 5.0] for i in range(1, 169)}
        hours[t] = [t, 1e9, 0.0, 1, 0, 1e9, 0.0, 1, 0, 1.0, 1.0, 5.0]          # at t: must be ignored
        self.assertAlmostEqual(ev.signal_w(hours, t), 0.2)
        for i in range(1, 10):
            del hours[t - i * HOUR]                                               # 159 hours left
        self.assertIsNone(ev.signal_w(hours, t))
        hours2 = {t - i * HOUR: [0, 1.0, 1.0, 1, 1, 0.0, 0.0, 0, 0, 1.0, 1.0, None if i == 3 else 5.0] for i in range(1, 169)}
        self.assertIsNone(ev.signal_w(hours2, t))

    def test_entry_exit_fallback(self):
        t = ms(2024, 2, 5)
        hours = {t + 2 * HOUR: [0, 0, 0, 0, 0, 0, 0, 0, 0, 11.0, 12.0, 1.0], t + 100 * HOUR: [0, 0, 0, 0, 0, 0, 0, 0, 0, 13.0, 14.0, 1.0]}
        self.assertEqual(ev.entry(hours, t), 11.0)
        self.assertEqual(ev.exit_price(hours, t), (14.0, True))
        self.assertIsNone(ev.entry({}, t))

    def test_informative_synthetic_passes_history(self):
        plan = synth_plan()
        write_synth(self.out, plan, informative=True)
        res, weekly = ev.evaluate(self.out, plan, 'test')
        b = res['by_cost']['0.5%']
        self.assertEqual(res['weeks'], 10)
        self.assertEqual(res['mean_top_k'], 3)
        self.assertEqual(res['cash_weeks'], 0)
        self.assertGreater(b['mean_weekly_spread'], 0.005)
        self.assertGreater(b['spread_ci95'][0], 0)
        self.assertTrue(res['criteria']['C1'] and res['criteria']['C3'])
        self.assertEqual(res['criteria']['C6'], 'PENDING')
        self.assertEqual(b['halves_weeks'], [5, 5])
        self.assertGreater(res['by_cost']['0.2%']['mean_weekly_spread'], res['by_cost']['1.0%']['mean_weekly_spread'])
        self.assertIn('sharpe_by_year', res['pb1'])
        self.assertEqual(len(weekly), 10)
        ins, _ = ev.evaluate(self.out, plan, 'insample')
        self.assertNotIn('criteria', ins)

    def test_uninformative_synthetic_fails(self):
        plan = synth_plan()
        write_synth(self.out, plan, informative=False)
        res, _ = ev.evaluate(self.out, plan, 'test')
        self.assertEqual(res['final_verdict'], 'FAIL')

    def test_min_eligible_cash(self):
        plan = synth_plan(n=9)
        write_synth(self.out, plan)
        res, _ = ev.evaluate(self.out, plan, 'test')
        self.assertEqual(res['cash_weeks'], res['weeks'])
        self.assertEqual(res['by_cost']['0.5%']['mean_weekly_spread'], 0.0)

    def test_refuses_incomplete_collection_and_rerun(self):
        plan = synth_plan()
        with self.assertRaises(SystemExit):
            ev.preflight(self.out, plan, 'test')                                  # nothing collected
        write_synth(self.out, plan)
        st, lock = ev.preflight(self.out, plan, 'test')
        self.assertTrue(st['complete'])
        lock.write_text('x')
        with self.assertRaises(SystemExit):
            ev.preflight(self.out, plan, 'test')

    def test_cli_refuses_on_real_plan_without_collection(self):
        with self.assertRaises(SystemExit) as cmx:
            ev.main(['insample', '--out', str(self.out), '--docs', str(self.out)])
        self.assertIn('collection incomplete', str(cmx.exception))
        self.assertFalse((self.out / 'INSAMPLE_RUN.lock').exists())

    def test_cli_refuses_on_hash_mismatch(self):
        with mock.patch.object(cm, 'PLAN_SHA256', 'f' * 64):
            with self.assertRaises(SystemExit) as cmx:
                ev.main(['test', '--out', str(self.out), '--docs', str(self.out)])
        self.assertIn('SHA-256', str(cmx.exception))


class SizingTests(unittest.TestCase):
    def test_fit_and_project(self):
        a, b = pj.fit([dict(bytes=0, seconds=2.0), dict(bytes=10 ** 6, seconds=2.5), dict(bytes=2 * 10 ** 6, seconds=3.0)])
        self.assertAlmostEqual(a, 2.0)
        self.assertAlmostEqual(b, 0.5e-6)

    def test_universe_excludes_btc_eth(self):
        syms = [s for s, _ in cm.universe()]
        self.assertNotIn('BTCUSDT', syms)
        self.assertNotIn('ETHUSDT', syms)


if __name__ == '__main__':
    unittest.main()
