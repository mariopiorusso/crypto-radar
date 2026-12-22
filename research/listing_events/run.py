"""DEV-030 runner: prices for the frozen events, returns, control, bootstrap, verdict.

Refuses to run unless docs/prereg/dev-030-plan.json matches the SHA-256 recorded in
docs/prereg/dev-030-plan.sha256 and the frozen event CSV matches the hash in the plan.
Downloads (keyless, data.binance.vision) are parsed in memory; per-event results are
appended to data/dev030/results/events.jsonl (resumable). Writes docs/dev-030-results.json.

Usage: python -m research.listing_events.run
"""
from __future__ import annotations

import concurrent.futures as cf
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import urllib.parse

from research.slow_strategies import core as d24
from research.slow_strategies.inventory import BV, get

from . import core
from .fetch_daily import parse_kline_zip

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-030-plan.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-030-plan.sha256"
EVENTS_CSV = ROOT / "docs" / "dev-030-events.csv"
DAILY = ROOT / "data" / "dev030" / "daily.json"
RES_DIR = ROOT / "data" / "dev030" / "results"
JSONL = RES_DIR / "events.jsonl"
OUT_JSON = ROOT / "docs" / "dev-030-results.json"
DATA_END = dt.date(2026, 11, 30)
LAST_MONTHLY = "2026-11"


def lf(b: bytes) -> bytes:
    """Hashes are of the LF-normalised file, so a CRLF checkout (core.autocrlf) still matches."""
    return b.replace(b"\r\n", b"\n")


def check_plan() -> tuple[dict, str]:
    raw = lf(PLAN.read_bytes())
    h = hashlib.sha256(raw).hexdigest()
    rec = PLAN_SHA.read_text().split()[0]
    if h != rec:
        raise SystemExit(f"plan hash mismatch {h} != {rec}")
    plan = json.loads(raw)
    ev_h = hashlib.sha256(lf(EVENTS_CSV.read_bytes())).hexdigest()
    if ev_h != plan["events"]["events_csv_sha256"]:
        raise SystemExit("frozen event list changed")
    return plan, h


def norm_ms(x: int) -> int:
    return x // 1000 if x > 10 ** 14 else x


def opens_from_zip(body: bytes) -> dict:
    return {norm_ms(int(r[0])): float(r[1]) for r in parse_kline_zip(body)}


def fetch_opens(path: str) -> dict:
    st, body = get(BV + urllib.parse.quote(path))
    return opens_from_zip(body) if st == 200 else {}


def day(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).date().isoformat()


def coin_days(t0: int) -> list[str]:
    pts = [t0 + core.PRE_MS] + [t0 + o for o in core.ENTRIES.values()] + [t0 + o for o in core.EXITS.values()]
    return sorted({day(p) for p in pts} | {day(p + core.FILL_TOLERANCE_MS) for p in pts})


def control_times(t0: int) -> list[int]:
    return [t0 + core.PRE_MS] + [t0 + o for o in core.ENTRIES.values()] + [t0 + o for o in core.EXITS.values()]


def monday_of(t0: int) -> dt.date:
    d = dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date()
    return d - dt.timedelta(days=d.weekday())


def hour_path(sym: str, ms: int) -> str:
    m = day(ms)[:7]
    if m <= LAST_MONTHLY:
        return f"data/spot/monthly/klines/{sym}/1h/{sym}-1h-{m}.zip"
    return f"data/spot/daily/klines/{sym}/1h/{sym}-1h-{day(ms)}.zip"


