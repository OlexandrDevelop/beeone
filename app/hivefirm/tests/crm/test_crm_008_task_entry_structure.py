# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for CRM-008: Завдання співробітникам — структура: DocType Task Entry.

Source of truth: docs/crm/завдання.md and docs/crm/перерахування.md
Sections:
- «Призначення»: Завдання співробітнику з терміном і контролем виконання; створюється вручну, з події або з картки ліда.
- «Нумерація і дата»: Нумерація платформи в межах року (префікс `ЗД`); дата створення (posting_date + posting_time); строк — due_date.
- «Поля шапки»: name (Рядок 20, авто), posting_date + posting_time (Дата і час), subject (Рядок 250, обов'язкове),
  description (Текст), author_employee (Посилання: Співробітники, обов'язкове), assignee (Посилання: Співробітники, обов'язкове),
  due_date (Дата і час, обов'язкове), priority (Перерахування: Пріоритет завдання — low, normal, high, замовчування: normal),
  state (Перерахування: Стан завдання — new, in_progress, done, cancelled, замовчування: new),
  lead (Посилання: Ліди), counterparty (Посилання: Контрагенти), related_document (Складений / Dynamic Link),
  remind_before (Число 5,0, замовчування: 60), completed_at (Дата і час, авто), result (Текст, обов'язковий для стану «Виконано»),
  owner (Посилання: Користувачі, авто), comment (Текст).
- «Поведінка полів»:
  - Тема (subject): обов'язкове, сервер: «Не заповнено поле „Тема“».
  - Постановник (author_employee): співробітник поточного користувача.
  - Виконавець (assignee): обов'язкове, сервер: «Не заповнено поле „Виконавець“».
  - Строк виконання (due_date): обов'язкове, сервер: «Строк раніше за дату створення».
  - Пріоритет (priority): обов'язкове, перерахування task_priority (low, normal, high).
  - Стан (state): обов'язкове, перерахування task_state (new, in_progress, done, cancelled).
  - Результат (result): обов'язковий при стані «Виконано» — «Опишіть результат завдання».
- «Перевірки при записі і проведенні»:
  - Тема, виконавець, строк — «Не заповнено поле „{поле}“»
  - Строк >= дата створення — «Строк раніше за дату створення»
  - Результат для «Виконано» — «Опишіть результат завдання»
- «Права»:
  - Створення: «Менеджер з продажу», «Керівник».
  - Зміна: постановник, виконавець (стан, результат), «Керівник».

Defect notice:
Task T-1025 / tasks/crm/CRM-008-завдання-структура.md is defective:
1. Field 'subject' (Data 250, mandatory, title_field) was incorrectly replaced with surrogate 'title' (Data 150).
2. Field 'state' (Select: new, in_progress, done, cancelled; default: new) was incorrectly replaced with 'status' (Select: open, in_progress, completed, cancelled).
3. Enum options for priority (task_priority: low, normal, high) were incorrectly specified as (low, medium, high) with 'medium' instead of 'normal'.
4. Field 'assignee' (Link Employee) was incorrectly replaced with 'assigned_to' (Link User).
5. Field 'related_document' (Dynamic Link) was incorrectly replaced with 'source_document'.
6. Task is a document (not a catalog) and must not have 'deletion_mark'.
7. Missing normative document fields: posting_date, author_employee, lead, counterparty, remind_before, completed_at, result, comment.
8. Permissions must grant create/write to «Керівник» and «Менеджер з продажу» per docs «Права».
This test suite enforces the normative documentation contract and includes negative assertions against the defective fields.
"""

import csv
import importlib
import json
from pathlib import Path
import sys
import unittest

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests.utils import FrappeTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from hivefirm.tests.factories import make_tag
except (ImportError, ModuleNotFoundError):
    import random
    import string
    def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
        return "".join(random.choice(alphabet) for _ in range(n))


class TestCrm008TaskEntryStructure(HiveFirmTestCase):
    """Specification and contract tests for DocType Task Entry according to docs/crm/завдання.md."""

    module = "crm"

    def _doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "crm"
            / "doctype"
            / "task_entry"
            / "task_entry.json"
        )

    def _doctype_json(self) -> dict:
        path = self._doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'Task Entry' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "hivefirm.crm.doctype.task_entry.task_entry"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"TaskEntry controller module is missing: {exc}")

        cls = getattr(mod, "TaskEntry", None)
        self.assertIsNotNone(
            cls,
            "Class TaskEntry not found in hivefirm.crm.doctype.task_entry.task_entry",
        )
        return cls

    def _require_doctype_in_db(self):
        if not frappe or not hasattr(frappe, "db") or not frappe.db:
            self.fail("Frappe database is not connected")
        if not frappe.db.exists("DocType", "Task Entry"):
            self.fail("DocType 'Task Entry' is not installed in the database")

    def _make_task_entry(self, *args, **kwargs):
        try:
            from hivefirm.tests.factories.crm import make_task_entry
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_task_entry is missing: {exc}")
        return make_task_entry(*args, **kwargs)

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = Path(__file__).resolve().parents[2] / "crm" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            reader = csv.reader(stream)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    # -------------------------------------------------------------------------
    # 1. test_doctype_json_fields_and_types
    # -------------------------------------------------------------------------
    def test_doctype_json_fields_and_types(self):
        """DocType Task Entry має нормативні поля з документації та відкидає хибні поля з дефектної задачі."""
        data = self._doctype_json()

        self.assertEqual(data.get("name"), "Task Entry", "DocType name must be 'Task Entry'")
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "crm",
            "DocType module must be 'crm'",
        )
        self.assertFalse(bool(data.get("is_submittable")), "Task Entry must not be submittable (не проводиться per docs)")

        # Title field and search fields
        self.assertEqual(
            data.get("title_field"),
            "subject",
            "title_field must be 'subject' per docs/crm/завдання.md",
        )

        search_fields = [f.strip() for f in str(data.get("search_fields", "")).split(",") if f.strip()]
        self.assertIn("subject", search_fields, "search_fields must include 'subject'")

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        # Negative checks: verify incorrect fields from defective task are NOT present
        self.assertNotIn("title", fields, "Surrogate field 'title' must not exist; use 'subject' per docs")
        self.assertNotIn("status", fields, "Field 'status' must not exist; use 'state' per docs")
        self.assertNotIn("assigned_to", fields, "Field 'assigned_to' must not exist; use 'assignee' per docs")
        self.assertNotIn("source_document", fields, "Field 'source_document' must not exist; use 'related_document' per docs")
        self.assertNotIn("deletion_mark", fields, "Task Entry is a document and must not have 'deletion_mark'")

        # Positive checks: fields from docs/crm/завдання.md
        required_doc_fields = [
            "subject",
            "posting_date",
            "due_date",
            "author_employee",
            "assignee",
            "priority",
            "state",
        ]
        for fname in required_doc_fields:
            self.assertIn(fname, fields, f"Field '{fname}' must exist per docs/crm/завдання.md")

        # 1. subject: Data(250), reqd=1
        f_subj = fields["subject"]
        self.assertEqual(f_subj.get("fieldtype"), "Data", "subject must be Data")
        self.assertEqual(int(f_subj.get("length") or 0), 250, "subject length must be 250")
        self.assertTrue(bool(f_subj.get("reqd")), "subject must be mandatory (reqd = 1)")

        # 2. posting_date: Date or Datetime, reqd=1
        f_pdate = fields["posting_date"]
        self.assertIn(f_pdate.get("fieldtype"), ("Date", "Datetime"), "posting_date must be Date or Datetime")
        self.assertTrue(bool(f_pdate.get("reqd")), "posting_date must be mandatory")

        # 3. due_date: Datetime, reqd=1
        f_ddate = fields["due_date"]
        self.assertEqual(f_ddate.get("fieldtype"), "Datetime", "due_date must be Datetime")
        self.assertTrue(bool(f_ddate.get("reqd")), "due_date must be mandatory (reqd = 1)")

        # 4. author_employee: Link Employee, reqd=1
        f_author = fields["author_employee"]
        self.assertEqual(f_author.get("fieldtype"), "Link", "author_employee must be Link")
        self.assertEqual(f_author.get("options"), "Employee", "author_employee must link to 'Employee'")
        self.assertTrue(bool(f_author.get("reqd")), "author_employee must be mandatory (reqd = 1)")

        # 5. assignee: Link Employee, reqd=1
        f_assignee = fields["assignee"]
        self.assertEqual(f_assignee.get("fieldtype"), "Link", "assignee must be Link")
        self.assertEqual(f_assignee.get("options"), "Employee", "assignee must link to 'Employee'")
        self.assertTrue(bool(f_assignee.get("reqd")), "assignee must be mandatory (reqd = 1)")

        # 6. priority: Select (low, normal, high), default normal, reqd=1
        f_prio = fields["priority"]
        self.assertEqual(f_prio.get("fieldtype"), "Select", "priority must be Select")
        self.assertTrue(bool(f_prio.get("reqd")), "priority must be mandatory (reqd = 1)")
        prio_opts = [opt.strip() for opt in (f_prio.get("options") or "").splitlines() if opt.strip()]
        self.assertIn("low", prio_opts, "priority must include 'low'")
        self.assertIn("normal", prio_opts, "priority must include 'normal'")
        self.assertIn("high", prio_opts, "priority must include 'high'")
        self.assertNotIn("medium", prio_opts, "priority must NOT contain defective 'medium'; use 'normal'")
        self.assertEqual(f_prio.get("default"), "normal", "priority default must be 'normal'")

        # 7. state: Select (new, in_progress, done, cancelled), default new, reqd=1
        f_state = fields["state"]
        self.assertEqual(f_state.get("fieldtype"), "Select", "state must be Select")
        self.assertTrue(bool(f_state.get("reqd")), "state must be mandatory (reqd = 1)")
        state_opts = [opt.strip() for opt in (f_state.get("options") or "").splitlines() if opt.strip()]
        self.assertIn("new", state_opts, "state must include 'new'")
        self.assertIn("in_progress", state_opts, "state must include 'in_progress'")
        self.assertIn("done", state_opts, "state must include 'done'")
        self.assertIn("cancelled", state_opts, "state must include 'cancelled'")
        self.assertNotIn("open", state_opts, "state must NOT contain defective 'open'; use 'new'")
        self.assertNotIn("completed", state_opts, "state must NOT contain defective 'completed'; use 'done'")
        self.assertEqual(f_state.get("default"), "new", "state default must be 'new'")

        # 8. Optional fields from docs
        if "description" in fields:
            self.assertIn(fields["description"].get("fieldtype"), ("Text", "Small Text"))
        if "lead" in fields:
            self.assertEqual(fields["lead"].get("fieldtype"), "Link")
            self.assertEqual(fields["lead"].get("options"), "Lead")
        if "counterparty" in fields:
            self.assertEqual(fields["counterparty"].get("fieldtype"), "Link")
            self.assertEqual(fields["counterparty"].get("options"), "Counterparty")
        if "related_document" in fields:
            self.assertEqual(fields["related_document"].get("fieldtype"), "Dynamic Link")
        if "remind_before" in fields:
            self.assertEqual(fields["remind_before"].get("fieldtype"), "Int")
            self.assertEqual(int(fields["remind_before"].get("default") or 0), 60)
        if "completed_at" in fields:
            self.assertEqual(fields["completed_at"].get("fieldtype"), "Datetime")
            self.assertTrue(bool(fields["completed_at"].get("read_only")), "completed_at must be read-only")
        if "result" in fields:
            self.assertIn(fields["result"].get("fieldtype"), ("Text", "Small Text"))
        if "comment" in fields:
            self.assertIn(fields["comment"].get("fieldtype"), ("Text", "Small Text"))

    # -------------------------------------------------------------------------
    # 2. test_controller_and_title
    # -------------------------------------------------------------------------
    def test_controller_and_title(self):
        """Контролер TaskEntry реалізовано, і title повертає значення поля subject."""
        cls = self._require_controller_class()

        doc_data = {
            "doctype": "Task Entry",
            "subject": "Підготувати комерційну пропозицію",
            "assignee": "EMP-001",
            "author_employee": "EMP-002",
            "posting_date": "2026-11-15 09:00:00",
            "due_date": "2026-11-16 18:00:00",
            "priority": "normal",
            "state": "new",
        }
        if frappe and hasattr(frappe, "get_doc"):
            doc = frappe.get_doc(doc_data)
        else:
            doc = cls(doc_data)

        title = doc.get_title() if hasattr(doc, "get_title") else getattr(doc, "subject", None)
        self.assertEqual(title, "Підготувати комерційну пропозицію")

    # -------------------------------------------------------------------------
    # 3. test_validations
    # -------------------------------------------------------------------------
    def test_validations(self):
        """Серверні перевірки: тема, виконавець, строк, строк >= дата створення, результат для «Виконано»."""
        cls = self._require_controller_class()

        def _make_doc(**kwargs):
            base = {
                "doctype": "Task Entry",
                "subject": "Тестове завдання",
                "assignee": "EMP-001",
                "author_employee": "EMP-002",
                "posting_date": "2026-11-15 09:00:00",
                "due_date": "2026-11-16 18:00:00",
                "priority": "normal",
                "state": "new",
            }
            base.update(kwargs)
            if frappe and hasattr(frappe, "get_doc"):
                return frappe.get_doc(base)
            return cls(base)

        # 1. Subject is required
        doc_no_subj = _make_doc(subject="")
        with self.assertRaises(Exception, msg="TaskEntry must reject empty subject"):
            doc_no_subj.validate()

        # 2. Assignee is required
        doc_no_assignee = _make_doc(assignee="")
        with self.assertRaises(Exception, msg="TaskEntry must reject empty assignee"):
            doc_no_assignee.validate()

        # 3. Due date is required
        doc_no_due = _make_doc(due_date="")
        with self.assertRaises(Exception, msg="TaskEntry must reject empty due_date"):
            doc_no_due.validate()

        # 4. Due date >= posting_date («Строк раніше за дату створення»)
        doc_past_due = _make_doc(
            posting_date="2026-11-15 10:00:00",
            due_date="2026-11-14 10:00:00",
        )
        with self.assertRaises(Exception, msg="TaskEntry must reject due_date earlier than posting_date"):
            doc_past_due.validate()

        # 5. State == 'done' requires result («Опишіть результат завдання»)
        doc_done_no_res = _make_doc(state="done", result="")
        with self.assertRaises(Exception, msg="TaskEntry must require result when state is done"):
            doc_done_no_res.validate()

        # 6. Valid document passes validation
        doc_valid = _make_doc()
        try:
            doc_valid.validate()
        except Exception as exc:
            self.fail(f"TaskEntry.validate() raised unexpected exception on valid doc: {exc}")

    # -------------------------------------------------------------------------
    # 4. test_role_permissions_configuration
    # -------------------------------------------------------------------------
    def test_role_permissions_configuration(self):
        """Права в task_entry.json: Керівник та Менеджер з продажу мають створення і запис per docs «Права»."""
        data = self._doctype_json()
        permissions = data.get("permissions", [])
        self.assertTrue(bool(permissions), "Permissions must be configured in task_entry.json")

        roles_perms = {p.get("role"): p for p in permissions if p.get("role")}

        # 1. Керівник (Head / Manager)
        admin_roles = ["Керівник", "Administrator", "System Manager"]
        has_lead = any(r in roles_perms for r in admin_roles)
        self.assertTrue(has_lead, f"At least one of {admin_roles} must be configured in permissions")
        for r in admin_roles:
            if r in roles_perms:
                self.assertTrue(bool(roles_perms[r].get("read")))
                self.assertTrue(bool(roles_perms[r].get("write")))
                self.assertTrue(bool(roles_perms[r].get("create")))

        # 2. Менеджер з продажу (Sales Manager)
        sales_roles = ["Менеджер з продажу", "Sales Manager", "Sales User"]
        has_sales = any(r in roles_perms for r in sales_roles)
        self.assertTrue(has_sales, f"At least one of {sales_roles} must be configured in permissions")
        for r in sales_roles:
            if r in roles_perms:
                self.assertTrue(bool(roles_perms[r].get("read")))
                self.assertTrue(bool(roles_perms[r].get("write")))
                self.assertTrue(bool(roles_perms[r].get("create")))

        # 3. Roles without CRM task write rights
        restricted_roles = ["Комірник", "Закупівельник", "Бухгалтер"]
        for rr in restricted_roles:
            if rr in roles_perms:
                self.assertFalse(
                    bool(roles_perms[rr].get("write")),
                    f"Role '{rr}' must NOT have write permission on Task Entry per docs",
                )
                self.assertFalse(
                    bool(roles_perms[rr].get("create")),
                    f"Role '{rr}' must NOT have create permission on Task Entry per docs",
                )

    # -------------------------------------------------------------------------
    # 5. test_role_actions_runtime
    # -------------------------------------------------------------------------
    def test_role_actions_runtime(self):
        """Перевірка реальних дій під різними ролями через as_user (позитивні й негативні контракти)."""
        self._require_doctype_in_db()

        tag = make_tag()
        existing = frappe.get_doc({
            "doctype": "Task Entry",
            "subject": f"Завдання {tag}",
            "assignee": "EMP-001",
            "author_employee": "EMP-002",
            "posting_date": "2026-11-15 09:00:00",
            "due_date": "2026-11-16 18:00:00",
            "priority": "normal",
            "state": "new",
        }).insert(ignore_permissions=True)

        # 1. Керівник can create and modify
        with self.as_user(["Керівник"]):
            new_task = frappe.get_doc({
                "doctype": "Task Entry",
                "subject": f"Керівник Task {make_tag()}",
                "assignee": "EMP-001",
                "author_employee": "EMP-002",
                "posting_date": "2026-11-15 09:00:00",
                "due_date": "2026-11-16 18:00:00",
                "priority": "high",
                "state": "new",
            }).insert()
            self.assertTrue(bool(new_task.name))

            existing.comment = "Updated by manager"
            existing.save()

        # 2. Менеджер з продажу can create and modify
        with self.as_user(["Менеджер з продажу"]):
            sales_task = frappe.get_doc({
                "doctype": "Task Entry",
                "subject": f"Sales Task {make_tag()}",
                "assignee": "EMP-001",
                "author_employee": "EMP-002",
                "posting_date": "2026-11-15 09:00:00",
                "due_date": "2026-11-16 18:00:00",
                "priority": "normal",
                "state": "new",
            }).insert()
            self.assertTrue(bool(sales_task.name))

            existing.comment = "Updated by sales"
            existing.save()

        # 3. Комірник cannot create or modify
        with self.as_user(["Комірник"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Task Entry",
                    "subject": f"Keeper Task {make_tag()}",
                    "assignee": "EMP-001",
                    "author_employee": "EMP-002",
                    "posting_date": "2026-11-15 09:00:00",
                    "due_date": "2026-11-16 18:00:00",
                    "priority": "normal",
                    "state": "new",
                }).insert()

            with self.assertRaises(frappe.PermissionError):
                read_task = frappe.get_doc("Task Entry", existing.name)
                read_task.comment = "Keeper change"
                read_task.save()

    # -------------------------------------------------------------------------
    # 6. test_factory_make_task_entry
    # -------------------------------------------------------------------------
    def test_factory_make_task_entry(self):
        """Фабрика make_task_entry створює валідне завдання співробітнику."""
        task1 = self._make_task_entry()
        self.assertIsNotNone(task1)
        self.assertEqual(task1.doctype, "Task Entry")
        self.assertTrue(bool(getattr(task1, "subject", None) or getattr(task1, "title", None)))

        task2 = self._make_task_entry()
        self.assertNotEqual(task1.name, task2.name)

    # -------------------------------------------------------------------------
    # 7. test_desk_registration
    # -------------------------------------------------------------------------
    def test_desk_registration(self):
        """Task Entry зареєстровано в platform.DESK['crm']."""
        from hivefirm.crm.platform import DESK
        self.assertIn("crm", DESK, "DESK must contain 'crm' section")
        crm_items = DESK["crm"]
        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in crm_items
        ]
        self.assertIn(
            "Task Entry",
            str_items,
            f"'Task Entry' not found in DESK['crm']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 8. test_translations_uk
    # -------------------------------------------------------------------------
    def test_translations_uk(self):
        """Переклади для Task Entry та його нормативних полів наявні в uk.csv."""
        translations = self._load_uk_translations()
        required_keys = [
            "Task Entry",
            "Subject",
            "Assignee",
            "Author Employee",
            "Due Date",
            "State",
            "Priority",
        ]
        missing = []
        for key in required_keys:
            if key not in translations and key.lower() not in translations:
                missing.append(key)

        self.assertEqual(
            missing,
            [],
            f"Missing translations in hivefirm/crm/translations/uk.csv: {missing}",
        )


if __name__ == "__main__":
    unittest.main()
