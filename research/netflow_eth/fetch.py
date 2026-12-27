"""DEV-042 step 1: inputs and checksums only (no flow-versus-return relation is computed here).

  python -m research.netflow_eth.fetch            # download, verify, write docs/dev-042-step1-access.json
  python -m research.netflow_eth.fetch --verify   # re-hash local files against the access record

Inputs (free, keyless, generic User-Agent):
  * Coin Metrics community API: FlowInExNtv, FlowOutExNtv for asset eth (whole history) and the
    catalog entry (max_time).
  * Coin Metrics community CSV csv/eth.csv (GitHub), for a flows-only vintage check, plus LICENSE.
  * DEV-024 Binance spot 1d monthly zips ETHUSDT and BTCUSDT 2018-01..2026-11, each verified against
    the SHA-256 recorded in docs/dev-024-file-checksums.csv.

Files go to gitignored data/dev042/raw/. Transfer cap 30 MB.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "dev042" / "raw"
ACCESS = ROOT / "docs" / "dev-042-step1-access.json"
CHECKSUMS_24 = ROOT / "docs" / "dev-024-file-checksums.csv"
UA = {"User-Agent": "research-client/1.0"}  # generic, no personal details
CAP_BYTES = 30 * 1024 * 1024
CM = "https://community-api.coinmetrics.io/v4/"
CM_API_FULL = (CM + "timeseries/asset-metrics?assets=eth&metrics=FlowInExNtv,FlowOutExNtv"
               "&frequency=1d&start_time=2009-01-01&page_size=10000")
CM_CATALOG = CM + "catalog-v2/asset-metrics?assets=eth&metrics=FlowInExNtv,FlowOutExNtv"
CM_CSV = "https://raw.githubusercontent.com/coinmetrics/data/master/csv/eth.csv"
CM_LICENSE = "https://raw.githubusercontent.com/coinmetrics/data/master/LICENSE"
CM_COMMITS = "https://api.github.com/repos/coinmetrics/data/commits?path=csv/eth.csv&per_page=2"
BV = "https://data.binance.vision/data/spot/monthly/klines/{s}/1d/{s}-1d-{m}.zip"
SYMBOLS = ("ETHUSDT", "BTCUSDT")
FIRST_MONTH, LAST_MONTH = "2018-01", "2026-11"


def get(url: str, timeout: int = 90, tries: int = 4) -> bytes:
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            last = e
        except Exception as e:  # transient network error
            last = e
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last!r}")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256(p: pathlib.Path) -> str:
    return sha256_bytes(p.read_bytes())


def months(a: str, b: str) -> list[str]:
    y, m = map(int, a.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def dev024_expected(symbols=SYMBOLS, path=CHECKSUMS_24) -> dict:
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sym, month = r["file"].split("/")
            if sym in symbols and FIRST_MONTH <= month <= LAST_MONTH and r["matches_published"] == "True":
                out[(sym, month)] = (int(r["bytes"]), r["sha256"].lower())
    return out


def zip_path(sym: str, month: str, raw: pathlib.Path = RAW) -> pathlib.Path:
    return raw / "spot_1d" / sym / f"{sym}-1d-{month}.zip"


def flow_days(rows: list[dict]) -> dict:
    """Range, count and gaps of days with both flow values (metadata only)."""
    days = sorted(dt.date.fromisoformat(r["time"][:10]) for r in rows
                  if r.get("FlowInExNtv") not in (None, "") and r.get("FlowOutExNtv") not in (None, ""))
    gaps = [[a.isoformat(), b.isoformat()] for a, b in zip(days, days[1:]) if (b - a).days != 1]
    return {"flow_first_day": days[0].isoformat() if days else None,
            "flow_last_day": days[-1].isoformat() if days else None, "flow_days": len(days), "flow_gaps": gaps}


def vintage_compare(csv_rows: list[dict], api_rows: list[dict]) -> dict:
    """Flows-only comparison of the CSV vintage with the API vintage (no prices involved)."""
    c = {r["time"][:10]: r for r in csv_rows if r.get("FlowInExNtv") and r.get("FlowOutExNtv")}
    a = {r["time"][:10]: r for r in api_rows if r.get("FlowInExNtv") and r.get("FlowOutExNtv")}
    common = sorted(set(c) & set(a))
    diff = [d for d in common if float(c[d]["FlowInExNtv"]) != float(a[d]["FlowInExNtv"])
            or float(c[d]["FlowOutExNtv"]) != float(a[d]["FlowOutExNtv"])]
    nf = [abs((float(a[d]["FlowInExNtv"]) - float(a[d]["FlowOutExNtv"]))
              - (float(c[d]["FlowInExNtv"]) - float(c[d]["FlowOutExNtv"]))) for d in common]
    return {"common_days": len(common), "first_common": common[0] if common else None,
            "last_common": common[-1] if common else None, "days_any_value_differs": len(diff),
            "first_differing_days": diff[:10], "max_abs_netflow_diff_eth": max(nf) if nf else None}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)
    if a.verify:
        rec = json.loads(ACCESS.read_text("utf-8"))
        bad = [f["path"] for f in rec["files"] if sha256(ROOT / f["path"]) != f["sha256"]]
        bad += [f"{s}/{m}" for (s, m), (_, h) in dev024_expected().items()
                if not zip_path(s, m).exists() or sha256(zip_path(s, m)) != h]
        print("OK" if not bad else f"MISMATCH {bad[:5]}")
        raise SystemExit(2 if bad else 0)

    RAW.mkdir(parents=True, exist_ok=True)
    rec: dict = {"task": "DEV-042", "step": 1,
                 "checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                 "user_agent": UA["User-Agent"], "cap_bytes": CAP_BYTES,
                 "note": "Metadata only. No relation between flows and returns, and no return of any kind, "
                         "was computed in this step.", "files": []}
    total = 0

    def keep(name: str, url: str, body: bytes, **extra) -> pathlib.Path:
        nonlocal total
        p = RAW / name
        p.write_bytes(body)
        total += len(body)
        rec["files"].append({"path": p.relative_to(ROOT).as_posix(), "url": url, "bytes": len(body),
                             "sha256": sha256_bytes(body), **extra})
        return p

    # catalog
    cat = get(CM_CATALOG)
    keep("coinmetrics_eth_flow_catalog.json", CM_CATALOG, cat)
    rec["catalog"] = [{"metric": m.get("metric"), "frequencies": m.get("frequencies")}
                      for d in json.loads(cat).get("data", []) for m in d.get("metrics", [])]

    # API full history
    rows, nxt, pages = [], CM_API_FULL, 0
    while nxt and pages < 6:
        d = json.loads(get(nxt))
        rows.extend(d.get("data", []))
        nxt, pages = d.get("next_page_url"), pages + 1
    body = json.dumps({"url": CM_API_FULL, "pages": pages, "data": rows}).encode()
    keep("coinmetrics_eth_flows_api.json", CM_API_FULL, body, rows=len(rows), **flow_days(rows))
    status = {}
    for r in rows:
        status[r.get("FlowInExNtv-status")] = status.get(r.get("FlowInExNtv-status"), 0) + 1
    rec["api_status_counts"] = status

    # CSV vintage + licence + last commit
    try:
        cb = get(CM_CSV)
        crow = list(csv.DictReader(io.StringIO(cb.decode("utf-8"))))
        cols = list(crow[0].keys()) if crow else []
        keep("coinmetrics_eth.csv", CM_CSV, cb, rows=len(crow),
             columns_present={k: k in cols for k in ("FlowInExNtv", "FlowOutExNtv")}, **flow_days(crow))
        rec["vintage_compare_flows_only"] = vintage_compare(crow, rows)
    except Exception as e:  # recorded, not raised
        rec["csv_error"] = repr(e)[:300]
    for name, url in (("coinmetrics_LICENSE.txt", CM_LICENSE), ("coinmetrics_commits_eth_csv.json", CM_COMMITS)):
        try:
            b = get(url)
            keep(name, url, b)
            if name.endswith(".json"):
                rec["csv_last_commits"] = [{"date": c["commit"]["committer"]["date"],
                                            "message": c["commit"]["message"][:80]} for c in json.loads(b)]
            else:
                rec["licence_first_lines"] = b.decode("utf-8", "replace").splitlines()[:3]
        except Exception as e:
            rec[f"{name}_error"] = repr(e)[:300]

    # DEV-024 verified price zips
    exp = dev024_expected()
    want = {(s, m) for s in SYMBOLS for m in months(FIRST_MONTH, LAST_MONTH)}
    st = {"OK": 0, "MISMATCH": 0, "ERR": 0}
    for (s, m) in sorted(exp):
        size, h = exp[(s, m)]
        p = zip_path(s, m)
        if not (p.exists() and sha256(p) == h):
            try:
                b = get(BV.format(s=s, m=m))
            except Exception:
                st["ERR"] += 1
                continue
            total += len(b)
            if sha256_bytes(b) != h:
                st["MISMATCH"] += 1
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
        st["OK"] += 1
    listing = "\n".join(f"{s}/{m},{exp[(s, m)][1]}" for (s, m) in sorted(exp)) + "\n"
    rec["dev024_binance"] = {"symbols": list(SYMBOLS), "months": [FIRST_MONTH, LAST_MONTH],
                             "expected_files": len(want), "listed_in_dev024": len(exp),
                             "missing_from_dev024": sorted(f"{s}/{m}" for s, m in want - set(exp)),
                             "status_counts": st, "local_root": (RAW / "spot_1d").relative_to(ROOT).as_posix(),
                             "verification": "each zip SHA-256 equal to docs/dev-024-file-checksums.csv",
                             "file_list_sha256": sha256_bytes(listing.encode())}
    rec["total_bytes_transferred"] = total
    rec["under_cap"] = total <= CAP_BYTES
    ACCESS.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in rec.items() if k != "files"}, indent=1)[:4000])
    for f in rec["files"]:
        print(f["path"], f["bytes"], f["sha256"][:16], f.get("flow_first_day"), f.get("flow_last_day"),
              f.get("flow_days"), len(f.get("flow_gaps", [])))


if __name__ == "__main__":
    main()
