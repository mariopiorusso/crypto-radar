"""DEV-031 step 1 sizing: HEAD requests only for sizes (monthly aggTrades Content-Length as the proxy for the
sum of that month's daily files), plus 3 end-to-end timed sample daily files dated 2023-12 (outside the
2024-01..2026-11 study window; timing only, no flow statistic is computed or kept).

Writes data/dev031/sizing.json and docs/dev-031-sizing.json (summary)."""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from . import aggregate as ag
from . import common as cm

FIRST_YM, LAST_YM = '2024-01', '2026-11'
SAMPLES = [('SOLUSDT', date(2023, 12, 13)), ('LINKUSDT', date(2023, 12, 13)), ('AAVEUSDT', date(2023, 12, 13))]


def head_sizes(coins):
    sess = cm.session()
    jobs = [(s, ym) for s, _ in coins for ym in cm.months(FIRST_YM, LAST_YM)]

    def one(job):
        s, ym = job
        for _ in range(3):
            try:
                r = sess.head(cm.monthly_url(s, ym), timeout=30, allow_redirects=True)
                if r.status_code == 404:
                    return s, ym, None
                if r.ok:
                    return s, ym, int(r.headers.get('Content-Length', 0))
            except Exception:
                time.sleep(1)
        return s, ym, -1

    with ThreadPoolExecutor(16) as ex:
        res = list(ex.map(one, jobs))
    out = {}
    for s, ym, n in res:
        out.setdefault(s, {})[ym] = n
    return out


def time_samples():
    out = []
    tmp = cm.DATA / 'sizing_tmp'
    col = ag.Collector(root=tmp, log=lambda m: None)
    for sym, d in SAMPLES:
        t0 = time.time()
        free0 = cm.free_bytes()
        col.process_day(sym, d, {})
        dt = time.time() - t0
        rec = json.loads((tmp / 'ledger.jsonl').read_text().splitlines()[-1])
        out.append(dict(symbol=sym, date=d.isoformat(), seconds=round(dt, 2), bytes=rec.get('bytes'),
                        rows=rec.get('rows'), sha256_ok=rec.get('checksum_ok'), free_before=free0,
                        raw_left=len(list(col.tmp.iterdir()))))
    # discard the sample aggregates: timing only
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    return out


def main():
    coins = cm.universe()
    free0 = cm.free_bytes()
    t0 = time.time()
    sizes = head_sizes(coins)
    head_s = time.time() - t0
    samples = time_samples()
    bps = sum(s['bytes'] for s in samples) / sum(s['seconds'] for s in samples)
    res = dict(free_bytes_at_start=free0, n_coins=len(coins), head_seconds=round(head_s, 1),
               listing={s: (d.isoformat() if d else None) for s, d in coins},
               monthly_sizes=sizes, samples=samples, bytes_per_second_end_to_end=bps)
    (cm.DATA / 'sizing.json').write_text(json.dumps(res, indent=1))
    print(json.dumps(dict(n_coins=len(coins), head_seconds=head_s, samples=samples, bps=bps), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
