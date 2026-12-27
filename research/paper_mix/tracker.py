"""PAPER-MIX-001: forward paper test of fixed fund / BTC / cash mixes. Standard library only.

PAPER ONLY: it reads public prices and writes text files. It has no way to place an order.
Rules: docs/prereg/paper-mix-001-plan.json

  python research/paper_mix/tracker.py --dir <state folder>           download new prices, update the report
  python research/paper_mix/tracker.py --dir <state folder> --offline  rebuild the report from recorded prices

prices.csv in the state folder is append-only: recorded prices are never rewritten, and the
ledger is always recomputed from them, so anyone can reproduce it.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

PLAN = Path(__file__).resolve().parents[2] / "docs/prereg/paper-mix-001-plan.json"
DOLT = "https://www.dolthub.com/api/v1alpha1/post-no-preference/stocks/master?"
FX = "https://raw.githubusercontent.com/datasets/exchange-rates/main/data/daily.csv"
FIELDS = ["date", "fund_close", "fund_dividend", "btc_close", "eur_per_usd", "recorded_utc"]
D = dt.date.fromisoformat
DAY = dt.timedelta(days=1)
# Weekdays on which US stock markets are closed. A weekday that is missing and not listed stops the run.
HOLIDAYS = set("""
2024-01-01 2024-01-15 2024-02-19 2024-03-29 2024-05-27 2024-06-19 2024-07-04 2024-09-02 2024-11-28 2024-12-25
2025-01-01 2025-01-09 2025-01-20 2025-02-17 2025-04-18 2025-05-26 2025-06-19 2025-07-04 2025-09-01 2025-11-27 2025-12-25
2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25
2027-01-01 2027-01-18 2027-02-15 2027-03-26 2027-05-31 2027-06-18 2027-07-05 2027-09-06 2027-11-25 2027-12-24
""".split())
LAST_CALENDAR_YEAR = 2027


class DataProblem(RuntimeError):
    """Prices are missing, partial or suspicious. Nothing is recorded."""


# ---------------------------------------------------------------- download
def get(url: str, tries: int = 4) -> bytes:
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=60) as r:
                return r.read()
        except OSError as e:
            err = e
            time.sleep(2 ** n)
    raise DataProblem(f"download failed: {url[:80]}: {err}")


def dolt(sql: str, fetch=get, tries: int = 4) -> list:
    """The service can return some rows together with an error status, so only 'Success' counts."""
    status = ""
    for n in range(tries):
        r = json.loads(fetch(DOLT + urllib.parse.urlencode({"q": sql})))
        status = r.get("query_execution_status")
        if status == "Success":
            return r["rows"]
        time.sleep(2 ** n if fetch is get else 0)
    raise DataProblem(f"price service did not finish the query ({status})")


def sessions(a: dt.date, b: dt.date) -> list:
    if b.year > LAST_CALENDAR_YEAR:
        raise DataProblem(f"add the {b.year} market holidays to HOLIDAYS")
    out = []
    while a <= b:
        if a.weekday() < 5 and a.isoformat() not in HOLIDAYS:
            out.append(a.isoformat())
        a += DAY
    return out


def load_fx(fetch=get) -> dict:
    rows = csv.reader(io.StringIO(fetch(FX).decode()))
    return {r[0]: float(r[2]) for r in rows if len(r) == 3 and r[1] == "Euro" and r[2]}


def closes(days: list, plan: dict, fetch=get) -> dict:
    """{symbol: {date: close}}. Days are named one by one: range queries time out on this service."""
    out = {plan["fund_symbol"]: {}, plan["btc_symbol"]: {}}
    names = ",".join(f"'{s}'" for s in out)
    for i in range(0, len(days), 20):
        chunk = ",".join(f"'{d}'" for d in days[i:i + 20])
        for r in dolt(f"select date,act_symbol,close from ohlcv where date in ({chunk}) and act_symbol in ({names})", fetch):
            out[r["act_symbol"]][r["date"]] = float(r["close"])
    return out


def dividends(since: str, plan: dict, fetch=get) -> dict:
    """The source sometimes lists one payment twice; a second one within 20 days is dropped (as in MIX-001)."""
    out, last = {}, None
    for r in sorted(dolt(f"select ex_date,amount from dividend where act_symbol='{plan['fund_symbol']}' and ex_date>='{since}'", fetch),
                    key=lambda r: r["ex_date"]):
        if float(r["amount"]) > 0 and (last is None or (D(r["ex_date"]) - D(last)).days > 20):
            out[r["ex_date"]] = float(r["amount"])
            last = r["ex_date"]
    return out


def rate(fx: dict, day: str) -> float:
    for n in range(6):
        d = (D(day) - n * DAY).isoformat()
        if d in fx:
            return fx[d]
    raise DataProblem(f"no exchange rate within 5 days of {day}")


def new_rows(rows: list, start: str, plan: dict, today: dt.date, fetch=get) -> tuple:
    """Rows to append, plus warnings. Re-reads the last five recorded sessions to catch revised prices."""
    fx = load_fx(fetch)
    end = min(D(max(fx)), today - DAY)
    first = D(rows[-1]["date"]) + DAY if rows else D(start)
    days = sessions(first, end) if first <= end else []
    recheck = [r["date"] for r in rows[-5:]]
    if not days and not recheck:
        return [], []
    px = closes(recheck + days, plan, fetch)
    divs = dividends(start, plan, fetch)
    fund, btc = px[plan["fund_symbol"]], px[plan["btc_symbol"]]
    missing = [d for d in days if d not in fund or d not in btc]
    if missing:  # allow only a gap at the very end, where the source has not caught up yet
        if days[-len(missing):] != missing or len(missing) > 5:
            raise DataProblem(f"missing prices: {missing[:5]}. If markets were closed, add the day to HOLIDAYS")
        days = days[:-len(missing)]
    warn = []
    for r in rows[-5:]:
        for col, src in (("fund_close", fund), ("btc_close", btc)):
            if r["date"] in src and abs(src[r["date"]] / float(r[col]) - 1) > 1e-4:
                warn.append(f"source changed {col} of {r['date']}: recorded {r[col]}, now {src[r['date']]} (kept as recorded)")
    seen = {r["date"]: float(r["fund_dividend"]) for r in rows}
    for d in divs:
        if d in seen and seen[d] == 0:
            warn.append(f"dividend of {d} was published late and is not in the ledger")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    add, prev = [], rows[-1] if rows else None
    for d in days:
        r = {"date": d, "fund_close": fund[d], "fund_dividend": divs.get(d, 0.0), "btc_close": btc[d],
             "eur_per_usd": rate(fx, d), "recorded_utc": now}
        if prev:  # share splits or bad prints would show up as impossible daily moves
            for col, cap in (("fund_close", .15), ("btc_close", .35), ("eur_per_usd", .06)):
                if abs(r[col] / float(prev[col]) - 1) > cap:
                    raise DataProblem(f"suspicious move in {col} on {d}: {prev[col]} to {r[col]}")
        add.append(r)
        prev = r
    return add, warn


# ---------------------------------------------------------------- ledger
class Book:
    """Values in EUR. With tax, uses average cost; costs and tax come out of cash."""

    def __init__(self, plan: dict, p: dict, taxed: bool):
        self.w, self.cost = {"fund": p["fund"], "btc": p["btc"]}, plan["cost_per_side"]
        self.tax = plan["tax"] if taxed else {"fund": 0.0, "btc": 0.0, "interest": 0.0}
        self.interest, self.withheld = plan["cash_interest"], plan["dividend_withholding"]
        self.v, self.basis = {"fund": 0.0, "btc": 0.0}, {"fund": 0.0, "btc": 0.0}
        self.cash, self.btc_loss, self.costs, self.taxes = float(plan["start_eur"]), 0.0, 0.0, 0.0
        self.to_target()

    def value(self) -> float:
        return self.v["fund"] + self.v["btc"] + self.cash

    def share(self, k: str) -> float:
        return self.v[k] / self.value()

    def grow(self, a: dict, b: dict) -> None:
        fx = float(b["eur_per_usd"]) / float(a["eur_per_usd"])
        paid = float(b["fund_dividend"]) * (1 - self.withheld)
        self.v["fund"] *= (float(b["fund_close"]) + paid) / float(a["fund_close"]) * fx
        self.v["btc"] *= float(b["btc_close"]) / float(a["btc_close"]) * fx
        days = (D(b["date"]) - D(a["date"])).days
        self.cash += self.cash * ((1 + self.interest) ** (days / 365.25) - 1) * (1 - self.tax["interest"])

    def trade(self, target: dict) -> list:
        moves = []
        for k, goal in target.items():
            d, tax = goal - self.v[k], 0.0
            if abs(d) < 0.005:
                continue
            if d < 0:
                part = -d / self.v[k]
                gain = part * (self.v[k] - self.basis[k])
                self.basis[k] *= 1 - part
                if k == "btc":
                    gain -= self.btc_loss
                    self.btc_loss = max(-gain, 0.0)
                tax = max(gain, 0.0) * self.tax[k]
            else:
                self.basis[k] += d
            fee = self.cost * abs(d)
            self.cash -= d + fee + tax
            self.costs += fee
            self.taxes += tax
            self.v[k] = goal
            moves.append({"asset": k, "eur": round(d, 2), "cost": round(fee, 2), "tax": round(tax, 2)})
        return moves

    def to_target(self) -> list:
        nav = self.value()
        # a mix with no cash still has to pay its entry cost
        room = 1 / (1 + self.cost) if self.w["fund"] + self.w["btc"] >= 1 else 1.0
        return self.trade({k: w * nav * room for k, w in self.w.items()})

    def if_sold(self) -> float:
        other = Book.__new__(Book)
        other.__dict__ = {k: dict(v) if isinstance(v, dict) else v for k, v in self.__dict__.items()}
        other.trade({"fund": 0.0, "btc": 0.0})
        return other.value()


def check_days(rows: list, plan: dict) -> set:
    """Index of the last session on or before each check Friday that has already passed."""
    dates, out, f = [r["date"] for r in rows], set(), D(plan["first_check_friday"]) + dt.timedelta(plan["check_every_days"])
    while f.isoformat() < dates[-1] or (f.isoformat() == dates[-1]):
        out.add(max(i for i, d in enumerate(dates) if d <= f.isoformat()))
        f += dt.timedelta(plan["check_every_days"])
    return out


def run_book(rows: list, plan: dict, p: dict, taxed: bool) -> dict:
    book, checks = Book(plan, p, taxed), check_days(rows, plan)
    navs, trades, log, due = [(rows[0]["date"], book.value())], [], [], False
    peak, worst = float(plan["start_eur"]), 1 - book.value() / plan["start_eur"]
    for i, (a, b) in enumerate(zip(rows, rows[1:]), 1):
        book.grow(a, b)
        if due:
            trades.append({"date": b["date"], "moves": book.to_target()})
            due = False
        nav = book.value()
        peak = max(peak, nav)
        worst = max(worst, 1 - nav / peak)
        navs.append((b["date"], nav))
        if i in checks:
            due = any(band and not band[0] <= book.share(k) <= band[1]
                      for k, band in (("fund", p["fund_band"]), ("btc", p["btc_band"])))
            log.append({"date": b["date"], "fund": book.share("fund"), "btc": book.share("btc"), "trade": due})
    return {"navs": navs, "trades": trades, "checks": log, "worst": worst, "fall_now": 1 - navs[-1][1] / peak,
            "costs": book.costs, "taxes": book.taxes, "fund": book.share("fund"), "btc": book.share("btc"),
            "if_sold": book.if_sold(), "trade_pending": due}


def run_all(rows: list, plan: dict) -> dict:
    return {k: {"before": run_book(rows, plan, p, False), "after": run_book(rows, plan, p, True)}
            for k, p in plan["portfolios"].items()}


# ---------------------------------------------------------------- report
def report(rows: list, plan: dict, res: dict, warn: list, title="Paper test of the investment mix") -> str:
    s = plan["start_eur"]
    pc = lambda x: f"{100 * x:+.2f}%"
    n = sum(len(res[k]["before"]["checks"]) > i for k in ("mix_30_10_60",) for i in range(999))
    out = [f"# {title}", "", "**Simulated money. Nothing was bought or sold.**", "",
           f"Prices from {rows[0]['date']} to {rows[-1]['date']} ({len(rows)} trading days, {n} four-weekly checks). "
           f"Each portfolio started with an invented EUR {s:,}.", "",
           "| Portfolio | Value now (EUR) | Change after costs | Change after costs and tax if sold now | Largest fall | Trades since start | Costs (EUR) |",
           "|---|---|---|---|---|---|---|"]
    for k, p in plan["portfolios"].items():
        b, a = res[k]["before"], res[k]["after"]
        v = b["navs"][-1][1]
        out.append(f"| {p['label']} | {v:,.2f} | {pc(v / s - 1)} | {pc(a['if_sold'] / s - 1)} | {100 * b['worst']:.2f}% | {len(b['trades'])} | {b['costs']:.2f} |")
    m = res["mix_30_10_60"]["before"]
    out += ["", f"The 30/10/60 mix now holds {100 * m['fund']:.1f}% fund and {100 * m['btc']:.1f}% bitcoin."
            + (" A trade back to target is due at the next close." if m["trade_pending"] else ""), "",
            "## Checks and trades of the 30/10/60 mix", ""]
    out += [f"- {c['date']}: fund {100 * c['fund']:.1f}%, bitcoin {100 * c['btc']:.1f}%, {'outside the limits, trade at the next close' if c['trade'] else 'inside the limits, no trade'}" for c in m["checks"]] or ["- No check is due yet."]
    out += [f"- {t['date']} traded: " + ", ".join(f"{x['asset']} EUR {x['eur']:+,.2f}" for x in t["moves"]) for t in m["trades"]]
    out += ["", "## Warnings", ""] + ([f"- {w}" for w in warn] or ["- None."])
    if m["fall_now"] >= .30:
        out.append("- ALARM: the 30/10/60 mix is 30% or more below its highest value.")
    out += ["", "A few months of results show whether the process works. They cannot show that one mix is better.",
            f"Cash is assumed to earn {100 * plan['cash_interest']:g}% a year before tax."]
    return "\n".join(out) + "\n"


def read_rows(path: Path) -> list:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--dir", type=Path, required=True)
    a.add_argument("--plan", type=Path, default=PLAN)
    a.add_argument("--offline", action="store_true")
    a = a.parse_args(argv)
    plan = json.loads(a.plan.read_text("utf-8"))
    a.dir.mkdir(parents=True, exist_ok=True)
    path, warn = a.dir / "prices.csv", []
    rows = read_rows(path)
    if not a.offline:
        today = dt.datetime.now(dt.timezone.utc).date()
        try:
            add, warn = new_rows(rows, plan["start_session"], plan, today)
        except DataProblem as e:
            print(f"STOPPED, nothing recorded: {e}")
            return 2
        if add:
            with open(path, "a", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, FIELDS, lineterminator="\n")
                if not rows:
                    w.writeheader()
                w.writerows(add)
        rows = read_rows(path)
        print(f"{len(add)} new trading days recorded")
    if not rows:
        print(f"NOT STARTED: the first price is the close of {plan['start_session']}, which is not published yet")
        return 0
    text = report(rows, plan, run_all(rows, plan), warn)
    text += (f"\nReproduce: prices.csv SHA-256 {hashlib.sha256(path.read_bytes()).hexdigest()}, "
             f"plan SHA-256 {hashlib.sha256(a.plan.read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest()}.\n")
    (a.dir / "report.md").write_text(text, "utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
