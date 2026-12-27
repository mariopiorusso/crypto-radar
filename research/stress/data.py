"""DEV-039 data step: copy the verified inputs of DEV-038 / DEV-037 / DEV-035 (read-only sources)
into gitignored data/dev039/raw/ and verify each against its recorded checksum. Optionally fetch
the 2017 and 2018 Treasury bill CSVs (same keyless source and URL pattern as DEV-035).

  python -m research.stress.data --binance <dir> --coinmetrics <file> --bills <dir> [--fetch-bills]

Computes no return figure. Exit code 2 on any missing file or mismatch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil

from research.allocation.data import expected_checksums, verify_dir, zip_name

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAW = ROOT / "data/dev039/raw"
BINANCE = RAW / "binance"
COINMETRICS = RAW / "coinmetrics_api_priceusd.json"
BILLS = RAW / "treasury_bills"
DEV035_MANIFEST = ROOT / "docs/dev-035-data-manifest.json"
DEV037_SHA = "b853d6b0b574fce22d31ce43ab47f45e4b1f958dee6285c4671dff58cdfb5aa9"  # docs/dev-037-exposure.json
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            "daily-treasury-rates.csv/{y}/all?type=daily_treasury_bill_rates"
            "&field_tdr_date_value={y}&page&_format=csv")
EXTRA_BILL_YEARS = (2017, 2018)


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def bill_name(y: int) -> str:
    return f"daily_treasury_bill_rates_{y}.csv"


def dev035_bill_checksums() -> dict:
    m = json.loads(DEV035_MANIFEST.read_text("utf-8"))["files"]
    out = {}
    for k, v in m.items():
        if "/treasury_bills/" in k:
            out[pathlib.PurePosixPath(k).name] = v["sha256"]
    return out


def bill_checksums(plan: dict | None = None) -> dict:
    """{file name: sha256} for every bill CSV: DEV-035 manifest plus the plan's extra years."""
    out = dev035_bill_checksums()
    if plan is not None:
        out.update(plan["data"]["bill_extra_files_sha256"])
    return out


def verify_all(plan: dict | None = None) -> list:
    problems = [f"binance {p}" for p in verify_dir(BINANCE, expected_checksums())]
    if not COINMETRICS.exists() or sha256(COINMETRICS) != DEV037_SHA:
        problems.append("coinmetrics file missing or mismatch")
    for name, sha in bill_checksums(plan).items():
        p = BILLS / name
        if not p.exists() or sha256(p) != sha:
            problems.append(f"bill {name} missing or mismatch")
    return problems


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binance")
    ap.add_argument("--coinmetrics")
    ap.add_argument("--bills")
    ap.add_argument("--fetch-bills", action="store_true")
    a = ap.parse_args(argv)
    if a.binance:
        for (sym, month) in expected_checksums():
            s = pathlib.Path(a.binance) / sym / zip_name(sym, month)
            d = BINANCE / sym / zip_name(sym, month)
            if s.exists() and not d.exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(s, d)
    if a.coinmetrics and not COINMETRICS.exists():
        COINMETRICS.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(a.coinmetrics, COINMETRICS)
    if a.bills:
        for name in dev035_bill_checksums():
            s, d = pathlib.Path(a.bills) / name, BILLS / name
            if s.exists() and not d.exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(s, d)
    if a.fetch_bills:
        from research.funding_carry.fetch import get  # generic User-Agent, retries
        for y in EXTRA_BILL_YEARS:
            p = BILLS / bill_name(y)
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(get(TREASURY.format(y=y)))
            print(f"{p.name}: {p.stat().st_size} bytes sha256 {sha256(p)}")
    problems = verify_all()
    if problems:
        print(f"BLOCKED: {problems[:10]}")
        raise SystemExit(2)
    print("OK: binance zips, coinmetrics file and DEV-035 bill CSVs match their recorded checksums")


if __name__ == "__main__":
    main()
