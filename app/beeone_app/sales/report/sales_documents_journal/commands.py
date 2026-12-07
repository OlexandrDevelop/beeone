"""PRD-162: commands and row style of the Sales Documents Journal (docs/продажі/журнал-документів-продажу.md).

Sections «Команди», «Оформлення», «Права». The journal stores nothing: every command works on the real documents and
runs their own checks, rights and numbering. The JS only calls these functions.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import strip_html

from beeone_app.sales.report.sales_documents_journal.sources import SOURCES, active_sources

JOURNAL_DOCTYPES = tuple(source["doctype"] for source in SOURCES)


def _parse(value):
    if isinstance(value, str):
        return frappe.parse_json(value) if value.strip() else None
    return value


def _refs(docs) -> list[tuple[str, str]]:
    """The documents of the command as (doctype, name); only DocTypes of the journal are accepted."""
    docs = _parse(docs) or []
    if isinstance(docs, dict):
        docs = [docs]
    refs = []
    for item in docs:
        doctype, name = (item.get("doctype"), item.get("name")) if isinstance(item, dict) else (item[0], item[1])
        if doctype not in JOURNAL_DOCTYPES:
            frappe.throw(_("Документ типу «{0}» не входить до журналу").format(doctype), frappe.ValidationError)
        refs.append((doctype, name))
    return refs


def _ref(doc) -> tuple[str, str]:
    return _refs([doc])[0]


def _message(error: Exception) -> str:
    return strip_html(str(error)) or error.__class__.__name__


def _label(doctype: str) -> str:
    return _(doctype)


@frappe.whitelist()
def creatable_doctypes(user=None) -> list[dict]:
    """Menu «Створити»: DocTypes of the journal that the options and the roles of the user allow to create."""
    user = user or frappe.session.user
    return [
        {"doctype": source["doctype"], "label": _label(source["doctype"])}
        for source in active_sources(user)
        if frappe.has_permission(source["doctype"], "create", user=user)
    ]


@frappe.whitelist()
def new_doc_defaults(doctype, filters=None) -> dict:
    """Values of a new document taken from the selections of the journal: counterparty and organization."""
    filters = _parse(filters) or {}
    meta = frappe.get_meta(doctype)
    values = {}
    for field in ("counterparty", "organization"):
        value = filters.get(field)
        if value and meta.has_field(field):
            values[field] = value
    return values


def _matches(rule, doc) -> bool:
    return all(doc.get(field) in values for field, values in (rule or {}).items())


@frappe.whitelist()
def based_on_options(doctype, name) -> list[dict]:
    """«Створити на підставі»: the commands of `basis_map` of the DocType of the document, with the state of each.

    `enabled` is false (with the `hint`) when the basis document does not suit the command, e.g. it is not posted.
    """
    from frappe.beeone.basis import fill_args, get_entries

    frappe.has_permission(doctype, "read", name, throw=True)
    doc = frappe.get_doc(doctype, name)
    options = []
    for entry in get_entries(doctype):
        target = entry.get("target")
        if target and not frappe.has_permission(target, "create"):
            continue
        enabled, hint = True, None
        if (entry.get("submitted") or entry.get("submit_first")) and doc.docstatus != 1:
            enabled, hint = False, _("Документ не проведено")
        elif entry.get("when") and not _matches(entry["when"], doc):
            enabled = False
        elif entry.get("unless") and _matches(entry["unless"], doc):
            enabled = False
        options.append({
            "target": target,
            "label": _(entry.get("label") or target),
            "method": entry["method"],
            "args": fill_args(entry.get("args") or {"source_name": "{name}"}, name, doctype),
            "enabled": enabled,
            "hint": hint,
        })
    return options


def _run(docs, action: str, right: str, allowed_docstatus: int) -> dict:
    """Run a document action on each document; a failure of one rolls back only that document."""
    done, errors = [], []
    for doctype, name in _refs(docs):
        entry = {"doctype": doctype, "name": name}
        savepoint = "journal_command"
        frappe.db.savepoint(savepoint)
        try:
            doc = frappe.get_doc(doctype, name)
            doc.check_permission(right)
            if doc.docstatus != allowed_docstatus:
                frappe.throw(
                    _("Документ уже проведено") if allowed_docstatus == 0 else _("Документ не проведено"),
                    frappe.ValidationError,
                )
            getattr(doc, action)()
            done.append(entry)
        except Exception as error:
            frappe.db.rollback(save_point=savepoint)
            errors.append({**entry, "error": _message(error)})
    return {"done": done, "errors": errors}


@frappe.whitelist()
def post(docs) -> dict:
    """«Провести»: submit of each document with its own checks. Result: {"done": [...], "errors": [{..., "error"}]}."""
    return _run(docs, "submit", "submit", 0)


@frappe.whitelist()
def unpost(docs) -> dict:
    """«Скасувати проведення»: cancel of each document with its own checks. Same result as `post`."""
    return _run(docs, "cancel", "cancel", 1)


@frappe.whitelist()
def copy(doc) -> dict:
    """«Копіювати»: a new draft with the content of the document (numbering and checks of the DocType apply)."""
    doctype, name = _ref(doc)
    source = frappe.get_doc(doctype, name)
    source.check_permission("read")
    frappe.has_permission(doctype, "create", throw=True)
    new = frappe.copy_doc(source, ignore_no_copy=False)  # як у формі: номер і службові поля не копіюються (T-2739)
    new.insert()
    return {"doctype": new.doctype, "name": new.name}


@frappe.whitelist()
def print_pdf(docs):
    """«Друк»: one PDF of the selected documents by `download_multi_pdf`."""
    from frappe.utils.print_format import download_multi_pdf

    by_doctype: dict[str, list[str]] = {}
    for doctype, name in _refs(docs):
        frappe.has_permission(doctype, "print", name, throw=True)
        by_doctype.setdefault(doctype, []).append(name)
    if len(by_doctype) == 1:
        doctype, names = next(iter(by_doctype.items()))
        return download_multi_pdf(doctype, names)
    return download_multi_pdf(by_doctype, [name for names in by_doctype.values() for name in names])


@frappe.whitelist()
def related(doc) -> list[dict]:
    """«Структура підлеглості»: bases and derived documents of the document (each one checked for the read right)."""
    from frappe.beeone.subordination import get_related

    doctype, name = _ref(doc)
    document = frappe.get_doc(doctype, name)
    document.check_permission("read")
    return get_related(document)


@frappe.whitelist()
def movements(doc) -> list[dict]:
    """«Рухи документа»: the movements of the document in the registers."""
    from frappe.beeone.api.registers import document_movements

    doctype, name = _ref(doc)
    frappe.has_permission(doctype, "read", name, throw=True)
    return document_movements(doctype, name)


def row_style(row) -> dict:
    """Style of a row: `italic` unposted, `color` = colour of the state for orders, `strike` marked for deletion."""
    style = {}
    if row.get("docstatus") != 1:
        style["italic"] = True
    if row.get("doctype") == "Customer Order" and row.get("state_color"):
        style["color"] = row["state_color"]
    if row.get("deletion_mark"):
        style["strike"] = True
    return style


@frappe.whitelist()
def route(row) -> list[str]:
    """Double click: the route that opens the document of the row."""
    row = _parse(row)
    return ["Form", row["doctype"], row["name"]]
