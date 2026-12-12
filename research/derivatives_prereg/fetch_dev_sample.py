"""DEV-020: fetch the development-period sample used for the feature checks.

Every request is for a file dated on or before DEV_LAST_FILE (2025-06-30), the last day of the
pre-registered development period. Test-period files (2025-07-08 onwards) are never requested; the
embargo week is not requested either. The downloader's ledger (data/dev020/dl/ledger.jsonl) is the manifest.

    python -m research.derivatives_prereg.fetch_dev_sample
"""
import sys
from datetime import date

from scripts import public_history_download as dl

from .dev_checks import DEV_LAST_FILE, load_universe

OUT = 'data/dev020/dl'
MAX_BYTES = 200_000_000  # well inside the 2 GB research ceiling

# (dataset, start, end, symbols-or-None for the whole universe)
JOBS = [
    ('um_fundingRate', '2024-07-01', '2025-06-30', None),
    ('um_metrics', '2025-06-27', '2025-06-30', None),
    ('um_aggTrades', '2025-06-23', '2025-06-30', ['STXUSDT', 'AAVEUSDT', 'ARBUSDT']),
]


def main(argv=None):
    only = set((argv if argv is not None else sys.argv[1:]))  # optional dataset names to run
    universe = load_universe()
    # urllib cannot send the non-ASCII symbol; it stays in the plan universe, only the dev sample skips it.
    ascii_syms = [u['symbol'] for u in universe if u['symbol'].isascii()]
    rc = 0
    for dataset, start, end, syms in JOBS:
        if only and dataset not in only:
            continue
        if date.fromisoformat(end) > DEV_LAST_FILE:
            raise SystemExit(f'refusing {dataset}: {end} is after the development period')
        argv = ['--dataset', dataset, '--symbols', *(syms or ascii_syms), '--start', start, '--end', end,
                '--out-dir', OUT, '--max-bytes', str(MAX_BYTES)]
        print(dataset, start, end, flush=True)
        rc = max(rc, dl.main(argv))
    return rc


if __name__ == '__main__':
    sys.exit(main())
