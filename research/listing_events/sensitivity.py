"""DEV-030 post-hoc, DESCRIPTIVE sensitivity (added after review of PR 55; not pre-registered).

Problem: the frozen rule "first margin mention of the coin in the channel" also admits coins that
were already on margin for years, when their first matched post is a new-pair addition (e.g. post
3719 "BTC/USDC, ETH/USDC, SOL/ETH ... on Isolated Margin", or "Binance Margin Will Add New Pairs").
This script re-summarises the PRIMARY rule (+30 min -> +24 h, 0.5% cost) after dropping events whose
coin appears in its post only as a BASE/QUOTE pair or in a "New Pairs" post. It reads the frozen
docs/dev-030-events.csv and the already computed data/dev030/results/events.jsonl; it changes
neither the frozen CSV, the plan nor the pre-registered verdict.

It also renders the event-count table of docs/dev-030-results.md from docs/dev-030-events-freeze.json.

Usage: python -m research.listing_events.sensitivity
"""
from __future__ import annotations

import csv
import io
import json
import pathlib
import re

from . import core
from .events import BARE_MARGIN_RE, PAREN_RE

ROOT = pathlib.Path(__file__).resolve().parents[2]
EVENTS_CSV = ROOT / "docs" / "dev-030-events.csv"
FREEZE = ROOT / "docs" / "dev-030-events-freeze.json"
JSONL = ROOT / "data" / "dev030" / "results" / "events.jsonl"
OUT = ROOT / "docs" / "dev-030-sensitivity.json"
PLAN_SHA = ROOT / "docs" / "prereg" / "dev-030-plan.sha256"

NEW_PAIRS_RE = re.compile(r"\bnew pairs?\b", re.I)
TICKER_RE = re.compile(r"(?<![/\w])[A-Z][A-Z0-9]{1,14}(?![/\w])")


def asset_mentions(title: str) -> set[str]:
    """Coins named as assets in the title: '(XYZ)' or a bare ticker in 'Adds X, Y on Cross Margin'."""
    out = {c.upper() for c in PAREN_RE.findall(title)}
    if (m := BARE_MARGIN_RE.search(title)):
        out |= set(TICKER_RE.findall(m.group(1)))
    return out


def pair_only(coin: str, title: str) -> bool:
    """True if the coin is in its post only as a BASE/QUOTE pair or the post is a 'New Pairs' post."""
    return bool(NEW_PAIRS_RE.search(title)) or coin.upper() not in asset_mentions(title)


def counts_table(freeze: dict) -> str:
    """Markdown event-count table generated from the freeze JSON (no hand-typed numbers)."""
    cols = ["ELIGIBLE", "not_on_binance_spot_usdt_before_announcement", "repeat_mention_of_kind",
            "stablecoin", "same_coin_within_7d", "outside_study_window"]
    names = {"MARGIN": "Margin additions", "SPOT_LISTING": "Spot listings", "FUTURES": "Futures launches"}
    c = freeze["counts_by_kind_and_status"]
    lines = ["| Kind | Mentions (all years) | Eligible | Not on spot USDT the day before | Repeat mention of kind "
             "| Stablecoin | Same coin within 7 d | Outside 2022-01-01..2026-11-30 |",
             "|---|---|---|---|---|---|---|---|"]
    for k in ("MARGIN", "SPOT_LISTING", "FUTURES"):
        row = c.get(k, {})
        unknown = set(row) - set(cols)
        if unknown:
            raise ValueError(f"unexpected status {unknown}")
        cells = [str(row.get(s, 0)) for s in cols]
        cells[0] = f"**{cells[0]}**"
        lines.append(f"| {names[k]} | {sum(row.values())} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    rows = [r for r in csv.DictReader(io.StringIO(EVENTS_CSV.read_text(encoding="utf-8"))) if not r["exclusion"]]
    flag = {(r["post"], r["coin"]): pair_only(r["coin"], r["title"]) for r in rows}
    results = [json.loads(x) for x in JSONL.read_text().splitlines()]
    results.sort(key=lambda d: (d["time_utc"], int(d["post"]), d["coin"]))
    with_pre = [d for d in results if d.get("pre_price")]
    e, x, cost = core.PRIMARY
    leg = f"{e}_{x}"
    out = {"task": "DEV-030", "type": "post-hoc descriptive sensitivity, NOT pre-registered; "
                                      "the pre-registered verdict is unchanged",
           "plan_sha256": PLAN_SHA.read_text().split()[0],
           "rule": "buy at announcement +30 min, sell at +24 h, cost 0.5% round trip",
           "exclusion": "events whose coin appears in its post only as a BASE/QUOTE pair, or in a 'New Pairs' post",
           "n_frozen_eligible": len(rows), "n_frozen_flagged_pair_only": sum(flag.values()),
           "flagged_pair_only_events": sorted(f"{p}:{c}" for (p, c), v in flag.items() if v)}
    for name, keep in (("all_primary", lambda d: True),
                       ("excluding_pair_only", lambda d: not flag[(d["post"], d["coin"])]),
                       ("pair_only", lambda d: flag[(d["post"], d["coin"])])):
        sel = [d for d in with_pre if keep(d) and core.excess(d[leg], cost) is not None]
        s = core.summarize([core.excess(d[leg], cost) for d in sel], [d["post"] for d in sel])
        if sel:
            s["mean_gross"] = sum(d[leg]["gross"] for d in sel) / len(sel)
            s["mean_control"] = sum(d[leg]["control"] for d in sel) / len(sel)
        out[name] = {**s, "criteria_if_applied": core.verdict(s)}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(counts_table(freeze))
    print(json.dumps({k: v for k, v in out.items() if k != "flagged_pair_only_events"}, indent=1))


if __name__ == "__main__":
    main()
