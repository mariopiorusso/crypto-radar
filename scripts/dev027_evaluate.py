"""DEV-027 judge-date evaluator (pre-registered plan docs/prereg/dev-027-plan.json, PR-DEV027-v1).

Judging run (once, on or after 2027-03-29, after the 2027-03-28 BTC candle is published):
    python scripts/dev027_paper_log.py
    python scripts/dev027_evaluate.py
  -> docs/dev-027-results.md and docs/dev-027-results.json (refuses to overwrite without --force-rerun).
Dry run (any date; never writes docs/, output labelled DRY RUN):
    python scripts/dev027_evaluate.py --dry-run [--window-start 2026-11-02 --window-end 2026-12-21]

Primary (operational): every logged decision is reproduced exactly by an independent point-in-time
recomputation. Secondary: descriptive net return / max drawdown / weeks in cash vs PB1 and BTC hold.
Paper only: no orders, keys or capital.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.regime_filter import core as rc      # noqa: E402  DEV-023 engine (independent of the logger)
from research.slow_strategies import core as sc    # noqa: E402  DEV-024 engine (independent of the logger)

_spec = importlib.util.spec_from_file_location("dev027_paper_log", ROOT / "scripts" / "dev027_paper_log.py")
pl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pl)

JUDGE = dt.date(2027, 3, 29)
LOG_START = dt.date(2026, 12, 28)
LAST_JUDGED_MONDAY = dt.date(2027, 3, 22)
MIN_LOGGED_WEEKS = 10
COSTS = {"0.2pct": 0.002, "0.5pct": 0.005}
PB1_SIDE = 0.0015
DAY, WEEK = dt.timedelta(days=1), dt.timedelta(days=7)
ON, OFF = "ON", "OFF"
R1_HOLDOUT = (dt.date(2026, 12, 1), dt.date(2027, 2, 28))
F1_HOLDOUT_MONDAYS = (dt.date(2026, 12, 7), dt.date(2027, 2, 22))


def mondays(a: dt.date, b: dt.date) -> list[dt.date]:
    out, t = [], a
    while t <= b:
        out.append(t)
        t += WEEK
    return out


def _t_seconds(t: dt.date) -> float:
    return dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp()


# ---------------------------------------------------------------- independent recomputation
def fresh_f1(candles: dict, t: dt.date) -> Optional[str]:
    """DEV-024 code path: build_segments + f1_risk_on on candles with open date <= t-1, close time < t."""
    pit = {d: (v[0], 1.0) for d, v in candles.items() if d <= t - DAY and v[2] < _t_seconds(t)}
    if t - DAY not in pit:
        return None
    seg = [a for a in sc.build_segments("BTCUSDT", pit, t - DAY) if a.first <= t - DAY <= a.last][0]
    return ON if sc.f1_risk_on(seg, t) else OFF


def fresh_r1(stable: dict, t: dt.date) -> tuple[Optional[str], Optional[str]]:
    """DEV-023 raw_r1 on rows dated <= t-1; weekly Monday state machine; plus DEV-023 daily path."""
    s = {d: v[0] for d, v in stable.items() if d <= t - DAY}
    if t - DAY not in s:
        return None, None
    raw = rc.raw_r1(s)
    state, last = ON, pl.R1_WEEKLY_START
    for m in mondays(pl.R1_WEEKLY_START, t):
        r = raw(m)
        if r is not None and r != state and (m - last).days >= 7:
            state, last = r, m
    daily = rc.run_states(raw, pl.R1_DAILY_START, t)[t]
    return state, daily


def from_logged_inputs(row: dict) -> Optional[str]:
    """Recompute the decision from the inputs written in the row."""
    try:
        if row["strategy"] == "F1":
            if row["f1_n_closes"] != "200" or row["f1_sma200"] == "":
                return OFF
            return ON if float(row["f1_close_prev"]) > float(row["f1_sma200"]) else OFF
        a = float(row["r1_s_prev"]) if row["r1_s_prev"] else None
        b = float(row["r1_s_prev31"]) if row["r1_s_prev31"] else None
        prev = row["r1_prev_state"]
        raw = None if (a is None or b is None or a <= 0 or b <= 0) else (OFF if a / b - 1 < 0 else ON)
        return raw if raw is not None and raw != prev else prev   # weekly spacing: min stay always met
    except (ValueError, KeyError):
        return None


def integrity(rows: list[dict], plan_sha: str) -> dict:
    prev, chain_ok, seen, dups = pl.GENESIS, True, set(), []
    for r in rows:
        if r["prev_row_sha256"] != prev or pl.row_hash(r) != r["row_sha256"]:
            chain_ok = False
        k = (r["decision_utc"], r["strategy"])
        if k in seen:
            dups.append(k)
        seen.add(k)
        prev = r["row_sha256"]
    return {"chain_ok": chain_ok, "duplicates": [list(k) for k in dups],
            "plan_hash_ok": all(r["plan_sha256"] == plan_sha for r in rows)}


def check_rows(rows: list[dict], candles: dict, stable: dict) -> list[dict]:
    out = []
    for r in rows:
        t = dt.date.fromisoformat(r["decision_utc"][:10])
        if r["strategy"] == "F1":
            fresh, daily = fresh_f1(candles, t), None
            try:
                fresh_hash = pl.canonical_sha256(pl.f1_decide(candles, t)["_inputs"])
            except LookupError:
                fresh_hash = None
        else:
            fresh, daily = fresh_r1(stable, t)
            try:
                fresh_hash = pl.canonical_sha256(pl.r1_decide(stable, t)["_inputs"])
            except LookupError:
                fresh_hash = None
        logged_in = from_logged_inputs(r)
        same_inputs = fresh_hash == r["inputs_sha256"]
        ok_fresh, ok_in = fresh == r["decision"], logged_in == r["decision"]
        cause = None
        if not ok_fresh:
            cause = "data missing at recomputation" if fresh is None else (
                "data revision (inputs differ)" if not same_inputs else "code/rule (same inputs)")
        out.append({"decision_utc": r["decision_utc"], "strategy": r["strategy"], "row_type": r["row_type"],
                    "logged": r["decision"], "fresh_pit": fresh, "from_logged_inputs": logged_in,
                    "match_fresh": ok_fresh, "match_logged_inputs": ok_in,
                    "inputs_sha256_same": same_inputs, "late": r["late"] == "true",
                    "r1_daily_state_fresh": daily, "r1_daily_state_logged": r.get("r1_daily_state") or None,
                    "mismatch_cause": cause})
    return out


# ---------------------------------------------------------------- descriptive financials
def nav_path(position: dict, close: dict, start: dt.date, end: dt.date, c: float) -> list[float]:
    """Daily NAV (equity 1 before the first day); switch cost c on change days; start from cash."""
    nav, out, prev = 1.0, [1.0], OFF
    d = start
    while d <= end:
        p = position[d]
        r = close[d] / close[d - DAY] - 1
        x = r if p == ON else 0.0
        if p != prev:
            x = (1 + x) * (1 - c) - 1
        nav *= 1 + x
        out.append(nav)
        prev = p
        d += DAY
    return out


def mdd(navs: list[float]) -> float:
    peak, m = navs[0], 0.0
    for v in navs:
        peak = max(peak, v)
        m = min(m, v / peak - 1)
    return m


def financials(weeks: list[dt.date], decisions: dict, close: dict) -> dict:
    start, end = weeks[0], weeks[-1] + 6 * DAY
    out = {"window": [start.isoformat(), end.isoformat()], "weeks": len(weeks), "strategies": {}, "benchmarks": {}}
    for strat in ("F1", "R1"):
        pos = {w + k * DAY: decisions[(w, strat)] for w in weeks for k in range(7)}
        seq = [decisions[(w, strat)] for w in weeks]
        blk = {"weeks_in_cash": seq.count(OFF), "weeks_in_btc": seq.count(ON),
               "switches_inside_window": sum(1 for a, b in zip(seq, seq[1:]) if a != b),
               "entry_from_cash": seq[0] == ON, "by_cost": {}}
        for cn, c in COSTS.items():
            navs = nav_path(pos, close, start, end, c)
            blk["by_cost"][cn] = {"net_return": navs[-1] - 1, "max_drawdown": mdd(navs)}
        out["strategies"][strat] = blk
    on = {d: ON for d in (start + k * DAY for k in range((end - start).days + 1))}
    for cn, c in COSTS.items():
        navs = nav_path(on, close, start, end, c)
        out["benchmarks"][f"BTC_hold_{cn}"] = {"net_return": navs[-1] - 1, "max_drawdown": mdd(navs)}
    navs = nav_path(on, close, start, end, PB1_SIDE)
    navs[-1] *= 1 - PB1_SIDE                                   # DEV-025: final sale at window end
    out["benchmarks"]["PB1_DEV025"] = {"net_return": navs[-1] - 1, "max_drawdown": mdd(navs),
                                       "note": "0.15% per side, entry and final sale, tax case a"}
    for strat, blk in out["strategies"].items():
        for cn in COSTS:
            s = blk["by_cost"][cn]
            for bn in (f"BTC_hold_{cn}", "PB1_DEV025"):
                b = out["benchmarks"][bn]
                s[f"minus_{bn}"] = {"net_return": s["net_return"] - b["net_return"],
                                    "max_drawdown": s["max_drawdown"] - b["max_drawdown"]}
    return out


# ---------------------------------------------------------------- DEV-023 / DEV-024 holdouts (reported alongside)
def holdouts(candles: dict, stable: dict) -> dict:
    res = {}
    a, b = R1_HOLDOUT
    close = {d: v[0] for d, v in candles.items() if d <= b}
    s = {d: v[0] for d, v in stable.items() if d <= b}
    if all((a - DAY + k * DAY) in close for k in range((b - a).days + 2)) and b - DAY in s:
        states = rc.run_states(rc.raw_r1(s), pl.R1_DAILY_START, b)
        r = rc.btc_returns(close, a, b)
        sr, br = rc.net_return(rc.strategy_returns(states, r, a, b, 0.002)), rc.net_return(rc.bh_returns(r, a, b, 0.002))
        res["DEV-023_R1"] = {"period": [a.isoformat(), b.isoformat()], "cost": 0.002, "strategy_net": sr,
                             "buy_hold_net": br, "holdout": "PASS" if sr >= br - 0.02 else "FAIL",
                             "note": "DEV-023 holdout component only; the DEV-023 history verdict is in docs/dev-023-results.md"}
    else:
        res["DEV-023_R1"] = {"holdout": "PENDING", "reason": "data through 2027-02-28 not available"}
    m0, m1 = F1_HOLDOUT_MONDAYS
    end = m1 + 6 * DAY
    pit = {d: (v[0], 1.0) for d, v in candles.items() if d <= end}
    if all((m0 - 201 * DAY + k * DAY) in pit for k in range((end - m0).days + 202)):
        asset = [x for x in sc.build_segments("BTCUSDT", pit, end) if x.first <= m0 - DAY <= x.last][0]
        ms, by = mondays(m0, m1), {asset.name: asset}
        blk = {"mondays": [m0.isoformat(), m1.isoformat()], "by_cost": {}}
        for cn, c in (("0.5pct_main", 0.005), ("0.2pct", 0.002)):
            f = sc.simulate(ms, lambda t: {asset.name: 1.0} if sc.f1_risk_on(asset, t) else {}, by, c)
            h = sc.simulate(ms, lambda t: {asset.name: 1.0} if t == ms[0] else None, by, c)
            fn = f.daily_nav[-1][1] / f.daily_nav[0][1] - 1
            hn = h.daily_nav[-1][1] / h.daily_nav[0][1] - 1
            blk["by_cost"][cn] = {"f1_net": fn, "btc_bh_net": hn, "holdout": "PASS" if fn >= hn - 0.02 else "FAIL"}
        blk["holdout"] = blk["by_cost"]["0.5pct_main"]["holdout"]
        blk["note"] = "DEV-024 holdout component only (verdict at 0.5%); history verdict in docs/dev-024-results.md"
        res["DEV-024_F1"] = blk
    else:
        res["DEV-024_F1"] = {"holdout": "PENDING", "reason": "data through 2027-02-28 not available"}
    return res


# ---------------------------------------------------------------- report
def render_md(res: dict) -> str:
    p = res["primary"]
    lines = [f"# DEV-027 results{' (DRY RUN - not the judgement)' if res['dry_run'] else ''}", "",
             f"Plan: docs/prereg/dev-027-plan.json, SHA-256 `{res['plan_sha256']}`. Evaluated {res['evaluated_utc']}.",
             "Paper log only: no orders, no keys, no capital. Not investment advice.", "",
             f"## Primary (operational): **{p['verdict']}**", "",
             f"- Rows checked: {p['rows_checked']} ({p['forward_rows']} forward, {p['shakedown_rows']} shakedown)",
             f"- Hash chain intact: {p['integrity']['chain_ok']}; plan hash in every row: {p['integrity']['plan_hash_ok']}; "
             f"duplicates: {len(p['integrity']['duplicates'])}",
             f"- Reproduced from fresh point-in-time data: {p['match_fresh']}/{p['rows_checked']}; "
             f"from logged inputs: {p['match_logged_inputs']}/{p['rows_checked']}",
             f"- Judged Mondays logged for both strategies: {p['judged_weeks_logged']}/{p['judged_weeks_total']} "
             f"(minimum {MIN_LOGGED_WEEKS}); missing: {', '.join(p['missing_weeks']) or 'none'}; late rows: {p['late_rows']}",
             f"- Rows whose fresh inputs differ from the logged ones (data revisions, diagnostic): {p['input_revisions']}", ""]
    if p["mismatches"]:
        lines += ["Mismatches:", ""] + [f"- {m['decision_utc']} {m['strategy']}: logged {m['logged']}, fresh "
                                         f"{m['fresh_pit']}, from inputs {m['from_logged_inputs']} ({m['mismatch_cause']})"
                                         for m in p["mismatches"]] + [""]
    f = res.get("secondary")
    lines += ["## Secondary (descriptive only, no verdict)", "",
              "13 weeks is far too short for a Sharpe or significance verdict; none is made and Sharpe is not computed.", ""]
    if f:
        lines += [f"Window {f['window'][0]} .. {f['window'][1]} ({f['weeks']} weeks).", "",
                  "| | cost | net return | max drawdown | weeks in cash | switches |", "|---|---|---|---|---|---|"]
        for s, blk in f["strategies"].items():
            for cn, v in blk["by_cost"].items():
                lines.append(f"| {s} | {cn} | {v['net_return']:+.2%} | {v['max_drawdown']:.2%} | "
                             f"{blk['weeks_in_cash']} | {blk['switches_inside_window']} |")
        for bn, v in f["benchmarks"].items():
            lines.append(f"| {bn} | | {v['net_return']:+.2%} | {v['max_drawdown']:.2%} | 0 | 0 |")
        lines.append("")
    else:
        lines += ["No complete judged week available.", ""]
    lines += ["## DEV-023 / DEV-024 forward holdouts (reported alongside; their own pre-registered rules)", "",
              "```json", json.dumps(res["holdouts"], indent=1), "```", ""]
    return "\n".join(lines)


def main(argv=None, get: Callable = pl.http_get, root: Path = ROOT, now: Optional[dt.datetime] = None) -> dict:
    ap = argparse.ArgumentParser(description="DEV-027 evaluator")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-rerun", action="store_true")
    ap.add_argument("--window-start", type=dt.date.fromisoformat, help="dry run only")
    ap.add_argument("--window-end", type=dt.date.fromisoformat, help="dry run only (last Monday)")
    ap.add_argument("--log", type=Path)
    ap.add_argument("--data-dir", type=Path)
    a = ap.parse_args(argv)
    plan_sha = pl.verify_hashes(root)
    now = now or dt.datetime.now(dt.timezone.utc)
    if (a.window_start or a.window_end) and not a.dry_run:
        raise SystemExit("REFUSED: --window-start/--window-end are dry-run only")
    data = a.data_dir or root / "data" / "dev027"
    out_dir = data / "dry_run" if a.dry_run else root / "docs"
    if not a.dry_run:
        if now.date() < JUDGE:
            raise SystemExit(f"REFUSED: judge date is {JUDGE}; use --dry-run before then")
        if (out_dir / "dev-027-results.json").exists() and not a.force_rerun:
            raise SystemExit("REFUSED: results already exist; the judgement runs once (--force-rerun is reported)")
    rows = pl.read_log(a.log or root / "research" / "dev027" / "paper_log.csv")
    if a.dry_run:
        w0 = a.window_start or LOG_START
        w1 = a.window_end or min(LAST_JUDGED_MONDAY, now.date() - 7 * DAY - dt.timedelta(days=now.date().weekday()))
    else:
        w0, w1 = LOG_START, LAST_JUDGED_MONDAY
    weeks = mondays(w0, w1) if w0 <= w1 else []
    row_days = [dt.date.fromisoformat(r["decision_utc"][:10]) for r in rows]
    first = min(row_days + weeks + [F1_HOLDOUT_MONDAYS[0]])
    last_day = min(now.date() - DAY, max([JUDGE - DAY] + [d + 7 * DAY for d in weeks]))
    candles, manifest = pl.fetch_btc(first - 210 * DAY, last_day, now.date(), get, data / "cache")
    stable, _ = pl.fetch_stable(get)
    if not a.dry_run and JUDGE - 2 * DAY not in candles:
        raise SystemExit("REFUSED: BTC candles through 2027-03-28 not yet published; retry later")

    checks = check_rows(rows, candles, stable)
    integ = integrity(rows, plan_sha)
    logged = {}
    for r in rows:
        logged.setdefault(dt.date.fromisoformat(r["decision_utc"][:10]), set()).add(r["strategy"])
    judged = mondays(LOG_START, LAST_JUDGED_MONDAY)
    have = [t for t in judged if logged.get(t) == {"F1", "R1"}]
    missing = [t.isoformat() for t in (weeks if a.dry_run else judged) if logged.get(t) != {"F1", "R1"}]
    hard_fail = not (integ["chain_ok"] and integ["plan_hash_ok"] and not integ["duplicates"]
                     and all(c["match_fresh"] and c["match_logged_inputs"] for c in checks))
    verdict = "FAIL" if hard_fail else ("INCONCLUSIVE" if len(have) < MIN_LOGGED_WEEKS else "PASS")
    primary = {"verdict": verdict, "rows_checked": len(checks),
               "forward_rows": sum(r["row_type"] == "forward" for r in rows),
               "shakedown_rows": sum(r["row_type"] == "shakedown" for r in rows),
               "integrity": integ, "match_fresh": sum(c["match_fresh"] for c in checks),
               "match_logged_inputs": sum(c["match_logged_inputs"] for c in checks),
               "judged_weeks_logged": len(have), "judged_weeks_total": len(judged),
               "missing_weeks": missing, "late_rows": sum(c["late"] for c in checks),
               "input_revisions": sum(not c["inputs_sha256_same"] for c in checks),
               "r1_daily_differs_weeks": sum(1 for c in checks if c["strategy"] == "R1"
                                             and c["r1_daily_state_fresh"] != c["logged"]),
               "mismatches": [c for c in checks if not (c["match_fresh"] and c["match_logged_inputs"])],
               "rows": checks}
    if a.dry_run:
        primary["verdict"] = f"DRY RUN ({verdict} on the rows so far; not the judgement)"

    secondary = None
    close = {d: v[0] for d, v in candles.items()}
    usable = [w for w in weeks if all(w - DAY + k * DAY in close for k in range(8))]
    if usable and usable == weeks:
        decisions = {}
        by_key = {(dt.date.fromisoformat(r["decision_utc"][:10]), r["strategy"]): r["decision"] for r in rows}
        for w in weeks:
            decisions[(w, "F1")] = by_key.get((w, "F1")) or fresh_f1(candles, w)
            decisions[(w, "R1")] = by_key.get((w, "R1")) or fresh_r1(stable, w)[0]
        secondary = financials(weeks, decisions, close)
        secondary["weeks_from_recomputation_not_log"] = missing
    res = {"task": "DEV-027", "dry_run": a.dry_run, "forced_rerun": a.force_rerun, "plan_sha256": plan_sha,
           "evaluated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "judge_date": JUDGE.isoformat(),
           "primary": primary, "secondary": secondary, "holdouts": holdouts(candles, stable),
           "data_manifest_files": len(manifest)}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dev-027-results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    (out_dir / "dev-027-results.md").write_text(render_md(res), encoding="utf-8")
    print(f"primary: {primary['verdict']}  -> {out_dir}")
    return res


if __name__ == "__main__":
    main()
