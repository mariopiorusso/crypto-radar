"""DEV-032 data access (free, keyless sources only) and manifest.

  python -m research.netflow_regime.fetch --step access   # step 1: source file, licence, API probe
  python -m research.netflow_regime.fetch --step prices   # Binance BTCUSDT 1d klines (CHECKSUM-verified)

Raw files go to data/dev032/raw/ (gitignored). The access step records only metadata
(hash, size, date range, column presence, missing days); it does NOT relate flows to returns.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import pathlib

from research.regime_filter.fetch import fetch_binance, get, months, sha256

RAW = pathlib.Path("data/dev032/raw")
ACCESS = pathlib.Path("docs/dev-032-step1-access.json")
MANIFEST = pathlib.Path("docs/dev-032-data-manifest.json")
CM_CSV = "https://raw.githubusercontent.com/coinmetrics/data/master/csv/btc.csv"
CM_LICENSE = "https://raw.githubusercontent.com/coinmetrics/data/master/LICENSE"
CM_README = "https://raw.githubusercontent.com/coinmetrics/data/master/README.md"
CM_COMMITS = "https://api.github.com/repos/coinmetrics/data/commits?path=csv/btc.csv&per_page=3"
CM_API = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc"
          "&metrics=FlowInExNtv,FlowOutExNtv&start_time=2026-05-01&page_size=1000")
CM_API_CATALOG = "https://community-api.coinmetrics.io/v4/catalog-v2/asset-metrics?assets=btc&metrics=FlowInExNtv,FlowOutExNtv"
MAX_BYTES = 50 * 1024 * 1024


def _try(url: str) -> tuple[str, bytes | None]:
    try:
        return "OK", get(url, tries=2)
    except Exception as e:  # recorded, not raised
        return f"ERROR {e!r}"[:300], None


def describe_csv(b: bytes) -> dict:
    rows = list(csv.DictReader(io.StringIO(b.decode("utf-8"))))
    cols = list(rows[0].keys()) if rows else []
    have = [r for r in rows if r.get("FlowInExNtv") not in (None, "") and r.get("FlowOutExNtv") not in (None, "")]
    days = sorted(dt.date.fromisoformat(r["time"][:10]) for r in have)
    gaps = []
    for a, b2 in zip(days, days[1:]):
        if (b2 - a).days != 1:
            gaps.append([a.isoformat(), b2.isoformat()])
    return {"rows": len(rows), "columns_present": {c: c in cols for c in ("time", "FlowInExNtv", "FlowOutExNtv")},
            "first_row_day": rows[0]["time"][:10] if rows else None,
            "last_row_day": rows[-1]["time"][:10] if rows else None,
            "flow_first_day": days[0].isoformat() if days else None,
            "flow_last_day": days[-1].isoformat() if days else None,
            "flow_days": len(days), "flow_gaps": gaps}


def step_access() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    out: dict = {"task": "DEV-032", "step": 1, "checked_utc": now, "user_agent": "crypto-radar-research/1.0",
                 "note": "Metadata only. No relation between flows and returns was computed in this step."}
    st, b = _try(CM_CSV)
    out["source_file"] = {"url": CM_CSV, "status": st}
    if b is not None:
        p = RAW / "coinmetrics_btc.csv"
        p.write_bytes(b)
        out["source_file"].update({"path": p.as_posix(), "bytes": len(b), "sha256": sha256(p)}, **describe_csv(b))
    for key, url, name in (("licence_file", CM_LICENSE, "coinmetrics_LICENSE.txt"),
                           ("readme_file", CM_README, "coinmetrics_README.md"),
                           ("github_commits_btc_csv", CM_COMMITS, "coinmetrics_commits.json"),
                           ("community_api_flows", CM_API, "coinmetrics_api_flows.json"),
                           ("community_api_catalog", CM_API_CATALOG, "coinmetrics_api_catalog.json")):
        st, b = _try(url)
        out[key] = {"url": url, "status": st}
        if b is not None:
            p = RAW / name
            p.write_bytes(b)
            out[key].update({"path": p.as_posix(), "bytes": len(b), "sha256": sha256(p)})
    ACCESS.write_text(json.dumps(out, indent=1) + "\n", newline="\n")
    print(json.dumps(out, indent=1))


CM_API_FULL = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc"
               "&metrics=FlowInExNtv,FlowOutExNtv&start_time=2011-04-24&page_size=10000")


def step_api_full() -> None:
    """Whole API history of the two flow metrics (for the vintage comparison and the extension)."""
    rows, url, pages = [], CM_API_FULL, 0
    while url and pages < 5:
        d = json.loads(get(url))
        rows.extend(d.get("data", []))
        url, pages = d.get("next_page_url"), pages + 1
    p = RAW / "coinmetrics_api_flows_full.json"
    p.write_text(json.dumps({"url": CM_API_FULL, "fetched_utc": dt.datetime.now(dt.timezone.utc)
                             .isoformat(timespec="seconds"), "pages": pages, "data": rows}))
    acc = json.loads(ACCESS.read_text())
    acc["community_api_full"] = {"url": CM_API_FULL, "status": "OK", "pages": pages, "rows": len(rows),
                                 "first_day": rows[0]["time"][:10], "last_day": rows[-1]["time"][:10],
                                 "path": p.as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)}
    ACCESS.write_text(json.dumps(acc, indent=1) + "\n", newline="\n")
    print(json.dumps(acc["community_api_full"], indent=1))


def step_compare() -> None:
    """Flow-only vintage check: CSV (May-2026 vintage) vs API (Dec-2026 vintage). No returns involved."""
    csv_rows = {r["time"][:10]: r for r in csv.DictReader(io.StringIO((RAW / "coinmetrics_btc.csv").read_text("utf-8")))}
    api = {r["time"][:10]: r for r in json.loads((RAW / "coinmetrics_api_flows_full.json").read_text())["data"]}
    days = sorted(set(api))
    gaps = [[a, b] for a, b in zip(days, days[1:])
            if (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days != 1]
    common = sorted(d for d in set(csv_rows) & set(api) if csv_rows[d].get("FlowInExNtv"))
    out: dict = {"api_gaps": gaps, "common_days": len(common), "by_window": {}}
    for name, lo, hi in (("2018-2022", "2018-01-01", "2022-12-31"), ("2023-2026-05-23", "2023-01-01", "2026-05-23"),
                         ("2026-05-01..23", "2026-05-01", "2026-05-23")):
        ds = [d for d in common if lo <= d <= hi]
        nd = [abs((float(api[d]["FlowInExNtv"]) - float(api[d]["FlowOutExNtv"]))
                  - (float(csv_rows[d]["FlowInExNtv"]) - float(csv_rows[d]["FlowOutExNtv"]))) for d in ds]
        rin = [abs(float(api[d]["FlowInExNtv"]) / float(csv_rows[d]["FlowInExNtv"]) - 1) for d in ds
               if float(csv_rows[d]["FlowInExNtv"]) > 0]
        out["by_window"][name] = {"days": len(ds), "days_netflow_differs_gt_1btc": sum(x > 1 for x in nd),
                                  "max_abs_netflow_diff_btc": max(nd) if nd else None,
                                  "median_abs_rel_diff_inflow": sorted(rin)[len(rin) // 2] if rin else None,
                                  "max_abs_rel_diff_inflow": max(rin) if rin else None}
    st = {}
    for r in api.values():
        for k in ("FlowInExNtv-status",):
            st[r.get(k)] = st.get(r.get(k), 0) + 1
    out["api_status_counts"] = st
    out["api_first_flash_day"] = min((d for d, r in api.items() if r.get("FlowInExNtv-status") == "flash"), default=None)
    acc = json.loads(ACCESS.read_text())
    acc["vintage_compare_flows_only"] = out
    ACCESS.write_text(json.dumps(acc, indent=1) + "\n", newline="\n")
    print(json.dumps(out, indent=1))


def step_prices(last_month: str) -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    entries = {}
    for ym in months("2018-01", last_month):
        rel = f"data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{ym}.zip"
        p = RAW / "spot_1d" / f"BTCUSDT-1d-{ym}.zip"
        entries[p.as_posix()] = fetch_binance(rel, p)
    for name in ("coinmetrics_btc.csv",):
        p = RAW / name
        entries[p.as_posix()] = {"url": CM_CSV, "status": "DOWNLOADED_STEP1"}
    total = 0
    for path, e in entries.items():
        fp = pathlib.Path(path)
        if fp.exists():
            e["bytes"] = fp.stat().st_size
            e["sha256"] = sha256(fp)
            total += e["bytes"]
    m = {"task": "DEV-032", "plan": "docs/prereg/dev-032-plan.json", "created_utc": now, "total_bytes": total,
         "cap_bytes": MAX_BYTES, "under_cap": total <= MAX_BYTES, "n_files": len(entries),
         "status_counts": {s: sum(1 for e in entries.values() if e["status"] == s)
                           for s in sorted({e["status"] for e in entries.values()})},
         "files": entries}
    MANIFEST.write_text(json.dumps(m, indent=1) + "\n", newline="\n")
    print(json.dumps({k: v for k, v in m.items() if k != "files"}, indent=1))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", choices=("access", "api_full", "compare", "prices"), required=True)
    ap.add_argument("--last-month", default="2026-11")
    a = ap.parse_args(argv)
    {"access": step_access, "api_full": step_api_full, "compare": step_compare,
     "prices": lambda: step_prices(a.last_month)}[a.step]()


if __name__ == "__main__":
    main()
