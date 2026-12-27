"""DEV-041 step 1: inputs and checksums only (no calendar statistic is computed here).

  python -m research.calendar_study.fetch            # download missing files, write the access record
  python -m research.calendar_study.fetch --verify   # re-hash local files against the access record

Inputs (free, keyless):
  * DEV-037 BTC series: Coin Metrics community API PriceUSD, asset btc, the exact DEV-037 URL,
    saved in the DEV-037 file format ({"data": rows}) so its SHA-256 can be compared with
    docs/dev-037-exposure.json. ETH from the same API (information only).
  * DEV-024 Binance spot 1d monthly zips (weekly top-50 universe incl. delisted coins), every file
    listed in docs/dev-024-file-checksums.csv except tokenized equities (never in the universe),
    each verified against the SHA-256 recorded there.

Files go to gitignored data/dev041/raw/. The access record docs/dev-041-step1-access.json keeps
URL, bytes, SHA-256, rows and first/last day. Transfer cap 60 MB.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import hashlib
import json
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAW = ROOT / "data/dev041/raw"
BINANCE_RAW = RAW / "dev024"
ACCESS = ROOT / "docs/dev-041-step1-access.json"
CHECKSUMS_24 = ROOT / "docs/dev-024-file-checksums.csv"
UA = {"User-Agent": "research-client/1.0"}  # generic, no personal details
CM_BTC_DEV037 = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc"
                 "&metrics=PriceUSD&frequency=1d&start_time=2009-01-01&page_size=10000")
CM_ETH = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=eth"
          "&metrics=PriceUSD&frequency=1d&start_time=2009-01-01&page_size=10000")
DEV037_SHA = "b853d6b0b574fce22d31ce43ab47f45e4b1f958dee6285c4671dff58cdfb5aa9"
BV = "https://data.binance.vision/"
CAP_BYTES = 60 * 1024 * 1024
TOKENIZED_FIRST_MONTH = "2026-06"


def get(url: str, timeout: int = 60, tries: int = 4) -> bytes:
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


def dev024_expected(path=CHECKSUMS_24) -> dict:
    """{(symbol, month): (bytes, sha256)} for every verified DEV-024 file except tokenized equities."""
    rows = {}
    first: dict = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sym, month = r["file"].split("/")
            if r["matches_published"] != "True":
                continue
            rows[(sym, month)] = (int(r["bytes"]), r["sha256"].lower())
            first[sym] = min(first.get(sym, month), month)
    from research.slow_strategies.core import is_tokenized_equity
    return {k: v for k, v in rows.items() if not is_tokenized_equity(k[0], first[k[0]])}


def zip_path(sym: str, month: str) -> pathlib.Path:
    return BINANCE_RAW / sym / f"{sym}-1d-{month}.zip"


def fetch_zip(sym: str, month: str, size: int, sha: str) -> str:
    p = zip_path(sym, month)
    if p.exists() and sha256(p) == sha:
        return "OK"
    url = BV + urllib.parse.quote(f"data/spot/monthly/klines/{sym}/1d/{sym}-1d-{month}.zip")
    try:
        body = get(url)
    except Exception as e:  # noqa: BLE001
        return f"ERR {e!r}"[:120]
    if hashlib.sha256(body).hexdigest() != sha:
        return "MISMATCH"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    return "OK"


def fetch_cm(url: str, name: str) -> pathlib.Path:
    p = RAW / name
    if p.exists():
        return p
    rows, nxt, pages = [], url, 0
    while nxt and pages < 6:
        d = json.loads(get(nxt, timeout=90))
        rows.extend(d.get("data", []))
        nxt, pages = d.get("next_page_url"), pages + 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"data": rows}), encoding="utf-8")  # DEV-037 file format
    return p


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--skip-binance", action="store_true")
    a = ap.parse_args(argv)
    if a.verify:
        rec = json.loads(ACCESS.read_text("utf-8"))
        bad = [f["path"] for f in rec["files"] if sha256(ROOT / f["path"]) != f["sha256"]]
        exp = dev024_expected()
        bad24 = [k for k, (s, h) in exp.items() if not zip_path(*k).exists() or sha256(zip_path(*k)) != h]
        print("OK" if not bad and not bad24 else f"MISMATCH {bad[:5]} {bad24[:5]}")
        raise SystemExit(2 if bad or bad24 else 0)
    files = []
    for url, name, asset in ((CM_BTC_DEV037, "coinmetrics_btc_priceusd.json", "btc"),
                             (CM_ETH, "coinmetrics_eth_priceusd.json", "eth")):
        p = fetch_cm(url, name)
        rows = json.loads(p.read_text("utf-8"))["data"]
        e = {"path": p.relative_to(ROOT).as_posix(), "url": url, "bytes": p.stat().st_size,
             "sha256": sha256(p), "rows": len(rows), "first_day": rows[0]["time"][:10],
             "last_day": rows[-1]["time"][:10], "source": f"coinmetrics_{asset}"}
        if asset == "btc":
            e["dev037_sha256"] = DEV037_SHA
            e["identical_to_dev037_file"] = e["sha256"] == DEV037_SHA
        files.append(e)
        print(name, e["rows"], e["first_day"], e["last_day"], e["sha256"][:12], flush=True)
    b24 = {"status": "skipped"}
    if not a.skip_binance:
        exp = dev024_expected()
        total_exp = sum(s for s, _ in exp.values())
        if total_exp > CAP_BYTES:
            raise SystemExit(f"DEV-024 subset {total_exp} bytes exceeds cap")
        status: dict = {}
        with cf.ThreadPoolExecutor(32) as ex:
            futs = {ex.submit(fetch_zip, s, m, size, h): (s, m) for (s, m), (size, h) in exp.items()}
            for i, f in enumerate(cf.as_completed(futs)):
                r = f.result()
                status[r if r in ("OK", "MISMATCH") else "ERR"] = status.get(
                    r if r in ("OK", "MISMATCH") else "ERR", 0) + 1
                if i % 2000 == 1999:
                    print(i + 1, status, flush=True)
        listing = "\n".join(f"{s}/{m},{h}" for (s, m), (_, h) in sorted(exp.items())) + "\n"
        b24 = {"source": BV + "data/spot/monthly/klines/<SYMBOL>/1d/<SYMBOL>-1d-<YYYY-MM>.zip",
               "local_root": BINANCE_RAW.relative_to(ROOT).as_posix(), "n_files": len(exp),
               "n_symbols": len({s for s, _ in exp}), "bytes": total_exp, "status_counts": status,
               "verification": "each zip SHA-256 equal to docs/dev-024-file-checksums.csv",
               "excluded": "tokenized equities (never in the DEV-024 universe); stablecoin, fiat and "
                           "leveraged tokens were never downloaded by DEV-024",
               "file_list_sha256": hashlib.sha256(listing.encode()).hexdigest()}
        print(json.dumps(b24), flush=True)
    total = sum(f["bytes"] for f in files) + (b24.get("bytes") or 0)
    rec = {"task": "DEV-041", "step": 1,
           "checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "user_agent": UA["User-Agent"], "total_bytes": total, "cap_bytes": CAP_BYTES,
           "note": "Metadata only. No calendar statistic and no return of any kind was computed in this step.",
           "files": files, "dev024_binance": b24}
    ACCESS.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("wrote", ACCESS.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
