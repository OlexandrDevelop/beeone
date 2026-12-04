# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Behaviour tests of Fiscal Device Setting form (ROZ-020).

Single source of truth: docs/роздріб/фіскальні-пристрої.md
Section: Поведінка полів › Шапка › Код, Найменування, Організація, Провайдер,
Дозволити офлайн-режим, Максимальна тривалість офлайн, Ключ КЕП, Тестовий режим.

Task specification vs docs / environment (specification is not changed):
- the specification test «first save in an empty base gets 000000001» cannot run on the shared
  stack (the base is not empty): the code is checked as a 9-digit zero-padded number and the next
  one as previous + 1.
- the tax parameter `prro_offline_limit_hours` cannot be overridden for an organization (the
  Tax Parameter check forbids it): the tests write global records with different valid_from dates
  (the latest valid_from up to today wins).
"""

import frappe

from beeone_app.core import api, forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_organization, make_user, make_user_default
from beeone_app.tests.factories.retail import make_fiscal_device_setting
from beeone_app.tests.factories.tax_reporting import make_reporting_setting, make_tax_parameter
from beeone_app.tests.forms import change, copy, new

DOCTYPE = "Fiscal Device Setting"
FOREIGN_TEXT = "Облікові дані іншого провайдера буде видалено"


def _number() -> str:
    return "4" + make_tag(9, "0123456789")


class TestRoz020FdBehavior(HiveFirmTestCase):
    def test_code_assigned_on_first_save(self):
        first = make_fiscal_device_setting()
        self.assertRegex(first.code, r"^\d{9}$")
        second = make_fiscal_device_setting()
        self.assertRegex(second.code, r"^\d{9}$")
        self.assertEqual(int(second.code), int(first.code) + 1)

    def test_default_organization(self):
        organization = make_organization()
        user = make_user()
        # a new user gets its settings record automatically (KOM-164): its organization is set there
        name = frappe.db.get_value("User Default", {"user": user.name})
        if name:
            settings = frappe.get_doc("User Default", name)
            settings.organization = organization.name
            settings.save(ignore_permissions=True)
        else:
            make_user_default(user=user.name, organization=organization.name)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            doc = new(DOCTYPE)
        finally:
            frappe.set_user(previous)
        self.assertEqual(doc.organization, organization.name)
        self.assertEqual(doc.allow_offline, 0)
        self.assertEqual(doc.test_mode, 0)

    def test_title_filled_on_provider_and_number(self):
        doc = new(DOCTYPE, organization=make_organization().name)
        number = _number()
        change(doc, "provider", "checkbox")
        change(doc, "fiscal_number", number)
        self.assertEqual(doc.title, f"Checkbox {number}")

    def test_title_not_overwritten_when_edited(self):
        doc = new(DOCTYPE, organization=make_organization().name, title="Каса №1")
        change(doc, "provider", "checkbox")
        change(doc, "fiscal_number", _number())
        self.assertEqual(doc.title, "Каса №1")

    def test_provider_change_asks_to_clear_foreign_secrets(self):
        doc = new(DOCTYPE, organization=make_organization().name, provider="checkbox", provider_login="cashier1")
        doc.provider = "dps_prro"
        with self.assertRaises(forms.NeedConfirmation) as ctx:
            api.field_changed(doc, "provider")
        self.assertEqual(ctx.exception.text, FOREIGN_TEXT)
        api.field_changed(doc, "provider", confirmed=[ctx.exception.key])
        self.assertFalse(doc.provider_login)

    def test_provider_change_without_foreign_values_no_prompt(self):
        doc = new(DOCTYPE, organization=make_organization().name, provider="checkbox")
        change(doc, "provider", "dps_prro")
        self.assertEqual(doc.provider, "dps_prro")

    def test_emulator_sets_test_mode(self):
        doc = new(DOCTYPE, organization=make_organization().name)
        self.assertEqual(doc.test_mode, 0)
        change(doc, "provider", "emulator")
        self.assertEqual(doc.test_mode, 1)

    def test_organization_change_clears_kep(self):
        first = make_organization()
        setting = make_reporting_setting(organization=first.name)
        doc = new(DOCTYPE, organization=first.name, provider="checkbox", kep_setting=setting.name)
        change(doc, "organization", make_organization().name)
        self.assertFalse(doc.kep_setting)

    def test_single_kep_setting_autofilled(self):
        organization = make_organization()
        setting = make_reporting_setting(organization=organization.name)
        doc = new(DOCTYPE, organization=make_organization().name, provider="dps_prro")
        change(doc, "organization", organization.name)
        self.assertEqual(doc.kep_setting, setting.name)

    def test_allow_offline_fills_limit_from_tax_parameter(self):
        today = frappe.utils.today()
        for value, valid_from in ((36, frappe.utils.add_days(today, -1)), (24, today)):
            make_tax_parameter(parameter="prro_offline_limit_hours", value=value, valid_from=valid_from)
            doc = new(DOCTYPE, organization=make_organization().name, provider="checkbox")
            change(doc, "allow_offline", 1)
            self.assertEqual(doc.offline_limit_hours, value)

    def test_allow_offline_off_clears_limit(self):
        doc = new(DOCTYPE, organization=make_organization().name, provider="checkbox")
        change(doc, "allow_offline", 1)
        self.assertTrue(doc.offline_limit_hours)
        change(doc, "allow_offline", 0)
        self.assertFalse(doc.offline_limit_hours)

    def test_copy_clears_secrets_and_number(self):
        number = _number()
        source = make_fiscal_device_setting(
            provider="checkbox", fiscal_number=number, title=f"Checkbox {number}", serial_number="SN-" + number,
            license_key="license-" + number, provider_login="cashier1", provider_password="pin-" + number,
            connection_state="online", last_check=frappe.utils.now(),
        )
        doc = copy(source)
        self.assertFalse(doc.fiscal_number)
        self.assertFalse(doc.serial_number)
        self.assertFalse(doc.license_key)
        self.assertFalse(doc.provider_password)
        self.assertFalse(doc.connection_state)
        self.assertFalse(doc.last_check)
        self.assertEqual(doc.title, f"Checkbox {number} (копія)")
        self.assertEqual(doc.provider, "checkbox")
        self.assertEqual(doc.provider_login, "cashier1")
        self.assertFalse(doc.code)
        doc.fiscal_number = _number()
        # the cleared secrets are entered anew: Checkbox needs them (docs «Вкажіть ключ ліцензії»)
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc(doc.as_dict()).insert(ignore_permissions=True)
        self.assertIn("Вкажіть ключ ліцензії", str(ctx.exception))
        doc.license_key = "license-" + doc.fiscal_number
        doc.provider_password = "pin-" + doc.fiscal_number
        doc.insert(ignore_permissions=True)
        self.assertRegex(doc.code, r"^\d{9}$")
        self.assertNotEqual(doc.code, source.code)
