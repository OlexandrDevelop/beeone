# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KNT-011: behavior of the counterparty flags (customer / supplier / other,
consignor / commission agent, branch code).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Шапка".
"""

import importlib

import frappe

from beeone_app.tests import forms as test_forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_currency, make_beeone_settings
from beeone_app.tests.factories.counterparties import (
    make_counterparty,
    make_counterparty_contract,
    make_counterparty_group,
)

FORM = "beeone_app.counterparties.doctype.counterparty.counterparty_form"
ROLES = "beeone_app.counterparties.roles"
FLAGS = ("is_customer", "is_supplier", "is_other_party")


def _attr(module_name, name):
    try:
        module = importlib.import_module(module_name)
        return getattr(module, name)
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError(f"{module_name}.{name} is not implemented") from exc


def visible_fields(doc):
    return set(_attr(FORM, "visible_fields")(doc))


def new_counterparty(context=None, **values):
    from beeone_app.core import forms

    forms.registry.ensure_initialized()
    return test_forms.new("Counterparty", context=context, **values)


def set_options(**values):
    """Switch functional options; fills the mandatory accounting settings when empty."""
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
        values["accounting_currency"] = make_currency().name
    start = frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
    if not start or str(start) < "1900":
        values["accounting_start_date"] = "2026-01-01"
    return make_beeone_settings(**values)


def flags(doc):
    return tuple(int(doc.get(f) or 0) for f in FLAGS)


class TestKnt011CounterpartyFlags(HiveFirmTestCase):
    """Contract tests for the flag behavior of Counterparty (KNT-011)."""

    # ---------------------------------------------------------------- creation context

    def test_default_is_customer(self):
        doc = new_counterparty()
        self.assertEqual(flags(doc), (1, 0, 0))

    def test_context_customers_list(self):
        doc = new_counterparty({"list": "customers"})
        self.assertEqual(flags(doc), (1, 0, 0))

    def test_context_suppliers_list(self):
        doc = new_counterparty({"list": "suppliers"})
        self.assertEqual(flags(doc), (0, 1, 0))

    def test_context_segment_list(self):
        self.assertEqual(flags(new_counterparty({"list": "segment"})), (0, 0, 0))

    def test_context_group_list(self):
        self.assertEqual(flags(new_counterparty({"list": "group"})), (0, 0, 0))

    def test_new_consignor_agent_and_branch_empty(self):
        doc = new_counterparty({"list": "suppliers"})
        self.assertEqual(int(doc.get("is_consignor") or 0), 0)
        self.assertEqual(int(doc.get("is_commission_agent") or 0), 0)
        self.assertFalse(doc.get("branch_code"))

    # ---------------------------------------------------------------- copy

    def test_copy_keeps_flags(self):
        source = make_counterparty(is_customer=0, is_supplier=1, is_other_party=1)
        copied = test_forms.copy(source)
        self.assertEqual(flags(copied), (0, 1, 1))

    def test_copy_keeps_consignor_and_agent(self):
        source = make_counterparty(is_consignor=1, is_commission_agent=1)
        copied = test_forms.copy(source)
        self.assertEqual(int(copied.get("is_consignor") or 0), 1)
        self.assertEqual(int(copied.get("is_commission_agent") or 0), 1)

    def test_branch_code_empty_on_create_and_copy(self):
        self.assertFalse(new_counterparty().get("branch_code"))
        source = make_counterparty(itn="123456789012", branch_code="0001")
        self.assertEqual(source.branch_code, "0001")
        copied = test_forms.copy(source)
        self.assertFalse(copied.get("branch_code"))

    # ---------------------------------------------------------------- ensure_role

    def test_ensure_role_adds_supplier(self):
        ensure_role = _attr(ROLES, "ensure_role")
        counterparty = make_counterparty(is_customer=1, is_supplier=0)
        ensure_role(counterparty.name, "supplier")
        values = frappe.db.get_value(
            "Counterparty", counterparty.name, ["is_customer", "is_supplier"], as_dict=True
        )
        self.assertEqual(int(values.is_supplier), 1)
        self.assertEqual(int(values.is_customer), 1)

    def test_ensure_role_adds_customer(self):
        ensure_role = _attr(ROLES, "ensure_role")
        counterparty = make_counterparty(is_customer=0, is_supplier=1)
        ensure_role(counterparty.name, "customer")
        values = frappe.db.get_value(
            "Counterparty", counterparty.name, ["is_customer", "is_supplier"], as_dict=True
        )
        self.assertEqual(int(values.is_customer), 1)
        self.assertEqual(int(values.is_supplier), 1)

    def test_ensure_role_noop_when_present(self):
        ensure_role = _attr(ROLES, "ensure_role")
        counterparty = make_counterparty(is_customer=1, is_supplier=1)
        frappe.db.set_value(
            "Counterparty", counterparty.name, "modified", "2026-01-01 10:00:00",
            update_modified=False,
        )
        ensure_role(counterparty.name, "supplier")
        ensure_role(counterparty.name, "customer")
        self.assertEqual(
            str(frappe.db.get_value("Counterparty", counterparty.name, "modified")),
            "2026-01-01 10:00:00",
        )

    def test_ensure_role_does_not_touch_other_flags(self):
        ensure_role = _attr(ROLES, "ensure_role")
        counterparty = make_counterparty(is_customer=0, is_supplier=0, is_other_party=1)
        ensure_role(counterparty.name, "customer")
        self.assertEqual(
            flags(frappe.db.get_value("Counterparty", counterparty.name, list(FLAGS), as_dict=True)),
            (1, 0, 1),
        )

    def test_unflag_does_not_change_documents(self):
        counterparty = make_counterparty(is_customer=1, is_supplier=1)
        contract = make_counterparty_contract(counterparty=counterparty.name)
        before = frappe.db.get_value(
            "Counterparty Contract", contract.name, ["counterparty", "modified"], as_dict=True
        )
        counterparty.reload()
        counterparty.is_customer = 0
        counterparty.save(ignore_permissions=True)
        after = frappe.db.get_value(
            "Counterparty Contract", contract.name, ["counterparty", "modified"], as_dict=True
        )
        self.assertEqual(before, after)
        self.assertEqual(int(frappe.db.get_value("Counterparty", counterparty.name, "is_customer")), 0)

    # ---------------------------------------------------------------- visibility

    def test_flags_visible_for_element(self):
        set_options(use_commission_in=0, use_commission_out=0)
        visible = visible_fields(make_counterparty())
        for field in FLAGS:
            self.assertIn(field, visible)

    def test_consignor_hidden_without_option(self):
        set_options(use_commission_in=0)
        self.assertNotIn("is_consignor", visible_fields(make_counterparty()))
        set_options(use_commission_in=1)
        self.assertIn("is_consignor", visible_fields(make_counterparty()))

    def test_commission_agent_visibility(self):
        set_options(use_commission_out=0, use_commission_in=0)
        visible = visible_fields(make_counterparty())
        self.assertNotIn("is_commission_agent", visible)
        set_options(use_commission_out=1, use_commission_in=0)
        visible = visible_fields(make_counterparty())
        self.assertIn("is_commission_agent", visible)
        self.assertNotIn("is_consignor", visible)

    def test_branch_visibility(self):
        set_options(use_vat_accounting=1)
        self.assertIn("branch_code", visible_fields(make_counterparty(itn="123456789012")))
        self.assertNotIn("branch_code", visible_fields(make_counterparty()))
        set_options(use_vat_accounting=0)
        self.assertNotIn("branch_code", visible_fields(make_counterparty(itn="123456789012")))

    def test_flags_hidden_for_group(self):
        set_options(use_commission_in=1, use_commission_out=1, use_vat_accounting=1)
        visible = visible_fields(make_counterparty_group())
        for field in FLAGS + ("is_consignor", "is_commission_agent", "branch_code"):
            self.assertNotIn(field, visible)

    # ---------------------------------------------------------------- invoice number suffix

    def test_invoice_number_suffix(self):
        suffix = _attr(FORM, "invoice_number_suffix")
        branch = make_counterparty(itn="123456789012", branch_code="0001")
        plain = make_counterparty()
        self.assertEqual(suffix(branch.name), "/0001")
        self.assertEqual(suffix(plain.name), "")
