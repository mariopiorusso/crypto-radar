"""DEV-029 pageview download (keyless Wikimedia REST API), after the plan commit.

  python -m research.wiki_attention.fetch
Writes data/dev029/pageviews/<sha1(title)>.json and docs/dev-029-data-manifest.json.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import urllib.parse

from .mapping import get_json

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-029-plan.json"
PV = ROOT / "data" / "dev029" / "pageviews"
MANIFEST = ROOT / "docs" / "dev-029-data-manifest.json"
BASE = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
START, END = "20171101", "20261130"


def path_for(title: str) -> pathlib.Path:
    return PV / (hashlib.sha1(title.encode("utf-8")).hexdigest() + ".json")


def url_for(title: str) -> str:
    art = urllib.parse.quote(title.replace(" ", "_"), safe="")
    return f"{BASE}{art}/daily/{START}/{END}"


def main() -> None:
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    titles = sorted({a for a in plan["mapping"]["frozen_table"].values() if a})
    PV.mkdir(parents=True, exist_ok=True)
    rows = []
    for t in titles:
        p = path_for(t)
        if not p.exists():
            d = get_json(url_for(t), pause=0.5)
            items = [] if d is None else d.get("items", [])
            views = {it["timestamp"][:8]: it["views"] for it in items}
            p.write_text(json.dumps({"title": t, "views": views}, ensure_ascii=False), encoding="utf-8")
        d = json.loads(p.read_text(encoding="utf-8"))
        days = sorted(d["views"])
        rows.append({"title": t, "file": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                     "days": len(days), "first": days[0] if days else None, "last": days[-1] if days else None})
        print(t, len(days), flush=True)
    MANIFEST.write_text(json.dumps({
        "task": "DEV-029", "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": BASE + "<ARTICLE>/daily/" + START + "/" + END, "key_required": False,
        "local_root": "data/dev029/pageviews/ (gitignored)", "n_articles": len(rows),
        "total_bytes": sum((PV / r["file"]).stat().st_size for r in rows), "files": rows,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
