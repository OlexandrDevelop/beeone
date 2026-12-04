# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: save and post checks of the header — number, operation kind, organization, counterparty, contact
person, date in a closed period (PRD-020). Source of truth: docs/продажі/замовлення-покупця.md (section
«Поведінка полів › Шапка»)."""

import frappe

from beeone_app.sales.doctype.customer_order.customer_order_registry import post_check, save_check

DOCTYPE = "Customer Order"
HEAD_ROLE = "Керівник"
REQUIRED = (("organization", "Організація"), ("counterparty", "Контрагент"))


def _setting(fieldname):
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


@save_check
def check_parties(doc):
    for fieldname, label in REQUIRED:
        if not doc.get(fieldname):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    _check_number(doc)
    _check_operation_kind(doc)
    _check_contact_person(doc)


def _check_number(doc):
    """A number typed by hand: only the role «Керівник»; the full name is unique in the whole base."""
    manual = doc.get("__newname")
    if not doc.is_new() or not manual:
        return
    if HEAD_ROLE not in frappe.get_roles():
        frappe.throw("Номер документа може змінювати лише користувач з роллю „Керівник“", frappe.PermissionError)
    if frappe.db.exists(DOCTYPE, manual):
        frappe.throw(f"Номер „{manual}“ уже використовується", frappe.DuplicateEntryError)


def _check_operation_kind(doc):
    kind = doc.get("operation_kind")
    if kind == "work_order" and not _setting("use_work_orders"):
        frappe.throw("Вид операції „Замовлення-наряд“ недоступний", frappe.ValidationError)
    if not doc.is_new():
        stored = frappe.db.get_value(DOCTYPE, doc.name, ["operation_kind", "docstatus"], as_dict=True)
        if stored and stored.docstatus and stored.operation_kind != kind:
            frappe.throw("Вид операції не можна змінити після проведення", frappe.ValidationError)


def _check_contact_person(doc):
    contact = doc.get("contact_person")
    if not contact:
        return
    owner = frappe.db.get_value("Contact Person", contact, "counterparty")
    if owner != doc.counterparty:
        name = frappe.db.get_value("Contact Person", contact, "contact_name") or contact
        frappe.throw(
            f"Контактна особа „{name}“ не належить контрагенту „{doc.counterparty}“", frappe.ValidationError
        )


@post_check
def check_post_parties(doc):
    from beeone_app.company.policy import lock_date

    locked = lock_date(doc.organization, str(doc.posting_date)[:10])
    if locked:
        frappe.throw(f"Дата документа в закритому періоді (до {locked})")
    if not doc.get("operation_kind"):
        frappe.throw("Не заповнено поле „Вид операції“", frappe.MandatoryError)
    if doc.get("counterparty") and not frappe.db.get_value("Counterparty", doc.counterparty, "is_customer"):
        frappe.db.set_value("Counterparty", doc.counterparty, "is_customer", 1)
