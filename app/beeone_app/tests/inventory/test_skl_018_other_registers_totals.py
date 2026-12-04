# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-018: totals, indexes and reading functions of the five other stock registers.

Source of truth: docs/склад/регістр-запаси-на-складах.md, регістр-запаси-до-отримання.md, регістр-запаси-до-відвантаження.md,
регістр-запаси-на-комісії.md, регістр-серійні-номери.md («Підсумки та продуктивність», «Типові запити»). The structure of
the registers is SKL-007…SKL-011, their control SKL-013…SKL-016, the «Stock» register SKL-017: not tested here.
"""

from unittest.mock import patch

import frappe
from frappe.beeone import db
from frappe.beeone.registers import totals

from beeone_app.tests.base import HiveFirmTestCase

TOTALS_MODE = "Monthly turnovers + current balance"

# docs «Підсумки та продуктивність»: register -> indexes (leading columns)
INDEXES = {
    "Stock In Warehouses": [["warehouse", "bin", "item"], ["item", "item_variant", "batch"]],
    "Stock To Receive": [["warehouse", "basis_document"]],
    "Stock To Ship": [["warehouse", "basis_document"]],
    "Consignment Stock": [["kind", "counterparty", "contract"], ["item"]],
    "Serial Numbers Stock": [["serial_number", "state"], ["warehouse", "state"]],
}


def _put_record_at_document_moment(register, movement, moment=None, **values):
    """`put_record` of the factories, but the movements carry the moment of their registrar (date and time).

    The shared factory stamps the movements with 00:00, which the register check (docs «Перевірка регістрів»,
    check 4 «Момент») rightly reports; here the check must see correct documents only.
    """
    from frappe.beeone.registers.posting import document_moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import getdate, now_datetime

    from beeone_app.tests.factories.inventory import MOVEMENTS, REGISTER_FIXTURE, _ensure_register_fixture

    assert movement in MOVEMENTS
    reg = frappe.get_doc("Register", register)
    _ensure_register_fixture()
    now = now_datetime()
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": register, "posting_date": getdate(now), "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    sign = 1 if movement == "receipt" else -1
    row = dict(values)
    for field in reg.fields:
        if field.role == "Resource" and row.get(field.fieldname) is not None:
            row[field.fieldname] = sign * abs(row[field.fieldname])
    if reg.direction_field:
        row[reg.direction_field] = movement
    with register_write():
        RecordSet(register, REGISTER_FIXTURE, registrar.name, moment=document_moment(registrar)).append([row])
    return registrar


def _receipt():
    from beeone_app.tests.factories.purchases import make_purchase_receipt

    return make_purchase_receipt().name


def _shipment():
    from beeone_app.tests.factories.sales import make_sales_shipment

    return make_sales_shipment().name


def _serials_dims():
    from beeone_app.tests.factories.company import make_business_unit, make_organization

    frappe.db.set_single_value("BeeOne Settings", "use_serial_numbers", 1)
    return {
        "organization": make_organization().name,
        # a bin of the serials list needs a warehouse with address storage (SKL-004)
        "warehouse": make_business_unit(unit_type="warehouse", use_bins=1).name,
    }


def _serial(item):
    from beeone_app.tests.factories.products import make_serial_number

    return make_serial_number(item=item).name


class TestSkl018OtherRegistersTotals(HiveFirmTestCase):
    def setUp(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        super().setUp()
        # the consignment contract of the factory is settled in its own currency: KOM-010 «Облік у валютах»
        make_beeone_settings(use_multi_currency=1)

    # ------------------------------------------------------------------ metadata

    def test_totals_mode_all_five(self):
        for register in INDEXES:
            with self.subTest(register=register):
                self.assertTrue(frappe.db.exists("Register", register), f"Register '{register}' is missing")
                self.assertEqual(frappe.get_doc("Register", register).totals, TOTALS_MODE)

    def test_indexes_present(self):
        for register, indexes in INDEXES.items():
            for columns in indexes:
                with self.subTest(register=register, columns=columns):
                    self.assertTrue(
                        db.index_on("tab" + register, columns),
                        f"index {columns} of '{register}' is missing",
                    )

    # ------------------------------------------------------------------ Stock In Warehouses

    def test_bin_balance_and_bins_with_stock(self):
        from beeone_app.inventory.stock_queries import bin_balance, bins_with_stock
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.inventory import make_storage_bin, put_bin_stock
        from beeone_app.tests.factories.products import make_item

        warehouse = make_business_unit(unit_type="warehouse", use_bins=1).name
        organization = make_organization().name
        item = make_item().name
        dims = {"organization": organization, "warehouse": warehouse, "item": item}
        bin_a1 = make_storage_bin(warehouse=warehouse).name
        bin_a2 = make_storage_bin(warehouse=warehouse).name
        bin_a3 = make_storage_bin(warehouse=warehouse).name
        put_bin_stock(**dims, qty=5, bin=bin_a1)
        put_bin_stock(**dims, qty=2, bin=bin_a2)
        put_bin_stock(**dims, qty=1)
        put_bin_stock(**dims, qty=4, bin=bin_a3)
        put_bin_stock(**dims, qty=4, bin=bin_a3, movement="expense")

        self.assertEqual(bin_balance(organization, warehouse, item, bin=bin_a1), 5)
        self.assertEqual(bin_balance(organization, warehouse, item, bin=bin_a2), 2)
        self.assertEqual(bin_balance(organization, warehouse, item, bin=bin_a3), 0)
        self.assertEqual(bin_balance(organization, warehouse, item, bin=""), 1)
        self.assertEqual(bin_balance(organization, warehouse, item), 1, "bin='' is «without a bin», not all bins")
        # the empty bin is the «without a bin» row; the emptied bin is not listed
        self.assertEqual(
            sorted(bins_with_stock(warehouse, item)),
            sorted([(bin_a1, 5), (bin_a2, 2), ("", 1)]),
        )

    # ------------------------------------------------------------------ Stock To Receive / Stock To Ship

    def test_pending_receipts_list(self):
        from beeone_app.inventory.stock_queries import pending_receipts
        from beeone_app.tests.factories.inventory import make_stock_dims, put_to_receive

        dims = make_stock_dims()
        receipt_1, receipt_2 = _receipt(), _receipt()
        put_to_receive(**dims, basis_document=receipt_1, qty=6)
        put_to_receive(**dims, basis_document=receipt_2, qty=3)
        put_to_receive(**dims, basis_document=receipt_2, qty=3, movement="expense")

        self.assertEqual(pending_receipts(dims["warehouse"]), [(receipt_1, 6)])
        from beeone_app.tests.factories.company import make_business_unit

        self.assertEqual(pending_receipts(make_business_unit(unit_type="warehouse").name), [])

    def test_pending_shipments_list(self):
        from beeone_app.inventory.stock_queries import pending_shipments
        from beeone_app.tests.factories.inventory import make_stock_dims, put_to_ship

        dims = make_stock_dims()
        shipment_1, shipment_2 = _shipment(), _shipment()
        put_to_ship(**dims, basis_document=shipment_1, qty=6)
        put_to_ship(**dims, basis_document=shipment_2, qty=3)
        put_to_ship(**dims, basis_document=shipment_2, qty=3, movement="expense")

        self.assertEqual(pending_shipments(dims["warehouse"]), [(shipment_1, 6)])
        from beeone_app.tests.factories.company import make_business_unit

        self.assertEqual(pending_shipments(make_business_unit(unit_type="warehouse").name), [])

    # ------------------------------------------------------------------ Consignment Stock

    def _consignment_dims(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.products import make_item

        organization = make_organization().name
        counterparty = make_counterparty().name
        contract = make_counterparty_contract(counterparty=counterparty, organization=organization).name
        return {
            "organization": organization,
            "counterparty": counterparty,
            "contract": contract,
            "item": make_item().name,
        }

    def test_consignment_balance_by_state(self):
        from beeone_app.inventory.stock_queries import consignment_balance
        from beeone_app.tests.factories.inventory import put_consignment
        from beeone_app.tests.factories.products import make_item

        dims = self._consignment_dims()
        counterparty, contract, item = dims["counterparty"], dims["contract"], dims["item"]
        other_item = make_item().name
        put_consignment(**dims, kind="accepted", state="on_hand", qty=10, amount=500)
        put_consignment(**dims, kind="accepted", state="sold", qty=3, amount=150)
        put_consignment(**{**dims, "item": other_item}, kind="accepted", state="on_hand", qty=4, amount=40)
        put_consignment(**dims, kind="transferred", state="on_hand", qty=7, amount=70)

        self.assertEqual(consignment_balance("accepted", counterparty, contract, "on_hand"), 14)
        self.assertEqual(consignment_balance("accepted", counterparty, contract, "on_hand", item=item), 10)
        self.assertEqual(consignment_balance("accepted", counterparty, contract, "sold"), 3)
        self.assertEqual(consignment_balance("accepted", counterparty, contract, "sold", item=other_item), 0)
        self.assertEqual(consignment_balance("accepted", counterparty, contract, item=item), 13, "state=None sums states")
        self.assertEqual(consignment_balance("transferred", counterparty, contract, "on_hand"), 7)

    # ------------------------------------------------------------------ Serial Numbers Stock

    def test_serial_state_latest(self):
        from beeone_app.inventory.stock_queries import serial_state
        from beeone_app.tests.factories.inventory import put_serial
        from beeone_app.tests.factories.products import make_item

        dims = _serials_dims()
        organization, warehouse = dims["organization"], dims["warehouse"]
        serial = _serial(make_item(use_serial_numbers=1).name)
        untouched = _serial(make_item(use_serial_numbers=1).name)
        self.assertEqual(serial_state(untouched), ("unknown", "", ""))
        self.assertEqual(serial_state(serial), ("unknown", "", ""))

        put_serial(organization, serial, "in_stock", warehouse)
        self.assertEqual(serial_state(serial), ("in_stock", warehouse, ""))
        put_serial(organization, serial, "in_stock", warehouse, qty=-1)
        put_serial(organization, serial, "shipped")
        self.assertEqual(serial_state(serial), ("shipped", "", ""))
        self.assertEqual(serial_state(untouched), ("unknown", "", ""))

    def test_serials_in_stock_list(self):
        from beeone_app.inventory.stock_queries import serials_in_stock
        from beeone_app.tests.factories.inventory import make_storage_bin, put_serial
        from beeone_app.tests.factories.products import make_item

        dims = _serials_dims()
        organization, warehouse = dims["organization"], dims["warehouse"]
        item = make_item(use_serial_numbers=1).name
        in_1, in_2, shipped, left = (_serial(item) for _ in range(4))
        other_item_serial = _serial(make_item(use_serial_numbers=1).name)
        cell = make_storage_bin(warehouse=warehouse).name
        put_serial(organization, in_1, "in_stock", warehouse)
        put_serial(organization, in_2, "in_stock", warehouse, cell)
        put_serial(organization, shipped, "shipped", warehouse)
        put_serial(organization, left, "in_stock", warehouse)
        put_serial(organization, left, "in_stock", warehouse, qty=-1)
        put_serial(organization, other_item_serial, "in_stock", warehouse)

        self.assertEqual(sorted(serials_in_stock(warehouse, item)), sorted([in_1, in_2]))
        self.assertEqual(serials_in_stock(warehouse, item, bin=cell), [in_2])
        self.assertEqual(serials_in_stock(warehouse, item, bin=""), [in_1], "bin='' is «without a bin»")
        self.assertEqual(serials_in_stock(warehouse, make_item(use_serial_numbers=1).name), [])

    # ------------------------------------------------------------------ platform check

    @patch("beeone_app.tests.factories.inventory.put_record", _put_record_at_document_moment)
    def test_check_registers_clean_all(self):
        from frappe.beeone.registers.check import check_registers

        from beeone_app.tests.factories.inventory import (
            make_stock_dims,
            put_bin_stock,
            put_consignment,
            put_serial,
            put_to_receive,
            put_to_ship,
        )
        from beeone_app.tests.factories.products import make_item

        for register in INDEXES:
            reg = frappe.get_doc("Register", register)
            self.assertTrue(totals.has_current(reg), f"'{register}' has no current balance totals")

        # a shared stack keeps documents of other runs: only the problems that appear here count
        known = {register: check_registers(register)["issues"] for register in INDEXES}

        def new_issues(register, **options):
            return [i for i in check_registers(register, **options)["issues"] if i not in known[register]]

        dims = make_stock_dims()
        put_bin_stock(**dims, qty=8)
        put_bin_stock(**dims, qty=3, movement="expense")
        put_to_receive(**dims, basis_document=_receipt(), qty=5)
        shipment = _shipment()
        put_to_ship(**dims, basis_document=shipment, qty=4)
        put_to_ship(**dims, basis_document=shipment, qty=4, movement="expense")
        consignment = self._consignment_dims()
        put_consignment(**consignment, kind="accepted", state="on_hand", qty=9, amount=90)
        put_consignment(**consignment, kind="accepted", state="on_hand", qty=2, amount=20, movement="expense")
        frappe.db.set_single_value("BeeOne Settings", "use_serial_numbers", 1)
        serial = _serial(make_item(use_serial_numbers=1).name)
        put_serial(dims["organization"], serial, "in_stock", dims["warehouse"])
        put_serial(dims["organization"], serial, "in_stock", dims["warehouse"], qty=-1)
        put_serial(dims["organization"], serial, "shipped")

        for register in INDEXES:
            with self.subTest(register=register):
                self.assertEqual(check_registers(register)["checked"], [register])
                self.assertEqual(new_issues(register), [])

        # a damaged current balance is found and rebuilt from the movements by fix_totals
        table = totals.current_table("Stock In Warehouses")
        frappe.db.sql(
            f"UPDATE {db.quote(table)} SET {db.quote('qty')} = {db.quote('qty')} + 7 WHERE {db.quote('item')} = %s",
            dims["item"],
        )
        self.assertTrue(new_issues("Stock In Warehouses"), "the damaged total is not found")
        # fix_totals commits each page: in the test the fix stays in the test transaction, which tearDown rolls back
        # (a commit here left the documents of the test on the stack and shifted the numbers of later tests)
        with patch.object(frappe.db, "commit"):
            self.assertEqual(new_issues("Stock In Warehouses", fix=True), [])
        self.assertEqual(new_issues("Stock In Warehouses"), [])
