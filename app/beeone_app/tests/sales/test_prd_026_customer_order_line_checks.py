# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-026: Customer Order — server checks of the rows of «Запаси» on save (ranges, amount, VAT, price).

Source of truth is docs/продажі/замовлення-покупця.md (section «Поведінка полів › ТЧ «Запаси»»: Ціна, % знижки,
Сума знижки, Сума, Ставка ПДВ, Сума ПДВ, Всього; «Перевірки при записі і проведенні») with
docs/номенклатура/ставки-пдв.md. Where the task text differs from the docs:
- the docs check `vat_rate` filled «при проведенні», the task says on save; `vat_rate` is a mandatory column of the
  child table, so an empty rate is rejected on save by the platform. The task gives no text for it, so the test
  asserts only the rejection (it is green before the work: it guards the contract);
- the VAT tolerance is document-wide (docs: «0,01 × кількість рядків»): the sum of the deviations of the rows may not
  exceed 0,01 per row of the table; one row of a single-row document may deviate by 0,01 only;
- the checks run in the order of the task list (price, percent, discount sum, amount, VAT): the first failed one is raised;
- the money is compared in Decimal: a difference of 0,01 (199,99 against 200,00) is accepted, which a float comparison
  (200 − 199.99 = 0.0100000000000193) would reject.

Deferred without stubs: the check 9 («ті самі функції pricing.py») is not a behaviour; the arithmetic below is
compared with the contract values of A2.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Customer Order"
OPERATION_SALE = "Замовлення на продаж"
OPERATION_WORK_ORDER = "Замовлення-наряд"


