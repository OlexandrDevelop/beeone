# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import inspect
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

try:
    import frappe
    try:
        from frappe.tests.utils import FrappeTestCase
    except (ImportError, ModuleNotFoundError):
        from frappe.tests import IntegrationTestCase as FrappeTestCase
except (ImportError, ModuleNotFoundError):
    frappe = None

    class FrappeTestCase(unittest.TestCase):
        pass

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    HiveFirmTestCase = None

_BaseClass = HiveFirmTestCase if HiveFirmTestCase is not None else FrappeTestCase


class TestFnd004Forms(_BaseClass):
    """Червоні тести для FND-004: Механізм поведінки полів (on_change, totals, on_create, on_copy, confirm)."""

    TEST_DOCTYPE = "HF Test Doc"
    TEST_CHILD_DOCTYPE = "HF Test Doc Item"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if frappe is None:
            return
        cls._cleanup_test_doctypes()
        cls._create_test_doctypes()

    @classmethod
    def tearDownClass(cls):
        if frappe is not None:
            cls._cleanup_test_doctypes()
        super().tearDownClass()

    @classmethod
    def _create_test_doctypes(cls):
        """Створює тестовий DocType HF Test Doc з ТЧ HF Test Doc Item (custom=1)."""
        if frappe is None:
            return

        if not frappe.db.exists("DocType", cls.TEST_CHILD_DOCTYPE):
            item_dt = frappe.get_doc({
                "doctype": "DocType",
                "name": cls.TEST_CHILD_DOCTYPE,
                "module": "Core",
                "custom": 1,
                "istable": 1,
                "fields": [
                    {"fieldname": "item_name", "label": "Item Name", "fieldtype": "Data"},
                    {"fieldname": "qty", "label": "Qty", "fieldtype": "Float"},
                    {"fieldname": "rate", "label": "Rate", "fieldtype": "Float"},
                    {"fieldname": "amount", "label": "Amount", "fieldtype": "Float"},
                ],
            })
            item_dt.insert(ignore_permissions=True)

        if not frappe.db.exists("DocType", cls.TEST_DOCTYPE):
            parent_dt = frappe.get_doc({
                "doctype": "DocType",
                "name": cls.TEST_DOCTYPE,
                "module": "Core",
                "custom": 1,
                "fields": [
                    {"fieldname": "a", "label": "A", "fieldtype": "Float"},
                    {"fieldname": "b", "label": "B", "fieldtype": "Float"},
                    {"fieldname": "status", "label": "Status", "fieldtype": "Data"},
                    {"fieldname": "default_notes", "label": "Notes", "fieldtype": "Data"},
                    {"fieldname": "posted", "label": "Posted", "fieldtype": "Check"},
                    {"fieldname": "custom_ref", "label": "Custom Ref", "fieldtype": "Data"},
                    {"fieldname": "reset_flag", "label": "Reset Flag", "fieldtype": "Check"},
                    {"fieldname": "total_amount", "label": "Total Amount", "fieldtype": "Float"},
                    {
                        "fieldname": "items",
                        "label": "Items",
                        "fieldtype": "Table",
                        "options": cls.TEST_CHILD_DOCTYPE,
                    },
                ],
                "permissions": [
                    {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                ],
            })
            parent_dt.insert(ignore_permissions=True)

    @classmethod
    def _cleanup_test_doctypes(cls):
        """Видаляє тестові DocType після виконання тестів."""
        if frappe is None:
            return
        for dt in [cls.TEST_DOCTYPE, cls.TEST_CHILD_DOCTYPE]:
            if frappe.db.exists("DocType", dt):
                try:
                    frappe.delete_doc("DocType", dt, force=True, ignore_permissions=True)
                except Exception:
                    pass

    def _require_modules(self):
        """Перевіряє наявність реалізації forms, api та тестових помічників forms."""
        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")

        try:
            from beeone_app.core import forms
        except (ImportError, ModuleNotFoundError):
            raise NotImplementedError("beeone_app.core.forms is not implemented yet")

        try:
            from beeone_app.core import api
        except (ImportError, ModuleNotFoundError):
            raise NotImplementedError("beeone_app.core.api is not implemented yet")

        try:
            from beeone_app.tests import forms as test_forms
        except (ImportError, ModuleNotFoundError):
            raise NotImplementedError("beeone_app.tests.forms is not implemented yet")

        # Перевірка наявності необхідних декораторів та функцій
        for attr in ("on_create", "on_copy", "on_change", "totals", "confirm", "NeedConfirmation"):
            if not hasattr(forms, attr):
                raise NotImplementedError(f"beeone_app.core.forms.{attr} is not implemented yet")

        for attr in ("field_changed", "new_doc_defaults"):
            if not hasattr(api, attr):
                raise NotImplementedError(f"beeone_app.core.api.{attr} is not implemented yet")

        for attr in ("new", "change", "change_row", "copy"):
            if not hasattr(test_forms, attr):
                raise NotImplementedError(f"beeone_app.tests.forms.{attr} is not implemented yet")

        return forms, api, test_forms

    def _register_test_handlers(self, forms):
        """Реєструє обробники для тестового DocType HF Test Doc."""
        @forms.on_create(self.TEST_DOCTYPE)
        def _on_create(doc):
            if isinstance(doc, dict):
                doc["status"] = "Draft"
                doc["default_notes"] = "Auto-filled on create"
                doc["a"] = 42
            else:
                doc.status = "Draft"
                doc.default_notes = "Auto-filled on create"
                doc.a = 42

        @forms.on_copy(self.TEST_DOCTYPE)
        def _on_copy(doc, source):
            if isinstance(doc, dict):
                doc["posted"] = 0
                doc["custom_ref"] = None
                doc["status"] = "Draft"
            else:
                doc.posted = 0
                doc.custom_ref = None
                doc.status = "Draft"

        @forms.on_change(self.TEST_DOCTYPE, "a")
        def _on_change_a(doc, row=None):
            val = getattr(doc, "a", None)
            if val is None and isinstance(doc, dict):
                val = doc.get("a", 0)
            new_b = (float(val or 0)) * 2
            if isinstance(doc, dict):
                doc["b"] = new_b
            else:
                doc.b = new_b

        @forms.on_change(self.TEST_DOCTYPE, "items.qty")
        def _on_change_qty(doc, row=None):
            if row is not None:
                qty = getattr(row, "qty", None) if not isinstance(row, dict) else row.get("qty")
                rate = getattr(row, "rate", None) if not isinstance(row, dict) else row.get("rate")
                amount = float(qty or 0) * float(rate or 0)
                if isinstance(row, dict):
                    row["amount"] = amount
                else:
                    row.amount = amount

        @forms.on_change(self.TEST_DOCTYPE, "qty")
        def _on_change_qty_short(doc, row=None):
            _on_change_qty(doc, row=row)

        @forms.on_change(self.TEST_DOCTYPE, "reset_flag")
        def _on_change_reset(doc, row=None):
            forms.confirm("Перезаповнити ціни?", key="refill_prices")
            if isinstance(doc, dict):
                doc["b"] = 0
            else:
                doc.b = 0

        @forms.totals(self.TEST_DOCTYPE)
        def _calc_totals(doc):
            items = getattr(doc, "items", None) if not isinstance(doc, dict) else doc.get("items")
            tot = 0.0
            for item in (items or []):
                amt = getattr(item, "amount", None) if not isinstance(item, dict) else item.get("amount")
                tot += float(amt or 0)
            if isinstance(doc, dict):
                doc["total_amount"] = tot
            else:
                doc.total_amount = tot

    def test_on_change_header_field(self):
        """test_on_change_header_field — тестовий DocType з обробником on_change("HF Test Doc", "a") ставить b = a × 2; change(doc, "a", 3) → b == 6."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        doc = test_forms.new(self.TEST_DOCTYPE, a=1, b=2)
        test_forms.change(doc, "a", 3)

        val_b = getattr(doc, "b", None) if not isinstance(doc, dict) else doc.get("b")
        self.assertEqual(val_b, 6, f"Expected b == 6 after change('a', 3), got {val_b}")

        # Прямий виклик API api.field_changed
        res = api.field_changed(doc, "a")
        res_doc = res.get("doc", res) if isinstance(res, dict) else res
        val_b_api = getattr(res_doc, "b", None) if not isinstance(res_doc, dict) else res_doc.get("b")
        self.assertEqual(val_b_api, 6)

    def test_on_change_child_column(self):
        """test_on_change_child_column — обробник колонки ТЧ змінює лише свій рядок, інші рядки без змін."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        doc = test_forms.new(
            self.TEST_DOCTYPE,
            items=[
                {"item_name": "Item 1", "qty": 2, "rate": 10, "amount": 20},
                {"item_name": "Item 2", "qty": 5, "rate": 10, "amount": 50},
            ],
        )

        test_forms.change_row(doc, "items", 0, "qty", 7)

        items = getattr(doc, "items", None) if not isinstance(doc, dict) else doc.get("items")
        row0 = items[0]
        row1 = items[1]

        qty0 = getattr(row0, "qty", None) if not isinstance(row0, dict) else row0.get("qty")
        amt0 = getattr(row0, "amount", None) if not isinstance(row0, dict) else row0.get("amount")
        self.assertEqual(qty0, 7)
        self.assertEqual(amt0, 70, f"Row 0 amount must be 70, got {amt0}")

        qty1 = getattr(row1, "qty", None) if not isinstance(row1, dict) else row1.get("qty")
        rate1 = getattr(row1, "rate", None) if not isinstance(row1, dict) else row1.get("rate")
        amt1 = getattr(row1, "amount", None) if not isinstance(row1, dict) else row1.get("amount")
        self.assertEqual(qty1, 5, "Row 1 qty must remain unchanged at 5")
        self.assertEqual(rate1, 10, "Row 1 rate must remain unchanged at 10")
        self.assertEqual(amt1, 50, "Row 1 amount must remain unchanged at 50")

    def test_totals_after_change(self):
        """test_totals_after_change — після change_row підсумок документа перераховано."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        doc = test_forms.new(
            self.TEST_DOCTYPE,
            items=[
                {"item_name": "Item 1", "qty": 2, "rate": 10, "amount": 20},
                {"item_name": "Item 2", "qty": 5, "rate": 10, "amount": 50},
            ],
        )

        init_total = getattr(doc, "total_amount", None) if not isinstance(doc, dict) else doc.get("total_amount")
        self.assertEqual(init_total, 70, f"Initial total must be 70, got {init_total}")

        # Зміна кількості в рядку 0: 4 * 10 = 40; загальний підсумок: 40 + 50 = 90
        test_forms.change_row(doc, "items", 0, "qty", 4)

        new_total = getattr(doc, "total_amount", None) if not isinstance(doc, dict) else doc.get("total_amount")
        self.assertEqual(new_total, 90, f"Total after change_row must be 90, got {new_total}")

    def test_totals_on_server_insert(self):
        """test_totals_on_server_insert — документ, вставлений через frappe.get_doc(...).insert() з неправильним підсумком, має правильний підсумок після запису."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        doc = frappe.get_doc({
            "doctype": self.TEST_DOCTYPE,
            "total_amount": 9999.0,  # свідомо неправильний підсумок
            "items": [
                {"qty": 3, "rate": 10, "amount": 30.0},
                {"qty": 4, "rate": 10, "amount": 40.0},
            ],
        })
        doc.insert(ignore_permissions=True)

        saved_total = frappe.db.get_value(self.TEST_DOCTYPE, doc.name, "total_amount")
        self.assertEqual(
            saved_total,
            70.0,
            f"Server insert must recalculate totals on validate. Expected 70.0, got {saved_total}",
        )
        self.assertEqual(doc.total_amount, 70.0)

    def test_on_create_defaults(self):
        """test_on_create_defaults — new("HF Test Doc") має значення з on_create."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        doc = test_forms.new(self.TEST_DOCTYPE)

        status = getattr(doc, "status", None) if not isinstance(doc, dict) else doc.get("status")
        notes = getattr(doc, "default_notes", None) if not isinstance(doc, dict) else doc.get("default_notes")
        val_a = getattr(doc, "a", None) if not isinstance(doc, dict) else doc.get("a")

        self.assertEqual(status, "Draft", f"Expected status 'Draft', got {status}")
        self.assertEqual(notes, "Auto-filled on create", f"Expected default notes, got {notes}")
        self.assertEqual(val_a, 42, f"Expected a=42, got {val_a}")

        # Перевірка api.new_doc_defaults
        api_defaults = api.new_doc_defaults(self.TEST_DOCTYPE)
        self.assertIsNotNone(api_defaults)
        api_status = getattr(api_defaults, "status", None) if not isinstance(api_defaults, dict) else api_defaults.get("status")
        self.assertEqual(api_status, "Draft")

    def test_on_copy_clears_fields(self):
        """test_on_copy_clears_fields — copy(doc) очищає поля, які очищає обробник on_copy."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        source = test_forms.new(
            self.TEST_DOCTYPE,
            a=10,
            posted=1,
            custom_ref="REF-999",
            status="Completed",
        )

        copied = test_forms.copy(source)

        copied_posted = getattr(copied, "posted", None) if not isinstance(copied, dict) else copied.get("posted")
        copied_ref = getattr(copied, "custom_ref", None) if not isinstance(copied, dict) else copied.get("custom_ref")
        copied_status = getattr(copied, "status", None) if not isinstance(copied, dict) else copied.get("status")
        copied_a = getattr(copied, "a", None) if not isinstance(copied, dict) else copied.get("a")

        self.assertTrue(copied_posted == 0 or not copied_posted, f"Expected posted to be cleared, got {copied_posted}")
        self.assertIsNone(copied_ref, f"Expected custom_ref to be cleared/None, got {copied_ref}")
        self.assertEqual(copied_status, "Draft", f"Expected status reset to 'Draft', got {copied_status}")
        self.assertEqual(copied_a, 10, f"Expected non-cleared field 'a' to be preserved at 10, got {copied_a}")

    def test_confirmation_required(self):
        """test_confirmation_required — обробник з confirm() без підтвердження повертає запит з текстом; з confirmed=[key] — виконує зміну."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        doc = test_forms.new(self.TEST_DOCTYPE, b=99)

        # 1. Виклик без підтвердження: очікуємо запит на підтвердження або NeedConfirmation
        confirmation_requested = False
        confirmation_text = None
        confirmation_key = None

        try:
            res = api.field_changed(doc, "reset_flag")
            if isinstance(res, dict):
                if res.get("need_confirmation") or res.get("confirmation") or res.get("confirm"):
                    conf = res.get("confirmation") or res.get("confirm") or res
                    confirmation_requested = True
                    confirmation_text = conf.get("text") or conf.get("message")
                    confirmation_key = conf.get("key")
        except forms.NeedConfirmation as ex:
            confirmation_requested = True
            confirmation_text = getattr(ex, "text", None) or getattr(ex, "message", None) or str(ex)
            confirmation_key = getattr(ex, "key", None)

        self.assertTrue(
            confirmation_requested,
            "Handler with confirm() must request confirmation when not confirmed",
        )
        self.assertIn(
            "Перезаповнити ціни?",
            str(confirmation_text),
            f"Confirmation text must contain 'Перезаповнити ціни?', got {confirmation_text}",
        )

        # Значення b не повинно змінитися на 0 до підтвердження
        val_b_unconfirmed = getattr(doc, "b", None) if not isinstance(doc, dict) else doc.get("b")
        self.assertEqual(val_b_unconfirmed, 99, "b must not be changed before confirmation")

        # 2. Повторний виклик з confirmed=[key]
        key_to_confirm = confirmation_key or "refill_prices"
        res_confirmed = api.field_changed(doc, "reset_flag", confirmed=[key_to_confirm])

        doc_after = res_confirmed.get("doc", res_confirmed) if isinstance(res_confirmed, dict) else doc
        val_b_confirmed = getattr(doc_after, "b", None) if not isinstance(doc_after, dict) else doc_after.get("b")
        self.assertEqual(
            val_b_confirmed,
            0,
            f"Handler must execute change after confirmation. Expected b == 0, got {val_b_confirmed}",
        )

    def test_field_changed_requires_read_permission(self):
        """test_field_changed_requires_read_permission — користувач без права читання DocType отримує PermissionError."""
        forms, api, test_forms = self._require_modules()

        doc_data = {"doctype": self.TEST_DOCTYPE, "a": 5}

        # Перевірка з frappe.has_permission = False
        with patch.object(frappe, "has_permission", return_value=False):
            with self.assertRaises(
                (frappe.PermissionError, PermissionError),
                msg="field_changed must raise PermissionError if user lacks read permission on doctype",
            ):
                api.field_changed(doc_data, "a")

        # Перевірка new_doc_defaults
        with patch.object(frappe, "has_permission", return_value=False):
            with self.assertRaises(
                (frappe.PermissionError, PermissionError),
                msg="new_doc_defaults must raise PermissionError if user lacks read permission on doctype",
            ):
                api.new_doc_defaults(self.TEST_DOCTYPE)

    def test_boot_lists_doctypes_with_handlers(self):
        """test_boot_lists_doctypes_with_handlers — boot містить DocType з обробниками."""
        forms, api, test_forms = self._require_modules()
        self._register_test_handlers(forms)

        bootinfo = frappe._dict() if hasattr(frappe, "_dict") else {}

        # Виклик boot_session (з forms або platform)
        if hasattr(forms, "boot_session"):
            forms.boot_session(bootinfo)
        elif hasattr(forms, "extend_bootinfo"):
            forms.extend_bootinfo(bootinfo)
        elif hasattr(forms, "get_doctypes_with_handlers"):
            bootinfo["beeone_forms"] = forms.get_doctypes_with_handlers()

        try:
            from beeone_app.core import platform
            if hasattr(platform, "boot_session"):
                platform.boot_session(bootinfo)
        except Exception:
            pass

        found = False
        for key in ("beeone_forms", "beeone_form_doctypes", "forms_doctypes", "forms"):
            val = bootinfo.get(key)
            if isinstance(val, (list, set, tuple)) and self.TEST_DOCTYPE in val:
                found = True
                break
            elif isinstance(val, dict) and self.TEST_DOCTYPE in val:
                found = True
                break

        if not found and hasattr(forms, "get_doctypes_with_handlers"):
            doctypes_with_handlers = forms.get_doctypes_with_handlers()
            if self.TEST_DOCTYPE in doctypes_with_handlers:
                found = True

        self.assertTrue(
            found,
            f"Boot info or handler registry must list '{self.TEST_DOCTYPE}' among doctypes with handlers: {bootinfo}",
        )

    def test_forms_module_docstring_and_registry(self):
        """Перевіряє наявність докстрінгу з прикладом обробника у beeone_app/core/forms.py та валідність винятку NeedConfirmation."""
        forms, api, test_forms = self._require_modules()

        doc = forms.__doc__
        self.assertIsNotNone(
            doc,
            "beeone_app/core/forms.py must contain a module docstring",
        )
        self.assertTrue(
            len(doc.strip()) > 20,
            "beeone_app/core/forms.py docstring must be descriptive",
        )
        self.assertTrue(
            "@on_change" in doc or "@on_create" in doc or "def " in doc,
            "beeone_app/core/forms.py docstring must provide an example handler for behavior tasks",
        )

        self.assertTrue(
            issubclass(forms.NeedConfirmation, Exception),
            "NeedConfirmation must inherit from Exception",
        )


if __name__ == "__main__":
    unittest.main()
