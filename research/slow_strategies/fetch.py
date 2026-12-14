"""DEV-024 data download: Binance spot 1d monthly klines (keyless) with checksum verification.

Usage: python -m research.slow_strategies.fetch [--limit N]

Reads data/dev024/inventory.json (from inventory.py). Downloads every 1d monthly zip of
2017-08..2026-11 for each USDT pair except stablecoins, fiat and leveraged tokens
(tokenized equities are downloaded only for the information check in the plan). Each zip
is verified against its published .CHECKSUM. Resumable: verified files are recorded in
data/dev024/verified.json and skipped next time. Writes docs/dev-024-data-manifest.json
(summary) and docs/dev-024-file-checksums.csv (one row per file).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import pathlib
import threading
import urllib.parse

from . import core
from .inventory import BV, get

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "dev024"
RAW = DATA / "raw"
VERIFIED = DATA / "verified.json"
MANIFEST = ROOT / "docs" / "dev-024-data-manifest.json"
CSV = ROOT / "docs" / "dev-024-file-checksums.csv"
LAST_MONTH = "2026-11"
CAP = 200 * 1024 * 1024


def wanted(inv: dict) -> list[tuple[str, str]]:
    out = []
    for sym, months in sorted(inv["months"].items()):
        reason = core.exclusion_reason(sym, months[0])
        if reason in ("stablecoin", "fiat", "leveraged_token"):
            continue
        out += [(sym, m) for m in months if m <= LAST_MONTH]
    return out


def rel(sym: str, m: str) -> str:
    """URL path (percent-encoded: a few symbols have non-ASCII names)."""
    return urllib.parse.quote(f"data/spot/monthly/klines/{sym}/1d/{sym}-1d-{m}.zip")


def local(sym: str, m: str) -> pathlib.Path:
    return RAW / sym / f"{sym}-1d-{m}.zip"


def fetch_one(sym: str, m: str) -> dict:
    st, ck = get(BV + rel(sym, m) + ".CHECKSUM")
    if st != 200:
        return {"status": f"CHECKSUM_HTTP_{st}"}
    expected = ck.decode().split()[0].lower()
    p = local(sym, m)
    if not (p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == expected):
        st, body = get(BV + rel(sym, m))
        if st != 200:
            return {"status": f"HTTP_{st}"}
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
    got = hashlib.sha256(p.read_bytes()).hexdigest()
    return {"status": "VERIFIED" if got == expected else "CHECKSUM_MISMATCH", "sha256": got,
            "published_sha256": expected, "bytes": p.stat().st_size}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="max files to fetch this run (0 = all)")
    a = ap.parse_args(argv)
    inv = json.loads((DATA / "inventory.json").read_text())
    todo = wanted(inv)
    done = json.loads(VERIFIED.read_text()) if VERIFIED.exists() else {}
    pending = [(s, m) for s, m in todo if done.get(f"{s}/{m}", {}).get("status") != "VERIFIED"]
    if a.limit:
        pending = pending[:a.limit]
    print(f"{len(todo)} wanted, {len(pending)} to fetch", flush=True)
    lock = threading.Lock()
    with cf.ThreadPoolExecutor(24) as ex:
        futs = {ex.submit(fetch_one, s, m): (s, m) for s, m in pending}
        for i, f in enumerate(cf.as_completed(futs)):
            s, m = futs[f]
            with lock:
                done[f"{s}/{m}"] = f.result()
            if i % 1000 == 999:
                VERIFIED.write_text(json.dumps(done))
                print(i + 1, flush=True)
    VERIFIED.write_text(json.dumps(done))

    todo_keys = {f"{s}/{m}" for s, m in todo}
    rows = [(k, v) for k, v in sorted(done.items()) if k in todo_keys]
    total = sum(v.get("bytes", 0) for _, v in rows)
    counts: dict[str, int] = {}
    for _, v in rows:
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    digest = hashlib.sha256()
    lines = ["file,bytes,sha256,matches_published"]
    for k, v in rows:
        line = f"{k},{v.get('bytes', '')},{v.get('sha256', '')},{v['status'] == 'VERIFIED'}"
        lines.append(line)
        digest.update((line + "\n").encode())
    CSV.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    excluded = {}
    for sym, months in inv["months"].items():
        r = core.exclusion_reason(sym, months[0])
        if r:
            excluded.setdefault(r, []).append(sym)
    manifest = {
        "task": "DEV-024", "plan": "docs/prereg/dev-024-plan.json",
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": BV + "data/spot/monthly/klines/<SYMBOL>/1d/<SYMBOL>-1d-<YYYY-MM>.zip",
        "local_root": "data/dev024/raw/<SYMBOL>/ (gitignored)", "months": ["2017-08", LAST_MONTH],
        "n_symbols": len({k.split('/')[0] for k, _ in rows}), "n_files": len(rows),
        "total_bytes": total, "cap_bytes": CAP, "under_cap": total <= CAP, "status_counts": counts,
        "verification": "each zip's SHA-256 compared with its published .CHECKSUM",
        "per_file_checksums": "docs/dev-024-file-checksums.csv",
        "per_file_checksums_sha256": digest.hexdigest(),
        "excluded_not_downloaded": {k: sorted(v) for k, v in excluded.items() if k != "tokenized_equity"},
        "tokenized_equity_downloaded_for_information_only": sorted(excluded.get("tokenized_equity", [])),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in manifest.items() if not k.startswith(("excluded", "tokenized"))},
                     indent=1))


if __name__ == "__main__":
    main()
