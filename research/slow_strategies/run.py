"""DEV-024 runner. Implements docs/prereg/dev-024-plan.json (PR-DEV024-v1).

  python -m research.slow_strategies.run --period in_sample
  python -m research.slow_strategies.run --period test       # exactly once (lock file)
  python -m research.slow_strategies.run --period holdout    # PENDING until data exist

Partial results are written after each strategy to data/dev024/results/<period>.json;
the final JSON is copied to docs/dev-024-<period>-results.json.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import zipfile

from . import core
from .inventory import BV, get

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-024-plan.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-024-plan.sha256"
DATA = ROOT / "data" / "dev024"
RAW = DATA / "raw"
OUT = DATA / "results"
PERIODS = {
    "in_sample": (dt.date(2018, 1, 1), dt.date(2021, 12, 31)),
    "test": (dt.date(2022, 1, 1), dt.date(2026, 11, 30)),
    "holdout": (dt.date(2026, 12, 1), dt.date(2027, 2, 28)),
}
COSTS = {"0.5pct": 0.005, "0.2pct": 0.002, "1.0pct": 0.01}
STRATS = ("BTC_BH", "EW", "M1", "M2", "F1", "M1F")
TESTED = ("M1", "M2", "F1", "M1F")


def verify_plan() -> tuple[dict, str]:
    b = PLAN.read_bytes()
    digest = hashlib.sha256(b).hexdigest()
    recorded = PLAN_SHA.read_text().split()[0]
    if digest != recorded:
        raise SystemExit(f"plan hash {digest} != recorded {recorded}; refusing to run")
    return json.loads(b), digest


def mondays(start: dt.date, end: dt.date) -> list[dt.date]:
    t = start + dt.timedelta(days=(7 - start.weekday()) % 7)
    out = []
    while t + core.WEEK <= end + core.DAY:
        out.append(t)
        t += core.WEEK
    return out


def _norm_day(t: int) -> dt.date:
    s = t / 1e6 if t > 10**14 else t / 1e3  # microseconds in spot files from 2025
    return dt.datetime.fromtimestamp(s, dt.timezone.utc).date()


def parse_zip(data: bytes) -> dict:
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = z.read(z.namelist()[0]).decode()
    for row in csv.reader(io.StringIO(text)):
        if row and row[0].strip().isdigit():
            out[_norm_day(int(row[0]))] = (float(row[4]), float(row[7]))
    return out


def load_candles(end: dt.date, raw: pathlib.Path = RAW) -> dict:
    """{symbol: {open_date: (close, quote_volume)}} using only months/candles <= end."""
    last_month = f"{end.year:04d}-{end.month:02d}"
    out: dict[str, dict] = {}
    for d in sorted(p for p in raw.iterdir() if p.is_dir()):
        c: dict = {}
        for z in sorted(d.glob("*.zip")):
            if z.stem[-7:] <= last_month:
                c.update(parse_zip(z.read_bytes()))
        c = {k: v for k, v in c.items() if k <= end}
        if c:
            out[d.name] = c
    return out


def build_assets(candles: dict, end: dt.date, first_month: dict, include_tokenized: bool = False):
    assets = []
    for sym, c in candles.items():
        r = core.exclusion_reason(sym, first_month.get(sym, "0000-00"))
        if r and not (include_tokenized and r == "tokenized_equity"):
            continue
        assets += core.build_segments(sym, c, end)
    return assets


def targets(univ_of: dict, btc: core.Asset, ms: list[dt.date]) -> dict:
    first = ms[0]
    f1 = {t: core.f1_risk_on(btc, t) for t in ms}
    return {
        "BTC_BH": lambda t: {btc.name: 1.0} if t == first else None,
        "EW": lambda t: core.ew_target(univ_of[t], t),
        "M1": lambda t: core.m1_target(univ_of[t], t),
        "M2": lambda t: core.m2_target(univ_of[t], t),
        "F1": lambda t: {btc.name: 1.0} if f1[t] else {},
        "M1F": lambda t: core.m1_target(univ_of[t], t) if f1[t] else {},
    }, f1


def save(path: pathlib.Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def holdout_status() -> dict:
    url = BV + "data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2027-02.zip.CHECKSUM"
    st, _ = get(url, tries=2)
    return {"period": ["2026-12-01", "2027-02-28"], "status": "AVAILABLE" if st == 200 else "PENDING",
            "checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "probe": url, "http_status": st}


def finalize(results: dict) -> None:
    for cname in COSTS:
        ps = {}
        for s in TESTED:
            blk = results["strategies"][s]["by_cost"][cname]
            bench = "BTC_BH" if s == "F1" else "EW"
            ex = [a - b for a, b in zip(blk["_weekly"],
                                        results["strategies"][bench]["by_cost"][cname]["_weekly"])]
            blk["excess_vs"] = bench
            blk["mean_weekly_excess"] = sum(ex) / len(ex)
            blk["bootstrap_p_one_sided"] = ps[s] = core.block_bootstrap_p(ex)
        adj = core.holm(ps)
        btc = results["strategies"]["BTC_BH"]["by_cost"][cname]["summary"]
        ew = results["strategies"]["EW"]["by_cost"][cname]["summary"]
        for s in TESTED:
            blk = results["strategies"][s]["by_cost"][cname]
            blk["holm_p"] = adj[s]
            blk["criteria"] = (core.criteria_f1(blk["summary"], btc) if s == "F1"
                               else core.criteria_m(blk["summary"], btc, ew, adj[s]))
    results["verdicts"] = {s: {"history_verdict": results["strategies"][s]["by_cost"]["0.5pct"]["criteria"]["verdict"],
                               "forward_holdout": "PENDING"} for s in TESTED}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=sorted(PERIODS), required=True)
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    if a.period == "holdout":
        st = holdout_status()
        print(json.dumps(st, indent=1))
        if st["status"] == "PENDING":
            return
        raise SystemExit("holdout data published: download 2026-12..2027-02 and evaluate per plan")

    start, end = PERIODS[a.period]
    is_test = a.period == "test"
    final = ROOT / "docs" / f"dev-024-{a.period.replace('_', '-')}-results.json"
    lock = OUT / "test.lock"
    if is_test:
        if lock.exists() or final.exists():
            raise SystemExit("test period already run once (lock or results file exists); refusing to rerun")
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(dt.datetime.now(dt.timezone.utc).isoformat() + f" plan_sha256={digest}\n")

    inv = json.loads((DATA / "inventory.json").read_text())["months"]
    first_month = {s: m[0] for s, m in inv.items()}
    candles = load_candles(end)
    assets = build_assets(candles, end, first_month)
    by_name = {x.name: x for x in assets}
    ms = mondays(start, end)
    btc = next(x for x in assets if x.symbol == "BTCUSDT" and x.first <= ms[0] - core.DAY <= x.last)
    univ_of = {t: core.universe(assets, t) for t in ms}
    sizes = [len(u) for u in univ_of.values()]
    ever = {x.name for u in univ_of.values() for x in u}

    info_tok = []
    if is_test:  # plan: information only, never used by any rule
        tok_assets = build_assets(candles, end, first_month, include_tokenized=True)
        for t in ms:
            u = core.universe(tok_assets, t)
            hits = [x.name for x in u if core.is_tokenized_equity(x.symbol, first_month.get(x.symbol, ""))]
            if hits:
                info_tok.append({"monday": t.isoformat(), "tokenized_in_top50": hits})

    partial = OUT / f"{a.period}.json"
    results = {
        "task": "DEV-024", "plan_id": plan["id"], "plan_sha256": digest, "period": a.period,
        "range": [start.isoformat(), end.isoformat()],
        "weeks": [ms[0].isoformat(), ms[-1].isoformat(), len(ms)],
        "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "data_last_day": max(max(c) for c in candles.values()).isoformat(),
        "universe": {"min": min(sizes), "max": max(sizes), "mean": sum(sizes) / len(sizes),
                     "first_week": sizes[0], "weeks_below_50": sum(1 for s in sizes if s < 50),
                     "distinct_assets_ever": len(ever),
                     "distinct_ended_assets_ever": sum(1 for n in ever if by_name[n].ended)},
        "f1_risk_on_share": None, "tokenized_equity_information": info_tok if is_test else None,
        "strategies": {}, "complete": False}
    tf, f1 = targets(univ_of, btc, ms)
    results["f1_risk_on_share"] = sum(f1.values()) / len(f1)
    for s in STRATS:
        gross = core.simulate(ms, tf[s], by_name, 0.0)
        entry = {"by_cost": {}}
        for cname, c in COSTS.items():
            r = core.simulate(ms, tf[s], by_name, c)
            entry["by_cost"][cname] = {"summary": core.summarize(r, gross),
                                       "_weekly": [x for _, x in r.weekly]}
        entry["holdings_sample_last_week"] = r.holdings[-1][1]
        results["strategies"][s] = entry
        save(partial, results)  # incremental save after each strategy
        print(f"saved {s}", flush=True)
    if is_test:
        finalize(results)
        results["forward_holdout"] = holdout_status()
    results["complete"] = True
    save(partial, results)
    save(final, results)
    print(f"wrote {final.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
