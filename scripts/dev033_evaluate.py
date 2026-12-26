"""DEV-033 forward evaluator for ALERT-HALF vs BTC hold vs VOL-HALF (plan PR-DEV033-v1).

Refuses to run if docs/prereg/dev-033-plan.json differs from the committed SHA-256.

Real evaluation (on or after 2027-06-28, with a later snapshot work dir in the snapshot-002 format):
    python scripts/dev033_evaluate.py <later_workdir> --out docs/dev-033-forward-results.json
Dry run (no verdict; any data, any start day; nothing written unless --out is given):
    python scripts/dev033_evaluate.py <workdir> --dry-run [--start 2026-11-01]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research.vol_alerts import core, series  # noqa: E402

FORWARD_START = '2026-12-27'
MIN_DAYS = 182
MAX_OUTAGE_SHARE = 0.20
WINDOW, Q, MIN_VALID = 60, 0.90, 40
COSTS = {'primary_0.2pct': 0.002, 'sensitivity_0.5pct': 0.005}


def _r(x, k=4):
    return None if x is None else round(x, k)


def evaluate(s: dict, start: str, dry_run: bool) -> dict:
    days_all = s['all_days']
    fwd = [d for d in days_all if d >= start and s['rets'].get(d) is not None]
    alert_sig = {d: s['alerts'].get(d) for d in days_all}   # None before alert history and on outage days
    w_alert = core.exposures(days_all, alert_sig, WINDOW, Q, MIN_VALID)
    w_vol = core.exposures(days_all, s['vol_signal'], WINDOW, Q, MIN_VALID)
    fwd_all = [d for d in days_all if d >= start]
    outage_share = (sum(s['status'][d] != 'up' for d in fwd_all) / len(fwd_all)) if fwd_all else None
    out = {
        'mode': 'DRY_RUN (no verdict)' if dry_run else 'EVALUATION',
        'plan_id': 'PR-DEV033-v1', 'plan_sha256': series.PLAN_SHA256,
        'forward_start': start, 'forward_days_with_return': len(fwd),
        'forward_first_last': [fwd[0], fwd[-1]] if fwd else None,
        'outage_share': _r(outage_share),
        'days_half_exposure': {'ALERT-HALF': sum(w_alert[d] < 1 for d in fwd), 'VOL-HALF': sum(w_vol[d] < 1 for d in fwd)},
        'results': {},
    }
    if len(fwd) < 2:
        out['verdict'] = None if dry_run else 'INSUFFICIENT_DATA'
        return out
    hold = core.perf([s['rets'][d] for d in fwd])
    for name, c in COSTS.items():
        # weights from the day before the forward window start at 1.0 (already holding BTC)
        ra = core.perf(core.backtest(fwd, s['rets'], w_alert, c))
        rv = core.perf(core.backtest(fwd, s['rets'], w_vol, c))
        crit = {
            'C1_sharpe_above_hold': ra['sharpe'] is not None and hold['sharpe'] is not None and ra['sharpe'] > hold['sharpe'],
            'C2_mdd_10pct_shallower': abs(ra['max_drawdown']) <= 0.9 * abs(hold['max_drawdown']),
            'C3_beats_vol_rule': (ra['sharpe'] is not None and rv['sharpe'] is not None and ra['sharpe'] > rv['sharpe']
                                  and abs(ra['max_drawdown']) <= abs(rv['max_drawdown'])),
        }
        out['results'][name] = {
            'BTC_hold': {k: _r(v) for k, v in hold.items()},
            'ALERT-HALF': {k: _r(v) for k, v in ra.items()},
            'VOL-HALF': {k: _r(v) for k, v in rv.items()},
            'criteria': crit, 'all_pass': all(crit.values()),
        }
    if dry_run:
        out['verdict'] = None
    elif len(fwd) < MIN_DAYS or (outage_share or 0) > MAX_OUTAGE_SHARE:
        out['verdict'] = 'INSUFFICIENT_DATA'
    else:
        out['verdict'] = 'PASS' if out['results']['primary_0.2pct']['all_pass'] else 'FAIL'
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('workdir')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--start', help='dry-run only: override the forward start day')
    ap.add_argument('--out')
    ap.add_argument('--plan', default=str(series.PLAN))
    a = ap.parse_args(argv)
    try:
        series.check_plan(a.plan)
    except series.PlanHashError as e:
        print(f'REFUSED: {e}', file=sys.stderr)
        return 2
    if a.start and not a.dry_run:
        print('REFUSED: --start is allowed only with --dry-run', file=sys.stderr)
        return 2
    s = series.build(*series.load_workdir(a.workdir))
    res = evaluate(s, a.start or FORWARD_START, a.dry_run)
    text = json.dumps(res, indent=1)
    if a.out:
        pathlib.Path(a.out).write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
