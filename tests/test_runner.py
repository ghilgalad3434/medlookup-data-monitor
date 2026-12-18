import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from medlookup_monitor import runner
from tests.fakes import FakeWeb, counts, rules
from tests.test_site_and_gaps import report_json

SITE = "https://latammeds.link"


class FakeSuite:
    """What suite_bridge provides, in memory."""

    def __init__(self, folder: Path, login=True, settings=None):
        self.folder = folder
        cred = ([{"url": "https://www.latammeds.link/", "username": "bill", "app_password": "abcd 1234"}]
                if login else [])
        self.cfg = {"_profile": {"name": "own"}, "clients": [{"name": "LatAmMeds", "wp_credentials": cred}],
                    "medlookup_monitor": settings or {}}
        self.issues, self.swept, self.sent = [], [], []

    def load_profile(self, name):
        return self.cfg

    def state_dir(self, cfg):
        return self.folder

    def load_json(self, path, default=None):
        path = Path(path)
        return json.loads(path.read_text()) if path.exists() else default

    def save_json(self, path, data):
        Path(path).write_text(json.dumps(data))

    def report_issue(self, key, title, cfg, severity="notice", site="", details=""):
        self.issues.append((key, title, severity, details))

    def sweep_issues(self, seen, cfg):
        self.swept.append(set(seen))

    def send_report(self, subject, html, cfg, to, attachments, dry_run=False):
        for a in attachments:
            self.assertable = Path(a).read_text(encoding="utf-8-sig")
        self.sent.append({"subject": subject, "html": html, "to": to, "attachments": attachments,
                          "dry_run": dry_run})
        return subject

    def web_rules(self):
        return rules()

    def blocked_title(self, host):
        return f"MedlookupDataMonitor blocked by firewall on {host}"

    def blocked_details(self, host, reason, url=""):
        return f"{host} refused ({reason})"


