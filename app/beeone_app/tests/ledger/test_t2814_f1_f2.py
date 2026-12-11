# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2814: the lines of Ф1 «Баланс», Ф2 and Ф5 lose no balance of an account.

Source of truth: docs/бухоблік/звіт-ф1-баланс.md (lines, «Перевірка правильності», «Оформлення»),
docs/бухоблік/звіт-ф2-фінансові-результати.md (2255, 2270, 2165), docs/бухоблік/план-рахунків.md (643 active, 644 passive,
their subaccounts 6431…6443, T-2813), docs/бухоблік/рахунки-обліку.md (the advances on 361 / 631, T-2717).

The entries are Ledger Entry rows of a fictitious registrar (``put_entry``), the settlements register rows are written the same
way; every scenario is one organization on 31.03.2026, the opening column (31.12.2025) is empty.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.data.f1_lines_asset import F1_ASSET_LINES
from beeone_app.ledger.data.f1_lines_liability import F1_LIABILITY_LINES
from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
from beeone_app.ledger.data.f2_lines_section2_3 import F2_SMALL_LINES
from beeone_app.ledger.report.balance_sheet_f1 import checks
from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate
from beeone_app.ledger.report.balance_sheet_f1.rounding import THOUSAND_UAH, round_column
from beeone_app.tests.ledger.t2267_harness import posting_case_class, put_entry

PostingCase = posting_case_class()

F1_LINES = F1_ASSET_LINES + F1_LIABILITY_LINES
DAY = "2026-03-15"
END = "2026-03-31"
START = "2026-01-01"


def d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


class F1Case(PostingCase):
    def entry(self, dr, cr, amount, dr_subconto=(), cr_subconto=()):
        put_entry(self.payer, DAY, dr=dr, cr=cr, amount=amount, dr_subconto=dr_subconto, cr_subconto=cr_subconto)

    def settlement(self, register, counterparty, contract, settlement_type, direction, amount):
        """One movement of «Розрахунки з покупцями» / «Розрахунки з постачальниками» of a fictitious registrar."""
        from frappe.beeone.registers.record_set import RecordSet, register_write

        from beeone_app.tests.factories import make_tag

        row = {"organization": self.payer, "counterparty": counterparty, "contract": contract, "settlement_type": settlement_type,
            "direction": direction, "amount": amount, "amount_currency": amount, "posting_date": DAY}
        with register_write():
            RecordSet(register, "Ledger Operation", f"T2814-{make_tag(8)}").replace([row])

    def f1(self, on_date=END):
        return {code: d(value) for code, value in evaluate(F1_LINES, self.payer, on_date).items()}

    def party(self, counterparty, contract):
        return [("counterparty", counterparty), ("contract", contract)]

    def assertLines(self, values, expected):
        self.assertEqual({code: values[code] for code in expected}, {code: d(v) for code, v in expected.items()})

    def assertBalanced(self, values):
        self.assertEqual(values["1300"], values["1900"], "1300 ≠ 1900 to the kopeck")


