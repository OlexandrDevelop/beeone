# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Помічник введення початкових залишків» (T-2567; docs/компанія/помічник-введення-залишків.md).

A page over the document «Введення початкових залишків» (Opening Balance Entry): the parameters, the data of the
sections (the columns of the tables of the document), the check (the rules of the document itself, run on a draft
that is rolled back), the creation — one document per section, each in its own transaction, posted on request — and
the summary with the balance control. The wizard writes no register itself.
"""

from __future__ import annotations

import csv
import io
import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Бухгалтер-обліковець"}
DOCTYPE = "Opening Balance Entry"
END_OF_DAY = "23:59:59"

# section -> (label, table of the document, option that turns it on, side of the balance control, amount field)
SECTIONS = {
    "inventory": ("Запаси", "inventory", None, "asset", "amount"),
    "cash": ("Грошові кошти", "cash", None, "asset", "amount_accounting"),
    "customer_settlements": ("Розрахунки з покупцями", "customer_settlements", None, "settlement", "amount"),
    "supplier_settlements": ("Розрахунки з постачальниками", "supplier_settlements", None, "settlement", "amount"),
    "advance_holders": ("Підзвітні особи", "advance_holders", "use_advance_holders", "asset", "amount"),
    "payroll_settlements": ("Розрахунки з персоналом", "payroll_settlements", "use_payroll", "liability", "amount"),
    "fixed_assets": ("Майно", "fixed_assets", "use_fixed_assets", "asset", "residual_value"),
}
# the columns a section shows (the rest of the row is filled by the document itself)
COLUMNS = {
    "inventory": ["item", "item_variant", "batch", "qty", "uom", "price", "amount"],
    "cash": ["cash_type", "cash_box", "bank_account", "currency", "amount"],
    "customer_settlements": ["counterparty", "contract", "settlement_type", "currency", "amount_currency", "payment_due_date"],
    "supplier_settlements": ["counterparty", "contract", "settlement_type", "currency", "amount_currency", "payment_due_date"],
    "advance_holders": ["employee", "currency", "amount_currency"],
    "payroll_settlements": ["employee", "pay_period", "amount"],
    "fixed_assets": ["asset", "department", "acceptance_date", "initial_cost", "accumulated_depreciation", "useful_life_months"],
}
STEPS = [
    {"fieldname": "start", "label": "Початок"},
    {"fieldname": "parameters", "label": "Параметри"},
    {"fieldname": "data", "label": "Дані за розділами"},
    {"fieldname": "check", "label": "Перевірка"},
    {"fieldname": "create", "label": "Створення"},
    {"fieldname": "summary", "label": "Підсумок"},
]


def check_access():
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw(_("Недостатньо прав для відкриття сторінки"), frappe.PermissionError)


def available_sections():
    from beeone_app.company.settings import is_enabled

    return [key for key, (_l, _t, option, _s, _f) in SECTIONS.items() if not option or is_enabled(option)]


def _default_organization():
    from beeone_app.company.settings import get_setting
    from beeone_app.company.user_defaults import get_user_default

    try:
        found = get_user_default("organization")
    except Exception:
        found = None
    found = found or get_setting("default_organization")
    if not found:
        names = frappe.get_all("Organization", pluck="name", limit=2)
        found = names[0] if len(names) == 1 else None
    return found


def default_balance_date():
    """The day before the start of the accounting (помічник: «день перед accounting_start_date»)."""
    from beeone_app.company.settings import get_setting

    start = get_setting("accounting_start_date")
    return str(add_days(getdate(start), -1)) if start else None


@frappe.whitelist()
def get_layout() -> dict:
    """The steps, the parameters by default and the sections the options allow with their columns."""
    check_access()
    from beeone_app.company.settings import get_setting, is_enabled

    sections = []
    for key in available_sections():
        label, table, _o, _s, _f = SECTIONS[key]
        sections.append({"key": key, "label": label, "table": table, "child": _child_doctype(table), "columns": COLUMNS[key]})
    return {
        "steps": [dict(s) for s in STEPS],
        "sections": sections,
        "defaults": {
            "organization": _default_organization(),
            "balance_date": default_balance_date(),
            "warehouse": get_setting("default_warehouse"),
            "post_documents": 0,
            "sections": [s["key"] for s in sections],
        },
        "multiple_organizations": 1 if is_enabled("use_multiple_organizations") else 0,
    }


def _child_doctype(table):
    return frappe.get_meta(DOCTYPE).get_field(table).options


# ---------------------------------------------------------------- the documents of the sections


def _params(params):
    params = frappe._dict(json.loads(params) if isinstance(params, str) else (params or {}))
    if not params.organization:
        frappe.throw(_("Вкажіть організацію"))
    if not params.balance_date:
        frappe.throw(_("Вкажіть дату залишків"))
    sections = [s for s in (params.sections or []) if s in available_sections()]
    if not sections:
        frappe.throw(_("Виберіть хоч один розділ"))
    if "inventory" in sections and not params.warehouse:
        frappe.throw(_("Вкажіть склад"))
    from beeone_app.company.settings import get_setting

    start = get_setting("accounting_start_date")
    if start and getdate(params.balance_date) >= getdate(start):
        frappe.throw(_("Дата залишків має бути до початку ведення обліку ({0})").format(getdate(start).strftime("%d.%m.%Y")))
    params.sections = sections
    return params


def _rows(data, section):
    data = json.loads(data) if isinstance(data, str) else (data or {})
    rows = []
    for row in data.get(section) or []:
        values = {k: v for k, v in (row or {}).items() if k in COLUMNS[section] or k in _extra_fields(section)}
        if any(v not in (None, "", 0) for v in values.values()):
            rows.append(values)
    return rows


def _extra_fields(section):
    return {f.fieldname for f in frappe.get_meta(_child_doctype(SECTIONS[section][1])).fields}


def _run(handlers, *args):
    from beeone_app.core.forms import NeedConfirmation

    for fn in handlers:
        try:
            fn(*args)
        except NeedConfirmation:
            pass  # a question of the form: the wizard keeps what it has


def build_document(params, section, rows):
    """A draft «Введення початкових залишків» of the section (not saved): the header from the parameters, the rows with
    the «При зміні» of the form for every filled column (the amounts, the rates, the contracts as the form counts them)."""
    from beeone_app.core.forms import registry

    registry.ensure_initialized()
    table = SECTIONS[section][1]
    doc = frappe.new_doc(DOCTYPE)
    _run(registry.get_on_create(DOCTYPE), doc)
    doc.operation_kind = section
    doc.organization = params.organization
    doc.posting_date = params.balance_date
    doc.posting_time = END_OF_DAY
    if section == "inventory":
        doc.business_unit = params.warehouse
    doc.comment = _("Створено помічником введення залишків")
    for table_name in [SECTIONS[s][1] for s in SECTIONS]:
        doc.set(table_name, [])
    for values in rows:
        row = doc.append(table, {})
        for field in COLUMNS[section] + sorted(set(values) - set(COLUMNS[section])):
            if field not in values:
                continue
            row.set(field, values[field])
            _run(registry.get_on_change(DOCTYPE, f"{table}.{field}"), doc, row)
            row.set(field, values[field])  # the value given stays as given
    _run(registry.get_totals(DOCTYPE), doc)
    return doc


def _amount(doc, section):
    field = SECTIONS[section][4]
    total = 0.0
    for row in doc.get(SECTIONS[section][1]) or []:
        value = flt(row.get(field))
        if section in ("customer_settlements", "supplier_settlements") and row.get("settlement_type") == "advance":
            value = -value  # an advance is the other side of the settlement
        total += value
    return flt(total, 2)


def _balance(totals):
    """The balance control: the assets (stock, money, the debts of the customers, the advances paid to the suppliers,
    the advance holders, the property) against the liabilities (the debts to the suppliers, the advances of the customers,
    the payroll); the difference is the capital of the opening balances (рахунок введення залишків)."""
    assets = liabilities = 0.0
    for section, amount in totals.items():
        side = SECTIONS[section][3]
        if side == "asset":
            assets += amount
        elif side == "liability":
            liabilities += amount
        elif section == "customer_settlements":
            assets, liabilities = (assets + amount, liabilities) if amount >= 0 else (assets, liabilities - amount)
        else:  # supplier settlements: a debt is a liability, an advance paid an asset
            assets, liabilities = (assets, liabilities + amount) if amount >= 0 else (assets - amount, liabilities)
    return {"assets": flt(assets, 2), "liabilities": flt(liabilities, 2), "difference": flt(assets - liabilities, 2)}


@frappe.whitelist()
def check(params, data) -> dict:
    """Крок «Перевірка»: per section the rows, the total and the first error of the rules of the document (a draft is
    saved and rolled back); the existing documents of the same date, organization and kind; the balance control."""
    check_access()
    params = _params(params)
    result, totals = [], {}
    for section in params.sections:
        rows = _rows(data, section)
        entry = {"section": section, "label": SECTIONS[section][0], "rows": len(rows), "error": None, "existing": []}
        entry["existing"] = frappe.get_all(
            DOCTYPE,
            filters={"organization": params.organization, "operation_kind": section, "posting_date": params.balance_date, "docstatus": ["<", 2]},
            pluck="name",
        )
        if rows:
            savepoint = f"obw_{section}"
            frappe.db.savepoint(savepoint)
            try:
                doc = build_document(params, section, rows)
                # the rules of the document without its number (a numbering counter is not rolled back)
                doc.name = f"new-opening-balance-{section}"
                doc._action = "save"
                for child in doc.get_all_children():
                    child.parent = doc.name
                doc.run_method("before_validate")
                doc.run_method("validate")
                doc._validate_mandatory()
                doc._validate_links()
                totals[section] = _amount(doc, section)
            except Exception as exc:
                entry["error"] = str(exc) or type(exc).__name__
                frappe.clear_last_message()
            finally:
                frappe.db.rollback(save_point=savepoint)
        entry["total"] = totals.get(section, 0.0)
        result.append(entry)
    return {"sections": result, "balance": _balance(totals)}


@frappe.whitelist()
def create(params, data) -> dict:
    """Крок «Створення»: one document per section with rows, each in its own transaction; posted on request. An error of
    one does not cancel the others. Returns [{section, name, status, error}] and the balance control."""
    check_access()
    params = _params(params)
    frappe.has_permission(DOCTYPE, "create", throw=True)
    created, totals = [], {}
    for section in params.sections:
        rows = _rows(data, section)
        if not rows:
            continue
        entry = {"section": section, "label": SECTIONS[section][0], "name": None, "status": "Помилка", "error": None}
        try:
            doc = build_document(params, section, rows)
            doc.insert()
            entry.update(name=doc.name, status="Створено")
            totals[section] = _amount(doc, section)
            frappe.db.commit()
            if int(params.get("post_documents") or 0):
                try:
                    doc.submit()
                    entry["status"] = "Проведено"
                    frappe.db.commit()
                except Exception as exc:
                    frappe.db.rollback()
                    entry["error"] = str(exc) or type(exc).__name__
        except Exception as exc:
            frappe.db.rollback()
            entry["error"] = str(exc) or type(exc).__name__
        frappe.clear_last_message()
        created.append(entry)
    return {"documents": created, "balance": _balance(totals)}


# ---------------------------------------------------------------- the data from a file or the clipboard


@frappe.whitelist()
def template(section) -> str:
    """The columns of the CSV template of a section (the first line of the file)."""
    check_access()
    if section not in SECTIONS:
        frappe.throw(_("Невідомий розділ"))
    return ",".join(COLUMNS[section])


@frappe.whitelist()
def parse_rows(section, text) -> list:
    """Rows of a section from a CSV / tab separated text with the header of the template (a file or the clipboard)."""
    check_access()
    if section not in SECTIONS:
        frappe.throw(_("Невідомий розділ"))
    text = (text or "").lstrip("﻿")
    first = text.splitlines()[0] if text else ""
    dialect = "excel-tab" if "\t" in first else "excel"
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    missing = [c for c in COLUMNS[section] if c not in (reader.fieldnames or [])]
    required = {"inventory": ["item", "qty"], "cash": ["amount"], "fixed_assets": ["asset"]}.get(section, [])
    for column in required:
        if column in missing:
            frappe.throw(_("Не знайдено колонку „{0}“").format(column))
    rows = []
    for row in reader:
        values = {k: (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k in COLUMNS[section] and v not in (None, "")}
        if values:
            rows.append(values)
    return rows
