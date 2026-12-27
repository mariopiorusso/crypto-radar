"""DEV-043: one-shot access probes for free keyless information sources.

Metadata only. Each probe makes one real request (generic User-Agent, no key, no
sign-up), stores the raw reply under data/dev043/raw/ (gitignored) and records
status, size, SHA-256 and a few facts (start date, coverage) read from the reply.
No signal, no return and no relation to prices is computed here.

This is not a collector: it runs once by hand and schedules nothing.

Usage:
    python scripts/dev043_probe_sources.py            # run probes, write log
    python scripts/dev043_probe_sources.py --only gdelt_doc_timeline
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

UA = "research-client/1.0"  # generic, no personal details
DEFAULT_CAP = 3_000_000
TOTAL_CAP = 60_000_000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "data", "dev043", "raw")
LOG_PATH = os.path.join(ROOT, "data", "dev043", "probe-log.json")
DOC_LOG = os.path.join(ROOT, "docs", "dev-043-access-log.json")


# ---------------------------------------------------------------- helpers (tested)
def ms_to_day(ms) -> str:
    return dt.datetime.fromtimestamp(int(ms) / 1000, dt.timezone.utc).strftime("%Y-%m-%d")


def s_to_day(s) -> str:
    return dt.datetime.fromtimestamp(int(s), dt.timezone.utc).strftime("%Y-%m-%d")


def csv_head_facts(text: str, cols_of_interest=()) -> dict:
    """Header and first data row of a CSV fragment (first line must be the header)."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return {"columns": 0}
    header = rows[0]
    first = rows[1] if len(rows) > 1 and len(rows[1]) == len(header) else None
    out = {"columns": len(header),
           "first_row_day": (first[0][:10] if first else None)}
    for c in cols_of_interest:
        out["has_" + c] = c in header
    return out


def csv_last_day(tail_text: str):
    """Date in the first column of the last complete line of a CSV tail fragment."""
    lines = [ln for ln in tail_text.strip().splitlines() if ln]
    for ln in reversed(lines):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", ln)
        if m:
            return m.group(1)
    return None


KEY_PATTERNS = re.compile(
    r"api[ _-]?key|apikey|unauthori[sz]ed|missing.*key|invalid.*key|x-api-key|"
    r"authentication|not authorized|sign ?up|subscription|forbidden|pro[- ]api",
    re.I)


def needs_key(status: int, body_text: str) -> bool:
    """True when the reply says a key, sign-up or plan is required."""
    head = (body_text or "")[:2000]
    if status in (401, 402):
        return True
    if status in (400, 403, 429):
        return bool(KEY_PATTERNS.search(head))
    if status == 200:  # some APIs answer 200 with an error message about the key
        return bool(re.search(r'"(error|message|result)"\s*:\s*"[^"]*(api ?key|unauthori)', head, re.I))
    return False


def first_date_in(text: str):
    m = re.search(r"(19|20)\d{2}-\d{2}-\d{2}", text)
    return m.group(0) if m else None


# ---------------------------------------------------------------- probe list
def _j(body):
    return json.loads(body.decode("utf-8", "replace"))


def _cm_ts(body):
    d = _j(body)
    rows = d.get("data", [])
    if not rows:
        return {"error": str(d.get("error", d))[:200]}
    return {"first_row_day": rows[0].get("time", "")[:10], "rows_in_page": len(rows),
            "assets_returned": sorted({r.get("asset") for r in rows})}


def llama_chain_first_days(text: str) -> dict:
    """First tvl date per chain from a (possibly truncated) DefiLlama protocol reply."""
    out = {}
    for name, ts in re.findall(r'"([^"{}]+)":\{"tvl":\[\{"date":(\d+)', text):
        out.setdefault(name, s_to_day(ts))
    return out


