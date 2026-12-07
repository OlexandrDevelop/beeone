# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Initial numbering rules: default document prefixes (KOM-110, docs/компанія/константи.md)."""

import frappe

# T-2739: як у 1С, номер не містить скорочення виду документа (префікс бази + префікс організації + лічильник),
# тому стандартних правил з префіксами видів немає. Колишні правила (prefix, DocType) прибирає патч t2739.
OLD_DEFAULT_PREFIXES = [
    ("ТД", "Customer Order"),
    ("ЗМ", "POS Shift"),
    ("ЗМ", "Month Closing"),
    ("СВ", "POS Cash Movement"),
    ("ЧП", "POS Return"),
    ("ЗР", "Retail Sales Report Doc"),
    ("Ч", "POS Receipt"),
    ("ЗД", "Task"),
    ("ПД", "Event"),
    ("ПД", "Payment Order"),
    ("РЗ", "Campaign Mailing"),
    ("РЗ", "Material Allocation"),
    ("РЗ", "Regulated Report"),
]
DEFAULT_PREFIXES: list = []


def _has_rule(ref_doctype):
    """A rule for the document kind in the empty scope (all organizations) exists."""
    for scope in frappe.get_all(
        "Numbering Setting", filters={"ref_doctype": ref_doctype}, pluck="scope", ignore_permissions=True
    ):
        if not scope:
            return True
    return False


def apply_default_prefixes():
    """Create a missing all-organizations rule per document kind; idempotent, never changes rules.

    A DocType that is not installed yet (subsystem absent) is skipped without error.
    """
    for prefix, ref_doctype in DEFAULT_PREFIXES:
        if not frappe.db.exists("DocType", ref_doctype):
            continue
        # Numbering Setting.validate accepts only kinds named by numbering rules.
        if frappe.db.get_value("DocType", ref_doctype, "autoname") != "numbering":
            continue
        if _has_rule(ref_doctype):
            continue
        frappe.get_doc({"doctype": "Numbering Setting", "ref_doctype": ref_doctype, "prefix": prefix}).insert(
            ignore_permissions=True
        )
