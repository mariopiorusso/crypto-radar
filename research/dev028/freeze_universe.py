"""DEV-028: freeze the collector universe (one-off; re-running reproduces research/dev028/universe.json).

Universe = the DEV-021 plan universe: coins mapped to a Binance USD-M USDT perpetual, stablecoins excluded
(research.derivatives_prereg.dev_checks.load_universe over docs/dev-019-universe-coverage.csv), i.e. the 73 symbols
counted in docs/dev-021-data-manifest.json. New listings are never added automatically.

    python -m research.dev028.freeze_universe
"""
import hashlib
import json
from pathlib import Path

from research.derivatives_prereg import dev_checks as dc

OUT = Path(__file__).with_name('universe.json')


def build():
    u = sorted(dc.load_universe(), key=lambda r: r['symbol'])
    src = Path(dc.COVERAGE_CSV).read_bytes()
    return dict(
        task='DEV-028', frozen_on='2026-12-19',
        source=('DEV-021 plan universe: research/derivatives_prereg/dev_checks.load_universe() over '
                'docs/dev-019-universe-coverage.csv (binance_um_status == MAPPED, stablecoins excluded); '
                'same symbol count as docs/dev-021-data-manifest.json'),
        source_csv_sha256=hashlib.sha256(src).hexdigest(),
        note=('Frozen list. New Binance listings are NOT added automatically. A delisted symbol stays in the list '
              'and produces zero-activity rows (its hours are still covered by the connection).'),
        coins=[dict(coin_id=r['coin_id'], symbol=r['symbol']) for r in u],
        symbols=sorted({r['symbol'] for r in u}),
    )


if __name__ == '__main__':
    d = build()
    OUT.write_text(json.dumps(d, indent=1) + '\n', encoding='utf-8')
    print(len(d['coins']), 'coins,', len(d['symbols']), 'symbols ->', OUT)
