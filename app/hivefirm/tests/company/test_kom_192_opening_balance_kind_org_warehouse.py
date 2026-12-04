# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-192: Opening Balance Entry — the header behaviour of «Вид операції», «Організація», «Склад».

Single source of truth: docs/компанія/введення-початкових-залишків.md
Sections: Види операцій; Поведінка полів › Шапка › Вид операції, Організація, Склад.

Specification vs environment (specification is not changed):
- the shared database holds many organizations and warehouses, so «the only warehouse in the base» is built
  inside the test transaction (every Business Unit row is deleted, rolled back with the test);
- the docs name the warehouse field for `commission_out` too, while the field description says «при виході з виду
  «Запаси»»: the transition inventory → commission_out is therefore not asserted for `business_unit`;
- `operation_kind` is a Select, so «Вид операції недоступний» is checked on a real `insert()`, not through a Link choice;
- the texts of the read-only kind and of the warehouse type are not given by the docs; the specification fixes them;
- the confirmation is answered the way the form does it: with the key the exception carries.
"""

import json

import frappe

from hivefirm.core import api
from hivefirm.core import choice as choice_registry
from hivefirm.core import forms
from hivefirm.core.forms import NeedConfirmation
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.company import (
    make_bank_account,
    make_business_unit,
    make_cash_box,
    make_hivefirm_settings,
    make_opening_balance_entry,
    make_organization,
    make_user,
    make_user_default,
    opening_context,
)
from hivefirm.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from hivefirm.tests.factories.inventory import make_storage_bin
from hivefirm.tests.forms import change, copy, new

DOCTYPE = "Opening Balance Entry"

KIND_TITLES = {
    "advance_holders": "Підзвітні особи",
    "payroll_settlements": "Розрахунки з персоналом",
    "fixed_assets": "Майно",
    "commission_out": "Запаси на комісії, передані",
    "commission_in": "Запаси на комісії, прийняті",
}
KIND_OPTIONS = {
    "advance_holders": "use_advance_holders",
    "payroll_settlements": "use_payroll",
    "fixed_assets": "use_fixed_assets",
    "commission_out": "use_commission_out",
    "commission_in": "use_commission_in",
}


def _messages() -> list[str]:
    texts = []
    for entry in getattr(frappe.local, "message_log", None) or []:
        if isinstance(entry, str):
            try:
                entry = json.loads(entry)
            except ValueError:
                entry = {"message": entry}
        texts.append(str(entry.get("message", "")))
    return texts


def _option_label(option: str) -> str:
    return frappe.get_meta("HiveFirm Settings").get_field(option).label


def _unavailable(kind: str) -> str:
    option = KIND_OPTIONS[kind]
    return f"Вид операції «{KIND_TITLES[kind]}» недоступний: вимкнено опцію «{_option_label(option)}»"


def _confirmed(doc, fieldname, value):
    """Change a field and answer every confirmation the handlers ask; returns the asked texts."""
    asked, keys = [], []
    for _ in range(8):
        try:
            if keys:
                api.field_changed(doc, fieldname, confirmed=list(keys))
            else:
                change(doc, fieldname, value)
            return asked
        except NeedConfirmation as ex:
            asked.append(ex.text)
            keys.append(ex.key)
    raise AssertionError(f"the confirmations of {fieldname} do not end: {asked}")


def _user_default(user: str | None = None, **values):
    """Set the user's own settings; with no values the record is removed."""
    user = user or frappe.session.user
    frappe.db.delete("User Default", {"user": user})
    if values:
        make_user_default(user=user, **values)


