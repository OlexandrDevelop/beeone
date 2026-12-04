# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KNT-036: behavior of the Contact Info row (kind, type, line number, address and
phone presentation, components).

Source of truth: docs/контрагенти/контактна-інформація.md, "Форма запису", А1, А2.

Contract used by these tests (the developer implements exactly this surface):
- beeone_app.counterparties.contact_info: KIND_OWNERS, allowed_kinds(owner_type),
  default_kind(owner_type, existing_kinds), next_line_no(owner_type, owner),
  address_presentation(row), phone_presentation(row), phone_digits(row).
- beeone_app.counterparties.doctype.contact_info.contact_info_form: @on_create,
  @on_copy, @on_change handlers (FND-004) and read_only_fields(doc).
- Creation context (doc.flags.create_context): {"owner_type", "owner"}.
- The "clear components" confirmation uses the default key of forms.confirm().
"""

import importlib

import frappe

from beeone_app.core import api, forms
from beeone_app.tests import forms as test_forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.counterparties import make_contact_info, make_counterparty

PURE = "beeone_app.counterparties.contact_info"
FORM = "beeone_app.counterparties.doctype.contact_info.contact_info_form"
CONFIRM_TEXT = "Складові (адреса/телефон) буде очищено. Продовжити?"


def _attr(module_name, name):
    try:
        module = importlib.import_module(module_name)
        return getattr(module, name)
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError(f"{module_name}.{name} is not implemented") from exc


def row(**values):
    return frappe._dict(values)


def new_row(owner_type=None, owner=None, **values):
    forms.registry.ensure_initialized()
    context = {}
    if owner_type:
        context = {"owner_type": owner_type, "owner": owner}
    return test_forms.new("Contact Info", context=context, **values)


def phone_row(**values):
    base = {
        "doctype": "Contact Info",
        "kind": "work_phone",
        "type": "phone",
        "phone_country_code": "+380",
        "phone_area_code": "44",
        "phone_number": "1234567",
        "presentation": "+380 (44) 123-45-67",
    }
    base.update(values)
    return frappe._dict(base)


class TestKnt036ContactInfoBehavior(HiveFirmTestCase):
    """Contract tests for Contact Info field behavior (KNT-036)."""

    # ---------------------------------------------------------------- default kind

    def test_default_kind_counterparty_sequence(self):
        default_kind = _attr(PURE, "default_kind")
        self.assertEqual(default_kind("counterparty", []), "work_phone")
        self.assertEqual(default_kind("counterparty", ["work_phone"]), "email")
        self.assertEqual(default_kind("counterparty", ["work_phone", "email"]), "legal_address")
        self.assertEqual(
            default_kind("counterparty", ["work_phone", "email", "legal_address"]), "other"
        )

    def test_default_kind_contact_person(self):
        default_kind = _attr(PURE, "default_kind")
        self.assertEqual(default_kind("contact_person", []), "mobile_phone")
        self.assertEqual(default_kind("contact_person", ["mobile_phone"]), "email")
        self.assertEqual(default_kind("contact_person", ["mobile_phone", "email"]), "other")

    def test_default_kind_other_owners(self):
        default_kind = _attr(PURE, "default_kind")
        self.assertEqual(default_kind("organization", []), "work_phone")
        self.assertEqual(default_kind("lead", ["work_phone"]), "email")
        self.assertEqual(default_kind("individual", ["work_phone", "email"]), "other")

    def test_new_row_in_form_takes_default_kind(self):
        counterparty = make_counterparty()
        make_contact_info("counterparty", counterparty.name, line_no=1)
        doc = new_row("counterparty", counterparty.name)
        self.assertEqual(doc.get("kind"), "email")

    # ---------------------------------------------------------------- kind and type

    def test_kind_sets_type(self):
        for kind, expected in (("fax", "phone"), ("delivery_address", "address"), ("website", "web")):
            doc = new_row()
            test_forms.change(doc, "kind", kind)
            self.assertEqual(doc.get("type"), expected, kind)

    def test_kind_choice_legal_address_only_counterparty_org(self):
        allowed_kinds = _attr(PURE, "allowed_kinds")
        self.assertNotIn("legal_address", allowed_kinds("contact_person"))
        self.assertIn("legal_address", allowed_kinds("counterparty"))
        self.assertIn("legal_address", allowed_kinds("organization"))
        self.assertNotIn("legal_address", allowed_kinds("lead"))
        self.assertIn("work_phone", allowed_kinds("lead"))

    def test_kind_owners_restricts_only_legal_address(self):
        owners = _attr(PURE, "KIND_OWNERS")
        self.assertEqual(set(owners["legal_address"]), {"counterparty", "organization"})

    def test_kind_change_type_asks_confirmation(self):
        doc = new_row()
        test_forms.change(doc, "kind", "work_phone")
        test_forms.change(doc, "phone_number", "1234567")
        with self.assertRaises(forms.NeedConfirmation) as ctx:
            test_forms.change(doc, "kind", "email")
        self.assertEqual(ctx.exception.text, CONFIRM_TEXT)
        api.field_changed(doc, "kind", confirmed=[ctx.exception.key])
        self.assertFalse(doc.get("phone_number"))
        self.assertEqual(doc.get("type"), "email")

    def test_kind_change_same_type_keeps_components(self):
        doc = new_row()
        test_forms.change(doc, "kind", "work_phone")
        test_forms.change(doc, "phone_number", "1234567")
        test_forms.change(doc, "kind", "mobile_phone")
        self.assertEqual(doc.get("phone_number"), "1234567")
        self.assertEqual(doc.get("type"), "phone")

    # ---------------------------------------------------------------- line number

    def test_line_no_next(self):
        counterparty = make_counterparty()
        make_contact_info("counterparty", counterparty.name, line_no=1)
        make_contact_info("counterparty", counterparty.name, line_no=2, kind="email",
                          type="email", presentation="a@b.ua", phone_number="",
                          phone_area_code="", phone_country_code="", phone_digits="")
        self.assertEqual(_attr(PURE, "next_line_no")("counterparty", counterparty.name), 3)
        self.assertEqual(new_row("counterparty", counterparty.name).get("line_no"), 3)

    def test_line_no_first_for_new_owner(self):
        counterparty = make_counterparty()
        self.assertEqual(_attr(PURE, "next_line_no")("counterparty", counterparty.name), 1)

    def test_line_no_renumber_after_delete(self):
        counterparty = make_counterparty()
        rows = [
            make_contact_info(
                "counterparty", counterparty.name, line_no=n, kind="other", type="other",
                presentation=f"note {n}", phone_country_code="", phone_area_code="",
                phone_number="", phone_digits="",
            )
            for n in (1, 2, 3)
        ]
        frappe.delete_doc("Contact Info", rows[1].name, ignore_permissions=True, force=True)
        remaining = frappe.get_all(
            "Contact Info",
            filters={"owner_type": "counterparty", "owner": counterparty.name},
            fields=["name", "line_no"],
            order_by="line_no",
        )
        self.assertEqual([r.line_no for r in remaining], [1, 2])
        self.assertEqual(remaining[1].name, rows[2].name)

    def test_line_no_read_only(self):
        read_only = _attr(FORM, "read_only_fields")
        self.assertIn("line_no", read_only(new_row()))
        self.assertIn("type", read_only(new_row()))

    # ---------------------------------------------------------------- address presentation

    def test_address_presentation_example(self):
        value = _attr(PURE, "address_presentation")(row(
            postal_code="01001", region="Київська обл.", city="Київ", street="Хрещатик",
            building="1", apartment="5",
        ))
        self.assertEqual(value, "01001, Київська обл., м. Київ, вул. Хрещатик, буд. 1, оф. 5")

    def test_address_country_shown_if_not_ukraine(self):
        value = _attr(PURE, "address_presentation")(row(country="Польща", city="Варшава"))
        self.assertEqual(value, "Польща, м. Варшава")

    def test_address_ukraine_omitted(self):
        value = _attr(PURE, "address_presentation")(row(country="Україна", city="Київ"))
        self.assertEqual(value, "м. Київ")

    def test_address_skips_empty_parts(self):
        self.assertEqual(_attr(PURE, "address_presentation")(row(city="Львів")), "м. Львів")

    def test_address_components_rebuild_presentation(self):
        doc = new_row()
        test_forms.change(doc, "kind", "actual_address")
        test_forms.change(doc, "city", "Львів")
        test_forms.change(doc, "street", "Зелена")
        self.assertEqual(doc.get("presentation"), "м. Львів, вул. Зелена")

    # ---------------------------------------------------------------- phone

    def test_phone_presentation_example(self):
        value = _attr(PURE, "phone_presentation")(phone_row(phone_extension="12"))
        self.assertEqual(value, "+380 (44) 123-45-67, доб. 12")

    def test_phone_presentation_without_area_or_extension(self):
        value = _attr(PURE, "phone_presentation")(phone_row(phone_area_code=""))
        self.assertEqual(value, "+380 123-45-67")

    def test_phone_presentation_long_number_groups_last_seven(self):
        value = _attr(PURE, "phone_presentation")(phone_row(phone_area_code="", phone_number="501234567"))
        self.assertEqual(value, "+380 50-123-45-67")

    def test_phone_digits(self):
        value = _attr(PURE, "phone_digits")(phone_row(phone_extension="12"))
        self.assertEqual(value, "380441234567")

    def test_phone_digits_from_manual_presentation(self):
        value = _attr(PURE, "phone_digits")(phone_row(
            phone_country_code="", phone_area_code="", phone_number="",
            presentation="+380 (50) 111-22-33",
        ))
        self.assertEqual(value, "380501112233")

    def test_phone_digits_empty_for_non_phone(self):
        value = _attr(PURE, "phone_digits")(row(type="email", presentation="a@b.ua", phone_number="123"))
        self.assertFalse(value)

    def test_phone_components_rebuild_presentation_and_digits(self):
        doc = new_row()
        test_forms.change(doc, "kind", "work_phone")
        test_forms.change(doc, "phone_area_code", "44")
        test_forms.change(doc, "phone_number", "1234567")
        self.assertEqual(doc.get("presentation"), "+380 (44) 123-45-67")
        self.assertEqual(doc.get("phone_digits"), "380441234567")

    # ---------------------------------------------------------------- presentation

    def test_email_normalized(self):
        doc = new_row()
        test_forms.change(doc, "kind", "email")
        test_forms.change(doc, "presentation", "  Petrenko@Alfa.UA ")
        self.assertEqual(doc.get("presentation"), "petrenko@alfa.ua")

    def test_manual_address_clears_components(self):
        doc = new_row()
        test_forms.change(doc, "kind", "actual_address")
        test_forms.change(doc, "city", "Київ")
        test_forms.change(doc, "street", "Хрещатик")
        test_forms.change(doc, "presentation", "Київ, Хрещатик 1")
        self.assertFalse(doc.get("city"))
        self.assertFalse(doc.get("street"))
        self.assertEqual(doc.get("presentation"), "Київ, Хрещатик 1")

    def test_web_and_other_presentation_manual(self):
        doc = new_row()
        test_forms.change(doc, "kind", "website")
        test_forms.change(doc, "presentation", "Example.com/Path")
        self.assertEqual(doc.get("presentation"), "Example.com/Path")

    def test_components_make_presentation_read_only(self):
        read_only = _attr(FORM, "read_only_fields")
        doc = new_row()
        test_forms.change(doc, "kind", "actual_address")
        self.assertNotIn("presentation", read_only(doc))
        test_forms.change(doc, "city", "Київ")
        self.assertIn("presentation", read_only(doc))

    # ---------------------------------------------------------------- defaults and copy

    def test_defaults_country_and_phone_code(self):
        doc = new_row()
        self.assertEqual(doc.get("country"), "Україна")
        self.assertEqual(doc.get("phone_country_code"), "+380")
        self.assertFalse(doc.get("comment"))

    def test_copy_keeps_components_and_comment(self):
        counterparty = make_counterparty()
        source = make_contact_info(
            "counterparty", counterparty.name, line_no=1, kind="actual_address", type="address",
            presentation="м. Київ", country="Польща", city="Київ", comment="Офіс",
            phone_country_code="", phone_area_code="", phone_number="", phone_digits="",
        )
        copied = test_forms.copy(source)
        self.assertEqual(copied.get("city"), "Київ")
        self.assertEqual(copied.get("country"), "Польща")
        self.assertEqual(copied.get("comment"), "Офіс")
        self.assertEqual(copied.get("line_no"), source.line_no)
