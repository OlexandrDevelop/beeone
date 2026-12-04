# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2265: Purchase Receipt and Supplier Order — checks, algorithms А1з–А9з, the tables «Витрати», «Майно», «Серійні номери»
and their movements (docs/закупівлі/прибуткова-накладна.md, замовлення-постачальнику.md).

The texts of the messages are the texts of the docs. Where the task text differs from the docs, the tests follow the docs.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Purchase Receipt"


def _settings(**flags):
    """The accounting settings a fresh database lacks: currency, start date, the links to the initial states and items."""
    from beeone_app.company.settings import get_setting
    from beeone_app.sales.setup.customer_order_states import ensure_predefined_states
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings
    from beeone_app.tests.factories.finance import make_business_line
    from beeone_app.tests.factories.money import make_cash_flow_item
    from beeone_app.tests.factories.purchases import make_supplier_order_state

    ensure_predefined_states()
    values = {"accounting_start_date": "2026-01-01", "accounting_currency": make_currency("UAH").name,
        "use_multiple_organizations": 1, "use_fixed_assets": 1, "use_batches": 1}
    links = (
        ("new_customer_order_state", lambda: frappe.db.get_value("Customer Order State", {"state_group": "open"}, "name")),
        ("new_supplier_order_state", lambda: make_supplier_order_state(state_group="open").name),
        ("cash_flow_item_customer_receipts", lambda: make_cash_flow_item(title="Надходження від покупців", direction="receipt").name),
        ("cash_flow_item_supplier_payments", lambda: make_cash_flow_item(title="Виплати постачальникам", direction="payment").name),
        ("default_business_line", lambda: make_business_line().name),
        ("default_vat_rate", _vat_rate),
    )
    for field, make in links:
        if not get_setting(field):
            values[field] = make()
    values.update(flags)
    make_beeone_settings(**values)


def _vat_rate(rate=20.0):
    from beeone_app.tests.factories.products import make_vat_rate

    existing = frappe.db.get_value("VAT Rate", {"rate": rate, "vat_kind": "taxable", "disabled": 0}, "name")
    return existing or make_vat_rate(rate=rate).name


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    values.setdefault("vat_rate", _vat_rate())
    return make_item(**values)


def _stock_row(item, qty=2, price=10, **extra):
    rate = frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0
    amount = round(qty * price, 2)
    vat = round(amount * rate / 100, 2)
    row = {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
        "price": price, "amount": amount, "vat_rate": item.vat_rate, "vat_amount": vat, "total": round(amount + vat, 2)}
    row.update(extra)
    return row


def _expense_row(item=None, qty=1, price=100, **extra):
    item = item or _item(item_type="service")
    from beeone_app.tests.factories.finance import make_income_expense_item

    expense = extra.pop("income_expense_item", None) or make_income_expense_item().name
    row = {"expense_item": item.name, "income_expense_item": expense, "qty": qty, "price": price,
        "amount": round(qty * price, 2), "vat_rate": item.vat_rate}
    row.update(extra)
    return row


def _asset_row(asset=None, amount=500, **extra):
    from beeone_app.tests.factories.assets import make_fixed_asset

    row = {"asset": (asset or make_fixed_asset()).name, "amount": amount, "vat_rate": _vat_rate()}
    row.update(extra)
    return row


def _receipt(**values):
    """A receipt that is saved (not posted); the rows of the other tables are given by keywords."""
    from beeone_app.tests.factories.purchases import make_purchase_receipt

    _settings()
    values.setdefault("inventory", [_stock_row(_item())])
    return make_purchase_receipt(**values)


