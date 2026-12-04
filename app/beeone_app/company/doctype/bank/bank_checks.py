# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank: checks on save, mark for deletion and delete (KOM-039).

Source of truth: docs/компанія/банки.md, "Перевірки при записі". The header behaviour is in bank_form.py (KOM-038);
loading of the classifier (KOM-040) sets `frappe.flags.bank_classifier_load` and is not blocked here.
"""

import re

import frappe
from frappe import _

from beeone_app.core.localization import validate_edrpou

DOCTYPE = "Bank"
MFO_FORMAT = re.compile(r"^(\d{6}|F\d+)$")
SWIFT_FORMAT = re.compile(r"^[A-Za-z0-9]{8}([A-Za-z0-9]{3})?$")
REQUIRED = (("mfo", "Код банку (МФО)"), ("title", "Найменування"))
# classifier requisites a user cannot change in an element with is_manual = 0 (comment, deletion_mark,
# counterparty, swift are free: the classifier load does not overwrite them)
CLASSIFIER_LOCKED = ("mfo", "title", "edrpou", "city", "address", "phone", "is_active", "is_manual")


def _text(value):
    return str(value).strip() if value not in (None, "") else ""


def active_accounts_count(bank):
    """Number of not closed bank accounts of the bank."""
    if not bank:
        return 0
    return frappe.db.count("Bank Account", {"bank": bank, "is_closed": 0})


def ensure_active(bank):
    """For new accounts: the bank must not be liquidated or excluded from the classifier."""
    values = frappe.db.get_value(DOCTYPE, bank, ["title", "is_active"], as_dict=True)
    if values and not int(values.is_active or 0):
        frappe.throw(_("Банк „{0}“ ліквідований або виключений з класифікатора").format(values.title))


def validate(doc, method=None):
    _check_required(doc)
    _check_mfo(doc)
    _check_edrpou(doc)
    _check_swift(doc)
    _check_counterparty(doc)
    _check_classifier_lock(doc)
    _check_deletion_mark(doc)


def before_delete(doc, method=None):
    if frappe.db.exists("Bank Account", {"bank": doc.name}) or _linked_elsewhere(doc.name):
        frappe.throw(_("Банк „{0}“ не можна видалити: на нього є посилання").format(doc.get("title") or doc.name))


def _linked_elsewhere(bank):
    links = frappe.get_all(
        "DocField", filters={"fieldtype": "Link", "options": DOCTYPE}, fields=["parent", "fieldname"]
    )
    for link in links:
        if link.parent in (DOCTYPE, "Bank Account") or not frappe.db.has_column(link.parent, link.fieldname):
            continue
        if frappe.db.exists(link.parent, {link.fieldname: bank}):
            return True
    return False


def _check_required(doc):
    for fieldname, label in REQUIRED:
        if not _text(doc.get(fieldname)):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)


def _check_mfo(doc):
    mfo = _text(doc.mfo)
    if not MFO_FORMAT.match(mfo):
        frappe.throw(_("МФО має складатися з 6 цифр"))
    filters = {"mfo": mfo}
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    other = frappe.db.get_value(DOCTYPE, filters, ["title"], as_dict=True)
    if other:
        frappe.throw(_("Банк із МФО „{0}“ уже існує: „{1}“").format(mfo, other.title))
    if not doc.is_new():
        stored = frappe.db.get_value(DOCTYPE, doc.name, "mfo")
        if stored is not None and _text(stored) != mfo and frappe.db.exists("Bank Account", {"bank": doc.name}):
            frappe.throw(_("МФО банку не можна змінити: є банківські рахунки"))


def _check_edrpou(doc):
    code = _text(doc.get("edrpou"))
    if not code:
        return
    try:
        validate_edrpou(code)
    except (frappe.ValidationError, ValueError):
        frappe.clear_last_message()
        frappe.throw(_("Код ЄДРПОУ банку „{0}“ не пройшов перевірку").format(code))


def _check_swift(doc):
    swift = _text(doc.get("swift"))
    if swift and not SWIFT_FORMAT.match(swift):
        frappe.throw(_("SWIFT має складатися з 8 або 11 латинських літер і цифр"))


def _check_counterparty(doc):
    edrpou = _text(doc.get("edrpou"))
    if not edrpou or not doc.get("counterparty"):
        return
    code = _text(frappe.db.get_value("Counterparty", doc.counterparty, "edrpou"))
    if code != edrpou:
        frappe.throw(_("Код контрагента „{0}“ не збігається з кодом банку").format(code))


def _check_classifier_lock(doc):
    if doc.is_new() or frappe.flags.get("bank_classifier_load"):
        return
    before = frappe.db.get_value(DOCTYPE, doc.name, list(CLASSIFIER_LOCKED), as_dict=True)
    if not before:
        return
    if int(before.is_manual or 0) and int(doc.get("is_manual") or 0):
        return
    for fieldname in CLASSIFIER_LOCKED:
        if _text(before.get(fieldname)) != _text(doc.get(fieldname)):
            frappe.throw(_("Реквізити банку з класифікатора змінювати не можна"))


def _check_deletion_mark(doc):
    if not int(doc.get("deletion_mark") or 0) or doc.is_new():
        return
    if int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark") or 0):
        return
    count = active_accounts_count(doc.name)
    if count:
        frappe.throw(_("Банк „{0}“ вказано в банківських рахунках ({1})").format(doc.title, count))
