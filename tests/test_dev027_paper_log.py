"""DEV-027 paper log + evaluator: append-only hash chain, plan-hash refusal, point-in-time rules,
and an offline dry run of the judge-date evaluator on synthetic data (no network)."""
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import json
import math
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


pl = _load("dev027_paper_log")
ev = _load("dev027_evaluate")
UTC = dt.timezone.utc
D0 = dt.date(2017, 12, 1)


def close_of(d: dt.date) -> float:
    i = (d - D0).days
    return 50000 * (1 + 0.35 * math.sin(i / 37.0))


def stable_of(d: dt.date) -> float:
    i = (d - D0).days
    return 1e11 * (1 + 0.04 * math.sin(i / 23.0)) + 1e7 * i


class FakeNet:
    """Serves daily kline zips (+ .CHECKSUM) for days before `today`, no monthly files,
    and a DefiLlama series that includes an in-progress row for `today`."""

    def __init__(self, today: dt.date, overrides=None):
        self.today, self.overrides, self.calls = today, overrides or {}, 0

    def _zip(self, d: dt.date) -> bytes:
        o = int(dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp() * 1e6)
        c = self.overrides.get(d, close_of(d))
        line = f"{o},1,1,1,{c!r},1,{o + 86_400_000_000 - 1},1,1,1,1,0\n"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(zipfile.ZipInfo(f"BTCUSDT-1d-{d}.csv", (2020, 1, 1, 0, 0, 0)), line)
        return buf.getvalue()

    def __call__(self, url: str):
        self.calls += 1
        if "stablecoins.llama.fi" in url:
            rows, d = [], D0
            while d <= self.today:
                rows.append({"date": str(int(dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())),
                             "totalCirculatingUSD": {"peggedUSD": stable_of(d) * (5 if d == self.today else 1)}})
                d += dt.timedelta(days=1)
            return json.dumps(rows).encode()
        if "/monthly/" in url:
            return None
        name = url.rsplit("/", 1)[1]
        d = dt.date.fromisoformat(name.split("BTCUSDT-1d-")[1][:10])
        if d >= self.today:
            return None
        z = self._zip(d)
        if url.endswith(".CHECKSUM"):
            return f"{hashlib.sha256(z).hexdigest()}  {name[:-9]}".encode()
        return z


def at(y, m, d, h=12):
    return dt.datetime(y, m, d, h, tzinfo=UTC)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.log = self.tmp / "paper_log.csv"
        self.data = self.tmp / "data"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_log(self, now):
        return pl.main(["--log", str(self.log), "--data-dir", str(self.data)], get=FakeNet(now.date()), now=now)


