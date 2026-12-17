"""The lists committed in data/reference/ load, and the medicines everyone expects are there."""

import unittest
from datetime import date

from medlookup_monitor.names import name_keys
from medlookup_monitor.reference import LISTS, MINIMUM_ENTRIES, entry_keys, load_lists


class CommittedLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lists = {r.list_id: r for r in load_lists()}

    def test_all_three_lists_are_imported(self):
        self.assertEqual(set(self.lists), set(LISTS))
        for ref in self.lists.values():
            with self.subTest(ref.list_id):
                self.assertGreaterEqual(len(ref.entries), MINIMUM_ENTRIES)
                self.assertGreater(sum(e.outpatient for e in ref.entries), MINIMUM_ENTRIES // 2)
                self.assertLessEqual(ref.published, date.today())

    def test_common_medicines_found_on_every_list(self):
        for medicine in ("paracetamol", "ibuprofen", "amoxicillin", "metformin", "salbutamol",
                         "omeprazole", "losartan", "levothyroxine"):
            wanted = name_keys(medicine)
            for ref in self.lists.values():
                if medicine in ("omeprazole", "losartan") and ref.list_id == "igss":
                    continue   # IGSS lists esomeprazole/lansoprazole and irbesartan/candesartan instead
                with self.subTest(medicine=medicine, list=ref.list_id):
                    self.assertTrue(any(entry_keys(e) & wanted for e in ref.entries))


if __name__ == "__main__":
    unittest.main()
