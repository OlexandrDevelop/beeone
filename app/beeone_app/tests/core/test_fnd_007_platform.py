import importlib
import json
from pathlib import Path
import sys
import types
from contextlib import contextmanager
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

try:
    from beeone_app.core import platform
except ImportError:
    platform = None

_ABSENT = object()


@contextmanager
def _modules(fakes):
    """Put fake modules into sys.modules and put back only these keys afterwards.

    patch.dict(sys.modules) restores the whole dict: the modules first imported inside it (e.g. by after_migrate) are
    dropped and imported again later as new objects, and pickling a cached document of the old class fails.
    """
    saved = {name: sys.modules.get(name, _ABSENT) for name in fakes}
    sys.modules.update(fakes)
    try:
        yield
    finally:
        for name, module in saved.items():
            if module is _ABSENT:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


class TestFnd007Platform(IntegrationTestCase):
    """Червоні тести для FND-007: Підключення модулів до хуків платформи."""

    def _require_platform(self):
        if platform is None:
            raise NotImplementedError("beeone_app.core.platform is not implemented yet")
        return platform

    def _get_func(self, *names):
        p = self._require_platform()
        for name in names:
            if hasattr(p, name):
                return getattr(p, name)
        raise NotImplementedError(
            f"None of function names {names} is implemented in beeone_app.core.platform"
        )

    def test_collects_posted_editable(self):
        """test_collects_posted_editable — тимчасово підмінений platform.py модуля дає DocType у хуку beeone_posted_editable."""
        get_posted = self._get_func("get_posted_editable", "collect_posted_editable")

        test_doctype = "Test FND007 Posted Doc"
        mock_module = types.ModuleType("beeone_app.company.platform")
        mock_module.POSTED_EDITABLE = [test_doctype]

        with _modules({"beeone_app.company.platform": mock_module}):
            collected = get_posted()
            self.assertIn(
                test_doctype,
                collected,
                f"{test_doctype} not found in collected posted editable doctypes",
            )

            # Перевірка через хук beeone_posted_editable або модуль beeone.posted_edit
            try:
                import beeone_app.hooks

                importlib.reload(beeone_app.hooks)
                if hasattr(frappe, "client_cache") and frappe.client_cache:
                    frappe.client_cache.delete_value("app_hooks")
                if hasattr(frappe.local, "request_cache"):
                    frappe.local.request_cache.clear()

                hooks_list = frappe.get_hooks("beeone_posted_editable") or []
                self.assertIn(test_doctype, hooks_list)

                from frappe.beeone import posted_edit

                self.assertTrue(posted_edit.enabled(test_doctype))
            except (ImportError, AttributeError):
                pass

    def test_collects_status_machines(self):
        """test_collects_status_machines — збирання STATUS_MACHINES у форматі хука beeone_status_machines."""
        get_status = self._get_func("get_status_machines", "collect_status_machines")

        test_doctype = "Test FND007 Status Doc"
        test_rule = {
            "field": "status",
            "transitions": {
                ("Draft", "Open"): {"command": "Open", "roles": ["Manager"]},
                ("Open", "Closed"): {"command": "Close"},
            },
        }
        mock_module = types.ModuleType("beeone_app.sales.platform")
        mock_module.STATUS_MACHINES = {test_doctype: test_rule}

        with _modules({"beeone_app.sales.platform": mock_module}):
            machines = get_status()
            self.assertIn(test_doctype, machines)
            self.assertEqual(machines[test_doctype].get("field", "status"), "status")
            transitions = machines[test_doctype].get("transitions", {})
            self.assertIn(("Draft", "Open"), transitions)
            self.assertEqual(transitions[("Draft", "Open")].get("command"), "Open")

            # Перевірка інтеграції з frappe.beeone.status
            try:
                from frappe.beeone import status

                status.clear_cache()
                machine = status.get_machine(test_doctype)
                if machine:
                    self.assertEqual(machine.field, "status")
                    self.assertEqual(machine.rule("Draft", "Open").get("command"), "Open")
            except (ImportError, AttributeError):
                pass

    def test_collects_change_log(self):
        """test_collects_change_log — збирання CHANGE_LOG для хука beeone_change_log_doctypes."""
        get_change_log = self._get_func("get_change_log", "collect_change_log")

        test_doctype = "Test FND007 Log Doc"
        mock_module = types.ModuleType("beeone_app.inventory.platform")
        mock_module.CHANGE_LOG = [test_doctype]

        with _modules({"beeone_app.inventory.platform": mock_module}):
            collected = get_change_log()
            self.assertIn(
                test_doctype,
                collected,
                f"{test_doctype} not found in collected change log doctypes",
            )

            try:
                import beeone_app.hooks

                importlib.reload(beeone_app.hooks)
                if hasattr(frappe, "client_cache") and frappe.client_cache:
                    frappe.client_cache.delete_value("app_hooks")
                if hasattr(frappe.local, "request_cache"):
                    frappe.local.request_cache.clear()

                hooks_list = frappe.get_hooks("beeone_change_log_doctypes") or []
                self.assertIn(test_doctype, hooks_list)
            except (ImportError, AttributeError):
                pass

    def test_collects_desk_sections(self):
        """test_collects_desk_sections — збирання DESK та ROLE_DESKS з platform.py модулів."""
        get_desk = self._get_func(
            "get_desk_sections", "collect_desk_sections", "get_sections"
        )

        mock_module = types.ModuleType("beeone_app.sales.platform")
        mock_module.DESK = {"sales": ["Customer Order", "Sales Invoice"]}
        mock_module.ROLE_DESKS = {"Sales Manager": ["sales"]}

        with _modules({"beeone_app.sales.platform": mock_module}):
            sections = get_desk()
            if isinstance(sections, dict):
                self.assertIn("sales", sections)
                items = sections["sales"]
                if isinstance(items, dict):
                    items = items.get("commands", items.get("items", []))
                str_items = [
                    i if isinstance(i, str) else i.get("target", "") for i in items
                ]
                self.assertIn("Customer Order", str_items)
            elif isinstance(sections, list):
                section_ids = [s.get("id") for s in sections if isinstance(s, dict)]
                self.assertIn("sales", section_ids)
                target_section = next(s for s in sections if s.get("id") == "sales")
                commands = target_section.get("commands", [])
                cmd_targets = [
                    c.get("target", c) if isinstance(c, dict) else c for c in commands
                ]
                self.assertIn("Customer Order", cmd_targets)
            else:
                self.fail(f"Unexpected type for desk sections: {type(sections)}")

            # Перевірка role_desks, якщо функція присутня
            get_roles = getattr(
                platform,
                "get_role_desks",
                getattr(platform, "collect_role_desks", None),
            )
            if get_roles:
                role_desks = get_roles()
                self.assertIn("Sales Manager", role_desks)

    def test_basis_entries_registered(self):
        """test_basis_entries_registered — запис з BASIS є в basis_map після after_migrate."""
        after_migrate = self._get_func("after_migrate")

        test_entry = {
            "source": "Test FND007 Source",
            "target": "Test FND007 Target",
            "method": "beeone_app.sales.api.make_target",
            "label": "Target Doc",
            "submitted": True,
        }
        mock_module = types.ModuleType("beeone_app.sales.platform")
        mock_module.BASIS = [test_entry]

        with _modules({"beeone_app.sales.platform": mock_module}):
            after_migrate()

            found = False
            try:
                from frappe.beeone import basis

                entries = basis.get_entries("Test FND007 Source")
                found = any(
                    e.get("target") == "Test FND007 Target"
                    and e.get("method") == "beeone_app.sales.api.make_target"
                    for e in entries
                )
            except (ImportError, AttributeError):
                pass

            if not found:
                hooks_basis = frappe.get_hooks("basis_map") or []
                found = any(
                    e.get("source") == "Test FND007 Source"
                    and e.get("target") == "Test FND007 Target"
                    for e in hooks_basis
                )

            if not found:
                get_basis = getattr(
                    platform,
                    "get_basis_map",
                    getattr(platform, "collect_basis_map", getattr(platform, "collect_basis", None)),
                )
                if get_basis:
                    collected = get_basis()
                    found = any(
                        e.get("source") == "Test FND007 Source"
                        and e.get("target") == "Test FND007 Target"
                        for e in collected
                    )

            self.assertTrue(found, "Basis entry not found in basis_map after after_migrate")

    def test_doc_events_merged(self):
        """test_doc_events_merged — DOC_EVENTS двох модулів для того самого DocType платформі обидва потрапляють у doc_events (обидва обробники викликаються при validate)."""
        get_doc_events = self._get_func("get_doc_events", "collect_doc_events")

        calls = []

        def handler_a(doc, method=None):
            calls.append("handler_a")

        def handler_b(doc, method=None):
            calls.append("handler_b")

        mock_handlers = types.ModuleType("beeone_app.tests.fnd007_handlers")
        mock_handlers.handler_a = handler_a
        mock_handlers.handler_b = handler_b

        mock_mod1 = types.ModuleType("beeone_app.company.platform")
        mock_mod1.DOC_EVENTS = {
            "Currency": {"validate": "beeone_app.tests.fnd007_handlers.handler_a"}
        }

        mock_mod2 = types.ModuleType("beeone_app.finance.platform")
        mock_mod2.DOC_EVENTS = {
            "Currency": {"validate": "beeone_app.tests.fnd007_handlers.handler_b"}
        }

        with _modules(
            {
                "beeone_app.tests.fnd007_handlers": mock_handlers,
                "beeone_app.company.platform": mock_mod1,
                "beeone_app.finance.platform": mock_mod2,
            },
        ):
            merged_events = get_doc_events()
            self.assertIn("Currency", merged_events)
            currency_events = merged_events["Currency"]
            self.assertIn("validate", currency_events)
            validate_handlers = currency_events["validate"]
            if isinstance(validate_handlers, str):
                validate_handlers = [validate_handlers]

            self.assertIn(
                "beeone_app.tests.fnd007_handlers.handler_a", validate_handlers
            )
            self.assertIn(
                "beeone_app.tests.fnd007_handlers.handler_b", validate_handlers
            )

            # Перевірка виклику обох обробників
            doc = frappe.new_doc("Currency")
            doc.currency_name = "Test Currency"
            doc.name = "TST"

            for h in validate_handlers:
                fn = frappe.get_attr(h)
                fn(doc, "validate")

            self.assertIn("handler_a", calls)
            self.assertIn("handler_b", calls)

    def test_custom_fields_created(self):
        """test_custom_fields_created — поле з beeone_app/<модуль>/custom/currency.json існує як Custom Field після after_migrate."""
        after_migrate = self._get_func("after_migrate")

        test_field = "fnd007_test_custom_field"
        custom_dir = Path(frappe.get_app_path("beeone_app")) / "company" / "custom"
        custom_file = custom_dir / "currency.json"

        custom_dir.mkdir(parents=True, exist_ok=True)
        original_content = custom_file.read_text(encoding="utf-8") if custom_file.exists() else None
        try:
            if frappe.db.exists(
                "Custom Field", {"dt": "Currency", "fieldname": test_field}
            ):
                frappe.db.delete(
                    "Custom Field", {"dt": "Currency", "fieldname": test_field}
                )
                frappe.db.commit()

            config = (
                json.loads(original_content)
                if original_content
                else {"doctype": "Currency", "sync_on_migrate": True}
            )
            config.setdefault("custom_fields", []).append(
                {
                    "dt": "Currency",
                    "fieldname": test_field,
                    "label": "Test FND007 Custom Field",
                    "fieldtype": "Data",
                    "insert_after": "symbol",
                }
            )
            custom_file.write_text(json.dumps(config, indent=2), encoding="utf-8")

            after_migrate()

            exists = frappe.db.exists(
                "Custom Field", {"dt": "Currency", "fieldname": test_field}
            )
            self.assertTrue(
                exists,
                f"Custom Field Currency-{test_field} does not exist after after_migrate",
            )
        finally:
            if original_content is None:
                custom_file.unlink(missing_ok=True)
            else:
                custom_file.write_text(original_content, encoding="utf-8")
            if frappe.db.exists(
                "Custom Field", {"dt": "Currency", "fieldname": test_field}
            ):
                frappe.db.delete(
                    "Custom Field", {"dt": "Currency", "fieldname": test_field}
                )
                frappe.db.commit()

    def test_extend_classes(self):
        """test_extend_classes — метод домішки з EXTEND_CLASSES для User доступний на frappe.get_doc("User", …)."""
        get_extend = self._get_func("get_extend_classes", "collect_extend_classes")

        class TestUserMixin:
            def fnd007_test_mixin_method(self):
                return f"Extended User: {self.name}"

        mock_ext_module = types.ModuleType("beeone_app.tests.fnd007_mixin")
        mock_ext_module.TestUserMixin = TestUserMixin

        mock_mod = types.ModuleType("beeone_app.company.platform")
        mock_mod.EXTEND_CLASSES = {"User": "beeone_app.tests.fnd007_mixin.TestUserMixin"}

        with _modules(
            {
                "beeone_app.tests.fnd007_mixin": mock_ext_module,
                "beeone_app.company.platform": mock_mod,
            },
        ):
            classes = get_extend()
            self.assertIn("User", classes)
            ext_path = classes["User"]
            if isinstance(ext_path, list):
                self.assertIn("beeone_app.tests.fnd007_mixin.TestUserMixin", ext_path)
            else:
                self.assertEqual(ext_path, "beeone_app.tests.fnd007_mixin.TestUserMixin")

            from frappe.model.base_document import _create_extended_class

            def _drop_user_controller():
                _create_extended_class.cache_clear()
                if hasattr(frappe, "controllers") and frappe.local.site in frappe.controllers:
                    frappe.controllers[frappe.local.site].pop("User", None)
                if hasattr(frappe, "lazy_controllers") and frappe.local.site in frappe.lazy_controllers:
                    frappe.lazy_controllers[frappe.local.site].pop("User", None)

            _drop_user_controller()
            # the User class extended with the fake mixin must not stay cached for the next tests
            self.addCleanup(_drop_user_controller)

            with patch.dict(
                frappe.get_hooks("extend_doctype_class", {}),
                {"User": ["beeone_app.tests.fnd007_mixin.TestUserMixin"]},
            ):
                doc = frappe.get_doc("User", "Administrator")
                self.assertTrue(
                    hasattr(doc, "fnd007_test_mixin_method"),
                    "Method fnd007_test_mixin_method not found on User document",
                )
                self.assertEqual(
                    doc.fnd007_test_mixin_method(), "Extended User: Administrator"
                )

    def test_boot_functions_called(self):
        """test_boot_functions_called — функції BOOT двох модулів обидва додають свої ключі в bootinfo."""
        boot_session = self._get_func("boot_session", "extend_bootinfo")

        def boot_company(bootinfo):
            bootinfo.fnd007_company_boot = "company_ready"

        def boot_finance(bootinfo):
            bootinfo.fnd007_finance_boot = "finance_ready"

        mock_boot_mod = types.ModuleType("beeone_app.tests.fnd007_boot")
        mock_boot_mod.boot_company = boot_company
        mock_boot_mod.boot_finance = boot_finance

        mock_mod1 = types.ModuleType("beeone_app.company.platform")
        mock_mod1.BOOT = "beeone_app.tests.fnd007_boot.boot_company"

        mock_mod2 = types.ModuleType("beeone_app.finance.platform")
        mock_mod2.BOOT = "beeone_app.tests.fnd007_boot.boot_finance"

        with _modules(
            {
                "beeone_app.tests.fnd007_boot": mock_boot_mod,
                "beeone_app.company.platform": mock_mod1,
                "beeone_app.finance.platform": mock_mod2,
            },
        ):
            bootinfo = frappe._dict()
            boot_session(bootinfo)

            self.assertEqual(bootinfo.get("fnd007_company_boot"), "company_ready")
            self.assertEqual(bootinfo.get("fnd007_finance_boot"), "finance_ready")

    def test_module_without_platform_vars(self):
        """test_module_without_platform_vars — модуль без змінних не ламає збирання."""
        p = self._require_platform()

        mock_empty_mod = types.ModuleType("beeone_app.empty_module.platform")

        with _modules(
            {"beeone_app.empty_module.platform": mock_empty_mod}
        ):
            collectors = [
                ("get_posted_editable", "collect_posted_editable"),
                ("get_status_machines", "collect_status_machines"),
                ("get_change_log", "collect_change_log"),
                ("get_desk_sections", "collect_desk_sections", "get_sections"),
                ("get_role_desks", "collect_role_desks"),
                ("get_accounting_totals", "collect_accounting_totals"),
                ("get_basis_map", "collect_basis_map", "collect_basis"),
                ("get_doc_events", "collect_doc_events"),
                ("get_extend_classes", "collect_extend_classes"),
            ]
            for names in collectors:
                for name in names:
                    fn = getattr(p, name, None)
                    if fn:
                        res = fn()
                        self.assertIsNotNone(res)
                        break

            boot_fn = getattr(p, "boot_session", getattr(p, "extend_bootinfo", None))
            if boot_fn:
                dummy_boot = frappe._dict()
                boot_fn(dummy_boot)

            after_migrate_fn = getattr(p, "after_migrate", None)
            if after_migrate_fn:
                after_migrate_fn()
