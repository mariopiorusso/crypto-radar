"""DEV-011 false-positive analysis: full eligible asset-hour denominator and strategy confusion metrics.

Offline research only. Inputs are read-only price paths {asset: [(epoch_ts, price), ...]} and alert events
(strategy, asset, epoch_ts). Nothing here touches the scanner, scoring, alerts, trading or the snapshot workflow.

Definitions (all point-in-time; see README.md):

* **Grid**: every universe asset x every whole UTC hour h in [first hour, cutoff]. One cell per (asset, h).
* **Eligibility** (missing data is never counted as a negative):
  - ``no_reference_price``: no observation in [h - 15 min, h] (scanner down / asset not tracked); a signal
    could not have been evaluated on fresh data, so the cell is excluded.
  - ``incomplete_horizon``: h + 24 h (+ end tolerance) is after the cutoff, or no observation in
    [h + 24 h, h + 24 h + 30 min].
  - ``data_gap``: a gap > 60 min between consecutive observations in the forward window, so the absence of a
    +5% move cannot be established.
* **Label**: positive when any observation in (h, h + 24 h] is >= reference price x 1.05 (reference = last price
  at or before h). Only prices strictly after h are used for the outcome; nothing after h is used for features.
* **Alert -> cell**: an alert received at time a is acted on at the first whole hour h >= a (ceil). The alert is
  known at h, so the cell outcome contains no look-ahead.
* **Deduplication** per (strategy, asset): several alerts in one cell count once; then an alert is dropped if its
  cell starts less than 24 h after the previous *kept* alert's cell (its event window overlaps the previous one).
* **Events**: positive eligible cells of one asset whose hours are < 24 h apart have overlapping forward windows,
  so they are merged into one event. Event onset = first threshold crossing of the event's first cell.
  An event is *detected* by a strategy when a kept alert falls on one of its positive cells.
* **Lead time** of a detected event = first crossing in the alert's own forward window minus alert time (always
  > 0). ``onset_lag_h`` = alert cell hour minus event first hour (0 = alert at the very start of the move).
"""
from __future__ import annotations

import bisect
import math
import statistics as st
from dataclasses import dataclass, field
from datetime import datetime, timezone

H = 3600


@dataclass(frozen=True)
class GridRules:
    threshold: float = 0.05          # +5% within the horizon
    horizon: int = 24 * H
    ref_tol: int = 15 * 60           # reference price at most 15 min old
    end_tol: int = 30 * 60           # an observation within 30 min after h + horizon
    max_gap: int = 60 * 60           # forward window must have no gap above 60 min
    refractory: int = 24 * H         # alert dedup / event merge distance
    return_horizons: tuple = (1, 6, 24)

    def describe(self):
        return dict(threshold_pct=self.threshold * 100, horizon_h=self.horizon / H, ref_tol_min=self.ref_tol / 60,
                    end_tol_min=self.end_tol / 60, max_gap_min=self.max_gap / 60, refractory_h=self.refractory / H,
                    return_horizons_h=list(self.return_horizons),
                    alert_to_cell='first whole UTC hour at or after the alert time (ceil)',
                    label='max price in (h, h+horizon] >= reference x (1 + threshold); reference = last price <= h')


DEFAULT_RULES = GridRules()


def utc_day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d')


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def ceil_hour(t):
    return int(math.ceil(t / H)) * H


# ------------------------------------------------------------------ grid

@dataclass
class Cell:
    asset: str
    hour: int
    status: str                       # 'eligible' or an exclusion reason
    ref_px: float | None = None
    up: bool | None = None
    down: bool | None = None
    hit_ts: float | None = None       # first observation reaching the threshold
    returns: dict = field(default_factory=dict)   # {1: r1h, 6: r6h, 24: r24h}

    @property
    def eligible(self):
        return self.status == 'eligible'

    @property
    def day(self):
        return utc_day(self.hour)


