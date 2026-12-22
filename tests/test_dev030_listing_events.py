"""Offline tests for DEV-030 (listing-announcement event study).

Run: python -m unittest tests.test_dev030_listing_events -v
"""
import json
import pathlib
import unittest

from research.listing_events import core, events, sensitivity

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _page(posts):
    out = []
    for pid, iso, text in posts:
        out.append(f'<div class="tgme_widget_message_wrap js-widget_message_wrap">'
                   f'<div data-post="binance_announcements/{pid}">'
                   f'<div class="tgme_widget_message_text js-message_text" dir="auto">{text}</div>'
                   f'<a class="tgme_widget_message_date"><time datetime="{iso}" class="time">x</time></a></div>')
    return "<html>" + "".join(out) + "</html>"


class ListingEventsTest(unittest.TestCase):
    def test_classify_titles(self):
        assert events.classify("Binance Futures Will Launch USDⓈ-M ABCUSDT Perpetual Contract") == "FUTURES"
        assert events.classify("Binance Margin Will Add New Pairs - 2026-06-23") == "MARGIN"
        assert events.classify("Binance Will Add Re (RE) on Earn, Buy Crypto, Convert, VIP Loan, Margin & Futures") == "MARGIN"
        assert events.classify("Binance Will List Aerodrome (AERO) with Seed Tag Applied") == "SPOT_LISTING"
        assert events.classify("Binance Lists LRC") == "SPOT_LISTING"
        assert events.classify("Binance Margin And Loan Will Delist HOT, THE on 2026-07-03") is None
        assert events.classify("Notice of Removal of Margin Trading Pairs - 2026-06-19") is None
        assert events.classify("Binance Will Delist ABC") is None


    def test_coins_of(self):
        assert events.coins_of("FUTURES", "Binance Futures Will Launch USDⓈ-M 1000PEPEUSDT and ABCUSDT Perpetual", "") == ["PEPE", "ABC"]
        body = "Binance Margin Will Add New Pairs - 2026-06-23\n\nBinance Margin will list XLM/U and XLM/USD1 pairs"
        assert events.coins_of("MARGIN", "Binance Margin Will Add New Pairs - 2026-06-23", body) == ["XLM"]
        assert events.coins_of("SPOT_LISTING", "Binance Will List Genius (GENIUS) and OpenGradient (OPG)", "") == ["GENIUS", "OPG"]
        assert events.coins_of("SPOT_LISTING", "Binance Lists LRC", "") == ["LRC"]


    def test_build_eligibility_dedupe_and_first_of_kind(self):
        page = _page([
            (10, "2022-03-01T10:00:05+00:00", "Binance Margin Will Add ABC/USDT on Isolated Margin"),
            (11, "2022-03-03T10:00:00+00:00", "Binance Futures Will Launch USDⓈ-M ABCUSDT Perpetual Contract"),
            (12, "2022-04-01T10:00:00+00:00", "Binance Margin Will Add ABC/BTC on Isolated Margin"),
            (13, "2022-05-01T10:00:00+00:00", "Binance Will List Newcoin (NEW)"),
            (14, "2022-05-02T10:00:00+00:00", "Binance Futures Will Launch USDⓈ-M DAIUSDT Perpetual Contract"),
            (9, "2021-06-01T10:00:00+00:00", "Binance Futures Will Launch USDⓈ-M XYZUSDT Perpetual Contract"),
            (15, "2022-06-01T10:00:00+00:00", "Binance Futures Will Launch USDⓈ-M XYZUSDT Perpetual Contract"),
        ])
        dates = {"ABCUSDT": {"2022-02-28", "2022-03-02", "2022-03-31"}, "DAIUSDT": {"2022-05-01"},
                 "XYZUSDT": {"2022-05-31"}, "NEWUSDT": {"2022-05-01"}}
        evs = events.build([page], dates, {"ABCUSDT": "2021-08", "DAIUSDT": "2021-08", "NEWUSDT": "2022-05"})
        by = {(e["post"], e["coin"]): e["exclusion"] for e in evs}
        assert by[(10, "ABC")] == ""
        assert by[(11, "ABC")] == "same_coin_within_7d"
        assert by[(12, "ABC")] == "repeat_mention_of_kind"
        assert by[(13, "NEW")] == "not_on_binance_spot_usdt_before_announcement"
        assert by[(14, "DAI")] == "stablecoin"
        assert by[(9, "XYZ")] == "outside_study_window"
        assert by[(15, "XYZ")] == "repeat_mention_of_kind"
        assert [e["time_utc"] for e in evs if e["post"] == 10] == ["2022-03-01T10:00:05Z"]


    def test_fill_price_no_lookahead(self):
        t0 = core.to_ms("2022-03-01T10:00:05Z")
        base = core.to_ms("2022-03-01T10:00:00Z")
        mins = core.sorted_series({base + i * core.MIN: 100.0 + i for i in range(0, 200)})
        # +5 min = 10:05:05 -> first candle opening at or after it is 10:06 (i=6)
        assert core.fill_price(mins, t0 + 5 * core.MIN) == 106.0
        # candle exactly on the minute is allowed
        assert core.fill_price(mins, base + 30 * core.MIN) == 130.0
        # beyond tolerance -> None
        sparse = core.sorted_series({base: 1.0, base + 60 * core.MIN: 2.0})
        assert core.fill_price(sparse, base + core.MIN) is None


    def test_control_and_event_returns(self):
        t0 = core.to_ms("2022-03-01T10:00:00Z")
        mins = core.sorted_series({t0 - 70 * core.MIN + i * core.MIN: 100.0 for i in range(8 * 24 * 60)})
        members = {f"S{i}USDT": {core.floor_hour(t0) + h * core.HOUR: 10.0 * (1.01 ** h) for h in range(-2, 200)}
                   for i in range(30)}
        r = core.event_returns(t0, mins, members)
        leg = r["E30m_X24h"]
        assert leg["gross"] == 0.0 and leg["n_ctrl"] == 30
        assert abs(leg["control"] - (1.01 ** 24 - 1)) < 1e-9
        assert abs(core.excess(leg, 0.005) - (0 - 0.005 - (1.01 ** 24 - 1))) < 1e-12
        few = {k: v for k, v in list(members.items())[:10]}
        assert core.control_return(few, t0, t0 + core.HOUR)[0] is None


    def test_bootstrap_and_verdict(self):
        vals = [0.01] * 120
        s = core.summarize(vals, list(range(120)))
        assert abs(s["ci95_low"] - 0.01) < 1e-12 and core.verdict(s)["verdict"] == "PASS"
        s2 = core.summarize([0.01] * 60 + [-0.005] * 60, list(range(120)))
        assert core.verdict(s2)["verdict"] == "FAIL"  # second half negative
        s3 = core.summarize([0.01] * 99, list(range(99)))
        assert core.verdict(s3)["checks"]["n_events_ge_100"] is False
        # clusters: identical posts resampled together
        lo, hi = core.cluster_bootstrap_ci([1.0, 1.0, -1.0, -1.0], ["a", "a", "b", "b"], b=2000)
        assert lo == -1.0 and hi == 1.0

    def test_pair_only_flag(self):
        t3719 = ("Binance Adds CELO, COTI, FLUX, HBAR, ICX, POND, YGG on Cross Margin and BTC/USDC, CELO/BUSD, "
                 "ETH/USDC, FTM/ETH, LINK/ETH, LUNA/ETH, POWR/ETH, SAND/ETH, SOL/ETH, SYS/USDT, XMR/ETH on Isolated Margin")
        self.assertTrue(sensitivity.pair_only("BTC", t3719))
        self.assertTrue(sensitivity.pair_only("SOL", t3719))
        self.assertFalse(sensitivity.pair_only("CELO", t3719))  # also named as an asset
        self.assertTrue(sensitivity.pair_only("XLM", "Binance Margin Will Add New Pairs - 2026-06-23"))
        self.assertFalse(sensitivity.pair_only("RE", "Binance Will Add Re (RE) on Earn, Buy Crypto, Convert, VIP Loan, Margin & Futures"))

    def test_counts_table_matches_freeze_and_results_doc(self):
        freeze = json.loads((ROOT / "docs" / "dev-030-events-freeze.json").read_text(encoding="utf-8"))
        tbl = sensitivity.counts_table(freeze)
        self.assertIn("| Margin additions | 484 | **171** | 171 | 66 | 9 | 0 | 67 |", tbl)
        md = (ROOT / "docs" / "dev-030-results.md").read_text(encoding="utf-8")
        self.assertIn(tbl, md)
        self.assertEqual(freeze["n_eligible_posts"], 88)


if __name__ == "__main__":
    unittest.main()
