import unittest

from medlookup_monitor import lists_import as li

IGSS_TEXT = """
                                                                             Listado Básico de Medicamentos- Marzo 2026
Nivel     Código               Nombre Genérico (DCI)                        Forma, concentración y presentación                                                Vía de               Unidades de                        Comentarios
                                                                                                                                                         administración               despacho
1.2 Anestésicos locales
  III        892        Bupivacaína clorhidrato sin                         Solución Inyectable 0.5%, ampolla 10- 20ml                           Infiltración                   SCM
                        preservante
  III        879       Lidocaína  clorhidrato                               Aerosol 10%, envase aspersor 50- 100 ml                                 Local                       SCM
2.1 Analgésicos no opiaceos
   I         931       Paracetamol (acetaminofén)                            Tableta 500 mg                                                                             PO                       10- 30              Fisiatría hasta 60
   I         933       Paracetamol (acetaminofén)                            Supositorio 300 mg                                                                    Rectal                         3      Exclusivo dolor post- operatorio niños


                         Elvitegravir/ Cobicistat/
  II       100153        Emtricitabina/ Tenofovir                                Tableta o Cápsula, 150 mg/ 150 mg/ 200 mg/ 10 mg                   PO                       30- 90
                         alafenamida fumarato

11 Productos sanguíneos y sustitutos del plasma
  III        661       Factor antihemofílico (Factor VIII)                   Solución inyectable o Polvo para uso parenteral 500                                 IV                         SCM
                       Factor Antihemofílico
  II       10553       Recombinante                                          Polvo para uso parenteral 250 UI vial                                           IV                         SCM
20.2 Medicamentos en obstetricia
  III       1009       Dinoprostona                                          Ovulo Vaginal 10 mg                                                          Tópico vaginal             SCM
                       (Prostaglandinas E-2)
  III       2019       Misoprostol                                           Tableta 200 mcg                                                                PO                        SCM
17.2 Vacunas
  III       1612       Vacuna Triple (DPT)                                   Solución, suspensión, líquido inyectable                                         IM                         ---
27.1 Nutrición oral o enteral
  II        403        Leche a base de soya sin lactosa                      Polvo. Bote 400 g - 460 g                                                       Oral o Enteral              5
"""

CNIS_TEXT = """
                                                      Categoría I. Medicamentos
Grupo Nº 1: Analgesia
IBUPROFENO
      Clave                     Descripción                             Indicaciones                      Vía de administración y Dosis
                     TABLETA O CÁPSULA                      Dolor.                               Oral.
                     Cada tableta contiene: Ibuprofeno 400 mg.
010.000.5940.00      Envase con 20 tabletas.
KETOROLACO

            Clave
                                         SOLUCION INYECTABLE                                                   Dolor de leve a moderada
010.000.3422.00                          Envase con 3 frascos ámpula
TRAMADOL-PARACETAMOL
      Clave       Descripción
                     TABLETA
Grupo Nº 3: Cardiología
ROCURONIO, BROMURO DE
      Clave       Descripción
                     SOLUCIÓN INYECTABLE
LOSARTÁN E HIDROCLOROTIAZIDA
      Clave       Descripción
AMOXICILINA (Acceso)
      Clave       Descripción
                     CÁPSULA
Grupo Nº 22: Vacunas, Toxoides, Inmunoglobulinas, Antitoxinas
VACUNA ANTIPOLIOMIELÍTICA BIVALENTE ORAL
      Clave       Descripción
                     SUSPENSIÓN
IBUPROFENO
      Clave       Descripción
                     SOLUCIÓN INYECTABLE
                                          Categoría II. Material de Curación
GASA
      Clave       Descripción
"""


def by_name(entries):
    return {e.name: e for e in entries}