class TestF1Lines(F1Case):
    def test_1630_takes_the_depositors_662(self):
        """Defect 1: the wages not collected (Дт 661 Кт 662) were in no line; 1630 = РСК(661) + РСК(662) + РСК(663)."""
        self.entry("661", "662", 500)
        values = self.f1()
        self.assertLines(values, {"1630": 500, "1155": 500})
        self.assertBalanced(values)

    def test_vat_subaccounts_by_the_side_of_their_balance(self):
        """Defect 2: 643 / 644 were collapsed as a group; each subaccount goes by the side of its balance: the VAT of an advance
        received Дт 6431 Кт 6432 gives 1190 and 1690, the VAT of an advance paid Дт 6442 Кт 6441 the same."""
        self.entry("6431", "6432", 120)
        self.entry("6442", "6441", 50)
        values = self.f1()
        self.assertLines(values, {"1190": 170, "1690": 170})
        self.assertBalanced(values)

    def test_vat_subaccount_on_the_other_side(self):
        """A debit balance of 6441 is an asset (1190), a credit balance of 6431 a liability (1690)."""
        self.entry("6441", "6431", 80)
        self.assertLines(self.f1(), {"1190": 80, "1690": 80})

    def test_1420_takes_the_signed_balance_of_44(self):
        """Defect 3: a debit balance of 441 and a credit balance of 442 were lost; 1420 = −(сальдо 44)."""
        self.entry("441", "401", 200)
        values = self.f1()
        self.assertLines(values, {"1420": -200, "1400": 200, "1495": 0})
        self.assertBalanced(values)
        self.entry("361", "442", 300, dr_subconto=self.party(self.customer, self.customer_contract))
        values = self.f1()
        self.assertLines(values, {"1420": 100, "1125": 300})
        self.assertBalanced(values)

    def test_customer_advance_not_offset_against_the_debt(self):
        """Defect 4: on 361 the debt 1 000 and the advance 400 of one contract are not offset: 1125 = 1 000, 1635 = 400."""
        party = self.party(self.customer, self.customer_contract)
        self.entry("361", "702", 1000, dr_subconto=party)
        self.entry("311", "361", 400, cr_subconto=party)
        register = "Customer Settlements"
        self.settlement(register, self.customer, self.customer_contract, "debt", "receipt", 1000)
        self.settlement(register, self.customer, self.customer_contract, "advance", "receipt", 400)
        values = self.f1()
        self.assertLines(values, {"1125": 1000, "1635": 400})
        self.assertBalanced(values)

    def test_offset_advance_is_not_shown(self):
        """The advance offset against the shipment (register: advance receipt and expense) leaves only the debt 600."""
        party = self.party(self.customer, self.customer_contract)
        self.entry("361", "702", 1000, dr_subconto=party)
        self.entry("311", "361", 400, cr_subconto=party)
        register = "Customer Settlements"
        self.settlement(register, self.customer, self.customer_contract, "advance", "receipt", 400)
        self.settlement(register, self.customer, self.customer_contract, "advance", "expense", 400)
        self.settlement(register, self.customer, self.customer_contract, "debt", "receipt", 1000)
        self.settlement(register, self.customer, self.customer_contract, "debt", "expense", 400)
        self.assertLines(self.f1(), {"1125": 600, "1635": 0})

    def test_supplier_advance_not_offset_against_the_debt(self):
        """On 631 the debt 800 and the advance paid 300 of one contract: 1615 = 800, 1130 = 300."""
        party = self.party(self.supplier, self.supplier_contract)
        self.entry("311", "401", 1000)
        self.entry("281", "631", 800, cr_subconto=party)
        self.entry("631", "311", 300, dr_subconto=party)
        self.settlement("Supplier Settlements", self.supplier, self.supplier_contract, "advance", "receipt", 300)
        values = self.f1()
        self.assertLines(values, {"1615": 800, "1130": 300})
        self.assertBalanced(values)

    def test_advance_on_681_is_not_counted_twice(self):
        """The advance kept on 681 (the account set by hand) is in 1635 once; 361 keeps the debt 1 000 in 1125."""
        party = self.party(self.customer, self.customer_contract)
        self.entry("361", "702", 1000, dr_subconto=party)
        self.entry("311", "681", 400, cr_subconto=party)
        self.settlement("Customer Settlements", self.customer, self.customer_contract, "advance", "receipt", 400)
        values = self.f1()
        self.assertLines(values, {"1125": 1000, "1635": 400})
        self.assertBalanced(values)

    def test_371_and_681_expanded_by_counterparties(self):
        """1130 РСД(371) and 1635 РСК(681) are expanded: a debit of 681 of one customer is not offset by the credit of another,
        the other sides go to 1155 / 1690."""
        from beeone_app.tests.factories.counterparties import make_counterparty

        other = make_counterparty(is_customer=1, is_supplier=1).name
        self.entry("311", "681", 400, cr_subconto=[("counterparty", self.customer)])
        self.entry("681", "311", 100, dr_subconto=[("counterparty", other)])
        self.entry("371", "311", 250, dr_subconto=[("counterparty", self.supplier)])
        self.entry("311", "371", 70, cr_subconto=[("counterparty", other)])
        values = self.f1()
        self.assertLines(values, {"1635": 400, "1130": 250})
        self.assertEqual(values["1155"], d(100))
        self.assertEqual(values["1690"], d(70))
        self.assertBalanced(values)

    def test_both_sides_of_67_46_375_and_internal_settlements(self):
        """Defect 5: a debit of 67, a credit of 46 and 375, the balances of 682 / 683 have their lines."""
        self.entry("311", "401", 1000)
        self.entry("671", "311", 90, dr_subconto=[("counterparty", self.customer)])
        self.entry("311", "46", 40, cr_subconto=[("counterparty", self.customer)])
        self.entry("311", "375", 30, cr_subconto=[("counterparty", self.customer)])
        self.entry("682", "683", 20, dr_subconto=self.party(self.customer, self.customer_contract))
        values = self.f1()
        self.assertLines(values, {"1155": 90, "1640": 40, "1690": 30, "1145": 20, "1645": 20})
        self.assertBalanced(values)

    def test_accounts_of_the_chart_since_t2813_have_their_lines(self):
        """42 → 1410, 48 → 1525, 61 → 1610, 652 → 1625, 286 → 1200 (not 1104), 285 reduces 1104."""
        self.entry("311", "421", 10)
        self.entry("311", "48", 20)
        self.entry("311", "611", 30)
        self.entry("311", "652", 40)
        self.entry("286", "401", 50)
        self.entry("282", "631", 100, cr_subconto=self.party(self.supplier, self.supplier_contract))
        self.entry("631", "285", 25, dr_subconto=self.party(self.supplier, self.supplier_contract))
        values = self.f1()
        self.assertLines(values, {"1410": 10, "1525": 20, "1610": 30, "1625": 40, "1200": 50, "1104": 75})
        self.assertBalanced(values)


