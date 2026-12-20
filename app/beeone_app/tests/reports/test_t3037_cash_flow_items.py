"""Ф3: the profit tax paid is 3116, the flows with a cash flow item are classified by the item (T-3037)."""

from beeone_app.tax_reporting.forms import cash_flow
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.money import make_cash_flow_item

M = 1_000_000  # 1000 thousands


class TestCashFlowT3037(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_ledger_entry("311", "401", 100 * M, self.org, "2026-01-05")  # the capital: not in the lines checked

    def flows(self):
        return cash_flow.compute(self.org, "2026-01-01", "2026-12-31")

    def test_profit_tax_paid_is_3116(self):
        make_ledger_entry("6413", "311", 3 * M, self.org, "2026-03-10",
                          subconto_dr_kind_1="tax_kind", subconto_dr_1="income_tax")
        make_ledger_entry("6412", "311", 2 * M, self.org, "2026-03-11",
                          subconto_dr_kind_1="tax_kind", subconto_dr_1="vat")
        make_ledger_entry("6415", "311", 1 * M, self.org, "2026-03-12")
        v = self.flows()
        self.assertEqual((v["3115"], v["3116"], v["3117"], v["3118"]), (6000, 3000, 2000, 1000))

    def test_profit_tax_paid_without_the_kind_is_3116_by_6413(self):
        make_ledger_entry("6413", "311", 3 * M, self.org, "2026-03-10")
        v = self.flows()
        self.assertEqual((v["3115"], v["3116"], v.get("3118", 0)), (3000, 3000, 0))

    def test_customer_advance_by_the_item(self):
        item = make_cash_flow_item(direction="receipt", form3_receipt_line="3020")
        make_ledger_entry("311", "361", 5 * M, self.org, "2026-03-10", subconto_dr_kind_2="cash_flow_item", subconto_dr_2=item.name)
        make_ledger_entry("311", "361", 7 * M, self.org, "2026-03-11")  # the debt: by the account
        v = self.flows()
        self.assertEqual((v["3020"], v["3000"]), (5000, 7000))

    def test_supplier_refund_and_asset_payment_and_loans_by_the_item(self):
        refund = make_cash_flow_item(direction="receipt", form3_receipt_line="3025")
        asset = make_cash_flow_item(direction="payment", form3_payment_line="3260")
        loan_in = make_cash_flow_item(direction="receipt", cash_flow_activity="financing", form3_receipt_line="3305")
        loan_out = make_cash_flow_item(direction="payment", cash_flow_activity="financing", form3_payment_line="3345")
        customer_refund = make_cash_flow_item(direction="payment", form3_payment_line="3140")
        make_ledger_entry("311", "631", 2 * M, self.org, "2026-03-10", subconto_dr_kind_2="cash_flow_item", subconto_dr_2=refund.name)
        make_ledger_entry("631", "311", 4 * M, self.org, "2026-03-11", subconto_cr_kind_2="cash_flow_item", subconto_cr_2=asset.name)
        make_ledger_entry("311", "685", 9 * M, self.org, "2026-03-12", subconto_dr_kind_2="cash_flow_item", subconto_dr_2=loan_in.name)
        make_ledger_entry("6851", "311", 6 * M, self.org, "2026-03-13", subconto_cr_kind_2="cash_flow_item", subconto_cr_2=loan_out.name)
        make_ledger_entry("681", "311", 1 * M, self.org, "2026-03-14", subconto_cr_kind_2="cash_flow_item", subconto_cr_2=customer_refund.name)
        v = self.flows()
        self.assertEqual((v["3025"], v["3260"], v["3305"], v["3345"], v["3140"]), (2000, 4000, 9000, 6000, 1000))
        self.assertEqual((v.get("3095", 0), v.get("3100", 0), v.get("3190", 0)), (0, 0, 0))
        self.assertEqual((v["3295"], v["3395"]), (-4000, 3000))

    def test_without_the_item_or_its_line_by_the_account(self):
        no_line = make_cash_flow_item(direction="receipt")
        make_ledger_entry("311", "631", 2 * M, self.org, "2026-03-10")
        make_ledger_entry("311", "681", 3 * M, self.org, "2026-03-11", subconto_dr_kind_2="cash_flow_item", subconto_dr_2=no_line.name)
        make_ledger_entry("631", "311", 4 * M, self.org, "2026-03-12")
        v = self.flows()
        self.assertEqual((v["3095"], v["3020"], v["3100"]), (2000, 3000, 4000))

    def test_the_line_of_the_other_direction_is_not_used(self):
        item = make_cash_flow_item(form3_payment_line="3260")
        make_ledger_entry("311", "631", 2 * M, self.org, "2026-03-10", subconto_dr_kind_2="cash_flow_item", subconto_dr_2=item.name)
        self.assertEqual(self.flows()["3095"], 2000)

    def test_predefined_items_have_the_lines(self):
        from beeone_app.money.data.cash_flow_items import FORM3_LINES, get_predefined
        import frappe

        self.assertEqual(
            tuple(frappe.db.get_value("Cash Flow Item", get_predefined("loans"), ["form3_receipt_line", "form3_payment_line"])),
            FORM3_LINES["loans"])
