import unittest
from datetime import date

from medlookup_monitor.cms import TopDrug
from medlookup_monitor.gaps import find_gaps
from medlookup_monitor.http_client import JsonResponse
from medlookup_monitor.lists_import import ListEntry
from medlookup_monitor.names import name_keys
from medlookup_monitor.reference import LISTS, RefList
from medlookup_monitor.site import MissedSearch, SiteError, fetch_report, parse_report
from tests.fakes import FakeWeb


def report_json(drugs=None, missed=None):
    return {"site": "https://latammeds.link/", "plugin_version": "1.5.0", "drug_count": 2,
            "check_types": {"missing_fields": {"label": "Missing information", "severity": "warning"},
                            "bad_us_status": {"label": "US status will not show as a badge",
                                              "severity": "error"}},
            "check_counts": {"missing_fields": "1", "bad_us_status": 0},
            "issues": [{"drug_id": 1, "title": "ibuprofen", "type": "missing_fields",
                        "detail": "Warnings (ES)"}],
            "missed_searches": (missed if missed is not None
                                else [{"term": "buscapina", "hits": "4", "last_seen": "x"}]),
            "drugs": drugs if drugs is not None else [
                {"id": 1, "generic_en": "ibuprofen", "generic_es": "ibuprofeno", "rx_status_US": "OTC",
                 "rx_status_latam": "", "controlled_schedule_US": "", "brands": {"MX": ["Advil"]},
                 "edit_url": "https://latammeds.link/wp-admin/post.php?post=1&action=edit"},
                {"id": 2, "generic_en": "acetaminophen/codeine", "generic_es": "paracetamol/codeína",
                 "rx_status_US": "Schedule III", "rx_status_latam": "",
                 "controlled_schedule_US": "Schedule III",
                 "brands": [], "edit_url": ""}]}


class Report(unittest.TestCase):
    def test_parse(self):
        rep = parse_report(report_json())
        self.assertEqual(len(rep.drugs), 2)
        self.assertEqual(rep.drugs[0].brands, {"MX": ["Advil"]})
        self.assertEqual(rep.drugs[1].brands, {})                 # PHP's empty array
        self.assertEqual(rep.missed[0].hits, 4)                   # sent as text
        self.assertEqual(rep.check_counts["missing_fields"], 1)
        self.assertTrue(name_keys("Ibuprofeno") & rep.all_keys().keys())
        self.assertTrue(name_keys("codeine + paracetamol") & rep.all_keys().keys())

    def test_errors_say_what_to_fix(self):
        for status, kind in ((401, "login"), (403, "permission"), (404, "plugin"), (500, "unreachable")):
            web = FakeWeb()
            web.add("/report", {"code": "x"}, status=status)
            with self.subTest(status=status), self.assertRaises(SiteError) as caught:
                fetch_report("https://latammeds.link", ("u", "p"), web.get_json)
            self.assertEqual(caught.exception.kind, kind)
        with self.assertRaises(SiteError):
            parse_report({"nothing": True})

    def test_a_page_instead_of_the_report_says_what_it_was(self):
        web = FakeWeb()
        page = JsonResponse(200, None, None, "the answer wasn't JSON", "text/html",
                            "https://latammeds.link/", 'page titled "LatAmMeds": Home')
        web.routes.append(("/report", page))
        with self.assertRaises(SiteError) as caught:
            fetch_report("https://latammeds.link", ("u", "p"), web.get_json)
        message = str(caught.exception)
        self.assertIn("type text/html", message)
        self.assertIn("from https://latammeds.link/", message)
        self.assertIn('It said: page titled "LatAmMeds": Home', message)

    def test_login_goes_with_the_request(self):
        web = FakeWeb()
        web.add("/wp-json/medlookup/v1/report", report_json())
        fetch_report("https://latammeds.link/", ("bill", "secret"), web.get_json)
        self.assertEqual(web.calls,
                         [("https://latammeds.link/wp-json/medlookup/v1/report", ("bill", "secret"))])


def ref(list_id, *entries):
    return RefList(list_id, LISTS[list_id], "test", date(2025, 1, 1), date(2025, 1, 1),
                   [ListEntry(n, "", set(), everyday) for n, everyday in entries])


class Gaps(unittest.TestCase):
    def setUp(self):
        self.site = parse_report(report_json())
        self.lists = [ref("who", ("Ibuprofen", True), ("Amoxicillin", True), ("Propofol", False),
                          ("Paracetamol (acetaminophen)", True)),
                      ref("cnis", ("Amoxicilina", True), ("Ibuprofeno", True), ("Buscapina", True)),
                      ref("igss", ("Amoxicilina", True), ("Codeína", False))]
        self.top = [TopDrug(1, "Atorvastatin Calcium", 100, 2024), TopDrug(2, "Amoxicillin", 90, 2024)]

    def test_merged_across_lists_and_ranked(self):
        result = find_gaps(self.site.all_keys(), self.lists, self.top, self.site.missed)
        names = [g.name for g in result.gaps]
        self.assertEqual(names[0], "Buscapina")        # everyday and searched for
        self.assertEqual(names[1], "Amoxicillin")      # on four lists
        self.assertEqual(result.gaps[1].sources, ["WHO", "Mexico", "Guatemala", "US top"])
        self.assertEqual(result.gaps[1].spanish_name, "Amoxicilina")
        self.assertNotIn("Ibuprofen", names)            # MedLookup has it
        self.assertEqual(names[-1], "Propofol")         # hospital-only last
        self.assertEqual(result.missed[0].on_lists.name, "Buscapina")

    def test_combination_parts_and_coverage(self):
        result = find_gaps(self.site.all_keys(), self.lists, None, [])
        # Paracetamol alone isn't in MedLookup (only with codeine), so it is a gap, not covered.
        self.assertIn("Paracetamol (acetaminophen)", [g.name for g in result.gaps])
        who = next(c for c in result.coverage if c.list_id == "who")
        self.assertEqual((who.total, who.covered, who.everyday_total, who.everyday_covered), (4, 1, 3, 1))

    def test_missed_search_for_something_medlookup_has(self):
        result = find_gaps(self.site.all_keys(), [], None, [MissedSearch("Ibuprofeno", 2, "")])
        self.assertEqual(result.missed[0].in_medlookup.id, 1)


if __name__ == "__main__":
    unittest.main()
