# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: the demo data of the delivery section — the waybills in all states on the emulator only, the registries, the transfers, the debt.

Source of truth: docs/доставка/емулятор-нової-пошти.md («Демо-дані»). The generator `company/demo_data/delivery.py` runs here on the context
of a posting case (organization, customers, items, the warehouse, the bank account) that has the attributes of the demo of the first run;
the whole demo is not made, because its set-up commits the transaction. The full demo (`bench beeone demo --scale medium`) is checked
by test_t2785_demo_coverage (waybills in every state, coverage.py)."""

from types import SimpleNamespace
from unittest import mock

import frappe
from frappe.utils import add_days, getdate, nowdate

from beeone_app.delivery import constants as k
from beeone_app.tests.delivery.harness import DeliveryCase


class TestDemoDelivery(DeliveryCase):
    def setUp(self):
        super().setUp()
        import requests

        from beeone_app.company.demo_data import Scenarios
        from beeone_app.company.demo_data.delivery import generate
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.products import make_item

        # the setting of the case is the demo's own to make: the generator creates its own for the organization
        frappe.db.delete(k.SETTING, {"organization": self.org})
        items = [make_item(vat_rate=self.vat20) for _i in range(12)]
        second_customer = make_counterparty(is_customer=1).name
        second_contract = self.contract(self.org, second_customer, kind="with_customer")

        def row(item, qty, price):
            amount = qty * price
            vat = round(amount * 0.2, 2)
            return {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.uom, "conversion_factor": 1, "price": price, "amount": amount,
                    "vat_rate": self.vat20, "vat_amount": vat, "total": amount + vat}

        self.demo = SimpleNamespace(
            org=self.org, start=getdate(add_days(nowdate(), -20)), today=getdate(nowdate()), currency=self.currency, vat=self.vat20,
            business_line=self.business_line, documents=[], row=row, day=lambda n: str(add_days(nowdate(), n)),
            customers=[frappe._dict(name=self.customer, contract=self.customer_contract), frappe._dict(name=second_customer, contract=second_contract)],
            suppliers=[frappe._dict(name=self.supplier, contract=self.supplier_contract)],
            items=[frappe._dict(name=i.name, uom=i.stock_uom, buy=100, sell=150) for i in items],
            c=SimpleNamespace(warehouse=self.warehouse, department=self.department, bank_account=self.bank_account()),
        )
        with mock.patch.object(requests, "post", side_effect=AssertionError("network call")), mock.patch.object(requests, "get", side_effect=AssertionError("network call")):
            generate(Scenarios(self.demo))

    def test_waybills_in_every_state_and_only_the_emulator(self):
        from beeone_app.company.demo_data.coverage import DELIVERY_STATES, delivery

        rows = delivery()
        self.assertEqual(rows["missing_states"], [], rows["states"])
        for state, minimum in DELIVERY_STATES.items():
            self.assertGreaterEqual(rows["states"][state], minimum, state)
        self.assertEqual((rows["real_settings"], rows["emulated"]), (0, sum(rows["states"].values())))
        self.assertEqual(frappe.db.get_value(k.SETTING, {"organization": self.demo.org}, "mode"), "emulator")

    def test_registries_the_stuck_waybill_and_the_return(self):
        self.assertEqual(set(frappe.get_all(k.REGISTRY, pluck="state")), {"handed_over", "created"})
        stuck = frappe.get_all(k.WAYBILL, filters={"state": "arrived", "arrived_at": ["<", add_days(frappe.utils.now_datetime(), -3)]}, pluck="name")
        self.assertEqual(len(stuck), 1)
        refused = frappe.get_all(k.WAYBILL, filters={"state": "refused"}, fields=["name", "customer_return", "sales_shipment"])
        self.assertEqual(len(refused), 1)
        self.assertTrue(refused[0].customer_return)
        self.assertEqual(frappe.db.get_value("Customer Return", refused[0].customer_return, "docstatus"), 0)

    def test_the_money_part(self):
        from beeone_app.delivery import settlement

        received = frappe.get_all(k.WAYBILL, filters={"state": "received"}, fields=["name", "cod_enabled", "bank_receipt", "docstatus"])
        self.assertEqual(len(received), 4)
        paid = [w for w in received if w.bank_receipt]
        owed = [w for w in received if not w.bank_receipt]
        self.assertEqual((len(paid), len(owed)), (2, 2))
        self.assertTrue(all(w.docstatus == 1 and w.cod_enabled for w in received))
        self.assertTrue(all(settlement.debt_of(w.name) == 0 for w in paid))
        self.assertTrue(all(settlement.debt_of(w.name) > 0 for w in owed))
        self.assertEqual(frappe.db.count("Bank Receipt", {"operation_kind": "from_delivery_service", "docstatus": 1}), 1)
        # one transfer that is not recognized (the difference is above 5 %) stays a new line with a hint
        lines = frappe.get_all("Bank Statement Line", filters={"line_state": "new"}, fields=["recognition_note"])
        self.assertTrue(any("різниця" in (line.recognition_note or "") for line in lines), lines)
        # an overdue transfer for the report
        from beeone_app.sales.report.delivery_cash_on_delivery_report import delivery_cash_on_delivery_report as report

        _c, data, _m, _x, summary = report.execute({"organization": self.demo.org, "variant": "overdue_transfers"})
        self.assertEqual(len(data), 1)
        self.assertGreater({s["label"]: s["value"] for s in summary}["Борг НП"], 0)

    def test_the_shipments_without_a_waybill_wait_in_the_workplace(self):
        from beeone_app.delivery import workplace

        waiting = workplace.to_send({"organization": self.demo.org, "date_from": str(add_days(nowdate(), -20)), "date_to": nowdate()})
        self.assertGreaterEqual(waiting["count"], 8)

    def test_the_chronology_of_a_received_waybill_is_the_real_one(self):
        name = frappe.get_all(k.WAYBILL, filters={"state": "received"}, pluck="name")[0]
        events = [(e.event, e.provider_status_code) for e in frappe.get_doc(k.WAYBILL, name).events]
        self.assertEqual(events[0], ("created", "1"))
        self.assertEqual([code for event, code in events if event == "status"], ["4", "5", "7", "9"])

    def test_the_cleanup_of_the_demo_deletes_the_delivery_records_in_the_order_of_first_run(self):
        """The demo cleanup (frappe.beeone.demo): cancel and delete the documents in the order of DEMO_DOCUMENTS, then the catalogs."""
        from beeone_app.company import first_run

        documents = first_run.DEMO_DOCUMENTS
        self.assertLess(documents.index("Bank Receipt"), documents.index("Express Waybill"))
        self.assertLess(documents.index("Delivery Registry"), documents.index("Express Waybill"))
        self.assertLess(documents.index("Express Waybill"), documents.index("Sales Shipment"))
        frappe.db.set_value("Bank Statement Line", {"document_type": "Bank Receipt"}, {"document_type": None, "document": None, "line_state": "new"})
        for doctype, filters in (("Bank Receipt", {"operation_kind": "from_delivery_service"}), ("Delivery Registry", {}), ("Express Waybill", {})):
            for name in frappe.get_all(doctype, filters=filters, pluck="name"):
                doc = frappe.get_doc(doctype, name)
                if doc.docstatus == 1:
                    doc.flags.ignore_permissions = True
                    doc.cancel()
                frappe.delete_doc(doctype, name, force=1, ignore_permissions=True, delete_permanently=True)
        self.assertEqual(frappe.db.count(k.WAYBILL), 0)
        self.assertEqual(frappe.db.count(k.REGISTER), 0)
        for doctype in [d for d, _tree in first_run.DEMO_CATALOGS[:4]]:
            for name in frappe.get_all(doctype, pluck="name"):
                frappe.delete_doc(doctype, name, force=1, ignore_permissions=True, delete_permanently=True)
            self.assertEqual(frappe.db.count(doctype), 0, doctype)
