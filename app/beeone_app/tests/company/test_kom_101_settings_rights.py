# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-101 contract: docs/компанія/константи.md (Загальні правила: Зберігання, Хто змінює, Журнал змін; Перевірки).

Only the «Адміністратор» changes BeeOne Settings (checked by the server); every change clears the cache,
is published to open forms and is written to the change log. Reading through get_setting needs no role.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user

DOCTYPE = "BeeOne Settings"
MESSAGE = "Недостатньо прав для зміни налаштувань обліку"
EVENT = "beeone_settings_changed"
ADMIN = "Адміністратор"
DENIED = (frappe.ValidationError, frappe.PermissionError, PermissionError)


class TestKom101SettingsRights(HiveFirmTestCase):
    # ------------------------------------------------------------------ helpers

    def _user(self, role):
        return make_user(roles=[role]).name

    @contextmanager
    def _session(self, user_name):
        previous = frappe.session.user
        frappe.set_user(user_name)
        try:
            yield
        finally:
            frappe.set_user(previous)

    def _set_as_system(self, **values):
        """Put a value into the Single record bypassing the rules under test (as the system does)."""
        from beeone_app.tests.factories.company import make_currency

        # the required constants that the defaults (KOM-100) fill; the rights check is not about them
        if not frappe.db.get_single_value(DOCTYPE, "accounting_currency"):
            frappe.db.set_single_value(DOCTYPE, "accounting_currency", make_currency().name)
        if str(frappe.db.get_single_value(DOCTYPE, "accounting_start_date") or "").strip() in ("", "None", "0001-01-01"):
            frappe.db.set_single_value(DOCTYPE, "accounting_start_date", "2026-01-01")
        for key, value in values.items():
            frappe.db.set_single_value(DOCTYPE, key, value)
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()

    def _save_as(self, user_name, **values):
        with self._session(user_name):
            doc = frappe.get_doc(DOCTYPE)
            doc.update(values)
            doc.save()
        return doc

    def _save_ignoring_perms_as(self, user_name, **values):
        """Skip the DocType permission layer: the validate check itself must refuse."""
        with self._session(user_name):
            doc = frappe.get_doc(DOCTYPE)
            doc.update(values)
            doc.flags.ignore_permissions = True
            doc.save()
        return doc

    def _stored(self, fieldname):
        return frappe.db.get_single_value(DOCTYPE, fieldname)

    def _assert_denied_with_message(self, user_name, **values):
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._save_ignoring_perms_as(user_name, **values)
        self.assertIn(MESSAGE, str(ctx.exception))

    def _versions(self):
        return frappe.get_all(
            "Version",
            filters={"ref_doctype": DOCTYPE},
            fields=["name", "owner", "data", "creation"],
            order_by="creation asc, name asc",
        )

    def _logged_rows(self, version):
        """(field, old, new) triples of a Version row: standard track_changes or the platform change log."""
        data = json.loads(version.data or "{}")
        rows = [(r[0], r[1], r[2]) for r in data.get("changed", [])]
        rows += [(r["field"], r["old_value"], r["new_value"]) for r in (data.get("change_log") or {}).get("rows", [])]
        return rows

    # ------------------------------------------------------------------ rights

    def test_admin_can_save_settings(self):
        self._set_as_system(use_contracts=0)
        admin = self._user(ADMIN)
        self._save_as(admin, use_contracts=1)
        self.assertEqual(int(self._stored("use_contracts")), 1)

    def test_non_admin_cannot_save_settings(self):
        self._set_as_system(use_contracts=0)
        accountant = self._user("Бухгалтер-обліковець")
        self._assert_denied_with_message(accountant, use_contracts=1)
        self.assertEqual(int(self._stored("use_contracts") or 0), 0)

    def test_manager_cannot_write_but_read(self):
        self._set_as_system(use_contracts=1)
        head = self._user("Керівник")
        self._assert_denied_with_message(head, use_contracts=0)
        self.assertEqual(int(self._stored("use_contracts")), 1)
        from beeone_app.company.settings import get_setting

        with self._session(head):
            self.assertEqual(int(get_setting("use_contracts")), 1)

    def test_check_is_server_side(self):
        """Direct get_doc + save as a non-admin (bypassing the form) is refused, with and without permission layer."""
        self._set_as_system(use_crm=0)
        seller = self._user("Менеджер з продажу")
        with self.assertRaises(DENIED):
            self._save_as(seller, use_crm=1)
        self._assert_denied_with_message(seller, use_crm=1)
        self.assertEqual(int(self._stored("use_crm") or 0), 0)

    def test_non_admin_reads_option_via_get_setting(self):
        self._set_as_system(use_multi_currency=1)
        seller = self._user("Менеджер з продажу")
        from beeone_app.company.settings import is_enabled

        with self._session(seller):
            self.assertTrue(is_enabled("use_multi_currency"))

    def test_message_is_translated(self):
        path = Path(__file__).resolve().parents[2] / "company" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if len(row) >= 2]
        found = [row for row in rows if row[0] == MESSAGE or row[1] == MESSAGE]
        self.assertTrue(found, f"uk.csv has no row for «{MESSAGE}»")
        self.assertTrue(all(row[1] for row in found))

    # ------------------------------------------------------------------ cache, realtime

    def test_cache_cleared_after_save(self):
        from beeone_app.company.settings import get_setting

        self._set_as_system(use_batches=0)
        self.assertFalse(get_setting("use_batches"))  # fills the cache
        admin = self._user(ADMIN)
        self._save_as(admin, use_batches=1)
        self.assertEqual(int(get_setting("use_batches")), 1)

    def test_realtime_event_published(self):
        self._set_as_system(use_batches=0)
        admin = self._user(ADMIN)
        with patch("frappe.publish_realtime") as publish:
            self._save_as(admin, use_batches=1)
        events = [c for c in publish.call_args_list if (c.args[:1] or [c.kwargs.get("event")])[0] == EVENT]
        self.assertTrue(events, f"event {EVENT} was not published")
        call = events[0]
        message = call.args[1] if len(call.args) > 1 else call.kwargs.get("message")
        self.assertIn("use_batches", message["fields"])

    def test_realtime_not_published_when_refused(self):
        self._set_as_system(use_batches=0)
        accountant = self._user("Бухгалтер-обліковець")
        with patch("frappe.publish_realtime") as publish:
            with self.assertRaises(frappe.ValidationError):
                self._save_ignoring_perms_as(accountant, use_batches=1)
        names = [(c.args[:1] or [c.kwargs.get("event")])[0] for c in publish.call_args_list]
        self.assertNotIn(EVENT, names)

    # ------------------------------------------------------------------ change log

    def test_change_logged(self):
        self._set_as_system(rate_max_days_ahead=1)
        admin = self._user(ADMIN)
        before = {v.name for v in self._versions()}
        self._save_as(admin, rate_max_days_ahead=2)
        new = [v for v in self._versions() if v.name not in before]
        self.assertEqual(len(new), 1, "exactly one Version row must be created by the change")
        self.assertEqual(new[0].owner, admin)
        triples = [t for t in self._logged_rows(new[0]) if t[0] == "rate_max_days_ahead"]
        self.assertEqual(len(triples), 1, f"no logged change of rate_max_days_ahead in {new[0].data}")
        self.assertEqual([str(int(float(x))) for x in triples[0][1:]], ["1", "2"])

    def test_no_version_without_change(self):
        self._set_as_system(rate_max_days_ahead=1)
        admin = self._user(ADMIN)
        self._save_as(admin, rate_max_days_ahead=2)
        before = {v.name for v in self._versions()}
        self._save_as(admin, rate_max_days_ahead=2)
        self.assertEqual({v.name for v in self._versions()}, before)

    def test_refused_save_leaves_no_version(self):
        self._set_as_system(rate_max_days_ahead=1)
        accountant = self._user("Бухгалтер-обліковець")
        before = {v.name for v in self._versions()}
        with self.assertRaises(frappe.ValidationError):
            self._save_ignoring_perms_as(accountant, rate_max_days_ahead=5)
        self.assertEqual({v.name for v in self._versions()}, before)
