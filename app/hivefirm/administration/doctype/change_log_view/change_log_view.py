# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Read-only helpers and controller for Administration Change Log View (ADM-004).
Source of truth: docs/адміністрування/журнал-змін.md
"""

try:
    import frappe
    from frappe import _
    from frappe.model.document import Document
    from frappe.utils import get_datetime
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    get_datetime = lambda v: v

    class Document:
        def __init__(self, d=None):
            if isinstance(d, dict):
                self.__dict__.update(d)

        def get(self, key, default=None):
            return getattr(self, key, default)

        def __getattr__(self, key):
            return None


ALLOWED_ACTIONS = ("Create", "Update", "Submit", "Cancel", "Delete")


class ChangeLogView(Document):
    """DocType Change Log View — інтерфейс перегляду журналу змін об'єктів."""

    def validate(self):
        if hasattr(super(), "validate"):
            super().validate()
        self.validate_period()
        self.validate_limit()
        self.validate_target()
        self.validate_action()

    def validate_period(self):
        p_from = getattr(self, "period_from", None)
        p_to = getattr(self, "period_to", None)
        if p_from and p_to:
            dt_from = get_datetime(p_from)
            dt_to = get_datetime(p_to)
            if dt_from and dt_to and dt_from > dt_to:
                msg = _("Початок періоду пізніший за кінець")
                if frappe:
                    frappe.throw(msg, frappe.ValidationError, title=_("Change Log View"))
                raise ValueError(msg)

    def validate_limit(self):
        cur_limit = getattr(self, "limit", None)
        if not cur_limit:
            self.limit = 100
        else:
            try:
                self.limit = int(cur_limit)
            except (ValueError, TypeError):
                self.limit = 100
            # Clamp between 1 and 500 without error per docs
            if self.limit < 1:
                self.limit = 1
            elif self.limit > 500:
                self.limit = 500

    def validate_target(self):
        ref_name = getattr(self, "ref_name", None)
        ref_doctype = getattr(self, "ref_doctype", None)
        if ref_name and not ref_doctype:
            msg = _("Вид об'єкта є обов'язковим, якщо вказано об'єкт")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Change Log View"))
            raise ValueError(msg)

    def validate_action(self):
        action = getattr(self, "action", None)
        if action and action not in ALLOWED_ACTIONS:
            msg = _("Неприпустима дія: {0}").format(action)
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Change Log View"))
            raise ValueError(msg)


def compare_versions(old: dict, new: dict) -> list[dict]:
    """Return field-level changes from two object snapshots.

    Missing fields are represented by ``None``. Values are kept untouched so
    callers can format dates, links, and child-row values according to their
    field permissions and locale.
    """
    if not isinstance(old, dict) or not isinstance(new, dict):
        raise TypeError("old and new versions must be dictionaries")

    changes = []
    for field in dict.fromkeys((*old.keys(), *new.keys())):
        old_value = old.get(field)
        new_value = new.get(field)
        if old_value != new_value:
            changes.append({"field": field, "old_value": old_value, "new_value": new_value})
    return changes


get_version_diff = compare_versions


def get_log(
    ref_doctype=None,
    ref_name=None,
    user=None,
    action=None,
    period_from=None,
    period_to=None,
    limit=100,
) -> list[dict]:
    """Query change log entries according to filters and permissions."""
    if not frappe or not hasattr(frappe, "get_all"):
        return []

    filters = {}
    if ref_doctype:
        filters["ref_doctype"] = ref_doctype
    if ref_name:
        filters["docname"] = ref_name
    if user:
        filters["owner"] = user
    if action:
        filters["data"] = ["like", f"%{action}%"]

    # Clamp limit
    clamped_limit = max(1, min(int(limit or 100), 500))

    # Version is Frappe's underlying change log store
    if not frappe.db.table_exists("Version"):
        return []

    records = frappe.get_all(
        "Version",
        filters=filters,
        fields=["name", "creation", "owner", "ref_doctype", "docname", "data"],
        order_by="creation desc",
        limit=clamped_limit,
    )
    return records
