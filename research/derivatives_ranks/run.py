"""DEV-022 runner for the frozen plan PR-DEV022-v1 (docs/prereg/dev-022-plan.json).

    python -m research.derivatives_ranks.run dev              # development 2024-01-01 .. 2025-06-23 rebalances
    python -m research.derivatives_ranks.run test             # test period, ONCE (refuses if data/dev022/TEST_RUN.lock exists)
    python -m research.derivatives_ranks.run test --resume    # only to finish an interrupted run (same plan hash)
    python -m research.derivatives_ranks.run holdout          # forward holdout: PENDING until its data exist
    python -m research.derivatives_ranks.run manifest         # data manifest + checksums from the per-coin caches

Source data: DEV-021 ledgers under DEV022_SOURCE_DL (default ../dev-021-a1/data/dev021/dl), read-only.
Outputs: data/dev022/ (gitignored) and docs/dev-022-*.json. Each coin's extraction and each signal's result is
written to disk as soon as it is computed.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from research.derivatives_prereg import dev_checks as dc

from . import portfolio as pf
from . import signals as sg

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-022-plan.json'
PLAN_SHA256 = 'b42f46696cd268cb7f259196737e64f260b5d409715c2922f6d27f92f17d34f2'
SOURCE_DL = Path(os.environ.get('DEV022_SOURCE_DL', str(ROOT.parent / 'dev-021-a1' / 'data' / 'dev021' / 'dl')))
OUT = ROOT / 'data' / 'dev022'
LOCK = OUT / 'TEST_RUN.lock'
DOCS = ROOT / 'docs'


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def verify_plan():
    digest = hashlib.sha256(PLAN.read_bytes()).hexdigest()
    if digest != PLAN_SHA256:
        raise SystemExit(f'plan SHA-256 mismatch: {digest} != {PLAN_SHA256}')
    return json.loads(PLAN.read_text(encoding='utf-8')), digest


def log(msg, path):
    line = f'{now()} {msg}'
    print(line.encode('ascii', 'backslashreplace').decode('ascii'), flush=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=1, default=str), encoding='utf-8')
    tmp.replace(path)


def extract(phase, period, logpath):
    """Per-coin records for the period's rebalance times, cached per coin (incremental, resumable)."""
    universe = dc.load_universe()
    times = sg.mondays(period['first_rebalance'], period['last_rebalance'])
    led = sg.ledger(SOURCE_DL)
    cache = OUT / 'cache' / phase
    recs, files = {}, []
    for n, u in enumerate(universe, 1):
        c, s = u['coin_id'], u['symbol']
        p = cache / f'{c}.json'
        if p.exists():
            obj = json.loads(p.read_text(encoding='utf-8'))
            if obj['times'] != times or obj['data_before'] != period['data_before']:
                raise SystemExit(f'cache {p} does not match this period')
        else:
            t0 = time.time()
            r, used = sg.extract_coin(SOURCE_DL, led, s, period['data_before'], times)
            obj = dict(coin_id=c, symbol=s, data_before=period['data_before'], times=times, records=r, files=used)
            write_json(p, obj)
            log(f'{phase} {n}/{len(universe)} {c} ({s}): {len(used)} files, {time.time() - t0:.1f}s', logpath)
        recs[c] = obj['records']
        files.extend(obj['files'])
    return universe, times, recs, files


def halves_ts(plan):
    h = plan['periods']['test_halves']
    return [(sg.ts(h['first'][0]), sg.ts(h['first'][1])), (sg.ts(h['second'][0]), sg.ts(h['second'][1]))]


def run_period(phase, plan, digest, period, halves, partial_prefix, logpath):
    universe, times, recs, files = extract(phase, period, logpath)
    results, weekly = {}, {}
    for s in sg.SIGNALS:
        res, wk = pf.evaluate_signal(recs, recs['bitcoin'], times, s, halves)
        results[s], weekly[s] = res, wk
        write_json(OUT / f'{partial_prefix}_{s}.json', dict(plan_sha256=digest, result=res, weekly=wk))
        b = res['by_cost']['0.5%']
        log(f'{phase} {s}: spread {b["mean_weekly_spread"]:+.5f}/wk CI {b["spread_ci95"]} p {b["p_one_sided"]:.4f}',
            logpath)
    pvals = {s: results[s]['by_cost']['0.5%']['p_one_sided'] for s in sg.SIGNALS}
    holm = pf.holm_adjusted(pvals)
    verdicts = {}
    for s in sg.SIGNALS:
        c, hist, final = pf.criteria(results[s], holm[s])
        verdicts[s] = dict(criteria=c, holm_p=holm[s], history_verdict=hist, verdict=final)
    coverage = {c: sum(1 for i in range(len(times)) if c in pf.eligible(recs, i)) for c in recs}
    return dict(plan_id=plan['id'], plan_sha256=digest, rebalances=len(times),
                first_rebalance=sg.iso(times[0]), last_rebalance=sg.iso(times[-1]),
                data_before=period['data_before'], source_dl=str(SOURCE_DL), files_read=len(files),
                bytes_read=sum(f['bytes'] for f in files), universe=len(universe),
                weeks_eligible_per_coin=coverage, results=results, holm=holm, verdicts=verdicts), weekly


