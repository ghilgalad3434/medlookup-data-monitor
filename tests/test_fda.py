import unittest

from medlookup_monitor import fda
from tests.fakes import FakeWeb, counts


def web_for(names, types, dea):
    web = FakeWeb()
    web.add("count=generic_name.exact", counts(*names))
    web.add("count=product_type.exact", counts(*types))
    web.add("count=dea_schedule", counts(*dea) if dea else None, status=200 if dea else 404)
    return web


class CheckDrug(unittest.TestCase):
    def test_only_names_of_the_same_medicine_are_used(self):
        web = web_for([("Acetaminophen and Codeine Phosphate", 36),
                       ("Butalbital, Acetaminophen, Caffeine and Codeine Phosphate", 5)],
                      [("HUMAN PRESCRIPTION DRUG", 60)], [("CIII", 29), ("CV", 1)])
        result = fda.check_drug("acetaminophen/codeine", web.get_json)
        self.assertEqual(result.names, ["Acetaminophen and Codeine Phosphate"])
        self.assertEqual((result.otc, result.rx, result.schedule), (0, 60, "Schedule III"))
        first = web.calls[0][0]
        self.assertIn("generic_name:(acetaminophen+AND+codeine)", first)
        self.assertIn('generic_name.exact:("Acetaminophen and Codeine Phosphate")', web.calls[1][0])

    def test_two_spellings_of_one_medicine_are_not_a_combination(self):
        web = FakeWeb()
        web.add("generic_name:(acetaminophen)&count=generic_name.exact", counts(("Acetaminophen", 900)))
        web.add("count=product_type.exact", counts(("HUMAN OTC DRUG", 800), ("HUMAN PRESCRIPTION DRUG", 100)))
        result = fda.check_drug("paracetamol / acetaminophen", web.get_json)
        self.assertEqual(result.names, ["Acetaminophen"])
        self.assertIn("generic_name:(paracetamol)", web.calls[0][0])       # tried first, found nothing
        self.assertIn("generic_name:(acetaminophen)", web.calls[1][0])

    def test_salt_names_on_the_fda_side_match(self):
        web = FakeWeb()
        web.add("count=generic_name.exact", counts(("Aclidinium Bromide", 4)))
        web.add("count=product_type.exact", counts(("HUMAN PRESCRIPTION DRUG", 4)))
        self.assertEqual(fda.check_drug("aclidinium", web.get_json).rx, 4)

    def test_not_listed_in_the_us(self):
        web = FakeWeb()   # every request: 404 no matches
        result = fda.check_drug("metamizole", web.get_json)
        self.assertEqual((result.otc, result.rx, result.error), (0, 0, ""))
        self.assertEqual(len(web.calls), 1)

    def test_block_and_errors(self):
        web = FakeWeb()
        web.add("api.fda.gov", status=429, blocked="HTTP 429")
        self.assertEqual(fda.check_drug("ibuprofen", web.get_json).blocked, "HTTP 429")
        web = FakeWeb()
        web.add("api.fda.gov", status=500)
        self.assertTrue(fda.check_drug("ibuprofen", web.get_json).error)
        self.assertTrue(fda.check_drug("", web.get_json).error)


class Disagreements(unittest.TestCase):
    def r(self, otc=0, rx=0, schedule="", error=""):
        return fda.FdaResult(otc=otc, rx=rx, schedule=schedule, error=error)

    def test_agreement(self):
        # One Rx listing among 900 OTC ones is noise.
        self.assertEqual(fda.disagreements("OTC", "", self.r(otc=900, rx=1)), [])
        self.assertEqual(fda.disagreements("OTC and Rx (dose-dependent)", "", self.r(otc=900, rx=300)), [])
        self.assertEqual(fda.disagreements("Rx only", "", self.r(rx=50)), [])
        controlled = self.r(rx=60, schedule="Schedule III")
        self.assertEqual(fda.disagreements("Schedule III", "Schedule III", controlled), [])
        self.assertEqual(fda.disagreements("Not available in the US", "", self.r()), [])
        self.assertEqual(fda.disagreements("OTC", "", self.r(error="timeout")), [])

    def test_status_differences(self):
        self.assertIn("no current US listing", fda.disagreements("Rx only", "", self.r())[0])
        self.assertIn("OTC and Rx", fda.disagreements("OTC", "", self.r(otc=900, rx=300))[0])
        self.assertIn("prescription only", fda.disagreements("OTC", "", self.r(rx=40))[0])
        self.assertIn("Withdrawn", fda.disagreements("Withdrawn from US market", "", self.r(rx=12))[0])

    def test_schedule_differences(self):
        problems = fda.disagreements("Rx only", "", self.r(rx=60, schedule="Schedule IV"))
        self.assertEqual(problems, ["The FDA listings are mostly Schedule IV; MedLookup has no schedule."])
        problems = fda.disagreements("Rx only", "Schedule II", self.r(rx=60))
        self.assertIn("none of the FDA listings", problems[0])

    def test_saved_result_round_trip(self):
        result = self.r(otc=3, rx=4, schedule="Schedule V")
        self.assertEqual(fda.FdaResult.from_json(result.to_json()), result)
        self.assertEqual(fda.FdaResult.from_json({"otc": 1}).rx, 0)


if __name__ == "__main__":
    unittest.main()
