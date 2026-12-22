"""DEV-030: parse the Telegram pages into announcement events and freeze the event list.

Reads only the downloaded HTML pages and the 1d candle DATES of data/dev030/daily.json
(to check "already trades on Binance spot USDT"); no price or return is read here.
Writes docs/dev-030-events.csv and docs/dev-030-events-freeze.json (hashes).

Usage: python -m research.listing_events.events
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import html
import io
import json
import pathlib
import re
from typing import Optional

from research.slow_strategies import core as d24

ROOT = pathlib.Path(__file__).resolve().parents[2]
TG = ROOT / "data" / "dev030" / "telegram"
DAILY = ROOT / "data" / "dev030" / "daily.json"
EVENTS_CSV = ROOT / "docs" / "dev-030-events.csv"
FREEZE = ROOT / "docs" / "dev-030-events-freeze.json"

STUDY_START, STUDY_END = "2022-01-01", "2026-11-30"   # announcement dates, inclusive
DEDUPE_DAYS = 7

MSG_RE = re.compile(
    r'data-post="binance_announcements/(\d+)".*?(?:tgme_widget_message_text[^>]*>(.*?)</div>)?'
    r'.*?datetime="([^"]+)"', re.S)
NEG_RE = re.compile(r"delist|remov|suspend|clos|terminat|collateral|tokeni[sz]ed|bstocks|convert option|"
                    r"airdrop|reward|promotion|campaign|giveaway|competition|tournament|\bearn\b.*\bshare\b",
                    re.I)
FUT_RE = re.compile(r"futures.*\b(will launch|will list|launches|lists)\b|perpetual contract", re.I)
MARGIN_RE = re.compile(r"margin.*\b(will add|adds|will list|lists|new pairs?)\b|"
                       r"\b(will add|adds)\b.*\bmargin\b", re.I)
SPOT_RE = re.compile(r"^binance (will list|lists)\b", re.I)
PAREN_RE = re.compile(r"\(([A-Z0-9]{2,15})\)")
PAIR_RE = re.compile(r"\b([A-Z0-9]{2,15})/(?:USDT|BUSD|USDC|BTC|ETH|BNB|FDUSD|TUSD|U|USD1|TRY|EUR)\b")
CONTRACT_RE = re.compile(r"\b([A-Z0-9]{2,20}?)(?:USDT|USDC|BUSD)\b")
BARE_MARGIN_RE = re.compile(r"\badds (.+?) on (?:cross|isolated)", re.I)
TICKER_LIST_RE =re.compile(r"^binance lists ([A-Z0-9 ,&]+)$", re.I)


def strip_multiplier(base: str) -> str:
    for p in ("1000000", "1000", "1M"):
        if base.startswith(p) and len(base) > len(p) + 1:
            return base[len(p):]
    return base


def clean(fragment: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", fragment or "")
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


def parse_pages(pages: list[str]) -> list[dict]:
    """[{post, time_utc, title, text}] unique by post id, sorted by post id."""
    posts = {}
    for body in pages:
        for chunk in body.split('class="tgme_widget_message_wrap')[1:]:
            m = re.search(r'data-post="binance_announcements/(\d+)"', chunk)
            tm = re.search(r'<time[^>]*datetime="([^"]+)"', chunk)
            tx = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', chunk, re.S)
            if not (m and tm):
                continue
            text = clean(tx.group(1)) if tx else ""
            title = text.split("\n")[0].strip()
            t = dt.datetime.fromisoformat(tm.group(1)).astimezone(dt.timezone.utc)
            posts[int(m.group(1))] = {"post": int(m.group(1)), "time_utc": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                      "title": title, "text": text}
    return [posts[k] for k in sorted(posts)]


def classify(title: str) -> Optional[str]:
    if not title or NEG_RE.search(title):
        return None
    if FUT_RE.search(title):
        return "FUTURES"
    if MARGIN_RE.search(title):
        return "MARGIN"
    if SPOT_RE.search(title):
        return "SPOT_LISTING"
    return None


def coins_of(kind: str, title: str, text: str) -> list[str]:
    out: list[str] = []
    if kind == "FUTURES":
        out = [strip_multiplier(b) for b in CONTRACT_RE.findall(title)]
        out += PAREN_RE.findall(title)
    elif kind == "MARGIN":
        out = PAREN_RE.findall(title) + PAIR_RE.findall(title)
        if (m := BARE_MARGIN_RE.search(title)):  # "Binance Adds CELO, COTI on Cross Margin"
            out += [w for w in re.findall(r"(?<![/\w])[A-Z][A-Z0-9]{1,14}(?![/\w])", m.group(1))]
        if not out:  # "Binance Margin Will Add New Pairs - <date>": pairs are in the body
            body = "\n".join(text.split("\n")[1:])
            out = PAIR_RE.findall(body)
    elif kind == "SPOT_LISTING":
        out = PAREN_RE.findall(title)
        if not out and (m := TICKER_LIST_RE.match(title)):
            out = [x for x in re.split(r"[ ,&]+", m.group(1)) if x and x.lower() != "and"]
    res: list[str] = []
    for c in out:
        c = c.upper()
        if c not in res and c not in ("USDT", "BUSD", "USDC", "USD"):
            res.append(c)
    return res


def candidate_events(posts: list[dict]) -> list[dict]:
    """All (post, coin, kind) mentions; 'first' = first mention of (coin, kind) in the whole history."""
    out, first_seen = [], set()
    for p in posts:
        kind = classify(p["title"])
        if not kind:
            continue
        for c in coins_of(kind, p["title"], p["text"]):
            key = (c, kind)
            out.append({**p, "kind": kind, "coin": c, "first_of_kind": key not in first_seen})
            first_seen.add(key)
    return out


def eligibility(ev: dict, daily_dates: dict, first_month: dict) -> str:
    """'' if eligible, else the exclusion reason. Uses candle dates only."""
    d = ev["time_utc"][:10]
    if not (STUDY_START <= d <= STUDY_END):
        return "outside_study_window"
    if not ev["first_of_kind"]:
        return "repeat_mention_of_kind"
    sym = ev["coin"] + "USDT"
    r = d24.exclusion_reason(sym, first_month.get(sym, "9999-99"))
    if r:
        return r
    dates = daily_dates.get(sym)
    prev = (dt.date.fromisoformat(d) - dt.timedelta(days=1)).isoformat()
    if not dates or prev not in dates:
        return "not_on_binance_spot_usdt_before_announcement"
    return ""


def dedupe(evs: list[dict]) -> None:
    """Mark later eligible events of the same coin within DEDUPE_DAYS of a kept one."""
    last: dict[str, dt.datetime] = {}
    for e in sorted(evs, key=lambda e: (e["time_utc"], e["post"])):
        if e["exclusion"]:
            continue
        t = dt.datetime.fromisoformat(e["time_utc"].replace("Z", "+00:00"))
        if e["coin"] in last and t - last[e["coin"]] < dt.timedelta(days=DEDUPE_DAYS):
            e["exclusion"] = "same_coin_within_7d"
            continue
        last[e["coin"]] = t


def build(pages: list[str], daily_dates: dict, first_month: dict) -> list[dict]:
    evs = candidate_events(parse_pages(pages))
    for e in evs:
        e["exclusion"] = eligibility(e, daily_dates, first_month)
    dedupe(evs)
    return evs


FIELDS = ["post", "time_utc", "kind", "coin", "first_of_kind", "exclusion", "title"]


def to_csv(evs: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, FIELDS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for e in evs:
        w.writerow(e)
    return buf.getvalue()


def main() -> None:
    files = sorted(TG.glob("*.html"))
    pages = [f.read_text(encoding="utf-8") for f in files]
    daily = json.loads(DAILY.read_text())
    daily_dates = {s: set(v) for s, v in daily.items()}
    man = json.loads((ROOT / "data" / "dev030" / "daily_manifest.json").read_text())
    evs = build(pages, daily_dates, man["first_month_by_symbol"])
    text = to_csv(evs)
    EVENTS_CSV.write_text(text, encoding="utf-8", newline="\n")
    page_hash = hashlib.sha256("".join(f"{f.name} {hashlib.sha256(f.read_bytes()).hexdigest()}\n"
                                       for f in files).encode()).hexdigest()
    elig = [e for e in evs if not e["exclusion"]]
    counts: dict = {}
    for e in evs:
        counts.setdefault(e["kind"], {}).setdefault(e["exclusion"] or "ELIGIBLE", 0)
        counts[e["kind"]][e["exclusion"] or "ELIGIBLE"] += 1
    freeze = {"frozen_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "events_csv_sha256": hashlib.sha256(text.encode()).hexdigest(),
              "telegram_pages": len(files), "telegram_pages_combined_sha256": page_hash,
              "daily_archive_combined_sha256": man["combined_sha256"],
              "n_eligible": len(elig), "n_eligible_posts": len({e["post"] for e in elig}),
              "counts_by_kind_and_status": counts}
    FREEZE.write_text(json.dumps(freeze, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(freeze, indent=1))


if __name__ == "__main__":
    main()