class TestF1Balance(F1Case):
    """AC4 on a set of every kind of the defective balances: 1300 = 1900 to the kopeck, no account out of the balance,
    1420 at the end − at the start = 2350 − 2355 of Ф2."""

    def post_everything(self):
        customer = self.party(self.customer, self.customer_contract)
        supplier = self.party(self.supplier, self.supplier_contract)
        self.entry("311", "401", 100000)
        self.entry("361", "702", 12000.55, dr_subconto=customer)
        self.entry("311", "361", 3000.10, cr_subconto=customer)
        self.entry("702", "6432", 2000.09, cr_subconto=[("counterparty", self.customer)])
        self.entry("6431", "6432", 500, dr_subconto=[("counterparty", self.customer)], cr_subconto=[("counterparty", self.customer)])
        self.entry("281", "631", 9000, cr_subconto=supplier)
        self.entry("6442", "631", 1800, cr_subconto=supplier)
        self.entry("631", "311", 4000, dr_subconto=supplier)
        self.entry("902", "281", 7000)
        self.entry("92", "661", 6000)
        self.entry("661", "662", 700)
        self.entry("661", "311", 5000)
        self.entry("152", "401", 300)
        self.entry("104", "152", 300)
        self.entry("975", "104", 300)
        self.entry("206", "281", 0.01)
        self.entry("441", "401", 150.33)
        self.entry("671", "311", 99.99, dr_subconto=[("counterparty", self.supplier)])
        self.entry("311", "375", 12.34, cr_subconto=[("counterparty", self.customer)])
        register = "Customer Settlements"
        self.settlement(register, self.customer, self.customer_contract, "debt", "receipt", 12000.55)
        self.settlement(register, self.customer, self.customer_contract, "advance", "receipt", 3000.10)
        self.settlement("Supplier Settlements", self.supplier, self.supplier_contract, "advance", "receipt", 4000)

    def test_balance_to_the_kopeck_and_no_account_out_of_it(self):
        self.post_everything()
        values = self.f1()
        self.assertBalanced(values)
        self.assertNotEqual(values["1300"], d(0))
        self.assertLines(values, {"1125": 12000.55, "1635": 3000.10, "1130": 4000, "1615": 10800, "1630": 1000})
        filters = frappe._dict(organization=self.payer, report_date=END)
        self.assertEqual(checks._uncovered_accounts(filters), [])
        exact = {code: {"opening": d(0), "closing": v} for code, v in values.items()}
        self.assertEqual(checks._balance_check(checks._values(exact)[0], filters, checks.EXACT_TOLERANCE), [])

    def test_1420_agrees_with_f2_2350(self):
        from beeone_app.ledger.report.income_statement_f2.formulas import evaluate as evaluate_f2

        self.post_everything()
        f2 = evaluate_f2(F2_SECTION1_LINES, self.payer, START, END)
        values = self.f1()
        # 1420 also holds the debit of 441 written against the capital (−150,33): the result of the period is the rest
        self.assertEqual(values["1420"] + d("150.33"), d(f2["2350"]) - d(f2["2355"]))
        self.assertEqual(d(f2["2270"]), d(300))


