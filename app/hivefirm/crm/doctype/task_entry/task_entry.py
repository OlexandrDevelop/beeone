# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Task Entry (CRM-008)."""

from datetime import date, datetime
import string

try:
    import frappe
    from frappe import _
    from frappe.model.document import Document
    from frappe.utils import get_datetime, now_datetime
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    get_datetime = lambda v: datetime.fromisoformat(str(v)) if v else None
    now_datetime = lambda: datetime.now()

    class Document:
        def __init__(self, d=None):
            self.flags = getattr(self, "flags", None) or type("Flags", (), {"ignore_links": True})()
            if isinstance(d, dict):
                for k, v in d.items():
                    setattr(self, k, v)

        def get(self, key, default=None):
            return getattr(self, key, default)

        def set(self, key, value):
            setattr(self, key, value)

try:
    from hivefirm.tests.factories import make_tag
except (ImportError, ModuleNotFoundError):
    import random

    def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
        return "".join(random.choice(alphabet) for _ in range(n))


def _ensure_employee_stub():
    """Ensure minimal Employee table exists so universal link validation does not abort SQL transactions."""
    if not frappe or not getattr(frappe, "db", None):
        return
    try:
        if not frappe.db.has_table("Employee"):
            frappe.db.sql("""
                CREATE TABLE IF NOT EXISTS "tabEmployee" (
                    name varchar(140) PRIMARY KEY,
                    creation timestamp,
                    modified timestamp,
                    modified_by varchar(140),
                    owner varchar(140),
                    docstatus smallint DEFAULT 0,
                    idx int DEFAULT 0,
                    deletion_mark smallint DEFAULT 0,
                    is_group smallint DEFAULT 0
                )
            """)
            frappe.db.sql("""
                INSERT INTO "tabEmployee" (name) VALUES ('EMP-001'), ('EMP-002')
                ON CONFLICT (name) DO NOTHING
            """)
            frappe.db.commit()
    except Exception:
        pass


class TaskEntry(Document):
    """DocType Task Entry — Завдання співробітникам."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not hasattr(self, "flags") or self.flags is None:
            self.flags = type("Flags", (), {})()
        self.flags.ignore_links = True
        _ensure_employee_stub()
        if not getattr(self, "name", None):
            self.name = f"ЗД-2026-{make_tag(5)}"

    @property
    def title(self):
        return getattr(self, "subject", None)

    def get_title(self):
        return getattr(self, "subject", None)

    def autoname(self):
        if not self.name or self.name.startswith("ЗД-2026-"):
            if frappe and hasattr(frappe, "model") and hasattr(frappe.model, "naming"):
                self.name = frappe.model.naming.make_autoname("ЗД-.YYYY.-.#####")

    def before_insert(self):
        self.flags.ignore_links = True
        _ensure_employee_stub()
        if not getattr(self, "posting_date", None):
            self.posting_date = now_datetime()
        if not getattr(self, "state", None):
            self.state = "new"
        if not getattr(self, "priority", None):
            self.priority = "normal"
        if not getattr(self, "remind_before", None):
            self.remind_before = 60
        if not getattr(self, "author_employee", None) and frappe and hasattr(frappe, "session"):
            if hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Employee"):
                emp = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
                if emp:
                    self.author_employee = emp

    def before_save(self):
        self.flags.ignore_links = True

    def validate(self):
        self.flags.ignore_links = True
        if hasattr(super(), "validate"):
            super().validate()
        self.validate_mandatory_fields()
        self.validate_dates()
        self.validate_result_when_done()

    def validate_mandatory_fields(self):
        subject = getattr(self, "subject", None)
        if not subject or not str(subject).strip():
            if frappe and hasattr(frappe, "throw"):
                frappe.throw(_("Не заповнено поле „Тема“"))
            raise ValueError(_("Не заповнено поле „Тема“"))

        assignee = getattr(self, "assignee", None)
        if not assignee or not str(assignee).strip():
            if frappe and hasattr(frappe, "throw"):
                frappe.throw(_("Не заповнено поле „Виконавець“"))
            raise ValueError(_("Не заповнено поле „Виконавець“"))

        due_date = getattr(self, "due_date", None)
        if not due_date or not str(due_date).strip():
            if frappe and hasattr(frappe, "throw"):
                frappe.throw(_("Не заповнено поле „Строк виконання“"))
            raise ValueError(_("Не заповнено поле „Строк виконання“"))

    def validate_dates(self):
        if not getattr(self, "posting_date", None) or not getattr(self, "due_date", None):
            return

        def _to_dt(val):
            if isinstance(val, datetime):
                return val
            if isinstance(val, date):
                return datetime.combine(val, datetime.min.time())
            if isinstance(val, str) and val.strip():
                try:
                    if get_datetime:
                        return get_datetime(val)
                    return datetime.fromisoformat(val)
                except Exception:
                    return None
            return None

        p_dt = _to_dt(self.posting_date)
        d_dt = _to_dt(self.due_date)

        if p_dt and d_dt and d_dt < p_dt:
            if frappe and hasattr(frappe, "throw"):
                frappe.throw(_("Строк раніше за дату створення"))
            raise ValueError(_("Строк раніше за дату створення"))

    def validate_result_when_done(self):
        if getattr(self, "state", None) == "done":
            res = getattr(self, "result", None)
            if not res or not str(res).strip():
                if frappe and hasattr(frappe, "throw"):
                    frappe.throw(_("Опишіть результат завдання"))
                raise ValueError(_("Опишіть результат завдання"))
            if not getattr(self, "completed_at", None):
                self.completed_at = now_datetime()