def _make_order(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order is missing") from exc
    return make_customer_order(**values)


def _item():
    from beeone_app.tests.factories.products import make_item

    return make_item()


def _vat_rate(rate=20.0):
    from beeone_app.tests.factories.products import make_vat_rate

    existing = frappe.db.get_value("VAT Rate", {"rate": rate, "vat_kind": "taxable", "disabled": 0}, "name")
    return frappe.get_doc("VAT Rate", existing) if existing else make_vat_rate(rate=rate)


def _vat_exempt():
    from beeone_app.tests.factories.products import make_vat_rate

    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    return name or make_vat_rate(vat_kind="exempt", vat_name="Без ПДВ", rate=0).name


def _row(item, qty=2, price=100, vat_rate=None, **extra):
    """A row of «Запаси» with the amounts of A2 for a VAT rate of 20 % on top of the amount; `extra` overrides columns."""
    vat_rate = vat_rate or _vat_rate(20.0).name
    rate = frappe.db.get_value("VAT Rate", vat_rate, "rate") or 0
    amount = round(qty * price, 2)
    vat_amount = round(amount * rate / 100, 2)
    row = {
        "item": item.name,
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "price": price,
        "discount_percent": 0,
        "discount_amount": 0,
        "amount": amount,
        "vat_rate": vat_rate,
        "vat_amount": vat_amount,
        "total": round(amount + vat_amount, 2),
    }
    row.update(extra)
    return row


def _order(rows, **values):
    return _make_order(inventory=rows, **values)


class TestPrd026CustomerOrderLineChecks(HiveFirmTestCase):
    def assertRejected(self, rows, message, **values):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _order(rows, **values)
        self.assertIn(message, str(ctx.exception))

    # ---------------------------------------------------------------- price

    def test_negative_price_rejected(self):
        item = _item()
        self.assertRejected(
            [_row(item, qty=1, price=-1, amount=-1, vat_amount=-0.2, total=-1.2)],
            "Ціна в рядку 1 не може бути від'ємною",
        )
        doc = _order([_row(item, qty=1, price=0)])
        self.assertEqual(doc.inventory[0].price, 0)

    def test_negative_price_message_names_the_row(self):
        item = _item()
        rows = [_row(item), _row(item, qty=1, price=-5, amount=-5, vat_amount=-1, total=-6)]
        self.assertRejected(rows, "Ціна в рядку 2 не може бути від'ємною")

    # ---------------------------------------------------------------- percent

    def test_discount_percent_range(self):
        item = _item()
        # ±100 %: the amount follows A2 (100 % → 0, −100 % → double)
        full = _row(item, discount_percent=100, discount_amount=200, amount=0, vat_amount=0, total=0)
        self.assertEqual(_order([full]).inventory[0].discount_percent, 100)
        markup = _row(item, discount_percent=-100, discount_amount=-200, amount=400, vat_amount=80, total=480)
        self.assertEqual(_order([markup]).inventory[0].discount_percent, -100)
        message = "Відсоток знижки в рядку 1 поза діапазоном від −100 до 100"
        self.assertRejected([_row(item, discount_percent=100.01)], message)
        self.assertRejected([_row(item, discount_percent=-100.01)], message)

    # ---------------------------------------------------------------- discount amount

    def test_discount_amount_over_line_sum(self):
        item = _item()
        over = _row(item, discount_amount=200.01, amount=-0.01, vat_amount=0, total=-0.01)
        self.assertRejected([over], "Сума знижки в рядку 1 перевищує суму рядка")
        edge = _row(item, discount_percent=100, discount_amount=200, amount=0, vat_amount=0, total=0)
        self.assertEqual(_order([edge]).inventory[0].discount_amount, 200)

    # ---------------------------------------------------------------- amount

    def test_amount_mismatch_rejected(self):
        item = _item()
        message = "Сума в рядку 1 не відповідає кількості, ціні й знижці"
        self.assertRejected([_row(item, amount=150, vat_amount=30, total=180)], message)
        # a difference of exactly 0,01 is accepted (Decimal, not float)
        doc = _order([_row(item, amount=199.99, vat_amount=40, total=239.99)])
        self.assertTrue(doc.name)

    def test_amount_mismatch_with_discount_rejected(self):
        item = _item()
        # 2 × 100 − 20 = 180; the discount is not taken into account in the sent amount
        row = _row(item, discount_percent=10, discount_amount=20, amount=200, vat_amount=40, total=240)
        self.assertRejected([row], "Сума в рядку 1 не відповідає кількості, ціні й знижці")

    def test_amount_within_tolerance_recomputed(self):
        item = _item()
        doc = _order([_row(item, amount=199.995)])
        doc.reload()
        self.assertEqual(doc.inventory[0].amount, 200.00)
        self.assertEqual(doc.inventory[0].total, 240.00)

    # ---------------------------------------------------------------- VAT amount

    def test_vat_amount_tolerance_per_row(self):
        item = _item()
        # one row: calculated VAT 40,00
        doc = _order([_row(item, vat_amount=40.01, total=240.01)])
        self.assertEqual(doc.inventory[0].vat_amount, 40.01)
        message = "Сума ПДВ у рядку 1 не відповідає ставці"
        self.assertRejected([_row(item, vat_amount=40.05, total=240.05)], message)
        self.assertRejected([_row(item, vat_amount=40.02, total=240.02)], message)

    def test_vat_amount_tolerance_per_document(self):
        item = _item()
        message = "Сума ПДВ у рядку 1 не відповідає ставці"
        # 3 rows: the document tolerance is 0,03
        rows = [_row(item, vat_amount=40.03, total=240.03), _row(item), _row(item)]
        doc = _order(rows)
        self.assertEqual(doc.inventory[0].vat_amount, 40.03)
        rows = [_row(item, vat_amount=40.04, total=240.04), _row(item), _row(item)]
        self.assertRejected(rows, message)
        # a deviation of 0,01 in every row stays within 0,03
        rows = [_row(item, vat_amount=40.01, total=240.01) for _ in range(3)]
        self.assertTrue(_order(rows).name)

    def test_vat_amount_uses_rate_from_catalogue(self):
        item = _item()
        rate = _vat_rate(7.0).name
        # 7 % of 200,00 is 14,00
        ok = _row(item, vat_rate=rate, vat_amount=14, total=214)
        self.assertEqual(_order([ok]).inventory[0].vat_amount, 14)
        bad = _row(item, vat_rate=rate, vat_amount=40, total=240)
        self.assertRejected([bad], "Сума ПДВ у рядку 1 не відповідає ставці")

    # ---------------------------------------------------------------- total

    def test_total_recomputed_silently(self):
        item = _item()
        doc = _order([_row(item, total=1)])
        doc.reload()
        row = doc.inventory[0]
        self.assertEqual(row.total, 240.00)
        self.assertEqual(doc.document_amount, 240.00)
        self.assertEqual(doc.vat_amount, 40.00)

    def test_header_totals_follow_rows(self):
        item = _item()
        rows = [_row(item, total=7), _row(item, qty=1, price=50, total=9)]
        doc = _order(rows)
        doc.reload()
        self.assertEqual([row.total for row in doc.inventory], [240.00, 60.00])
        self.assertEqual(doc.document_amount, 300.00)
        self.assertEqual(doc.vat_amount, 50.00)

    # ---------------------------------------------------------------- VAT rate

    def test_vat_rate_required_when_taxable(self):
        item = _item()
        with self.assertRaises(frappe.ValidationError):
            _order([{**_row(item), "vat_rate": None}], vat_taxation="taxable")

    def test_vat_rate_only_zero_when_not_taxable(self):
        item = _item()
        message = "У рядку 1 для документа без ПДВ допускається лише ставка „Без ПДВ“"
        self.assertRejected([_row(item)], message, vat_taxation="not_taxable")
        exempt = _vat_exempt()
        ok = _row(item, vat_rate=exempt, vat_amount=0, total=200)
        doc = _order([ok], vat_taxation="not_taxable")
        self.assertEqual(doc.inventory[0].vat_rate, exempt)

    def test_zero_percent_rate_rejected_when_not_taxable(self):
        item = _item()
        zero = _vat_rate(0.0).name
        row = _row(item, vat_rate=zero, vat_amount=0, total=200)
        self.assertRejected([row], "У рядку 1 для документа без ПДВ допускається лише ставка „Без ПДВ“", vat_taxation="not_taxable")

    # ---------------------------------------------------------------- operation kind

    def test_sale_rejects_work_order_tables(self):
        item = _item()
        work = _row(item)
        work["duration_hours"] = 1
        message = f"Для виду операції „{OPERATION_SALE}“ табличну частину „Роботи і послуги“ не заповнюють"
        self.assertRejected([_row(item)], message, works=[work])

    def test_sale_rejects_materials(self):
        item = _item()
        material = {**_row(item), "source_kind": "own"}
        message = f"Для виду операції „{OPERATION_SALE}“ табличну частину „Матеріали“ не заповнюють"
        self.assertRejected([_row(item)], message, materials=[material])

    def test_work_order_rejects_inventory(self):
        item = _item()
        message = f"Для виду операції „{OPERATION_WORK_ORDER}“ табличну частину „Запаси“ не заповнюють"
        self.assertRejected([_row(item)], message, operation_kind="work_order")

    def test_work_order_without_inventory_is_saved(self):
        doc = _make_order(operation_kind="work_order")
        self.assertEqual(len(doc.inventory), 0)
        self.assertTrue(doc.works)

    # ---------------------------------------------------------------- API insert, update, roles

    def test_checks_apply_to_api_insert(self):
        item = _item()
        valid = _order([_row(item)])
        copy = frappe.copy_doc(valid)
        copy.inventory[0].price = -1
        with self.assertRaises(frappe.ValidationError) as ctx:
            copy.insert(ignore_permissions=True)
        self.assertIn("Ціна в рядку 1 не може бути від'ємною", str(ctx.exception))

    def test_checks_apply_to_save_of_existing_order(self):
        item = _item()
        doc = _order([_row(item)])
        doc.inventory[0].amount = 150
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.save(ignore_permissions=True)
        self.assertIn("Сума в рядку 1 не відповідає кількості, ціні й знижці", str(ctx.exception))

    def test_checks_apply_under_roles(self):
        item = _item()
        valid = _order([_row(item)])
        for role in ("Менеджер з продажу", "Керівник"):
            with self.subTest(role=role), self.as_user([role]):
                copy = frappe.copy_doc(valid)
                copy.inventory[0].discount_percent = 100.01
                with self.assertRaises(frappe.ValidationError) as ctx:
                    copy.insert()
                self.assertIn("Відсоток знижки в рядку 1 поза діапазоном від −100 до 100", str(ctx.exception))
