# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Choice filters shared by HiveFirm forms and server-side validation."""

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


_choices = {}


def choice(doctype: str, fieldname: str, message=None, allow_groups=False):
    """Register a dynamic Link filter for a header or child-table field."""
    def decorator(fn):
        _choices.setdefault(doctype, {})[fieldname] = {
            "fn": fn,
            "message": message or 'Значення "{значення}" не дозволене',
            "allow_groups": allow_groups,
        }
        return fn
    return decorator


_multichoices = {}


def multichoice(doctype: str, fieldname: str):
    """Register a Small Text field holding a comma-separated list chosen from several values.

    The decorated function returns the allowed values (a list of names); the stored format stays the plain comma list.
    """
    def decorator(fn):
        _multichoices.setdefault(doctype, {})[fieldname] = fn
        return fn
    return decorator


def get_multichoice_fields():
    """Return multi-select field names grouped by parent DocType."""
    return {dt: list(fields) for dt, fields in _multichoices.items()}


def multichoice_options(doctype: str, fieldname: str):
    """Return the values offered by a registered multi-select field."""
    fn = _multichoices.get(doctype, {}).get(fieldname)
    return list(fn()) if fn else []


def get_choice_fields(doctype=None):
    """Return registered field names grouped by parent DocType."""
    if doctype:
        return list(_choices.get(doctype, {}))
    return {dt: list(fields) for dt, fields in _choices.items()}


def _get(value, key, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def _row_for(doc, fieldname, row_name):
    if "." not in fieldname:
        return None
    table, _column = fieldname.split(".", 1)
    rows = _get(doc, table, []) or []
    if row_name is not None:
        for row in rows:
            if str(_get(row, "name")) == str(row_name):
                return row
        try:
            index = int(row_name)
            for row in rows:
                if _get(row, "idx") == index:
                    return row
            if 0 <= index < len(rows):
                return rows[index]
        except (TypeError, ValueError):
            pass
    return rows[0] if len(rows) == 1 else None


def _link_field(doctype, fieldname):
    if not frappe:
        return None
    if "." in fieldname:
        table, column = fieldname.split(".", 1)
        parent_field = frappe.get_meta(doctype).get_field(table)
        if not parent_field or parent_field.fieldtype != "Table":
            return None
        meta = frappe.get_meta(parent_field.options)
        return meta.get_field(column)
    return frappe.get_meta(doctype).get_field(fieldname)


def _link_options(field):
    return field.options if field and field.fieldtype == "Link" else None


def _supports(doctype, fieldname):
    if not frappe or not doctype:
        return False
    try:
        return bool(frappe.get_meta(doctype).has_field(fieldname))
    except Exception:
        return False


def _allows_groups(fieldname, field, spec):
    """Allow groups for declared choices or a DocType's tree-parent Link."""
    if spec and spec["allow_groups"]:
        return True
    target = _link_options(field)
    if not target or "." in fieldname:
        return False
    try:
        target_meta = frappe.get_meta(target)
        return bool(target_meta.is_tree and target_meta.nsm_parent_field == fieldname)
    except Exception:
        return False


def choice_filters(doc, fieldname, row_name=None):
    """Return declared filters plus deletion/group exclusions for Link search."""
    doctype = _get(doc, "doctype")
    spec = _choices.get(doctype, {}).get(fieldname)
    row = _row_for(doc, fieldname, row_name)
    filters = spec["fn"](doc, row=row) if spec else {}
    filters = dict(filters or {})
    target = _link_options(_link_field(doctype, fieldname))
    # Add an exclusion only when that class of record is present. This keeps
    # the declared filters unchanged for catalogs that do not use these flags.
    if target and _supports(target, "deletion_mark") and frappe.db.exists(target, {"deletion_mark": 1}):
        filters["deletion_mark"] = 0
    if (target and _supports(target, "is_group")
            and not _allows_groups(fieldname, _link_field(doctype, fieldname), spec)
            and frappe.db.exists(target, {"is_group": 1})):
        filters["is_group"] = 0
    return filters


def _throw(message):
    if frappe:
        frappe.throw(message)
    raise ValueError(message)


def _render(message, value, row=None):
    try:
        return message.format(значення=value, рядок=row or "")
    except (KeyError, ValueError):
        return message


def _previous_value(doc, fieldname, row):
    if row is not None:
        before = getattr(row, "get_doc_before_save", lambda: None)()
        return _get(before, fieldname.split(".", 1)[-1]) if before else None
    before = getattr(doc, "get_doc_before_save", lambda: None)()
    return _get(before, fieldname) if before else None


def _validate_link(doc, fieldname, value, row=None, memo=None):
    if not value:
        return
    doctype = _get(doc, "doctype")
    spec = _choices.get(doctype, {}).get(fieldname)
    field = _link_field(doctype, fieldname)
    target = _link_options(field)
    if not target:
        return

    row_name = _get(row, "name") if row is not None else None
    if spec:
        filters = dict(spec["fn"](doc, row=row) or {})
        filters["name"] = value
        if not frappe.db.exists(target, filters):
            _throw(_render(spec["message"], value, row_name))

    found = _element(target, value, memo)
    if found:
        unchanged = _previous_value(doc, fieldname, row) == value
        if found.get("deletion_mark") and not unchanged:
            _throw(_render('Елемент „{значення}“ позначено на видалення', value, row_name))
        if found.get("is_group") and not _allows_groups(fieldname, field, spec):
            _throw(_render('Не можна вибрати групу „{значення}“', value, row_name))


def _element(target, value, memo):
    """{"deletion_mark", "is_group"} of the linked element (one query for both, once per document), or None."""
    key = (target, value)
    if memo is not None and key in memo:
        return memo[key]
    fields = ["name"] + [f for f in ("deletion_mark", "is_group") if _supports(target, f)]
    found = frappe.db.get_value(target, value, fields, as_dict=True)
    if memo is not None:
        memo[key] = found
    return found


def validate_choices(doc, method=None):
    """Validate registered choices and universal Link deletion/group rules."""
    doctype = _get(doc, "doctype")
    meta = frappe.get_meta(doctype)
    memo = {}  # the same warehouse, unit or rate of many rows is read once
    for field in meta.fields:
        if field.fieldtype == "Link":
            _validate_link(doc, field.fieldname, _get(doc, field.fieldname), memo=memo)
        elif field.fieldtype == "Table":
            for row in _get(doc, field.fieldname, []) or []:
                child_meta = frappe.get_meta(field.options)
                for child_field in child_meta.fields:
                    if child_field.fieldtype == "Link":
                        qualified = f"{field.fieldname}.{child_field.fieldname}"
                        _validate_link(doc, qualified, _get(row, child_field.fieldname), row, memo=memo)
