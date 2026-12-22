"""DEV-030 step 1/2: download the public, keyless web preview of Binance's official
Telegram announcement channel (https://t.me/s/binance_announcements).

Plain GET of public HTML pages (no login, no key, no API token); t.me has no robots.txt
(HTTP 404 on 2026-12-22). One request per second. Pages are stored unmodified in
gitignored data/dev030/telegram/ and hashed in data/dev030/telegram_manifest.json.

Usage: python -m research.listing_events.fetch_telegram [--stop-before 2021-12-01]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "dev030" / "telegram"
MANIFEST = ROOT / "data" / "dev030" / "telegram_manifest.json"
BASE = "https://t.me/s/binance_announcements"
UA = {"User-Agent": "research-script/1.0 (offline academic research; generic client)"}
POST_RE = re.compile(r'data-post="binance_announcements/(\d+)"')
TIME_RE = re.compile(r'datetime="([^"]+)"')


def get(url: str, tries: int = 4) -> bytes:
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.read()
        except Exception:
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"failed: {url}")


def combined_hash(pages: list[dict]) -> str:
    h = hashlib.sha256()
    for p in sorted(pages, key=lambda p: p["file"]):
        h.update(f"{p['file']} {p['sha256']}\n".encode())
    return h.hexdigest()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stop-before", default="2021-12-01")
    ap.add_argument("--before", type=int, default=None, help="continue from this post id")
    ap.add_argument("--manifest", default=str(MANIFEST))
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"source": BASE, "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "user_agent": UA["User-Agent"], "pages": []}
    before = a.before
    while True:
        url = BASE if before is None else f"{BASE}?before={before}"
        body = get(url)
        text = body.decode("utf-8", "replace")
        ids = [int(x) for x in POST_RE.findall(text)]
        times = TIME_RE.findall(text)
        if not ids:
            break
        name = f"page_before_{before or 'latest'}.html"
        (OUT / name).write_bytes(body)
        manifest["pages"].append({"file": name, "url": url, "sha256": hashlib.sha256(body).hexdigest(),
                                  "min_post": min(ids), "max_post": max(ids),
                                  "min_time": min(times) if times else None})
        print(name, min(ids), min(times) if times else None, flush=True)
        if (times and min(times) < a.stop_before) or min(ids) <= 1:
            break
        before = min(ids)
        time.sleep(1.0)
    manifest["combined_sha256"] = combined_hash(manifest["pages"])
    pathlib.Path(a.manifest).write_text(json.dumps(manifest, indent=1))
    print("pages", len(manifest["pages"]), "combined", manifest["combined_sha256"])


if __name__ == "__main__":
    main()
