# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-023: Customer Order — algorithms A1–A3 and the calculating columns of the «Запаси» table.

Source of truth is docs/продажі/замовлення-покупця.md (sections «Підсумки документа», «Алгоритми» А1–А3,
«Поведінка полів › ТЧ «Запаси»») with docs/ціноутворення/ціни-номенклатури.md, види-цін.md, компанія/курси-валют.md.
Where the task text is imprecise, the tests follow the docs:
- `test_a1_rounding_half_up_only_at_end`: «ціна 10,00, k=3 … дає 3,335» cannot be reproduced (10/3 = 3,3333);
  the test uses 6,67 / 2 = 3,335 → 3,34 (a binary float gives 3,33) and 10,00 / 3 / 0,5 → 6,67 (rounding in the
  middle would give 6,66), which are the two sides of docs A1 step 6;
- the price-type currency conversion uses a currency with its own rate on the posting date; the rate of the
  accounting currency is always 1/1 (docs/компанія/курси-валют.md);
- the manual-column functions `recalc_from_amount`, `recalc_from_discount_amount`, `recalc_from_vat_amount`
  are checked through the form entry point `field_changed` (docs: «При зміні» of the columns), because they need
  the document header (`amount_includes_vat`) that their `row`-only signature gets from the parent;
- the right to change prices is checked through the form entry point `field_changed`.
"""

import importlib

import frappe

from beeone_app.core import api
from beeone_app.tests import forms as test_forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

PRICING = "beeone_app.sales.doctype.customer_order.pricing"
DOCTYPE = "Customer Order"
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"


def _pricing():
    try:
        return importlib.import_module(PRICING)
    except ImportError as exc:
        raise AssertionError(f"Module {PRICING} is missing") from exc


def _attr(module, name):
    function = getattr(module, name, None)
    if function is None:
        raise AssertionError(f"{PRICING}.{name} is missing")
    return function


def _make_order(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order is missing") from exc
    return make_customer_order(**values)


def _uah():
    from beeone_app.tests.factories.company import make_currency

    return make_currency("UAH")


def _price_type(currency=None, includes_vat=0, **values):
    from beeone_app.tests.factories.pricing import make_price_type

    return make_price_type(
        currency=currency or _uah().name,
        amount_includes_vat=includes_vat,
        title=values.pop("title", f"Роздрібна {make_tag(6)}"),
        **values,
    )


def _set_price(item, price_type, price, period="2026-01-01 00:00:00", **values):
    from beeone_app.tests.factories.pricing import make_item_price

    return make_item_price(item=item.name, price_type=price_type.name, price=price, period=period, **values)


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(item_name=values.pop("item_name", f"Стіл {make_tag(6)}"), **values)


def _vat_rate_value(vat_rate):
    return frappe.db.get_value("VAT Rate", vat_rate, "rate") or 0


def _no_vat():
    from beeone_app.tests.factories.products import make_vat_rate

    return (
        frappe.db.get_value("VAT Rate", {"rate": 0}, "name")
        or make_vat_rate(vat_kind="not_object", rate=0).name
    )


def _line(item, qty=3, price=100, includes_vat=0, **extra):
    """A row of «Запаси» with the amounts counted by A2 (no discount)."""
    rate = _vat_rate_value(extra.get("vat_rate") or item.vat_rate)
    amount = round(qty * price, 2)
    if includes_vat:
        vat_amount = round(amount * rate / (100 + rate), 2)
        total = amount
    else:
        vat_amount = round(amount * rate / 100, 2)
        total = round(amount + vat_amount, 2)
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
        "total": total,
    }
    row.update(extra)
    return row


def _order(rows=None, **values):
    """A saved order whose `inventory` is `rows` (default: one row of a new item)."""
    if rows is None:
        rows = [_line(_item())]
    return _make_order(inventory=rows, **values)


def _close(case, actual, expected, label=""):
    case.assertAlmostEqual(float(actual or 0), float(expected), places=2, msg=label)


def _changed(doc, row, fieldname, value):
    """What the form does: the user sets a column of a row, the server runs the «При зміні» handlers."""
    row.set(fieldname, value)
    return api.field_changed(doc, f"inventory.{fieldname}", row_name=row.name)


class TestPrd023CustomerOrderLineCalc(HiveFirmTestCase):
    """A1 price of a row, A2 amounts of a row, A3 refill, totals, manual columns, right to change prices."""

    # ---------------------------------------------------------------- A1

    def test_a1_empty_price_type_gives_zero(self):
        pricing = _pricing()
        doc = _order()
        self.assertFalse(doc.price_type)
        row = doc.inventory[0]
        price, warning = _attr(pricing, "price_for_row")(doc, row)
        self.assertEqual(float(price), 0)
        self.assertFalse(warning)

    def test_a1_price_from_register_slice_last(self):
        pricing = _pricing()
        item = _item()
        price_type = _price_type()
        _set_price(item, price_type, 90, "2026-01-01 00:00:00")
        _set_price(item, price_type, 100, "2026-03-01 00:00:00")
        doc = _order([_line(item)], price_type=price_type.name)
        row = doc.inventory[0]
        doc.posting_date = "2026-03-15"
        price, warning = pricing.price_for_row(doc, row)
        _close(self, price, 100)
        self.assertFalse(warning)
        doc.posting_date = "2026-02-01"
        price, _warning = pricing.price_for_row(doc, row)
        _close(self, price, 90)

    def test_a1_zero_price_record_is_a_price_not_a_missing_price(self):
        """docs/ціноутворення/ціни-номенклатури.md: a recorded zero is «free», not «not set»."""
        pricing = _pricing()
        item = _item()
        price_type = _price_type()
        _set_price(item, price_type, 0)
        doc = _order([_line(item)], price_type=price_type.name)
        price, warning = pricing.price_for_row(doc, doc.inventory[0])
        self.assertEqual(float(price), 0)
        self.assertFalse(warning)

    def test_a1_fallback_to_empty_variant(self):
        from beeone_app.tests.factories.products import make_item_variant

        pricing = _pricing()
        item = _item(use_variants=1)
        variant = make_item_variant(item=item.name, variant_name=f"Червоний {make_tag(6)}")
        price_type = _price_type()
        _set_price(item, price_type, 77)
        doc = _order([_line(item, item_variant=variant.name)], price_type=price_type.name)
        price, warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 77)
        self.assertFalse(warning)

    def test_a1_variant_price_wins_over_empty_variant(self):
        from beeone_app.tests.factories.products import make_item_variant

        pricing = _pricing()
        item = _item(use_variants=1)
        variant = make_item_variant(item=item.name, variant_name=f"Синій {make_tag(6)}")
        price_type = _price_type()
        _set_price(item, price_type, 77)
        _set_price(item, price_type, 88, item_variant=variant.name)
        doc = _order([_line(item, item_variant=variant.name)], price_type=price_type.name)
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 88)

    def test_a1_missing_price_warning(self):
        pricing = _pricing()
        item = _item()
        price_type = _price_type()
        doc = _order([_line(item)], price_type=price_type.name)
        price, warning = pricing.price_for_row(doc, doc.inventory[0])
        self.assertEqual(float(price), 0)
        self.assertEqual(
            str(warning),
            f"Не встановлено ціну виду «{price_type.title}» для «{item.item_name}»",
        )
        # not an error: the order is saved
        doc.save()
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 0)

    def test_a1_dynamic_price_type(self):
        pricing = _pricing()
        item = _item()
        base = _price_type()
        _set_price(item, base, 100)
        dynamic = _price_type(is_dynamic=1, base_price_type=base.name, markup_percent=10)
        doc = _order([_line(item)], price_type=dynamic.name)
        price, warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 110)
        self.assertFalse(warning)

    def test_a1_dynamic_price_type_rounding_rule(self):
        pricing = _pricing()
        item = _item()
        base = _price_type()
        _set_price(item, base, 100)
        nearest = _price_type(is_dynamic=1, base_price_type=base.name, markup_percent=10.4, rounding_method="step_1")
        upward = _price_type(
            is_dynamic=1, base_price_type=base.name, markup_percent=10.4, rounding_method="step_1", round_up=1
        )
        doc = _order([_line(item)], price_type=nearest.name)
        row = doc.inventory[0]
        price, _warning = pricing.price_for_row(doc, row)
        _close(self, price, 110)
        doc.price_type = upward.name
        price, _warning = pricing.price_for_row(doc, row)
        _close(self, price, 111)

    def test_a1_uom_factor(self):
        pricing = _pricing()
        item = _item()
        price_type = _price_type()
        _set_price(item, price_type, 100)
        doc = _order([_line(item, conversion_factor=12)], price_type=price_type.name)
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 1200)

        other = _item()
        _set_price(other, price_type, 200, uom=other.stock_uom, conversion_factor=2)
        doc = _order([_line(other)], price_type=price_type.name)
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 100)

    def test_a1_currency_conversion(self):
        from beeone_app.tests.factories.company import enable_options, make_currency, make_currency_rate

        # an order and a contract in another currency need the accounting in currencies (KNT-021)
        enable_options("use_multi_currency")
        pricing = _pricing()
        item = _item()
        price_currency = make_currency()
        make_currency_rate(currency=price_currency.name, rate_date="2026-06-15", rate=40, multiplicity=2)
        document_currency = make_currency()
        price_type = _price_type(currency=price_currency.name)
        _set_price(item, price_type, 100)
        # 100 × (40 / 2) / (8 / 1) = 250
        doc = _order(
            [_line(item)],
            price_type=price_type.name,
            currency=document_currency.name,
            exchange_rate=8,
            exchange_multiplicity=1,
        )
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 250)
        # the rate of the document is divided by its multiplicity: 100 × 20 / (8 / 2) = 500
        doc.exchange_multiplicity = 2
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 500)
        # the same currency: no conversion
        doc = _order([_line(item)], price_type=price_type.name, currency=price_currency.name)
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        _close(self, price, 100)

    def test_a1_vat_adjustment_only_for_taxable(self):
        pricing = _pricing()
        item = _item()
        self.assertEqual(_vat_rate_value(item.vat_rate), 20)
        price_type = _price_type(includes_vat=1)
        _set_price(item, price_type, 120)
        doc = _order([_line(item)], price_type=price_type.name, amount_includes_vat=0, vat_taxation="taxable")
        row = doc.inventory[0]
        price, _warning = pricing.price_for_row(doc, row)
        _close(self, price, 100)
        # and the other way round: a price without VAT in a document with VAT
        without = _price_type(includes_vat=0)
        _set_price(item, without, 100)
        doc.price_type = without.name
        doc.amount_includes_vat = 1
        price, _warning = pricing.price_for_row(doc, row)
        _close(self, price, 120)
        # not taxable: the price is taken as it is
        doc.price_type = price_type.name
        doc.amount_includes_vat = 0
        doc.vat_taxation = "not_taxable"
        price, _warning = pricing.price_for_row(doc, row)
        _close(self, price, 120)

    def test_a1_rounding_half_up_only_at_end(self):
        from beeone_app.tests.factories.company import enable_options, make_currency, make_currency_rate

        # the second order and its contract are in another currency: the accounting in currencies is on (KNT-021)
        enable_options("use_multi_currency")
        pricing = _pricing()
        # 6,67 / 2 = 3,335: half goes up, a binary float would give 3,33
        item = _item()
        price_type = _price_type()
        _set_price(item, price_type, 6.67, uom=item.stock_uom, conversion_factor=2)
        doc = _order([_line(item)], price_type=price_type.name)
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        self.assertEqual(float(price), 3.34)
        # 10,00 / 3 = 3,3333… is not rounded before the division by the rate 0,5: 6,6667 → 6,67 (not 6,66)
        other = _item()
        currency = make_currency()
        make_currency_rate(currency=currency.name, rate_date="2026-06-15", rate=1, multiplicity=1)
        second = _price_type(currency=currency.name)
        _set_price(other, second, 10, uom=other.stock_uom, conversion_factor=3)
        document_currency = make_currency()
        doc = _order(
            [_line(other)],
            price_type=second.name,
            currency=document_currency.name,
            exchange_rate=0.5,
            exchange_multiplicity=1,
        )
        price, _warning = pricing.price_for_row(doc, doc.inventory[0])
        self.assertEqual(float(price), 6.67)

    # ---------------------------------------------------------------- A2

    def test_a2_amount_without_vat(self):
        pricing = _pricing()
        doc = _order(amount_includes_vat=0)
        row = doc.inventory[0]
        row.qty, row.price, row.discount_percent = 3, 100, 10
        _attr(pricing, "recalc_row")(doc, row)
        _close(self, row.discount_amount, 30)
        _close(self, row.amount, 270)
        _close(self, row.vat_amount, 54)
        _close(self, row.total, 324)

    def test_a2_amount_includes_vat(self):
        pricing = _pricing()
        # the saved row agrees with «Сума включає ПДВ»: «Сума ПДВ у рядку … не відповідає ставці» (5bbb6532)
        doc = _order(rows=[_line(_item(), includes_vat=1)], amount_includes_vat=1)
        row = doc.inventory[0]
        row.qty, row.price, row.discount_percent = 3, 100, 10
        pricing.recalc_row(doc, row)
        _close(self, row.discount_amount, 30)
        _close(self, row.amount, 270)
        _close(self, row.vat_amount, round(270 * 20 / 120, 2))
        _close(self, row.vat_amount, 45)
        _close(self, row.total, 270)

    def test_a2_zero_rate_no_vat(self):
        pricing = _pricing()
        doc = _order()
        row = doc.inventory[0]
        row.vat_rate = _no_vat()
        row.qty, row.price, row.discount_percent = 3, 100, 10
        for includes in (0, 1):
            with self.subTest(amount_includes_vat=includes):
                doc.amount_includes_vat = includes
                pricing.recalc_row(doc, row)
                self.assertEqual(float(row.vat_amount), 0)
                _close(self, row.total, row.amount)
                _close(self, row.amount, 270)

    def test_a2_rounding(self):
        pricing = _pricing()
        doc = _order()
        row = doc.inventory[0]
        row.qty, row.price, row.discount_percent = 3, 3.33, 0
        pricing.recalc_row(doc, row)
        self.assertEqual(round(float(row.amount), 2), 9.99)
        row.qty, row.price = 0.333, 10
        pricing.recalc_row(doc, row)
        self.assertEqual(round(float(row.amount), 2), 3.33)

    # ---------------------------------------------------------------- manual columns

    def test_manual_amount_recalculates_price(self):
        doc = _order(amount_includes_vat=0)
        row = doc.inventory[0]
        row.qty = 4
        row.discount_amount = 50
        _changed(doc, row, "amount", 250)
        _close(self, row.price, 75)
        # the entered amount and discount are kept, the percent follows them
        _close(self, row.amount, 250)
        _close(self, row.discount_amount, 50)
        _close(self, row.discount_percent, 16.67)
        _close(self, row.vat_amount, 50)
        _close(self, row.total, 300)

    def test_manual_amount_with_zero_qty_keeps_price(self):
        doc = _order()
        row = doc.inventory[0]
        row.qty = 0
        row.price = 55
        _changed(doc, row, "amount", 100)
        _close(self, row.price, 55)

    def test_manual_discount_amount_recalculates_percent(self):
        doc = _order(amount_includes_vat=0)
        row = doc.inventory[0]
        row.qty, row.price = 2, 100
        _changed(doc, row, "discount_amount", 30)
        _close(self, row.discount_percent, 15)
        _close(self, row.amount, 170)
        _close(self, row.vat_amount, 34)
        _close(self, row.total, 204)

    def test_manual_vat_amount_changes_total_only(self):
        pricing = _pricing()
        doc = _order(amount_includes_vat=0)
        row = doc.inventory[0]
        row.qty, row.price, row.discount_percent = 3, 100, 10
        pricing.recalc_row(doc, row)
        _close(self, row.vat_amount, 54)
        _changed(doc, row, "vat_amount", 54.01)
        _close(self, row.amount, 270)
        _close(self, row.vat_amount, 54.01)
        _close(self, row.total, 324.01)

    # ---------------------------------------------------------------- «При зміні» of the columns and totals

    def test_qty_change_recalculates_row_and_totals(self):
        doc = _order([_line(_item(), qty=3, price=100)], amount_includes_vat=0)
        row = doc.inventory[0]
        _changed(doc, row, "qty", 5)
        _close(self, row.amount, 500)
        _close(self, row.vat_amount, 100)
        _close(self, row.total, 600)
        _close(self, doc.document_amount, 600)
        _close(self, doc.vat_amount, 100)
        # the server counts the same as the form
        doc.save()
        stored = frappe.db.get_value(DOCTYPE, doc.name, ["document_amount", "vat_amount", "discount_amount"], as_dict=True)
        _close(self, stored.document_amount, 600)
        _close(self, stored.vat_amount, 100)
        _close(self, stored.discount_amount, 0)

    def test_price_discount_and_vat_rate_changes_recalculate_row(self):
        doc = _order([_line(_item(), qty=3, price=100)], amount_includes_vat=0)
        row = doc.inventory[0]
        _changed(doc, row, "price", 200)
        _close(self, row.amount, 600)
        _changed(doc, row, "discount_percent", 10)
        _close(self, row.discount_amount, 60)
        _close(self, row.amount, 540)
        _close(self, row.total, 648)
        _changed(doc, row, "vat_rate", _no_vat())
        self.assertEqual(float(row.vat_amount), 0)
        _close(self, row.total, 540)
        _close(self, doc.document_amount, 540)
        _close(self, doc.discount_amount, 60)

    def test_reserve_capped_by_qty(self):
        doc = _order([_line(_item(), qty=5, reserve=5)])
        row = doc.inventory[0]
        _changed(doc, row, "qty", 2)
        _close(self, row.reserve, 2)
        # a reserve below the new quantity is left alone
        row.reserve = 1
        _changed(doc, row, "qty", 3)
        _close(self, row.reserve, 1)

    def test_uom_change_rescales_price_and_reserve(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        item_uom = make_item_uom(item=item.name, conversion_factor=12)
        doc = _order([_line(item, qty=6, price=100, reserve=6)], amount_includes_vat=0)
        row = doc.inventory[0]
        row.uom_doctype = "Item UOM"
        row.uom = item_uom.name
        api.field_changed(doc, "inventory.uom", row_name=row.name)
        _close(self, row.conversion_factor, 12)
        _close(self, row.price, 1200)
        _close(self, row.reserve, 0.5)
        _close(self, row.amount, 7200)

    def test_totals_sum_of_rows(self):
        pricing = _pricing()
        first, second = _item(), _item()
        doc = _order(
            [
                _line(first, qty=2, price=100, discount_percent=10, discount_amount=20, amount=180, vat_amount=36, total=216),
                _line(second, qty=1, price=50, discount_amount=5, amount=45, vat_amount=9, total=54),
            ]
        )
        _attr(pricing, "recalc_totals")(doc)
        _close(self, doc.document_amount, 270)
        _close(self, doc.vat_amount, 45)
        _close(self, doc.discount_amount, 25)

    def test_totals_recalculated_on_server_insert(self):
        item = _item()
        doc = _order(
            [_line(item, qty=2, price=100, amount=200, vat_amount=40, total=240)],
            document_amount=1,
            vat_amount=1,
            discount_amount=1,
        )
        stored = frappe.db.get_value(DOCTYPE, doc.name, ["document_amount", "vat_amount", "discount_amount"], as_dict=True)
        _close(self, stored.document_amount, 240)
        _close(self, stored.vat_amount, 40)
        _close(self, stored.discount_amount, 0)

    def test_totals_after_row_delete_and_copy(self):
        doc = _order(
            [
                _line(_item(), qty=2, price=100, amount=200, vat_amount=40, total=240),
                _line(_item(), qty=1, price=50, discount_amount=5, amount=45, vat_amount=9, total=54),
            ]
        )
        _close(self, doc.document_amount, 294)
        doc.remove(doc.inventory[1])
        doc.save()
        _close(self, doc.document_amount, 240)
        _close(self, doc.vat_amount, 40)
        _close(self, doc.discount_amount, 0)
        copied = test_forms.copy(doc)
        self.assertEqual(len(copied.inventory), 1)
        _close(self, copied.document_amount, 240)
        _close(self, copied.vat_amount, 40)
        _close(self, copied.discount_amount, 0)

    def test_refill_prices_overwrites_manual_price(self):
        pricing = _pricing()
        item = _item()
        price_type = _price_type()
        _set_price(item, price_type, 100)
        doc = _order([_line(item, qty=2, price=55)], price_type=price_type.name, amount_includes_vat=0)
        _attr(pricing, "refill_prices")(doc)
        row = doc.inventory[0]
        _close(self, row.price, 100)
        _close(self, row.amount, 200)
        _close(self, row.vat_amount, 40)
        _close(self, row.total, 240)
        _close(self, doc.document_amount, 240)

    def test_idx_renumbered(self):
        doc = _order([_line(_item()), _line(_item(), qty=2), _line(_item(), qty=4)])
        self.assertEqual([row.idx for row in doc.inventory], [1, 2, 3])
        third_qty = doc.inventory[2].qty
        doc.remove(doc.inventory[1])
        doc.save()
        self.assertEqual([row.idx for row in doc.inventory], [1, 2])
        doc.reload()
        self.assertEqual([row.idx for row in doc.inventory], [1, 2])
        self.assertEqual(float(doc.inventory[1].qty), float(third_qty))

    # ---------------------------------------------------------------- right to change prices

    def test_price_change_requires_role(self):
        doc = _order([_line(_item(), qty=3, price=100)], amount_includes_vat=0)
        row = doc.inventory[0]
        self.assertTrue(frappe.db.exists("Role", "Sales Price Editor"))

        with self.as_user(["Керівник"]):
            self.assertNotIn("Sales Price Editor", frappe.get_roles())
            row.price = 150
            with self.assertRaises((frappe.ValidationError, frappe.PermissionError)) as caught:
                api.field_changed(doc, "inventory.price", row_name=row.name)
            self.assertIn(NO_PRICE_RIGHT, str(caught.exception))

        with self.as_user(["Керівник", "Sales Price Editor"]):
            self.assertIn("Sales Price Editor", frappe.get_roles())
            row.price = 150
            api.field_changed(doc, "inventory.price", row_name=row.name)
            _close(self, row.price, 150)
            _close(self, row.amount, 450)
            _close(self, doc.document_amount, 540)
