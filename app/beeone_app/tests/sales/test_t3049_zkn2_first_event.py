# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3049: ЗКН-2 and the VAT first event of the Commission Agent Report are dated by the shipment date of the row
(ПКУ ст. 187.1, 189.4), not by the date of the report. Shipment in October, report in November."""

from decimal import Decimal
from unittest import mock

import frappe
from frappe.utils import getdate

from beeone_app.sales.doctype.commission_agent_report import commission_agent_report_form as form
from beeone_app.sales.doctype.commission_agent_report import commission_agent_report_movements as mov
from beeone_app.tests.ledger.t2267_harness import entries, make_doc, posting_case_class, sides

PostingCase = posting_case_class()

SHIPMENT = "2026-10-28"  # the report is dated 2026-11-10 (harness DATE)


class TestZkn2FirstEventT3049(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_commission_out", 1)
        clear_settings_cache()
        self.agent = self.supplier
        frappe.db.set_value("Counterparty", self.agent, "itn", "123456789012")
        self.agent_contract = self.contract(self.payer, self.agent, "with_commission_agent")

    def _doc(self, rows, **values):
        data = {
            "counterparty": self.agent,
            "contract": self.agent_contract,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "department": self.department,
            "commission_amount": 0,
            "period_from": "2026-10-01",
            "period_to": "2026-10-31",
            "document_amount": sum(r["total"] for r in rows),
            "vat_taxation": "taxable",
            "inventory": rows,
        }
        data.update(values)
        return make_doc("Commission Agent Report", self.payer, **data)

    def _row(self, idx, vat, shipment_date):
        return {"item": self.item, "qty": 1, "amount": vat * 5, "vat_amount": vat, "total": vat * 6, "idx": idx,
                "shipment_date": shipment_date, "vat_rate": None}

    def test_ac1_shipment_in_october_report_in_november(self):
        # 2400 with VAT 400 shipped on 28.10, the report is of 10.11: the liability is of 28.10
        with mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(0)):
            result = [e for e in entries(self._doc([self._row(1, 400, SHIPMENT)])) if e["rule_code"] == "ЗКН-2"]
        self.assertEqual(len(result), 1)
        self.assertEqual(sides(result[0])[1], "6432")
        self.assertEqual(result[0]["amount"], Decimal("400.00"))
        self.assertEqual(getdate(result[0]["date"]), getdate(SHIPMENT))

    def test_ac1_rows_with_different_dates_are_dated_each(self):
        rows = [self._row(1, 400, SHIPMENT), self._row(2, 100, "2026-11-10"), self._row(3, 50, None)]
        with mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(0)):
            result = [e for e in entries(self._doc(rows)) if e["rule_code"] == "ЗКН-2"]
        by_amount = {e["amount"]: e.get("date") for e in result}
        self.assertEqual(getdate(by_amount[Decimal("400.00")]), getdate(SHIPMENT))
        # the day of the report and an empty date: the entry takes the date of the report
        self.assertIsNone(by_amount[Decimal("100.00")])
        self.assertIsNone(by_amount[Decimal("50.00")])

    def test_ac1_prepaid_part_keeps_split_and_date(self):
        # the prepayment covers half of 2400: 200 — 6432 (the first event), 200 — 6431; both of the shipment date
        with mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(-1200)):
            result = [e for e in entries(self._doc([self._row(1, 400, SHIPMENT)])) if e["rule_code"] == "ЗКН-2"]
        self.assertEqual({sides(e)[1]: e["amount"] for e in result}, {"6432": Decimal("200.00"), "6431": Decimal("200.00")})
        self.assertTrue(all(getdate(e["date"]) == getdate(SHIPMENT) for e in result))

    def test_ac1_partial_prepayment_two_dates_ledger_equals_register(self):
        # 28.10: VAT 400 of 2400, 10.11: VAT 100 of 600; the prepayment 1500 covers the earliest shipment first:
        # 250 of the October VAT — 6431, then October 6432 = 150, November 6432 = 100
        rows = [self._row(2, 100, "2026-11-10"), self._row(1, 400, SHIPMENT)]  # the order of the rows does not matter
        doc = self._doc(rows)
        doc.name = "ЗК-T3049"
        with (
            mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(-1500)),
            mock.patch("beeone_app.company.settings.is_enabled", return_value=True),
            mock.patch("beeone_app.company.policy.is_vat_payer", return_value=True),
        ):
            result = entries(doc)
            register = mov.first_event_movements(doc)
        zkn = [e for e in result if e["rule_code"] == "ЗКН-2"]
        by_account = {(sides(e)[1], str(e.get("date") or "2026-11-10")): e["amount"] for e in zkn}
        self.assertEqual(by_account, {("6431", SHIPMENT): Decimal("250.00"), ("6432", SHIPMENT): Decimal("150.00"),
                                      ("6432", "2026-11-10"): Decimal("100.00")})
        ledger_6432 = {day: float(a) for (acc, day), a in by_account.items() if acc == "6432"}
        self.assertEqual({r["event_date"]: r["vat_amount"] for r in register}, ledger_6432)
        self.assertEqual({r["event_date"]: r["base"] for r in register}, {SHIPMENT: 750.0, "2026-11-10": 500.0})

    def test_ac1_revenue_zkn_1_is_dated_by_shipment(self):
        with mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(0)):
            result = entries(self._doc([self._row(1, 400, SHIPMENT), self._row(2, 100, None)]))
        revenue = {e["amount"]: e.get("date") for e in result if e["rule_code"] == "ЗКН-1"}
        self.assertEqual(getdate(revenue[Decimal("2400.00")]), getdate(SHIPMENT))  # revenue with the VAT of the same date
        self.assertIsNone(revenue[Decimal("600.00")])

    def test_ac1_first_event_register_by_shipment_date(self):
        rows = [self._row(1, 400, SHIPMENT), self._row(2, 100, "2026-11-10")]
        doc = self._doc(rows)
        doc.name = "ЗК-T3049"
        with (
            mock.patch("beeone_app.company.settings.is_enabled", return_value=True),
            mock.patch("beeone_app.company.policy.is_vat_payer", return_value=True),
            mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(0)),
        ):
            result = mov.first_event_movements(doc)
        self.assertEqual([(r["event_date"], r["vat_amount"], r["base"]) for r in result],
                         [(SHIPMENT, 400.0, 2000.0), ("2026-11-10", 100.0, 500.0)])
        self.assertTrue(all(r["movement"] == "receipt" and r["direction"] == "issued" for r in result))

    def test_ac1_entry_writer_dates_the_row(self):
        from beeone_app.ledger import entry_writer

        normalized = {"amount": 400, "debit": None, "credit": None}
        with mock.patch.object(entry_writer, "normalize_accounting_entry", return_value=normalized), mock.patch.object(
            entry_writer, "resolve_entry", side_effect=lambda e: e
        ):
            row = entry_writer._row(frappe._dict(organization="O"), None, {"amount": 400, "date": getdate(SHIPMENT)}, 1)
            plain = entry_writer._row(frappe._dict(organization="O"), None, {"amount": 400}, 1)
        self.assertEqual(row["posting_date"], getdate(SHIPMENT))
        self.assertNotIn("posting_date", plain)

    def test_shipment_date_defaults_to_period_end_and_is_checked(self):
        doc = frappe._dict(period_from="2026-10-01", period_to="2026-10-31", posting_date="2026-11-10",
                           inventory=[frappe._dict(item="X", qty=1, price=10)])
        with mock.patch.object(form.pricing, "recalc_row"), mock.patch.object(form.pricing, "recalc_totals"):
            form.recalculate(doc)
        self.assertEqual(doc.inventory[0].shipment_date, "2026-10-31")
        form.check_shipment_dates(doc)
        for bad in ("2026-09-30", "2026-11-11"):
            doc.inventory[0].shipment_date = bad
            with self.assertRaises(frappe.ValidationError):
                form.check_shipment_dates(doc)
