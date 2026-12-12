"""DEV-021: data manifest with checksums, built from the download ledgers (data/dev021/dl/*/ledger.jsonl).

Writes
* docs/dev-021-data-manifest.json: per dataset request/status counts, bytes, period range, ledger SHA-256 and a
  digest over the sorted "<path> <sha256>" lines of every VERIFIED file (recomputable from any re-download);
  the aggTrades HEAD-only size measurement that makes H3/H5 NOT_TESTED.
* docs/dev-021-file-checksums.csv: url-relative path and SHA-256 of every VERIFIED klines and fundingRate file.
* data/dev021/metrics-file-checksums.csv (gitignored, ~63k lines): the same for metrics; its SHA-256 and the
  digest are in the manifest.

    python -m research.derivatives_test.manifest
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

DL = Path('data/dev021/dl')
COMMITTED = ('um_klines_5m', 'um_klines_5m_daily', 'um_fundingRate')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(dl=DL, aggtrades_size='data/dev021/aggtrades_size.json'):
    datasets, verified = {}, {}
    for led in sorted(Path(dl).glob('*/ledger.jsonl')):
        recs = {}
        for line in led.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                recs[r['url']] = r
        ds = led.parent.name
        d = dict(ledger=str(led).replace('\\', '/'), ledger_sha256=sha(led), files=len(recs), status={}, bytes=0,
                 symbols=len({r['symbol'] for r in recs.values()}),
                 first_period=min(r['period'] for r in recs.values()),
                 last_period=max(r['period'] for r in recs.values()))
        for r in recs.values():
            d['status'][r['status']] = d['status'].get(r['status'], 0) + 1
            d['bytes'] += r.get('bytes', 0)
        v = sorted((r['url'].split('binance.vision/', 1)[1], r['sha256']) for r in recs.values()
                   if r['status'] == 'VERIFIED')
        d['verified_digest_sha256'] = hashlib.sha256(''.join(f'{p} {s}\n' for p, s in v).encode()).hexdigest()
        datasets[ds], verified[ds] = d, v
    agg = json.loads(Path(aggtrades_size).read_text(encoding='utf-8')) if Path(aggtrades_size).exists() else None
    if agg:
        agg = {k: v for k, v in agg.items() if k != 'by_symbol'}
        agg['method'] = 'HTTP HEAD Content-Length of every daily file the plan needs for H3/H5; nothing downloaded'
    total = sum(d['bytes'] for d in datasets.values())
    manifest = dict(task='DEV-021', source='data.binance.vision (public files), SHA-256 verified against .CHECKSUM',
                    total_downloaded_bytes=total, cap_bytes=50_000_000_000, datasets=datasets,
                    aggtrades_not_downloaded=agg)
    return manifest, verified


def main(argv=None):
    manifest, verified = build()
    rows = [(ds, p, s) for ds in COMMITTED for p, s in verified.get(ds, [])]
    with open('docs/dev-021-file-checksums.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['dataset', 'path', 'sha256'])
        w.writerows(rows)
    mpath = Path('data/dev021/metrics-file-checksums.csv')
    with open(mpath, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['dataset', 'path', 'sha256'])
        w.writerows(('um_metrics', p, s) for p, s in verified.get('um_metrics', []))
    manifest['metrics_checksum_list'] = dict(path=str(mpath).replace('\\', '/'), sha256=sha(mpath),
                                             note='gitignored; regenerate with this script')
    Path('docs/dev-021-data-manifest.json').write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + '\n',
                                                       encoding='utf-8')
    print(json.dumps({k: v for k, v in manifest.items() if k != 'datasets'}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
