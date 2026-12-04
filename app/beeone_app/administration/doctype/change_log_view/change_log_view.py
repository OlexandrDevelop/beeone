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

    # ---- virtual list: the journal over all objects (журнал-змін.md: «Журнал змін» у розділі «Адміністрування»)
    @staticmethod
    def get_list(**kwargs):
        args = kwargs.get("args") or kwargs
        return _list_entries(args)[_page(args)]

    @staticmethod
    def get_count(**kwargs):
        args = kwargs.get("args") or kwargs
        return len(_list_entries(args))

    @staticmethod
    def get_stats(**kwargs):
        return {}

    def db_insert(self, *args, **kwargs):
        raise NotImplementedError("Change Log View is read-only")

    def db_update(self, *args, **kwargs):
        raise NotImplementedError("Change Log View is read-only")

    def delete(self, *args, **kwargs):
        raise NotImplementedError("Change Log View is read-only")

    def load_from_db(self):
        entry = _entry_by_name(self.name)
        if not entry:
            frappe.throw(_("Запис журналу змін не знайдено"), frappe.DoesNotExistError)
        super(Document, self).__init__(entry)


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


def _filter_values(args):
    """Equality and range filters of a list request: {fieldname: (operator, value)}."""
    values = {}
    filters = args.get("filters") or []
    if isinstance(filters, str):
        import json

        filters = json.loads(filters)
    if isinstance(filters, dict):
        filters = [[None, k, "=", v] for k, v in filters.items()]
    for flt in filters:
        if len(flt) == 4:
            _dt, field, op, value = flt
        elif len(flt) == 3:
            field, op, value = flt
        else:
            continue
        values[field] = (op, value)
    return values


def _page(args):
    start = int(args.get("limit_start") or 0)
    length = int(args.get("limit_page_length") or args.get("page_length") or 20)
    return slice(start, start + length)


def _flatten(entry):
    rows = entry.get("rows") or []
    return {
        "name": entry["name"],
        "doctype": "Change Log View",
        "ref_doctype": entry["ref_doctype"],
        "ref_name": entry["ref_name"],
        "ref_id": entry["ref_name"],
        "user": entry["user"],
        "action": entry["action"],
        "timestamp": entry["timestamp"],
        "creation": entry["timestamp"],
        "modified": entry["timestamp"],
        "owner": entry["user"],
        "field": ", ".join(r["field"] for r in rows),
        "old_value": rows[0].get("old_value") if len(rows) == 1 else None,
        "new_value": rows[0].get("new_value") if len(rows) == 1 else None,
    }


def _list_entries(args):
    values = _filter_values(args)
    ref_doctype = (values.get("ref_doctype") or (None, None))[1]
    ref_name = (values.get("ref_name") or (None, None))[1]
    user = (values.get("user") or (None, None))[1]
    action = (values.get("action") or (None, None))[1]
    limit = (values.get("limit") or (None, 100))[1]
    from frappe.beeone import change_log

    if ref_name:
        if not ref_doctype:
            frappe.throw(_("Вид об'єкта є обов'язковим, якщо вказано об'єкт"), frappe.ValidationError)
        entries = change_log.get_history(ref_doctype, ref_name, limit=500)
        entries = [e for e in entries if (not user or e["user"] == user) and (not action or e["action"] == action)]
    else:
        entries = change_log.get_log(doctype=ref_doctype, user=user, action=action, limit=limit or 100)
    p_from = values.get("period_from", (None, None))[1]
    p_to = values.get("period_to", (None, None))[1]
    if p_from:
        entries = [e for e in entries if get_datetime(e["timestamp"]) >= get_datetime(p_from)]
    if p_to:
        entries = [e for e in entries if get_datetime(e["timestamp"]) <= get_datetime(p_to)]
    return [_flatten(e) for e in entries]


def _entry_by_name(name):
    version = frappe.db.get_value("Version", name, ["ref_doctype", "docname"], as_dict=True)
    if not version:
        return None
    from frappe.beeone import change_log

    for entry in change_log.get_history(version.ref_doctype, version.docname, limit=500):
        if entry["name"] == name:
            return _flatten(entry)
    return None
