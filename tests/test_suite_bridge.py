"""suite_bridge against the real suite, when it's on this machine (RANKD_DIR or ../rankd-suite).

These catch a changed function in the suite before a real run does. Without the suite they
are skipped, so the other tests still run anywhere."""

import inspect
import unittest

try:
    import suite_bridge
except Exception as exc:   # the suite isn't here: skip these tests, nothing else
    suite_bridge = None
    REASON = f"Rankd Suite not available: {exc}"
else:
    REASON = ""


@unittest.skipIf(suite_bridge is None, REASON)
class Bridge(unittest.TestCase):
    def test_honest_user_agent(self):
        headers = suite_bridge.web_rules().headers()
        self.assertTrue(headers["User-Agent"].startswith("RankdSuite-MedlookupDataMonitor/"))
        self.assertNotIn("Mozilla", headers["User-Agent"])

    def test_block_rules_come_from_the_suite(self):
        rules = suite_bridge.web_rules()
        self.assertTrue(rules.is_blocked(403, {}, b""))
        self.assertIsNone(rules.is_blocked(200, {}, b"{}"))
        self.assertEqual(suite_bridge.blocked_title("api.fda.gov"),
                         "MedlookupDataMonitor blocked by firewall on api.fda.gov")

    def test_borrowed_functions_take_the_arguments_used(self):
        notify = inspect.signature(suite_bridge._notify).parameters
        for name in ("html", "attachments", "to", "dry_run", "immediate"):
            self.assertIn(name, notify)
        report = inspect.signature(suite_bridge._issues.report).parameters
        for name in ("severity", "source", "site", "details", "profile"):
            self.assertIn(name, report)
        self.assertIn("profile", inspect.signature(suite_bridge._issues.sweep).parameters)

    def test_dry_run_report_goes_nowhere(self):
        cfg = {"_profile": {"name": "own", "subject_prefix": "[CHGT]"}, "notify_email": "x@example.com"}
        subject = suite_bridge.send_report("MedLookup data check: test", "<p>hi</p>", cfg,
                                           ["x@example.com"], [], dry_run=True)
        self.assertEqual(subject, "[CHGT] MedLookup data check: test")


if __name__ == "__main__":
    unittest.main()