class TestLogger(Base):
    def test_shakedown_then_forward_append_only(self):
        rows = self.run_log(at(2026, 12, 22))
        self.assertEqual([(r["decision_utc"][:10], r["strategy"], r["row_type"]) for r in rows],
                         [("2026-12-21", "F1", "shakedown"), ("2026-12-21", "R1", "shakedown")])
        before = self.log.read_bytes()
        self.assertEqual(self.run_log(at(2026, 12, 23)), [])            # nothing due yet
        rows = self.run_log(at(2027, 1, 3))                              # Sunday: 2026-12-28 only
        self.assertEqual({r["decision_utc"][:10] for r in rows}, {"2026-12-28"})
        self.assertTrue(self.log.read_bytes().startswith(before))       # past rows untouched
        all_rows = pl.read_log(self.log)
        pl.verify_chain(all_rows)
        self.assertEqual(len(all_rows), 4)
        self.assertTrue(all(r["plan_sha256"] == pl.PLAN_SHA256 for r in all_rows))

    def test_late_rows_flagged_and_logged_in_order(self):
        rows = self.run_log(at(2027, 1, 20))
        self.assertEqual([r["decision_utc"][:10] for r in rows][::2], ["2026-12-28", "2027-01-04", "2027-01-11",
                                                                       "2027-01-18"])
        self.assertEqual([r["late"] for r in rows][::2], ["true", "true", "true", "false"])

    def test_refuses_after_tampering(self):
        self.run_log(at(2027, 1, 5))
        text = self.log.read_text(encoding="utf-8")
        flipped = text.replace(",F1,forward,ON,", ",F1,forward,OFF,") if ",F1,forward,ON," in text \
            else text.replace(",F1,forward,OFF,", ",F1,forward,ON,")
        self.log.write_text(flipped, encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.run_log(at(2027, 1, 12))

    def test_crlf_checkout_still_verifies_and_appends(self):
        self.run_log(at(2027, 1, 5))
        self.log.write_bytes(self.log.read_bytes().replace(b"\n", b"\r\n"))
        self.run_log(at(2027, 1, 12))
        pl.verify_chain(pl.read_log(self.log))

    def test_refuses_on_plan_hash_mismatch(self):
        with self.assertRaises(SystemExit):
            pl.verify_hashes(ROOT, plan_sha="0" * 64)
        fake = self.tmp / "root"
        for rel in ["docs/prereg/dev-027-plan.json", "docs/prereg/dev-027-plan.sha256", *pl.SOURCE_HASHES]:
            (fake / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, fake / rel)
        pl.verify_hashes(fake)                                            # exact copy passes
        p = fake / "docs/prereg/dev-027-plan.json"
        p.write_text(p.read_text(encoding="utf-8").replace('"primary": 0.002', '"primary": 0.003'), encoding="utf-8")
        with self.assertRaises(SystemExit):
            pl.main(["--log", str(self.log)], get=FakeNet(dt.date(2027, 1, 5)), root=fake, now=at(2027, 1, 5))
        self.assertFalse(self.log.exists())

    def test_unpublished_candle_stops_without_rows(self):
        rows = pl.main(["--log", str(self.log), "--data-dir", str(self.data)],
                       get=FakeNet(dt.date(2026, 12, 27)), now=at(2026, 12, 28, 1))
        self.assertEqual(rows, [])
        self.assertFalse(self.log.exists())


class TestPointInTime(unittest.TestCase):
    def setUp(self):
        self.t = dt.date(2027, 1, 4)
        d, self.candles, self.stable = dt.date(2026, 1, 1), {}, {}
        while d <= dt.date(2027, 2, 1):
            s = dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()
            self.candles[d] = (close_of(d), s, s + 86399.999)
            d += dt.timedelta(days=1)
        d = D0
        while d <= dt.date(2027, 2, 1):
            self.stable[d] = (stable_of(d), int(dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()))
            d += dt.timedelta(days=1)

    def test_f1_ignores_data_at_or_after_t(self):
        base = pl.f1_decide(self.candles, self.t)
        moved = dict(self.candles)
        for k in moved:
            if k >= self.t:
                moved[k] = (1e9, *moved[k][1:])
        self.assertEqual(pl.f1_decide(moved, self.t)["_inputs"], base["_inputs"])
        closes = [close_of(self.t - dt.timedelta(days=j)) for j in range(1, 201)]
        want = "ON" if closes[0] > sum(closes) / 200 else "OFF"
        self.assertEqual(base["decision"], want)
        self.assertEqual(ev.fresh_f1(self.candles, self.t), want)       # DEV-024 code path agrees

    def test_r1_ignores_rows_dated_t_or_later(self):
        base = pl.r1_decide(self.stable, self.t)
        moved = {k: ((-1.0 if k >= self.t else v[0]), v[1]) for k, v in self.stable.items()}
        self.assertEqual(pl.r1_decide(moved, self.t)["_inputs"], base["_inputs"])
        g = stable_of(self.t - dt.timedelta(days=1)) / stable_of(self.t - dt.timedelta(days=31)) - 1
        self.assertEqual(base["r1_raw"], "OFF" if g < 0 else "ON")
        self.assertEqual(ev.fresh_r1(self.stable, self.t)[0], base["decision"])

    def test_f1_cash_with_fewer_than_200_closes(self):
        short = {k: v for k, v in self.candles.items() if k >= self.t - dt.timedelta(days=150)}
        self.assertEqual(pl.f1_decide(short, self.t)["decision"], "OFF")


class TestEvaluatorDryRun(Base):
    def test_dry_run_reproduces_and_writes_only_to_data(self):
        now = at(2027, 2, 3)
        self.run_log(now)                                               # 2026-12-28 .. 2027-02-01 (late rows)
        docs_json = ROOT / "docs" / "dev-027-results.json"
        existed = docs_json.exists()
        res = ev.main(["--dry-run", "--log", str(self.log), "--data-dir", str(self.data)],
                      get=FakeNet(now.date()), now=now)
        self.assertTrue(res["primary"]["verdict"].startswith("DRY RUN"))
        self.assertEqual(res["primary"]["match_fresh"], res["primary"]["rows_checked"])
        self.assertEqual(res["primary"]["match_logged_inputs"], res["primary"]["rows_checked"])
        self.assertTrue(res["primary"]["integrity"]["chain_ok"])
        self.assertEqual(res["secondary"]["weeks"], 5)                  # 2026-12-28 .. 2027-01-25 complete weeks
        self.assertIn("DRY RUN", (self.data / "dry_run" / "dev-027-results.md").read_text(encoding="utf-8"))
        self.assertEqual(docs_json.exists(), existed)                   # never writes docs/ in a dry run
        with self.assertRaises(SystemExit):                             # real mode refuses before the judge date
            ev.main(["--log", str(self.log), "--data-dir", str(self.data)], get=FakeNet(now.date()), now=now)

    def test_rehashed_wrong_decision_is_caught(self):
        now = at(2027, 1, 13)
        self.run_log(now)
        rows = pl.read_log(self.log)
        rows[0]["decision"] = "OFF" if rows[0]["decision"] == "ON" else "ON"   # forge and re-chain
        prev = pl.GENESIS
        for r in rows:
            r["prev_row_sha256"] = prev
            r["row_sha256"] = prev = pl.row_hash(r)
        self.log.unlink()
        pl.append_rows(self.log, rows)
        res = ev.main(["--dry-run", "--log", str(self.log), "--data-dir", str(self.data)],
                      get=FakeNet(now.date()), now=now)
        self.assertIn("FAIL", res["primary"]["verdict"])
        self.assertEqual(len(res["primary"]["mismatches"]), 1)
        self.assertEqual(res["primary"]["mismatches"][0]["mismatch_cause"], "code/rule (same inputs)")

    def test_judge_mode_on_synthetic_root(self):
        fake = self.tmp / "root"
        for rel in ["docs/prereg/dev-027-plan.json", "docs/prereg/dev-027-plan.sha256", *pl.SOURCE_HASHES]:
            (fake / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, fake / rel)
        for k in range(14):                                              # weekly runs, one day after each Monday
            day = dt.date(2026, 12, 29) + dt.timedelta(days=7 * k)
            now = dt.datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
            pl.main(["--log", str(self.log), "--data-dir", str(self.data)], get=FakeNet(day), root=fake, now=now)
        now = at(2027, 3, 29, 12)
        res = ev.main(["--log", str(self.log), "--data-dir", str(self.data)], get=FakeNet(now.date()),
                      root=fake, now=now)
        self.assertEqual(res["primary"]["verdict"], "PASS")
        self.assertEqual(res["primary"]["judged_weeks_logged"], 13)
        self.assertEqual(res["primary"]["late_rows"], 0)
        self.assertEqual(res["secondary"]["window"], ["2026-12-28", "2027-03-28"])
        self.assertIn(res["holdouts"]["DEV-023_R1"]["holdout"], ("PASS", "FAIL"))
        self.assertIn(res["holdouts"]["DEV-024_F1"]["holdout"], ("PASS", "FAIL"))
        self.assertTrue((fake / "docs" / "dev-027-results.md").exists())
        with self.assertRaises(SystemExit):                             # judgement runs once
            ev.main(["--log", str(self.log), "--data-dir", str(self.data)], get=FakeNet(now.date()),
                    root=fake, now=now)


if __name__ == "__main__":
    unittest.main()