def run_dev(a):
    plan, digest = verify_plan()
    logpath = OUT / 'dev_run.log'
    OUT.mkdir(parents=True, exist_ok=True)
    log(f'dev start, plan {digest}', logpath)
    out, weekly = run_period('dev', plan, digest, plan['periods']['development'], None, 'dev_partial', logpath)
    out.update(task='DEV-022', phase='development (diagnostics only)', started_note='halves not applicable')
    write_json(OUT / 'dev_weekly.json', weekly)
    write_json(DOCS / 'dev-022-dev-results.json', out)
    log('dev done', logpath)


def run_test(a):
    plan, digest = verify_plan()
    OUT.mkdir(parents=True, exist_ok=True)
    if LOCK.exists():
        lk = json.loads(LOCK.read_text(encoding='utf-8'))
        if not a.resume or 'finished_utc' in lk or lk.get('plan_sha256') != digest:
            raise SystemExit(f'REFUSED: the test period was already run ({LOCK} exists); the plan forbids a rerun')
        lk.setdefault('resumed_utc', []).append(now())
    else:
        if a.resume:
            raise SystemExit('nothing to resume')
        lk = dict(started_utc=now(), plan_sha256=digest)
    write_json(LOCK, lk)
    logpath = OUT / 'test_run.log'
    log(f'test start, plan {digest}', logpath)
    out, weekly = run_period('test', plan, digest, plan['periods']['test'], halves_ts(plan), 'test_partial', logpath)
    out.update(task='DEV-022', phase='test (run once)', lock=lk,
               holdout=dict(status='PENDING', reason='holdout weeks 2026-12-07 .. 2027-02-22 need data to '
                                                     '2027-03-01, not yet published'))
    write_json(OUT / 'test_weekly.json', weekly)
    write_json(DOCS / 'dev-022-test-results.json', out)
    lk['finished_utc'] = now()
    write_json(LOCK, lk)
    log('test done', logpath)


def run_holdout(a):
    plan, digest = verify_plan()
    ho = plan['periods']['forward_holdout']
    today = datetime.now(timezone.utc).timestamp()
    if today < sg.ts(ho['data_before']):
        print(json.dumps(dict(status='PENDING', today=now(), needs_data_before=ho['data_before'],
                              note='history verdicts stand; C6 is PENDING')))
        return
    raise SystemExit('holdout data window has passed: fetch the holdout files (<= 200 MB, no aggTrades) and '
                     'extend this runner under the same plan; not implemented before the data exist')


def run_manifest(a):
    plan, digest = verify_plan()
    files = {}
    for phase in ('dev', 'test'):
        for p in sorted((OUT / 'cache' / phase).glob('*.json')):
            for f in json.loads(p.read_text(encoding='utf-8'))['files']:
                files[f['path']] = f
    rows = sorted(files.values(), key=lambda f: (f['dataset'], f['symbol'], f['period']))
    by = {}
    for f in rows:
        d = by.setdefault(f['dataset'], dict(files=0, bytes=0, first=f['period'], last=f['period']))
        d['files'] += 1
        d['bytes'] += f['bytes']
        d['first'], d['last'] = min(d['first'], f['period']), max(d['last'], f['period'])

    def csv_bytes(sel):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator='\n')
        w.writerow(['dataset', 'symbol', 'period', 'bytes', 'sha256', 'path'])
        for f in sel:
            w.writerow([f['dataset'], f['symbol'], f['period'], f['bytes'], f['sha256'], f['path'].replace('\\', '/')])
        return buf.getvalue().encode('utf-8')

    small = csv_bytes([f for f in rows if f['dataset'] != 'um_metrics'])
    mets = csv_bytes([f for f in rows if f['dataset'] == 'um_metrics'])
    (DOCS / 'dev-022-file-checksums.csv').write_bytes(small)
    (OUT / 'metrics-file-checksums.csv').write_bytes(mets)
    man = dict(task='DEV-022', plan_id=plan['id'], plan_sha256=digest, written_utc=now(),
               source='DEV-021 download ledgers, read in place read-only: ' + str(SOURCE_DL),
               verification='every file SHA-256 hashed on read and equal to its DEV-021 ledger SHA-256 '
                            '(ledger hashes were verified against Binance .CHECKSUM files by DEV-021)',
               datasets=by, total_files=len(rows), total_bytes=sum(f['bytes'] for f in rows),
               new_downloads=dict(files=0, bytes=0, note='none: the holdout is PENDING; no aggTrades'),
               checksum_lists={
                   'docs/dev-022-file-checksums.csv': dict(rows=small.count(b'\n') - 1,
                                                           sha256=hashlib.sha256(small).hexdigest()),
                   'data/dev022/metrics-file-checksums.csv (gitignored)': dict(
                       rows=mets.count(b'\n') - 1, sha256=hashlib.sha256(mets).hexdigest())})
    write_json(DOCS / 'dev-022-data-manifest.json', man)
    print(json.dumps({k: man[k] for k in ('total_files', 'total_bytes', 'datasets')}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['dev', 'test', 'holdout', 'manifest'])
    ap.add_argument('--resume', action='store_true')
    a = ap.parse_args(argv)
    dict(dev=run_dev, test=run_test, holdout=run_holdout, manifest=run_manifest)[a.mode](a)


if __name__ == '__main__':
    sys.exit(main())
