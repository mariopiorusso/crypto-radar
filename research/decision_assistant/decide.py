"""Deterministic decision rules for DEV-017. Pure functions; no I/O, no orders.

The assistant never outputs BUY/SELL. The strongest output is ELIGIBLE_FOR_OWNER_REVIEW, and only when
every gate below passes. Any missing, unverified or failed input means ABSTAIN, with the reasons listed.

Gates per strategy candidate (all required):
  G1 integrity     evidence file present, hash matches the pinned value, fields readable
  G2 validated     evidence comes from a pre-registered test (exploratory results never qualify)
  G3 verdict       that pre-registered test returned PASS
  G4 forward       DEV-015 forward check on post-freeze data returned PASS
  G5 paper         DEV-016 paper trading showed prospective value (PASS)
  G6 edge          95% CI of the edge over the same-time control is above zero
  G7 costs         net result still positive at the stressed 1.0% round-trip cost
"""

GATES = ('G1_integrity', 'G2_validated', 'G3_verdict_pass', 'G4_forward_pass', 'G5_paper_pass',
         'G6_edge_ci_above_zero', 'G7_positive_at_stressed_cost')
BASE_COST_PCT = 0.5
STRESSED_KEY = 'stressed_1.0pct'


def _ci_above_zero(ci):
    return isinstance(ci, (list, tuple)) and len(ci) == 2 and ci[0] is not None and ci[0] > 0


def evaluate_candidate(c, forward_gate, paper_gate):
    """Return {gates: {gate: (passed, reason)}, decision, confidence, reasons}."""
    g = {}
    ok_data = c.get('data_status') == 'OK'
    g['G1_integrity'] = (ok_data, 'evidence verified' if ok_data else f"evidence {c.get('data_status')}")
    validated = c.get('evidence_class') == 'preregistered_test'
    g['G2_validated'] = (validated, 'pre-registered test' if validated
                         else f"{c.get('evidence_class')} is not a validated strategy result")
    verdict = c.get('verdict')
    g['G3_verdict_pass'] = (ok_data and verdict == 'PASS', f'verdict {verdict}')
    g['G4_forward_pass'] = (forward_gate == 'PASS', f'DEV-015 forward check: {forward_gate}')
    g['G5_paper_pass'] = (paper_gate == 'PASS', f'DEV-016 paper trading: {paper_gate}')
    ci = c.get('edge_vs_control_ci95')
    g['G6_edge_ci_above_zero'] = (ok_data and _ci_above_zero(ci),
                                  f'edge CI {ci}' if ci is not None else 'edge CI missing')
    stressed = (c.get('net_per_trade_pct') or {}).get(STRESSED_KEY)
    g['G7_positive_at_stressed_cost'] = (
        ok_data and stressed is not None and stressed > 0,
        f'net {stressed}% per trade at 1.0% cost' if stressed is not None else 'stressed-cost result missing')

    failed = [k for k in GATES if not g[k][0]]
    decision = 'ELIGIBLE_FOR_OWNER_REVIEW' if not failed else 'ABSTAIN'
    if not ok_data or not validated or verdict != 'PASS':
        confidence = 'none'
    elif failed:
        confidence = 'low'
    else:
        confidence = 'moderate'  # capped: never 'high' from back-tests alone
    return {'gates': {k: {'passed': v[0], 'reason': v[1]} for k, v in g.items()},
            'failed_gates': failed, 'decision': decision, 'confidence': confidence}


def expected_costs(c):
    """Cost sweep and implied gross result / break-even cost for per-trade candidates."""
    net = c.get('net_per_trade_pct')
    if not net or net.get('base_0.5pct') is None:
        per_day = c.get('net_per_day_pct')
        if per_day:
            return {'unit': 'per day', 'net_by_cost_pct': per_day,
                    'note': 'daily book returns; stressed 1.0% cost not run in the source study'}
        return {'unit': None, 'note': 'cost results missing'}
    gross = round(net['base_0.5pct'] + BASE_COST_PCT, 2)
    return {'unit': 'per trade', 'net_by_cost_pct': net, 'implied_gross_pct': gross,
            'break_even_round_trip_cost_pct': gross if gross > 0 else None,
            'note': ('gross result is not positive: no cost level breaks even' if gross <= 0
                     else f'breaks even at about {gross}% round-trip cost')}


def calibration(c):
    """Evidence on how much apparent signal quality overstates realised outcomes."""
    out = {}
    if c.get('hit_plus5_pct') is not None and c.get('control_hit_plus5_pct') is not None:
        out['hit_plus5_lift_pts'] = round(c['hit_plus5_pct'] - c['control_hit_plus5_pct'], 1)
    if c.get('down5_pct') is not None and c.get('control_down5_pct') is not None:
        out['down5_lift_pts'] = round(c['down5_pct'] - c['control_down5_pct'], 1)
    base = (c.get('net_per_trade_pct') or {}).get('base_0.5pct')
    if c.get('early_alerts_only_net_pct') is not None and base is not None:
        out['hindsight_subset_net_pct'] = c['early_alerts_only_net_pct']
        out['all_alerts_net_pct'] = base
        out['hindsight_overstatement_pts'] = round(c['early_alerts_only_net_pct'] - base, 2)
    return out


def decide(candidates, forward_gate, paper_gate):
    """Overall decision. ABSTAIN unless at least one candidate passes every gate."""
    rows = []
    for c in candidates:
        ev = evaluate_candidate(c, forward_gate, paper_gate)
        rows.append({'candidate': c, **ev, 'expected_costs': expected_costs(c), 'calibration': calibration(c)})
    eligible = [r['candidate']['id'] for r in rows if r['decision'] == 'ELIGIBLE_FOR_OWNER_REVIEW']
    if not rows:
        overall, reasons = 'ABSTAIN', ['NO_EVIDENCE: no strategy candidates could be loaded']
    elif not eligible:
        overall = 'ABSTAIN'
        reasons = []
        if any(r['candidate'].get('data_status') != 'OK' for r in rows):
            reasons.append('MISSING_EVIDENCE: at least one evidence source is missing or unverified')
        if not any(r['candidate'].get('verdict') == 'PASS' and r['candidate'].get('data_status') == 'OK'
                   for r in rows):
            reasons.append('NO_VALIDATED_PASS: no pre-registered test returned PASS')
        if forward_gate != 'PASS':
            reasons.append(f'FORWARD_GATE_NOT_MET: DEV-015 {forward_gate}')
        if paper_gate != 'PASS':
            reasons.append(f'PAPER_GATE_NOT_MET: DEV-016 {paper_gate}')
        if not any(r['gates']['G6_edge_ci_above_zero']['passed'] for r in rows):
            reasons.append('NO_EDGE: no candidate has an edge CI above zero')
        if not any(r['gates']['G7_positive_at_stressed_cost']['passed'] for r in rows):
            reasons.append('NOT_COST_ROBUST: no candidate is positive at 1.0% round-trip cost')
    else:
        overall, reasons = 'OWNER_REVIEW', [f'{len(eligible)} candidate(s) passed every gate; owner review required']
    return {'decision': overall, 'reasons': reasons, 'eligible': eligible, 'candidates': rows,
            'orders': [],  # by construction: this tool never produces orders
            'action_note': ('No strategy-driven action is supported by the evidence. This is not a trade, '
                            'and not advice to buy, sell or hold any asset.' if overall == 'ABSTAIN' else
                            'Eligible only for owner review under separate approval; no orders are produced.')}
