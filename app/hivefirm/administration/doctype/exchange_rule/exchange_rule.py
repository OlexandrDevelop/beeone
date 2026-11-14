# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Exchange Rule (ADM-006).
Source of truth: docs/адміністрування/правила-обміну.md
"""

import json

try:
    import frappe
    from frappe import _
    from frappe.model.document import Document
    from frappe.utils import now_datetime
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    now_datetime = lambda: None

    class Document:
        def __init__(self, d=None):
            if isinstance(d, dict):
                self.__dict__.update(d)

        def get(self, key, default=None):
            return getattr(self, key, default)


ALLOWED_DIRECTIONS = ("Import", "Export")
ALLOWED_SCHEDULES = ("Manual", "Hourly", "Daily", "Weekly")
ALLOWED_TRANSFORMS = ("", "Strip", "Upper", "Lower", "Number", "Integer", "Date")


class ExchangeRule(Document):
    """DocType Exchange Rule — налаштування обміну даними."""

    def autoname(self):
        if self.rule_name:
            self.name = self.rule_name.strip()

    def before_insert(self):
        if not self.name and self.rule_name:
            self.name = self.rule_name.strip()

    def validate(self):
        if hasattr(super(), "validate"):
            super().validate()
        self.validate_mandatory_fields()
        self.validate_unique_rule_name()
        self.validate_options_json()
        self.validate_mappings()

    def validate_mandatory_fields(self):
        if not self.get("rule_name"):
            msg = _("Не заповнено поле „Найменування“")
            if frappe:
                frappe.throw(msg, title=_("Exchange Rule"))
            raise ValueError(msg)

        if not self.get("handler"):
            msg = _("Не заповнено поле „Обробник“")
            if frappe:
                frappe.throw(msg, title=_("Exchange Rule"))
            raise ValueError(msg)

        if not self.get("direction"):
            msg = _("Не заповнено поле „Напрям“")
            if frappe:
                frappe.throw(msg, title=_("Exchange Rule"))
            raise ValueError(msg)

        if self.direction not in ALLOWED_DIRECTIONS:
            msg = _("Неприпустимий напрям обміну: {0}").format(self.direction)
            if frappe:
                frappe.throw(msg, title=_("Exchange Rule"))
            raise ValueError(msg)

        if self.schedule and self.schedule not in ALLOWED_SCHEDULES:
            msg = _("Неприпустимий розклад: {0}").format(self.schedule)
            if frappe:
                frappe.throw(msg, title=_("Exchange Rule"))
            raise ValueError(msg)

    def validate_unique_rule_name(self):
        if not frappe or not self.rule_name:
            return
        is_new = self.is_new() if hasattr(self, "is_new") else not getattr(self, "__islocal", False)
        filters = {"rule_name": self.rule_name}
        if not is_new and self.name:
            filters["name"] = ["!=", self.name]
        existing = frappe.db.exists("Exchange Rule", filters)
        if existing:
            msg = _("Правило „{0}“ уже існує").format(self.rule_name)
            frappe.throw(msg, frappe.ValidationError, title=_("Exchange Rule"))

    def validate_options_json(self):
        if not self.options:
            return
        opts = self.options
        if isinstance(opts, str):
            opts_str = opts.strip()
            if not opts_str:
                return
            try:
                parsed = json.loads(opts_str)
            except Exception:
                msg = _("Параметри мають бути коректним JSON-об'єктом")
                if frappe:
                    frappe.throw(msg, frappe.ValidationError, title=_("Exchange Rule"))
                raise ValueError(msg)
            if not isinstance(parsed, dict):
                msg = _("Параметри мають бути коректним JSON-об'єктом")
                if frappe:
                    frappe.throw(msg, frappe.ValidationError, title=_("Exchange Rule"))
                raise ValueError(msg)

    def validate_mappings(self):
        mappings = self.get("mappings") or []
        seen_targets = set()
        for idx, row in enumerate(mappings, start=1):
            target = row.get("target") if hasattr(row, "get") else getattr(row, "target", None)
            if not target or not str(target).strip():
                msg = _("Не заповнено колонку „Поле призначення“ у рядку {0}").format(idx)
                if frappe:
                    frappe.throw(msg, frappe.ValidationError, title=_("Exchange Rule"))
                raise ValueError(msg)

            target_clean = str(target).strip()
            if target_clean in seen_targets:
                msg = _("Поле призначення „{0}“ уже вказано (рядок {1})").format(target_clean, idx)
                if frappe:
                    frappe.throw(msg, frappe.ValidationError, title=_("Exchange Rule"))
                raise ValueError(msg)
            seen_targets.add(target_clean)

            source = row.get("source") if hasattr(row, "get") else getattr(row, "source", None)
            default_value = row.get("default_value") if hasattr(row, "get") else getattr(row, "default_value", None)
            source_empty = not source or not str(source).strip()
            default_empty = default_value is None or not str(default_value).strip()
            if source_empty and default_empty:
                msg = _("У рядку {0} не вказано ні поле джерела, ні значення за замовчуванням").format(idx)
                if frappe:
                    frappe.throw(msg, frappe.ValidationError, title=_("Exchange Rule"))
                raise ValueError(msg)

    def run_now(self):
        """Ручний запуск правила обміну."""
        if not self.enabled:
            msg = _("Правило „{0}“ вимкнено").format(self.rule_name)
            if frappe:
                frappe.throw(msg, title=_("Exchange Rule"))
            raise ValueError(msg)

        if frappe and hasattr(frappe, "db"):
            self.last_run = now_datetime()
            self.last_status = "Success"
            self.save(ignore_permissions=True)
            frappe.db.commit()
            return {"status": "Success", "last_run": self.last_run}
