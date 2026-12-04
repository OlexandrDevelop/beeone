# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The month closing on the data of 1С (docs/фінанси/закриття-місяця.md, docs/бухоблік/закриття-періоду.md).

- an unposted document of the month is a warning, as in 1С: the month closes;
- the ledger closing that the management closing passes is not outdated by that same management closing;
- the depreciation the closing creates is dated by the last day of the month;
- К0 does not count the documents with «Відображати в бухобліку» off as «без проводок»;
- a predefined management account without subconto gets the predefined ones (the accounts 60 / 70 of the 1С migration).
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.closing import MONTH, ensure_closing_data, make_june_sale, make_month_closing_doc


class TestClosingLike1C(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from beeone_app.ledger.closing.runner import ensure_sequence

        ensure_closing_data()
        ensure_sequence()
        frappe.db.commit()

    def test_a_draft_of_the_month_is_a_warning_and_the_month_closes(self):
        from beeone_app.tests.factories.sales import make_sales_shipment

        shipment = make_june_sale()
        draft = make_sales_shipment(
            organization=shipment.organization, warehouse=shipment.warehouse, posting_date="2026-06-16", submit=False
        )
        closing = make_month_closing_doc(shipment.organization)
        closing.submit()
        closing.reload()
        self.assertEqual(closing.closing_state, "closed", [(r.step, r.step_state, r.message) for r in closing.steps])
        remarks = {(i.severity, i.document, i.message) for i in closing.issues}
        self.assertIn(("warning", draft.name, "Документ не проведено"), remarks)

    def test_the_ledger_closing_is_not_outdated_by_its_month_closing(self):
        from beeone_app.ledger.closing.runner import STALE_MESSAGE

        organization = make_june_sale(ledger=True).organization
        closing = make_month_closing_doc(organization, transfer_to_ledger=1)
        closing.submit()
        closing.reload()
        ledger = frappe.get_doc("Ledger Period Closing", closing.ledger_closing)
        self.assertNotIn(STALE_MESSAGE, [row.message for row in ledger.steps])
        self.assertNotEqual(ledger.closing_state, "pending", {row.step: (row.state, row.message) for row in ledger.steps})

    def test_the_depreciation_of_the_closing_is_dated_by_the_end_of_the_month(self):
        from beeone_app.finance.month_closing import step_depreciation

        organization = make_june_sale().organization
        closing = make_month_closing_doc(organization)
        outcome = step_depreciation.run_depreciation(closing)
        self.assertEqual(outcome.state, "done", outcome.messages)
        values = frappe.db.get_value(
            "Depreciation", {"organization": organization, "period_month": MONTH}, ["posting_date", "posting_time"], as_dict=True
        )
        self.assertEqual(str(values.posting_date), "2026-06-30")
        self.assertEqual(str(values.posting_time), "23:59:00")

    def test_a_document_without_the_ledger_is_not_counted_as_without_entries(self):
        from beeone_app.ledger.closing.step_k0 import documents_without_entries
        from beeone_app.tests.factories.sales import make_sales_shipment

        shipment = make_june_sale(ledger=True)
        before = documents_without_entries(shipment.organization, MONTH, "2026-06-30")
        # the same item: the stock of June has 9 more pieces
        source = shipment.get("inventory")[0]
        row = {key: source.get(key) for key in (
            "item", "stock_owner", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount", "vat_rate",
            "vat_amount", "total",
        )}
        make_sales_shipment(
            rows=[row], organization=shipment.organization, warehouse=shipment.warehouse, posting_date="2026-06-17",
            reflect_in_ledger=0, submit=True,
        )
        self.assertEqual(documents_without_entries(shipment.organization, MONTH, "2026-06-30"), before)

    def test_an_account_without_subconto_gets_the_predefined_ones(self):
        from beeone_app.finance.data.management_accounts import fill_missing_subconto

        account = frappe.get_doc(
            {"doctype": "Management Account", "code": "T70", "title": "Витрати (1С)", "account_type": "result"}
        ).insert(ignore_permissions=True)
        self.assertTrue(fill_missing_subconto(account.name, ["Income Expense Item", "Business Line"]))
        kinds = frappe.get_all(
            "Management Account Subconto", {"parent": account.name}, pluck="reference_doctype", order_by="idx asc"
        )
        self.assertEqual(kinds, ["Income Expense Item", "Business Line"])
        # an account that has subconto is left as it is
        self.assertFalse(fill_missing_subconto(account.name, ["Business Unit"]))