def _llama_cex(body):
    text = body.decode("utf-8", "replace")
    try:
        d = json.loads(text)
    except ValueError:  # truncated at the cap: read what is there
        firsts = llama_chain_first_days(text)
        m = re.search(r'"chains":\[([^\]]*)\]', text)
        chains = re.findall(r'"([^"]+)"', m.group(1)) if m else []
        return {"truncated": True, "chains_listed": len(chains), "chains_sample": chains[:15],
                "first_day_by_chain_seen": firsts,
                "earliest_first_day": min(firsts.values()) if firsts else None}
    tvl = d.get("tvl") or []
    toks = d.get("tokens") or []
    chains = sorted((d.get("chainTvls") or {}).keys())
    last_tokens = toks[-1]["tokens"] if toks else {}
    return {"first_day": s_to_day(tvl[0]["date"]) if tvl else None,
            "last_day": s_to_day(tvl[-1]["date"]) if tvl else None,
            "days": len(tvl), "chains": len(chains), "chains_sample": chains[:12],
            "tokens_last_day": len(last_tokens),
            "category": d.get("category")}


def _deribit_dvol(body):
    d = _j(body)
    data = (d.get("result") or {}).get("data") or []
    return {"first_day": ms_to_day(data[0][0]) if data else None, "points": len(data)}


def _gdelt_tl(body):
    d = _j(body)
    tl = (d.get("timeline") or [{}])[0].get("data", [])
    nonzero = [p for p in tl if p.get("value")]
    return {"points": len(tl), "first_point": tl[0]["date"] if tl else None,
            "first_nonzero": nonzero[0]["date"] if nonzero else None}


def _fedreg(body):
    d = _j(body)
    res = d.get("results") or []
    return {"count": d.get("count"), "oldest_publication_date": res[0].get("publication_date") if res else None,
            "oldest_title": (res[0].get("title") or "")[:120] if res else None}


def _fedreg_new(body):
    d = _j(body)
    res = d.get("results") or []
    return {"count": d.get("count"), "newest_publication_date": res[0].get("publication_date") if res else None}


def _gh_repo(body):
    d = _j(body)
    return {"pushed_at": d.get("pushed_at"), "created_at": d.get("created_at"),
            "size_kb": d.get("size"), "license": (d.get("license") or {}).get("spdx_id")}


def _rpc(body):
    d = _j(body)
    return {"result_present": "result" in d, "error": str(d.get("error"))[:200] if d.get("error") else None,
            "result_head": str(d.get("result"))[:120]}


def _xrpl(body):
    d = _j(body).get("result", {})
    return {"status": d.get("status"), "error": d.get("error"),
            "balance_drops": (d.get("account_data") or {}).get("Balance"),
            "ledger_index": d.get("ledger_index")}


def _esplora(body):
    d = _j(body)
    cs = d.get("chain_stats", {})
    return {"tx_count": cs.get("tx_count"), "funded_sum_sat": cs.get("funded_txo_sum")}


def _blockchair_addr(body):
    d = _j(body)
    ctx = d.get("context", {})
    data = d.get("data") or {}
    addr = next(iter(data.values()), {}).get("address", {}) if data else {}
    return {"code": ctx.get("code"), "error": ctx.get("error"), "request_cost": ctx.get("request_cost"),
            "balance": addr.get("balance"), "first_seen": addr.get("first_seen_receiving"),
            "tx_count": addr.get("transaction_count")}


def _polymarket(body):
    d = _j(body)
    if isinstance(d, list) and d:
        return {"events": len(d), "oldest_start": d[0].get("startDate"), "oldest_title": (d[0].get("title") or "")[:100]}
    return {"events": 0}


def _fred_csv(body):
    t = body.decode("utf-8", "replace")
    lines = t.strip().splitlines()
    return {"header": lines[0] if lines else None, "first_day": first_date_in(lines[1]) if len(lines) > 1 else None,
            "last_day": first_date_in(lines[-1]) if lines else None, "rows": len(lines) - 1}


def _fiscal(body):
    d = _j(body)
    rows = d.get("data") or []
    return {"first_record": rows[0].get("record_date") if rows else None, "total": (d.get("meta") or {}).get("total-count")}


def _ecb(body):
    t = body.decode("utf-8", "replace")
    return {"first_day": first_date_in(t.split("\n", 1)[1] if "\n" in t else t)}


def _santiment(body):
    d = _j(body)
    if d.get("errors"):
        return {"error": str(d["errors"])[:300]}
    ts = (((d.get("data") or {}).get("getMetric") or {}).get("timeseriesData")) or []
    return {"points": len(ts), "first": ts[0]["datetime"] if ts else None, "last": ts[-1]["datetime"] if ts else None}


