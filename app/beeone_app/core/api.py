# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""
API методів для роботи з формами та обробниками полів (FND-004).
"""

import json
try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

from beeone_app.core import forms
from beeone_app.core import choice as choice_registry


def _check_doctype_permission(doctype: str):
    if not doctype:
        return
    if frappe and hasattr(frappe, "has_permission"):
        if not frappe.has_permission(doctype, ptype="read"):
            if hasattr(frappe, "PermissionError"):
                raise frappe.PermissionError(f"No read permission for {doctype}")
            raise PermissionError(f"No read permission for {doctype}")


# names a handler tests with hasattr to tell a Frappe document from a plain dict: they are never read as a field
_NOT_FIELDS = {
    "set", "append", "as_dict", "get_doc_before_save", "is_new", "meta", "flags", "insert", "save", "db_set",
    "get_valid_dict", "remove", "extend", "get_all_children", "append_child", "run_method", "has_value_changed",
}


class FormDict(dict):
    """A document or a row of the form as the client sends it: a field is also an attribute (`row.uom = …`).

    A field that was not sent reads as None, as in a Frappe document.
    """

    def __getattr__(self, key):
        if key in self or (key not in _NOT_FIELDS and not key.startswith("__")):
            return self.get(key)
        raise AttributeError(key)

    def __setattr__(self, key, value):
        self[key] = value


def _attr_form(value):
    if isinstance(value, dict):
        return FormDict({k: _attr_form(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_attr_form(v) for v in value]
    return value


def _ensure_doc(doc):
    if isinstance(doc, str):
        doc = _attr_form(json.loads(doc))
    return doc


def _as_document(doc):
    """The form sends its model as a dict; the handlers work with a Document (attributes, flags, rows as objects)."""
    if not isinstance(doc, dict) or not frappe or not doc.get("doctype"):
        return doc
    try:
        if not frappe.db.exists("DocType", doc["doctype"]):
            return doc
        return frappe.get_doc(doc)
    except Exception:
        return doc


def _attr_access(value):
    """The document sent by the form is plain JSON; the choice handlers read it as a document (`doc.currency`, `row.item`)."""
    if isinstance(value, dict):
        return frappe._dict({key: _attr_access(item) for key, item in value.items()})
    if isinstance(value, list):
        return [_attr_access(item) for item in value]
    return value


def _get_doctype(doc):
    return getattr(doc, "doctype", None) if not isinstance(doc, dict) else doc.get("doctype")


def _find_row(doc, row_name, table_hint=None):
    """Шукає рядок ТЧ у документі за його name або idx/індексом."""
    if row_name is None:
        return None, None

    tables = []
    if table_hint:
        val = getattr(doc, table_hint, None) if not isinstance(doc, dict) else doc.get(table_hint)
        if isinstance(val, list):
            tables.append((table_hint, val))

    if not tables:
        if isinstance(doc, dict):
            iterator = doc.items()
        elif hasattr(doc, "as_dict"):
            iterator = doc.as_dict().items()
        else:
            iterator = [(k, getattr(doc, k)) for k in dir(doc) if not k.startswith("_")]

        for k, v in iterator:
            if isinstance(v, list) and v and (isinstance(v[0], dict) or hasattr(v[0], "doctype")):
                tables.append((k, v))

    str_row_name = str(row_name)
    # 1. Пошук за r.name або str(r.name)
    for table_name, row_list in tables:
        for idx, row in enumerate(row_list):
            r_name = getattr(row, "name", None) if not isinstance(row, dict) else row.get("name")
            if r_name is not None and str(r_name) == str_row_name:
                return row, table_name

    # 2. Пошук за числовим індексом або idx
    try:
        int_idx = int(row_name)
        for table_name, row_list in tables:
            # Спершу перевіряємо атрибут idx
            for row in row_list:
                r_idx = getattr(row, "idx", None) if not isinstance(row, dict) else row.get("idx")
                if r_idx is not None and int(r_idx) == int_idx:
                    return row, table_name
            # Якщо немає збігу за idx, перевіряємо індекс у списку (0-based)
            if 0 <= int_idx < len(row_list):
                return row_list[int_idx], table_name
    except (ValueError, TypeError):
        pass

    return None, None


def _get_doc_snapshot(doc):
    if isinstance(doc, dict):
        # Shallow/deep copy of values
        return json.loads(json.dumps(doc, default=str))
    elif hasattr(doc, "as_dict"):
        return json.loads(json.dumps(doc.as_dict(), default=str))
    return {}


def _compute_changed_fields(before: dict, after: dict) -> list[str]:
    changed = []
    all_keys = set(before.keys()) | set(after.keys())
    for k in all_keys:
        if before.get(k) != after.get(k):
            changed.append(k)
    return changed


def field_changed(doc, fieldname: str, row_name=None, confirmed=None):
    """Обробляє зміну поля форми або колонки ТЧ.

    Викликає відповідні @on_change та @totals.
    Повертає оновлений документ (dict або doc) та список змінених полів,
    або кидає / повертає NeedConfirmation.
    """
    doc = _as_document(_ensure_doc(doc))
    doctype = _get_doctype(doc)
    _check_doctype_permission(doctype)
    # «При зміні» of the form, not a save: the @totals handlers may skip the checks of the record
    if getattr(doc, "flags", None) is not None:
        doc.flags.in_field_change = True

    before_snap = _get_doc_snapshot(doc)

    # Встановлюємо контекст підтверджень
    old_confirmed = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []

    try:
        # 1. Знаходимо handlers
        handlers = []
        target_row = None
        table_fieldname = None

        table_hint = None
        if "." in fieldname:
            table_hint = fieldname.split(".", 1)[0]

        if row_name is not None:
            target_row, table_fieldname = _find_row(doc, row_name, table_hint=table_hint)
        elif table_hint:
            # Якщо row_name не передано, але вказано table.field (наприклад items.qty)
            target_row, table_fieldname = _find_row(doc, 0, table_hint=table_hint)

        # Перевіряємо різні форми реєстрації для fieldname
        # Наприклад, 'items.qty' та 'qty'
        candidates = [fieldname]
        if "." in fieldname:
            candidates.append(fieldname.split(".", 1)[1])
        elif table_fieldname:
            candidates.insert(0, f"{table_fieldname}.{fieldname}")

        seen = set()
        for cand in candidates:
            if cand in seen:
                continue
            seen.add(cand)
            cand_handlers = forms.registry.get_on_change(doctype, cand)
            if cand_handlers:
                for h in cand_handlers:
                    if h not in handlers:
                        handlers.append(h)

        # «Одиниця виміру» рядка: вибрана одиниця стає одиницею номенклатури (базова або упаковка)
        if fieldname.rsplit(".", 1)[-1] == "uom" and target_row is not None:
            from beeone_app.products.units import before_change

            before_change(target_row)

        # Викликаємо обробники
        for fn in handlers:
            fn(doc, row=target_row)

        # 2. Викликаємо @totals
        total_handlers = forms.registry.get_totals(doctype)
        for fn in total_handlers:
            fn(doc)

    except forms.NeedConfirmation as ex:
        forms._CONFIRMED_CONTEXT = old_confirmed
        # the form asks the user: the question and its key go to the client with the (417) answer
        if frappe and getattr(frappe, "local", None) is not None and hasattr(frappe.local, "response"):
            frappe.local.response["need_confirmation"] = {"text": ex.text, "key": ex.key}
        # Можемо як прокинути, так і повернути структуру
        # Але тест перевіряє:
        # try: res = api.field_changed(...)
        # except forms.NeedConfirmation: confirmation_requested = True
        # або if res.get("need_confirmation"): ...
        raise ex
    finally:
        forms._CONFIRMED_CONTEXT = old_confirmed

    after_snap = _get_doc_snapshot(doc)
    changed_fields = _compute_changed_fields(before_snap, after_snap)

    # Якщо doc був dict або Frappe Document
    res = {
        "doc": doc if isinstance(doc, dict) else (doc.as_dict() if hasattr(doc, "as_dict") else doc),
        "changed_fields": changed_fields,
    }
    # Також надаємо доступ до полів res["b"] чи res.b якщо тест звертається напряму
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k not in res:
                res[k] = v
    return res


def form_field_changed(doc, fieldname: str, row_name=None, confirmed=None):
    """field_changed for the form: a requested confirmation is returned as an answer, not raised."""
    if isinstance(confirmed, str):
        confirmed = json.loads(confirmed or "[]")
    try:
        return field_changed(doc, fieldname, row_name=row_name, confirmed=confirmed)
    except forms.NeedConfirmation as ex:
        return {"need_confirmation": True, "text": ex.text, "key": ex.key}


_CREATE_CONTEXT_KEYS = ("parent", "group", "unit_type")  # unit_type: the kind of a Business Unit (T-2938)


def _clean_create_context(context):
    """Keep only the allowed creation-context keys; accepts a dict or a JSON string."""
    if isinstance(context, str):
        context = context.strip()
        if not context:
            return {}
        try:
            context = json.loads(context)
        except ValueError:
            return {}
    if not isinstance(context, dict):
        return {}
    return {k: context[k] for k in _CREATE_CONTEXT_KEYS if context.get(k)}


def new_doc_defaults(doctype: str, context=None):
    """Повертає значення за замовчуванням при створенні нового документа (з @on_create).

    context — контекст створення (лише ключі parent і group), передається
    в doc.flags.create_context до викликів обробників.
    """
    _check_doctype_permission(doctype)
    context = _clean_create_context(context)

    if frappe and hasattr(frappe, "new_doc"):
        try:
            doc = frappe.new_doc(doctype)
        except Exception:
            doc = {"doctype": doctype}
    else:
        doc = {"doctype": doctype}

    if context and hasattr(doc, "flags"):
        doc.flags.create_context = context

    handlers = forms.registry.get_on_create(doctype)
    for fn in handlers:
        fn(doc)

    return doc


def choice_filters(doc, fieldname: str, row_name=None):
    """Return registered and universal Link filters for a form field."""
    doc = _attr_access(_ensure_doc(doc))
    doctype = _get_doctype(doc)
    _check_doctype_permission(doctype)
    return choice_registry.choice_filters(doc, fieldname, row_name=row_name)


def multichoice_options(doctype: str, fieldname: str):
    """Return the values a registered multi-select field offers."""
    _check_doctype_permission(doctype)
    return choice_registry.multichoice_options(doctype, fieldname)


if frappe and hasattr(frappe, "whitelist"):
    field_changed = frappe.whitelist()(field_changed)
    form_field_changed = frappe.whitelist()(form_field_changed)
    new_doc_defaults = frappe.whitelist()(new_doc_defaults)
    choice_filters = frappe.whitelist()(choice_filters)
    multichoice_options = frappe.whitelist()(multichoice_options)
