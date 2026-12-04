# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Secrets of Fiscal Device Setting: encryption, mask, no return in API and logs (ROZ-023).

Single source of truth: docs/роздріб/фіскальні-пристрої.md
Sections: Призначення; Поведінка полів › Ключ ліцензії, Пароль / PIN касира; Відкриті питання.

Task specification vs docs / environment (specification is not changed):
- the specification uses fixed secrets «LK-SECRET-1», «hunter2», «cashier1»: the shared stack needs
  idempotent tests, so every test uses unique fictitious secrets with the same roles.
- the specification mask is «*****»; the platform masks a loaded Password with asterisks of the value length; the docs show «••••» as a form
  display: the tests check the platform mask, the display is a UI matter.
- `PermissionError` of `get_secret`: both the built-in and `frappe.PermissionError` are accepted.
- the copy of secrets is covered by ROZ-020 (test_copy_clears_secrets_and_number).
"""

import csv
import json
import logging
import re
from pathlib import Path

import frappe
from frappe.beeone import providers
from frappe.beeone.providers.fiscal import FiscalEmulator

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.retail import make_fiscal_device_setting

DOCTYPE = "Fiscal Device Setting"
MASK = "*****"
MASK_PATTERN = r"^\*+$"  # the platform masks a Password value with asterisks
RETAIL = Path(frappe.get_app_path("beeone_app", "retail"))


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _secrets():
    tag = make_tag(8)
    return {"key": f"LK-SECRET-{tag}", "password": f"pw-{tag}-hunter", "login": f"cashier-{tag}"}


class TestRoz023FdSecrets(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        for role in ("Керівник", "Касир", "Бухгалтер-обліковець"):
            if not frappe.db.exists("Role", role):
                frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)

    def _device(self, **values):
        secrets = _secrets()
        data = {
            "provider": "checkbox",
            "license_key": secrets["key"],
            "provider_password": secrets["password"],
            "provider_login": secrets["login"],
        }
        data.update(values)
        return make_fiscal_device_setting(**data), secrets

    @staticmethod
    def _secrets_module():
        from beeone_app.retail.fiscal import secrets

        return secrets

    def _stored(self, name, fieldname):
        rows = frappe.db.sql(
            "select `password`, `encrypted` from `__Auth` where doctype=%s and name=%s and fieldname=%s",
            (DOCTYPE, name, fieldname),
        )
        return rows[0] if rows else None

    # ---------------------------------------------------------------- encryption and mask

    def test_password_stored_encrypted(self):
        device, secrets = self._device()
        module = self._secrets_module()
        for fieldname, value in (("license_key", secrets["key"]), ("provider_password", secrets["password"])):
            stored = self._stored(device.name, fieldname)
            self.assertIsNotNone(stored, f"{fieldname} must be kept in __Auth")
            self.assertNotEqual(stored[0], value)
            self.assertNotIn(value, stored[0])
            self.assertEqual(stored[1], 1, "the value must be flagged as encrypted")
            self.assertEqual(module.get_secret(device.name, fieldname), value)

    def test_form_shows_mask_only(self):
        device, secrets = self._device()
        doc = frappe.get_doc(DOCTYPE, device.name)
        data = doc.as_dict()
        self.assertRegex(data["license_key"], MASK_PATTERN)
        self.assertRegex(data["provider_password"], MASK_PATTERN)
        text = json.dumps(data, default=str)
        for value in (secrets["key"], secrets["password"]):
            self.assertNotIn(value, text)

    # ---------------------------------------------------------------- API

    def test_api_get_does_not_return_secret(self):
        device, secrets = self._device()
        for roles in (["Керівник"], ["Касир"], ["Бухгалтер-обліковець"]):
            with self.as_user(roles):
                result = frappe.client.get(DOCTYPE, device.name)
                text = json.dumps(result.as_dict() if isinstance(result, frappe.model.document.Document) else result, default=str)
                for value in (secrets["key"], secrets["password"]):
                    self.assertNotIn(value, text, f"frappe.client.get leaks a secret to {roles}")
                self.assertIn(device.name, text)

    def test_other_api_calls_do_not_return_secret(self):
        device, secrets = self._device()
        with self.as_user(["Керівник"]):
            outputs = []
            for call in (
                lambda: frappe.client.get_value(DOCTYPE, device.name, "license_key"),
                lambda: frappe.client.get_list(DOCTYPE, filters={"name": device.name}, fields=["*"]),
                lambda: frappe.client.get_list(
                    DOCTYPE, filters={"name": device.name}, fields=["name", "license_key", "provider_password"]
                ),
            ):
                try:
                    outputs.append(json.dumps(call(), default=str))
                except Exception as exc:  # a refusal is as good as a mask
                    outputs.append(str(exc))
            from frappe.desk.form.load import getdoc

            getdoc(DOCTYPE, device.name)
            outputs.append(json.dumps(frappe.response.get("docs"), default=str))
        for text in outputs:
            for value in (secrets["key"], secrets["password"]):
                self.assertNotIn(value, text)

    # ---------------------------------------------------------------- change of the value

    def test_empty_input_keeps_value(self):
        device, secrets = self._device()
        module = self._secrets_module()
        for empty in ("", None, MASK):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.license_key = empty
            doc.provider_password = empty
            doc.serial_number = "S" + make_tag(6)
            doc.save(ignore_permissions=True)
            self.assertEqual(module.get_secret(device.name, "license_key"), secrets["key"], f"input {empty!r}")
            self.assertEqual(module.get_secret(device.name, "provider_password"), secrets["password"])

    def test_untouched_form_save_keeps_value(self):
        device, secrets = self._device()
        module = self._secrets_module()
        doc = frappe.get_doc(DOCTYPE, device.name)  # secrets are the mask in the loaded form
        doc.serial_number = "S" + make_tag(6)
        doc.save(ignore_permissions=True)
        self.assertEqual(module.get_secret(device.name, "license_key"), secrets["key"])

    def test_new_value_replaces(self):
        device, secrets = self._device()
        module = self._secrets_module()
        new_key = "LK-SECRET-NEW-" + make_tag(8)
        doc = frappe.get_doc(DOCTYPE, device.name)
        doc.license_key = new_key
        doc.save(ignore_permissions=True)
        self.assertEqual(module.get_secret(device.name, "license_key"), new_key)
        self.assertEqual(module.get_secret(device.name, "provider_password"), secrets["password"])
        self.assertNotIn(new_key, self._stored(device.name, "license_key")[0])

    def test_manager_changes_secret_cashier_cannot(self):
        device, secrets = self._device()
        module = self._secrets_module()
        new_key = "LK-SECRET-MGR-" + make_tag(8)
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.license_key = new_key
            doc.save()
        self.assertEqual(module.get_secret(device.name, "license_key"), new_key)
        with self.as_user(["Касир"]):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.license_key = "LK-SECRET-CASHIER-" + make_tag(8)
            with self.assertRaises(frappe.PermissionError):
                doc.save()
        self.assertEqual(module.get_secret(device.name, "license_key"), new_key)

    # ---------------------------------------------------------------- server-only access

    def test_get_secret_blocked_for_http_request(self):
        device, secrets = self._device()
        module = self._secrets_module()
        self.assertEqual(module.get_secret(device.name, "license_key"), secrets["key"])
        had = hasattr(frappe.local, "request")
        previous = getattr(frappe.local, "request", None)
        frappe.local.request = frappe._dict(path="/api/method/x", method="POST")
        try:
            with self.assertRaises((PermissionError, frappe.PermissionError)):
                module.get_secret(device.name, "license_key")
            with self.assertRaises((PermissionError, frappe.PermissionError)):
                module.get_secret(device.name, "provider_password")
        finally:
            if had:
                frappe.local.request = previous
            else:
                del frappe.local.request
        self.assertEqual(module.get_secret(device.name, "license_key"), secrets["key"])

    def test_secrets_module_is_not_whitelisted(self):
        module = self._secrets_module()
        for name in ("get_secret", "strip_secrets", "public_dict"):
            self.assertTrue(callable(getattr(module, name)))
            self.assertNotIn(getattr(module, name), frappe.whitelisted, f"{name} must not be an API method")

    # ---------------------------------------------------------------- masking of texts and dicts

    def test_strip_secrets_masks_all(self):
        device, secrets = self._device()
        module = self._secrets_module()
        text = f"auth failed {secrets['key']} pass {secrets['password']} login {secrets['login']}"
        self.assertEqual(module.strip_secrets(text, device.name), "auth failed *** pass *** login ***")
        repeated = f"{secrets['key']}/{secrets['key']}"
        self.assertEqual(module.strip_secrets(repeated, device.name), "***/***")

    def test_strip_secrets_keeps_other_text(self):
        device, secrets = self._device()
        module = self._secrets_module()
        self.assertEqual(module.strip_secrets("shift closed", device.name), "shift closed")
        self.assertEqual(module.strip_secrets("", device.name), "")

    def test_strip_secrets_ignores_missing_secrets(self):
        device = make_fiscal_device_setting(provider="emulator")
        module = self._secrets_module()
        self.assertEqual(module.strip_secrets("ok: shift 1", device.name), "ok: shift 1")

    def test_public_dict_has_no_secret_fields(self):
        device, secrets = self._device()
        module = self._secrets_module()
        for source in (device, frappe.get_doc(DOCTYPE, device.name)):
            data = module.public_dict(source)
            self.assertNotIn("license_key", data)
            self.assertNotIn("provider_password", data)
            self.assertEqual(data["name"], device.name)
            self.assertEqual(data["provider"], "checkbox")
            text = json.dumps(data, default=str)
            for value in (secrets["key"], secrets["password"]):
                self.assertNotIn(value, text)

    # ---------------------------------------------------------------- logs

    def test_secrets_not_in_provider_log(self):
        device, secrets = self._device()
        module = self._secrets_module()
        handler = _ListHandler()
        logger = frappe.logger("beeone_providers", allow_site=True)
        logger.setLevel(logging.DEBUG)
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        emulator = FiscalEmulator("0001", api_key=module.get_secret(device.name, "license_key"))
        emulator.open_shift()
        emulator.sell({"total": 1, "payments": {"cash": 1}, "api_key": secrets["key"]})
        providers.log_call("emulator", "sell", api_key=secrets["key"], password=secrets["password"])
        self.assertTrue(handler.lines, "the emulator must write to the log")
        text = "\n".join(handler.lines) + repr(emulator)
        for value in (secrets["key"], secrets["password"]):
            self.assertNotIn(value, text)

    def test_provider_error_message_is_stripped(self):
        device, secrets = self._device()
        module = self._secrets_module()
        message = f"Checkbox: bad key {secrets['key']} for {secrets['login']}"
        cleaned = module.strip_secrets(message, device.name)
        self.assertNotIn(secrets["key"], cleaned)
        self.assertNotIn(secrets["login"], cleaned)
        self.assertEqual(cleaned, "Checkbox: bad key *** for ***")

    # ---------------------------------------------------------------- translations

    def test_new_strings_of_secrets_module_are_translated(self):
        source = (RETAIL / "fiscal" / "secrets.py").read_text(encoding="utf-8")
        strings = set(re.findall(r"""\b_\(\s*"((?:[^"\\]|\\.)+)"\s*\)""", source))
        strings |= set(re.findall(r"""\b_\(\s*'((?:[^'\\]|\\.)+)'\s*\)""", source))
        with open(RETAIL / "translations" / "uk.csv", encoding="utf-8", newline="") as handle:
            translated = {row[0] for row in csv.reader(handle) if len(row) >= 2 and row[1].strip()}
        for text in strings:
            self.assertIn(text, translated, f"{text!r} has no translation in retail uk.csv")