def _wiki(body):
    d = _j(body)
    it = d.get("items") or []
    return {"first": it[0]["timestamp"][:8] if it else None, "points": len(it)}


def _kalshi(body):
    d = _j(body)
    m = d.get("markets") or []
    return {"markets_in_page": len(m), "sample_ticker": m[0].get("ticker") if m else None}


def _gh_activity(body):
    d = _j(body)
    if isinstance(d, list):
        return {"weeks": len(d), "first_week": s_to_day(d[0]["week"]) if d else None}
    return {"note": str(d)[:120]}


def _sol_sigs(body):
    d = _j(body)
    r = d.get("result") or []
    return {"signatures": len(r), "error": str(d.get("error"))[:150] if d.get("error") else None,
            "oldest_blocktime_day": s_to_day(r[-1]["blockTime"]) if r and r[-1].get("blockTime") else None}


def _llama_unlocks(body):
    d = _j(body)
    if isinstance(d, list):
        return {"protocols": len(d), "sample": [x.get("name") for x in d[:5]]}
    return {"note": str(d)[:200]}


ETH_BIG = "0xBE0eB53F46cd790Cd13851d5EFf43D12404d33E8"  # widely published as an exchange cold wallet; label UNVERIFIED here
JSON_HDR = {"Content-Type": "application/json"}


def rpc(method, params):
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()


