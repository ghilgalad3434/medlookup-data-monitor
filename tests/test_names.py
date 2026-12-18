import unittest

from medlookup_monitor.names import name_keys, strip_accents


def same(a: str, b: str) -> bool:
    return bool(name_keys(a) & name_keys(b))


class SameMedicineAcrossLanguages(unittest.TestCase):
    def test_spanish_and_english_names_match(self):
        for spanish, english in [
            ("Amoxicilina + Ácido clavulánico", "amoxicillin + clavulanic acid"),
            ("ácido acetilsalicílico", "acetylsalicylic acid"),
            ("Hidroclorotiazida Clorhidrato", "hydrochlorothiazide"),
            ("Paracetamol (acetaminofén)", "acetaminophen"),
            ("Levotiroxina sódica", "levothyroxine"),
            ("Dexketoprofeno Trometamol", "dexketoprofen"),
            ("Trimetoprim con Sulfametoxazol", "sulfamethoxazole + trimethoprim"),
            ("Losartán e hidroclorotiazida", "losartan/hydrochlorothiazide"),
            ("TRAMADOL / PARACETAMOL", "tramadol + acetaminophen"),
            ("Imipenem - Cilastatina", "imipenem + cilastatin"),
        ]:
            with self.subTest(spanish=spanish):
                self.assertTrue(same(spanish, english))

    def test_different_medicines_dont_match(self):
        self.assertFalse(same("ibuprofen", "ibuprofen/famotidine"))
        self.assertFalse(same("amoxicillin", "amoxicillin + clavulanic acid"))
        self.assertFalse(same("omeprazole", "esomeprazole"))

    def test_either_medicine_in_an_or_name(self):
        self.assertTrue(same("Omeprazol o pantoprazol", "pantoprazole"))
        self.assertTrue(same("Omeprazol o pantoprazol", "omeprazole"))

    def test_spanish_e_before_i_is_and_but_vitamin_e_stays(self):
        self.assertEqual(name_keys("Vitamina E"), name_keys("vitamin E"))
        self.assertEqual(len(next(iter(name_keys("Losartán e hidroclorotiazida")))), 2)

    def test_parentheses_naming_the_whole_combination(self):
        self.assertTrue(same("Trimetoprim con Sulfametoxazol (cotrimoxazol)", "cotrimoxazole"))
        # On MedLookup's side that reading is off, so a combination never counts as one part.
        site = name_keys("hidrocodona/paracetamol (acetaminofén)", whole_aliases=False)
        self.assertFalse(site & name_keys("paracetamol"))
        self.assertTrue(site & name_keys("hydrocodone/acetaminophen"))

    def test_us_and_international_names(self):
        for a, b in [("acetaminophen", "paracetamol"), ("albuterol", "Salbutamol"),
                     ("rifampin", "Rifampicina"), ("aspirin", "Ácido acetilsalicílico"),
                     ("Bencilpenicilina", "benzylpenicillin"), ("epinephrine", "Adrenalina")]:
            with self.subTest(a=a):
                self.assertTrue(same(a, b))

    def test_halide_salts_ium_endings_and_biosimilars(self):
        self.assertTrue(same("Bromuro de ipratropio", "ipratropium bromide"))
        self.assertTrue(same("Aclidinium Bromide", "aclidinium"))
        self.assertTrue(same("adalimumab biosimilar", "Adalimumab"))
        # When the salt is the medicine, its words stay.
        self.assertTrue(name_keys("sodium chloride"))
        self.assertFalse(same("sodium chloride", "potassium chloride"))

    def test_empty_and_accents(self):
        self.assertEqual(name_keys(""), set())
        self.assertEqual(name_keys("   "), set())
        self.assertEqual(strip_accents("Acetaminofén ÁCIDO"), "acetaminofen acido")


if __name__ == "__main__":
    unittest.main()
