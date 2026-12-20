# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2260: movements of Sales Invoice for Payment, Supplier Invoice for Payment and Consignor Report.

Source of truth: docs/продажі/рахунок-на-оплату.md, docs/закупівлі/рахунок-постачальника.md,
docs/закупівлі/звіт-комітенту.md (sections «Рухи по регістрах», «Скасування проведення і повторне проведення»).
An expense is stored with the minus sign (docs/05-платформа.md «Знак видатку»). The registers of each document are
declared through beeone_app/core/registration.py (`DOCUMENTS`).
"""

import frappe

from beeone_app.tests.base import BeeOneTestCase

SALES_INVOICE = "Sales Invoice for Payment"
SUPPLIER_INVOICE = "Supplier Invoice for Payment"
REPORT = "Consignor Report"


def _rows(doc, register):
    return frappe.get_all(
        register,
        filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["*"],
        order_by="line_no asc, creation asc",
        limit=0,
    )


def _prepare():
    """Accounting currency UAH, several currencies allowed, the registers and the document declarations in place."""
    from beeone_app.core import registration
    from beeone_app.company.settings import clear_settings_cache
    from beeone_app.tests.factories.company import make_currency

    # straight into the single record: the settings form validation (default organization, order state) is not the subject
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
    from beeone_app.tests.factories.money import make_cash_flow_item

    if not frappe.db.exists("Income Expense Item", {"predefined_id": "commission_income"}):
        make_income_expense_item(item_kind="income", expense_class=None, expense_element=None, predefined_id="commission_income")

    item = make_cash_flow_item(title=f"Оплата постачальникам {frappe.generate_hash(length=6)}", direction="payment").name
    frappe.db.set_single_value(
        "BeeOne Settings",
        {
            "accounting_currency": make_currency("UAH").name,
            "use_multi_currency": 1,
            "use_commission_in": 1,
            "cash_flow_item_supplier_payments": item,
            "default_business_line": make_business_line().name,
        },
    )
    clear_settings_cache()
    registration.ensure_all()


class TestRegistration(BeeOneTestCase):
    def test_registration_declares_documents(self):
        from frappe.beeone.registers import meta

        from beeone_app.core import registration

        for name in (
            "beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_movements.ensure_movement_registers",
            "beeone_app.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment_movements.ensure_movement_registers",
            "beeone_app.purchases.doctype.consignor_report.consignor_report_movements.ensure_movement_registers",
        ):
            self.assertIn(name, registration.DOCUMENTS)
            frappe.get_attr(name)()
        meta.clear_cache()
        # T-2779: the payment schedule of the invoice goes to «Payment Calendar» (docs/продажі/рахунок-на-оплату.md)
        self.assertEqual(meta.movement_registers(SALES_INVOICE), ["Invoices for Payment Register", "Payment Calendar"])
        self.assertEqual(meta.movement_registers(SUPPLIER_INVOICE), ["Payment Calendar"])
        self.assertEqual(
            sorted(meta.movement_registers(REPORT)),
            # + Ledger Entry: «Бухгалтерський» of docs/закупівлі/звіт-комітенту.md
            # + Management Entry: УП-ЗКТ-1 (T-2839), docs/фінанси/регістр-управлінський.md
            sorted(
                [
                    "Consignment Stock",
                    "Purchases Register",
                    "Supplier Settlements",
                    "Income Expense",
                    "Ledger Entry",
                    "Management Entry",
                ]
            ),
        )


class TestSalesInvoiceMovements(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        _prepare()

    def test_receipt_in_invoices_register_and_unpost(self):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        doc = make_invoice_for_payment()
        doc.submit()
        rows = _rows(doc, "Invoices for Payment Register")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].direction, "receipt")
        self.assertEqual(float(rows[0].amount), 100.0)
        self.assertEqual(rows[0].invoice, doc.name)
        doc.cancel()
        self.assertEqual(_rows(doc, "Invoices for Payment Register"), [])


class TestSupplierInvoiceMovements(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        _prepare()

    def test_payment_calendar_row(self):
        from beeone_app.tests.factories.purchases import make_supplier_invoice_for_payment

        doc = make_supplier_invoice_for_payment()
        doc.submit()
        rows = _rows(doc, "Payment Calendar")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.direction, "payment")
        self.assertEqual(row.movement, "receipt")
        self.assertEqual(str(row.payment_date), "2026-06-30")
        self.assertEqual(float(row.amount_currency), float(doc.document_amount))
        self.assertEqual(float(row.amount), float(doc.document_amount))
        self.assertEqual(row.planning_document_type, SUPPLIER_INVOICE)
        self.assertEqual(row.planning_document, doc.name)
        self.assertEqual(row.contract, doc.contract)
        self.assertTrue(row.cash_flow_item)

    def test_amount_in_accounting_currency(self):
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.tests.factories.purchases import make_supplier_invoice_for_payment

        usd = make_currency("USD").name
        doc = make_supplier_invoice_for_payment(currency=usd, exchange_rate=40, exchange_multiplicity=1)
        doc.submit()
        row = _rows(doc, "Payment Calendar")[0]
        self.assertEqual(float(row.amount_currency), float(doc.document_amount))
        self.assertEqual(float(row.amount), round(float(doc.document_amount) * 40, 2))

    def test_supplier_order_is_planning_document(self):
        from beeone_app.tests.factories.purchases import make_supplier_invoice_for_payment

        doc = make_supplier_invoice_for_payment()
        order = frappe.db.get_value("Supplier Order", {}, "name")
        if not order:
            from beeone_app.tests.factories.purchases import make_supplier_order

            order = make_supplier_order().name
        doc.supplier_order = order
        doc.save()
        doc.submit()
        row = _rows(doc, "Payment Calendar")[0]
        self.assertEqual((row.planning_document_type, row.planning_document), ("Supplier Order", order))

    def test_unpost_deletes_and_posted_edit_rewrites(self):
        from beeone_app.tests.factories.purchases import make_supplier_invoice_for_payment

        doc = make_supplier_invoice_for_payment()
        doc.submit()
        doc.due_date = "2026-07-10"
        doc.save()
        rows = _rows(doc, "Payment Calendar")
        self.assertEqual([str(r.payment_date) for r in rows], ["2026-07-10"])
        doc.cancel()
        self.assertEqual(_rows(doc, "Payment Calendar"), [])


class TestConsignorReportMovements(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        _prepare()

    def _report(self, accepted_amount=50, **values):
        """A report of one row (qty 2, price 10, VAT of the item, commission 10 %) with the sold balance seeded."""
        from beeone_app.tests.factories.inventory import put_record
        from beeone_app.tests.factories.purchases import make_consignor_report

        doc = make_consignor_report(**values)
        row = doc.inventory[0]
        put_record(
            "Consignment Stock",
            "receipt",
            organization=doc.organization,
            kind="accepted",
            state="sold",
            counterparty=doc.counterparty,
            contract=doc.contract,
            item=row.item,
            qty=row.qty,
            amount=accepted_amount,
        )
        return doc

    def test_totals_recounted(self):
        doc = self._report()
        row = doc.inventory[0]
        self.assertEqual(float(doc.commission_amount), float(row.row_commission_amount))
        self.assertEqual(float(doc.payable_amount), round(float(row.total) - float(row.row_commission_amount), 2))

    def test_consignment_expense_accepted_sold(self):
        doc = self._report(accepted_amount=50)
        doc.submit()
        rows = _rows(doc, "Consignment Stock")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].kind, rows[0].state, rows[0].direction), ("accepted", "sold", "expense"))
        self.assertEqual(float(rows[0].qty), -2.0)
        self.assertEqual(float(rows[0].amount), -50.0)

    def test_purchases_and_debt_to_consignor(self):
        doc = self._report()
        doc.submit()
        purchases = _rows(doc, "Purchases Register")
        self.assertEqual(len(purchases), 1)
        self.assertEqual(float(purchases[0].qty), 2.0)
        payable = float(doc.payable_amount)
        self.assertAlmostEqual(float(purchases[0].amount) + float(purchases[0].vat_amount), payable, places=2)
        settlements = _rows(doc, "Supplier Settlements")
        self.assertEqual(len(settlements), 1)
        self.assertEqual((settlements[0].settlement_type, settlements[0].direction), ("debt", "receipt"))
        self.assertEqual(float(settlements[0].amount_currency), payable)
        self.assertEqual(float(settlements[0].amount), payable)

    def test_advance_is_offset_first(self):
        from beeone_app.tests.factories.inventory import put_record

        doc = self._report()
        put_record(
            "Supplier Settlements",
            "receipt",
            organization=doc.organization,
            counterparty=doc.counterparty,
            contract=doc.contract,
            settlement_type="advance",
            amount_currency=10,
            amount=10,
        )
        doc.submit()
        rows = {(r.settlement_type): r for r in _rows(doc, "Supplier Settlements")}
        self.assertEqual(float(rows["advance"].amount_currency), -10.0)
        self.assertEqual(float(rows["debt"].amount_currency), round(float(doc.payable_amount) - 10, 2))

    def test_commission_income(self):
        doc = self._report()
        doc.submit()
        rows = _rows(doc, "Income Expense")
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0].income), float(doc.commission_amount))
        self.assertEqual(rows[0].department, doc.department)

    def test_unpost_removes_all_movements(self):
        doc = self._report()
        doc.submit()
        doc.cancel()
        for register in ("Consignment Stock", "Purchases Register", "Supplier Settlements", "Income Expense"):
            self.assertEqual(_rows(doc, register), [], register)
