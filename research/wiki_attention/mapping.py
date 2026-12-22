"""DEV-029 coin -> en.wikipedia article mapping (titles and page metadata only).

Rule (frozen in docs/prereg/dev-029-plan.json):
  For each base asset that ever enters the DEV-024 top-50 universe (2018-01..2026-11),
  take its project name from names.NAMES and try these candidate titles in order:
      "<name> (cryptocurrency)", "<name> (blockchain)", "<name> (blockchain platform)",
      "<name> (token)", "<name>"
  A candidate is accepted if the page exists on en.wikipedia (redirects followed to the
  final title), is not a disambiguation page, and its resolved title or Wikidata short
  description matches CRYPTO_RE. The first accepted candidate wins; the article title
  stored is the final (post-redirect) title. Otherwise the coin is UNMAPPED.
Only the MediaWiki query API (page existence / redirects / pageprops) is used.

  python -m research.wiki_attention.mapping   -> data/dev029/mapping_resolved.json
"""
from __future__ import annotations

import json
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .names import NAMES

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "dev029" / "mapping_resolved.json"
API = "https://en.wikipedia.org/w/api.php"
UA = "research-script/1.0 (offline academic research; generic client)"
SUFFIXES = (" (cryptocurrency)", " (blockchain)", " (blockchain platform)", " (token)",
            " (payment network)", " (distributed ledger)", " (network)", " (platform)", " (company)", "")
CRYPTO_RE = re.compile(
    r"crypto|blockchain|token|coin|decentrali[sz]ed|defi|bitcoin|ethereum|smart contract|"
    r"distributed ledger|web3|stablecoin|dapp|digital currency|virtual currency|play-to-earn", re.I)
GENERIC = {"coin", "token", "network", "protocol", "finance", "chain", "blockchain", "meme", "crypto",
           "cryptocurrency", "the", "platform", "technology", "labs", "digital", "company", "payment",
           "distributed", "ledger"}


def _words(s: str) -> set:
    s = re.sub(r"\(.*?\)", " ", s.lower())
    return {w for w in re.findall(r"[a-z0-9]+", s) if len(w) >= 3 and w not in GENERIC}


def redirect_ok(asked: str, final: str) -> bool:
    """A redirect is kept only if a distinctive word (>= 3 chars, not GENERIC) of the final
    title is contained in a word of the project name or vice versa (e.g. Worldcoin -> World)."""
    if asked == final:
        return True
    a, f = _words(asked), _words(final)
    return any(x in y or y in x for x in a for y in f)


def candidates(name: str) -> list[str]:
    return [name + s for s in SUFFIXES]


def http_json(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    return get_json(url)


def get_json(url: str, tries: int = 8, pause: float = 1.5):
    """GET JSON with a generic UA; honours HTTP 429 Retry-After. Returns None on 404."""
    for i in range(tries):
        time.sleep(pause)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            wait = float(e.headers.get("retry-after") or 5 * (i + 1)) if e.code == 429 else 3 * (i + 1)
            time.sleep(min(wait, 90))
        except Exception:  # noqa: BLE001 - retry transient network errors
            time.sleep(3 * (i + 1))
    raise RuntimeError("request failed: " + url)


def resolve_titles(titles: list[str]) -> dict:
    """{asked title: {"final": title or None, "disambig": bool, "shortdesc": str}}"""
    out = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        d = http_json({"action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                       "prop": "pageprops", "ppprop": "disambiguation|wikibase-shortdesc",
                       "titles": "|".join(chunk)})
        q = d.get("query", {})
        step = {}
        for n in q.get("normalized", []):
            step[n["from"]] = n["to"]
        redir = {r["from"]: r["to"] for r in q.get("redirects", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for t in chunk:
            cur = step.get(t, t)
            cur = redir.get(cur, cur)
            p = pages.get(cur)
            if p is None or p.get("missing") or p.get("invalid"):
                out[t] = {"final": None, "disambig": False, "shortdesc": ""}
            else:
                pp = p.get("pageprops", {})
                out[t] = {"final": p["title"], "disambig": "disambiguation" in pp,
                          "shortdesc": pp.get("wikibase-shortdesc", "")}
    return out


def accept(info: dict, asked: str = "") -> bool:
    if not info["final"] or info["disambig"]:
        return False
    if asked and not redirect_ok(asked, info["final"]):
        return False
    return bool(CRYPTO_RE.search(info["final"]) or CRYPTO_RE.search(info["shortdesc"]))


def choose(name: str, resolved: dict) -> dict:
    for c in candidates(name):
        info = resolved.get(c)
        if info and accept(info, c):
            return {"article": info["final"], "via": c, "shortdesc": info["shortdesc"]}
    return {"article": None, "via": None, "shortdesc": ""}


def main() -> None:
    members = json.loads((ROOT / "data" / "dev029" / "universe_members.json").read_text(encoding="utf-8"))
    missing = sorted(set(members) - set(NAMES))
    if missing:
        raise SystemExit(f"no name for {missing}")
    titles = sorted({c for b in members for c in candidates(NAMES[b])})
    resolved = resolve_titles(titles)
    table = {b: {"name": NAMES[b], **choose(NAMES[b], resolved)} for b in sorted(members)}
    OUT.write_text(json.dumps({"table": table, "resolved": resolved}, indent=1, ensure_ascii=False),
                   encoding="utf-8")
    n = sum(1 for v in table.values() if v["article"])
    print(f"mapped {n} of {len(table)}")


if __name__ == "__main__":
    main()