class Igss(unittest.TestCase):
    def setUp(self):
        self.entries = by_name(li.parse_igss(IGSS_TEXT))

    def test_wrapped_names_join_the_right_row(self):
        self.assertIn("Bupivacaína clorhidrato sin preservante", self.entries)
        self.assertIn("Elvitegravir/ Cobicistat/ Emtricitabina/ Tenofovir alafenamida fumarato", self.entries)
        # A finished name above keeps its row; the fragment goes to the row below.
        self.assertIn("Factor antihemofílico (Factor VIII)", self.entries)
        self.assertIn("Factor Antihemofílico Recombinante", self.entries)

    def test_parenthesis_continues_the_name_above(self):
        self.assertIn("Dinoprostona (Prostaglandinas E-2)", self.entries)
        self.assertIn("Misoprostol", self.entries)

    def test_double_space_inside_a_name(self):
        self.assertIn("Lidocaína clorhidrato", self.entries)

    def test_everyday_from_route_and_section(self):
        self.assertTrue(self.entries["Paracetamol (acetaminofén)"].outpatient)
        self.assertEqual(self.entries["Paracetamol (acetaminofén)"].forms, {"Tableta", "Supositorio"})
        self.assertFalse(self.entries["Bupivacaína clorhidrato sin preservante"].outpatient)
        self.assertFalse(self.entries["Vacuna Triple (DPT)"].outpatient)

    def test_nutrition_formulas_are_left_out(self):
        self.assertNotIn("Leche a base de soya sin lactosa", self.entries)

    def test_needs_the_table_header(self):
        self.assertEqual(li.parse_igss("  I   931   Paracetamol    Tableta    PO"), [])


class Cnis(unittest.TestCase):
    def setUp(self):
        self.entries = by_name(li.parse_cnis(CNIS_TEXT))

    def test_names_combinations_and_inverted_names(self):
        self.assertEqual(set(self.entries), {
            "Ibuprofeno", "Ketorolaco", "Tramadol / paracetamol", "Bromuro de rocuronio",
            "Losartán e hidroclorotiazida", "Amoxicilina", "Vacuna antipoliomielítica bivalente oral"})

    def test_same_medicine_twice_is_merged(self):
        ibu = self.entries["Ibuprofeno"]
        self.assertEqual(ibu.forms, {"Tableta o cápsula", "Solución inyectable"})
        self.assertTrue(ibu.outpatient)
        self.assertEqual(ibu.group, "Analgesia | Vacunas, Toxoides, Inmunoglobulinas, Antitoxinas")

    def test_everyday(self):
        self.assertFalse(self.entries["Ketorolaco"].outpatient)        # injection only (no accent)
        self.assertFalse(self.entries["Bromuro de rocuronio"].outpatient)
        self.assertTrue(self.entries["Losartán e hidroclorotiazida"].outpatient)   # no form found
        self.assertFalse(self.entries["Vacuna antipoliomielítica bivalente oral"].outpatient)

    def test_stops_before_category_two(self):
        self.assertNotIn("Gasa", self.entries)

    def test_wrong_file(self):
        with self.assertRaises(ValueError):
            li.parse_cnis("Some other PDF")


class Who(unittest.TestCase):
    HEADER = ("Medicine name", "EML section", "Formulations", "Indication", "ATC codes", "Combined with", "Status")

    def test_current_medicines_only_and_merged(self):
        rows = [self.HEADER,
                ("ibuprofen", "Non-opioids > NSAIMs", "Oral > Solid > tablet: 200 mg", "Pain", "", None, "Added"),
                ("ibuprofen", "Medicines for acute migraine attacks", "Oral > Liquid: 100 mg", "", "", None, "Added"),
                ("thioacetazone", "Antituberculosis", "Oral > Solid", "", "", None, "Removed"),
                ("BCG vaccine", "Immunologicals > Vaccines", "All vaccines should comply.", "", "", None, "Added"),
                ("propofol", "Anaesthetics", "Parenteral > General injections > IV: 10 mg/mL", "", "", None, "Added")]
        entries = by_name(li.parse_who(rows))
        self.assertEqual(set(entries), {"Ibuprofen", "BCG vaccine", "Propofol"})
        self.assertTrue(entries["Ibuprofen"].outpatient)
        self.assertEqual(entries["Ibuprofen"].group, "Non-opioids | Medicines for acute migraine attacks")
        self.assertFalse(entries["BCG vaccine"].outpatient)
        self.assertFalse(entries["Propofol"].outpatient)

    def test_wrong_file(self):
        with self.assertRaises(ValueError):
            li.parse_who([("Name", "Price")])


if __name__ == "__main__":
    unittest.main()