class TestKom192OpeningBalanceKindOrgWarehouse(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from hivefirm.company.settings import clear_settings_cache

        self.addCleanup(clear_settings_cache)
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.context = opening_context()

    def _thrown(self, fn, *args, **kwargs) -> str:
        frappe.clear_messages()
        try:
            fn(*args, **kwargs)
        except Exception as ex:  # noqa: BLE001 - the text is what is asserted
            return " | ".join([str(ex), *_messages()])
        self.fail("the save was not rejected")

    def _doc(self, kind="inventory", **values):
        values.setdefault("organization", self.context["organization"])
        return new(DOCTYPE, operation_kind=kind, **values)

    # ------------------------------------------------------------------ operation kind

    def test_kind_default_inventory(self):
        self.assertEqual(new(DOCTYPE).operation_kind, "inventory")

    def test_kind_default_from_context(self):
        doc = new(DOCTYPE, context={"operation_kind": "cash"})
        self.assertEqual(doc.operation_kind, "cash")

    def test_kind_copy_from_original(self):
        source = self._doc("cash", business_unit=self.context["business_unit"])
        copied = copy(source)
        self.assertEqual(copied.operation_kind, "cash")
        self.assertEqual(copied.organization, source.organization)
        self.assertEqual(copied.business_unit, source.business_unit)

    def test_kind_change_hides_tables_with_confirmation(self):
        doc = self._doc("inventory", business_unit=self.context["business_unit"])
        doc.append("inventory", {"qty": 1, "amount": 100})
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "operation_kind", "cash")
        self.assertEqual(ctx.exception.text, "Табличну частину «Запаси» буде очищено. Продовжити?")
        self.assertEqual(len(doc.inventory), 1)
        asked = _confirmed(doc, "operation_kind", "cash")
        self.assertEqual(asked, ["Табличну частину «Запаси» буде очищено. Продовжити?"])
        self.assertEqual(len(doc.inventory), 0)

    def test_kind_change_asks_for_the_label_of_each_table(self):
        doc = self._doc("cash")
        doc.append("cash", {"currency": "UAH", "amount": 5, "amount_accounting": 5})
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "operation_kind", "customer_settlements")
        self.assertEqual(ctx.exception.text, "Табличну частину «Гроші» буде очищено. Продовжити?")

    def test_kind_change_keeps_tables_visible_in_the_new_kind(self):
        doc = self._doc("commission_out")
        doc.append("commission_stock", {"qty": 1, "amount": 10})
        change(doc, "operation_kind", "commission_in")
        self.assertEqual(len(doc.commission_stock), 1)

    def test_kind_change_from_inventory_clears_warehouse(self):
        doc = self._doc("inventory", business_unit=self.context["business_unit"])
        change(doc, "operation_kind", "cash")
        self.assertFalse(doc.business_unit)

    def test_kind_change_empty_tables_no_confirmation(self):
        doc = self._doc("inventory", business_unit=self.context["business_unit"])
        change(doc, "operation_kind", "customer_settlements")  # NeedConfirmation would fail the test
        self.assertEqual(doc.operation_kind, "customer_settlements")

    def test_kind_choice_blocks_disabled_option(self):
        make_hivefirm_settings(use_advance_holders=0)
        text = self._thrown(make_opening_balance_entry, operation_kind="advance_holders")
        self.assertIn(_unavailable("advance_holders"), text)

    def test_kind_choice_always_available_kinds(self):
        make_hivefirm_settings(use_advance_holders=0, use_payroll=0, use_fixed_assets=0,
                               use_commission_out=0, use_commission_in=0)
        for kind in ("inventory", "cash", "customer_settlements", "supplier_settlements"):
            doc = make_opening_balance_entry(operation_kind=kind)
            self.assertEqual(doc.operation_kind, kind)

    def test_kind_choice_payroll_fixed_assets_commission(self):
        for kind in ("payroll_settlements", "fixed_assets", "commission_out", "commission_in"):
            option = KIND_OPTIONS[kind]
            make_hivefirm_settings(**{option: 0})
            self.assertIn(_unavailable(kind), self._thrown(make_opening_balance_entry, operation_kind=kind))
            make_hivefirm_settings(**{option: 1})
            self.assertEqual(make_opening_balance_entry(operation_kind=kind).operation_kind, kind)

    def test_kind_readonly_after_posting(self):
        from hivefirm.tests.factories.products import make_item

        item = make_item()
        # posting needs a non-empty «Запаси» list (KOM-207)
        doc = make_opening_balance_entry(inventory=[{"item": item.name, "qty": 1, "uom_doctype": "UOM", "uom": item.stock_uom, "price": 100, "amount": 100}])
        doc.submit()
        doc.reload()
        doc.operation_kind = "cash"
        text = self._thrown(doc.save)
        self.assertIn("Вид операції не можна змінити після проведення", text)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "operation_kind"), "inventory")

    # ------------------------------------------------------------------ organization

    def test_organization_default_from_user_settings(self):
        other, mine = make_organization().name, make_organization().name
        # the field is chosen only when the accounting is kept by several organizations (KOM-218)
        make_hivefirm_settings(use_multiple_organizations=1, default_organization=other)
        _user_default(organization=mine)
        self.assertEqual(new(DOCTYPE).organization, mine)

    def test_organization_default_constant_fallback(self):
        constant = make_organization().name
        make_hivefirm_settings(use_multiple_organizations=1, default_organization=constant)
        _user_default()
        self.assertEqual(new(DOCTYPE).organization, constant)

    def test_organization_empty_when_several(self):
        make_organization()
        # no main organization is allowed only with several organizations (KOM-103)
        make_hivefirm_settings(use_multiple_organizations=1, default_organization=None)
        _user_default()
        self.assertFalse(new(DOCTYPE).organization)

    def test_organization_change_clears_foreign_rows_with_confirmation(self):
        org1, org2 = make_organization().name, make_organization().name
        box1, box2 = make_cash_box(organization=org1).name, make_cash_box(organization=org2).name
        bank1 = make_bank_account(owner=org1).name
        doc = self._doc("cash", organization=org1)
        doc.append("cash", {"cash_box": box1, "currency": "UAH", "amount": 1, "amount_accounting": 1})
        doc.append("cash", {"cash_box": box2, "currency": "UAH", "amount": 2, "amount_accounting": 2})
        doc.append("cash", {"bank_account": bank1, "currency": "UAH", "amount": 3, "amount_accounting": 3})
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "organization", org2)
        self.assertEqual(ctx.exception.text, "Рядки з даними іншої організації буде очищено. Продовжити?")
        self.assertEqual(doc.cash[0].cash_box, box1)
        _confirmed(doc, "organization", org2)
        self.assertFalse(doc.cash[0].cash_box)
        self.assertEqual(doc.cash[1].cash_box, box2)
        self.assertFalse(doc.cash[2].bank_account)
        self.assertEqual(len(doc.cash), 3)

    def test_organization_change_clears_foreign_contracts(self):
        org1, org2 = make_organization().name, make_organization().name
        party = make_counterparty(is_customer=1).name
        contract = make_counterparty_contract(counterparty=party, organization=org1,
                                              settlement_currency="UAH").name
        doc = self._doc("customer_settlements", organization=org1)
        doc.append("customer_settlements", {"counterparty": party, "contract": contract, "amount": 10})
        asked = _confirmed(doc, "organization", org2)
        self.assertIn("Рядки з даними іншої організації буде очищено. Продовжити?", asked)
        self.assertFalse(doc.customer_settlements[0].contract)
        self.assertEqual(doc.customer_settlements[0].counterparty, party)

    def test_organization_change_without_foreign_rows_no_confirmation(self):
        org1, org2 = make_organization().name, make_organization().name
        box2 = make_cash_box(organization=org2).name
        doc = self._doc("cash", organization=org1)
        doc.append("cash", {"cash_box": box2, "currency": "UAH", "amount": 1, "amount_accounting": 1})
        change(doc, "organization", org2)  # NeedConfirmation would fail the test
        self.assertEqual(doc.cash[0].cash_box, box2)

    def test_organization_choice_excludes_marked_and_rls(self):
        forms.registry.ensure_initialized()
        self.assertIn("organization", choice_registry.get_choice_fields(DOCTYPE))
        allowed, foreign, marked = (make_organization().name for _ in range(3))
        frappe.db.set_value("Organization", marked, "deletion_mark", 1)
        user = make_user(roles=["Бухгалтер-обліковець"])
        for organization in (allowed, marked):
            frappe.get_doc({"doctype": "User Permission", "user": user.name, "allow": "Organization",
                            "for_value": organization}).insert(ignore_permissions=True)
        filters = dict(choice_registry.choice_filters(self._doc(), "organization"))
        scope = ["in", [allowed, foreign, marked]]
        # the deletion mark is excluded by the choice filters (deletion_mark has permlevel 1: read as the administrator)
        self.assertEqual(sorted(frappe.get_all("Organization", filters={**filters, "name": scope}, pluck="name")),
                         sorted([allowed, foreign]))
        # the user's own organizations: RLS of the platform on the same choice filters minus the permlevel-1 field
        own = {k: v for k, v in filters.items() if k != "deletion_mark"}
        own["name"] = scope if "name" not in own else own["name"]
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list("Organization", filters=own, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertNotIn(foreign, visible)
        self.assertIn(allowed, visible)
        self.assertNotIn(marked, visible)

    # ------------------------------------------------------------------ warehouse

    def test_warehouse_default_from_user_and_constant(self):
        mine, constant = make_business_unit(unit_type="warehouse").name, make_business_unit(unit_type="warehouse").name
        make_hivefirm_settings(default_warehouse=constant)
        _user_default(warehouse=mine)
        self.assertEqual(new(DOCTYPE).business_unit, mine)
        _user_default()
        self.assertEqual(new(DOCTYPE).business_unit, constant)

    def test_warehouse_default_the_only_warehouse(self):
        make_hivefirm_settings(default_warehouse=None)
        _user_default()
        frappe.db.delete("Business Unit")
        only = make_business_unit(unit_type="warehouse").name
        self.assertEqual(new(DOCTYPE).business_unit, only)

    def test_warehouse_change_clears_foreign_bins(self):
        w1, w2 = (make_business_unit(unit_type="warehouse", use_bins=1).name for _ in range(2))
        bin1, bin2 = make_storage_bin(warehouse=w1).name, make_storage_bin(warehouse=w2).name
        doc = self._doc("inventory", business_unit=w1)
        doc.append("inventory", {"bin": bin1, "qty": 1, "amount": 1})
        doc.append("inventory", {"bin": bin2, "qty": 1, "amount": 1})
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "business_unit", w2)
        self.assertEqual(ctx.exception.text, "Комірки, що не належать новому складу, буде очищено. Продовжити?")
        self.assertEqual(doc.inventory[0].bin, bin1)
        _confirmed(doc, "business_unit", w2)
        self.assertFalse(doc.inventory[0].bin)
        self.assertEqual(doc.inventory[1].bin, bin2)

    def test_warehouse_choice_type(self):
        forms.registry.ensure_initialized()
        self.assertIn("business_unit", choice_registry.get_choice_fields(DOCTYPE))
        department = make_business_unit(unit_type="department").name
        store = make_business_unit(unit_type="retail_store").name
        warehouse = make_business_unit(unit_type="warehouse").name
        text = self._thrown(make_opening_balance_entry, business_unit=department)
        self.assertIn(f"Структурна одиниця «{department}» не є складом або роздрібним магазином", text)
        self.assertEqual(make_opening_balance_entry(business_unit=store).business_unit, store)
        filters = dict(choice_registry.choice_filters(self._doc(), "business_unit"))
        filters["name"] = ["in", [department, store, warehouse]]
        self.assertEqual(sorted(frappe.get_all("Business Unit", filters=filters, pluck="name")),
                         sorted([store, warehouse]))

    def test_warehouse_choice_excludes_marked(self):
        marked = make_business_unit(unit_type="warehouse").name
        frappe.db.set_value("Business Unit", marked, "deletion_mark", 1)
        filters = dict(choice_registry.choice_filters(self._doc(), "business_unit"))
        filters["name"] = marked
        self.assertEqual(frappe.get_all("Business Unit", filters=filters, pluck="name"), [])
