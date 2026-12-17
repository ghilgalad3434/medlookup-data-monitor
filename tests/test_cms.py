import unittest

from medlookup_monitor import cms
from tests.fakes import FakeWeb


def row(brand, generic, claims24, maker="Overall", claims23=0):
    return {"Brnd_Name": brand, "Gnrc_Name": generic, "Mftr_Name": maker,
            "Tot_Clms_2023": str(claims23), "Tot_Clms_2024": str(claims24)}


class Rank(unittest.TestCase):
    def test_brands_added_per_medicine_latest_year_supplies_dropped(self):
        rows = [row("Lipitor", "Atorvastatin Calcium", 1000),
                row("Atorvastatin", "atorvastatin calcium", 50000),
                row("Atorvastatin", "Atorvastatin Calcium", 50000, maker="Some Maker"),   # not Overall
                row("Norvasc", "Amlodipine Besylate", 30000, claims23=99999999),
                row("1st Tier Unifine Pentips", "Pen Needle, Diabetic", 900000),
                row("Androgel", "Testosterone", 20000)]
        ranked = cms.rank(rows, top=10)
        self.assertEqual([(d.rank, d.name, d.claims) for d in ranked],
                         [(1, "Atorvastatin Calcium", 51000), (2, "Amlodipine Besylate", 30000),
                          (3, "Testosterone", 20000)])
        self.assertEqual(ranked[0].year, 2024)
        self.assertEqual(len(cms.rank(rows, top=1)), 1)

    def test_shape_changes_are_errors(self):
        with self.assertRaises(cms.CmsError):
            cms.rank([row("x", "y", 1, maker="Maker")], top=5)
        with self.assertRaises(cms.CmsError):
            cms.rank([{"Mftr_Name": "Overall", "Gnrc_Name": "x"}], top=5)


class Fetch(unittest.TestCase):
    def test_pages_until_a_short_page(self):
        web = FakeWeb()
        web.add("offset=0", [row("a", "b", 1)] * cms.PAGE_SIZE)
        web.add(f"offset={cms.PAGE_SIZE}", [row("c", "d", 1)] * 3)
        self.assertEqual(len(cms.fetch_rows(web.get_json)), cms.PAGE_SIZE + 3)
        self.assertEqual(len(web.calls), 2)

    def test_errors(self):
        web = FakeWeb()
        web.add("data.cms.gov", status=403, blocked="HTTP 403")
        with self.assertRaises(cms.CmsError):
            cms.fetch_rows(web.get_json)


if __name__ == "__main__":
    unittest.main()
