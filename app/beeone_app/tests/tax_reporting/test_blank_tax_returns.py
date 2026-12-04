"""The tax returns on their approved blanks (tax_reporting/blanks/forms): the profit tax declaration with the appendix
РІ, the single tax declarations of a legal entity and of an individual entrepreneur, the excise tax declaration — every
line of the report in the cell of its line of the official form."""

import frappe

from beeone_app.tax_reporting.blanks import values
from beeone_app.tax_reporting.blanks.forms import _common, ep_fop, ep_llc, excise_return, profit_return
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization


def doc(kind, rows, periodicity="quarter", year=2026, number=3, **extra):
    values_ = dict(
        doctype="Regulated Report", report_kind=kind, periodicity=periodicity, year=year, period_number=number,
        period_from="2026-07-01", period_to="2026-09-30", report_type="original", posting_date="2026-10-20",
        rows=[frappe._dict(section=s, row_code=code, value=value, row_title=code, text_value="", formula="")
              for s, code, value in rows])
    return frappe._dict({**values_, **extra})


PROFIT = [("declaration", f"{i:02d}", v) for i, v in enumerate(
    [33926000, 120000, 5000, 34051000, 30100000, 2500000, 50000, 32650000, 1401000, 20000, 150000, 1271000, 228780, 0,
     228780, 150000, 78780, 300000], 1)] + [("adjustments", "loss_used", 100000)]


class TestBlankTaxReturns(HiveFirmTestCase):
    def test_profit_declaration_lines(self):
        v = profit_return.form_values(doc("profit_return", PROFIT))
        self.assertEqual(v["R001G3"], "34 051 000,00")  # 01 income
        self.assertEqual(v["R002G3"], "1 401 000,00")  # 02 financial result
        self.assertEqual(v["R003G3"], "(130 000,00)")  # 03 РІ differences, a negative in brackets
        self.assertEqual(v["R004G3"], "1 271 000,00")  # 04 object
        self.assertEqual((v["R006G1"], v["R006G3"]), ("18", "228 780,00"))  # 06 tax at the rate
        self.assertEqual((v["R017G3"], v["R018G3"], v["R019G3"]), ("228 780,00", "150 000,00", "78 780,00"))
        self.assertEqual(v["R016G3"], "")  # zero — empty, as the form leaves it

    def test_profit_appendix_ri(self):
        ri = profit_return.ri_values(doc("profit_return", PROFIT))
        self.assertEqual((ri["R001G3"], ri["R002G3"], ri["R003G3"], ri["R0324G3"]),
                         ("20 000,00", "150 000,00", "(130 000,00)", "100 000,00"))
        no_differences = [r for r in PROFIT if r[1] not in ("10", "11", "loss_used")]
        self.assertIsNone(profit_return.ri_values(doc("profit_return", no_differences)))

    def test_single_tax_legal_entity_cumulative(self):
        rows = [("declaration", str(i), v) for i, v in enumerate([1, 2500000, 1600000, 900000, 3, 27000, 20000, 7000, 3, 0], 1)]
        v = ep_llc.form_values(doc("ep_llc", rows))
        # the 3 % column (a VAT payer); the lines from the beginning of the year
        self.assertEqual((v["R001G3"], v["R005G3"], v["R006G3"], v["R008G3"]),
                         ("2 500 000,00", "2 500 000,00", "75 000,00", "75 000,00"))
        self.assertEqual((v["R009G3"], v["R010G3"], v["R012G3"]), ("48 000,00", "27 000,00", "27 000,00"))
        five = [("declaration", "5", 5)] + [r for r in rows if r[1] != "5"]
        self.assertIn("R001G4", ep_llc.form_values(doc("ep_llc", five)))

    def test_single_tax_entrepreneur_third_group(self):
        rows = [("ep_group_3_5pct", str(i), v) for i, v in enumerate(
            [3, 9, 2, 1200000, 800000, 400000, 5, 20000, 0, 0, 0, 15000, 1200000, 0, 20000], 1)]
        v = ep_fop.form_values(doc("ep_fop", rows))
        self.assertEqual((v["R006G3"], v["R008G3"], v["R011G3"], v["R012G3"]),
                         ("1 200 000,00", "1 200 000,00", "60 000,00", "60 000,00"))
        self.assertEqual((v["R013G3"], v["R014G3"], v["HNACTL"]), ("40 000,00", "20 000,00", "2"))

    def test_single_tax_entrepreneur_second_group_advances(self):
        rows = [("ep_group_2", str(i), v) for i, v in enumerate(
            [2, 9, 0, 900000, 0, 0, 0, 0, 0, 1600, 14400, 14400, 0, 0, 0], 1)]
        v = ep_fop.form_values(doc("ep_fop", rows))
        self.assertEqual((v["R003G3"], v["R03G1"], v["R03G3"]), ("900 000,00", "1 600,00", "1 600,00"))
        self.assertNotIn("R03G4", v)

    def test_period_and_type_marks(self):
        self.assertEqual(_common.period_mark(doc("ep_llc", [], "quarter", number=1)), "H1KV")
        self.assertEqual(_common.period_mark(doc("ep_llc", [], "quarter", number=2)), "HHY")
        self.assertEqual(_common.period_mark(doc("profit_return", [], "year", number=1)), "HY")
        self.assertEqual(_common.type_mark(doc("ep_llc", [], report_type="correcting")), "HZU")

    def test_printed_on_the_blanks(self):
        org = make_organization(legal_address="Україна, 03062, місто Київ").name
        profit = doc("profit_return", PROFIT, "year", 2025, 1, organization=org, period_from="2025-01-01",
                     period_to="2025-12-31")
        html = values.printable(profit)
        self.assertEqual(html.count('class="hf-blank-page"'), 2)  # the declaration and the appendix РІ
        for text in ("34 051 000,00", "(130 000,00)", "78 780,00", "Додаток РІ"):
            self.assertIn(text, html)
        excise = doc("excise_return", [("declaration", "Д1", 4500)], "month", 2026, 10, organization=org)
        html = values.printable(excise)
        self.assertIn("4 500,00", html)
        # the appendix 6 of the 1С sheet below the declaration is not printed
        self.assertNotIn("Лікеро-горілчана продукція", html)

    def test_excise_lines_are_the_codes_of_the_form(self):
        from beeone_app.tax_reporting.forms import excise_return as generator

        codes = [code for code, _title in generator.LINES]
        self.assertEqual(codes, list(excise_return.CELLS))