def main() -> None:
    plan, plan_hash = check_plan()
    rows = [r for r in csv.DictReader(io.StringIO(EVENTS_CSV.read_text(encoding="utf-8"))) if not r["exclusion"]]
    rows.sort(key=lambda r: (r["time_utc"], int(r["post"]), r["coin"]))
    daily = json.loads(DAILY.read_text())
    assets = []
    for sym, c in daily.items():
        candles = {dt.date.fromisoformat(d): (v[0], v[1]) for d, v in c.items() if d <= DATA_END.isoformat()}
        assets += d24.build_segments(sym, candles, DATA_END)
    univ_cache: dict = {}
    ev_members = {}
    need: set = set()
    for r in rows:
        t0 = core.to_ms(r["time_utc"])
        mon = monday_of(t0)
        if mon not in univ_cache:
            univ_cache[mon] = sorted({a.symbol for a in d24.universe(assets, mon)})
        mem = [s for s in univ_cache[mon] if s != r["coin"] + "USDT"]
        ev_members[(r["post"], r["coin"])] = mem
        for s in mem:
            for t in control_times(t0):
                need.add(hour_path(s, t))
    print(len(rows), "events;", len(need), "control files", flush=True)
    hours: dict = {}
    with cf.ThreadPoolExecutor(32) as ex:
        for i, (p, o) in enumerate(zip(sorted(need), ex.map(fetch_opens, sorted(need)))):
            sym = p.split("/")[4]
            hours.setdefault(sym, {}).update(o)
            if i % 500 == 0:
                print("ctrl", i, flush=True)
    RES_DIR.mkdir(parents=True, exist_ok=True)
    done = set()
    if JSONL.exists():
        for line in JSONL.read_text().splitlines():
            d = json.loads(line)
            done.add((d["post"], d["coin"]))

    def one(r):
        t0 = core.to_ms(r["time_utc"])
        minutes: dict = {}
        for d in coin_days(t0):
            sym = r["coin"] + "USDT"
            minutes.update(fetch_opens(f"data/spot/daily/klines/{sym}/1m/{sym}-1m-{d}.zip"))
        members = {s: hours.get(s, {}) for s in ev_members[(r["post"], r["coin"])]}
        res = core.event_returns(t0, core.sorted_series(minutes), members)
        return {"post": r["post"], "coin": r["coin"], "kind": r["kind"], "time_utc": r["time_utc"],
                "n_universe": len(members), **res}

    todo = [r for r in rows if (r["post"], r["coin"]) not in done]
    with cf.ThreadPoolExecutor(16) as ex, JSONL.open("a") as f:
        for i, res in enumerate(ex.map(one, todo)):
            f.write(json.dumps(res) + "\n")
            f.flush()
            if i % 50 == 0:
                print("ev", i, flush=True)
    results = [json.loads(x) for x in JSONL.read_text().splitlines()]
    OUT_JSON.write_text(json.dumps(report(results, plan_hash, len(rows)), indent=1) + "\n", encoding="utf-8")
    print("written", OUT_JSON)


def report(results: list[dict], plan_hash: str, n_frozen: int) -> dict:
    results.sort(key=lambda d: (d["time_utc"], int(d["post"]), d["coin"]))
    # pre-registered data exclusion: no pre-announcement price -> event dropped from every analysis
    with_pre = [d for d in results if d.get("pre_price")]
    out: dict = {"task": "DEV-030", "plan_sha256": plan_hash, "n_frozen_eligible": n_frozen,
                 "n_with_pre_price": len(with_pre), "legs": {}}
    legs = [f"{e}_{x}" for e in core.ENTRIES for x in core.EXITS] + ["PRE_to_E5m", "X24h_to_X7d"]
    kinds = ["ALL"] + sorted({d["kind"] for d in with_pre})
    for leg in legs:
        for cost in (core.COSTS if leg not in ("PRE_to_E5m", "X24h_to_X7d") else (0.0,)):
            for k in kinds:
                sel = [d for d in with_pre if (k == "ALL" or d["kind"] == k) and core.excess(d[leg], cost) is not None]
                vals = [core.excess(d[leg], cost) for d in sel]
                gross = [d[leg]["gross"] for d in sel]
                s = core.summarize(vals, [d["post"] for d in sel])
                if sel:
                    s["mean_gross"] = sum(gross) / len(gross)
                    s["mean_control"] = sum(d[leg]["control"] for d in sel) / len(sel)
                out["legs"][f"{leg}|cost={cost}|{k}"] = s
    e, x, c = core.PRIMARY
    prim = out["legs"][f"{e}_{x}|cost={c}|ALL"]
    out["primary"] = {"rule": "buy at announcement +30 min, sell at +24 h, cost 0.5% round trip",
                      "summary": prim, **core.verdict(prim)}
    return out


if __name__ == "__main__":
    main()
