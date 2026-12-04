# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2263: posting of Ledger Operation, Regulated Report, SSC Self Calculation, Tax Invoice Adjustment.

Sources: docs/бухоблік/операція-бухгалтерська.md (Рухи › Бухгалтерський), docs/звітність/регламентований-звіт.md and
есв-фоп-за-себе.md (Рухи › Розрахунки з бюджетом), docs/пдв/розрахунок-коригування.md (Рухи по регістрах; ПДВ-3).
The registers are declared through beeone_app.core.registration; the documents are posted for real (submit / cancel).
"""

import unittest
from unittest import mock

import frappe
from frappe.beeone.registers import meta
from frappe.beeone.registers.record_set import RecordSet

from beeone_app.core import registration
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_operation, make_ledger_policy
from beeone_app.tests.factories.tax_reporting import make_regulated_report, make_report_kind
from beeone_app.vat.doctype.tax_invoice_adjustment import tax_invoice_adjustment_movements as tia

D = frappe._dict
BUDGET = "Budget Settlement"


def rows_of(register, doc):
    return RecordSet(register, doc.doctype, doc.name).read()


class TestRegistration(HiveFirmTestCase):
    def test_declared_in_registration(self):
        paths = registration.REGISTERS + registration.DOCUMENTS
        for path in (
            "beeone_app.vat.doctype.tax_invoice_adjustment.tax_invoice_adjustment_movements.ensure_movement_registers",
            "beeone_app.tax_reporting.budget_settlement_movements.ensure_movement_registers",
            "beeone_app.ledger.doctype.ledger_operation.ledger_operation.ensure_movement_registers",
        ):
            self.assertIn(path, paths)
            frappe.get_attr(path)()

    def test_documents_declare_their_registers(self):
        # docs/пдв/розрахунок-коригування.md «Рухи по регістрах»: the liabilities, the first event and the entries ПДВ-3
        self.assertEqual(
            meta.movement_registers("Tax Invoice Adjustment"), ["VAT Liabilities", "VAT First Event", "Ledger Entry"]
        )
        self.assertEqual(meta.movement_registers("Regulated Report"), [BUDGET])
        self.assertEqual(meta.movement_registers("SSC Self Calculation"), [BUDGET])
        self.assertIn("Ledger Entry", meta.movement_registers("Ledger Operation"))


class TestLedgerOperation(HiveFirmTestCase):
    def test_rows_are_entries_and_cancel_deletes_them(self):
        organization = make_organization().name
        make_ledger_policy(organization=organization)
        dr, cr = make_ledger_account().name, make_ledger_account().name
        doc = make_ledger_operation(
            organization=organization,
            entries=[{"account_dr": dr, "account_cr": cr, "amount": 100}, {"account_dr": dr, "account_cr": cr, "amount": 100}],
        )
        self.assertEqual({"Ledger Entry": 2}, {"Ledger Entry": len(doc.make_movements()["Ledger Entry"])})
        doc.submit()
        entries = rows_of("Ledger Entry", doc)
        self.assertEqual([100, 100], [e.amount for e in entries])
        self.assertTrue(all(e.is_manual and e.rule_code == "ОБ" for e in entries))
        doc.cancel()
        self.assertEqual([], rows_of("Ledger Entry", doc))


class TestBudgetSettlementMovements(HiveFirmTestCase):
    def report(self, code, status="filled", **values):
        kind = frappe.db.get_value("Report Kind", {"code": code}) or make_report_kind(code=code).name
        doc = make_regulated_report(report_kind=kind, status=status, amount_to_pay=values.pop("amount", 0), **values)
        return doc

    def test_vat_report_accrues_amount_to_pay(self):
        doc = self.report("vat_return", amount=1200.5, payment_deadline="2026-04-30")
        doc.submit()
        (row,) = rows_of(BUDGET, doc)
        self.assertEqual(
            ("vat", "2026-01-01", 1200.5, 0, "2026-04-30", doc.name),
            (row.charge_kind, str(row.tax_period), row.accrued, row.paid, str(row.payment_deadline), row.source_document),
        )
        self.assertEqual(doc.organization, row.organization)
        doc.cancel()
        self.assertEqual([], rows_of(BUDGET, doc))

    def test_nothing_to_pay_or_draft_writes_nothing(self):
        doc = self.report("ep_fop", amount=0)
        doc.submit()
        self.assertEqual([], rows_of(BUDGET, doc))
        draft = self.report("ep_fop", status="draft", amount=500, organization=doc.organization, signer=doc.signer,
            responsible=doc.responsible, period_from="2026-04-01", period_to="2026-06-30", period_number=2)
        draft.submit()
        self.assertEqual([], rows_of(BUDGET, draft))

    def test_property_return_accrues_pit_and_levy(self):
        doc = self.report("property_income_return")
        doc.append("rows", {"section": "1", "row_code": "10", "row_title": "ПДФО", "value": 90})
        doc.append("rows", {"section": "1", "row_code": "11", "row_title": "ВЗ", "value": 0})
        doc.append("rows", {"section": "1", "row_code": "12", "row_title": "Інше", "value": 7})
        doc.save()
        doc.submit()
        self.assertEqual([("pit", 90)], [(r.charge_kind, r.accrued) for r in rows_of(BUDGET, doc)])

    def test_submitted_report_cannot_be_unposted(self):
        doc = self.report("vat_return", amount=10)
        doc.submit()
        doc.db_set("status", "sent")
        doc.reload()
        with self.assertRaises(frappe.ValidationError):
            doc.cancel()

    def test_ssc_self_calculation_accrues_quarter(self):
        organization = make_organization(legal_entity_kind="individual_entrepreneur").name
        doc = frappe.get_doc({
            "doctype": "SSC Self Calculation", "organization": organization, "posting_date": "2026-04-05",
            "posting_time": "10:00:00", "year": 2026, "quarter": 2, "base_kind": "minimum", "rate": 22,
            "total_amount": 5707.02, "payment_deadline": "2026-07-20",
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        (row,) = rows_of(BUDGET, doc)
        self.assertEqual(
            ("ssc_self", "2026-04-01", 5707.02, "2026-07-20"),
            (row.charge_kind, str(row.tax_period), row.accrued, str(row.payment_deadline)),
        )
        doc.cancel()
        self.assertEqual([], rows_of(BUDGET, doc))


def adjustment(kind="decrease", rows=None, **values):
    rows = [D(r) for r in (rows if rows is not None else [dict(idx=1, vat_rate="R20", delta_base=-100, delta_vat=-20,
        qty_before=2, qty_after=1)])]
    doc = D(doctype="Tax Invoice Adjustment", name="РК-1", operation_kind=kind, organization="ORG", counterparty="CP",
        tax_invoice="ПН-1", adjustment_date="2026-03-17", adjustment_number="1/1", erpn_status="not_registered",
        erpn_reg_date=None, adjustment_reason="return", items=rows)
    doc.update(values)
    doc.get = lambda key, default=None: doc[key] if key in doc else default
    tia.recalculate(doc)
    return doc


class TestTaxInvoiceAdjustmentMovements(unittest.TestCase):
    def setUp(self):
        for target, value in (
            ("beeone_app.vat.doctype.tax_invoice.tax_invoice.vat_kind_and_percent", ("taxable", 20)),
        ):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_liabilities_turnover_is_signed_and_in_the_month_of_the_adjustment_date(self):
        doc = adjustment()
        with mock.patch.object(tia.frappe.db, "sql", return_value=[("R20", "taxable_main")]):
            (row,) = tia.make_movements(doc)[tia.VAT_LIABILITIES]
        self.assertEqual((-100.0, -20.0), (row["base"], row["vat_amount"]))
        self.assertEqual(("2026-03-01", "Tax Invoice Adjustment", "РК-1", "receipt", 0, "taxable_main"),
            (str(row["tax_period"]), row["tax_document_type"], row["tax_document"], row["movement"], row["registered"],
             row["operation_class"]))
        self.assertEqual((doc.delta_base, doc.delta_vat), (-100.0, -20.0))

    def test_registered_adjustment_sets_the_registered_flag(self):
        doc = adjustment(erpn_status="registered", erpn_reg_date="2026-03-20")
        with mock.patch.object(tia.frappe.db, "sql", return_value=[]):
            (row,) = tia.make_movements(doc)[tia.VAT_LIABILITIES]
        self.assertEqual((1, "2026-03-20", "taxable_main"), (row["registered"], str(row["registered_date"]), row["operation_class"]))

    def test_first_event_only_for_cancellation(self):
        doc = adjustment()
        with mock.patch.object(tia.frappe.db, "sql", return_value=[]):
            self.assertEqual([], tia.make_movements(doc)[tia.VAT_FIRST_EVENT])
        closed = [D(direction="issued", counterparty="CP", contract="C", event_document_type="Sales Shipment",
            event_document="ВН-1", vat_rate="R20", event_kind="goods_shipment", event_date="2026-03-01", line_no=0,
            base=-100, vat_amount=-20)]
        cancel = adjustment("cancellation", adjustment_reason="cancellation")
        with mock.patch.object(tia.frappe.db, "sql", return_value=closed):
            (row,) = tia.first_event_rows(cancel)
        self.assertEqual((100.0, 20.0, "receipt", "ВН-1"), (row["base"], row["vat_amount"], row["movement"], row["event_document"]))

    def test_checks_at_posting(self):
        with self.assertRaisesRegex(frappe.ValidationError, "не змінює суми"):
            tia.check_before_posting(adjustment(rows=[dict(idx=1, vat_rate="R20", delta_base=0, delta_vat=0)]))
        with self.assertRaisesRegex(frappe.ValidationError, "має бути"):
            tia.check_before_posting(adjustment("increase"))
        with self.assertRaisesRegex(frappe.ValidationError, "кількість після перевищує"):
            tia.check_before_posting(adjustment(rows=[dict(idx=1, vat_rate="R20", delta_base=-1, delta_vat=-1,
                qty_before=1, qty_after=2)]))
        tia.check_before_posting(adjustment())

    def test_unposting_forbidden_after_sending(self):
        with self.assertRaises(frappe.ValidationError):
            tia.check_before_unpost(adjustment(erpn_status="sent"))
        tia.check_before_unpost(adjustment(erpn_status="signed"))


class TestTaxInvoiceAdjustmentPosting(HiveFirmTestCase):
    """Real posting: VAT Liabilities turnover and the entry ПДВ-3 (Дт 643 Кт 641, storno for a decrease)."""

    def make(self):
        """The movements do not read the invoice (the classes come from its register rows), but only a registered
        invoice can be adjusted (docs «Коригувати можна лише зареєстровану ПН»): the ЄРПН status is set as by a receipt."""
        from beeone_app.tests.factories.company import make_accounting_policy, make_currency
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.products import make_vat_rate
        from beeone_app.tests.factories.sales import make_sales_shipment
        from beeone_app.tests.factories.vat import make_tax_invoice

        organization = make_organization(vat_number="1" + frappe.generate_hash(length=11).translate(
            str.maketrans("abcdef", "234567"))[:11]).name
        make_ledger_policy(organization=organization)
        make_accounting_policy(organization=organization, vat_payer=1, vat_return_periodicity="month")
        buyer = make_counterparty(itn="".join(str(int(c, 16) % 10) for c in frappe.generate_hash(length=12))).name
        contract = make_counterparty_contract(
            counterparty=buyer, organization=organization, settlement_currency=make_currency("UAH").name
        ).name
        shipment = make_sales_shipment(
            organization=organization, counterparty=buyer, contract=contract, posting_date="2026-03-10"
        ).name
        invoice = make_tax_invoice(
            organization=organization, counterparty=buyer, contract=contract, base_document=shipment,
            posting_date="2026-03-10", invoice_date="2026-03-10",
        ).name
        frappe.db.set_value("Tax Invoice", invoice, "erpn_status", "registered")
        doc = frappe.get_doc({
            "doctype": "Tax Invoice Adjustment", "posting_date": "2026-03-17", "posting_time": "10:00:00",
            "operation_kind": "decrease", "organization": organization, "counterparty": buyer,
            "contract": contract, "tax_invoice": invoice, "adjustment_date": "2026-03-17",
            "adjustment_reason": "other", "comment": "знижка", "erpn_status": "not_registered",
            "currency": make_currency("UAH").name, "exchange_rate": 1,
        })
        doc.append("items", {"invoice_row": 1, "item_description": "Товар для ПН", "qty_before": 1, "qty_after": 1,
            "price_before": 100, "price_after": 90, "vat_rate": make_vat_rate().name, "delta_base": -10, "delta_vat": -2})
        doc.flags.ignore_links = True
        return doc.insert(ignore_permissions=True)

    def test_post_and_unpost(self):
        doc = self.make()
        self.assertEqual((-10, -2), (doc.delta_base, doc.delta_vat))
        with mock.patch("beeone_app.ledger.postings.vat._payer", return_value=True):
            doc.submit()
        (row,) = rows_of("VAT Liabilities", doc)
        self.assertEqual((-10, -2, "2026-03-01", doc.name), (row.base, row.vat_amount, str(row.tax_period), row.tax_document))
        (entry,) = rows_of("Ledger Entry", doc)
        self.assertEqual((-2, "ПДВ-3"), (entry.amount, entry.rule_code))
        # docs/бухоблік/план-рахунків.md (T-2557): the rule names the groups 643/641, the entry goes to 6432/6412 (ПДВ)
        self.assertEqual("6432", frappe.db.get_value("Ledger Account", entry.account_dr, "code"))
        self.assertEqual("6412", frappe.db.get_value("Ledger Account", entry.account_cr, "code"))
        doc.cancel()
        self.assertEqual([], rows_of("VAT Liabilities", doc) + rows_of("Ledger Entry", doc))
