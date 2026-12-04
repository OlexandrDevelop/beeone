from pathlib import Path
import unittest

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

try:
    from beeone_app.tests.factories import make, make_tag
except (ImportError, ModuleNotFoundError):
    make = None
    make_tag = None

_BaseClass = HiveFirmTestCase if HiveFirmTestCase is not None else FrappeTestCase


class TestFnd003Base(_BaseClass):
    """Червоні тести для FND-003: Базовий клас тестів, фабрики даних і фіксована дата."""

    def test_rollback_between_tests(self):
        """test_rollback_between_tests — запис, створений у першому тесті, відсутній у другому."""
        if HiveFirmTestCase is None:
            raise NotImplementedError("HiveFirmTestCase is not implemented yet in beeone_app.tests.base")

        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")

        self.assertTrue(
            issubclass(HiveFirmTestCase, FrappeTestCase),
            "HiveFirmTestCase must inherit from FrappeTestCase",
        )

        class _RollbackProbeCase(HiveFirmTestCase):
            created_todo_name = None

            def test_1_create_record(self):
                doc = frappe.get_doc({
                    "doctype": "ToDo",
                    "description": "FND-003 Rollback Probe Record",
                }).insert(ignore_permissions=True)
                _RollbackProbeCase.created_todo_name = doc.name
                self.assertTrue(
                    frappe.db.exists("ToDo", doc.name),
                    "Record must exist immediately after insert in the first test",
                )

            def test_2_verify_record_absent(self):
                self.assertIsNotNone(
                    _RollbackProbeCase.created_todo_name,
                    "First test should have set created_todo_name",
                )
                exists = frappe.db.exists("ToDo", _RollbackProbeCase.created_todo_name)
                self.assertFalse(
                    exists,
                    f"Record {_RollbackProbeCase.created_todo_name} created in first test was not rolled back between tests!",
                )

        suite = unittest.TestSuite()
        suite.addTest(_RollbackProbeCase("test_1_create_record"))
        suite.addTest(_RollbackProbeCase("test_2_verify_record_absent"))

        result = unittest.TestResult()
        suite.run(result)

        # Cleanup if test failed to rollback
        if _RollbackProbeCase.created_todo_name and frappe.db.exists("ToDo", _RollbackProbeCase.created_todo_name):
            try:
                frappe.delete_doc("ToDo", _RollbackProbeCase.created_todo_name, force=True, ignore_permissions=True)
                frappe.db.commit()
            except Exception:
                pass

        self.assertEqual(
            len(result.errors),
            0,
            f"Errors during rollback probe tests: {result.errors}",
        )
        self.assertEqual(
            len(result.failures),
            0,
            f"Failures during rollback probe tests: {result.failures}",
        )
        self.assertEqual(result.testsRun, 2, "Expected exactly 2 probe tests to run")

    def test_on_date_freezes_today(self):
        """test_on_date_freezes_today — усередині on_date("2026-03-15") nowdate() == "2026-03-15"."""
        if HiveFirmTestCase is None:
            raise NotImplementedError("HiveFirmTestCase is not implemented yet in beeone_app.tests.base")

        if not hasattr(self, "on_date") and not hasattr(HiveFirmTestCase, "on_date"):
            raise NotImplementedError("on_date method is not implemented on HiveFirmTestCase")

        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")

        target_date = "2026-03-15"
        original_nowdate = frappe.utils.nowdate()

        on_date_fn = getattr(self, "on_date", None)
        if on_date_fn is None:
            on_date_fn = HiveFirmTestCase().on_date

        with on_date_fn(target_date):
            self.assertEqual(
                frappe.utils.nowdate(),
                target_date,
                f"Expected nowdate() to be frozen to {target_date} inside on_date context",
            )
            now_dt = frappe.utils.now_datetime()
            self.assertEqual(
                str(frappe.utils.getdate(now_dt)),
                target_date,
                f"Expected now_datetime() date to be {target_date} inside on_date context",
            )

        self.assertEqual(
            frappe.utils.nowdate(),
            original_nowdate,
            "Expected nowdate() to return to normal after exiting on_date context",
        )

    def test_as_user_roles(self):
        """test_as_user_roles — усередині as_user(["Sales Manager"]) frappe.get_roles() містить роль і не містить System Manager."""
        if HiveFirmTestCase is None:
            raise NotImplementedError("HiveFirmTestCase is not implemented yet in beeone_app.tests.base")

        if not hasattr(self, "as_user") and not hasattr(HiveFirmTestCase, "as_user"):
            raise NotImplementedError("as_user method is not implemented on HiveFirmTestCase")

        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")

        as_user_fn = getattr(self, "as_user", None)
        if as_user_fn is None:
            as_user_fn = HiveFirmTestCase().as_user

        prev_user = frappe.session.user
        prev_lang = getattr(frappe.local, "lang", None)

        with as_user_fn(["Sales Manager"]):
            roles = frappe.get_roles()
            self.assertIn(
                "Sales Manager",
                roles,
                "frappe.get_roles() must contain 'Sales Manager' inside as_user(['Sales Manager'])",
            )
            self.assertNotIn(
                "System Manager",
                roles,
                "frappe.get_roles() must not contain 'System Manager' inside as_user(['Sales Manager'])",
            )
            self.assertNotEqual(
                frappe.session.user,
                "Administrator",
                "as_user context must switch user away from Administrator to a temporary user",
            )
            # Check language is uk
            current_lang = getattr(frappe.local, "lang", None) or frappe.db.get_value("User", frappe.session.user, "language")
            self.assertEqual(
                current_lang,
                "uk",
                "as_user context must set language to 'uk'",
            )

        self.assertEqual(
            frappe.session.user,
            prev_user,
            "User session must be restored after exiting as_user context",
        )
        if prev_lang:
            self.assertEqual(
                getattr(frappe.local, "lang", None),
                prev_lang,
                "Language must be restored after exiting as_user context",
            )

    def test_assert_frappe_error_matches_text(self):
        """test_assert_frappe_error_matches_text — frappe.throw(_("X")) перевіряється дослівним текстом; інший текст — тест падає."""
        if HiveFirmTestCase is None:
            raise NotImplementedError("HiveFirmTestCase is not implemented yet in beeone_app.tests.base")

        if not hasattr(self, "assertFrappeError") and not hasattr(HiveFirmTestCase, "assertFrappeError"):
            raise NotImplementedError("assertFrappeError method is not implemented on HiveFirmTestCase")

        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")

        assert_err_fn = getattr(self, "assertFrappeError", None)
        if assert_err_fn is None:
            assert_err_fn = HiveFirmTestCase().assertFrappeError

        error_text = "Тестова помилка перевірки"

        def _throwing_fn():
            frappe.throw(frappe._(error_text))

        def _raw_throwing_fn():
            frappe.throw(error_text)

        def _non_throwing_fn():
            return "ok"

        # 1. Matching text must succeed (both translated and raw)
        assert_err_fn(_throwing_fn, error_text)
        assert_err_fn(_raw_throwing_fn, error_text)

        # 2. Different text must fail (raise AssertionError)
        with self.assertRaises(AssertionError, msg="assertFrappeError with different text must raise AssertionError"):
            assert_err_fn(_throwing_fn, "Інший текст якого немає в помилці")

        # 3. Non-throwing call must fail (raise AssertionError)
        with self.assertRaises(AssertionError, msg="assertFrappeError when call succeeds must raise AssertionError"):
            assert_err_fn(_non_throwing_fn, error_text)

    def test_make_falls_back_to_minimal_insert(self):
        """test_make_falls_back_to_minimal_insert — make("ToDo", description="a") повертає записаний документ."""
        if make is None:
            raise NotImplementedError("make factory function is not implemented yet in beeone_app.tests.factories")

        if frappe is None:
            raise NotImplementedError("frappe is not available in host environment; run via dev/test.sh")

        # Check factories README.md exists as required by AC2
        factories_dir = Path(__file__).resolve().parent.parent / "factories"
        readme_path = factories_dir / "README.md"
        self.assertTrue(
            readme_path.is_file(),
            f"Expected {readme_path} to exist per AC2",
        )
        readme_text = readme_path.read_text(encoding="utf-8")
        self.assertIn(
            "make",
            readme_text,
            "factories/README.md must document the make() function",
        )
        self.assertIn(
            "structure",
            readme_text,
            "factories/README.md must specify the rule for structure tasks",
        )

        # Test make fallback to minimal insert on ToDo
        doc = make("ToDo", description="a")
        self.assertIsNotNone(doc, "make('ToDo', ...) must return a document")
        self.assertEqual(doc.doctype, "ToDo")
        self.assertEqual(doc.description, "a")
        self.assertTrue(bool(doc.name), "Returned document must have a name (persisted)")
        self.assertTrue(
            frappe.db.exists("ToDo", doc.name),
            f"Document ToDo {doc.name} must exist in the database",
        )

        # Cleanup created doc
        try:
            frappe.delete_doc("ToDo", doc.name, force=True, ignore_permissions=True)
            frappe.db.commit()
        except Exception:
            pass

        # Also verify make_tag helper if available
        if make_tag is not None:
            tag1 = make_tag()
            tag2 = make_tag()
            self.assertIsInstance(tag1, str)
            self.assertNotEqual(tag1, tag2, "make_tag() must generate unique tags")
