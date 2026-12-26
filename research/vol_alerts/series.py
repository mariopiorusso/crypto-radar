"""Build the DEV-033 daily series from a snapshot work dir (episodes.json + paths.pkl), per the plan."""
from __future__ import annotations

import json
import pathlib
import pickle

from research.vol_alerts import core

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-033-plan.json'
PLAN_SHA256 = 'f86061ec1509f4f2299cdd3c1e6726c6bf2189c84728b238ea1296ecb011d807'
MIN_HOURS = 20
EW_N = 50


class PlanHashError(RuntimeError):
    pass


def check_plan(path=PLAN, expected=PLAN_SHA256) -> str:
    got = core.plan_sha256(path)
    if got != expected:
        raise PlanHashError(f'plan hash mismatch: {got} != {expected}; refusing to run')
    return got


def load_workdir(workdir):
    w = pathlib.Path(workdir)
    episodes = json.loads((w / 'episodes.json').read_text(encoding='utf-8'))
    with (w / 'paths.pkl').open('rb') as f:
        paths = pickle.load(f)
    return episodes, paths


def build(episodes, paths, cutoff_ts=None):
    """Return dict with days (alert days), all_days (incl. pre-alert price days), status, alerts, rv, ew, rets."""
    counts = core.alert_counts(episodes)
    btc = paths['bitcoin']
    if cutoff_ts is None:
        cutoff_ts = max(t for t, _ in btc)
    # last complete day = the day before the day containing the cutoff (that day is incomplete)
    last_complete = core.day_of(core.day_start(core.day_of(cutoff_ts)) - 1)
    first_alert = min(counts)
    first_price = core.day_of(min(t for t, _ in btc))
    all_days = core.day_range(first_price, last_complete)
    days = core.day_range(first_alert, last_complete)
    cov = core.scan_coverage([t for t, _ in btc])
    status = core.classify_days(all_days, cov, MIN_HOURS)
    alerts = core.alert_series(days, counts, status)
    rv_btc = core.daily_rv(core.hourly_returns(core.hourly_closes(btc)), all_days, MIN_HOURS)
    ew = core.pick_ew_universe(paths, days, EW_N)
    rv_ew = core.daily_rv(core.ew_hourly_returns(paths, ew), all_days, MIN_HOURS)
    rets = core.daily_close_returns(btc, all_days)
    vol_sig = {d: core.trailing_mean(rv_btc, all_days, i + 1, 7, 5) for i, d in enumerate(all_days)}
    return dict(days=days, all_days=all_days, status=status, counts=counts, alerts=alerts, rv_btc=rv_btc,
                rv_ew=rv_ew, ew_members=ew, rets=rets, vol_signal=vol_sig, cutoff_ts=cutoff_ts, coverage=cov)
