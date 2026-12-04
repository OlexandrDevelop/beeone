# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2265: movements of the Purchase Receipt (docs/закупівлі/прибуткова-накладна.md, «Рухи по регістрах», А7з, А8з, А9з).

Pure builder tests: the documents are frappe._dict objects, the database lookups are stubbed. A receipt is a positive
quantity/amount, an expense a negative one (decision of T-2264).
"""

import unittest
from unittest import mock

import frappe

from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_movements as mv

D = frappe._dict

ITEMS = {"STOCK1": "stock", "SERV1": "service"}


def _get_value(doctype, name=None, field=None, *args, **kwargs):
    if doctype == "Item":
        return ITEMS.get(name)
    if doctype == "Business Unit":
        return 1 if name == "WH-ORDER" else 0
    if doctype == "Counterparty Contract":
        return D(settlement_currency="UAH", settlement_mode=_get_value.mode)
    if doctype == "Counterparty":
        return "1234567890"
    return None


_get_value.mode = "by_contract"


def _stock_row(**kw):
    row = D(item="STOCK1", qty=2, conversion_factor=1, amount=100, vat_amount=20, total=120, vat_rate="V20",
        item_variant=None, batch=None, bin="BIN1", price=50, uom="шт", uom_doctype="UOM")
    row.update(kw)
    return row


def _doc(**kw):
    doc = D(doctype="Purchase Receipt", name="ПН-1", organization="ORG", counterparty="SUP", contract="CON",
        warehouse="WH", department="DEP", currency="UAH", exchange_rate=1, exchange_multiplicity=1,
        operation_kind="from_supplier", vat_taxation="taxable", amount_includes_vat=0, document_amount=120, vat_amount=20,
        posting_date="2026-06-15", posting_time="10:00:00", inventory=[_stock_row()], expenses=[], assets=[],
        serial_numbers=[])
    doc.update(kw)
    return doc


class _Base(unittest.TestCase):
    def setUp(self):
        _get_value.mode = "by_contract"
        for target, side in (
            (mv.frappe.db, "get_value"),
        ):
            patcher = mock.patch.object(target, side, side_effect=_get_value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in (("sql", []), ("get_single_value", "BL")):
            patcher = mock.patch.object(mv.frappe.db, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)


class TestStockCost(_Base):
    def test_cost_without_vat_in_accounting_currency(self):
        doc = _doc(exchange_rate=40, exchange_multiplicity=1)
        row = mv.stock_movements(doc)[0]
        self.assertEqual((row["qty"], row["amount"], row["direction"]), (2.0, 4000.0, "receipt"))

    def test_price_includes_vat_cost_is_amount_less_vat(self):
        doc = _doc(amount_includes_vat=1, inventory=[_stock_row(amount=120, vat_amount=20, total=120)])
        self.assertEqual(mv.stock_movements(doc)[0]["amount"], 100.0)

    def test_not_taxable_vat_goes_into_cost(self):
        doc = _doc(vat_taxation="not_taxable", inventory=[_stock_row(amount=100, vat_amount=20)])
        self.assertEqual(mv.stock_movements(doc)[0]["amount"], 120.0)

    def test_base_quantity_uses_conversion_factor(self):
        doc = _doc(inventory=[_stock_row(qty=3, conversion_factor=12)])
        self.assertEqual(mv.stock_movements(doc)[0]["qty"], 36.0)

    def test_services_and_commission_kind_do_not_write_stock(self):
        doc = _doc(inventory=[_stock_row(item="SERV1")])
        self.assertEqual(mv.stock_movements(doc), [])
        self.assertEqual(mv.stock_movements(_doc(operation_kind="commission_receipt")), [])

    def test_warehouse_register_or_to_receive_by_order_scheme(self):
        self.assertEqual(len(mv.in_warehouses_movements(_doc())), 1)
        self.assertEqual(mv.in_warehouses_movements(_doc())[0]["bin"], "BIN1")
        self.assertEqual(mv.to_receive_movements(_doc()), [])
        order = _doc(warehouse="WH-ORDER")
        self.assertEqual(mv.in_warehouses_movements(order), [])
        self.assertEqual(mv.to_receive_movements(order)[0]["qty"], 2.0)

    def test_commission_receipt_consignment_only(self):
        doc = _doc(operation_kind="commission_receipt")
        rows = mv.consignment_movements(doc)
        self.assertEqual((rows[0]["kind"], rows[0]["amount"], rows[0]["counterparty"]), ("accepted", 100.0, "SUP"))
        self.assertEqual(len(mv.in_warehouses_movements(doc)), 1)
        self.assertEqual(mv.purchases_movements(doc), [])
        self.assertEqual(mv.settlement_movements(doc), [])
        self.assertEqual(mv.first_event_movements(doc), [])


class TestReserve(_Base):
    """А9з: the automatic reserve under the customer order, on min(qty, shortage)."""

    def reserve(self, shortage, qty=5):
        doc = _doc(inventory=[_stock_row(qty=qty, row_customer_order="CO-1")])
        with mock.patch.object(mv, "_reservable", return_value=True), mock.patch.object(
            mv, "_reserve_shortage", return_value=mv.Decimal(shortage)
        ):
            return mv.stock_movements(doc)

    def test_reserve_pair_for_the_shortage(self):
        rows = self.reserve(3)
        self.assertEqual(len(rows), 3)
        expense, receipt = rows[1], rows[2]
        self.assertEqual((expense["direction"], expense["qty"], expense["customer_order"]), ("expense", -3.0, None))
        self.assertEqual((receipt["direction"], receipt["qty"], receipt["customer_order"]), ("receipt", 3.0, "CO-1"))

    def test_reserve_limited_by_the_received_quantity(self):
        self.assertEqual(self.reserve(10, qty=4)[2]["qty"], 4.0)

    def test_no_reserve_without_shortage(self):
        self.assertEqual(len(self.reserve(0)), 1)

    def test_no_reserve_when_order_not_reservable(self):
        doc = _doc(inventory=[_stock_row(row_customer_order="CO-1")])
        with mock.patch.object(mv, "_reservable", return_value=False):
            self.assertEqual(len(mv.stock_movements(doc)), 1)


class TestPurchasesAndExpenses(_Base):
    def expense_row(self, **kw):
        row = D(expense_item="SERV1", income_expense_item="IEI", qty=1, price=200, amount=200, vat_amount=40, total=240)
        row.update(kw)
        return row

    def test_purchases_cover_stock_and_expenses_not_assets(self):
        doc = _doc(expenses=[self.expense_row()], assets=[D(asset="A1", amount=500, vat_amount=100, total=600)])
        rows = mv.purchases_movements(doc)
        self.assertEqual([(r["item"], r["qty"], r["amount"], r["vat_amount"]) for r in rows],
            [("STOCK1", 2.0, 100.0, 20.0), ("SERV1", 1.0, 200.0, 40.0)])
        self.assertTrue(all(r["purchase_document"] == "ПН-1" for r in rows))

    def test_purchases_supplier_order_from_row_then_header(self):
        doc = _doc(supplier_order="SO-H", inventory=[_stock_row(row_supplier_order="SO-R"), _stock_row()])
        self.assertEqual([r["supplier_order"] for r in mv.purchases_movements(doc)], ["SO-R", "SO-H"])

    def test_supplier_orders_expense_is_negative(self):
        doc = _doc(supplier_order="SO-H", inventory=[_stock_row(qty=2, conversion_factor=3, row_customer_order="CO-1")])
        row = mv.supplier_orders_movements(doc)[0]
        self.assertEqual((row["supplier_order"], row["qty"], row["direction"], row["customer_order"]),
            ("SO-H", -6.0, "expense", "CO-1"))

    def test_no_supplier_orders_movement_without_order(self):
        self.assertEqual(mv.supplier_orders_movements(_doc()), [])

    def test_income_expense_by_expense_item_with_vat_when_not_taxable(self):
        taxable = mv.income_movements(_doc(expenses=[self.expense_row()]))
        plain = mv.income_movements(_doc(vat_taxation="not_taxable", expenses=[self.expense_row()]))
        self.assertEqual((taxable[0]["income_expense_item"], taxable[0]["expense"], taxable[0]["department"]), ("IEI", 200.0, "DEP"))
        self.assertEqual(plain[0]["expense"], 240.0)

    def test_income_expense_price_includes_vat(self):
        row = self.expense_row(amount=240, total=240)
        self.assertEqual(mv.income_movements(_doc(amount_includes_vat=1, expenses=[row]))[0]["expense"], 200.0)


class TestSettlements(_Base):
    """А7з: the debt of the supplier; the dimensions follow the settlement mode of the contract."""

    def test_by_contract_dimensions_empty(self):
        row = mv.settlement_movements(_doc(supplier_order="SO-1"))[0]
        self.assertEqual((row["amount"], row["direction"], row["settlement_type"]), (120.0, "receipt", "debt"))
        self.assertEqual((row["settlement_document"], row["supplier_order"]), (None, None))

    def test_by_documents_document_and_order(self):
        _get_value.mode = "by_documents"
        row = mv.settlement_movements(_doc(supplier_order="SO-1"))[0]
        self.assertEqual((row["settlement_document_type"], row["settlement_document"], row["supplier_order"]),
            ("Purchase Receipt", "ПН-1", "SO-1"))

    def test_debt_covers_all_the_tables(self):
        doc = _doc(document_amount=0, expenses=[D(expense_item="SERV1", total=240)], assets=[D(asset="A", total=600)])
        self.assertEqual(mv.settlement_movements(doc)[0]["amount"], 960.0)

    def test_advance_offset_first_under_contract(self):
        advance = ("Bank Payment", "BP-1", None, mv.Decimal(50), mv.Decimal(50))
        with mock.patch.object(mv, "_advances", return_value=[advance]):
            rows = mv.settlement_movements(_doc())
        self.assertEqual([(r["settlement_type"], r["direction"], r["amount"], r["settlement_document"]) for r in rows],
            [("advance", "expense", -50.0, "BP-1"), ("debt", "receipt", 70.0, None)])

    def test_advance_larger_than_debt_leaves_no_debt(self):
        advance = ("Bank Payment", "BP-1", None, mv.Decimal(500), mv.Decimal(500))
        with mock.patch.object(mv, "_advances", return_value=[advance]):
            rows = mv.settlement_movements(_doc())
        self.assertEqual([(r["settlement_type"], r["amount"]) for r in rows], [("advance", -120.0)])

    def test_accounting_amount_by_rate(self):
        row = mv.settlement_movements(_doc(exchange_rate=40))[0]
        self.assertEqual(row["amount"], 4800.0)


class TestVatEvent(_Base):
    def run_event(self, doc, vat_accounting=True, payer=True):
        with mock.patch("beeone_app.company.settings.is_enabled", return_value=vat_accounting), mock.patch(
            "beeone_app.company.policy.is_vat_payer", return_value=payer
        ):
            return mv.first_event_movements(doc)

    def test_received_per_rate_with_all_tables(self):
        doc = _doc(expenses=[D(expense_item="SERV1", amount=200, vat_amount=40, vat_rate="V20")],
            assets=[D(asset="A", amount=500, vat_amount=50, vat_rate="V10")])
        rows = self.run_event(doc)
        self.assertEqual(sorted((r["vat_rate"], r["base"], r["vat_amount"]) for r in rows),
            [("V10", 500.0, 50.0), ("V20", 300.0, 60.0)])
        self.assertTrue(all(r["direction"] == "received" for r in rows))

    def test_no_event_when_conditions_fail(self):
        self.assertEqual(self.run_event(_doc(), vat_accounting=False), [])
        self.assertEqual(self.run_event(_doc(), payer=False), [])
        self.assertEqual(self.run_event(_doc(vat_taxation="not_taxable")), [])


class TestSupplierPrices(_Base):
    def prices(self, doc):
        def value(doctype, name=None, field=None, *args, **kwargs):
            if doctype == "Counterparty Price Type":
                return ("UAH", 0)
            if doctype == "VAT Rate":
                return 20
            return _get_value(doctype, name, field)

        with mock.patch.object(mv.frappe.db, "get_value", side_effect=value), mock.patch(
            "beeone_app.sales.doctype.customer_order.pricing._currency_rate", return_value=(mv.Decimal(1), mv.Decimal(1))
        ):
            return mv.supplier_prices_movements(doc)

    def test_registered_only_under_option_and_price_type(self):
        self.assertEqual(self.prices(_doc(counterparty_price_type="PT")), [])
        self.assertEqual(self.prices(_doc(register_supplier_prices=1)), [])

    def test_price_and_sku(self):
        doc = _doc(register_supplier_prices=1, counterparty_price_type="PT", inventory=[_stock_row(supplier_sku="SKU-7")])
        row = self.prices(doc)[0]
        self.assertEqual((row["price"], row["supplier_sku"], row["item"]), (50.0, "SKU-7", "STOCK1"))

    def test_zero_price_not_registered(self):
        doc = _doc(register_supplier_prices=1, counterparty_price_type="PT", inventory=[_stock_row(price=0)])
        self.assertEqual(self.prices(doc), [])

    def test_vat_conversion_to_the_price_type_basis(self):
        doc = _doc(register_supplier_prices=1, counterparty_price_type="PT", amount_includes_vat=1,
            inventory=[_stock_row(price=120)])
        self.assertEqual(self.prices(doc)[0]["price"], 100.0)


class TestRegisterList(_Base):
    def test_every_register_has_a_builder(self):
        # Management Entry (УП-ПН-1/2) reads the management chart of accounts: stubbed like the other lookups
        ledger = "beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger"
        with mock.patch("beeone_app.company.settings.is_enabled", return_value=False), mock.patch(
            f"{ledger}._chart", return_value=D(name="CHART")
        ), mock.patch(f"{ledger}._entry", side_effect=lambda doc, chart, debit, credit, amount, content, *a, **kw: D(
            debit=debit, credit=credit, amount=amount, content=content
        )):
            movements = mv.make_movements(_doc())
        self.assertEqual(set(movements.keys()), set(mv.MOVEMENT_REGISTERS))
        self.assertEqual(
            [(e.debit, e.credit, e.amount) for e in movements[mv.MANAGEMENT_ENTRY]],
            [("20.1", "31.1", 100.0), ("34", "31.1", 20.0)],
        )
