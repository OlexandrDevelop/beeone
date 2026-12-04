# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
from pathlib import Path
from unittest.mock import patch

import frappe
from beeone_app.tests.base import HiveFirmTestCase


class TestFin450BusinessLinePredefined(HiveFirmTestCase):
    """Contract tests for FIN-450: Predefined Business Lines."""

    def setUp(self):
        super().setUp()
        # the patch's execute() commits: here it must not, or the deleted predefined lines (the default business line of
        # BeeOne Settings among them) stay deleted for the next test files; the rollback of tearDown puts them back
        commit = patch.object(frappe.db, "commit")
        self.commit = commit.start()
        self.addCleanup(commit.stop)
        frappe.db.sql(
            """DELETE FROM `tabBusiness Line`
               WHERE predefined_id IN ('main_activity', 'overhead')
                  OR title IN ('Основна діяльність', 'Загальногосподарські витрати', 'Торгівля')"""
        )

    def tearDown(self):
        frappe.db.sql(
            """DELETE FROM `tabBusiness Line`
               WHERE predefined_id IN ('main_activity', 'overhead')
                  OR title IN ('Основна діяльність', 'Загальногосподарські витрати', 'Торгівля')"""
        )
        super().tearDown()

    def _execute_patch(self):
        patch_module = importlib.import_module(
            "beeone_app.finance.patches.create_predefined_business_lines"
        )
        patch_module.execute()

    def test_commit_only_in_execute(self):
        """The helper called at runtime (install, setup) does not commit; only the patch's execute() does."""
        patch_module = importlib.import_module(
            "beeone_app.finance.patches.create_predefined_business_lines"
        )
        patch_module.ensure_predefined_business_lines()
        self.commit.assert_not_called()
        self.assertEqual(frappe.db.count("Business Line", {"predefined_id": ("is", "set")}), 2)

        patch_module.execute()
        self.commit.assert_called_once_with()

    def test_predefined_constant(self):
        """beeone_app/finance/data/business_lines.py defines PREDEFINED tuple list."""
        data_module = importlib.import_module("beeone_app.finance.data.business_lines")
        self.assertTrue(hasattr(data_module, "PREDEFINED"), "PREDEFINED constant must exist")
        expected = [
            ("main_activity", "Основна діяльність", 0),
            ("overhead", "Загальногосподарські витрати", 1),
        ]
        self.assertEqual(list(data_module.PREDEFINED), expected)

    def test_patches_txt_registration(self):
        """create_predefined_business_lines patch is registered in patches.txt."""
        patches_path = Path(__file__).resolve().parents[2] / "patches.txt"
        self.assertTrue(patches_path.is_file(), f"patches.txt not found at {patches_path}")
        content = patches_path.read_text(encoding="utf-8")
        patch_entry = "beeone_app.finance.patches.create_predefined_business_lines"
        self.assertIn(
            patch_entry,
            content,
            f"Expected '{patch_entry}' to be registered in patches.txt",
        )

    def test_patch_creates_two_elements(self):
        """Patch creates predefined elements: main_activity (0) and overhead (1)."""
        self._execute_patch()

        main_line = frappe.db.get_value(
            "Business Line",
            {"predefined_id": "main_activity"},
            ["name", "title", "is_overhead", "code"],
            as_dict=True,
        )
        self.assertIsNotNone(main_line, "Predefined element 'main_activity' was not created")
        self.assertEqual(main_line.title, "Основна діяльність")
        self.assertEqual(int(main_line.is_overhead), 0)
        self.assertTrue(main_line.code, "Code must be assigned automatically")

        overhead_line = frappe.db.get_value(
            "Business Line",
            {"predefined_id": "overhead"},
            ["name", "title", "is_overhead", "code"],
            as_dict=True,
        )
        self.assertIsNotNone(overhead_line, "Predefined element 'overhead' was not created")
        self.assertEqual(overhead_line.title, "Загальногосподарські витрати")
        self.assertEqual(int(overhead_line.is_overhead), 1)
        self.assertTrue(overhead_line.code, "Code must be assigned automatically")

    def test_patch_idempotent(self):
        """Repeated patch runs do not create duplicates (exactly 2 predefined records)."""
        self._execute_patch()
        self._execute_patch()

        records = [
            r
            for r in frappe.get_all(
                "Business Line",
                fields=["name", "predefined_id", "title"],
            )
            if r.predefined_id
        ]
        self.assertEqual(len(records), 2, f"Expected 2 predefined records, got: {records}")
        predefined_ids = {r.predefined_id for r in records}
        self.assertEqual(predefined_ids, {"main_activity", "overhead"})

    def test_renamed_predefined_survives_patch(self):
        """Renaming a predefined element persists and patch does not overwrite or duplicate it."""
        self._execute_patch()

        main_name = frappe.db.get_value("Business Line", {"predefined_id": "main_activity"})
        self.assertTrue(main_name)

        doc = frappe.get_doc("Business Line", main_name)
        doc.title = "Торгівля"
        doc.save()

        # Run patch again
        self._execute_patch()

        reloaded = frappe.get_doc("Business Line", main_name)
        self.assertEqual(reloaded.title, "Торгівля")

        # Must not duplicate main_activity or restore duplicate title
        main_count = frappe.db.count("Business Line", {"predefined_id": "main_activity"})
        self.assertEqual(main_count, 1)

        old_title_count = frappe.db.count("Business Line", {"title": "Основна діяльність"})
        self.assertEqual(old_title_count, 0)

    def test_get_predefined(self):
        """get_predefined(predefined_id) returns the name (PK) of the predefined element."""
        self._execute_patch()

        data_module = importlib.import_module("beeone_app.finance.data.business_lines")
        get_predefined = getattr(data_module, "get_predefined")

        overhead_name = frappe.db.get_value("Business Line", {"predefined_id": "overhead"})
        self.assertEqual(get_predefined("overhead"), overhead_name)

        main_name = frappe.db.get_value("Business Line", {"predefined_id": "main_activity"})
        self.assertEqual(get_predefined("main_activity"), main_name)

        self.assertIsNone(get_predefined("non_existent_id"))

    def test_codes_autonumbered(self):
        """Predefined elements have distinct non-empty autonumbered codes."""
        self._execute_patch()

        main_code = frappe.db.get_value("Business Line", {"predefined_id": "main_activity"}, "code")
        overhead_code = frappe.db.get_value("Business Line", {"predefined_id": "overhead"}, "code")

        self.assertTrue(main_code)
        self.assertTrue(overhead_code)
        self.assertNotEqual(main_code, overhead_code)
        self.assertLessEqual(len(main_code), 9)
        self.assertLessEqual(len(overhead_code), 9)

    def test_patch_links_existing_by_title_without_duplicate(self):
        """Patch attaches predefined_id to existing elements with matching titles without unique error."""
        existing = frappe.get_doc({
            "doctype": "Business Line",
            "title": "Основна діяльність",
            "is_overhead": 0,
        }).insert()

        self._execute_patch()

        updated = frappe.get_doc("Business Line", existing.name)
        self.assertEqual(updated.predefined_id, "main_activity")

        count = frappe.db.count("Business Line", {"predefined_id": "main_activity"})
        self.assertEqual(count, 1)

    def test_role_permissions_and_real_actions(self):
        """Test real actions under authorized and unauthorized roles."""
        self._execute_patch()
        overhead_name = frappe.db.get_value("Business Line", {"predefined_id": "overhead"})

        # Positive action: Бухгалтер-обліковець has full access and can update allowed fields
        with self.as_user(["Бухгалтер-обліковець"]):
            doc = frappe.get_doc("Business Line", overhead_name)
            doc.comment = "Перевірено бухгалтером"
            doc.save()
            self.assertEqual(doc.comment, "Перевірено бухгалтером")

        # Positive action: Керівник has full access and can update allowed fields
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc("Business Line", overhead_name)
            doc.comment = "Перевірено керівником"
            doc.save()
            self.assertEqual(doc.comment, "Перевірено керівником")

        # Negative action: Менеджер з продажу has read-only access and cannot write
        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc("Business Line", overhead_name)
            self.assertTrue(frappe.has_permission("Business Line", "read", doc=doc))
            doc.comment = "Спроба зміни менеджером"
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc.save()