def _clean(series, cutoff):
    """Sorted, finite, positive prices at or before the cutoff. Invalid prices are dropped (missing data)."""
    out = sorted((float(t), float(p)) for t, p in series
                 if t is not None and p is not None and math.isfinite(p) and p > 0 and t <= cutoff)
    return [t for t, _ in out], [p for _, p in out]


def gap_breaks(times, rules=DEFAULT_RULES):
    """Indices k where the gap times[k] -> times[k+1] exceeds rules.max_gap (sorted)."""
    return [k for k in range(len(times) - 1) if times[k + 1] - times[k] > rules.max_gap]


def build_cell(asset, hour, times, prices, cutoff, rules=DEFAULT_RULES, breaks=None):
    """Classify one asset-hour using only prices at or before h for the reference and (h, h+horizon] for the label."""
    if breaks is None:
        breaks = gap_breaks(times, rules)
    i = bisect.bisect_right(times, hour) - 1
    if i < 0 or hour - times[i] > rules.ref_tol:
        return Cell(asset, hour, 'no_reference_price')
    ref = prices[i]
    end_target = hour + rules.horizon
    if end_target > cutoff:
        return Cell(asset, hour, 'incomplete_horizon', ref_px=ref)
    j = bisect.bisect_left(times, end_target)          # first observation >= h + horizon
    if j >= len(times) or times[j] - end_target > rules.end_tol:
        return Cell(asset, hour, 'incomplete_horizon', ref_px=ref)
    # forward coverage from the reference observation to the end observation
    b = bisect.bisect_left(breaks, i)
    if b < len(breaks) and breaks[b] < j:              # a gap between the reference and the end observation
        return Cell(asset, hour, 'data_gap', ref_px=ref)
    lo = i + 1
    hi = bisect.bisect_right(times, end_target)        # observations in (h, h + horizon]
    up_px, dn_px = ref * (1 + rules.threshold), ref * (1 - rules.threshold)
    window = prices[lo:hi]
    hit_ts = None
    if window and max(window) >= up_px:
        hit_ts = next(times[k] for k in range(lo, hi) if prices[k] >= up_px)
    down = bool(window) and min(window) <= dn_px
    rets = {}
    for hh in rules.return_horizons:
        t = hour + hh * H
        k = bisect.bisect_left(times, t)
        rets[hh] = prices[k] / ref - 1 if k < len(times) and times[k] - t <= rules.end_tol and times[k] <= cutoff else None
    return Cell(asset, hour, 'eligible', ref_px=ref, up=hit_ts is not None, down=down, hit_ts=hit_ts, returns=rets)


