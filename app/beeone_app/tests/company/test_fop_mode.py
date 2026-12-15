# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Режим ФОП T1: опція use_fop_mode, eligible/enable/disable/set_mode, fop_premium."""

from unittest.mock import patch

import frappe

from beeone_app.company import fop_mode
from beeone_app.company.settings import clear_settings_cache, get_setting
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_accounting_policy, make_organization, make_user


def fop(tax_system="simplified_3", vat_payer=0, kind="individual_entrepreneur"):
    org = make_organization(legal_entity_kind=kind)
    extra = {"single_tax_rate": 5} if tax_system == "simplified_3" else {}
    if kind == "individual_entrepreneur":
        extra.update(ssc_self_payer=1, ssc_base_kind="minimum")
    if vat_payer:
        frappe.db.set_value("Organization", org.name, "vat_number", "123456789012")
        extra_vat = {"vat_return_periodicity": "quarter"}
    else:
        extra_vat = {}
    make_accounting_policy(organization=org.name, **extra_vat, tax_system=tax_system, vat_payer=vat_payer, **extra)
    return org.name


class TestFopMode(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        # the settings cache lives outside the rolled back transaction
        self.addCleanup(clear_settings_cache)

    def set_options(self, **values):
        for name, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def test_eligible(self):
        self.assertTrue(fop_mode.eligible(fop()))
        self.assertTrue(fop_mode.eligible(fop("simplified_1")))
        self.assertFalse(fop_mode.eligible(fop(kind="legal_entity")))
        self.assertFalse(fop_mode.eligible(fop("general")))
        self.assertFalse(fop_mode.eligible(fop("simplified_3", vat_payer=1)))
        self.assertFalse(fop_mode.eligible(None))

    def test_enable_refused_for_not_eligible(self):
        for org in (fop(kind="legal_entity"), fop("general"), fop("simplified_3", vat_payer=1)):
            with self.assertRaises(frappe.ValidationError) as ctx:
                fop_mode.enable(org)
            self.assertIn(fop_mode.NOT_ELIGIBLE, str(ctx.exception))
        self.assertFalse(fop_mode.is_fop_mode())

    def test_enable_disable_restores_options(self):
        from frappe.beeone.plan_limits import plan_name  # noqa: F401 (module import check)

        org = fop()
        self.set_options(use_vat_accounting=0, use_payroll=1, use_fixed_assets=1, use_retail=0, use_crm=1, use_production=0)
        banks, books = frappe.db.count("Bank Receipt"), frappe.db.count("Tax Book Entry")
        fop_mode.enable(org)
        self.assertTrue(fop_mode.is_fop_mode())
        for name in fop_mode.SWITCHED_OFF:
            self.assertFalse(get_setting(name), name)
        fop_mode.enable(org)  # repeated call keeps the saved values
        fop_mode.disable()
        self.assertFalse(fop_mode.is_fop_mode())
        self.assertEqual(
            [int(bool(get_setting(n))) for n in fop_mode.SWITCHED_OFF], [0, 1, 1, 0, 1, 0]
        )
        self.assertEqual(frappe.db.count("Bank Receipt"), banks)
        self.assertEqual(frappe.db.count("Tax Book Entry"), books)

    def test_set_mode_role(self):
        user = make_user(roles=["Касир"]).name
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            with self.assertRaises(frappe.PermissionError):
                fop_mode.set_mode(0)
        finally:
            frappe.set_user(previous)

    def test_set_mode_not_eligible_message(self):
        with patch.object(fop_mode, "eligible", return_value=False):
            with self.assertRaises(frappe.ValidationError) as ctx:
                fop_mode.set_mode(1)
        self.assertIn(fop_mode.NOT_ELIGIBLE, str(ctx.exception))

    def test_set_mode_administrator_switches(self):
        with patch.object(fop_mode, "eligible", return_value=True):
            self.assertTrue(fop_mode.set_mode(1)["fop_mode"])
        self.assertFalse(fop_mode.set_mode(0)["fop_mode"])

    def test_fop_premium(self):
        """2026-12-15: every plan has the features of the mode (the plans differ only by organizations and users)."""
        from frappe.beeone import plan_limits

        self.assertTrue(fop_mode.fop_premium())
        with patch.dict(frappe.conf, {"beeone_cloud": 1}):
            for plan in ("ФОП", "Бізнес", "Підприємство"):
                with patch.object(plan_limits, "plan_name", return_value=plan):
                    self.assertTrue(fop_mode.fop_premium())

    def test_free_plan_keeps_simple_mode(self):
        from frappe.beeone import plan_limits

        with patch.dict(frappe.conf, {"beeone_cloud": 1}):
            with patch.object(plan_limits, "plan_name", return_value="ФОП"):
                self.assertTrue(fop_mode.simple_only())
                with self.assertRaises(frappe.PermissionError):
                    fop_mode.disable()
            with patch.object(plan_limits, "plan_name", return_value="Бізнес"):
                self.assertFalse(fop_mode.simple_only())
        self.assertFalse(fop_mode.simple_only())  # not in the cloud
