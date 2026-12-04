# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ROZ-302: cashier mode — the setting pos_only, the guard of the server, the boot flag, the automatic setup.

Source of truth: docs/компанія/налаштування-користувачів.md («Робоче місце касира»),
docs/роздріб/робоче-місце-касира.md («Режим касира»).
"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.retail import kiosk
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.retail import make_pos_register


def _settings(**values):
    doc = frappe.get_doc("BeeOne Settings")
    old = {k: doc.get(k) for k in values}
    frappe.db.set_single_value("BeeOne Settings", values)
    from beeone_app.company.settings import clear_settings_cache

    clear_settings_cache()
    return old


class TestRoz302CashierMode(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self._old = _settings(use_retail=1)
        self.org = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=1)[0]
        self.user = make_user(roles=["Касир"]).name

    def tearDown(self):
        frappe.set_user("Administrator")
        kiosk.clear_cache(self.user)
        super().tearDown()

    def _defaults(self, **values):
        name = frappe.db.get_value("User Default", {"user": self.user})
        doc = frappe.get_doc("User Default", name) if name else frappe.get_doc({"doctype": "User Default", "user": self.user})
        doc.update(values)
        return doc

    def _enable(self):
        doc = self._defaults(pos_only=1, organization=self.org)
        doc.save(ignore_permissions=True) if not doc.is_new() else doc.insert(ignore_permissions=True)
        kiosk.clear_cache(self.user)
        return doc

    def _request(self, path, form=None, method="GET"):
        frappe.local.request = SimpleNamespace(path=path, method=method)
        frappe.local.form_dict = frappe._dict(form or {})

    def test_field_and_visibility(self):
        field = frappe.get_meta("User Default").get_field("pos_only")
        self.assertEqual(field.fieldtype, "Check")
        self.assertIn("use_retail", field.depends_on)

    def test_requires_use_retail(self):
        _settings(use_retail=0)
        doc = self._defaults(pos_only=1, organization=self.org)
        self.assertFrappeError(lambda: doc.save(ignore_permissions=True) if not doc.is_new() else doc.insert(ignore_permissions=True), "Роздріб вимкнено в налаштуваннях обліку")

    def test_only_admin_or_head_changes(self):
        frappe.set_user(self.user)
        doc = self._defaults(pos_only=1, organization=self.org)
        self.assertFrappeError(lambda: doc.save(ignore_permissions=True) if not doc.is_new() else doc.insert(ignore_permissions=True), "Недостатньо прав для зміни режиму касира")

    def test_requires_organization(self):
        orgs = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
        if len(orgs) < 2:
            from beeone_app.tests.factories.company import make_organization

            make_organization()
        doc = self._defaults(pos_only=1, organization=None)
        self.assertFrappeError(lambda: doc.save(ignore_permissions=True) if not doc.is_new() else doc.insert(ignore_permissions=True), "Вкажіть основну організацію користувача")

    def test_sessions_closed_on_enable(self):
        with patch("frappe.sessions.clear_sessions") as clear:
            self._enable()
        clear.assert_called_once()
        self.assertEqual(clear.call_args.kwargs.get("user"), self.user)

    def test_guard_blocks_other_methods(self):
        self._enable()
        frappe.set_user(self.user)
        self._request("/api/method/frappe.client.get_list", {"doctype": "Sales Shipment"})
        self.assertRaises(frappe.PermissionError, kiosk.guard)
        self._request("/api/resource/Item")
        self.assertRaises(frappe.PermissionError, kiosk.guard)
        frappe.set_user("Administrator")
        events = frappe.get_all("POS Event Log", filters={"event": "kiosk.blocked", "user": self.user}, fields=["data"])
        self.assertTrue(any("frappe.client.get_list" in str(e.data) for e in events))

    def test_guard_allows_pos_methods(self):
        self._enable()
        frappe.set_user(self.user)
        for path, form in (
            ("/api/method/beeone_app.retail.page.pos_workplace.pos_workplace.get_state", {}),
            ("/api/method/beeone_app.retail.pos_log.write", {}),
            ("/api/method/beeone_app.retail.agent.pair", {}),
            ("/api/method/frappe.desk.search.search_link", {"doctype": "Item"}),
            ("/api/method/logout", {}),
            ("/app/pos-workplace", {}),
            ("/assets/beeone_app/js/beeone_kiosk.js", {}),
        ):
            self._request(path, form)
            kiosk.guard()
        self._request("/api/method/frappe.desk.search.search_link", {"doctype": "Sales Shipment"})
        self.assertRaises(frappe.PermissionError, kiosk.guard)

    def test_guard_ignores_regular_users(self):
        frappe.set_user(self.user)
        self._request("/api/method/frappe.client.get_list", {"doctype": "Sales Shipment"})
        kiosk.guard()

    def test_boot_flag(self):
        self._enable()
        frappe.set_user(self.user)
        boot = frappe._dict(beeone_shell={"enabled": 1})
        kiosk.boot(boot)
        self.assertEqual(boot.beeone_pos_only, 1)
        self.assertEqual(boot.beeone_shell["enabled"], 0)
        self.assertEqual(boot.home_page, "pos-workplace")
        frappe.set_user("Administrator")
        other = frappe._dict(beeone_shell={"enabled": 1})
        kiosk.boot(other)
        self.assertEqual(other.beeone_pos_only, 0)
        self.assertEqual(other.beeone_shell["enabled"], 1)

    def test_autosetup_creates_register(self):
        self._enable()
        name = kiosk.ensure_register(self.user)
        register = frappe.get_doc("POS Register", name)
        self.assertEqual(register.organization, self.org)
        self.assertEqual([(c.user, c.can_close_shift) for c in register.cashiers], [(self.user, 1)])
        self.assertTrue(register.price_type)
        self.assertEqual(frappe.db.get_value("Price Type", register.price_type, "for_sale"), 1)
        self.assertEqual(register.currency, get_setting("accounting_currency") or "UAH")
        self.assertTrue(frappe.db.exists("POS Event Log", {"event": "kiosk.autosetup", "pos_register": name}))

    def test_autosetup_idempotent(self):
        self._enable()
        first = kiosk.ensure_register(self.user)
        count = frappe.db.count("POS Register")
        self.assertEqual(kiosk.ensure_register(self.user), first)
        self.assertEqual(frappe.db.count("POS Register"), count)

    def test_autosetup_existing_cashier(self):
        # the contract of the factory register is settled in its own currency: «Облік у валютах» (KOM-010)
        _settings(use_multi_currency=1)
        register = make_pos_register(cashiers=[{"user": self.user}]).name
        self._enable()
        count = frappe.db.count("POS Register")
        self.assertEqual(kiosk.ensure_register(self.user), register)
        self.assertEqual(frappe.db.count("POS Register"), count)