class TestF2AndF5(F1Case):
    def test_2270_and_small_2165_take_975(self):
        from beeone_app.ledger.report.income_statement_f2.formulas import evaluate as evaluate_f2

        self.entry("975", "104", 300)
        self.entry("92", "661", 100)
        full = evaluate_f2(F2_SECTION1_LINES, self.payer, START, END)
        self.assertEqual(d(full["2270"]), d(300))
        self.assertEqual(d(full["2295"]), d(400))
        small_codes = {line[0] for line in F2_SMALL_LINES}
        lines = list(F2_SMALL_LINES) + [line for line in F2_SECTION1_LINES if line[0] not in small_codes]
        small = evaluate_f2(lines, self.payer, START, END)
        self.assertEqual(d(small["2165"]), d(400))
        self.assertEqual(d(small["2350"]), d(-400))

    def test_2255_is_in_brackets(self):
        brackets = {line[0]: line[4] for line in F2_SECTION1_LINES}
        self.assertTrue(brackets["2255"])
        self.assertIn("− [2255]", {line[0]: line[2] for line in F2_SECTION1_LINES}["2290"])

    def test_f5_stock_lines_take_206_and_209_and_equal_f1_1100(self):
        from beeone_app.tax_reporting.forms import notes

        self.entry("206", "631", 100000, cr_subconto=self.party(self.supplier, self.supplier_contract))
        self.entry("209", "631", 50000, cr_subconto=self.party(self.supplier, self.supplier_contract))
        self.entry("281", "631", 30000, cr_subconto=self.party(self.supplier, self.supplier_contract))
        self.entry("286", "104", 20000)
        rows = {row["line_code"]: row["value"] for row in notes.compute(self.payer, START, END)}
        self.assertEqual(rows["800"], 150)
        self.assertEqual(rows["910"], 30)
        self.assertEqual(rows["920"], 180)
        self.assertEqual(self.f1()["1100"], d(180000))


class TestFormsWithoutData(F1Case):
    def test_small_form_folds_1035_into_1030(self):
        from beeone_app.tax_reporting.xml_forms.fin_statement import fold

        folded = fold({"1030": [1, 2], "1035": [3, 4], "1090": [0, 0]}, "small")
        self.assertNotIn("1035", folded)
        self.assertEqual(folded["1030"], [Decimal(4), Decimal(6)])
        self.assertEqual(folded["1090"], [Decimal(0), Decimal(0)])

    def raw(self, **amounts):
        raw = {str(line[0]): Decimal(0) for line in F1_LINES}
        raw.update({code[1:]: Decimal(str(v)) for code, v in amounts.items()})
        return raw

    def test_rounding_plug_only_for_the_rounding(self):
        """1300 = 1900 exactly (2 800,00): the rounding difference 2 − 3 is moved to 1190 / 1690."""
        raw = self.raw(_1101=1400, _1100=1400, _1190=1400, _1400=2800, _1300=2800, _1900=2800)
        values = round_column(F1_LINES, raw, THOUSAND_UAH)
        self.assertEqual(values["1300"], values["1900"])

    def test_no_plug_when_the_exact_balance_differs(self):
        """1300 ≠ 1900 before the rounding (2 800 against 4 200): the form shows the difference, the check names it."""
        raw = self.raw(_1101=1400, _1100=1400, _1190=1400, _1400=4200, _1300=2800, _1900=4200)
        values = round_column(F1_LINES, raw, THOUSAND_UAH)
        self.assertEqual((values["1300"], values["1900"]), (Decimal(2), Decimal(4)))
        exact = {"1300": {"opening": Decimal(0), "closing": Decimal(2800)}, "1900": {"opening": Decimal(0), "closing": Decimal("2800.01")}}
        messages = checks._balance_check(checks._values(exact)[0], frappe._dict(report_date=END), checks.EXACT_TOLERANCE)
        self.assertEqual([(m["check"], m["level"], m["column"]) for m in messages], [("balance", "error", "closing")])
