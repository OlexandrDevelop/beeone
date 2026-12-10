# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The shared fixtures of the tests of the delivery section (T-2788): a posted shipment on the stock, the emulator setting.
No test reaches a real service: the setting works in the mode «Емулятор» and the network is closed by `providers.assert_network_allowed`."""

from datetime import date, datetime, timedelta
from unittest import mock

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.delivery import constants as k
from beeone_app.tests.ledger.t2267_harness import posting_case_class

PostingCase = posting_case_class()


class DeliveryCase(PostingCase):
    def setUp(self):
        super().setUp()
        # the bank exchange commits per line: a test must leave nothing behind in the database
        patcher = mock.patch.object(frappe.db, "commit")
        patcher.start()
        self.addCleanup(patcher.stop)
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.delivery import directories, install
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.finance import make_business_line
        from beeone_app.tests.factories.inventory import put_record
        from beeone_app.tests.factories.products import make_item

        frappe.db.set_single_value("BeeOne Settings", "use_delivery", 1)
        clear_settings_cache()
        install.execute()
        self.org = self.payer
        self.business_line = make_business_line().name
        self.np_counterparty = make_counterparty(is_supplier=1, edrpou="31316718", counterparty_name="ТОВ НОВА ПОШТА").name
        frappe.db.set_value(k.PROVIDER, k.PROVIDER_NP, "counterparty", self.np_counterparty)
        self.np_contract = self.contract(self.org, self.np_counterparty, kind="with_supplier")
        from beeone_app.money.data.cash_flow_items import get_predefined

        self.cash_flow_item = get_predefined("customer_receipts")
        self.expense_item = frappe.db.get_value("Income Expense Item", {}, "name")
        self.item_w = make_item(vat_rate=self.vat20)
        frappe.db.set_value("Item", self.item_w.name, "weight", 0.7)
        moment = Moment(date(2026, 11, 1), timedelta(0), datetime(2026, 11, 1), "T2788")
        dims = {"organization": self.org, "warehouse": self.warehouse, "item": self.item_w.name, "qty": 200}
        put_record("Stock In Warehouses", "receipt", moment=moment, bin="", **dims)
        put_record("Stock", "receipt", moment=moment, amount=2000, **dims)
        self.setting = self.make_setting()
        directories.refresh(self.setting)
        self.kyiv = frappe.db.get_value(k.CITY, {"title": "Київ"})
        self.lviv = frappe.db.get_value(k.CITY, {"title": "Львів"})
        self.office = frappe.db.get_value(k.WAREHOUSE, {"city": self.lviv, "is_active": 1, "warehouse_kind": "branch"}, "name", order_by="number")
        self.sender_office = frappe.db.get_value(k.WAREHOUSE, {"city": self.kyiv, "is_active": 1, "warehouse_kind": "branch"}, "name", order_by="number")
        frappe.db.set_value(k.SETTING, self.setting, {"sender_city": self.kyiv, "sender_warehouse": self.sender_office})

    def make_setting(self, **values):
        doc = frappe.get_doc({
            "doctype": k.SETTING, "organization": self.org, "provider": k.PROVIDER_NP, "mode": "emulator", "contract": self.np_contract,
            "cash_flow_item": self.cash_flow_item, "delivery_expense_item": self.expense_item, "commission_expense_item": self.expense_item,
            "sender_phone": "380500000000", **values,
        })
        return doc.insert(ignore_permissions=True).name

    def shipment(self, qty=2, price=100, post=True, customer=None, contract=None, **values):
        item = self.item_w
        amount = qty * price
        vat = round(amount * 0.2, 2)
        total = amount + vat
        doc = frappe.get_doc({
            "doctype": "Sales Shipment", "operation_kind": "sale", "posting_date": "2026-11-10", "organization": self.org,
            "counterparty": customer or self.customer, "contract": contract or self.customer_contract, "currency": self.currency, "exchange_rate": 1,
            "exchange_multiplicity": 1, "vat_taxation": "taxable", "warehouse": self.warehouse, "department": self.department,
            "inventory": [{"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1, "price": price,
                           "amount": amount, "vat_rate": item.vat_rate, "vat_amount": vat, "total": total, "stock_owner": "own"}],
            "document_amount": total, "vat_amount": vat, "business_line": self.business_line, **values,
        })
        doc.insert(ignore_permissions=True)
        if post:
            doc.submit()
        return doc

    def draft(self, shipment=None, cod=False, **values):
        """A saved draft waybill with the data the emulator accepts."""
        from beeone_app.delivery import waybill

        shipment = shipment or self.shipment()
        doc = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=self.setting, cod=cod)
        doc.update({"recipient_last_name": "Тестенко", "recipient_first_name": "Іван", "recipient_phone": "380671234567",
                    "recipient_city": self.lviv, "recipient_warehouse": self.office, "planned_date": frappe.utils.nowdate(), **values})
        return doc.insert(ignore_permissions=True)

    def created(self, shipment=None, cod=False, **values):
        from beeone_app.delivery import waybill

        doc = self.draft(shipment, cod, **values)
        outcome = waybill.create_in_provider(doc.name)
        assert outcome["ok"], outcome
        return frappe.get_doc(k.WAYBILL, doc.name)

    def order(self, **values):
        from beeone_app.tests.factories.sales import make_customer_order

        return make_customer_order(organization=self.org, counterparty=self.customer, contract=self.customer_contract, currency=self.currency, **values)

    def bank_account(self):
        from beeone_app.tests.factories.company import make_bank_account

        return make_bank_account(owner=self.org, currency=self.currency).name
