"""DEV-037 exposure table runner (descriptive; plan PR-DEV037-v1).

  python -m research.exposure_mix.run --fetch     # download Coin Metrics PriceUSD (~3 MB) to data/dev037/raw/
  python -m research.exposure_mix.run             # compute docs/dev-037-exposure.json from the downloaded file

Refuses to run if the plan bytes differ from docs/prereg/dev-037-plan.sha256.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib

from research.exposure_mix.core import largest_within, metrics, simulate

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/prereg/dev-037-plan.json"
PLAN_SHA = ROOT / "docs/prereg/dev-037-plan.sha256"
RAW = ROOT / "data/dev037/raw/coinmetrics_api_priceusd.json"
OUT = ROOT / "docs/dev-037-exposure.json"


def plan_digest() -> str:
    return hashlib.sha256(PLAN.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_plan() -> tuple[dict, str]:
    d = plan_digest()
    rec = PLAN_SHA.read_text().split()[0]
    if d != rec:
        raise SystemExit(f"plan hash mismatch: {d} != {rec}")
    return json.loads(PLAN.read_text("utf-8")), d


def fetch(plan: dict) -> None:
    from research.regime_filter.fetch import get  # generic User-Agent, retries
    url, rows, pages = plan["data"]["url"], [], 0
    while url and pages < 5:
        d = json.loads(get(url))
        rows.extend(d.get("data", []))
        url, pages = d.get("next_page_url"), pages + 1
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps({"data": rows}), encoding="utf-8")
    print(f"saved {len(rows)} rows to {RAW.relative_to(ROOT).as_posix()}")


def load_prices(path) -> dict:
    rows = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["data"]
    return {dt.date.fromisoformat(r["time"][:10]): float(r["PriceUSD"]) for r in rows
            if r.get("PriceUSD") not in (None, "")}


def run_window(prices: dict, plan: dict, entry: dt.date, end: dt.date) -> dict:
    cost = 0.002
    rows = []
    for w in plan["portfolios"]["weights"]:
        sim = simulate(prices, w, entry, end, cost)
        m = metrics(sim["navs"])
        years = (end - entry).days / 365.25
        mean_nav = sum(v for _, v in sim["navs"]) / len(sim["navs"])
        rows.append({"w": w, **m, "trades": sim["trades"], "cost_paid": sim["cost_paid"],
                     "turnover_per_year": sim["traded"] / mean_nav / years})
    limits = {f"{int(L * 100)}pct": largest_within(rows, L) for L in plan["limits"]["drawdown_limits"]}
    return {"rows": rows, "largest_weight_within": limits}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args(argv)
    plan, digest = verify_plan()
    if a.fetch:
        fetch(plan)
        return
    prices = load_prices(RAW)
    first, last = min(prices), max(prices)
    out = {"task": "DEV-037", "plan_id": plan["id"], "plan_sha256": digest,
           "label": "DESCRIPTIVE ONLY. Simulated history, not a strategy, not realised profit, not advice.",
           "price_file": RAW.relative_to(ROOT).as_posix(),
           "price_file_sha256": hashlib.sha256(RAW.read_bytes()).hexdigest(),
           "price_days": len(prices), "first_day": first.isoformat(), "last_day": last.isoformat(),
           "cost_per_trade": 0.002, "caveat": plan["limits"]["caveat_required"], "windows": {}}
    for name, win in plan["windows"].items():
        entry = dt.date.fromisoformat(win["entry_day"])
        end = dt.date.fromisoformat(win["end"])
        out["windows"][name] = {"entry_day": win["entry_day"], "start": win["start"], "end": win["end"],
                                "note": win["note"], **run_window(prices, plan, entry, end)}
        print(f"{name}: done")
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
