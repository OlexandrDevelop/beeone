# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2833: the lines of Ф1-м / Ф1-мс / Ф2-м / Ф2-мс by НП(С)БО 25 (the XSD of ДПС are the reference), the names and formulas of the
lines of Ф1, Ф3 line 3006 and the classification of the interest received by the accounting policy."""

import re

from beeone_app.ledger.data import f1_small_forms as small
from beeone_app.ledger.data.f1_lines_asset import F1_ASSET_LINES
from beeone_app.ledger.data.f1_lines_liability import F1_LIABILITY_LINES
from beeone_app.ledger.data.f2_lines_section2_3 import F2_M_LINES, F2_SMALL_LINES
from beeone_app.tax_reporting.forms import cash_flow
from beeone_app.tax_reporting.xml_forms import fin_statement
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.money import make_cash_flow_item

F1_LINES = F1_ASSET_LINES + F1_LIABILITY_LINES
XSD = {"small": "J0901107.xsd", "micro": "J0901205.xsd"}
# the lines with no account in the chart of BeeOne: insurance, lotteries, pension funds, a separate investment property
ZERO_LINES = {"1016", "1060", "1065", "1115", "1180", "1181", "1182", "1183", "1184", "1435", "1520", "1530", "1535", "1540",
              "1545", "1650", "1670", "1700", "1800"}


def _xsd_lines(xsd, prefix):
    return {c for c in (m[1:5] for m in fin_statement.body_names(xsd) if re.fullmatch(r"R\d{4}G3", m)) if c.startswith(prefix)}


class TestSmallFormLines(BeeOneTestCase):
    def test_f1_lines_are_those_of_the_xsd_of_the_form(self):
        for form, xsd in XSD.items():
            self.assertEqual(set(small.SMALL_FORM_LINES[form]), _xsd_lines(xsd, "1"), form)

    def test_every_line_of_the_full_balance_is_on_the_form_folded_or_informational(self):
        for form in XSD:
            lines = set(small.SMALL_FORM_LINES[form])
            for code, *_rest in F1_LINES:
                # section II of the liabilities (1500–1545) is only the total 1595 on the forms: the total is not folded
                if code in lines or code in small.INFORMATIONAL or code == "1800" or "1500" <= code <= "1545":
                    continue
                self.assertIn(code, small.FOLDS[form], f"{form}: {code} is neither on the form nor folded")
            for code, target in small.FOLDS[form].items():
                self.assertNotIn(code, lines, f"{form}: {code} is on the form and folded")
                self.assertIn(target, lines, f"{form}: {code} folded into {target} that is not on the form")
            for code, total in small.FOLDED_TOTALS.get(form, {}).items():
                self.assertIn(total, lines)

    def test_fold_keeps_the_totals(self):
        values = {"1015": {"closing": 5}, "1090": {"closing": 1}, "1200": {"closing": 7}, "1195": {"closing": 3}}
        folded = small.fold_columns(values, "micro")
        self.assertEqual((folded["1090"]["closing"], folded["1195"]["closing"]), (6, 10))
        self.assertNotIn("1015", folded)

    def test_f2_lines_are_those_of_the_xsd_of_the_form(self):
        self.assertEqual([c for c, *_ in F2_M_LINES], sorted(_xsd_lines(XSD["small"], "2"), key=lambda c: [
            "2000", "2120", "2240", "2280", "2050", "2180", "2270", "2285", "2290", "2300", "2350"].index(c)))
        self.assertEqual({c for c, *_ in F2_SMALL_LINES}, _xsd_lines(XSD["micro"], "2"))


class TestF1Catalog(BeeOneTestCase):
    def test_lines_have_own_names(self):
        by_code = {line[0]: line[1] for line in F1_LINES}
        for codes in (("1015", "1020", "1030", "1035", "1040", "1045", "1050", "1060", "1065", "1090"),
                      ("1110", "1115", "1120"), ("1180", "1181", "1182", "1183", "1184"), ("1430", "1435"),
                      ("1500", "1505"), ("1520", "1525", "1530", "1535", "1540", "1545"), ("1640", "1645", "1650")):
            self.assertEqual(len({by_code[c] for c in codes}), len(codes), codes)
        self.assertEqual(by_code["1015"], "Інвестиційна нерухомість")
        self.assertEqual(by_code["1545"], "Резерв на виплату джек-поту")

    def test_informational_lines_are_in_the_catalog_and_not_in_the_totals(self):
        by_code = {line[0]: line for line in F1_LINES}
        for code in ("1016", "1017", "1021", "1022"):
            self.assertIn(code, by_code)
            self.assertNotIn(f"[{code}]", by_code["1095"][2])

    def test_no_zero_formula_where_the_chart_has_an_account(self):
        zero = {line[0] for line in F1_LINES if line[2].strip() == "0"}
        self.assertEqual(zero, ZERO_LINES)


class TestCashFlowT2833(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_ledger_entry("311", "401", 10000, self.org, "2026-01-05")

    def test_vat_refund_is_in_3005_and_3006(self):
        make_ledger_entry("311", "6412", 5000, self.org, "2026-03-10")
        make_ledger_entry("311", "6411", 2000, self.org, "2026-03-11")
        v = cash_flow.compute(self.org, "2026-01-01", "2026-12-31")
        self.assertEqual((v["3005"], v["3006"]), (7, 5))
        self.assertIn("3006", {code for _s, code, _t in cash_flow.LINES})

    def test_interest_follows_the_activity_of_the_cash_flow_item(self):
        operating = make_cash_flow_item(cash_flow_activity="operating", direction="receipt")
        investing = make_cash_flow_item(cash_flow_activity="investing", direction="receipt")
        make_ledger_entry("311", "732", 3000, self.org, "2026-03-10",
                          subconto_dr_kind_2="cash_flow_item", subconto_dr_2=operating.name)
        make_ledger_entry("311", "732", 2000, self.org, "2026-03-11",
                          subconto_dr_kind_2="cash_flow_item", subconto_dr_2=investing.name)
        make_ledger_entry("311", "732", 1000, self.org, "2026-03-12")
        v = cash_flow.compute(self.org, "2026-01-01", "2026-12-31")
        self.assertEqual((v["3035"], v["3215"]), (3, 3))
        self.assertEqual(v["3195"], 3)
        self.assertEqual(v["3295"], 3)
