# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-061: Sales Shipment — behaviour of the header: warehouse, department, prices, currency, VAT, discounts, totals.

Source of truth is docs/продажі/видаткова-накладна.md (sections «Підсумки документа» and «Поведінка полів › Шапка»:
Склад, Підрозділ, Вид цін, Валюта документа/Курс/Кратність, Ціна включає ПДВ, Оподаткування ПДВ, Вид знижки/Дисконтна
картка, Банківський рахунок, Напрям діяльності, Відповідальний, Сума документа/Сума ПДВ/Сума знижки).
The form is emulated the way the other PRD tests do it: `forms.new` runs the «При створенні» handlers, `api.field_changed`
runs the «При зміні» handlers and the totals, a confirmation question is a `forms.NeedConfirmation`.

Where the task text differs from the docs, the tests follow the docs:
- the main warehouse / department of the user are `User Default.warehouse` / `User Default.department`
  (docs/компанія/налаштування-користувачів.md); the employee of the user is `Employee.user`;
- «Без ПДВ» is the VAT Rate with `vat_kind = exempt` (docs/номенклатура/ставки-пдв.md), created when the stack has none;
- `{с}` in «Структурна одиниця „{с}“ не є складом/підрозділом» is the title of the unit (the label shown in lists).

Deferred without stubs, because the object the check needs does not exist yet:
- price type «з договору», «з налаштувань користувача, інакше `default_sales_price_type`», business line from the basis /
  `default_business_line`: `Counterparty Contract` has no price type, `Customer Order` has no business line and
  BeeOne Settings has no `default_sales_price_type`, `default_business_line`, `default_vat_rate`
  (the part of `test_default_department_business_line_responsible` for the business line;
  the «Майно» part of `test_vat_taxation_back_to_taxable_restores_item_rates`: `default_vat_rate` of the assets);
