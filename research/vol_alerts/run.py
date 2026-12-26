"""DEV-033 descriptive run: does A(t-1) improve an out-of-sample forecast of log RV(t) over HAR(1,7,30)?
Refuses to run if the plan hash differs.
Usage: python -m research.vol_alerts.run <workdir>   -> docs/dev-033-descriptive.json
"""
from __future__ import annotations

import json
import statistics as st
import sys

from research.vol_alerts import core, series

TEST_FRAC, BLOCK, REPS, SEED = 1 / 3, 5, 2000, 33


def corr(a, b):
    ma, mb = st.mean(a), st.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return num / den if den else None


def describe(s, rv_key):
    rows = core.build_rows(s['all_days'], s[rv_key], s['alerts'])
    res = core.forecast_comparison(rows, TEST_FRAC, BLOCK, REPS, SEED)
    # context only: raw correlation of log(1+A(t-1)) with log RV(t), and with the baseline residual (all rows)
    res['corr_alert_vs_logrv_all_rows'] = round(corr([r['alert'] for r in rows], [r['y'] for r in rows]), 3)
    bb = core.ols([r['base'] for r in rows], [r['y'] for r in rows])
    resid = [r['y'] - p for r, p in zip(rows, core.predict(bb, [r['base'] for r in rows]))]
    res['corr_alert_vs_har_residual_all_rows'] = round(corr([r['alert'] for r in rows], resid), 3)
    return res


def main(argv=None):
    wd = (argv or sys.argv[1:])[0]
    sha = series.check_plan()
    s = series.build(*series.load_workdir(wd))
    outages = [d for d in s['days'] if s['status'][d] != 'up']
    a = [v for v in s['alerts'].values() if v is not None]
    out = {
        'plan_id': 'PR-DEV033-v1', 'plan_sha256': sha,
        'label': 'DESCRIPTIVE ONLY - about 11 weeks of scanner history (2026-09-22 to 2026-12-08); not a financial verdict.',
        'alert_days': [s['days'][0], s['days'][-1]], 'n_alert_days': len(s['days']),
        'outage_days_in_alert_window': outages,
        'alert_count_stats': {'mean': round(st.mean(a), 2), 'median': st.median(a), 'min': min(a), 'max': max(a)},
        'ew50_members': s['ew_members'],
        'settings': {'test_frac': '1/3 (last rows)', 'bootstrap': f'moving block {BLOCK} d, {REPS} reps, seed {SEED}'},
        'BTC': describe(s, 'rv_btc'),
        'EW50': describe(s, 'rv_ew'),
    }
    out['decision'] = ('KEEP forward test: alert count improved the BTC forecast' if out['BTC']['improves'] else
                       'DROP forward test (recommended): alert count did not improve the BTC volatility forecast '
                       'over the 1/7/30-day realised-volatility baseline')
    (series.ROOT / 'docs' / 'dev-033-descriptive.json').write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
