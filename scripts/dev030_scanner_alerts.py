"""DEV-030 step 4 (descriptive only): did the scanner alert a coin in the 24 h before its
Binance announcement? Reads CRADAR-SNAPSHOT-002 read-only (work/alerts.csv and the
coin_id -> symbol map from snap002.db opened with mode=ro) and docs/dev-030-events.csv.

Usage: python scripts/dev030_scanner_alerts.py [--snap C:/cradar-snap002]
Writes docs/dev-030-scanner-alerts.json.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import pathlib
import sqlite3

ROOT = pathlib.Path(__file__).resolve().parents[1]


def symbol_map(db: pathlib.Path) -> dict:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    q = ("select distinct c.value, s.value from data_assessments a join snapshot_text c on c.id=a.coin_id "
         "join snapshot_text s on s.id=a.symbol")
    out = {cid: sym.upper() for cid, sym in con.execute(q)}
    con.close()
    return out


def analyse(events: list[dict], alerts: list[dict], cmap: dict) -> dict:
    ts = [float(a["alert_ts"]) for a in alerts]
    lo, hi = min(ts), max(ts)
    by_sym: dict = {}
    for a in alerts:
        by_sym.setdefault(cmap.get(a["coin"], "?"), []).append((float(a["alert_ts"]), a["signal"]))
    rows = []
    for e in events:
        t0 = dt.datetime.fromisoformat(e["time_utc"].replace("Z", "+00:00")).timestamp()
        if not (lo + 86400 <= t0 <= hi):
            continue
        prior = [(t, s) for t, s in by_sym.get(e["coin"], []) if t0 - 86400 <= t < t0]
        after = [(t, s) for t, s in by_sym.get(e["coin"], []) if t0 <= t < t0 + 86400]
        rows.append({"post": e["post"], "coin": e["coin"], "kind": e["kind"], "time_utc": e["time_utc"],
                     "alerts_24h_before": len(prior), "alerts_24h_after": len(after),
                     "signals_before": sorted({s for _, s in prior})})
    return {"snapshot_alert_window_utc": [dt.datetime.fromtimestamp(lo, dt.timezone.utc).isoformat(),
                                          dt.datetime.fromtimestamp(hi, dt.timezone.utc).isoformat()],
            "n_events_in_window": len(rows),
            "n_with_alert_24h_before": sum(r["alerts_24h_before"] > 0 for r in rows),
            "n_with_alert_24h_after": sum(r["alerts_24h_after"] > 0 for r in rows),
            "events": rows}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snap", default="C:/cradar-snap002")
    a = ap.parse_args(argv)
    snap = pathlib.Path(a.snap)
    events = [r for r in csv.DictReader((ROOT / "docs" / "dev-030-events.csv").open(encoding="utf-8"))
              if not r["exclusion"]]
    alerts = list(csv.DictReader((snap / "work" / "alerts.csv").open(encoding="utf-8")))
    res = analyse(events, alerts, symbol_map(snap / "snap002.db"))
    (ROOT / "docs" / "dev-030-scanner-alerts.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print({k: v for k, v in res.items() if k != "events"})


if __name__ == "__main__":
    main()