- warehouse from the reserve warehouse of the basis order (the creation context carries only `parent` and `group`);
- main bank account of the organization on creation (the organization on creation belongs to PRD-060);
- visibility flags of the form (no form-layout API yet).
"""

import frappe

from beeone_app.core import api, forms
from beeone_app.tests import forms as test_forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_organization

DOCTYPE = "Sales Shipment"
NO_VAT = "Без ПДВ"


def _shipment(rows=None, assets=None, **values):
    try:
        from beeone_app.tests.factories.sales import make_sales_shipment
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_sales_shipment is missing") from exc
    return make_sales_shipment(rows=rows, assets=assets, **values)


def _error_text(case, rows=None, **values):
    """Insert a shipment with the given values; return the text of the validation error."""
    with case.assertRaises(frappe.ValidationError) as ctx:
        _shipment(rows=rows, **values)
    return str(ctx.exception)


def _vat20():
    from beeone_app.tests.factories.products import make_vat_rate

    return make_vat_rate()


def _vat_exempt():
    from beeone_app.tests.factories.products import make_vat_rate

    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    return name or make_vat_rate(vat_kind="exempt", vat_name=NO_VAT, rate=0).name


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    values.setdefault("vat_rate", _vat20().name)
    return make_item(item_name=values.pop("item_name", f"Стіл {make_tag(6)}"), **values)


def _row(item, qty=1, price=100, discount_percent=0, includes_vat=False, **extra):
    """A row of «Запаси» with the amounts of A2 in the own unit of the item."""
    rate = float(frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0)
    discount = round(qty * price * discount_percent / 100, 2)
    amount = round(qty * price - discount, 2)
    if includes_vat:
        vat_amount = round(amount * rate / (100 + rate), 2)
        total = amount
    else:
        vat_amount = round(amount * rate / 100, 2)
        total = round(amount + vat_amount, 2)
    row = {
        "item": item.name,
        "stock_owner": "own",
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "price": price,
        "discount_percent": discount_percent,
        "discount_amount": discount,
        "amount": amount,
        "vat_rate": item.vat_rate,
        "vat_amount": vat_amount,
        "total": total,
    }
    row.update(extra)
    return row


def _asset_row(organization, amount=1000, vat=200):
    """A «Майно» row of an asset in use on the books of `organization` (only such an asset may be sold)."""
    from beeone_app.tests.factories.assets import make_asset_balance_entry, make_fixed_asset
    from beeone_app.tests.factories.company import make_currency
    from beeone_app.tests.factories.sales import _enable_fixed_assets

    _enable_fixed_assets(make_currency)
    asset = make_fixed_asset().name
    make_asset_balance_entry(organization=organization, asset=asset)
    # the state is set by the acceptance document; the test needs only its result
    frappe.db.set_value("Fixed Asset", asset, "asset_state", "in_use")
    return {
        "asset": asset,
        "amount": amount,
        "vat_rate": _vat20().name,
        "vat_amount": vat,
        "total": amount + vat,
    }


def _price_type(currency=None, amount_includes_vat=0):
    from beeone_app.tests.factories.company import make_currency
    from beeone_app.tests.factories.pricing import make_price_type

    return make_price_type(
        currency=currency or make_currency("UAH").name,
        amount_includes_vat=amount_includes_vat,
        title=f"Вид цін {make_tag(6)}",
    )


def _set_price(item, price_type, price):
    from beeone_app.tests.factories.pricing import make_item_price

    return make_item_price(item=item.name, price_type=price_type.name, price=price, period="2026-01-01 00:00:00")


def _set_user_default(**values):
    """Set the resources of the current user (the record is created when the user has none)."""
    from beeone_app.tests.factories.company import make_user_default

    user = frappe.session.user
    values = {"warehouse": None, "department": None, **values}
    if frappe.db.exists("User Default", {"user": user}):
        for fieldname, value in values.items():
            frappe.db.set_value("User Default", {"user": user}, fieldname, value)
    else:
        make_user_default(user=user, **values)


def _set_constants(case, **values):
    from beeone_app.company.settings import clear_settings_cache
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings

    case.addCleanup(clear_settings_cache)
    settings = frappe.get_doc("BeeOne Settings")
    if not settings.accounting_currency:
        values.setdefault("accounting_currency", make_currency("UAH").name)
    if not settings.accounting_start_date:
        values.setdefault("accounting_start_date", "2026-01-01")
    make_beeone_settings(**values)


def _changed(doc, fieldname, value, **kwargs):
    """What the form does: the user sets a header field, the server runs the «При зміні» handlers."""
    doc.set(fieldname, value)
    return api.field_changed(doc, fieldname, **kwargs)


def _question(case, doc, fieldname, value):
    """Change a header field without the confirmation; return the text of the question."""
    doc.set(fieldname, value)
    with case.assertRaises(forms.NeedConfirmation) as ctx:
        api.field_changed(doc, fieldname)
    return ctx.exception.text


def _money(value):
    return round(float(value or 0), 2)


class TestPrd061SalesShipmentHeaderPrices(HiveFirmTestCase):
    # ---------------------------------------------------------------- on create

    def test_default_warehouse_from_user_then_constant(self):
        from beeone_app.tests.factories.company import make_business_unit

        constant = make_business_unit(unit_type="warehouse")
        _set_constants(self, default_warehouse=constant.name)
        _set_user_default()
        doc = test_forms.new(DOCTYPE)
        self.assertEqual(doc.warehouse, constant.name)

        own = make_business_unit(unit_type="warehouse")
        _set_user_default(warehouse=own.name)
        doc = test_forms.new(DOCTYPE)
        self.assertEqual(doc.warehouse, own.name)

    def test_default_department_business_line_responsible(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.payroll import make_employee

        user = frappe.session.user
        for name in frappe.get_all("Employee", filters={"user": user}, pluck="name"):
            frappe.db.set_value("Employee", name, "user", None)
        employee = make_employee(user=user)

        constant = make_business_unit(unit_type="department")
        _set_constants(self, default_department=constant.name)
        _set_user_default()
        doc = test_forms.new(DOCTYPE)
        self.assertEqual(doc.department, constant.name)
        self.assertEqual(doc.responsible, employee.name)

        own = make_business_unit(unit_type="department")
        _set_user_default(department=own.name)
        doc = test_forms.new(DOCTYPE)
        self.assertEqual(doc.department, own.name)

    def test_default_currency_is_accounting_currency(self):
        from beeone_app.company.settings import get_setting

        _set_constants(self)
        doc = test_forms.new(DOCTYPE)
        self.assertEqual(doc.currency, get_setting("accounting_currency"))
        self.assertEqual(float(doc.exchange_rate), 1)
        self.assertEqual(int(doc.exchange_multiplicity), 1)

    # ---------------------------------------------------------------- warehouse

    def test_warehouse_change_clears_foreign_bin(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.inventory import make_storage_bin

        item = _item()
        old_warehouse = make_business_unit(unit_type="warehouse", use_bins=1)
        new_warehouse = make_business_unit(unit_type="warehouse", use_bins=1)
        old_bin = make_storage_bin(warehouse=old_warehouse.name)
        own_bin = make_storage_bin(warehouse=new_warehouse.name)
        doc = _shipment(rows=[_row(item), _row(item)], warehouse=old_warehouse.name)
        doc.inventory[0].bin = old_bin.name
        doc.inventory[1].bin = own_bin.name
        _changed(doc, "warehouse", new_warehouse.name)
        self.assertFalse(doc.inventory[0].bin)
        self.assertEqual(doc.inventory[1].bin, own_bin.name)
        for row in doc.inventory:
            self.assertEqual(_money(row.price), 100.00)
            self.assertEqual(_money(row.amount), 100.00)
        self.assertEqual(_money(doc.document_amount), 240.00)

    # ---------------------------------------------------------------- prices

    def test_price_type_change_sets_amount_includes_vat(self):
        item = _item()
        old_type = _price_type(amount_includes_vat=0)
        new_type = _price_type(amount_includes_vat=1)
        _set_price(item, old_type, 100)
        _set_price(item, new_type, 150)

        asked = _shipment(rows=[_row(item)], price_type=old_type.name)
        self.assertEqual(_question(self, asked, "price_type", new_type.name), "Перезаповнити ціни?")

        doc = _shipment(rows=[_row(item)], price_type=old_type.name)
        self.assertFalse(doc.amount_includes_vat)
        _changed(doc, "price_type", new_type.name, confirmed=["confirm"])
        self.assertEqual(int(doc.amount_includes_vat), 1)
        row = doc.inventory[0]
        self.assertEqual(_money(row.price), 150.00)
        self.assertEqual(_money(row.amount), 150.00)
        self.assertEqual(_money(row.vat_amount), 25.00)
        self.assertEqual(_money(row.total), 150.00)
        self.assertEqual(_money(doc.document_amount), 150.00)

    def test_currency_change_rereads_rate(self):
        from beeone_app.tests.factories.company import make_currency, make_currency_rate

        usd = make_currency()
        make_currency_rate(currency=usd.name, rate_date="2026-06-01", rate=41.5, multiplicity=1)
        make_currency_rate(currency=usd.name, rate_date="2026-07-01", rate=45, multiplicity=1)

        asked = _shipment()
        text = _question(self, asked, "currency", usd.name)
        self.assertEqual(text, "Перерахувати ціни у нову валюту?")

        doc = _shipment()
        self.assertEqual(float(doc.exchange_rate), 1)
        _changed(doc, "currency", usd.name, confirmed=["confirm"])
        self.assertAlmostEqual(float(doc.exchange_rate), 41.5, places=4)
        self.assertEqual(int(doc.exchange_multiplicity), 1)

    def test_exchange_rate_change_keeps_amounts(self):
        from beeone_app.tests.factories.company import make_currency

        self.assertTrue(
            forms.registry.get_on_change(DOCTYPE, "exchange_rate"), "on_change('exchange_rate') is not registered"
        )
        _set_constants(self, use_multi_currency=1)
        item = _item()
        doc = _shipment(rows=[_row(item, qty=2, price=100)], currency=make_currency().name, exchange_rate=40)
        _changed(doc, "exchange_rate", 41)
        row = doc.inventory[0]
        self.assertEqual(float(doc.exchange_rate), 41)
        self.assertEqual(_money(row.price), 100.00)
        self.assertEqual(_money(row.amount), 200.00)
        self.assertEqual(_money(row.total), 240.00)
        self.assertEqual(_money(doc.document_amount), 240.00)

    # ---------------------------------------------------------------- VAT

    def test_amount_includes_vat_recalculates_rows(self):
        doc = _shipment(rows=[_row(_item(), qty=1, price=100)])
        row = doc.inventory[0]
        self.assertEqual((_money(row.vat_amount), _money(row.total)), (20.00, 120.00))
        _changed(doc, "amount_includes_vat", 1)
        self.assertEqual(_money(row.amount), 100.00)
        self.assertEqual(_money(row.vat_amount), 16.67)
        self.assertEqual(_money(row.total), 100.00)
        self.assertEqual(_money(doc.document_amount), 100.00)
        self.assertEqual(_money(doc.vat_amount), 16.67)
        _changed(doc, "amount_includes_vat", 0)
        self.assertEqual(_money(row.vat_amount), 20.00)
        self.assertEqual(_money(row.total), 120.00)
        self.assertEqual(_money(doc.document_amount), 120.00)

    def test_vat_taxation_not_taxable_zeroes_vat(self):
        organization = make_organization().name
        doc = _shipment(rows=[_row(_item(), qty=1, price=100)], assets=[_asset_row(organization)], organization=organization)
        _changed(doc, "vat_taxation", "not_taxable")
        row = doc.inventory[0]
        self.assertEqual(row.vat_rate, _vat_exempt())
        self.assertEqual(_money(row.vat_amount), 0)
        self.assertEqual(_money(row.total), _money(row.amount))
        self.assertEqual(_money(row.total), 100.00)
        asset = doc.assets[0]
        self.assertEqual(asset.vat_rate, _vat_exempt())
        self.assertEqual(_money(asset.vat_amount), 0)
        self.assertEqual(_money(asset.total), 1000.00)
        self.assertEqual(_money(doc.document_amount), 1100.00)
        self.assertEqual(_money(doc.vat_amount), 0)

    def test_vat_taxation_back_to_taxable_restores_item_rates(self):
        item = _item()
        doc = _shipment(rows=[_row(item, qty=1, price=100)])
        _changed(doc, "vat_taxation", "not_taxable")
        self.assertEqual(doc.inventory[0].vat_rate, _vat_exempt())
        _changed(doc, "vat_taxation", "taxable")
        row = doc.inventory[0]
        self.assertEqual(row.vat_rate, item.vat_rate)
        self.assertEqual(_money(row.vat_amount), 20.00)
        self.assertEqual(_money(row.total), 120.00)
        self.assertEqual(_money(doc.document_amount), 120.00)
        self.assertEqual(_money(doc.vat_amount), 20.00)

    # ---------------------------------------------------------------- discounts

    def test_discount_type_recalculates_percent(self):
        from beeone_app.tests.factories.pricing import make_discount_type

        discount_type = make_discount_type(percent=5, nature="discount")
        doc = _shipment(rows=[_row(_item(), qty=1, price=100)])
        _changed(doc, "discount_type", discount_type.name)
        row = doc.inventory[0]
        self.assertEqual(float(row.discount_percent), 5)
        self.assertEqual(_money(row.discount_amount), 5.00)
        self.assertEqual(_money(row.amount), 95.00)
        self.assertEqual(_money(row.vat_amount), 19.00)
        self.assertEqual(_money(row.total), 114.00)
        self.assertEqual(_money(doc.discount_amount), 5.00)
        self.assertEqual(_money(doc.document_amount), 114.00)

    def test_discount_card_fills_counterparty(self):
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.pricing import make_discount_card

        owner = make_counterparty()
        card = make_discount_card(owner_counterparty=owner.name)
        doc = _shipment()
        doc.counterparty = None
        _changed(doc, "discount_card", card.name)
        self.assertEqual(doc.counterparty, owner.name)

        other = make_counterparty()
        doc = _shipment(counterparty=other.name)
        _changed(doc, "discount_card", card.name)
        self.assertEqual(doc.counterparty, other.name)

    # ---------------------------------------------------------------- totals

    def test_totals_sum_inventory_and_assets(self):
        first = _row(_item(), qty=1, price=125, discount_percent=20)
        second = _row(_item(), qty=1, price=50)
        organization = make_organization().name
        doc = _shipment(rows=[first, second], assets=[_asset_row(organization, amount=1000, vat=200)],
                        organization=organization)
        self.assertEqual((first["total"], second["total"]), (120.00, 60.00))
        self.assertEqual(_money(doc.document_amount), 1380.00)
        self.assertEqual(_money(doc.vat_amount), 230.00)
        self.assertEqual(_money(doc.discount_amount), 25.00)

        row = doc.inventory[1]
        row.qty = 2
        api.field_changed(doc, "inventory.qty", row_name=row.name)
        self.assertEqual(_money(doc.document_amount), 1440.00)
        self.assertEqual(_money(doc.vat_amount), 240.00)
        self.assertEqual(_money(doc.discount_amount), 25.00)

    def test_totals_recalculated_on_server_insert(self):
        organization = make_organization().name
        doc = _shipment(
            rows=[_row(_item(), qty=1, price=100)],
            assets=[_asset_row(organization, amount=1000, vat=200)],
            organization=organization,
            document_amount=999999,
            vat_amount=999999,
            discount_amount=999999,
        )
        for shipped in (doc, frappe.get_doc(DOCTYPE, doc.name)):
            self.assertEqual(_money(shipped.document_amount), 1320.00)
            self.assertEqual(_money(shipped.vat_amount), 220.00)
            self.assertEqual(_money(shipped.discount_amount), 0)

    # ---------------------------------------------------------------- save checks

    def test_warehouse_type_rejected(self):
        from beeone_app.tests.factories.company import make_business_unit

        department = make_business_unit(unit_type="department", title=f"Відділ продажу {make_tag(6)}")
        text = _error_text(self, warehouse=department.name)
        self.assertIn(f"Структурна одиниця „{department.title}“ не є складом", text)

        _set_constants(self, use_retail=1)
        store = make_business_unit(unit_type="retail_store")
        self.assertEqual(_shipment(warehouse=store.name).warehouse, store.name)

    def test_department_type_rejected(self):
        from beeone_app.tests.factories.company import make_business_unit

        warehouse = make_business_unit(unit_type="warehouse", title=f"Склад 1 {make_tag(6)}")
        text = _error_text(self, department=warehouse.name)
        self.assertIn(f"Структурна одиниця „{warehouse.title}“ не є підрозділом", text)

    def test_required_fields_message(self):
        text = _error_text(self, business_line=None)
        self.assertIn("Не заповнено поле „Напрям діяльності“", text)

    def test_exchange_rate_must_be_positive(self):
        text = _error_text(self, exchange_rate=0)
        self.assertIn("Курс має бути більшим за нуль", text)
        text = _error_text(self, exchange_multiplicity=0)
        self.assertIn("Курс має бути більшим за нуль", text)

    def test_bank_account_foreign_organization_rejected(self):
        from beeone_app.tests.factories.company import make_bank_account, make_organization

        organization = make_organization()
        own = make_bank_account(owner=organization.name)
        foreign = make_bank_account(owner=make_organization().name)
        self.assertEqual(_shipment(organization=organization.name, bank_account=own.name).bank_account, own.name)
        with self.assertRaises(frappe.ValidationError):
            _shipment(organization=organization.name, bank_account=foreign.name)

    def test_discount_card_foreign_counterparty_rejected(self):
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.pricing import make_discount_card

        counterparty = make_counterparty()
        own = make_discount_card(owner_counterparty=counterparty.name)
        free = make_discount_card()
        foreign = make_discount_card(owner_counterparty=make_counterparty().name)
        for card in (own, free):
            doc = _shipment(counterparty=counterparty.name, discount_card=card.name)
            self.assertEqual(doc.discount_card, card.name)
        with self.assertRaises(frappe.ValidationError):
            _shipment(counterparty=counterparty.name, discount_card=foreign.name)

    def test_responsible_dismissed_not_allowed(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_employee

        organization = make_organization()
        working = make_employee(organization=organization.name)
        dismissed = make_employee(organization=organization.name)
        frappe.db.set_value("Employee", dismissed.name, "state", "dismissed")
        doc = _shipment(organization=organization.name, responsible=working.name)
        self.assertEqual(doc.responsible, working.name)
        with self.assertRaises(frappe.ValidationError):
            _shipment(organization=organization.name, responsible=dismissed.name)
