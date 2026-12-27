"""DEV-040 step 1: download the free, keyless inputs and record their SHA-256 (no return computed).

  python -m research.dip_study.fetch            # download missing files, write the access record
  python -m research.dip_study.fetch --verify   # only re-hash local files against the access record

Files go to gitignored data/dev040/raw/. The access record docs/dev-040-step1-access.json holds
URL, bytes, SHA-256, first/last day and the publication-delay facts of each source. This step
computes no price return of any kind.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAW = ROOT / "data/dev040/raw"
ACCESS = ROOT / "docs/dev-040-step1-access.json"
UA = {"User-Agent": "research-client/1.0"}  # generic, no personal details
CM_API = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets={a}"
          "&metrics=PriceUSD&frequency=1d&start_time=2010-01-01&end_time=2026-12-26&page_size=10000")
FNG_URL = "https://api.alternative.me/fng/?limit=0&format=json"
GPR_DTA = "https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.dta"
GPR_XLS = "https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls"
BV = "https://data.binance.vision/"
FAPI = "https://fapi.binance.com/fapi/v1/fundingRate"
CAP_BYTES = 60 * 1024 * 1024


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


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def months(start: str, end: str) -> list:
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fetch_cm(asset: str) -> pathlib.Path:
    p = RAW / f"coinmetrics_{asset}_priceusd.json"
    if p.exists():
        return p
    rows, url, pages = [], CM_API.format(a=asset), 0
    while url and pages < 6:
        d = json.loads(get(url))
        rows.extend(d.get("data", []))
        url, pages = d.get("next_page_url"), pages + 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"url": CM_API.format(a=asset), "data": rows}))
    return p


def fetch_simple(url: str, name: str) -> pathlib.Path:
    p = RAW / name
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(get(url))
    return p


def fetch_bv_funding(ym: str):
    rel = f"data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{ym}.zip"
    p = RAW / "funding_bv" / f"BTCUSDT-fundingRate-{ym}.zip"
    expected = get(BV + rel + ".CHECKSUM").decode().split()[0].lower()
    if not (p.exists() and sha256(p) == expected):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(get(BV + rel))
    return p, expected


def fetch_fapi_2019() -> pathlib.Path:
    p = RAW / "funding_fapi_2019.json"
    if not p.exists():
        start = int(dt.datetime(2019, 9, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
        end = int(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) - 1
        url = f"{FAPI}?symbol=BTCUSDT&startTime={start}&endTime={end}&limit=1000"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"url": url, "data": json.loads(get(url))}))
    return p


def entry(p: pathlib.Path, url: str, **extra) -> dict:
    return {"path": p.relative_to(ROOT).as_posix(), "url": url, "bytes": p.stat().st_size,
            "sha256": sha256(p), **extra}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)
    if a.verify:
        rec = json.loads(ACCESS.read_text("utf-8"))
        bad = [f["path"] for f in rec["files"] if not (ROOT / f["path"]).exists()
               or sha256(ROOT / f["path"]) != f["sha256"]]
        print("OK" if not bad else f"MISMATCH {bad[:10]}")
        raise SystemExit(2 if bad else 0)
    files = []
    for asset in ("btc", "eth"):
        p = fetch_cm(asset)
        rows = json.loads(p.read_text("utf-8"))["data"]
        files.append(entry(p, CM_API.format(a=asset), source="coinmetrics", rows=len(rows),
                           first_day=rows[0]["time"][:10], last_day=rows[-1]["time"][:10]))
    p = fetch_simple(FNG_URL, "fear_greed.json")
    fr = json.loads(p.read_text("utf-8"))["data"]
    days = sorted(dt.datetime.fromtimestamp(int(r["timestamp"]), dt.timezone.utc).date().isoformat()
                  for r in fr)
    files.append(entry(p, FNG_URL, source="fear_greed", rows=len(fr), first_day=days[0], last_day=days[-1]))
    for url, name in ((GPR_DTA, "data_gpr_daily_recent.dta"), (GPR_XLS, "data_gpr_daily_recent.xls")):
        files.append(entry(fetch_simple(url, name), url, source="gpr"))
    p = fetch_fapi_2019()
    d = json.loads(p.read_text("utf-8"))
    files.append(entry(p, d["url"], source="funding_fapi", rows=len(d["data"])))
    for ym in months("2020-01", "2026-11"):
        p, exp = fetch_bv_funding(ym)
        files.append(entry(p, BV + f"data/futures/um/monthly/fundingRate/BTCUSDT/{p.name}",
                           source="funding_bv", published_sha256=exp, checksum_ok=sha256(p) == exp))
    total = sum(f["bytes"] for f in files)
    rec = {"task": "DEV-040", "step": 1,
           "checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "user_agent": UA["User-Agent"], "total_bytes": total, "cap_bytes": CAP_BYTES,
           "note": "Metadata only. No price return of any kind was computed in this step.",
           "files": files}
    if ACCESS.exists():  # keep hand-written publication facts
        old = json.loads(ACCESS.read_text("utf-8"))
        for k in ("publication", "gpr_parsed"):
            if k in old:
                rec[k] = old[k]
    ACCESS.write_text(json.dumps(rec, indent=1) + "\n", newline="\n")
    print(json.dumps({k: v for k, v in rec.items() if k != "files"}, indent=1))
    print(sum(1 for f in files if f.get("checksum_ok") is False), "binance checksum mismatches")


if __name__ == "__main__":
    main()
