"""DEV-043: unit tests for the source-probe helpers (synthetic inputs, no network)."""
import hashlib
import importlib.util
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("dev043_probe", os.path.join(ROOT, "scripts", "dev043_probe_sources.py"))
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


class HelperTests(unittest.TestCase):
    def test_csv_head_facts(self):
        f = probe.csv_head_facts("time,PriceUSD,FlowInExNtv\n2013-12-08,0.001,5\n", ("FlowInExNtv", "AdrBalUSD1MCnt"))
        self.assertEqual(f["columns"], 3)
        self.assertEqual(f["first_row_day"], "2013-12-08")
        self.assertTrue(f["has_FlowInExNtv"])
        self.assertFalse(f["has_AdrBalUSD1MCnt"])

    def test_csv_head_facts_partial_row_ignored(self):
        f = probe.csv_head_facts("time,a,b\n2013-12-08,1\n")
        self.assertIsNone(f["first_row_day"])

    def test_csv_last_day_skips_partial_line(self):
        self.assertEqual(probe.csv_last_day("2026-05-23,1,2\n2026-05-24,3,4\n,5"), "2026-05-24")
        self.assertIsNone(probe.csv_last_day("no dates here"))

    def test_needs_key(self):
        self.assertTrue(probe.needs_key(401, ""))
        self.assertTrue(probe.needs_key(402, "{}"))
        self.assertTrue(probe.needs_key(400, '{"error_message":"Variable api_key is not set."}'))
        self.assertTrue(probe.needs_key(200, '{"status":"0","message":"NOTOK","result":"Missing/Invalid API Key"}'))
        self.assertFalse(probe.needs_key(200, '{"data":[1,2,3]}'))
        self.assertFalse(probe.needs_key(429, "Please limit requests to one every 5 seconds"))

    def test_llama_chain_first_days_on_truncated_text(self):
        text = ('{"chainTvls":{"Bitcoin":{"tvl":[{"date":1668211200,"totalLiquidityUSD":1}]},'
                '"Tron":{"tvl":[{"date":1668297600,"totalLiq')
        self.assertEqual(probe.llama_chain_first_days(text), {"Bitcoin": "2022-11-12", "Tron": "2022-11-13"})

    def test_day_converters(self):
        self.assertEqual(probe.ms_to_day(1616544000000), "2021-03-24")
        self.assertEqual(probe.s_to_day(1688083200), "2023-06-30")


class GuardrailTests(unittest.TestCase):
    def test_probe_names_unique_and_no_keys_in_urls(self):
        names = [p["name"] for p in probe.PROBES]
        self.assertEqual(len(names), len(set(names)))
        for p in probe.PROBES:
            self.assertNotRegex(p["url"], re.compile(r"(api_?key|apikey|token=|access_token)=", re.I), p["name"])

    def test_generic_user_agent_and_byte_caps(self):
        self.assertNotIn("@", probe.UA)
        self.assertLessEqual(probe.TOTAL_CAP, 100_000_000)
        for p in probe.PROBES:
            self.assertLessEqual(p.get("cap", probe.DEFAULT_CAP), 12_000_000)

    def test_downloads_go_to_gitignored_data(self):
        self.assertTrue(os.path.relpath(probe.RAW_DIR, ROOT).replace("\\", "/").startswith("data/"))

    def test_no_scheduling_in_script(self):
        with open(os.path.join(ROOT, "scripts", "dev043_probe_sources.py"), encoding="utf-8") as f:
            src = f.read()
        for word in ("schtasks", "Register-ScheduledTask", "crontab", "while True"):
            self.assertNotIn(word, src)


class PlanAndReportTests(unittest.TestCase):
    def test_plan_hash_matches_record(self):
        plan = os.path.join(ROOT, "docs", "prereg", "dev-043-plan.json")
        with open(plan, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        with open(plan.replace(".json", ".sha256"), encoding="utf-8") as f:
            self.assertEqual(f.read().split()[0], digest)
        with open(plan, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["pick_rules"]["max_picks"], 3)

    def test_report_has_at_most_three_picks(self):
        path = os.path.join(ROOT, "docs", "dev-043-free-sources.md")
        if not os.path.exists(path):
            self.skipTest("report not written yet")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        picks = re.findall(r"^### Pick (\d)", text, re.M)
        self.assertGreaterEqual(len(picks), 1)
        self.assertLessEqual(len(picks), 3)
        for word in ("Hypothesis", "Independent events", "Smallest detectable edge", "Cost", "Test date"):
            self.assertEqual(text.count("**" + word), len(picks), word)

    def _report(self):
        path = os.path.join(ROOT, "docs", "dev-043-free-sources.md")
        if not os.path.exists(path):
            self.skipTest("report not written yet")
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_report_lists_deviations_and_logged_total(self):
        text = self._report()
        self.assertIn("## 7. Deviations from plan PR-DEV043-v1", text)
        for item in ("6 MB", "8 MB", "12 MB", "per run", "60 MB"):
            self.assertIn(item, text.split("## 7.")[1], item)
        with open(os.path.join(ROOT, "docs", "dev-043-access-log.json"), encoding="utf-8") as f:
            log = json.load(f)
        self.assertEqual(log["total_bytes"], sum(p["bytes"] for p in log["probes"]))
        self.assertIn(f"{log['total_bytes']:,}", text)
        self.assertNotIn("more than 12 MB per exchange", text)

    def test_two_group_mde_values_in_report(self):
        text = self._report()
        mde = lambda sd, n1, n2: 2.8 * sd * (1 / n1 + 1 / n2) ** 0.5
        self.assertEqual(f"{mde(8, 128, 820):.1f}", "2.1")
        self.assertEqual(f"{mde(10, 49, 198):.1f}", "4.5")
        self.assertIn("**2.1 pp**", text)
        self.assertIn("**4.5 pp per week**", text)

    def test_logged_defillama_replies_are_lower_bounds(self):
        with open(os.path.join(ROOT, "docs", "dev-043-access-log.json"), encoding="utf-8") as f:
            P = {p["name"]: p for p in json.load(f)["probes"]}
        self.assertTrue(P["llama_binance_cex"]["truncated_at_cap"])
        self.assertEqual(P["llama_binance_cex"]["bytes"], 6_000_000)
        self.assertTrue(P["llama_okx_cex"]["truncated_at_cap"])
        self.assertEqual(P["llama_okx_cex"]["bytes"], 3_000_000)


if __name__ == "__main__":
    unittest.main()
