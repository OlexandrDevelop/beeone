# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import unittest

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests.utils import FrappeTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


def _ensure_role(role_name: str):
    """Ensure a role exists in the database before testing."""
    if frappe and hasattr(frappe, "db") and frappe.db and hasattr(frappe.db, "exists"):
        if not frappe.db.exists("Role", role_name):
            doc = frappe.get_doc({
                "doctype": "Role",
                "role_name": role_name,
                "desk_access": 1,
            })
            doc.insert(ignore_permissions=True)


class TestAdm007DeleteMarkedItems(HiveFirmTestCase):
    """Contract and structure tests for ADM-007: Delete Marked Items page.

    Source of truth: docs/адміністрування/видалення-позначених.md
    Task: tasks/адміністрування/ADM-007-видалення-позначених-структура.md
    """

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _page_root(self) -> Path:
        return self._app_root() / "administration" / "page" / "delete_marked_items"

    def _require_metadata(self) -> dict:
        path = self._page_root() / "delete_marked_items.json"
        if not path.is_file():
            raise NotImplementedError(f"Delete Marked Items JSON metadata is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _page_module(self):
        try:
            return importlib.import_module(
                "hivefirm.administration.page.delete_marked_items.delete_marked_items"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError(
                "Delete Marked Items page module (delete_marked_items.py) is not implemented yet"
            ) from exc

    def _translations(self) -> dict[str, str]:
        path = self._app_root() / "administration" / "translations" / "uk.csv"
        if not path.is_file():
            raise NotImplementedError(f"Ukrainian translations file is missing: {path}")
        with path.open(encoding="utf-8", newline="") as stream:
            return {
                row[0].strip(): row[1].strip()
                for row in csv.reader(stream)
                if len(row) >= 2 and row[0].strip()
            }

    def _desk_items(self, desk) -> list[str]:
        items = []
        if isinstance(desk, dict):
            for sec_key in ("Адміністрування", "administration"):
                sec_val = desk.get(sec_key, [])
                if isinstance(sec_val, dict):
                    sec_val = sec_val.get("commands", sec_val.get("items", []))
                if isinstance(sec_val, (list, tuple)):
                    for item in sec_val:
                        target = item if isinstance(item, str) else item.get("target", item.get("name", ""))
                        if target:
                            items.append(target)
        return items

    def _get_fns(self):
        mod = self._page_module()
        fn_get = getattr(mod, "get_marked_items", None) or getattr(mod, "find_marked_items", None)
        if not fn_get or not callable(fn_get):
            raise NotImplementedError(
                "Delete Marked Items module must provide get_marked_items(object_types=None)"
            )
        fn_del = getattr(mod, "delete_marked_items", None) or getattr(mod, "delete_items", None)
        if not fn_del or not callable(fn_del):
            raise NotImplementedError(
                "Delete Marked Items module must provide delete_marked_items(items=None, mode='all', stop_on_error=False)"
            )
        return fn_get, fn_del

    def test_page_exists(self):
        """Page Delete Marked Items exists in administration module with valid metadata."""
        metadata = self._require_metadata()
        self.assertEqual(metadata.get("doctype"), "Page", "Metadata doctype must be 'Page'")
        self.assertIn(
            metadata.get("page_name") or metadata.get("name"),
            ("delete_marked_items", "delete-marked-items"),
            "Page name must be 'delete_marked_items' or 'delete-marked-items'",
        )
        self.assertEqual(metadata.get("title"), "Delete Marked Items")
        self.assertEqual(
            str(metadata.get("module", "")).strip().lower(),
            "administration",
            "Page module must be 'Administration'",
        )
        self.assertEqual(metadata.get("standard"), "Yes")

        roles = [
            r.get("role") if isinstance(r, dict) else r
            for r in metadata.get("roles", [])
        ]
        self.assertTrue(
            any(r in ("System Manager", "Administrator", "Адміністратор", "Видалення позначених об'єктів") for r in roles),
            f"Page must allow administrative or deletion roles, got: {roles}",
        )

        mod = self._page_module()
        self.assertIsNotNone(mod)

    def test_page_desk(self):
        """Page Delete Marked Items is registered in DESK['Адміністрування'] or DESK['administration']."""
        try:
            platform = importlib.import_module("hivefirm.administration.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError("hivefirm.administration.platform is missing") from exc

        desk = getattr(platform, "DESK", {})
        desk_items = self._desk_items(desk)
        self.assertIn(
            "Delete Marked Items",
            desk_items,
            f"Delete Marked Items must be registered in DESK['Адміністрування'] or DESK['administration'], found: {desk_items}",
        )

    def test_ukrainian_translations(self):
        """Ukrainian translations for Delete Marked Items and visible UI elements in uk.csv."""
        translations = self._translations()
        required_labels = (
            "Delete Marked Items",
            "Mode",
            "Object Types",
            "Selected for Deletion",
            "Blocking References",
            "Stop on First Error",
        )
        for label in required_labels:
            with self.subTest(label=label):
                self.assertTrue(
                    translations.get(label),
                    f"Missing Ukrainian translation in uk.csv for visible label: '{label}'",
                )

    def test_get_marked_items_contract(self):
        """get_marked_items returns items with deletion_mark=1 and excludes deletion_mark=0."""
        from hivefirm.tests.factories import make_tag
        from hivefirm.tests.factories.money import make_cash_flow_item

        fn_get, _ = self._get_fns()

        tag = make_tag()
        marked_item = make_cash_flow_item(title=f"Marked CF {tag}", deletion_mark=1)
        unmarked_item = make_cash_flow_item(title=f"Unmarked CF {tag}", deletion_mark=0)

        results = fn_get(object_types=["Cash Flow Item"])
        self.assertIsInstance(results, (list, tuple), "get_marked_items must return a list of records")

        names_found = [
            r.get("object_name") if isinstance(r, dict) else getattr(r, "object_name", None)
            for r in results
        ]
        self.assertIn(marked_item.name, names_found, "Marked item must be found by get_marked_items")
        self.assertNotIn(unmarked_item.name, names_found, "Unmarked item must not be included in get_marked_items")

        # Verify entry structure
        item_entry = next(
            r for r in results
            if (r.get("object_name") if isinstance(r, dict) else getattr(r, "object_name", None)) == marked_item.name
        )
        get_val = lambda key: item_entry.get(key) if isinstance(item_entry, dict) else getattr(item_entry, key, None)
        self.assertEqual(get_val("object_type"), "Cash Flow Item")
        self.assertEqual(get_val("object_name"), marked_item.name)
        self.assertIn("blocking_refs", item_entry if isinstance(item_entry, dict) else vars(item_entry))
        self.assertIn("delete_flag", item_entry if isinstance(item_entry, dict) else vars(item_entry))

        # Filtering by another doctype returns no items of Cash Flow Item
        other_results = fn_get(object_types=["Access Profile"])
        other_names = [
            r.get("object_name") if isinstance(r, dict) else getattr(r, "object_name", None)
            for r in other_results
        ]
        self.assertNotIn(marked_item.name, other_names)

    def test_reference_integrity_and_blocking(self):
        """Integrity check blocks deletion if unmarked records reference the marked object."""
        from hivefirm.tests.factories import make_tag
        from hivefirm.tests.factories.money import make_cash_flow_item

        fn_get, fn_del = self._get_fns()

        tag = make_tag()
        parent = make_cash_flow_item(title=f"Parent CF {tag}", is_group=True, deletion_mark=0)
        # Child links to parent and is NOT marked for deletion
        child = make_cash_flow_item(title=f"Child CF {tag}", parent_item=parent.name, deletion_mark=0)
        # Mark the parent only after the child exists (core rejects links to marked parents)
        frappe.db.set_value("Cash Flow Item", parent.name, "deletion_mark", 1)

        results = fn_get(object_types=["Cash Flow Item"])
        parent_entry = next(
            (r for r in results if (r.get("object_name") if isinstance(r, dict) else getattr(r, "object_name", None)) == parent.name),
            None
        )
        self.assertIsNotNone(parent_entry, "Parent item must be listed in marked items")
        get_val = lambda key: parent_entry.get(key) if isinstance(parent_entry, dict) else getattr(parent_entry, key, None)

        # Child is unmarked, so parent has blocking reference
        self.assertGreater(int(get_val("blocking_refs") or 0), 0, "Parent must have blocking references from unmarked child")
        self.assertFalse(bool(get_val("delete_flag")), "delete_flag must be false/0 when blocking_refs > 0")

        # Attempting deletion of blocked parent must fail / leave parent intact
        res = fn_del(items=[{"object_type": "Cash Flow Item", "object_name": parent.name}], mode="selected")
        self.assertTrue(
            frappe.db.exists("Cash Flow Item", parent.name),
            "Parent item with blocking references must not be deleted from database",
        )
        if isinstance(res, dict) and "failed" in res:
            failed_names = [f.get("object_name") for f in res["failed"] if isinstance(f, dict)]
            self.assertIn(parent.name, failed_names)

        # Now mark the child for deletion as well
        frappe.db.set_value("Cash Flow Item", child.name, "deletion_mark", 1)

        # According to docs: references between marked objects do not block deletion
        del_res = fn_del(
            items=[
                {"object_type": "Cash Flow Item", "object_name": child.name},
                {"object_type": "Cash Flow Item", "object_name": parent.name},
            ],
            mode="selected",
        )
        self.assertFalse(
            frappe.db.exists("Cash Flow Item", parent.name),
            "Both marked items should be successfully deleted when no unmarked references remain",
        )
        self.assertFalse(
            frappe.db.exists("Cash Flow Item", child.name),
            "Child item should be deleted",
        )

    def test_safe_deletion_execution(self):
        """Safe deletion removes unreferenced marked objects and returns execution summary."""
        from hivefirm.tests.factories import make_tag
        from hivefirm.tests.factories.money import make_cash_flow_item

        _, fn_del = self._get_fns()

        tag = make_tag()
        item = make_cash_flow_item(title=f"CF To Delete {tag}", deletion_mark=1)
        self.assertTrue(frappe.db.exists("Cash Flow Item", item.name))

        summary = fn_del(items=[{"object_type": "Cash Flow Item", "object_name": item.name}], mode="selected")
        self.assertFalse(
            frappe.db.exists("Cash Flow Item", item.name),
            "Unreferenced marked item must be deleted from database",
        )
        self.assertIsInstance(summary, dict, "Deletion result must be a summary dictionary")
        self.assertGreaterEqual(int(summary.get("success_count", 0)), 1)

    def test_permissions_under_each_role(self):
        """Permissions: Administrator and special deletion role can execute, unauthorized roles are rejected."""
        from hivefirm.tests.factories import make_tag
        from hivefirm.tests.factories.money import make_cash_flow_item

        fn_get, fn_del = self._get_fns()

        _ensure_role("Видалення позначених об'єктів")

        # 1. Administrator / System Manager can run search and deletion
        tag1 = make_tag()
        doc1 = make_cash_flow_item(title=f"Perm Admin {tag1}", deletion_mark=1)
        with self.as_user(["System Manager"]):
            items = fn_get(object_types=["Cash Flow Item"])
            self.assertIsNotNone(items)
            fn_del(items=[{"object_type": "Cash Flow Item", "object_name": doc1.name}], mode="selected")
            self.assertFalse(frappe.db.exists("Cash Flow Item", doc1.name))

        # 2. Special role 'Видалення позначених об'єктів' can run search and deletion
        tag2 = make_tag()
        doc2 = make_cash_flow_item(title=f"Perm Role {tag2}", deletion_mark=1)
        with self.as_user(["Видалення позначених об'єктів"]):
            items = fn_get(object_types=["Cash Flow Item"])
            self.assertIsNotNone(items)
            fn_del(items=[{"object_type": "Cash Flow Item", "object_name": doc2.name}], mode="selected")
            self.assertFalse(frappe.db.exists("Cash Flow Item", doc2.name))

        # 3. Negative check: Unauthorized role (e.g. 'Менеджер з продажу') must be rejected with PermissionError
        tag3 = make_tag()
        doc3 = make_cash_flow_item(title=f"Perm Sale {tag3}", deletion_mark=1)
        with self.as_user(["Менеджер з продажу"]):
            with self.assertRaises(frappe.PermissionError):
                fn_del(items=[{"object_type": "Cash Flow Item", "object_name": doc3.name}], mode="selected")
            with self.assertRaises(frappe.PermissionError):
                fn_get(object_types=["Cash Flow Item"])


if __name__ == "__main__":
    unittest.main()
