"""DEV-038 data step: copy the DEV-024 BTCUSDT/ETHUSDT daily zips (read-only source) into
gitignored data/dev038/raw/ and verify each against docs/dev-024-file-checksums.csv.

  python -m research.allocation.data --source <earlier workspace>/data/dev024/raw

Stops (exit code 2) on any missing file or checksum mismatch. Computes no return figure.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import pathlib
import shutil
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CHECKSUMS = ROOT / "docs/dev-024-file-checksums.csv"
RAW = ROOT / "data/dev038/raw"
SYMBOLS = ("BTCUSDT", "ETHUSDT")


def expected_checksums(path=CHECKSUMS, symbols=SYMBOLS) -> dict:
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sym, month = r["file"].split("/")
            if sym in symbols:
                out[(sym, month)] = (int(r["bytes"]), r["sha256"].lower(), r["matches_published"])
    return out


def zip_name(sym: str, month: str) -> str:
    return f"{sym}-1d-{month}.zip"


def verify_dir(raw: pathlib.Path, expected: dict) -> list:
    """Return a list of problems (empty if every expected file is present and matches)."""
    problems = []
    for (sym, month), (size, sha, pub) in sorted(expected.items()):
        p = raw / sym / zip_name(sym, month)
        if not p.exists():
            problems.append(f"missing {sym}/{month}")
            continue
        b = p.read_bytes()
        if len(b) != size or hashlib.sha256(b).hexdigest() != sha or pub != "True":
            problems.append(f"mismatch {sym}/{month}")
    return problems


def parse_ts(v: str) -> dt.date:
    t = int(v)
    if t > 10**14:  # Binance spot files switched to microseconds in 2025
        t //= 1000
    return dt.datetime.fromtimestamp(t / 1000, tz=dt.timezone.utc).date()


def load_closes(raw: pathlib.Path, sym: str) -> dict:
    """{date: close} from every monthly zip of `sym` (close = column index 4)."""
    out = {}
    for p in sorted((raw / sym).glob(f"{sym}-1d-*.zip")):
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
                for row in csv.reader(io.TextIOWrapper(z.open(name), encoding="utf-8")):
                    if not row or not row[0].strip().isdigit():
                        continue  # header line, if any
                    out[parse_ts(row[0])] = float(row[4])
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=False, help="read-only DEV-024 raw dir to copy from")
    a = ap.parse_args(argv)
    exp = expected_checksums()
    if a.source:
        src = pathlib.Path(a.source)
        for (sym, month) in exp:
            s = src / sym / zip_name(sym, month)
            d = RAW / sym / zip_name(sym, month)
            if s.exists() and not d.exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(s, d)
    problems = verify_dir(RAW, exp)
    n = len(exp)
    if problems:
        print(f"BLOCKED: {len(problems)} of {n} files fail: {problems[:10]}")
        raise SystemExit(2)
    total = sum(v[0] for v in exp.values())
    print(f"OK: {n} files ({total} bytes) match docs/dev-024-file-checksums.csv")


if __name__ == "__main__":
    main()
