from contextlib import contextmanager
from datetime import datetime, date
from unittest.mock import patch
import frappe
try:
    from frappe.tests.utils import FrappeTestCase
except (ImportError, ModuleNotFoundError):
    from frappe.tests import IntegrationTestCase as FrappeTestCase


def _settings_snapshot():
    return dict(frappe.db.sql("""select field, value from "tabSingles" where doctype = 'BeeOne Settings'"""))


def _restore_settings(owner, snapshot):
    """After the rollback of a class: the constants committed by its tests get the values they had before the class."""
    import sys

    from beeone_app.company.settings import clear_settings_cache

    current = _settings_snapshot()
    changed = sorted(field for field in set(snapshot) | set(current) if snapshot.get(field) != current.get(field))
    if changed:
        print(f"BeeOne Settings committed by {owner}: {', '.join(changed)}; restored", file=sys.stderr)
        for field in changed:
            # the stored text as it was (set_single_value would store a converted value)
            frappe.db.sql("""delete from "tabSingles" where doctype = 'BeeOne Settings' and field = %s""", field)
            if field in snapshot:
                frappe.db.sql("""insert into "tabSingles" (doctype, field, value) values ('BeeOne Settings', %s, %s)""",
                              (field, snapshot[field]))
        frappe.db.commit()
    clear_settings_cache()


class HiveFirmTestCase(FrappeTestCase):
    """Base test case for HiveFirm tests.
    Rolls back transaction after each test, provides user context, frozen date,
    and exact error assertion.
    """

    _bootstrapped = False

    @classmethod
    def setUpClass(cls):
        # the runner calls the before_tests hook only for IntegrationTestCase classes: fill the constants here, once
        if not HiveFirmTestCase._bootstrapped:
            from beeone_app.tests.bootstrap import before_tests

            before_tests()
            HiveFirmTestCase._bootstrapped = True
        # the constants are cached in redis, which a rollback does not undo: a value a test switched on (use_*) stayed
        # in the cache for the next test files. Each class starts and ends with the cache of the database values.
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        # added before the rollback cleanup of the base: runs after it. A constant a test committed is put back, so that
        # no test file leaves its BeeOne Settings to the next ones; the class is named on stderr.
        cls.addClassCleanup(_restore_settings, cls.__qualname__, _settings_snapshot())
        super().setUpClass()

    def tearDown(self):
        super().tearDown()
        frappe.db.rollback()
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()

    @contextmanager
    def on_date(self, target_date: str):
        """Context manager to freeze frappe.utils.nowdate and now_datetime to target_date."""
        target_str = str(target_date)[:10]
        dt = datetime.strptime(target_str, "%Y-%m-%d")

        def _mock_nowdate():
            return target_str

        def _mock_now_datetime():
            return dt

        orig_utils_nowdate = getattr(frappe.utils, "nowdate", None)
        orig_utils_now_datetime = getattr(frappe.utils, "now_datetime", None)
        orig_data_nowdate = getattr(frappe.utils.data, "nowdate", None)
        orig_data_now_datetime = getattr(frappe.utils.data, "now_datetime", None)

        frappe.utils.nowdate = _mock_nowdate
        frappe.utils.now_datetime = _mock_now_datetime
        frappe.utils.data.nowdate = _mock_nowdate
        frappe.utils.data.now_datetime = _mock_now_datetime

        try:
            yield
        finally:
            frappe.utils.nowdate = orig_utils_nowdate
            frappe.utils.now_datetime = orig_utils_now_datetime
            frappe.utils.data.nowdate = orig_data_nowdate
            frappe.utils.data.now_datetime = orig_data_now_datetime

    @contextmanager
    def as_user(self, roles: list[str]):
        """Context manager: temporary user with specified roles and language 'uk'."""
        from beeone_app.tests.factories import make_tag

        temp_user_email = f"test_{make_tag()}@example.com"
        roles_list = list(roles)

        # Create temporary user
        user_doc = frappe.get_doc({
            "doctype": "User",
            "email": temp_user_email,
            "first_name": "Test",
            "last_name": "User",
            "language": "uk",
            "roles": [{"role": r} for r in roles_list],
        })
        user_doc.insert(ignore_permissions=True)

        prev_user = frappe.session.user
        prev_lang = getattr(frappe.local, "lang", None)

        frappe.set_user(temp_user_email)
        frappe.local.lang = "uk"

        try:
            yield
        finally:
            frappe.set_user(prev_user)
            if prev_lang:
                frappe.local.lang = prev_lang
            try:
                frappe.delete_doc("User", temp_user_email, force=True, ignore_permissions=True)
            except Exception:
                pass

    def assertFrappeError(self, fn, text: str, *args, **kwargs):
        """Assertion that calling fn raises a Frappe error containing text.
        Text is compared verbatim against the error message or Ukrainian translation.
        """
        translated_text = frappe._(text, lang="uk") if hasattr(frappe, "_") else text
        try:
            fn(*args, **kwargs)
        except Exception as e:
            err_msg = str(e)
            if text in err_msg or translated_text in err_msg:
                return
            raise AssertionError(
                f"expected error containing '{text}' (or '{translated_text}'), but got: '{err_msg}'"
            )
        raise AssertionError(f"expected an error with '{text}', but the call succeeded")


def desk_names(items):
    """DocType/page names of the items of one DESK section (an item is a name or a dict with doctype/target)."""
    return [i if isinstance(i, str) else (i.get("doctype") or i.get("target")) for i in items]