def build_grid(paths, universe, start_ts, cutoff, rules=DEFAULT_RULES):
    """{(asset, hour): Cell} for every universe asset and every whole hour from ceil(start_ts) to floor(cutoff).

    Assets in the universe without any price series still get cells (all ``no_reference_price``), so missing
    denominator evidence is counted rather than silently dropped."""
    first = ceil_hour(start_ts)
    last = int(cutoff // H) * H
    grid = {}
    for asset in sorted(universe):
        times, prices = _clean(paths.get(asset, ()), cutoff)
        breaks = gap_breaks(times, rules)
        for hour in range(first, last + 1, H):
            grid[(asset, hour)] = build_cell(asset, hour, times, prices, cutoff, rules, breaks)
    return grid


# ------------------------------------------------------------------ alerts

def dedupe_alerts(alerts, grid, rules=DEFAULT_RULES):
    """Map raw alerts [(strategy, asset, ts)] to cells and deduplicate. Returns (kept, drops).

    kept  = {strategy: [{'asset', 'alert_ts', 'hour'}]} in time order;
    drops = {strategy: {reason: count}}. Ineligible-cell alerts are kept for refractory purposes (the scanner did
    alert, so a later alert is still a duplicate) but excluded from the confusion matrix and counted separately."""
    by_key = {}
    for strategy, asset, ts in alerts:
        if ts is None:
            continue
        by_key.setdefault((strategy, asset), []).append(float(ts))
    kept, drops = {}, {}
    for (strategy, asset), stamps in sorted(by_key.items()):
        d = drops.setdefault(strategy, dict(raw=0, same_cell=0, refractory=0, outside_grid=0))
        kept.setdefault(strategy, [])
        last_hour = None
        seen_cells = set()
        for ts in sorted(stamps):
            d['raw'] += 1
            hour = ceil_hour(ts)
            if (asset, hour) not in grid:
                d['outside_grid'] += 1
                continue
            if hour in seen_cells:
                d['same_cell'] += 1
                continue
            if last_hour is not None and hour - last_hour < rules.refractory:
                d['refractory'] += 1
                continue
            seen_cells.add(hour)
            last_hour = hour
            kept[strategy].append(dict(asset=asset, alert_ts=ts, hour=hour))
    for strategy in kept:
        kept[strategy].sort(key=lambda a: (a['hour'], a['asset']))
    return kept, drops


# ------------------------------------------------------------------ events

def build_events(grid, rules=DEFAULT_RULES):
    """Merge positive eligible cells of one asset that are < refractory apart into events (overlapping windows)."""
    pos = sorted((c.asset, c.hour) for c in grid.values() if c.eligible and c.up)
    events, index = [], {}
    for asset, hour in pos:
        ev = events[-1] if events else None
        if ev is None or ev['asset'] != asset or hour - ev['last_hour'] >= rules.refractory:
            ev = dict(id=len(events), asset=asset, first_hour=hour, last_hour=hour, cells=0,
                      onset_ts=grid[(asset, hour)].hit_ts)
            events.append(ev)
        ev['last_hour'] = hour
        ev['cells'] += 1
        index[(asset, hour)] = ev['id']
    return events, index


# ------------------------------------------------------------------ metrics

def _pct(x):
    return None if x is None else round(100 * x, 2)


def _mean(v):
    v = [x for x in v if x is not None]
    return st.mean(v) if v else None


def _median(v):
    v = [x for x in v if x is not None]
    return st.median(v) if v else None


def _ratio(a, b):
    return a / b if b else None


def _day_ci(rows, fn, reps, seed=7):
    """95% CI resampling whole UTC days (same procedure as validation_bench.day_bootstrap)."""
    import random
    days = {}
    for r in rows:
        days.setdefault(r['day'], []).append(r)
    keys = sorted(days)
    if len(keys) < 2 or reps <= 0:
        return None
    rnd = random.Random(seed)
    vals = []
    for _ in range(reps):
        sample = [x for k in (rnd.choice(keys) for _ in keys) for x in days[k]]
        v = fn(sample)
        if v is not None:
            vals.append(v)
    if not vals:
        return None
    vals.sort()
    n = len(vals)
    return [_pct(vals[int(0.025 * n)]), _pct(vals[max(0, int(0.975 * n) - 1)])]


def hour_baseline(cells):
    """Same-hour reference over all eligible cells: up-rate, down-rate and mean 24 h return per hour."""
    acc = {}
    for c in cells:
        a = acc.setdefault(c.hour, dict(n=0, up=0, down=0, r24=[]))
        a['n'] += 1
        a['up'] += c.up
        a['down'] += c.down
        if c.returns.get(24) is not None:
            a['r24'].append(c.returns[24])
    return {h: dict(up=a['up'] / a['n'], down=a['down'] / a['n'], r24=_mean(a['r24'])) for h, a in acc.items()}


def strategy_metrics(kept, grid, events, event_index, period, baseline, rules=DEFAULT_RULES, reps=1000):
    """Confusion matrix, rates, lead time, coverage and subsequent returns for one strategy within a period."""
    in_period = period['contains']
    cells = [c for c in grid.values() if c.eligible and in_period(c.hour)]
    days = sorted({c.day for c in cells})
    n_days = len(days)
    pos_total = sum(c.up for c in cells)
    alert_rows, ineligible = [], {}
    for a in kept:
        if not in_period(a['hour']):
            continue
        c = grid[(a['asset'], a['hour'])]
        if not c.eligible:
            ineligible[c.status] = ineligible.get(c.status, 0) + 1
            continue
        b = baseline.get(c.hour, {})
        alert_rows.append(dict(asset=a['asset'], alert_ts=a['alert_ts'], hour=c.hour, day=c.day, up=c.up, down=c.down,
                               hit_ts=c.hit_ts, returns=c.returns, base_up=b.get('up'), base_down=b.get('down'),
                               base_r24=b.get('r24'), event=event_index.get((a['asset'], c.hour))))
    tp = sum(r['up'] for r in alert_rows)
    fp = len(alert_rows) - tp
    fn = pos_total - tp
    tn = len(cells) - pos_total - fp
    prevalence = _ratio(pos_total, len(cells))
    precision = _ratio(tp, len(alert_rows))
    # events whose first cell lies in the period
    period_events = [e for e in events if in_period(e['first_hour'])]
    first_alert = {}
    for r in alert_rows:
        if r['event'] is not None and r['event'] not in first_alert:
            first_alert[r['event']] = r
    detected = [e for e in period_events if e['id'] in first_alert]
    leads = [(first_alert[e['id']]['hit_ts'] - first_alert[e['id']]['alert_ts']) / H for e in detected]
    lags = [(first_alert[e['id']]['hour'] - e['first_hour']) / H for e in detected]
    at_onset = sum(1 for x in lags if x == 0)

    def returns_block(rows):
        if not rows:
            return dict(n=0)
        out = dict(n=len(rows))
        for hh in rules.return_horizons:
            vals = [r['returns'].get(hh) for r in rows]
            out[f'mean_r{hh}h_pct'] = _pct(_mean(vals))
            out[f'median_r{hh}h_pct'] = _pct(_median(vals))
        out['mean_excess_r24h_vs_same_hour_pct'] = _pct(_mean(
            [r['returns'][24] - r['base_r24'] for r in rows if r['returns'].get(24) is not None and r['base_r24'] is not None]))
        out['down5_pct'] = _pct(_mean([r['down'] for r in rows]))
        return out

    tps = [r for r in alert_rows if r['up']]
    fps = [r for r in alert_rows if not r['up']]
    assets = {c.asset for c in cells}
    alerted_assets = {r['asset'] for r in alert_rows}
    return dict(
        eligible_cells=len(cells), eligible_days=n_days, positives=pos_total, prevalence_pct=_pct(prevalence),
        alerts=len(alert_rows), alerts_on_ineligible_cells=ineligible,
        confusion=dict(tp=tp, fp=fp, fn=fn, tn=tn),
        precision_pct=_pct(precision),
        precision_ci95=_day_ci(alert_rows, lambda s: _ratio(sum(r['up'] for r in s), len(s)), reps),
        same_hour_baseline_up_pct=_pct(_mean([r['base_up'] for r in alert_rows])),
        precision_lift_vs_same_hour_pts=_pct(_mean([r['up'] - r['base_up'] for r in alert_rows if r['base_up'] is not None])),
        precision_lift_ci95=_day_ci(alert_rows, lambda s: _mean([r['up'] - r['base_up'] for r in s]), reps),
        recall_cells_pct=_pct(_ratio(tp, pos_total)),
        false_positive_rate_pct=_pct(_ratio(fp, fp + tn)),
        false_alerts_per_day=round(fp / n_days, 2) if n_days else None,
        alerts_per_day=round(len(alert_rows) / n_days, 2) if n_days else None,
        events=len(period_events), events_detected=len(detected),
        recall_events_pct=_pct(_ratio(len(detected), len(period_events))),
        lead_time_h=dict(median=round(_median(leads), 2) if leads else None, mean=round(_mean(leads), 2) if leads else None,
                         p25=round(_quantile(leads, 0.25), 2) if leads else None, p75=round(_quantile(leads, 0.75), 2) if leads else None),
        onset_lag_h=dict(median=round(_median(lags), 2) if lags else None, at_event_start=at_onset,
                         at_event_start_pct=_pct(_ratio(at_onset, len(detected)))),
        coverage=dict(assets_alerted=len(alerted_assets), assets_eligible=len(assets),
                      assets_alerted_pct=_pct(_ratio(len(alerted_assets), len(assets))),
                      days_with_alert=len({r['day'] for r in alert_rows}),
                      events_on_alerted_assets_pct=_pct(_ratio(sum(e['asset'] in alerted_assets for e in period_events), len(period_events)))),
        returns=dict(all_alerts=returns_block(alert_rows), true_alerts=returns_block(tps), false_alerts=returns_block(fps)),
    )


def _quantile(v, q):
    v = sorted(v)
    if not v:
        return None
    k = (len(v) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def denominator_summary(grid, universe, paths, period):
    in_period = period['contains']
    cells = [c for c in grid.values() if in_period(c.hour)]
    status = {}
    for c in cells:
        status[c.status] = status.get(c.status, 0) + 1
    eligible = [c for c in cells if c.eligible]
    per_asset = {}
    for c in cells:
        a = per_asset.setdefault(c.asset, [0, 0])
        a[0] += 1
        a[1] += c.eligible
    returns24 = [c.returns.get(24) for c in eligible]
    return dict(
        grid_cells=len(cells), eligible_cells=len(eligible), status_counts=dict(sorted(status.items())),
        eligible_pct=_pct(_ratio(len(eligible), len(cells))),
        assets_in_universe=len(universe), assets_with_prices=sum(1 for a in universe if paths.get(a)),
        assets_without_any_eligible_cell=sorted(a for a, (n, e) in per_asset.items() if e == 0),
        non_mover_cells=sum(1 for c in eligible if not c.up), positive_cells=sum(1 for c in eligible if c.up),
        prevalence_pct=_pct(_ratio(sum(1 for c in eligible if c.up), len(eligible))),
        down5_pct=_pct(_ratio(sum(1 for c in eligible if c.down), len(eligible))),
        mean_r24h_pct=_pct(_mean(returns24)),
        eligible_days=len({c.day for c in eligible}),
    )


def make_period(name, start=None, end=None, horizon_end=None, horizon=DEFAULT_RULES.horizon):
    """Period filter on cell hour: start <= h < end, and optionally h + horizon <= horizon_end (baseline cutoff)."""
    def contains(h):
        return ((start is None or h >= start) and (end is None or h < end)
                and (horizon_end is None or h + horizon <= horizon_end))
    desc = dict(start=iso(start) if start else None, end=iso(end) if end else None,
                horizon_complete_by=iso(horizon_end) if horizon_end else None)
    return dict(name=name, contains=contains, describe=desc)


def analyse(alerts, paths, *, universe, start_ts, cutoff, periods=None, strategies=(), rules=DEFAULT_RULES, reps=1000):
    """Full analysis. alerts = [(strategy, asset, ts)]; returns (report, grid, kept, events).

    `strategies` lists strategies to report even when they have no alerts."""
    periods = periods or [make_period('all')]
    grid = build_grid(paths, universe, start_ts, cutoff, rules)
    kept, drops = dedupe_alerts(alerts, grid, rules)
    for s in strategies:
        kept.setdefault(s, [])
        drops.setdefault(s, dict(raw=0, same_cell=0, refractory=0, outside_grid=0))
    events, event_index = build_events(grid, rules)
    baseline = hour_baseline([c for c in grid.values() if c.eligible])
    report = dict(rules=rules.describe(), cutoff=iso(cutoff), grid_start=iso(ceil_hour(start_ts)),
                  dedup=drops, periods={})
    for p in periods:
        report['periods'][p['name']] = dict(
            definition=p['describe'], denominator=denominator_summary(grid, universe, paths, p),
            events=sum(1 for e in events if p['contains'](e['first_hour'])),
            strategies={s: strategy_metrics(kept.get(s, []), grid, events, event_index, p, baseline, rules, reps)
                        for s in sorted(kept)})
    return report, grid, kept, events
