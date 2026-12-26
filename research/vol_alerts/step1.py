"""DEV-033 step 1 (before the plan): daily market/news alert counts and scanner outage days.
Reads the snapshot work dir read-only; relates nothing to volatility or returns.
Usage: python -m research.vol_alerts.step1 <workdir>   -> docs/dev-033-step1-alert-counts.json
"""
from __future__ import annotations

import json
import pathlib
import pickle
import sys

from research.vol_alerts import core

ROOT = pathlib.Path(__file__).resolve().parents[2]


def main(argv=None):
    w = pathlib.Path((argv or sys.argv[1:])[0])
    episodes = json.loads((w / 'episodes.json').read_text(encoding='utf-8'))
    with (w / 'paths.pkl').open('rb') as f:
        paths = pickle.load(f)
    counts = core.alert_counts(episodes)
    cov = core.scan_coverage([t for t, _ in paths['bitcoin']])
    first, last = min(counts), max(counts)
    days = core.day_range(first, last)
    rows = []
    for d in days:
        c = counts.get(d, {'market': 0, 'news': 0, 'total': 0})
        v = cov.get(d, {'hours_covered': 0, 'scans': 0, 'max_gap_h': None})
        rows.append({'day': d, **c, **v})
    out = {
        'snapshot': 'CRADAR-SNAPSHOT-002 (cutoff 2026-12-09T16:24:31Z), work dir files episodes.json and paths.pkl',
        'n_episodes': len(episodes),
        'alert_days_first_last': [first, last],
        'note': 'Counts only; scan coverage = distinct UTC hours with a bitcoin observation (BTC is priced on every scan).',
        'hours_covered_histogram': {str(k): sum(r['hours_covered'] == k for r in rows) for k in range(25)},
        'days': rows,
    }
    (ROOT / 'docs' / 'dev-033-step1-alert-counts.json').write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print({k: v for k, v in out.items() if k != 'days'})
    for r in rows:
        if r['hours_covered'] < 24:
            print(r)


if __name__ == '__main__':
    main()