PROBES = [
    # --- whale wallets / large balances
    dict(name="cm_community_adrbal_multi", group="whale",
         url="https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc,eth,ltc,doge,bch,xrp,link,usdt_eth"
             "&metrics=AdrBalUSD1MCnt&frequency=1d&start_time=2009-01-01&page_size=50&paging_from=start",
         parse=_cm_ts),
    dict(name="cm_community_adrbal_catalog", group="whale",
         url="https://community-api.coinmetrics.io/v4/catalog-v2/asset-metrics?metrics=AdrBalUSD1MCnt&page_size=200",
         parse=lambda b: {"assets_with_metric": sorted({r.get("asset") for r in _j(b).get("data", [])}),
                          "n": len(_j(b).get("data", []))}),
    dict(name="cm_community_flow_doge", group="exchange_flow",
         url="https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=doge,xrp,ltc"
             "&metrics=FlowInExNtv&frequency=1d&page_size=5&paging_from=start",
         parse=_cm_ts),
    dict(name="cm_flow_catalog", group="exchange_flow",
         url="https://community-api.coinmetrics.io/v4/catalog-v2/asset-metrics?metrics=FlowInExNtv&page_size=200",
         parse=lambda b: {"assets_with_metric": sorted({r.get("asset") for r in _j(b).get("data", [])})}),
    dict(name="cm_github_ltc_head", group="exchange_flow", range="bytes=0-6000",
         url="https://raw.githubusercontent.com/coinmetrics/data/master/csv/ltc.csv",
         parse=lambda b: csv_head_facts(b.decode("utf-8", "replace").split("\n")[0] + "\n" +
                                        b.decode("utf-8", "replace").split("\n")[1],
                                        ("FlowInExNtv", "AdrBalUSD1MCnt", "AdrBal1in1kCnt"))),
    dict(name="cm_github_doge_head", group="exchange_flow", range="bytes=0-6000",
         url="https://raw.githubusercontent.com/coinmetrics/data/master/csv/doge.csv",
         parse=lambda b: csv_head_facts(b.decode("utf-8", "replace").split("\n")[0] + "\n" +
                                        b.decode("utf-8", "replace").split("\n")[1],
                                        ("FlowInExNtv", "AdrBalUSD1MCnt", "AdrBal1in1kCnt"))),
    dict(name="cm_github_xrp_head", group="exchange_flow", range="bytes=0-6000",
         url="https://raw.githubusercontent.com/coinmetrics/data/master/csv/xrp.csv",
         parse=lambda b: csv_head_facts(b.decode("utf-8", "replace").split("\n")[0] + "\n" +
                                        b.decode("utf-8", "replace").split("\n")[1],
                                        ("FlowInExNtv", "AdrBalUSD1MCnt", "AdrBal1in1kCnt"))),
    dict(name="cm_github_doge_tail", group="exchange_flow", range="bytes=-1500",
         url="https://raw.githubusercontent.com/coinmetrics/data/master/csv/doge.csv",
         parse=lambda b: {"last_day": csv_last_day(b.decode("utf-8", "replace"))}),
    dict(name="cm_github_tree", group="exchange_flow",
         url="https://api.github.com/repos/coinmetrics/data/contents/csv",
         parse=lambda b: {"csv_files": len(_j(b)), "sample": [x["name"] for x in _j(b)[:15]]}),
    dict(name="blockchair_doge_address", group="whale",
         url="https://api.blockchair.com/dogecoin/dashboards/address/DH5yaieqoZN36fDVciNyRueRGvGLR3mr7L?limit=1",
         parse=_blockchair_addr),
    dict(name="blockchair_dumps_index", group="whale", url="https://gz.blockchair.com/dogecoin/",
         parse=lambda b: {"bytes_index": len(b), "has_transactions_dir": b"transactions" in b}),
    dict(name="blockstream_btc_address", group="whale",
         url="https://blockstream.info/api/address/34xp4vRoCGJym3xR7yCVPFHoCNxv4Twseo", parse=_esplora),
    dict(name="eth_publicnode_balance_latest", group="whale", method="POST", headers=JSON_HDR,
         url="https://ethereum-rpc.publicnode.com", body=rpc("eth_getBalance", [ETH_BIG, "latest"]), parse=_rpc),
    dict(name="eth_publicnode_balance_2020", group="whale", method="POST", headers=JSON_HDR,
         url="https://ethereum-rpc.publicnode.com", body=rpc("eth_getBalance", [ETH_BIG, hex(10_000_000)]),
         parse=_rpc),
    dict(name="etherscan_v2_nokey", group="whale",
         url="https://api.etherscan.io/v2/api?chainid=1&module=account&action=balance&address=" + ETH_BIG + "&tag=latest",
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    dict(name="xrpl_full_history_old_ledger", group="whale", method="POST", headers=JSON_HDR,
         url="https://s2.ripple.com:51234/",
         body=json.dumps({"method": "account_info", "params": [{"account": "rEb8TK3gBgk5auZkwc6sHnwrGVJH8DuaLh",
                                                                "ledger_index": 50000000}]}).encode(),
         parse=_xrpl),
    dict(name="tron_trongrid_nowblock", group="whale", method="POST", headers=JSON_HDR,
         url="https://api.trongrid.io/wallet/getnowblock", body=b"{}",
         parse=lambda b: {"block": (_j(b).get("block_header") or {}).get("raw_data", {}).get("number")}),
    dict(name="solana_public_signatures", group="whale", method="POST", headers=JSON_HDR,
         url="https://api.mainnet-beta.solana.com",
         body=rpc("getSignaturesForAddress", ["5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1", {"limit": 1000}]),
         parse=_sol_sigs),
    dict(name="labels_eth_labels_repo", group="whale", url="https://api.github.com/repos/dawsbot/eth-labels",
         parse=_gh_repo),
    dict(name="labels_etherscan_labels_repo", group="whale",
         url="https://api.github.com/repos/brianleect/etherscan-labels", parse=_gh_repo),
    dict(name="arkham_nokey", group="whale", url="https://api.arkm.com/intelligence/address/" + ETH_BIG,
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    dict(name="whale_alert_nokey", group="whale", url="https://api.whale-alert.io/v1/status",
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    dict(name="santiment_whale_tx_doge_2019", group="whale", method="POST", headers=JSON_HDR,
         url="https://api.santiment.net/graphql",
         body=json.dumps({"query": '{getMetric(metric:"whale_transaction_count_100k_usd_to_inf"){timeseriesData('
                                   'slug:"dogecoin" from:"2019-01-01T00:00:00Z" to:"2019-01-10T00:00:00Z" '
                                   'interval:"1d"){datetime value}}}'}).encode(),
         parse=_santiment),
    dict(name="santiment_exchange_inflow_xrp_recent", group="exchange_flow", method="POST", headers=JSON_HDR,
         url="https://api.santiment.net/graphql",
         body=json.dumps({"query": '{getMetric(metric:"exchange_inflow"){timeseriesData('
                                   'slug:"ripple" from:"utc_now-10d" to:"utc_now" interval:"1d"){datetime value}}}'}).encode(),
         parse=_santiment),
    dict(name="glassnode_nokey", group="exchange_flow",
         url="https://api.glassnode.com/v1/metrics/transactions/transfers_volume_to_exchanges_sum?a=LTC",
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    dict(name="dune_nokey", group="exchange_flow", url="https://api.dune.com/api/v1/query/1/results",
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    # --- exchange-labelled holdings
    dict(name="llama_binance_cex", group="exchange_flow", cap=6_000_000,
         url="https://api.llama.fi/protocol/binance-cex", parse=_llama_cex),
    dict(name="llama_okx_cex", group="exchange_flow", cap=3_000_000,
         url="https://api.llama.fi/protocol/okx", parse=_llama_cex),
    # --- news / geopolitics
    dict(name="gdelt_v2_lastupdate", group="news", url="http://data.gdeltproject.org/gdeltv2/lastupdate.txt",
         parse=lambda b: {"lines": b.decode().strip().splitlines()}),
    dict(name="gdelt_doc_timeline", group="news",
         url="https://api.gdeltproject.org/api/v2/doc/doc?query=bitcoin%20regulation&mode=timelinevolraw&format=json"
             "&startdatetime=20150101000000&enddatetime=20181231000000",
         parse=_gdelt_tl),
    # --- regulation, official
    dict(name="fedreg_crypto_oldest", group="regulation",
         url="https://www.federalregister.gov/api/v1/documents.json?per_page=1&order=oldest"
             "&conditions%5Bterm%5D=%22virtual+currency%22+%7C+cryptocurrency+%7C+bitcoin+%7C+%22digital+asset%22",
         parse=_fedreg),
    dict(name="fedreg_crypto_newest", group="regulation",
         url="https://www.federalregister.gov/api/v1/documents.json?per_page=1&order=newest"
             "&conditions%5Bterm%5D=%22virtual+currency%22+%7C+cryptocurrency+%7C+bitcoin+%7C+%22digital+asset%22",
         parse=_fedreg_new),
    dict(name="fedreg_crypto_rules_sec_cftc_treasury", group="regulation",
         url="https://www.federalregister.gov/api/v1/documents.json?per_page=1&order=oldest"
             "&conditions%5Bterm%5D=%22digital+asset%22+%7C+cryptocurrency+%7C+bitcoin"
             "&conditions%5Btype%5D%5B%5D=RULE&conditions%5Btype%5D%5B%5D=PRORULE",
         parse=_fedreg),
    dict(name="sec_press_rss_generic_ua", group="regulation", url="https://www.sec.gov/news/pressreleases.rss",
         parse=lambda b: {"items": b.count(b"<item>"), "first_date": first_date_in(b.decode("utf-8", "replace"))}),
    dict(name="cftc_press_releases", group="regulation", url="https://www.cftc.gov/PressRoom/PressReleases",
         parse=lambda b: {"bytes": len(b), "mentions_crypto": len(re.findall(rb"(?i)crypto|digital asset|bitcoin", b))}),
    dict(name="ofac_sdn_csv_head", group="regulation", method="HEAD",
         url="https://www.treasury.gov/ofac/downloads/sdn.csv", parse=None),
    dict(name="eurlex_mica", group="regulation",
         url="https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32023R1114",
         parse=lambda b: {"bytes": len(b), "has_title": b"Markets in Crypto-assets" in b or b"crypto-assets" in b}),
    dict(name="polymarket_crypto_events", group="regulation",
         url="https://gamma-api.polymarket.com/events?tag_slug=crypto&closed=true&limit=5&order=startDate&ascending=true",
         parse=_polymarket),
    dict(name="kalshi_markets", group="regulation",
         url="https://api.elections.kalshi.com/trade-api/v2/markets?limit=2", parse=_kalshi),
    # --- macro calendars and rates
    dict(name="fred_graph_csv_dff", group="macro", url="https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFF",
         parse=_fred_csv),
    dict(name="alfred_vintages_nokey", group="macro",
         url="https://api.stlouisfed.org/fred/series/vintagedates?series_id=CPIAUCSL&file_type=json",
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    dict(name="fed_fomc_calendar", group="macro",
         url="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
         parse=lambda b: {"bytes": len(b), "years_listed": sorted({y.decode() for y in re.findall(rb"(20\d\d) FOMC Meetings", b)})}),
    dict(name="bls_release_ics", group="macro", url="https://www.bls.gov/schedule/news_release/bls.ics",
         parse=lambda b: {"events": b.count(b"BEGIN:VEVENT")}),
    dict(name="treasury_fiscaldata_rates", group="macro",
         url="https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/avg_interest_rates"
             "?sort=record_date&page%5Bsize%5D=1",
         parse=_fiscal),
    dict(name="ecb_deposit_rate", group="macro",
         url="https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?format=csvdata&firstNObservations=1",
         parse=_ecb),
    # --- ETF flows
    dict(name="farside_btc_etf", group="etf", url="https://farside.co.uk/bitcoin-etf-flow-all-data/",
         parse=lambda b: {"bytes": len(b), "has_table": b"<table" in b}),
    dict(name="ishares_ibit_holdings", group="etf",
         url="https://www.ishares.com/us/products/333011/ishares-bitcoin-trust-etf/1467271812596.ajax"
             "?fileType=csv&fileName=IBIT_holdings&dataType=fund",
         parse=lambda b: {"bytes": len(b), "head": b[:160].decode("utf-8", "replace")}),
    dict(name="sec_edgar_ibit_submissions", group="etf",
         url="https://data.sec.gov/submissions/CIK0001980994.json",
         parse=lambda b: {"name": _j(b).get("name"), "filings": len(_j(b).get("filings", {}).get("recent", {}).get("form", []))}),
    # --- developer activity
    dict(name="github_commit_activity_bitcoin", group="dev",
         url="https://api.github.com/repos/bitcoin/bitcoin/stats/commit_activity", parse=_gh_activity),
    dict(name="gharchive_2015_file", group="dev", method="HEAD",
         url="https://data.gharchive.org/2015-01-01-15.json.gz", parse=None),
    # --- search interest
    dict(name="google_trends_explore", group="search",
         url="https://trends.google.com/trends/api/explore?hl=en-US&tz=0&req=%7B%22comparisonItem%22%3A%5B%7B%22keyword%22"
             "%3A%22bitcoin%22%2C%22geo%22%3A%22%22%2C%22time%22%3A%22all%22%7D%5D%2C%22category%22%3A0%2C%22property%22%3A%22%22%7D",
         parse=lambda b: {"head": b[:120].decode("utf-8", "replace")}),
    dict(name="wikipedia_pageviews_bitcoin", group="search",
         url="https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/Bitcoin/daily/20150701/20150710",
         parse=_wiki),
    # --- token unlocks
    dict(name="llama_emissions", group="unlocks", url="https://api.llama.fi/emissions", cap=8_000_000,
         parse=_llama_unlocks),
    dict(name="cryptorank_nokey", group="unlocks", url="https://api.cryptorank.io/v1/currencies?limit=1",
         parse=lambda b: {"reply": b.decode("utf-8", "replace")[:200]}),
    # --- options volatility
    dict(name="deribit_dvol_btc", group="options",
         url="https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&start_timestamp=1577836800000"
             "&end_timestamp=1640995200000&resolution=1D",
         parse=_deribit_dvol),
    dict(name="deribit_dvol_eth", group="options",
         url="https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=ETH&start_timestamp=1577836800000"
             "&end_timestamp=1640995200000&resolution=1D",
         parse=_deribit_dvol),
    dict(name="deribit_currencies", group="options", url="https://www.deribit.com/api/v2/public/get_currencies",
         parse=lambda b: {"currencies": [c.get("currency") for c in _j(b).get("result", [])]}),
    # --- round 2 (same day): narrower follow-ups
    dict(name="fedreg_yearly_sec_cftc_treasury_crypto", group="regulation",
         url="https://www.federalregister.gov/api/v1/documents/facets/yearly"
             "?conditions%5Bterm%5D=%22digital+asset%22+%7C+%22crypto+asset%22+%7C+cryptocurrency+%7C+%22virtual+currency%22"
             "&conditions%5Bagencies%5D%5B%5D=securities-and-exchange-commission"
             "&conditions%5Bagencies%5D%5B%5D=commodity-futures-trading-commission"
             "&conditions%5Bagencies%5D%5B%5D=treasury-department",
         parse=lambda b: {k: v.get("count") for k, v in sorted(_j(b).items())}),
    dict(name="fedreg_yearly_rules_only", group="regulation",
         url="https://www.federalregister.gov/api/v1/documents/facets/yearly"
             "?conditions%5Bterm%5D=%22digital+asset%22+%7C+%22crypto+asset%22+%7C+cryptocurrency+%7C+%22virtual+currency%22"
             "&conditions%5Bagencies%5D%5B%5D=securities-and-exchange-commission"
             "&conditions%5Bagencies%5D%5B%5D=commodity-futures-trading-commission"
             "&conditions%5Bagencies%5D%5B%5D=treasury-department"
             "&conditions%5Btype%5D%5B%5D=RULE&conditions%5Btype%5D%5B%5D=PRORULE",
         parse=lambda b: {k: v.get("count") for k, v in sorted(_j(b).items())}),
    dict(name="polymarket_price_history_sec_btc_etf", group="regulation",
         url="https://clob.polymarket.com/prices-history?market="
             "71591988395090671562739011484082198561772015874981616675176386250005193076662&interval=max&fidelity=1440",
         parse=lambda b: {"points": len(_j(b).get("history", [])),
                          "first_day": s_to_day(_j(b)["history"][0]["t"]) if _j(b).get("history") else None}),
    dict(name="polymarket_v2_price_history_sec_btc_etf", group="regulation",
         url="https://data-api.polymarket.com/v2/prices-history?token_id="
             "71591988395090671562739011484082198561772015874981616675176386250005193076662&interval=max&fidelity=1440",
         parse=lambda b: {"points": len(_j(b).get("data", [])),
                          "first_day": s_to_day(_j(b)["data"][0]["timestamp"]) if _j(b).get("data") else None,
                          "last_day": s_to_day(_j(b)["data"][-1]["timestamp"]) if _j(b).get("data") else None}),
    dict(name="santiment_exchange_inflow_xrp_window", group="exchange_flow", method="POST", headers=JSON_HDR,
         url="https://api.santiment.net/graphql",
         body=json.dumps({"query": '{getMetric(metric:"exchange_inflow"){timeseriesData('
                                   'slug:"ripple" from:"utc_now-360d" to:"utc_now-31d" interval:"1d"){datetime value}}}'}).encode(),
         parse=_santiment),
    dict(name="santiment_restriction_text", group="exchange_flow", method="POST", headers=JSON_HDR,
         url="https://api.santiment.net/graphql",
         body=json.dumps({"query": '{getMetric(metric:"exchange_inflow"){timeseriesData('
                                   'slug:"ripple" from:"utc_now-5d" to:"utc_now" interval:"1d"){datetime value}}}'}).encode(),
         parse=lambda b: {"text": json.dumps(_j(b))[:900]}),
    dict(name="gdelt_v2_first_file_head", group="news", method="HEAD",
         url="http://data.gdeltproject.org/gdeltv2/20150218230000.export.CSV.zip", parse=None),
    dict(name="gdelt_v1_daily_2013_head", group="news", method="HEAD",
         url="http://data.gdeltproject.org/events/20130401.export.CSV.zip", parse=None),
    dict(name="gdelt_masterfilelist_head", group="news", method="HEAD",
         url="http://data.gdeltproject.org/gdeltv2/masterfilelist.txt", parse=None),
    dict(name="gdelt_doc_timeline_retry", group="news",
         url="https://api.gdeltproject.org/api/v2/doc/doc?query=cryptocurrency&mode=timelinevolraw&format=json"
             "&timespan=12m",
         parse=_gdelt_tl),
    dict(name="farside_robots", group="etf", url="https://farside.co.uk/robots.txt",
         parse=lambda b: {"text": b.decode("utf-8", "replace")[:400]}),
    dict(name="blockchair_api_root", group="whale", url="https://api.blockchair.com/stats",
         parse=lambda b: {"context_keys": sorted(_j(b).get("context", {}).keys()),
                          "chains": sorted(_j(b).get("data", {}).keys())}),
    dict(name="tron_trc20_transfers_keyless", group="whale",
         url="https://api.trongrid.io/v1/accounts/TT1DyeqXaaJkt6UhVYFWUXBXknaXnBudTK/transactions/trc20"
             "?limit=1&order_by=block_timestamp,asc",
         parse=lambda b: {"rows": len(_j(b).get("data", [])),
                          "oldest_day": ms_to_day(_j(b)["data"][0]["block_timestamp"]) if _j(b).get("data") else None}),
]


# ---------------------------------------------------------------- runner
def fetch(p: dict, remaining: int) -> tuple[dict, bytes]:
    cap = min(p.get("cap", DEFAULT_CAP), remaining)
    hdr = {"User-Agent": UA, "Accept": "*/*"}
    hdr.update(p.get("headers", {}))
    if p.get("range"):
        hdr["Range"] = p["range"]
    req = urllib.request.Request(p["url"], data=p.get("body"), headers=hdr, method=p.get("method", "GET"))
    meta = {"name": p["name"], "group": p["group"], "url": p["url"], "method": p.get("method", "GET"),
            "checked_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    body = b""
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            meta["http_status"] = r.status
            meta["content_type"] = r.headers.get("Content-Type")
            meta["content_length_header"] = r.headers.get("Content-Length")
            meta["last_modified"] = r.headers.get("Last-Modified")
            if p.get("method") != "HEAD":
                body = r.read(cap + 1)
    except urllib.error.HTTPError as e:
        meta["http_status"] = e.code
        meta["content_type"] = e.headers.get("Content-Type") if e.headers else None
        try:
            body = e.read(20000)
        except Exception:  # noqa: BLE001
            body = b""
    except Exception as e:  # noqa: BLE001
        meta["http_status"] = None
        meta["error"] = f"{type(e).__name__}: {e}"[:300]
    meta["elapsed_s"] = round(time.time() - t0, 2)
    meta["truncated_at_cap"] = len(body) > cap
    body = body[:cap]
    meta["bytes"] = len(body)
    meta["sha256"] = hashlib.sha256(body).hexdigest() if body else None
    return meta, body


def run(only=None) -> list:
    os.makedirs(RAW_DIR, exist_ok=True)
    total = 0
    out = []
    for p in PROBES:
        if only and p["name"] not in only:
            continue
        if total >= TOTAL_CAP:
            print("total byte cap reached; stopping", file=sys.stderr)
            break
        meta, body = fetch(p, TOTAL_CAP - total)
        total += len(body)
        if body:
            with open(os.path.join(RAW_DIR, p["name"] + ".bin"), "wb") as f:
                f.write(body)
        text = body.decode("utf-8", "replace")
        meta["needs_key_or_signup"] = needs_key(meta.get("http_status") or 0, text)
        if p.get("parse") and body and (meta.get("http_status") or 0) in (200, 206):
            try:
                meta["facts"] = p["parse"](body)
            except Exception as e:  # noqa: BLE001
                meta["facts"] = {"parse_error": f"{type(e).__name__}: {e}"[:200]}
        if not meta.get("facts") and body and (meta.get("http_status") or 0) not in (200, 206):
            meta["reply_head"] = text[:240]
        out.append(meta)
        print(f"{p['name']:42s} {meta.get('http_status')} {meta['bytes']:>9d} {json.dumps(meta.get('facts'), default=str)[:160]}")
        time.sleep(6 if p["group"] == "news" else 0.5)  # GDELT asks for >= 5 s between requests
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    res = run(a.only)
    prev = []
    if a.only and os.path.exists(LOG_PATH):
        with open(LOG_PATH, encoding="utf-8") as f:
            prev = [r for r in json.load(f)["probes"] if r["name"] not in set(a.only)]
    allp = prev + res
    order = {p["name"]: i for i, p in enumerate(PROBES)}
    allp.sort(key=lambda r: order.get(r["name"], 999))
    doc = {"task": "DEV-043", "user_agent": UA, "note": "Metadata only; no signal or return computed.",
           "total_bytes": sum(r["bytes"] for r in allp), "probes": allp}
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    for path in (LOG_PATH, DOC_LOG):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1, ensure_ascii=False)
    print("total bytes", doc["total_bytes"])


if __name__ == "__main__":
    main()
