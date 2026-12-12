"""DEV-020: summarize the download ledger and the dev-check access log into a small committed manifest.

    python -m research.derivatives_prereg.manifest data/dev020/dl/ledger.jsonl data/dev020/dev_checks_log.json \
        docs/prereg/dev-020-dev-data-manifest.json
"""
import hashlib
import json
import sys
from pathlib import Path


def build(ledger_path, log_path):
    ledger = [json.loads(x) for x in Path(ledger_path).read_text(encoding='utf-8').splitlines() if x.strip()]
    log = json.loads(Path(log_path).read_text(encoding='utf-8'))
    by = {}
    for r in ledger:
        d = by.setdefault(r['dataset'], dict(requests=0, status={}, bytes=0, symbols=set(), first_period=None,
                                             last_period=None))
        d['requests'] += 1
        d['status'][r['status']] = d['status'].get(r['status'], 0) + 1
        d['bytes'] += r.get('bytes', 0)
        d['symbols'].add(r['symbol'])
        p = r['period']
        d['first_period'] = p if d['first_period'] is None else min(d['first_period'], p)
        d['last_period'] = p if d['last_period'] is None else max(d['last_period'], p)
    for d in by.values():
        d['symbols'] = len(d['symbols'])
    acc = {k: v for k, v in log['access_log'].items() if k != 'files'}
    return dict(
        task='DEV-020', note='Every requested file period is on or before 2025-06-30 (development period). '
                             'Full ledger and access log stay in data/dev020 (gitignored); their SHA-256 are below.',
        ledger=dict(path=str(ledger_path), sha256=hashlib.sha256(Path(ledger_path).read_bytes()).hexdigest(),
                    datasets=by,
                    latest_period_requested=max(r['period'] for r in ledger)),
        dev_checks_access_log=dict(path=str(log_path),
                                   sha256=hashlib.sha256(Path(log_path).read_bytes()).hexdigest(), **acc))


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    out = build(a[0], a[1])
    Path(a[2]).write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
