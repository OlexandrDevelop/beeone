# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Economic Activity (КВЕД): server checks on save (KOM-043).

Source of truth: docs/компанія/квед.md, "Поведінка полів" and "Перевірки при записі".
The right to mark for deletion is checked by the controller (EconomicActivity.validate).
"""

import re

import frappe

DOCTYPE = "Economic Activity"
CLASS_CODE = re.compile(r"^\d{2}\.\d{2}$")
GROUP_CODE = re.compile(r"^(?:[A-U]|\d{2}|\d{2}\.\d)$")
SECTION_CODE = re.compile(r"^[A-U]$")

FORMAT_MESSAGE = "Код КВЕД має формат NN.NN"
ELEMENT_MESSAGE = "Клас КВЕД є елементом"
PARENT_MESSAGE = "Батьківський КВЕД має бути групою"


def _blank(value):
    return value is None or not str(value).strip()


def check_required(doc, method=None):
    """Runs before the name is built from the code, so the empty code gets its own message."""
    if _blank(doc.get("code")):
        frappe.throw("Не заповнено поле „Код“")
    if _blank(doc.get("title")):
        frappe.throw("Не заповнено поле „Найменування“")


def validate(doc, method=None):
    check_required(doc)
    code = str(doc.code).strip()
    _check_format(doc, code)
    _check_unique(doc, code)
    _check_parent(doc, code)
    if not doc.is_new():
        _check_is_group_unchanged(doc)
        _check_code_unchanged(doc, code)
        _check_deletion_mark(doc, code)
    elif doc.get("deletion_mark"):
        _check_deletion_mark(doc, code)


def _check_format(doc, code):
    if doc.get("is_group"):
        if CLASS_CODE.match(code):
            frappe.throw(ELEMENT_MESSAGE)
        if not GROUP_CODE.match(code):
            frappe.throw(FORMAT_MESSAGE)
    elif not CLASS_CODE.match(code):
        frappe.throw(FORMAT_MESSAGE)


def _check_unique(doc, code):
    filters = {"code": code}
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    if frappe.db.exists(DOCTYPE, filters) or (doc.is_new() and frappe.db.exists(DOCTYPE, code)):
        frappe.throw(f"КВЕД „{code}“ уже існує")


def _check_parent(doc, code):
    parent = doc.get("parent_kved")
    if parent:
        if not frappe.db.get_value(DOCTYPE, parent, "is_group"):
            frappe.throw(PARENT_MESSAGE)
    elif not (doc.get("is_group") and SECTION_CODE.match(code)):
        # only a section (a letter) has no parent
        frappe.throw(PARENT_MESSAGE)


def _check_is_group_unchanged(doc):
    previous = frappe.db.get_value(DOCTYPE, doc.name, "is_group")
    if bool(previous) == bool(doc.get("is_group")):
        return
    if frappe.db.exists(DOCTYPE, {"parent_kved": doc.name}) or _organizations(doc.name):
        frappe.throw(ELEMENT_MESSAGE)


def _organizations(name, active_only=False):
    filters = {"main_kved": name}
    if active_only:
        filters["deletion_mark"] = 0
    return frappe.db.count("Organization", filters)


def _check_code_unchanged(doc, code):
    previous = frappe.db.get_value(DOCTYPE, doc.name, "code")
    if previous is not None and previous != code and _organizations(doc.name):
        frappe.throw("Код КВЕД не можна змінити: його вказано в організаціях")


def _check_deletion_mark(doc, code):
    if not doc.get("deletion_mark"):
        return
    if not doc.is_new() and frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark"):
        return  # already marked: only a new mark is checked
    count = _organizations(doc.name, active_only=True) if not doc.is_new() else 0
    if count:
        frappe.throw(f"КВЕД „{code}“ вказано в організаціях ({count})")
