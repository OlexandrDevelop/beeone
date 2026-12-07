# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""
Тестові помічники для емуляції поведінки форми без браузера (FND-004).

new(doctype, context=None, **values)
change(doc, fieldname, value)
change_row(doc, table_name, idx_or_name, fieldname, value)
copy(doc)
"""

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

from beeone_app.core import forms, api


def new(doctype: str, context: dict | None = None, **values):
    """Створює новий документ із застосуванням @on_create та переданих значень.

    `context` — контекст створення (як параметри заполнения в 1С): {"parent": "281"} для команди
    «Створити субрахунок», {"group": "28"} для поточної групи списку. Передається в on_create
    через `doc.flags.create_context` (dict); значення `**values` застосовуються після on_create.
    """
    if frappe and hasattr(frappe, "new_doc"):
        try:
            doc = frappe.new_doc(doctype)
        except Exception:
            doc = frappe._dict({"doctype": doctype}) if hasattr(frappe, "_dict") else {"doctype": doctype}
    elif frappe and hasattr(frappe, "_dict"):
        doc = frappe._dict({"doctype": doctype})
    else:
        doc = {"doctype": doctype}

    _set_create_context(doc, context)

    # Застосовуємо @on_create
    for fn in forms.registry.get_on_create(doctype):
        fn(doc)

    # Застосовуємо передані значення
    for k, v in values.items():
        if k == "items" and isinstance(doc, getattr(frappe, "model", object).document.Document if (frappe and hasattr(frappe, "model")) else ()):
            # Для справжніх frappe doc:
            doc.set(k, [])
            for row in v:
                doc.append(k, row)
        elif isinstance(doc, dict):
            doc[k] = v
        else:
            setattr(doc, k, v)

    # Викликаємо @totals
    forms.recalculate_totals(doc)
    return doc


def _set_create_context(doc, context):
    ctx = dict(context or {})
    if isinstance(doc, dict):
        flags = doc.get("flags")
        if flags is None:
            flags = doc["flags"] = frappe._dict() if frappe and hasattr(frappe, "_dict") else {}
    else:
        flags = getattr(doc, "flags", None)
        if flags is None:
            flags = doc.flags = frappe._dict()
    flags["create_context"] = ctx


def change(doc, fieldname: str, value):
    """Емулює зміну поля шапки форми: встановлює значення та викликає обробники."""
    if isinstance(doc, dict):
        doc[fieldname] = value
    else:
        setattr(doc, fieldname, value)

    # Викликаємо обробники через api.field_changed або напряму
    api.field_changed(doc, fieldname)
    return doc


def change_row(doc, table_name: str, row_idx_or_name, fieldname: str, value):
    """Емулює зміну колонки табличної частини: встановлює значення рядка та викликає обробники."""
    items = getattr(doc, table_name, None) if not isinstance(doc, dict) else doc.get(table_name)
    if items is None:
        return doc

    if isinstance(row_idx_or_name, int):
        row = items[row_idx_or_name]
    else:
        # Шукаємо за name
        row = None
        for r in items:
            r_name = getattr(r, "name", None) if not isinstance(r, dict) else r.get("name")
            if r_name == row_idx_or_name:
                row = r
                break
        if row is None:
            return doc

    if isinstance(row, dict):
        row[fieldname] = value
    else:
        setattr(row, fieldname, value)

    row_name = getattr(row, "name", None) if not isinstance(row, dict) else row.get("name")
    if row_name is None:
        row_name = str(row_idx_or_name)
    api.field_changed(doc, f"{table_name}.{fieldname}", row_name=str(row_name))
    return doc


def copy(doc):
    """Емулює копіювання документа із застосуванням @on_copy."""
    doctype = getattr(doc, "doctype", None) if not isinstance(doc, dict) else doc.get("doctype")

    if frappe and hasattr(frappe, "copy_doc"):
        try:
            # як копіювання у формі: поля «не копіювати» (номер документа, T-2739) не переносяться
            copied = frappe.copy_doc(doc, ignore_no_copy=False)
        except Exception:
            copied = _copy_dict_or_obj(doc)
    else:
        copied = _copy_dict_or_obj(doc)

    for fn in forms.registry.get_on_copy(doctype):
        fn(copied, doc)

    forms.recalculate_totals(copied)
    return copied


def _copy_dict_or_obj(doc):
    import copy as pycopy
    if isinstance(doc, dict):
        new_d = pycopy.deepcopy(doc)
        new_d.pop("name", None)
        return new_d
    elif hasattr(doc, "as_dict"):
        d = doc.as_dict()
        d.pop("name", None)
        if frappe and hasattr(frappe, "get_doc"):
            try:
                return frappe.get_doc(d)
            except Exception:
                pass
        return pycopy.deepcopy(d)
    return pycopy.deepcopy(doc)
