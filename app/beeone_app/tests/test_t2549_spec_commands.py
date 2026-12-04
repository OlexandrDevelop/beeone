"""T-2549: the commands of the specs that were missing — the asset card «Прийняти до обліку» / «Списати», «Підбір» of
«Рахунок на оплату», «Заповнити резерв» of the order, «Заповнити за замовленням» and «Додаткові витрати» of the receipt
with the checks of the landed cost, the incoming tax invoice of the receipt (T-2565)."""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.tests.base import HiveFirmTestCase


class TestAssetCardCommands(HiveFirmTestCase):
    def test_acquisition_from_a_new_asset(self):
        from beeone_app.assets.platform import make_acquisition_from_asset
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(useful_life_months=48)
        doc = make_acquisition_from_asset(asset.name)
        self.assertEqual((doc.doctype, doc.operation_kind), ("Asset Acquisition", "from_investments"))
        self.assertEqual((doc.assets[0].asset, doc.assets[0].useful_life_months), (asset.name, 48))

    def test_disposal_needs_the_asset_in_the_register(self):
        from beeone_app.assets.platform import make_disposal_from_asset
        from beeone_app.tests.factories.assets import make_asset_balance_entry, make_fixed_asset
        from beeone_app.tests.factories.company import make_business_unit

        asset = make_fixed_asset()
        with self.assertRaises(frappe.ValidationError):
            make_disposal_from_asset(asset.name)
        department = make_business_unit(unit_type="department").name
        make_asset_balance_entry(asset=asset.name, department=department)
        doc = make_disposal_from_asset(asset.name)
        self.assertEqual((doc.operation_kind, doc.assets[0].asset, doc.assets[0].department), ("write_off", asset.name, department))
        self.assertTrue(doc.organization)


class TestPickerOfTheInvoiceForPayment(HiveFirmTestCase):
    def test_the_invoice_for_payment_calls_the_picker(self):
        from beeone_app.inventory import picker
        from beeone_app.inventory.platform import PICKER_DOCTYPES

        self.assertIn("Sales Invoice for Payment", PICKER_DOCTYPES)
        self.assertFalse(picker.uses_warehouse("Sales Invoice for Payment"))


class TestOrderReserve(HiveFirmTestCase):
    def test_reserve_is_the_free_balance_up_to_the_quantity(self):
        from beeone_app.sales.doctype.customer_order import customer_order_materials_form as form

        doc = frappe._dict(organization="ORG", reserve_warehouse="WH", inventory=[
            frappe._dict(item="A", qty=10, conversion_factor=1), frappe._dict(item="B", qty=3, conversion_factor=1),
            frappe._dict(item="S", qty=1, conversion_factor=1),
        ])
        free = {"A": 4, "B": 50}
        types = {"A": "stock", "B": "stock", "S": "service"}
        with mock.patch.object(form.stock_queries, "free_balance", side_effect=lambda org, wh, item, v, b: (free[item], 0)), \
                mock.patch.object(form.frappe.db, "get_value", side_effect=lambda dt, name, field: types[name]):
            form.fill_inventory_reserve(doc)
        self.assertEqual([r.get("reserve") for r in doc.inventory], [4.0, 3.0, None])

    def test_reserve_needs_the_warehouse(self):
        from beeone_app.sales.doctype.customer_order import customer_order_materials_form as form

        with self.assertRaises(frappe.ValidationError):
            form.fill_inventory_reserve(frappe._dict(organization="ORG", inventory=[]))


class TestReceiptCommands(HiveFirmTestCase):
    def _receipt(self, **values):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        receipt = make_purchase_receipt(**values)
        receipt.db_set("docstatus", 1)
        receipt.reload()
        return receipt

    def test_landed_cost_on_the_basis_of_the_receipt(self):
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis import make_landed_cost

        receipt = self._receipt()
        doc = make_landed_cost(receipt.name)
        self.assertEqual(doc.organization, receipt.organization)
        self.assertEqual([(r.receipt, r.receipt_row, r.item) for r in doc.allocation], [(receipt.name, 1, receipt.inventory[0].item)])

    def test_the_checks_of_the_landed_cost(self):
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis import make_landed_cost

        receipt = self._receipt()
        doc = make_landed_cost(receipt.name)
        doc.posting_date = receipt.posting_date
        doc.document_amount = 100
        doc.allocation[0].allocated_amount = 60
        with self.assertRaisesRegex(frappe.ValidationError, "Розподілено 60.0, потрібно 100.0"):
            doc.check_allocation()
        doc.allocation[0].allocated_amount = 100
        doc.check_allocation()
        doc.posting_date = "2026-01-01"
        with self.assertRaisesRegex(frappe.ValidationError, "Дата раніше за накладну"):
            doc.check_allocation()

    def test_fill_by_order(self):
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_basis as basis
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        receipt = make_purchase_receipt()
        receipt.supplier_order = None
        with self.assertRaises(frappe.ValidationError):
            basis.fill_by_order(receipt.as_dict())
        filled = frappe.new_doc("Purchase Receipt")
        filled.append("inventory", {"item": receipt.inventory[0].item, "qty": 7, "price": 3})
        receipt.supplier_order = "ORDER"
        with mock.patch.object(basis, "make_from_supplier_order", return_value=filled):
            out = basis.fill_by_order(receipt.as_dict())
        self.assertEqual([(r["item"], r["qty"]) for r in out["inventory"]], [(receipt.inventory[0].item, 7)])

    def test_incoming_tax_invoice_on_the_basis_of_the_receipt(self):
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_tax_invoice import make_incoming_tax_invoice

        receipt = self._receipt()
        frappe.db.set_value("Counterparty", receipt.counterparty, "itn", "123456789012")
        doc = make_incoming_tax_invoice(receipt.name)
        row = receipt.inventory[0]
        self.assertEqual((doc.purchase_document_type, doc.purchase_document), ("Purchase Receipt", receipt.name))
        self.assertEqual(Decimal(str(doc.items[0].base)), Decimal(str(row.total)) - Decimal(str(row.vat_amount)))
        frappe.db.set_value("Counterparty", receipt.counterparty, "itn", None)
        with self.assertRaisesRegex(frappe.ValidationError, "не платник ПДВ"):
            make_incoming_tax_invoice(receipt.name)