class TestPurchaseReceiptTables(HiveFirmTestCase):
    def test_tables_exist_with_the_docs_columns(self):
        meta = frappe.get_meta(DOCTYPE)
        for table, child, columns in (
            ("expenses", "Purchase Receipt Expense",
                {"expense_item", "income_expense_item", "qty", "price", "amount", "vat_rate", "vat_amount", "total", "content"}),
            ("assets", "Purchase Receipt Asset", {"asset", "amount", "vat_rate", "vat_amount", "total", "content"}),
            ("serial_numbers", "Purchase Receipt Serial Number", {"inventory_row", "serial_text", "warranty_until"}),
        ):
            self.assertEqual(meta.get_field(table).options, child)
            self.assertTrue(columns <= {f.fieldname for f in frappe.get_meta(child).fields}, table)

    def test_totals_sum_the_three_tables(self):
        doc = _receipt(expenses=[_expense_row(price=100)], assets=[_asset_row(amount=500)])
        # stock 2 × 10 + 20 % ; expense 100 + 20 % ; asset 500 + 20 %
        self.assertEqual(doc.document_amount, 24 + 120 + 600)
        self.assertEqual(doc.vat_amount, 4 + 20 + 100)
        self.assertEqual([r.idx for r in doc.expenses], [1])

    def test_server_recounts_the_sums(self):
        doc = _receipt(document_amount=1, vat_amount=1)
        self.assertEqual(doc.document_amount, 24)

    def test_server_recounts_a_wrong_vat_of_the_row(self):
        item = _item()
        doc = _receipt(inventory=[_stock_row(item, vat_amount=9, total=29)])
        self.assertEqual((doc.inventory[0].vat_amount, doc.inventory[0].total), (4, 24))


class TestPurchaseReceiptSaveChecks(HiveFirmTestCase):
    def assertRejected(self, message, **values):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _receipt(**values)
        self.assertIn(message, str(ctx.exception))

    def test_required_header_field(self):
        self.assertRejected("Не заповнено поле „Номер накладної постачальника“", supplier_number=None)

    def test_service_not_allowed_in_inventory(self):
        service = _item(item_type="service")
        self.assertRejected(f"Номенклатура „{service.item_name}“ (рядок 1) не може бути в надходженні",
            inventory=[_stock_row(service)])

    def test_expense_item_must_be_a_service(self):
        item = _item()
        self.assertRejected(f"Номенклатура „{item.item_name}“ (рядок 1) не є послугою",
            expenses=[_expense_row(item)])

    def test_expense_row_requires_expense_article(self):
        row = _expense_row()
        row["income_expense_item"] = None
        self.assertRejected("Вкажіть статтю витрат у рядку 1", expenses=[row])

    def test_expense_row_requires_service(self):
        row = _expense_row()
        row["expense_item"] = None
        self.assertRejected("Не заповнено послугу в рядку 1", expenses=[row])

    def test_contract_of_another_kind(self):
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

        _settings()
        organization, counterparty = make_organization().name, make_counterparty().name
        contract = make_counterparty_contract(counterparty=counterparty, organization=organization,
            contract_kind="with_customer", settlement_currency=make_currency("UAH").name)
        self.assertRejected("не підходить для виду операції „Від постачальника“", organization=organization,
            counterparty=counterparty, contract=contract.name)

    def test_unit_of_another_item(self):
        item, other = _item(), _item()
        self.assertRejected(f"Одиниця „{other.stock_uom}“ не належить номенклатурі „{item.item_name}“ (рядок 1)",
            inventory=[_stock_row(item, uom=other.stock_uom)])

    def test_batch_of_another_item(self):
        from beeone_app.tests.factories.products import make_item_batch

        item, other = _item(use_batches=1), _item(use_batches=1)
        batch = make_item_batch(item=other.name)
        self.assertRejected(f"не належить номенклатурі „{item.item_name}“ (рядок 1)",
            inventory=[_stock_row(item, batch=batch.name)])

    def test_supplier_order_of_another_supplier(self):
        from beeone_app.tests.factories.purchases import make_supplier_order

        _settings()
        order = make_supplier_order()
        self.assertRejected(f"Замовлення „{order.name}“ належить іншому контрагенту або організації",
            supplier_order=order.name)

    def test_tables_unavailable_for_commission(self):
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

        _settings(use_commission_in=1)
        organization, counterparty = make_organization().name, make_counterparty().name
        contract = make_counterparty_contract(counterparty=counterparty, organization=organization,
            contract_kind="with_consignor", settlement_currency=make_currency("UAH").name)
        self.assertRejected("Для виду „Прийом на комісію“ ТЧ „Витрати“ недоступна", operation_kind="commission_receipt",
            organization=organization, counterparty=counterparty, contract=contract.name, expenses=[_expense_row()])

    def test_serial_row_of_an_item_without_serial_accounting(self):
        item = _item()
        self.assertRejected(f"Номенклатура „{item.item_name}“ (рядок 1) без серійного обліку",
            inventory=[_stock_row(item)], serial_numbers=[{"inventory_row": 1, "serial_text": "S1"}])

    def test_serial_number_repeated_in_the_document(self):
        item = _item(use_serial_numbers=1)
        self.assertRejected("Серійний номер „S1“ повторюється в документі", inventory=[_stock_row(item, qty=2)],
            serial_numbers=[{"inventory_row": 1, "serial_text": "S1"}, {"inventory_row": 1, "serial_text": "S1"}])