def site_web(drugs=None, missed=None):
    web = FakeWeb()
    web.add("/wp-json/medlookup/v1/report", report_json(drugs, missed))
    web.add("data.cms.gov", [{"Brnd_Name": "Lipitor", "Gnrc_Name": "Atorvastatin Calcium",
                              "Mftr_Name": "Overall",
                              "Tot_Clms_2024": "900"}])
    web.add("generic_name:(ibuprofen)&count=generic_name.exact", counts(("Ibuprofen", 900)))
    web.add('"Ibuprofen")&count=product_type',
            counts(("HUMAN OTC DRUG", 900), ("HUMAN PRESCRIPTION DRUG", 300)))
    web.add("generic_name:(acetaminophen+AND+codeine)", counts(("Acetaminophen and Codeine Phosphate", 60)))
    web.add('"Acetaminophen and Codeine Phosphate")&count=product_type',
            counts(("HUMAN PRESCRIPTION DRUG", 60)))
    web.add('"Acetaminophen and Codeine Phosphate")&count=dea', counts(("CIII", 59)))
    return web


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def go(self, suite, web, argv=None, today=date(2026, 12, 18)):
        fake_client = mock.Mock(get_json=web.get_json)
        with mock.patch.object(runner, "HttpClient", return_value=fake_client):
            return runner.run(suite, argv or [], today=today)

    def test_no_login_reports_an_issue_and_fails(self):
        suite = FakeSuite(self.folder, login=False)
        self.assertEqual(self.go(suite, FakeWeb()), 1)
        self.assertEqual(suite.issues[0][0], "medlookup:login:latammeds.link")
        self.assertEqual(suite.sent, [])

    def test_rejected_login_says_so(self):
        suite = FakeSuite(self.folder)
        web = FakeWeb()
        web.add("/report", {"code": "invalid_username"}, status=401)
        self.assertEqual(self.go(suite, web), 1)
        self.assertIn("application password", suite.issues[0][3])

    def test_full_run_sends_one_report_with_csv(self):
        suite = FakeSuite(self.folder, settings={"report_to": "me@example.com"})
        web = site_web(missed=[{"term": "<script>x</script>", "hits": 3, "last_seen": ""}])
        self.assertEqual(self.go(suite, web), 0)
        sent = suite.sent[0]
        self.assertEqual(sent["to"], ["me@example.com"])
        self.assertTrue(sent["subject"].startswith(
            "MedLookup data check: nothing to fix, 1 US status to check"))
        self.assertIn("OTC and Rx (dose-dependent)", sent["html"])      # ibuprofen differs from the FDA
        self.assertIn("&lt;script&gt;", sent["html"])                     # visitor text escaped
        self.assertNotIn("<script>", sent["html"])
        self.assertIn("Missing medicine,Atorvastatin,Atorvastatina,\"WHO, Mexico, Guatemala, US top\",yes,1",
                      suite.assertable)                                   # gap in the CSV, with its US rank
        self.assertEqual(json.loads((self.folder / "last_run.json").read_text())["fda"], 1)
        self.assertEqual(suite.issues, [])
        self.assertEqual(suite.swept, [set()])                           # earlier problems now fixed

    def test_fda_checks_a_share_per_run_and_keeps_results(self):
        suite = FakeSuite(self.folder, settings={"fda_per_run": 1})
        web = site_web()
        self.go(suite, web, ["--skip-us-top"])
        self.assertEqual(len(json.loads((self.folder / "fda.json").read_text())), 1)
        self.go(suite, web, ["--skip-us-top"])
        saved = json.loads((self.folder / "fda.json").read_text())
        self.assertEqual(set(saved), {"1", "2"})
        self.assertEqual(saved["2"]["result"]["schedule"], "Schedule III")
        # Third run: nothing due, so no FDA requests at all.
        calls = len(web.calls)
        self.go(suite, web, ["--skip-us-top"])
        self.assertEqual([c for c in web.calls[calls:] if "fda" in c[0]], [])

    def test_results_from_older_matching_rules_are_checked_again(self):
        suite = FakeSuite(self.folder)
        old = {"generic_en": "ibuprofen", "checked": "2026-12-17", "result": {"otc": 0, "rx": 0}}
        (self.folder / "fda.json").write_text(json.dumps({"1": old}))
        web = site_web()
        self.go(suite, web, ["--skip-us-top"])
        saved = json.loads((self.folder / "fda.json").read_text())
        self.assertEqual(saved["1"]["result"]["otc"], 900)
        self.assertEqual(saved["1"]["rules"], runner.fda.RULES)

    def test_fda_block_is_an_issue_and_the_report_still_goes(self):
        suite = FakeSuite(self.folder)
        web = FakeWeb()
        web.add("/report", report_json())
        web.add("api.fda.gov", status=403, blocked="HTTP 403")
        self.assertEqual(self.go(suite, web, ["--skip-us-top"]), 0)
        self.assertEqual(suite.issues[0][0], "medlookup:blocked:api.fda.gov")
        self.assertIn("FDA", suite.sent[0]["html"])

    def test_dry_run_saves_a_preview(self):
        suite = FakeSuite(self.folder)
        self.go(suite, site_web(), ["--dry-run", "--skip-fda"])
        self.assertTrue(suite.sent[0]["dry_run"])
        self.assertTrue((self.folder / "preview.html").exists())
        self.assertFalse((self.folder / "last_run.json").exists())


class Settings(unittest.TestCase):
    def test_defaults_and_cleanup(self):
        opts = runner.settings({"medlookup_monitor": {"report_to": "a@x.com, b@x.com", "us_top": "-5"}})
        self.assertEqual(opts["report_to"], ["a@x.com", "b@x.com"])
        self.assertEqual(opts["us_top"], 0)
        self.assertEqual(opts["site"], SITE)

    def test_login_still_a_vault_marker_is_not_used(self):
        cred = {"url": SITE, "username": "u", "app_password": "vault:wp:latammeds.link"}
        cfg = {"clients": [{"wp_credentials": [cred]}]}
        self.assertIsNone(runner.find_login(cfg, SITE))


if __name__ == "__main__":
    unittest.main()
