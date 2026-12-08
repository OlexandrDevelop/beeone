# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-024: Customer Order — «Запаси»: choice of the item, variant, batch, unit, reserve, content.

Source of truth is docs/продажі/замовлення-покупця.md (section «Поведінка полів › ТЧ «Запаси»»: Номенклатура,
Характеристика, Партія, Одиниця виміру і Коефіцієнт, Резерв, Зміст) with docs/номенклатура/*.md.
Where the task text differs from the docs, the tests follow the docs:
- the task says «позначена на видалення»; for Item, Item Variant and Item Batch the docs call the mark `disabled`
  (docs/номенклатура/номенклатура.md, table of fields), so «marked» means `disabled = 1`;
- «Без ПДВ» is the VAT Rate (predefined; the test creates it when the stack has none) with `vat_kind = exempt` (docs/номенклатура/ставки-пдв.md);
- `reserve_warehouse` is a header field of the order (docs «Склад резерву»), not a column of the row;
  the main warehouse of the user is `User Default.warehouse` (docs/компанія/налаштування-користувачів.md).

Deferred without stubs, because the object the check needs does not exist yet:
- `test_item_select_uses_document_discount` (`current_discount_percent`, PRD-021);
- `test_fill_reserve_min_of_qty_and_free`, `test_auto_reserve_new_row` (`free_balance` of the warehouse module).
"""

import frappe

from beeone_app.core import api
from beeone_app.tests import forms as test_forms
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Customer Order"


def _make_order(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order is missing") from exc
    return make_customer_order(**values)


def _order(rows, **values):
    return _make_order(inventory=rows, **values)


def _uom(**values):
    from beeone_app.tests.factories.products import make_uom

    return make_uom(**values)


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(item_name=values.pop("item_name", f"Стіл {make_tag(6)}"), **values)


def _price_type():
    from beeone_app.tests.factories.company import make_currency
    from beeone_app.tests.factories.pricing import make_price_type

    return make_price_type(currency=make_currency("UAH").name, amount_includes_vat=0, title=f"Роздрібна {make_tag(6)}")


def _set_price(item, price_type, price, item_variant=None):
    from beeone_app.tests.factories.pricing import make_item_price

    values = {"item": item.name, "price_type": price_type.name, "price": price, "period": "2026-01-01 00:00:00"}
    if item_variant:
        values["item_variant"] = item_variant
    return make_item_price(**values)


def _line(item, qty=1, price=100, **extra):
    """A row of «Запаси» with the amounts of A2 (no discount) in the own unit of the item."""
    rate = frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0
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
        "vat_rate": item.vat_rate,
        "vat_amount": vat_amount,
        "total": round(amount + vat_amount, 2),
    }
    row.update(extra)
    return row


def _changed(doc, row, fieldname, value):
    """What the form does: the user sets a column of a row, the server runs the «При зміні» handlers."""
    row.set(fieldname, value)
    return api.field_changed(doc, f"inventory.{fieldname}", row_name=row.name)


def _error_text(case, values):
    """Insert an order with the given values; return the text of the validation error."""
    with case.assertRaises(frappe.ValidationError) as ctx:
        _make_order(**values)
    return str(ctx.exception)


def _vat_exempt():
    from beeone_app.tests.factories.products import make_vat_rate

    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    return name or make_vat_rate(vat_kind="exempt", vat_name="Без ПДВ", rate=0).name


class TestPrd024CustomerOrderItemRow(BeeOneTestCase):
    # ---------------------------------------------------------------- item: on change

    def test_item_select_fills_row(self):
        price_type = _price_type()
        new_item = _item(item_name=f"Стіл {make_tag(6)}")
        _set_price(new_item, price_type, 100)
        doc = _make_order(price_type=price_type.name)
        row = doc.inventory[0]
        row.qty = 0
        row.content = "Старий зміст"
        _changed(doc, row, "item", new_item.name)
        self.assertEqual(row.uom, new_item.stock_uom)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertEqual(float(row.conversion_factor), 1)
        self.assertEqual(float(row.qty), 1)
        rate = frappe.db.get_value("VAT Rate", new_item.vat_rate, "rate")
        self.assertEqual(row.vat_rate, new_item.vat_rate)
        self.assertEqual(float(rate), 20)
        self.assertAlmostEqual(float(row.price), 100.00, places=2)
        self.assertAlmostEqual(float(row.amount), 100.00, places=2)
        self.assertFalse(row.content)
        self.assertAlmostEqual(float(doc.document_amount), 120.00, places=2)

    def test_item_select_keeps_nonzero_qty(self):
        new_item = _item()
        doc = _make_order()
        row = doc.inventory[0]
        row.qty = 4
        _changed(doc, row, "item", new_item.name)
        self.assertEqual(float(row.qty), 4)

    def test_item_change_clears_foreign_variant_and_batch(self):
        from beeone_app.tests.factories.products import make_item_batch, make_item_variant

        old_item = _item(use_variants=1, use_batches=1)
        variant = make_item_variant(item=old_item.name, variant_name=f"Червоний {make_tag(6)}")
        batch = make_item_batch(item=old_item.name)
        doc = _order([_line(old_item, item_variant=variant.name, batch=batch.name)])
        row = doc.inventory[0]
        new_item = _item(use_variants=1, use_batches=1)
        _changed(doc, row, "item", new_item.name)
        self.assertFalse(row.item_variant)
        self.assertFalse(row.batch)

        own_variant = make_item_variant(item=new_item.name, variant_name=f"Синій {make_tag(6)}")
        own_batch = make_item_batch(item=new_item.name)
        row.item_variant = own_variant.name
        row.batch = own_batch.name
        again_item = new_item
        _changed(doc, row, "item", again_item.name)
        self.assertEqual(row.item_variant, own_variant.name)
        self.assertFalse(row.batch)

    def test_item_select_not_taxable_vat_rate(self):
        new_item = _item()
        doc = _make_order()
        doc.vat_taxation = "not_taxable"
        row = doc.inventory[0]
        self.assertNotEqual(row.vat_rate, _vat_exempt())
        _changed(doc, row, "item", new_item.name)
        self.assertEqual(row.vat_rate, _vat_exempt())
        self.assertEqual(float(row.vat_amount), 0)

    def test_item_change_clears_content(self):
        new_item = _item()
        doc = _make_order()
        row = doc.inventory[0]
        row.content = "Монтаж"
        _changed(doc, row, "item", new_item.name)
        self.assertFalse(row.content)

    def test_item_choice_rejects_group_and_marked(self):
        from beeone_app.tests.factories.products import make_item

        group = make_item(item_name=f"Меблі {make_tag(6)}", is_group=1)
        text = _error_text(self, {"inventory": [_line(group)]})
        self.assertIn(f"Не можна вибрати групу „{group.name}“", text)

        marked = _item()
        frappe.db.set_value("Item", marked.name, "disabled", 1)
        text = _error_text(self, {"inventory": [_line(marked)]})
        self.assertIn("позначено на видалення", text)

        work = _item(item_name=f"Монтаж {make_tag(6)}", item_type="work")
        text = _error_text(self, {"inventory": [_line(work)]})
        self.assertIn(f"Номенклатура „{work.item_name}“ (рядок 1) не підходить для замовлення на продаж", text)

    def test_item_choice_accepts_stock_and_service(self):
        # T-2755: the goods in «Товари», the services in «Послуги»
        service = _item(item_name=f"Доставка {make_tag(6)}", item_type="service")
        doc = _order([_line(_item())], services=[_line(service)])
        self.assertEqual((len(doc.inventory), len(doc.services)), (1, 1))

    # ---------------------------------------------------------------- variant

    def test_variant_change_reprices(self):
        from beeone_app.tests.factories.products import make_item_variant

        price_type = _price_type()
        item = _item(use_variants=1)
        variant = make_item_variant(item=item.name, variant_name=f"Червоний {make_tag(6)}")
        _set_price(item, price_type, 100)
        _set_price(item, price_type, 120, item_variant=variant.name)
        doc = _order([_line(item, qty=2)], price_type=price_type.name)
        row = doc.inventory[0]
        _changed(doc, row, "item_variant", variant.name)
        self.assertAlmostEqual(float(row.price), 120.00, places=2)
        self.assertAlmostEqual(float(row.amount), 240.00, places=2)
        self.assertAlmostEqual(float(row.vat_amount), 48.00, places=2)
        self.assertAlmostEqual(float(doc.document_amount), 288.00, places=2)

    def test_variant_of_foreign_item_rejected(self):
        from beeone_app.tests.factories.products import make_item_variant

        item = _item(use_variants=1)
        variant = make_item_variant(item=_item(use_variants=1).name, variant_name=f"Червоний {make_tag(6)}")
        text = _error_text(self, {"inventory": [_line(item, item_variant=variant.name)]})
        self.assertIn(
            f"Характеристика „{variant.variant_name}“ не належить номенклатурі „{item.item_name}“ (рядок 1)", text
        )

    def test_variant_of_item_category_accepted(self):
        from beeone_app.tests.factories.products import make_item_category, make_item_variant

        category = make_item_category(use_variants=1)
        item = _item(use_variants=1, category=category.name)
        variant = make_item_variant(item_category=category.name, variant_name=f"Категорійний {make_tag(6)}")
        doc = _order([_line(item, item_variant=variant.name)])
        self.assertEqual(doc.inventory[0].item_variant, variant.name)

    # ---------------------------------------------------------------- batch

    def test_batch_of_foreign_item_rejected(self):
        from beeone_app.tests.factories.products import make_item_batch

        item = _item(use_batches=1)
        batch = make_item_batch(item=_item(use_batches=1).name)
        text = _error_text(self, {"inventory": [_line(item, batch=batch.name)]})
        self.assertIn(f"Партія „{batch.batch_no}“ не належить номенклатурі „{item.item_name}“ (рядок 1)", text)

    def test_batch_of_the_item_accepted(self):
        from beeone_app.tests.factories.products import make_item_batch

        item = _item(use_batches=1)
        batch = make_item_batch(item=item.name)
        doc = _order([_line(item, batch=batch.name)])
        self.assertEqual(doc.inventory[0].batch, batch.name)

    # ---------------------------------------------------------------- unit

    def test_uom_change_scales_price_and_reserve(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        doc = _order([_line(item, qty=30, price=100, reserve=24)])
        row = doc.inventory[0]
        row.uom_doctype = "Item UOM"
        _changed(doc, row, "uom", box.name)
        self.assertEqual(float(row.conversion_factor), 12)
        self.assertAlmostEqual(float(row.price), 1200.00, places=2)
        self.assertAlmostEqual(float(row.reserve), 2, places=3)
        self.assertAlmostEqual(float(row.amount), 36000.00, places=2)

    def test_uom_change_zero_price_uses_a1(self):
        from beeone_app.tests.factories.products import make_item_uom

        price_type = _price_type()
        item = _item()
        _set_price(item, price_type, 10)
        box = make_item_uom(item=item.name, conversion_factor=12)
        doc = _order([_line(item, price=0)], price_type=price_type.name)
        row = doc.inventory[0]
        row.uom_doctype = "Item UOM"
        _changed(doc, row, "uom", box.name)
        self.assertAlmostEqual(float(row.price), 120.00, places=2)

    def test_uom_of_other_item_rejected(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item(item_name=f"Стіл {make_tag(6)}")
        foreign_unit = _uom(uom_name=f"Коробка {make_tag(6)}")
        foreign = make_item_uom(item=_item().name, uom=foreign_unit.name, conversion_factor=12)
        values = {"inventory": [_line(item, uom_doctype="Item UOM", uom=foreign.name, conversion_factor=12)]}
        text = _error_text(self, values)
        self.assertIn(f"Одиниця „{foreign_unit.uom_name}“ не належить номенклатурі „{item.item_name}“ (рядок 1)", text)

    def test_uom_of_the_item_accepted(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        own = make_item_uom(item=item.name, conversion_factor=12)
        doc = _order([_line(item), _line(item, uom_doctype="Item UOM", uom=own.name, conversion_factor=12)])
        self.assertEqual(doc.inventory[0].uom, item.stock_uom)
        self.assertEqual(doc.inventory[1].uom, own.name)

    def test_uom_factor_rewritten_by_server(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        doc = _order([_line(item, uom_doctype="Item UOM", uom=box.name, conversion_factor=99)])
        self.assertEqual(float(doc.inventory[0].conversion_factor), 12)
        self.assertEqual(float(frappe.get_doc(DOCTYPE, doc.name).inventory[0].conversion_factor), 12)

    def test_piece_uom_requires_integer_qty(self):
        piece = _uom(is_integer=1)
        weight = _uom(is_integer=0)
        item_piece = _item(stock_uom=piece.name)
        item_weight = _item(stock_uom=weight.name)
        text = _error_text(self, {"inventory": [_line(item_piece, qty=1.5)]})
        self.assertIn("Кількість у рядку 1 має бути цілою", text)
        doc = _order([_line(item_weight, qty=1.5)])
        self.assertEqual(float(doc.inventory[0].qty), 1.5)

    # ---------------------------------------------------------------- reserve

    def test_reserve_over_qty_rejected(self):
        text = _error_text(self, {"inventory": [_line(_item(), qty=2, reserve=3)]})
        self.assertIn("Резерв у рядку 1 перевищує кількість", text)

    def test_reserve_within_qty_accepted(self):
        doc = _order([_line(_item(), qty=2, reserve=2)])
        self.assertEqual(float(doc.inventory[0].reserve), 2)

    def test_reserve_sets_default_warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit, make_user_default

        warehouse = make_business_unit()
        user = frappe.session.user
        if frappe.db.exists("User Default", {"user": user}):
            frappe.db.set_value("User Default", {"user": user}, "warehouse", warehouse.name)
        else:
            make_user_default(user=user, warehouse=warehouse.name)
        doc = _order([_line(_item(), qty=3)])
        self.assertFalse(doc.reserve_warehouse)
        row = doc.inventory[0]
        _changed(doc, row, "reserve", 1)
        self.assertEqual(doc.reserve_warehouse, warehouse.name)

    def test_reserve_keeps_existing_warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit

        own = make_business_unit()
        doc = _order([_line(_item(), qty=3)], reserve_warehouse=own.name)
        _changed(doc, doc.inventory[0], "reserve", 1)
        self.assertEqual(doc.reserve_warehouse, own.name)

    def test_copy_resets_reserve(self):
        doc = _order([_line(_item(), qty=3, reserve=2), _line(_item(), qty=4, reserve=4)])
        copied = test_forms.copy(doc)
        rows = copied.inventory if hasattr(copied, "inventory") else copied["inventory"]
        self.assertEqual(len(rows), 2)
        for row in rows:
            value = row.get("reserve") if hasattr(row, "get") else row.reserve
            self.assertEqual(float(value or 0), 0)

    # ---------------------------------------------------------------- content

    def test_content_available_for_goods(self):
        doc = _order([_line(_item(), content="Для кухні")])
        self.assertEqual(doc.inventory[0].content, "Для кухні")
        self.assertEqual(frappe.get_doc(DOCTYPE, doc.name).inventory[0].content, "Для кухні")