class TestPurchaseReceiptPostChecks(HiveFirmTestCase):
    def assertPostRejected(self, message, **values):
        doc = _receipt(**values)
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.submit()
        self.assertIn(message, str(ctx.exception))

    def test_post_requires_rows(self):
        self.assertPostRejected("Не заповнено список „Запаси“", inventory=[])

    def test_post_qty_positive(self):
        self.assertPostRejected("Не заповнено колонку „Кількість“ у рядку 1", inventory=[_stock_row(_item(), qty=0, price=0)])

    def test_post_asset_duplicate(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset()
        self.assertPostRejected(f"Майно „{asset.title}“ уже є в рядку 1",
            assets=[_asset_row(asset), _asset_row(asset)])

    def test_post_asset_amount_positive(self):
        self.assertPostRejected("Вкажіть вартість майна в рядку 1", assets=[_asset_row(amount=0)])

    def test_post_serial_count_must_match(self):
        item = _item(use_serial_numbers=1)
        _settings(use_serial_numbers=1)
        self.assertPostRejected(f"Для „{item.item_name}“ (рядок 1) введено 1 серійних номерів із 2",
            inventory=[_stock_row(item, qty=2)], serial_numbers=[{"inventory_row": 1, "serial_text": "S1"}])

    def test_post_supplier_date_not_after_the_document(self):
        self.assertPostRejected("Дата накладної постачальника не може бути пізніше дати документа",
            supplier_date="2026-07-01")

    def test_post_zero_price_is_a_warning(self):
        frappe.local.message_log = []
        doc = _receipt(inventory=[_stock_row(_item(), price=0)])
        doc.submit()
        self.assertIn("У рядку 1 не вказано ціну", "\n".join(str(m) for m in frappe.local.message_log))


class TestPurchaseReceiptPosting(HiveFirmTestCase):
    def rows(self, register, doc):
        return frappe.get_all(register, filters={"registrar_type": DOCTYPE, "registrar": doc.name}, fields=["*"])

    def test_movements_of_all_the_tables(self):
        item = _item(use_serial_numbers=1)
        _settings(use_serial_numbers=1)
        doc = _receipt(inventory=[_stock_row(item, qty=2)], expenses=[_expense_row(price=100)], assets=[_asset_row(amount=500)],
            serial_numbers=[{"inventory_row": 1, "serial_text": "SN-1"}, {"inventory_row": 1, "serial_text": "SN-2"}])
        doc.submit()
        stock = self.rows("Stock", doc)
        self.assertEqual((sum(r.qty for r in stock), sum(r.amount for r in stock)), (2, 20))
        purchases = self.rows("Purchases Register", doc)
        self.assertEqual(sorted(r.amount for r in purchases), [20, 100])
        self.assertEqual(sum(r.amount for r in self.rows("Supplier Settlements", doc)), doc.document_amount)
        self.assertEqual([r.expense for r in self.rows("Income Expense", doc)], [100])
        self.assertEqual(len(self.rows("Serial Numbers Stock", doc)), 2)
        self.assertEqual(frappe.db.count("Serial Number", {"item": item.name}), 2)

    def test_unposting_removes_the_movements(self):
        doc = _receipt()
        doc.submit()
        doc.cancel()
        self.assertEqual(self.rows("Stock", doc), [])
        self.assertEqual(self.rows("Supplier Settlements", doc), [])

    def test_unposting_refused_when_stock_is_used(self):
        from unittest import mock

        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

        movements = {"Stock": [{"organization": "O", "warehouse": "W", "item": "I", "item_variant": None, "batch": None}]}
        with mock.patch.object(checks.frappe.db, "sql", return_value=[[-1]]):
            with self.assertRaises(frappe.ValidationError) as ctx:
                checks.check_not_used(movements)
        self.assertIn("Запаси за документом уже використано", str(ctx.exception))
        with mock.patch.object(checks.frappe.db, "sql", return_value=[[0]]):
            checks.check_not_used(movements)


class TestSupplierOrderAlgorithms(HiveFirmTestCase):
    def _order(self, **values):
        from beeone_app.tests.factories.purchases import make_supplier_order

        _settings()
        return make_supplier_order(**values)

    def test_a2z_row_amounts_and_totals(self):
        item = _item()
        order = self._order(inventory=[_stock_row(item, qty=3, price=7.5)])
        row = order.inventory[0]
        self.assertEqual((row.amount, row.vat_amount, row.total), (22.5, 4.5, 27.0))
        self.assertEqual((order.document_amount, order.vat_amount), (27.0, 4.5))

    def test_a2z_price_includes_vat(self):
        item = _item()
        order = self._order(amount_includes_vat=1, inventory=[_stock_row(item, qty=1, price=120, vat_amount=0, total=0)])
        row = order.inventory[0]
        self.assertEqual((row.amount, row.vat_amount, row.total), (120, 20, 120))

    def test_a4z_calendar_percent_and_rounding(self):
        order = self._order(use_payment_calendar=1, inventory=[_stock_row(_item(), qty=1, price=10)],
            payment_calendar=[{"payment_date": "2026-06-20", "payment_percent": 33.33},
                {"payment_date": "2026-06-25", "payment_percent": 66.67}])
        self.assertEqual(sum(r.payment_amount for r in order.payment_calendar), order.document_amount)

    def test_a4z_calendar_percent_must_be_100_on_post(self):
        order = self._order(use_payment_calendar=1, inventory=[_stock_row(_item(), qty=1, price=10)],
            payment_calendar=[{"payment_date": "2026-06-20", "payment_percent": 40}])
        with self.assertRaises(frappe.ValidationError) as ctx:
            order.submit()
        self.assertIn("Сума відсотків оплати має дорівнювати 100 %", str(ctx.exception))

    def test_a1z_last_purchase_price_of_the_supplier(self):
        from beeone_app.purchases import pricing

        item = _item()
        receipt = _receipt(inventory=[_stock_row(item, qty=2, price=15)], posting_date="2026-06-10", supplier_date="2026-06-10")
        receipt.submit()
        order = frappe.new_doc("Supplier Order")
        order.update({"counterparty": receipt.counterparty, "currency": receipt.currency, "posting_date": "2026-06-20",
            "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable"})
        price, warning = pricing.price_for_row(order, frappe._dict(item=item.name, conversion_factor=1, vat_rate=item.vat_rate))
        self.assertEqual(price, 15.0)
        self.assertIsNone(warning)
        # a date before the purchase: no price, not an error
        order.posting_date = "2026-06-01"
        self.assertEqual(pricing.price_for_row(order, frappe._dict(item=item.name, conversion_factor=1, vat_rate=item.vat_rate))[0], 0.0)

    def test_a1z_supplier_price_register_wins(self):
        from beeone_app.purchases import pricing
        from beeone_app.tests.factories.pricing import make_counterparty_item_price, make_counterparty_price_type

        _settings()
        item = _item()
        price_type = make_counterparty_price_type(currency=frappe.db.get_single_value("BeeOne Settings", "accounting_currency"))
        make_counterparty_item_price(counterparty_price_type=price_type.name, item=item.name, price=33, period="2026-06-01 00:00:00")
        doc = frappe.new_doc("Purchase Receipt")
        doc.update({"counterparty": price_type.counterparty, "counterparty_price_type": price_type.name,
            "currency": price_type.currency, "posting_date": "2026-06-15", "exchange_rate": 1, "exchange_multiplicity": 1,
            "vat_taxation": "taxable"})
        self.assertEqual(pricing.price_for_row(doc, frappe._dict(item=item.name, conversion_factor=1, vat_rate=item.vat_rate))[0], 33.0)


class TestFillByOrder(HiveFirmTestCase):
    """А6з: the rows of the order by the balance of the register «Замовлення постачальникам»."""

    def test_remainder_of_the_order_after_a_partial_receipt(self):
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis import make_from_supplier_order
        from beeone_app.tests.factories.purchases import make_supplier_order

        _settings()
        item = _item()
        order = make_supplier_order(inventory=[_stock_row(item, qty=10, price=5)])
        order.submit()
        draft = make_from_supplier_order(order.name)
        row = draft.inventory[0]
        self.assertEqual((row.qty, row.price, row.row_supplier_order), (10, 5, order.name))
        self.assertEqual(draft.warehouse, order.receipt_warehouse)
        self.assertEqual(draft.document_amount, order.document_amount)
        draft.supplier_number, draft.supplier_date = "N-1", "2026-06-14"
        draft.posting_date = "2026-06-15"
        draft.insert(ignore_permissions=True)
        draft.inventory[0].qty = 4
        from beeone_app.purchases import pricing

        pricing.recalc_row(draft, draft.inventory[0])
        draft.save()
        draft.submit()
        again = make_from_supplier_order(order.name)
        self.assertEqual(again.inventory[0].qty, 6)

    def test_order_fully_received_has_no_remainder(self):
        from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis import make_from_supplier_order
        from beeone_app.tests.factories.purchases import make_supplier_order

        _settings()
        order = make_supplier_order()
        order.submit()
        draft = make_from_supplier_order(order.name)
        draft.update({"supplier_number": "N-2", "supplier_date": "2026-06-14", "posting_date": "2026-06-15"})
        draft.insert(ignore_permissions=True)
        draft.submit()
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_from_supplier_order(order.name)
        self.assertIn(f"За замовленням „{order.name}“ немає неотриманого залишку", str(ctx.exception))


class TestFillByCustomerOrder(HiveFirmTestCase):
    """А5з: the need = qty − reserve − expected receipts under the register «Замовлення постачальникам», stock rows only."""

    def need(self, expected, rows):
        from unittest import mock

        from beeone_app.purchases.doctype.supplier_order import supplier_order_basis as basis

        order = frappe._dict(name="CO-1", inventory=[frappe._dict(r) for r in rows])
        with mock.patch.object(basis, "_expected", return_value=basis.Decimal(expected)), mock.patch.object(
            basis, "_default_supplier", return_value="SUP"
        ), mock.patch.object(basis.frappe.db, "get_value", return_value="stock"):
            return [(row.item, float(short), supplier) for row, short, supplier in basis.need_rows(order)]

    def test_shortage_after_reserve_and_expected_receipts(self):
        rows = [{"item": "I1", "qty": 10, "reserve": 3, "conversion_factor": 1}]
        self.assertEqual(self.need(0, rows), [("I1", 7.0, "SUP")])
        self.assertEqual(self.need(2, rows), [("I1", 5.0, "SUP")])

    def test_no_row_when_covered(self):
        self.assertEqual(self.need(9, [{"item": "I1", "qty": 10, "reserve": 3, "conversion_factor": 1}]), [])

    def test_expected_receipts_cover_the_rows_one_after_another(self):
        rows = [{"item": "I1", "qty": 4, "reserve": 0, "conversion_factor": 1}] * 2
        self.assertEqual(self.need(5, rows), [("I1", 3.0, "SUP")])


class TestMoveServiceRowsPatch(HiveFirmTestCase):
    """The patch moves the service rows of «Запаси» (written before the table «Витрати» existed) into «Витрати»."""

    def _legacy_receipt(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        article = frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"}, "name") or make_income_expense_item(
            predefined_id="other_expenses"
        ).name
        stock, service = _item(), _item(item_type="service")
        doc = _receipt(inventory=[_stock_row(stock, qty=2, price=10)])
        row = _stock_row(service, qty=3, price=50)
        frappe.get_doc({"doctype": "Purchase Receipt Item", "parent": doc.name, "parenttype": "Purchase Receipt",
            "parentfield": "inventory", "idx": 2, "name": frappe.generate_hash(length=10), **row, "content": "доставка"}).db_insert()
        return doc, stock, service, article

    def test_rows_move_and_the_patch_is_idempotent(self):
        from beeone_app.purchases.patches import move_service_rows_to_expenses as patch

        doc, stock, service, article = self._legacy_receipt()
        patch.execute()
        doc.reload()
        self.assertEqual([r.item for r in doc.inventory], [stock.name])
        self.assertEqual([r.idx for r in doc.inventory], [1])
        moved = doc.expenses[0]
        self.assertEqual((moved.expense_item, moved.income_expense_item, moved.qty, moved.price, moved.total, moved.content),
            (service.name, article, 3, 50, 180, "доставка"))
        patch.execute()
        doc.reload()
        self.assertEqual((len(doc.inventory), len(doc.expenses)), (1, 1))

    def test_moved_document_saves_with_the_new_checks(self):
        from beeone_app.purchases.patches import move_service_rows_to_expenses as patch

        doc, *_rest = self._legacy_receipt()
        patch.execute()
        doc.reload()
        doc.save()
        self.assertEqual(doc.document_amount, 24 + 180)
