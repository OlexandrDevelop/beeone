# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3119: the mode of the FOP on the demo showcase, the open chat on a wide screen, the first run on a phone, the way back to the simple mode."""

from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.company import fop_mode
from beeone_app.company.page.accounting_settings import accounting_settings
from beeone_app.company.page.fop_settings import fop_settings
from beeone_app.company.settings import ADMIN_ROLE, clear_settings_cache, get_setting
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.company.test_fop_mode import fop
from beeone_app.tests.factories.company import make_user

APP = Path(__file__).resolve().parents[2]
CORE = APP.parents[1] / "core" / "frappe"


class TestFopDemoShowcase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(clear_settings_cache)
        self.org = fop()
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        clear_settings_cache()

    def as_visitor(self):
        """The shared demo visitor: a System Manager that is not Administrator."""
        user = make_user(roles=["System Manager", ADMIN_ROLE]).name
        previous = frappe.session.user
        frappe.set_user(user)
        self.addCleanup(frappe.set_user, previous)

    # AC1
    def test_visitor_of_the_showcase_cannot_turn_the_simple_mode_off(self):
        fop_mode.enable(self.org)
        self.as_visitor()
        with patch.dict(frappe.conf, {"beeone_demo_mode": 1}):
            self.assertTrue(fop_mode.demo_showcase())
            with self.assertRaises(frappe.PermissionError) as ctx:
                fop_mode.set_mode(simple=0)
            self.assertIn(fop_mode.DEMO_LOCKED, str(ctx.exception))
            self.assertTrue(fop_mode.is_fop_mode())
            self.assertEqual(fop_settings.get_settings()["demo_locked"], 1)
            # the options that the mode switched off stay off: nothing was restored
            self.assertFalse(get_setting("use_payroll"))

    def test_administrator_and_ordinary_sites_are_not_locked(self):
        fop_mode.enable(self.org)
        with patch.dict(frappe.conf, {"beeone_demo_mode": 1}):
            self.assertFalse(fop_mode.demo_showcase())  # Administrator (the nightly reset, the operator)
        self.as_visitor()
        self.assertFalse(fop_mode.demo_showcase())  # not a demo site
        self.assertEqual(fop_settings.get_settings()["demo_locked"], 0)
        self.assertFalse(fop_mode.set_mode(simple=0)["fop_mode"])

    def test_ordinary_demo_in_the_extended_mode_is_not_a_showcase(self):
        self.as_visitor()
        with patch.dict(frappe.conf, {"beeone_demo_mode": 1}):
            self.assertFalse(fop_mode.is_fop_mode())
            self.assertFalse(fop_mode.demo_showcase())

    def test_button_is_replaced_by_the_explanation_in_the_demo(self):
        js = (APP / "company/page/fop_settings/fop_settings.js").read_text(encoding="utf-8")
        self.assertIn("S.demo_locked ?", js)
        self.assertIn("У демо недоступно", js)

    # AC5: the way back, as the dialog says it
    def test_way_back_from_the_extended_mode_through_the_accounting_settings(self):
        frappe.db.set_single_value("BeeOne Settings", "use_payroll", 1)
        clear_settings_cache()
        fop_mode.enable(self.org)
        self.assertFalse(get_setting("use_payroll"))
        fop_mode.set_mode(simple=0)  # the extended mode: the options come back
        self.assertTrue(get_setting("use_payroll"))
        self.assertFalse(fop_mode.is_fop_mode())
        # «Налаштування» → «Параметри обліку» → «Облікова політика» (page «Налаштування обліку») → «Простий режим ФОП»
        res = accounting_settings.save({"use_fop_mode": 1}, confirmed=1)
        self.assertTrue(res["saved"], res)
        self.assertTrue(fop_mode.is_fop_mode())
        self.assertFalse(get_setting("use_payroll"))
        res = accounting_settings.save({"use_fop_mode": 0}, confirmed=1)
        self.assertTrue(res["saved"], res)
        self.assertFalse(fop_mode.is_fop_mode())
        self.assertTrue(get_setting("use_payroll"))

    def test_dialog_names_the_real_path(self):
        js = (APP / "company/page/fop_settings/fop_settings.js").read_text(encoding="utf-8")
        self.assertIn("«Налаштування» → «Параметри обліку» → «Облікова політика» → «Простий режим ФОП»", js)
        desk = (APP / "core/desk.py").read_text(encoding="utf-8")
        self.assertIn('("Облікова політика", "accounting-settings")', desk)
        self.assertIn("'Простий режим ФОП'", (APP / "company/page/accounting_settings/accounting_settings.py").read_text(encoding="utf-8"))


class TestClientSources(BeeOneTestCase):
    """The client code has no browser test: the sources are checked."""

    def read(self, base, path):
        return (base / path).read_text(encoding="utf-8")

    # AC2
    def test_open_chat_narrows_the_desk_on_a_wide_screen(self):
        scss = self.read(CORE, "public/scss/beeone/shell/_assistant.scss")
        self.assertIn("body:not(.bo-compact) #bo-app.bo-ai-on #bo-desk {\n\tmargin-right: min(440px, 100vw);", scss)
        self.assertIn("width: min(440px, 100vw);", scss)  # the same width as the panel
        # the desk is observed: the windows are laid out again within the narrow desk
        self.assertIn("new ResizeObserver", self.read(CORE, "public/js/beeone/shell/windows.js"))
        self.assertIn('classList.add("bo-ai-on")', self.read(CORE, "public/js/beeone/shell/assistant.js"))

    # AC3
    def test_no_tip_under_the_window_and_no_early_error_marks(self):
        tips = self.read(CORE, "public/js/beeone/shell/no_tooltips.js")
        self.assertIn('matchMedia("(pointer: coarse)")', tips)
        self.assertIn("[role=dialog]", tips)
        scss = self.read(CORE, "public/scss/beeone/shell/_setup.scss")
        self.assertIn(".bo-setup-form:not(.is-tried) .has-error .control-label::before {\n\tcontent: none;", scss)
        self.assertIn(".bo-setup-form .form-column {\n\tpadding-left: 0;", scss)
        wizard = self.read(CORE, "public/js/beeone/setup/wizard.js")
        self.assertEqual(wizard.count('addClass("is-tried")'), 2)

    # AC4
    def test_assistant_button_leaves_the_action_buttons(self):
        css = self.read(APP, "public/css/beeone_fop_desk.css")
        self.assertIn("body.bo-fop-desk.bo-compact .bo-ai-fab { right: auto; left: 12px;", css)
        self.assertIn("body.bo-fop-setup.bo-compact .bo-ai-fab { display: none; }", css)
        scss = self.read(CORE, "public/scss/beeone/shell/_assistant.scss")
        self.assertIn("body.bo-compact:has(.bo-setup-wizard) .bo-ai-fab {\n\tdisplay: none;", scss)
